# Factotum

A self-hosted task triage service. Recordings (Plaud), course deadlines (Canvas), email
(Mailbird) and your calendar go in; a short, honest task list comes out, kept short by rules
rather than by willpower. Claude does the judgment work (filing a recording, extracting real
commitments, reading email context, drafting replies); Python does every write.

- **SPEC.md** — the full design: why, principles, architecture, data model, lifecycle rules,
  inputs, outputs, Claude runs, UI, reminders, deployment, migration, build order.
- **docs/SETUP.md** — getting a machine ready: WSL2 + systemd, Plaud CLI, Mailbird MCP,
  Cloudflare tunnel + Access, the app's notifications, Notion integration, Google Calendar credentials.
- **REPO_RETIREMENT_AND_NEW_REPO_INITIALIZATION.md** — how this repo takes over from
  `nthPerson/plaud-sync`, phase by phase.

## Status

All six phases are built (SPEC.md §14): store, scoring, lifecycle, the one-time Notion import with
its dry-run report, undoable batches, the command grammar, the API and the tabs; the automations
(reminders with action buttons, the daily review push, the expire pass, the morning brief
over SMTP, the Google Calendar, Canvas, mail and Notion-mirror sweeps); the Plaud port (IMAP
trigger, `plaud` CLI fetch, one headless Claude run per recording whose JSON Python applies); the
mail sweep over Mailbird's MCP (read-only: replies flip Waiting tasks, sent mail closes reply
tasks, invitations and confirmations become evidence); the Canvas sweep; the morning planner,
whose verdict and proposals lead the brief; Chat: one streamed headless run per turn over the
`factotum mcp` server (tasks read-only, mail read plus drafts, calendar, Plaud, Slack and Discord
reads), proposals you stage into the tray, "Search related emails" and "Draft reply" on every row,
a prompt field on the Review card; and phase 6: the one-way Notion tasks mirror, the two Claude
Code skills on the same server (a skill stages a batch the tray applies), the server over HTTP
behind a bearer token, and a phone layout; then the Slack mention sweep (@-mentions of you become
Review items), Discord forums and threads, and the claude.ai / Claude Desktop connector (Factotum
is its own OAuth server for `/mcp`; the consent page lives behind Cloudflare Access), which can
read your tasks and, as you choose in Settings, stage changes for your Apply or create and edit
tasks directly (every call an undoable batch). Retiring the
old Notion pages and plaud-sync is a checklist in docs/SETUP.md §15.

Since 2026-11-11 tasks can be linked: a step is part of a goal, a task waits on another, two rows are
the same task and merge. Links show as badges, order Today and come from you (by hand, in a recording, in
Chat) or as suggestions you confirm. When a linked task is closed or changes, a ripple (one light Claude run,
about 3 cents) brings the tasks linked to it up to date, every rewrite undoable from History. The page
installs as an app on a phone or a desktop, updates itself, and sends reminders and the review nudge
as its own notifications (the only sender since ntfy was removed on 2026-12-11), with the Review count on its icon.

## Quick start

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m factotum serve                     # http://127.0.0.1:8750, on the starter settings: inputs, outputs, notifications and scheduled paid runs off; ripples and filing on (a few cents, after something you did)
cp config/factotum.example.yaml config/factotum.yaml   # make it yours: projects, addresses, the integrations you use
cp .env.example .env                                   # only the secrets of the integrations you switch on (docs/SETUP.md)
.venv/bin/python -m factotum effective                 # what each switch is and where it comes from
.venv/bin/pytest -q -p no:cacheprovider -rf -n 8      # offline, in parallel (pytest-xdist; about five minutes, 5000 tests); a plain .venv/bin/pytest runs it in one process (over twenty minutes)
```

Moving from a Notion tasks database is `import-notion --dry-run` (a report, writes nothing), then
`import-notion --apply` (docs/SETUP.md §5).

## Adapting it to your own workflow

Until `config/factotum.yaml` exists, Factotum runs on `config/factotum.starter.yaml`: no name, no
addresses, three generic projects, every input, output, notification and scheduled paid Claude run off,
and two small runs on (ripples and filing: a few cents each, only after something you did, undoable);
the app says so with a banner. `config/factotum.example.yaml` is the reference: every key,
explained, with placeholders to replace. Everything person-specific is in two files:
`config/factotum.yaml` (projects and weights, which inputs and outputs are on, reminder times,
Notion database ids and property names, Canvas course map, email allow/deny) and `.env` (every
secret). The Settings tab overrides the lifecycle and notification values and manages email
accounts; it names the config file so you know where the rest lives. Each input and each sink can
be turned off; with Notion off, Factotum is a standalone SQLite task list with a web UI.

## Layout

```
factotum/            the service
  config.py          yaml + .env + Settings-table overrides
  db.py              schema (SPEC.md §4) and helpers
  scoring.py         deterministic score / priority
  lifecycle.py       tiers, fade, last call, review queue, import classifier
  commands.py        the `done 389 392` grammar
  batches.py         the one write path, with undo
  api.py             FastAPI routes + static UI + /r/<token> reminder actions
  scheduler.py       the 30 s tick: reminders, review push, expire, brief, calendar sweep
  reminders.py       firing, repeats, action tokens        app_push.py  the app's own notifications
  brief.py           the morning brief (SMTP)              gcal.py    Google Calendar auth, events, sweep
  importers/         notion_tasks.py (one-time migration)
  sinks/             notion_mirror.py (one-way task mirror)
  web/               index.html, app.css, app.js
config/              factotum.starter.yaml (the fallback), factotum.example.yaml (the reference)
deploy/              factotum.service (systemd, WSL2)
docs/                SETUP.md
tests/               pytest, offline
```
