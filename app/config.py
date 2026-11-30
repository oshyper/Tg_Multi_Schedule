import os
import re


def _int(name: str, default: int, minimum: int | None = None, maximum: int | None = None) -> int:
    raw = os.getenv(name, "").strip()
    try:
        value = int(raw) if raw else default
    except ValueError:
        value = default
    if minimum is not None:
        value = max(minimum, value)
    if maximum is not None:
        value = min(maximum, value)
    return value


BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
# Name used in log lines (set by multi_runner.py) so several bots in one deployment can be told apart.
BOT_NAME = os.getenv("BOT_NAME", "").strip()
# multi_runner.py watches this file: the bot touches it every few seconds, a stale file = frozen bot -> restart.
HEARTBEAT_FILE = os.getenv("HEARTBEAT_FILE", "").strip()
ADMIN_IDS = {int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()}
SOURCE_CHANNEL_ID = _int("SOURCE_CHANNEL_ID", 0)
# One or more source channels. SOURCE_CHANNEL_ID (single) and SOURCE_CHANNEL_IDS (comma separated) both work.
SOURCE_IDS = {int(x) for x in re.findall(r"-?\d+", os.getenv("SOURCE_CHANNEL_IDS", "") + "," + os.getenv("SOURCE_CHANNEL_ID", ""))}
SOURCE_IDS.discard(0)
DATABASE_PATH = os.getenv("DATABASE_PATH", "./data/bot.db")

# How often the scheduler looks for a due destination. 30 s is plenty (fixed times are minute-exact) and light on CPU.
POLL_SECONDS = _int("POLL_SECONDS", 30, minimum=5, maximum=300)
BATCH_SIZE = _int("BATCH_SIZE", 12, minimum=1)
DEFAULT_INTERVAL_MINUTES = _int("DEFAULT_INTERVAL_MINUTES", 200, minimum=1)
POST_DELAY_SECONDS = _int("POST_DELAY_SECONDS", 3, minimum=0)

# Quiet hours: no posts are sent from QUIET_START_HOUR up to (not including) QUIET_END_HOUR.
# Default: 00:00 - 07:00 India time.
TIMEZONE = os.getenv("TIMEZONE", "Asia/Kolkata").strip() or "Asia/Kolkata"
QUIET_START_HOUR = _int("QUIET_START_HOUR", 0, minimum=0, maximum=23)
QUIET_END_HOUR = _int("QUIET_END_HOUR", 7, minimum=0, maximum=23)

# Alerts and reports
LOW_POST_THRESHOLD = _int("LOW_POST_THRESHOLD", 10, minimum=0)      # 0 = no low-post alert
DAILY_REPORT_HOUR = _int("DAILY_REPORT_HOUR", 8, minimum=-1, maximum=23)  # local hour; -1 = no daily report

# Backup channel copies and snapshot file
BACKUP_DELAY_SECONDS = _int("BACKUP_DELAY_SECONDS", 3, minimum=1)   # pause between copies (Telegram limits ~20/min)
AUTO_SNAPSHOT_HOURS = _int("AUTO_SNAPSHOT_HOURS", 24, minimum=0)    # send a snapshot file to the owners; 0 = off
MAX_RESTORE_RANGE = _int("MAX_RESTORE_RANGE", 20000, minimum=1)

# Auto-detect after a reset: chats the bot should find again by itself
DESTINATION_IDS = {int(x) for x in re.findall(r"-?\d+", os.getenv("DESTINATION_CHAT_IDS", ""))}
DESTINATION_IDS.discard(0)
BACKUP_CHANNEL_ID = _int("BACKUP_CHANNEL_ID", 0)

# Failure alert: DM the admins after this many failed sends in a row for one destination (reminder at most every 6 h)
FAIL_ALERT_AFTER = _int("FAIL_ALERT_AFTER", 3, minimum=1)

# One scheduler turn (one destination's batch) may take at most this long, so a stuck network call can never
# freeze the other destinations of the same bot.
BATCH_TIMEOUT_MINUTES = _int("BATCH_TIMEOUT_MINUTES", 20, minimum=2)

# Defaults used when /setfooter or /setbutton was never run (they survive a lost database). Per-bot values can be
# given in MULTI_BOT_CONFIG ("footer" / "button"). A value stored with the commands always wins.
DEFAULT_FOOTER = os.getenv("DEFAULT_FOOTER", "").strip()
DEFAULT_BUTTON = os.getenv("DEFAULT_BUTTON", "").strip()


def parse_button_parts(parts: list, max_buttons: int = 3) -> list:
    """['Join', 'https://t.me/x', 'More', 't.me/y'] -> [['Join', url], ['More', url]]; ValueError when invalid."""
    parts = [str(p).strip() for p in parts]
    if not parts or len(parts) % 2 or len(parts) > max_buttons * 2:
        raise ValueError("buttons need pairs of text and link")
    pairs = []
    for i in range(0, len(parts), 2):
        text, url = parts[i], parts[i + 1]
        if not text or len(text) > 60:
            raise ValueError("button text must be 1-60 characters")
        if url.startswith("@"):
            url = "https://t.me/" + url[1:]
        elif url.lower().startswith(("t.me/", "telegram.me/")):
            url = "https://" + url
        if not re.match(r"^(https?://|tg://)\S+$", url):
            raise ValueError("button link must start with https:// (or t.me/, @name)")
        pairs.append([text, url])
    return pairs


def _default_button_json() -> str:
    """DEFAULT_BUTTON='Join | https://t.me/x | More | https://t.me/y' -> JSON used like a stored button setting."""
    if not DEFAULT_BUTTON:
        return ""
    import json
    try:
        return json.dumps(parse_button_parts(DEFAULT_BUTTON.split("|")), ensure_ascii=False)
    except ValueError as exc:
        print(f"WARNING: DEFAULT_BUTTON ignored: {exc}", flush=True)
        return ""


DEFAULT_BUTTON_JSON = _default_button_json()
