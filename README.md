# Telegram Auto Forward Scheduler Bot (Railway)

Saves every post from one source channel into a library and copies posts to your destination channels in timed batches. When a channel's queue runs out, it keeps going with **random posts from the library, without repeating until every post has been sent once**, then starts a new cycle.

## Deploy on Railway
1. Connect this GitHub repository to Railway.
2. **Add a Volume mounted at `/data` and set `DATABASE_PATH=/data/bot.db`** — otherwise the queue and channel list are lost on every redeploy.
3. Add Railway Variables (see below).
4. Add the bot to the source channel (admin recommended) and as admin (post permission) in every destination channel.

## Variables
| Variable | Default | Meaning |
|---|---|---|
| `BOT_TOKEN` | – | Token from BotFather |
| `ADMIN_IDS` | – | Comma-separated Telegram user IDs allowed to use commands |
| `SOURCE_CHANNEL_IDS` | – | Source channel IDs, comma separated (`SOURCE_CHANNEL_ID` also works) |
| `LOW_POST_THRESHOLD` | `10` | Low-post alert level (0 = off) |
| `DAILY_REPORT_HOUR` | `8` | Daily report hour, local time (-1 = off) |
| `BACKUP_DELAY_SECONDS` | `3` | Pause between backup/restore copies |
| `AUTO_SNAPSHOT_HOURS` | `24` | Send the backup file to owners every N hours (0 = off) |
| `MAX_RESTORE_RANGE` | `20000` | Max IDs per range restore |
| `BACKUP_CHANNEL_ID` | – | Backup channel; enables automatic recovery |
| `DESTINATION_CHAT_IDS` | – | Destinations re-checked and re-added at every start |
| `DATABASE_PATH` | `./data/bot.db` | Use `/data/bot.db` with a Railway volume |
| `DEFAULT_INTERVAL_MINUTES` | `200` | Wait after each batch (new channels) |
| `BATCH_SIZE` | `12` | Posts per batch |
| `POST_DELAY_SECONDS` | `3` | Pause between posts inside a batch (avoids rate limits) |
| `POLL_SECONDS` | `30` | How often the scheduler looks for a due destination (30 is enough, fixed times are minute-exact) |
| `FAIL_ALERT_AFTER` | `3` | DM the admins after this many failed sends in a row for one destination |
| `BATCH_TIMEOUT_MINUTES` | `20` | A batch of one destination is cut off after this long, so the others are never blocked |
| `DEFAULT_BUTTON` / `DEFAULT_FOOTER` | – | Button (`Text \| link`) / footer used until `/setbutton` / `/setfooter` is run |
| `TIMEZONE` | `Asia/Kolkata` | Timezone for quiet hours |
| `QUIET_START_HOUR` / `QUIET_END_HOUR` | `0` / `7` | No sending from 00:00 until 07:00 (set both equal to disable) |

## Destinations: channels AND groups
The source channel (`SOURCE_CHANNEL_ID`) is never a destination: the bot only collects posts from it.
Posts can go to channels, groups and supergroups (including a specific **topic** of a forum group).

**Add**
- **Easiest:** add the bot with an account listed in `ADMIN_IDS` — channel: as admin with *Post messages*; group: as a member. It registers itself and messages the admins. (If someone else adds the bot, it is ignored, so strangers cannot make it post in their groups.)
- **Many at once:** `/addmany` and paste all IDs / @usernames in one message, one per line (optional `interval=200`). The bot must already be in each chat; it reports what was added and what failed.
- **Inside a group/topic:** send `/addhere` (optional minutes). Posts go to that topic. If the command is not delivered, use `/addhere@YourBotUsername` or make the bot admin.
- **By ID/username:** `/addchannel -1001234567890`, `/addchannel @name`, optional minutes and `topic=ID` (e.g. `/addchannel -1001234567890 200 topic=7`).

**Remove**
- `/removechannel` -> tap the chat -> confirm, or `/removehere` inside a group, or `/removechannel CHAT_ID`.
- **Automatic:** if the bot is removed, demoted, loses the permission to post, or the chat/topic is gone, the destination is removed immediately. No retries; the admins get one notice. A group upgraded to a supergroup keeps its schedule (ID is moved automatically).

## Manage
- `/channels` — all destinations, interval, batch size, pending posts, next run
- `/setinterval CHAT_ID|all | MINUTES` — wait between batches
- `/setbatch CHAT_ID|all | POSTS` — posts per batch (default `BATCH_SIZE`)
- `/pause` / `/resume` `CHAT_ID|all` — stop/restart a destination without removing it
- `/sendnow CHAT_ID|all` — start a batch right away (quiet hours still apply)
- Reply to a post with `/broadcast` — send it to every destination now
In a group, `/pause`, `/resume`, `/sendnow`, `/setinterval 200` and `/setbatch 3` work without an ID.

## Automatic recovery after a reset or redeploy
Telegram does not let a bot list the chats it belongs to, so the bot needs a starting point. Set these **once** in Railway → Variables (`/railway_vars` prints the exact values):
- `BACKUP_CHANNEL_ID` — your backup channel. The bot keeps an up-to-date snapshot **pinned** there (needs the *Pin messages* admin right). After any reset, on start it reads that snapshot and restores sources, destinations, intervals, footer/button/times, admins and the post list by itself. It is still admin in the channels, so **nobody has to remove and re-add it**.
- `DESTINATION_CHAT_IDS` — optional extra safety: these chats are re-checked at every start and added automatically if the bot can post there.

Also: `/detect` runs the search on demand (`/detect -100…` to check specific IDs). If the bot sees activity in a channel/group it belongs to but that is not set up, it asks the admins with buttons (destination / source / ignore).
The bot never overwrites a snapshot it has not loaded, and never saves an empty state over a good one.

## Backup and restore (if the bot or Railway project is lost)
Two layers protect you:
1. **Backup channel** — a private channel (bot is admin) that holds a copy of every post. Telegram stores it permanently, so it survives the bot, Railway and even the source channels.
   - `/setbackup -100…` sets it. New posts are copied there automatically; `/backup` copies everything that exists now (runs in the background, ~20 posts/min; `/job` shows progress, `/stopjob` stops it, run `/backup` again to continue).
   - If an original post disappears (source channel deleted, bot removed from it), the bot silently switches to its backup copy.
2. **Backup file** — `/export_backup` sends a `scheduler-backup-….json` file with your sources, destinations, intervals, footer/button/times, admins and the post list. It is also sent **every day to the owners** (`AUTO_SNAPSHOT_HOURS`). Keep the latest one.

**Rebuild after a disaster**
1. Deploy the bot again (new token is fine) and make it admin in the backup channel, sources and destinations.
2. Send the backup file to the bot, reply to it with `/import_backup` (owner only). Everything comes back; destinations where the bot is not admin yet are listed.
3. Without a file: `/setbackup -100…` then `/restore_posts` ranges (below).

**Re-post everything into a channel** (e.g. a new, empty channel): `/restore_posts @newchannel` posts every backed-up post, oldest first. `/restore_posts @newchannel FIRST LAST` uses message IDs of the backup channel (works without a database), `/restore_posts all` goes into every destination. Restored posts are plain copies without footer/button/times.

Notes: the bot cannot read a channel's old posts by itself, so a post is only protected once it is in the backup channel. A backup file can hold about 50,000 posts (Telegram's 20 MB limit for bot downloads).

## Multiple sources
- Sources: set `SOURCE_CHANNEL_IDS` (comma separated) or use `/addsource -100…` (bot must be admin there), `/removesource`, `/sources`. New posts of every source are collected automatically and sent in the random rotation (no repeats until all were used).
- Old posts are not imported: the library holds the posts the bot saw while it was in the channel (plus any post an admin forwards to the bot, which is queued for one destination). A backup channel (`/setbackup`) and `/restore_posts` protect what is already in the library.

## Counts and alerts
- `/stats` — library size per source, and per destination: sent in 24h, used, remaining, pending, cycles.
- **Low-post alert** when `LOW_POST_THRESHOLD` (default 10) unused posts are left; **all-posts-used alert** when every post has been sent and repeating starts.
- **Daily report** to the admins at `DAILY_REPORT_HOUR` (default 08:00, `-1` = off). Each destination is listed with its name **and chat ID**.

## Footer, button and fixed times
- `/setfooter all | text` or `/setfooter CHAT_ID | text` — added under every post (text posts and captions). Use `-` as text to switch it off for one destination. `/clearfooter`, `/branding`.
- `/setbutton all | Join Channel | https://t.me/yourchannel` — an inline button under the **last post of every batch** (the bot adds it after the batch). Up to 3 buttons: `/setbutton all | Text 1 | link 1 | Text 2 | link 2`. One destination: use its chat ID instead of `all`; switch it off there with `/setbutton CHAT_ID | -`. `/clearbutton all|CHAT_ID`. Buttons the source post already has are kept.
- `/settimes all | 09:00,14:00,21:00` — post at fixed times (24-hour, `TIMEZONE`) instead of every N minutes. At each time one batch is sent (`/setbatch`). Different times per destination: `/settimes CHAT_ID | 09:00,21:00`; back to the interval for one destination: `/settimes CHAT_ID | -`; `/cleartimes all|CHAT_ID`. In a group, `/settimes 09:00,21:00` works without an ID. If a time falls into the quiet hours, the batch is sent when they end. `/channels` shows the times.

## Send now
`/sendnow all` or `/sendnow CHAT_ID [posts]` sends immediately **even during quiet hours** and also un-pauses.

## Admins
Owners (`ADMIN_IDS`) can run `/addadmin USER_ID` (or reply to the person's message), `/removeadmin USER_ID`, `/admins`. Added admins can use everything except managing admins. A person finds their user ID by sending /start to the bot.

## How posting works
1. A new source post is given to **one** destination (true round-robin).
2. Each channel sends its pending posts first, in order.
3. When its queue is empty it picks random posts it has not sent yet in the current cycle. After every post has been sent, a new cycle starts (never the same post twice in a row).
4. After a batch, the channel waits its interval (or until its next fixed time, `/settimes`). Nothing is sent during quiet hours.
5. If a source post was deleted, it is removed from the library automatically.

## Limitations
- Albums are handled as separate messages, not as grouped albums.
- Edited source posts are not re-synced.
- Protected content cannot be copied.
- One destination per chat (a forum group can target one topic).
- Never commit bot tokens; use Railway Variables.

## Failure alerts
When a destination fails several times in a row (`FAIL_ALERT_AFTER`, default 3: network errors, rejected posts, permission checks that cannot finish), every admin gets a DM with the chat, the number of failures and the last error; a reminder follows at most every 6 hours, and the counter resets after the next successful batch. If the bot is removed or loses the right to post, the destination is dropped and the admins are told as before. Admins must have opened the bot once (send it /start), otherwise Telegram does not let it message them.

## Multiple bots in one Railway deployment

One Railway service runs several independent bots. Set `MULTI_BOT_CONFIG` in Railway Variables to a JSON array, one object per bot. Leave it empty to run a single bot with the normal variables.

**Minimum per bot: only a name, the token and your own Telegram user ID.** Channels, groups and extra admins are all managed from inside the bot (next section), nothing else has to be in Railway.

**Setup:** add a Volume mounted at `/data` (otherwise every database is lost on redeploy), then paste this with your values (add or remove blocks for 3, 4, 5 ... bots):

```json
[
  { "name": "bot1", "token_env": "BOT1_TOKEN", "admin_ids": "123456789" },
  { "name": "bot2", "token_env": "BOT2_TOKEN", "admin_ids": "123456789" },
  { "name": "bot3", "token_env": "BOT3_TOKEN", "admin_ids": "123456789" },
  { "name": "bot4", "token_env": "BOT4_TOKEN", "admin_ids": "123456789" }
]
```
and add the tokens as variables `BOT1_TOKEN` ... `BOT4_TOKEN` (or write `"token": "123:AAA..."` directly). `source_channel_ids`, `destination_chat_ids`, `backup_channel_id`, `button`, `footer`, `settings` are all optional extras, shown below.

## Everything from inside the bot (no Railway variables)
Open each bot in Telegram (with the account whose ID is in `admin_ids`), send `/start`, then `/setup` - it shows what is missing and the next command.
- **Source channels:** make the bot admin there, then `/addsource -100…` (several at once: one ID or @username per line). `/sources`, `/removesource -100…`.
- **Destinations:** add the bot as admin (Post messages) with your account and it registers itself, or `/addmany` and paste many IDs, or `/addchannel`, `/addhere`. Remove: `/removechannel`.
- **Admins:** `/addadmin USER_ID` (or reply to the person's message), `/removeadmin USER_ID`, `/admins`. Added admins can do everything except manage admins. The first owner(s) come from `admin_ids` (one time, so strangers can never take over a bot).
- **Backup:** `/export_backup` sends the whole bot (sources, destinations, intervals, button/footer, admins, post list) as a file; it is also sent to the owners automatically every day. Restore: send the file to the bot and reply `/import_backup`. `/setbackup -100…` keeps a copy of every post in a private channel and a pinned snapshot there.
- All of this is stored in that bot's database in `/data`, so it survives redeploys.
- Tip: if you ever lose the Volume, the daily backup file + `/import_backup` brings everything back. Putting `"backup_channel_id"` in the config as well lets the bot find its pinned snapshot by itself.

Each bot is separate: do the setup in every bot you run.

| Field | Meaning |
|---|---|
| `token` or `token_env` | Bot token, or the name of a separate Railway variable that holds it (keeps tokens out of the JSON) |
| `name` | Short label shown in the logs and `/health`. Also decides the database file: `/data/bot_<name>.db`. Without a name the file is `/data/bot_<number>.db`, so **do not reorder bots without a name** |
| `admin_ids`, `source_channel_ids`, `destination_chat_ids`, `backup_channel_id` | Text with commas or a JSON list |
| `database_path` | Own database file (default as above). Never share one between bots |
| `button`, `footer` | Default button / footer for this bot (used until you set one with `/setbutton` / `/setfooter`; a command always wins) |
| `settings` | Per-bot override of any variable from the table above (`POLL_SECONDS`, `TIMEZONE`, `BATCH_SIZE`, `QUIET_START_HOUR`, ...) |
| `enabled` | `false` switches a bot off without deleting its entry |
| `max_memory_mb` | Optional: restart this bot if it ever uses more memory than this |

**What keeps the bots from hurting each other**
- Every bot is its own process with its own token, database and settings. A crash, freeze or Telegram ban of one bot does not touch the others.
- A crashing bot is restarted after 5 s, 10 s, 20 s ... up to 5 minutes (it resets after 2 stable minutes), so it cannot burn CPU or hammer Telegram.
- A bot whose token Telegram rejects is switched off and reported in the log; the others continue.
- A frozen bot (running but not working) is detected by a heartbeat and restarted.
- A wrong entry (bad token format, duplicate token, duplicate database, invalid JSON object) is skipped with a clear log line; the other bots start normally.
- One slow destination cannot block its bot forever: a batch is cut off after `BATCH_TIMEOUT_MINUTES` (default 20).

**What keeps the bill low**
- The heavy libraries are loaded once and shared by all bots (they are forked from the runner), instead of once per bot.
- `MALLOC_ARENA_MAX=2` in the Dockerfile stops the memory graph from creeping up; SQLite settings were made cheaper.
- Nothing polls faster than needed (`POLL_SECONDS` 30). Use `/health` (per bot) to see its memory use.

**Runner variables (all optional):** `RESTART_MIN_SECONDS` 5 · `RESTART_MAX_SECONDS` 300 · `STABLE_AFTER_SECONDS` 120 · `HEARTBEAT_TIMEOUT_SECONDS` 300 · `START_STAGGER_SECONDS` 2 · `MAX_BOT_MEMORY_MB` 0 (off) · `MULTI_BOT_PRELOAD` 1 (set 0 to turn memory sharing off).

## Button under the last post of a batch
`/setbutton all | Join Channel | https://t.me/yourchannel` (or one chat ID instead of `all`) puts the button under the **last post of every batch**. It is now sent together with that post, in one step. If the last chosen post turns out to be deleted, the button moves to the next post that is sent; if the batch ends early, it is added to the newest post. The post's own buttons stay and the schedule button goes below them. Set it per bot with `/setbutton`, or in `MULTI_BOT_CONFIG` with `"button"`.

## Health
`/health` shows memory, uptime, database size and when the scheduler last ran for that bot.

## Troubleshooting: "nothing is posted, pending 1"
Symptom in `/stats`: `sent 24h: 0 · pending 1`, and the log shows no error. Cause: the next post in line comes from a source channel this bot cannot read (the bot was removed there, the source was removed with `/removesource` but its posts stayed in the library, or a backup with another bot's posts was imported). Older versions kept retrying that one post forever and so blocked the whole destination. Now that post is skipped (log line `its source ... cannot be read by this bot; skipping it`), everything else keeps going, and the admins get one warning per source (at most every 12 hours).
To clean up: `/sources` shows posts per source; `/purgeposts -100…` deletes all library posts of a source the bot cannot read, or add the bot back to that channel as admin and `/addsource` it again.

## Channels and groups
Destinations can be **channels, groups, supergroups and forum topics**. Channel: add the bot as admin with "Post messages" (it registers itself, or `/addchannel`). Group: add the bot (it needs permission to send messages), then send `/addhere` inside the group (inside a topic to post into that topic only), or `/addchannel -100… topic=ID`. Sources are channels (the bot must be admin there).

## For developers
aiogram runs the first handler whose filters match, so every command handler must be written above the catch-all handlers (`F.chat.type == "private"` and the group one). Check it with `python tools/check_handlers.py` after adding a command.
