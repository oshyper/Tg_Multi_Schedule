"""Run several isolated scheduler bots inside ONE Railway service.

Set MULTI_BOT_CONFIG (Railway Variables) to a JSON array, one object per bot. If it is empty, the normal
single-bot setup (BOT_TOKEN, SOURCE_CHANNEL_IDS, ...) runs exactly as before.

How the bots are kept apart
* every bot is its own OS process with its own token, own SQLite database and own settings, so a crash, a
  freeze or a Telegram ban of one bot cannot touch the others;
* a bot that crashes is restarted with a growing pause (5 s, 10 s, 20 s ... max 5 min) so a broken bot can
  not burn CPU or hammer Telegram; the pause resets once it has run stably for 2 minutes;
* a bot whose token Telegram rejects is switched off (restarting cannot fix it) - the others keep running;
* a frozen bot (alive but no longer ticking) is detected through a heartbeat file and restarted;
* one wrong entry in the config never stops the other bots: that entry is skipped and logged.

How it saves money: the heavy libraries (aiogram, aiohttp, pydantic) are loaded ONCE here and the bots are
forked from this process, so their memory pages are shared instead of being loaded again for every bot.
"""
import json
import multiprocessing
import os
import re
import runpy
import signal
import sys
import time

EXIT_BAD_TOKEN = 78  # same value as app/main.py

# Tunables (all optional Railway Variables)
RESTART_MIN = float(os.getenv("RESTART_MIN_SECONDS", "5"))
RESTART_MAX = float(os.getenv("RESTART_MAX_SECONDS", "300"))
STABLE_AFTER = float(os.getenv("STABLE_AFTER_SECONDS", "120"))
HEARTBEAT_TIMEOUT = float(os.getenv("HEARTBEAT_TIMEOUT_SECONDS", "300"))  # frozen this long -> restart
START_GRACE = float(os.getenv("START_GRACE_SECONDS", "120"))              # a new bot may take this long to start
START_STAGGER = float(os.getenv("START_STAGGER_SECONDS", "2"))            # pause between starting bots
MAX_BOT_MEMORY_MB = float(os.getenv("MAX_BOT_MEMORY_MB", "0"))            # 0 = no limit; restart a bot above this
LOOP_SECONDS = 2.0


def log(msg: str):
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} [runner] {msg}", flush=True)


# ------------------------------------------------------------------ config

def as_csv(value) -> str:
    """'1, 2' or [1, 2] -> '1,2'."""
    if value is None:
        return ""
    if isinstance(value, (list, tuple, set)):
        return ",".join(str(v).strip() for v in value if str(v).strip())
    return str(value).strip()


def as_button(value) -> str:
    """'Join | https://t.me/x', [['Join','https://t.me/x']] or [{'text':..,'url':..}] -> 'Join | https://t.me/x'."""
    if not value:
        return ""
    if isinstance(value, str):
        return value.strip()
    parts = []
    for item in value:
        if isinstance(item, dict):
            parts += [str(item.get("text", "")), str(item.get("url", ""))]
        else:
            parts += [str(x) for x in item]
    return " | ".join(parts)


def load_bots(raw: str) -> list:
    try:
        bots = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SystemExit(
            f"MULTI_BOT_CONFIG is not valid JSON ({exc.msg} at line {exc.lineno}, column {exc.colno}). "
            "Typical causes: a missing comma, a trailing comma, single quotes instead of double quotes."
        )
    if isinstance(bots, dict):
        bots = [bots]
    if not isinstance(bots, list) or not bots:
        raise SystemExit("MULTI_BOT_CONFIG must be a non-empty JSON array of bot objects.")

    ready, seen_tokens, seen_names, seen_dbs = [], set(), set(), set()
    for i, cfg in enumerate(bots, 1):
        label = f"entry #{i}"
        if not isinstance(cfg, dict):
            log(f"SKIPPED {label}: must be a JSON object")
            continue
        explicit_name = str(cfg.get("name") or "").strip()
        name = re.sub(r"[^A-Za-z0-9_-]", "_", explicit_name) if explicit_name else f"bot{i}"
        label = f"'{name}'"
        if cfg.get("enabled") is False:
            log(f"{label} is disabled (enabled=false): not started")
            continue

        token = str(cfg.get("token") or "").strip()
        if not token and cfg.get("token_env"):
            token = os.getenv(str(cfg["token_env"]), "").strip()
        if not re.fullmatch(r"\d{5,}:[A-Za-z0-9_-]{20,}", token):
            log(f"SKIPPED {label}: 'token' (or 'token_env') is missing or does not look like a BotFather token")
            continue
        if token in seen_tokens:
            log(f"SKIPPED {label}: the same token is used by another bot (two bots on one token would fight)")
            continue
        if name in seen_names:
            log(f"SKIPPED {label}: name already used by another bot")
            continue

        # Default database file: by name when you gave one, else by position (the original behaviour).
        db_path = str(cfg.get("database_path") or (f"/data/bot_{explicit_name}.db" if explicit_name else f"/data/bot_{i}.db"))
        if db_path in seen_dbs:
            log(f"SKIPPED {label}: database_path {db_path} is used by another bot (they would share one database)")
            continue

        env = os.environ.copy()
        env.update({
            "BOT_TOKEN": token,
            "BOT_NAME": name,
            "ADMIN_IDS": as_csv(cfg.get("admin_ids")),
            "SOURCE_CHANNEL_IDS": as_csv(cfg.get("source_channel_ids")),
            "SOURCE_CHANNEL_ID": "",
            "DESTINATION_CHAT_IDS": as_csv(cfg.get("destination_chat_ids")),
            "BACKUP_CHANNEL_ID": as_csv(cfg.get("backup_channel_id")) or "0",
            "DATABASE_PATH": db_path,
            "HEARTBEAT_FILE": f"/tmp/heartbeat_{name}",
            "DEFAULT_FOOTER": str(cfg.get("footer") or ""),
            "DEFAULT_BUTTON": as_button(cfg.get("button")),
        })
        settings = cfg.get("settings") or {}
        if isinstance(settings, dict):
            for key, value in settings.items():
                env[str(key)] = str(value)
        else:
            log(f"{label}: 'settings' must be an object; ignored")

        if not env["SOURCE_CHANNEL_IDS"]:
            log(f"note {label}: no source_channel_ids - add sources later with /addsource or restore from the backup channel")
        if db_path.startswith("/data/") and not os.path.ismount("/data"):
            log(f"WARNING {label}: /data is not a Railway Volume, so {db_path} is LOST on every redeploy. "
                "Add a Volume mounted at /data.")
        seen_tokens.add(token)
        seen_names.add(name)
        seen_dbs.add(db_path)
        ready.append({
            "name": name, "env": env, "token_id": token.split(":")[0], "db": db_path,
            "max_mb": float(cfg.get("max_memory_mb") or MAX_BOT_MEMORY_MB),
        })
    return ready


# ------------------------------------------------------------------ child process

def bot_entry(name: str, env: dict):
    """Runs inside the forked child: becomes exactly `python -m app.main` with this bot's environment."""
    signal.signal(signal.SIGTERM, signal.SIG_DFL)
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    os.environ.clear()
    os.environ.update(env)
    sys.argv = ["app.main"]
    runpy.run_module("app.main", run_name="__main__")


def rss_mb(pid: int) -> float:
    try:
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024
    except (OSError, ValueError, IndexError):
        pass
    return 0.0


class Slot:
    """One bot: its settings, its process and its restart bookkeeping."""

    def __init__(self, cfg: dict, first_start: float):
        self.cfg = cfg
        self.name = cfg["name"]
        self.proc = None
        self.started = 0.0
        self.next_start = first_start
        self.backoff = RESTART_MIN
        self.dead = False  # token rejected: never restart

    @property
    def heartbeat_file(self) -> str:
        return self.cfg["env"]["HEARTBEAT_FILE"]

    def start(self, ctx):
        try:
            os.remove(self.heartbeat_file)
        except OSError:
            pass
        self.proc = ctx.Process(target=bot_entry, args=(self.name, self.cfg["env"]), name=self.name)
        self.proc.start()
        self.started = time.time()
        log(f"started '{self.name}' (pid {self.proc.pid}, token id {self.cfg['token_id']}, database {self.cfg['db']})")

    def stop(self, kill: bool = False):
        if self.proc is not None and self.proc.is_alive():
            (self.proc.kill if kill else self.proc.terminate)()

    def last_sign_of_life(self) -> float:
        try:
            return max(os.path.getmtime(self.heartbeat_file), self.started)
        except OSError:
            return self.started

    def schedule_restart(self, reason: str):
        ran = time.time() - self.started
        if ran >= STABLE_AFTER:
            self.backoff = RESTART_MIN
        log(f"'{self.name}' {reason} after {int(ran)} s; restarting in {int(self.backoff)} s")
        self.next_start = time.time() + self.backoff
        self.backoff = min(self.backoff * 2, RESTART_MAX)
        self.proc = None


def main():
    raw = os.getenv("MULTI_BOT_CONFIG", "").strip()
    if not raw:
        # Single-bot mode, unchanged.
        os.execv(sys.executable, [sys.executable, "-m", "app.main"])

    cfgs = load_bots(raw)
    if not cfgs:
        raise SystemExit("No usable bot in MULTI_BOT_CONFIG (see the messages above).")

    # Load the heavy libraries once; every bot forked afterwards shares these memory pages.
    if os.getenv("MULTI_BOT_PRELOAD", "1") != "0":
        try:
            import aiogram, aiohttp, pydantic  # noqa: F401
            log("shared libraries preloaded (bots share their memory)")
        except ImportError:
            log("preload skipped (aiogram not importable here)")

    ctx = multiprocessing.get_context("fork")
    now = time.time()
    slots = [Slot(cfg, now + i * START_STAGGER) for i, cfg in enumerate(cfgs)]
    log(f"managing {len(slots)} bot(s): {', '.join(s.name for s in slots)}")

    stopping = False

    def on_signal(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)

    while not stopping:
        now = time.time()
        for slot in slots:
            if slot.dead:
                continue
            if slot.proc is None:
                if now >= slot.next_start:
                    try:
                        slot.start(ctx)
                    except Exception as exc:  # e.g. cannot fork right now: try again later, others unaffected
                        log(f"could not start '{slot.name}': {exc}")
                        slot.started = now
                        slot.schedule_restart("failed to start")
                continue

            proc = slot.proc
            if not proc.is_alive():
                proc.join(0)
                code = proc.exitcode
                if code == EXIT_BAD_TOKEN:
                    slot.dead = True
                    slot.proc = None
                    log(f"ERROR '{slot.name}': Telegram rejected its token. Not restarting it - fix the token in "
                        "MULTI_BOT_CONFIG and redeploy. The other bots keep running.")
                else:
                    slot.schedule_restart(f"exited with code {code}")
                continue

            if now - slot.started > START_GRACE and now - slot.last_sign_of_life() > HEARTBEAT_TIMEOUT:
                log(f"'{slot.name}' shows no sign of life for {int(now - slot.last_sign_of_life())} s: killing it")
                slot.stop(kill=True)
                proc.join(5)
                slot.schedule_restart("was frozen")
                continue

            if slot.cfg["max_mb"]:
                used = rss_mb(proc.pid)
                if used > slot.cfg["max_mb"]:
                    log(f"'{slot.name}' uses {used:.0f} MB (limit {slot.cfg['max_mb']:.0f} MB): restarting it")
                    slot.stop()
                    proc.join(15)
                    if proc.is_alive():
                        slot.stop(kill=True)
                        proc.join(5)
                    slot.schedule_restart("used too much memory")

        if all(s.dead for s in slots):
            log("every bot has a rejected token; nothing left to run")
            sys.exit(1)
        time.sleep(LOOP_SECONDS)

    log("shutting down: stopping all bots")
    for slot in slots:
        slot.stop()
    deadline = time.time() + 20
    for slot in slots:
        if slot.proc is not None:
            slot.proc.join(max(0.1, deadline - time.time()))
    for slot in slots:
        if slot.proc is not None and slot.proc.is_alive():
            slot.stop(kill=True)
            slot.proc.join(2)
    log("stopped")


if __name__ == "__main__":
    main()
