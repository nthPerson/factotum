---
name: factotum-ops
description: Operate and troubleshoot the Factotum service (the task system that replaced plaud-sync) — the systemd unit, the scheduler and its sweeps (mail, Canvas, calendar, Notion mirror, links), the morning brief and planner, ripples and filing, reminders through the app's own notifications, the Plaud trigger, headless Claude runs and their cost, config keys and secrets, the Log tab. Use for "is Factotum running", "why didn't the brief arrive", "the reminder didn't fire", "what did the planner do", restarting after a deploy, checking a connector, and adjusting intervals or budgets.
---

<!-- skill-version: 2026-12-11 -->

# Factotum — ops

One service on the always-on machine: `factotum.service` runs the API, the UI and the scheduler
thread from the Factotum checkout (the unit's `WorkingDirectory`) with `.venv/bin/python` (never system Python). The repo's
`CLAUDE.md` is the authoritative short reference; `docs/SETUP.md` is the host setup; `SPEC.md`
the design. Read those before changing anything.

## First look

```bash
systemctl status factotum --no-pager | head -5
journalctl -u factotum -n 30 --no-pager
```

Then the Log tab (http://127.0.0.1:8750/log or the public hostname): every automation that did
something, and every Claude run with its cost, is a row in `runs`; batches with every field change
and an Undo are above it. Through the `factotum` MCP server, `task_get` shows one task's history.

## Checks, in the order they usually fail

```bash
cd ~/factotum                                 # the checkout: the unit's WorkingDirectory
.venv/bin/python -m factotum claude-check     # the headless login (a dead refresh token dies in 400 ms, exit 1)
.venv/bin/python -m factotum plaud-check      # the plaud CLI and the trigger mailbox
.venv/bin/python -m factotum mail-check       # Mailbird reachable (Windows side, mirrored networking), accounts vs monitored
.venv/bin/python -m factotum canvas-check     # Canvas items vs rows
.venv/bin/python -m factotum calendar-check   # Google token
.venv/bin/python -m factotum chat-check       # the MCP server over a pipe + one haiku run through it (~$0.002)
.venv/bin/python -m factotum slack-check | discord-check   # when those sources are configured
.venv/bin/python -m factotum sweep slack      # one mention sweep now (also mail | canvas | calendar)
# every sweep plus the planner at once: Refresh on the Today tab (POST /api/summary/refresh; the scheduler runs it, a `refresh` row in the Log says what each did)
.venv/bin/python -m factotum connectors       # the claude.ai / Desktop connectors behind /mcp; --arm before approving a new one, --revoke ID
.venv/bin/python -m factotum mirror --dry-run # rows the Notion mirror would push
.venv/bin/python -m factotum tick             # one scheduler tick — ONLY with factotum.service stopped: two schedulers on one DB send the brief twice and fire reminders twice
.venv/bin/python -m factotum effective [KEY …] [--as-before]   # each switch's value and where it comes from (settings, file, default); reads only
.venv/bin/python -m factotum links-check      # what the link detectors would suggest now; reads only, never migrates
.venv/bin/python -m factotum sweep links      # one link-detector pass now (free); writes cards
.venv/bin/python -m factotum ripple ID [--dry-run]     # one ripple from Task-ID now (a real run, ~$0.03); --dry-run prints it and writes nothing
.venv/bin/python -m factotum file-task ID [--dry-run]  # one filing run for Task-ID (a real run, ~$0.04); --dry-run prints the JSON and stores nothing
.venv/bin/python -m factotum add "text" [--dry-run]    # a task by hand, as the New task line (#project ~effort ! a date, after N, under N); --dry-run shows how it would be filed
.venv/bin/python -m factotum find "words or 412"       # any task, open or closed, by number or words
.venv/bin/python -m factotum search "words" [--fuzzy] [--status open done] [--project NAME] [--date-field due|created|closed|changed --from D --to D] [--only hard linked …]   # the Search tab's search; reads only
```

Every subcommand but `effective` and `links-check` runs the database's migrations first: from a new
checkout while the old service is still up, run only those two (docs/SETUP.md §18 is the deploy order).

## Things that bite (dates are when they were learned)

- **Restart only when no Claude run is in flight**: `systemctl status factotum --no-pager` (a running
  `claude` child shows under the service) or `pgrep -af 'claude -p'` (prints nothing when idle). The
  journal shows only the Plaud trigger's runs, not a ripple, a filing, the planner, the summary, mail
  triage or a chat turn. A restart mid-run loses that recording, filing or chat turn and pays a ripple twice.
- **"Ripples and filing wait: …"** in Settings → Claude means Claude cannot run on this machine: the
  `claude` program is missing (or `claude.binary` does not point at it) or it is not signed in. The Log
  has one failed row a day for each, what was waiting is set aside (not retried), and the next run that
  succeeds clears the line. `claude-check` says which; sign in with `claude` in a terminal.
- **The brief is "at or after HH:MM, once a day"**: a deploy after 06:30 sends it immediately.
  Two briefs in a morning means two schedulers (or the old lark-server timers) were alive.
- **"database is locked" on Apply** (2026-11-01) means a scheduler branch left a transaction open;
  the fix is always a missing `conn.commit()` in `scheduler.py`, never a longer timeout.
- **Headless runs see no hooks or skills** (`--setting-sources ""`): a run that behaves as if it
  loaded your settings is being started some other way.
- **A chat run whose MCP server failed still "succeeds"**: `system/init` says
  `{"name": "factotum", "status": "failed"}` and the model answers from nothing. `chat-check`
  reproduces it; the cause is usually `PYTHONPATH` or a print to stdout before the protocol starts.
- **`cp data/factotum.db` is stale** (WAL): copy with `sqlite3.Connection.backup` or `VACUUM INTO`.
- **Reminders go out only as the app's own notifications** (ntfy was removed on 2026-12-11): a reminder waits,
  pending, until a device has notifications on (Settings → Notifications); the service sends at fire time.
- **A plaud_note link may hold a Plaud id, not a Notion page** (2026-11-02): the mirror once pushed
  one into the Notes relation and Notion 404'd three rows. `mirror --task 395 396 397` re-pushes
  named rows once the cause is fixed; `mirror --all` is the heavy alternative.
- **The consent page says "not expecting a new connector"**: tap "Allow a new connector" in Settings →
  Connections first (10 minutes), then retry from claude.ai. A consent page nobody asked for is Deny.
- **A reminder notification's tap opens the task**; its Done and Snooze buttons are the reminder's own links
  (`/r/<token>`, good for 24 hours, behind the sign-in). An old ntfy notification still on a phone keeps working.

## Where a setting lives

| Changing… | Where |
|---|---|
| review time, fade days, sweep intervals (Slack too), planner on/off, chat budget, ripples and filing on/off (and the ripple's quiet period, hourly cap, budget and model), suggested links a day, sources and sinks on/off, the connector on/off, arming and revoking connectors | Settings tab (stored in the DB; saves on change) |
| the app's notifications on each device, the count on the app icon | Settings → Notifications; each device turns the app's notifications on there for itself ("Turn on notifications on this device", then "Send a test") |
| the Access team and AUD tag the consent page verifies, the callback allowlist, token lifetimes | `config/factotum.yaml` `server.oauth` (docs/SETUP.md §16) |
| projects, weights, Canvas course map, mail allow/deny, Notion property names, Slack workspaces, Discord servers | `config/factotum.yaml` |
| tokens and passwords (Notion, Mailbird, Canvas, SMTP, IMAP, Slack, Discord, the MCP route) | `.env` — never print its values |
| models, budgets, timeouts per run kind | `config/factotum.yaml` `claude:` (the chat budget also in Settings) |

Person-specific facts never go in a `.py` file; that is a bug, not a shortcut.

## Costs

sync-file ≈ $0.15 per recording, planner ≈ $0.10–0.30 a run (each morning, and each Refresh on the
Today tab), the Today summary's automatic rewrite ≈ $0.18 each on sonnet, at most one per ten minutes and only
while it is stale (kind `today-summary`; Settings → Claude turns it off or spaces it out), mail triage
≈ $0.14 per batch of 15 messages and only when there is new mail (kind `mail-triage`; Settings →
Inputs → Tasks from mail), a ripple ≈ $0.03 a run (Sonnet, no tools, at most `claude.ripple.hourly_cap` runs an
hour; kind `ripple`; Settings → Claude → Ripples), filing ≈ $0.04 a task added by hand with only a name
(Sonnet, no tools; kind `filing`; Settings → Claude → Filing a task you add), a chat turn $0.05–0.20,
chat-check $0.002. Ripples and filing are on by default (each runs only after something the user did and
is undoable); every scheduled paid run is off until switched on. A run kind the config names no budget for
gets the example's (filing $0.10, ripple $0.30). `GET /api/stats` reports the last 7 days; the Log tab shows each run.

## Task stats (2026-11-26 to 2026-11-27): the jobs, the switches, what they cost

Everything here is in the Log like any other job; `python -m factotum effective KEY` (read-only) says a
switch's value and where it comes from. The release sections of `docs/SETUP.md` §18 hold each one's
checks and back-out.

| Job (the Log's kind) | When | What it does, and its off line |
|---|---|---|
| `stats_snapshot` | nightly, at `lifecycle.expire_time` | one row of the day's counts for the Stats tab; free; always on |
| `followups` | every 5 minutes | makes Review's questions about closed tasks ("how long did it take", "why did it go", "is this tag right"); free; a Log row only when it made one. Off: `stats.time.ask: false` (the time question), `review: { followups: { tag_per_week: 0 } }` (the tag question) |
| `tags` (runs of kind `tagging`) | about 15 minutes after a task arrives | one small run gives it a kind of work, skills and signals; ≈ $0.03 to $0.06 a run; at most 6 runs an hour, and both queues rest for the day after 3 failures or $0.50. On when absent: `claude.tagging.enabled` (Settings → Stats) |
| `highlights` (runs of kind `highlight`) | after a multi-step task is finished in a project shown by name, or on a tap | drafts one sentence, shown nowhere until approved; ≈ $0.03 to $0.04 a draft; at most $0.60 a day for the queue and the taps together. On when absent, but it runs only once a project has `public: detail` or `resume: detail`: `claude.highlights.enabled` (Settings → Stats) |
| `stats_stale` | daily, at `notify.review_time` | one notification when the published page is old and its numbers changed; nothing without `stats.publish.folder` and a Publish. Off: `stats.publish.remind: false` |

The public page and the resume export never run by themselves. Which projects they show is ONLY in
`config/factotum.yaml` (`taxonomy.projects[]`: `public:` and `resume:`, each `detail`, `aggregate` or absent),
read at start, so a change needs a restart. Publish (Stats → the public page's preview, two taps) writes
files into `stats.publish.folder` and nowhere else; Factotum never runs `git`; Log → What left has a row
for each Publish and Download. A refused preview says why on the page (to the owner only). Read-only
commands for a look: `python -m factotum stats`, `stats --resume [--from D --to D]`, and
`stats --bundle DIR` (a marked check build into an EMPTY folder outside any git clone). Paid, and they
migrate, so never from a new checkout against the live database: `tag --sample`, `highlight TASK_ID`.

## The Calendar tab (2026-11-28)

The tab only reads: `GET /api/calendar` draws what Factotum keeps and never calls Google. What it keeps
comes from two jobs, both only while `sources.calendar.enabled` is on (it is the off line for both), both
free (Google's API, no Claude run), both in the Log like any other job.

| Job (the Log's kind) | When | What it does, and its bound |
|---|---|---|
| `calendar_keep` | once a day: the first scheduler tick of the owner's day, and the first tick after a restart when it has not run that day | one wide read of Google Calendar into `calendar_events`, from `sources.calendar.keep_days_back` (90) days back to `sources.calendar.keep_days_ahead` (370) days ahead, both file-only keys; then deletes events that ended more than 400 days ago and records the days kept (`state.calendar.kept`, which the tab's note reads). Its Log line holds counts and days, never a title. Once a day; after a failure it is tried again at a tick an hour later |
| `calendar_sweep` | every `sources.calendar.sweep_minutes` (30; Settings → Inputs) | as before (passed events, the look-ahead), and now also stores what it fetched in `calendar_events` |

Until the first `calendar_keep` has run, the tab shows only what the sweeps stored (about two weeks ahead).
A change to the two keep keys needs a restart and takes effect at the next day's run.

Review aloud, the assistant, hand-offs and passkeys came between this skill's first version and these;
their checks are in `docs/SETUP.md` §18's release sections and `docs/conventions/`, not repeated here.

## Schema versions and backups

The database carries a schema version (`PRAGMA user_version`). A data migration runs at start-up (and
at any subcommand but `effective` and `links-check`), and writes a backup to `data/backups/` with the
SQLite backup API first only when it will change data (migration 1: only when the import's `task`
links are still there to convert). A backup of your own uses the same API (docs/SETUP.md §18), never
`cp`, and keeps `data/push-keys.json` with it: the app's notifications are bound to that key pair, and
without it every device has to turn them on again.

## What this skill may do

Read anything above and explain it. Edit `config/factotum.yaml` or the Settings tab when the user
asks. Restart the service when the user asks and no run is in flight. Never edit `.env` values
into a message, never run two `serve` processes against one database, and never bypass
`batches.apply` to change a task (the `factotum` MCP server's `stage_changes` stages a batch for
the user's tray; `sqlite3` by hand is not a write path).
