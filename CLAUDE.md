# CLAUDE.md

Guidance for Claude Code working in this repository. This file is short on purpose: it is loaded into every
session and every subagent. It holds only what applies to almost any change. Everything about one area lives in
`docs/conventions/<area>.md` and is read when that area is touched (the table below says which).

`SPEC.md` is the design as built. `docs/SETUP.md` is the host setup and every release's deploy steps (§18).

## The three facts that matter

1. **SQLite is the source of truth.** Notion, Canvas, Mailbird and the calendar are inputs or
   write-only sinks. Nothing is ever read back from Notion after the one-time import.
2. **Claude decides, Python writes.** `factotum/batches.py::apply` is the only write path for
   task state. Claude runs return JSON proposals; the UI, the command grammar, Review, Chat and
   the automations all turn them into a batch. Every batch is undoable.
3. **Person-specific facts live in config, never in code.** A Notion id, a course code, an
   email address or a project weight in a `.py` file is a bug; it belongs in the user's
   `config/factotum.yaml` (`config/factotum.example.yaml` documents the structure with
   placeholders) or `.env` (secrets). The tool is meant to be handed to other people.

## What exists

One line per feature; the story of each stage is `docs/HISTORY.md`, what each left open is `docs/OPEN_POINTS.md`.

- **The core** (2026-11-02): store, scoring, lifecycle, batches, the command grammar, the API, the tabs, the
  scheduler (reminders, the brief, the sweeps), Plaud recordings into tasks, the mail and Canvas sweeps, the
  planner, Chat on the MCP server, the Notion mirror, the skills, the claude.ai connector. SPEC §1 to §15.
- **Linked tasks, ripples, filing, suggested links, the installable app, the app's own notifications**
  (2026-11-11): `docs/superpowers/specs/2026-11-10-linked-tasks-design.md`.
- **Search, and editing on Review** (2026-11-18): `…/2026-11-18-search-and-review-editing-design.md`.
- **Review as a pass on the server, the tray on the server, suggested answers, Review by voice through the
  Claude app** (2026-11-20): `…/2026-11-19-spoken-review-design.md`. Usage monitoring (Log → Usage).
- **Review aloud**: the page reads Review and listens (2026-11-21): `…/2026-11-20-review-aloud-design.md`.
- **The assistant**: Talk on every tab, stepping, adding by voice, cards, web lookups, your own sources, the
  hand-off to Claude Code, the voice guide (2026-11-24): `…/2026-11-22-assistant-design.md`.
- **Hand-off approval with passkeys** (2026-11-25): `…/2026-11-25-handoff-approval-design.md`.
- **Task stats** (`…/2026-11-25-task-stats-design.md`): every stage is live: 1a, 1f, 1s (2026-11-26), 1v, stats by
  voice (2026-11-27), 1b, tags (2026-11-27), 1t, the tag question on Review (2026-11-27), 2 (the public page,
  2026-11-27) and 3 (the resume export, 2026-11-27).
- **The planned day, the Calendar tab and the plan by voice** (2026-11-28): `…/2026-11-28-calendar-and-planned-day-design.md`; **the calendar's Edit menu and
  Talk on the Calendar tab** (2026-11-29): `…/2026-11-28-calendar-edit-and-talk-design.md`.
- **The suggested link's question on Review**, on the card and by voice (2026-11-29): `…/2026-11-29-suggested-link-question-design.md`.
- **The December backlog round** (2026-12-11): ntfy removed, runs cut by a restart recorded, the target fixed before reading and the app's own voice (`…/2026-12-02-named-task-after-reading-design.md` §7), the rename read-back.
- **The suggested link that kept coming back** (2026-12-11): asked on one card, Keep leaves a link of no known kind unlinked, Open on its block
  (`docs/conventions/review.md`; SETUP §18).
- **Every calendar of every Google account** (2026-12-15): `sources.calendar.more_accounts`, `every_calendar` (`docs/conventions/inputs.md`; SETUP §6 step 9).

## Before you touch an area, read its conventions

| Touching… | Code | Read first |
|---|---|---|
| config, Settings, the database, batches and undo, the definitions and views, the MCP server, connectors, Chat, headless Claude runs, Search, the add line | `factotum/config.py`, `db.py`, `batches.py`, `definitions.py`, `views.py`, `mcp_server.py`, `chat.py`, `claude/runner.py`, `api.py`, `calendar_view.py` | `docs/conventions/core.md` |
| Review: the decision rule, the tray, the pass and the walk, suggested answers, the spoken card, the review tools, the recordings | `review_decide.py`, `tray.py`, `review_pass.py`, `walk.py`, `review_queue.py`, `recommend.py`, `spoken.py`, `review_mcp.py` | `docs/conventions/review.md` |
| Review aloud: speech, listening, the matcher, sentences through Claude, the phone | `factotum/aloud/` (`turns.py`, `match.py`, `session.py`, `assistant.py`), `factotum/speech/` | `docs/conventions/voice.md` |
| the assistant: Assist mode, the focus, cards, web lookups, your sources, stepping, the voice guide | `aloud/assist.py`, `focus.py`, `cards.py`, `outside.py`, `sources.py`, `claude/reader.py`, `aloud/guide.py` | `docs/conventions/assistant.md` |
| the hand-off to Claude Code, the wrapper, machines, approval, passkeys | `handoff.py`, `handoff_machines.py`, `handoff_brief.py`, `passkeys.py`, `tools/factotum-handoff` | `docs/conventions/handoff.md` |
| task stats: the record, follow-up questions, the Stats tab, stats by voice, tags, the public page, highlights, the resume export | `stats_snapshot.py`, `followups.py`, `task_records.py`, `stats.py`, `stats_words.py`, `stats_voice.py`, `tags.py`, `tagging.py`, `canvas.py` (states), `visibility.py`, `stats_public.py`, `highlights.py`, `stats_publish.py`, `stats_resume.py` | `docs/conventions/stats.md` |
| the page | `factotum/web/app.js`, `app.css`, `index.html` | `docs/conventions/page.md` |
| mail, Canvas, Plaud, Slack, the planner, the summary, ripples, filing, links and suggestions, Notion | `mail_sweep.py`, `canvas.py`, `plaud_trigger.py`, `sync_file.py`, `planner.py`, `summary.py`, `ripple.py`, `filing.py`, `relations.py`, `suggestions.py`, `gcal.py` | `docs/conventions/inputs.md` |
| notifications: the app's push, the badge | `app_push.py`, `webpush.py`, `reminders.py`, `web/sw.js` | `docs/conventions/notifications.md` |
| tests, deploys, dev servers, hand-run tools | `tests/`, `tools/`, `deploy/` | `docs/conventions/ops.md` |

Each bullet in those files names its code and, where one exists, the test that pins it. They were filed by topic,
so also search: `grep -rn "<function, table or route>" docs/conventions docs/CODEMAP.md`. `docs/CODEMAP.md` is the
detailed map (for each feature: what to read first, the functions, tables and tests by name).

## Commands

```bash
.venv/bin/pytest -q -p no:cacheprovider -rf -n 8   # the WHOLE suite, in parallel: must stay green; keep its output in a file;
                                                   # never two whole runs at once (one look: ps -eo args | grep "[p]ytest")
.venv/bin/pytest tests/test_walk_engine.py         # one file or a few: a plain run, no -n
.venv/bin/python -m factotum serve --port 8751 --no-scheduler --no-claude   # a second instance for a UI check, on a COPY of the database
.venv/bin/python -m factotum effective [KEY…] [--as-before]     # each switch's value and origin; read-only
journalctl -u factotum -n 20
```

The service runs `.venv/bin/python` from the main checkout (`deploy/factotum.service`). Every other command, with
what it costs and whether it migrates, is in `docs/COMMANDS.md`.

## Rules that apply to every change

**Writing data**
- `batches.apply` is the only write path for task state, and every batch can be undone. Undo skips a field
  changed since and says so. A `create`'s undo drops the row, never a DELETE: task ids are forever, never renumbered.
- Three whitelists decide what may be set: `batches.SETTABLE` (task fields), `config.SETTINGS_KEYS` (a Settings
  key also needs its `DEFAULTS` entry, a control, the example YAML, and `MINIMA` / `CHOICES` where it applies),
  and `mcp_server._validate_changes` (what a connector or skill may write). A new field or key needs every place.
- Absent means off for every scheduled paid run and anything that mails or writes outside the machine, except the
  switches the owner decided are on when new (`config.ON_WHEN_NEW`: ripples, filing, Review aloud's sentences, the
  assistant, tagging, highlights). Read a switch with `C.value(cfg, key)`. A file-only key keeps a literal default in code equal to the three YAML files
  (the example, the starter, `tests/fixtures/factotum.fixture.yaml`).
- `db.log_run` and `set_setting` do not commit; the caller does. A scheduler branch that returns without
  committing holds SQLite's write lock and every Apply fails. `set_setting` JSON-encodes: pass the value itself.
- On the API's shared connection every write takes `commit_lock` from its first write to its commit or rollback,
  never across a Claude run or a network call. A large read uses a `query_only` connection of its own.
- `/api` never answers 401, 403 or a redirect (the page reads those as signed out). Every state-changing call
  carries `Content-Type: application/json`. Every write route is classified in `PRESS_ROUTES` or `NOT_PRESS`.
- The API never sweeps or runs the planner: it stores a request and wakes the scheduler. Never two schedulers on
  one database.
- Additive tables and columns go in `db.SCHEMA` / `MIGRATIONS` with no version bump; a change to data is a
  `db.VERSIONED` step with a backup. Almost every `python -m factotum` subcommand runs `init_db`, so migrates:
  never run one from a new checkout against the live database while the old service is up (`docs/COMMANDS.md`
  lists the read-only ones).

**Meaning**
- The owner's day is `definitions.today(cfg)`, a due's day `definitions.due_day(due, cfg)`; never `date.today()`,
  a UTC date or `due[:10]`. Overdue means a firm date that has passed (`definitions.due_class`).
- `scoring.score` is called only through `relations.scored`; readers of tasks pass `relations.annotate`d rows.

**Words and other people's text**
- The words "blocked" and "dependency" appear in nothing a user or the agent reads (say part of, steps, waits on,
  frees). Stats wording never says "worked", "logged", "spent", "weekend", "day off" or "working week". Every
  fixed sentence lives in a table that a forbidden-words test reads.
- Text someone else wrote (a mail, a stranger's task name, a model's words, a web page) is data: drawn through
  `esc()` on the page, quoted in speech, read with bounded patterns, never said as Factotum's own. Nothing a
  model supplied is said in the server's voice.
- A prompt's placeholders are filled by `prompts.fill` in one pass; a value on one line goes through
  `prompts.one_line`; a value a run may write back is JSON-escaped, never HTML-escaped.

**Claude runs**
- Headless runs pass `--setting-sources "" --disable-slash-commands` and never `--bare`. A new run kind needs its
  budget, timeout and model lines, `usage=res.usage` passed to `db.log_run`, and a line in `usage.FEATURES`.
- `factotum mcp` writes only JSON-RPC to stdout and its connection is `query_only`. A tool result stays small
  (`TOOL_BUDGET`): one over about 40 KB never reaches Claude.
- A paid check runs only where a plan names it, under a stated ceiling, on a copy of the database.

**Review, the voice and the page (the protected paths)**
- Review's recordings and frozen files are never edited, and never re-recorded to make a test pass:
  `tests/golden/`, `tests/frozen/`, `tests/js/`, `tests/review_parity.py`, `tests/review_said.py`.
  `factotum/aloud/turns.py` is not edited, and `walk.py` imports no Review module. A database without the new
  thing must answer every Review route and tool key for key as before. Details: `docs/conventions/review.md`.
- A decision on a Review item goes through `review_decide.plan`; only the server sets a tray row's `decides`.
- `app.js` is one function: a `const` used above its line breaks the whole page (`node --check` does not see it),
  and no code may follow a `//` comment on a line. New page code lives outside the frozen voice controller, each
  function under its own `// ` line, never reading `aloud.`. What is typed lives in `draft`, not in the DOM.
- A change to the page is looked at in a browser at desktop width and at 390 px, on a copy, before it is done.
- The service serves `factotum/web/` from the main checkout's disk, so page work is built in a `.worktrees/`
  branch and merged at a deploy, never committed to `main` under the running service.

**Tests**
- The suite never reads `.env`, starts a real `claude`, loads the real speech models or reaches a real machine;
  it reads `tests/fixtures/factotum.fixture.yaml`. A test that fails only in parallel is run again alone and
  both results are reported; it is a finding, never re-run until green.
- Check a new integration's fake against one live response (keys and types only) before trusting a green suite.
- Never put a `#` comment inside a continued line (it silently removes cases). A wait never greps its own
  command line. Never name a helper script like a standard module (`copy.py` was imported in its place).

**Running things**
- Documents, and any text holding backticks or `$( )`, are written with the Write or Edit tool, or a QUOTED
  heredoc (`<<'EOF'`); never an unquoted heredoc or an `echo` in double quotes (one ran a draft's commands and
  restarted the live service).
- Copy the database with the backup API (`sqlite3.Connection.backup`), never `cp`: it runs in WAL mode.
- A server for a check runs `--no-scheduler --no-claude`, on a port other than 8750, on a backup-API copy, with
  `PATH=/usr/bin:/bin` as its whole `PATH` (the short `PATH` alone does not stop a `claude.binary` named by its
  full path). Never `python -m factotum tick` on a copy
  with the owner's config (a tick runs every due job, the sweeps and the push to his phone included).
- Before a restart, check that no Claude run is in flight (`ps -eo pid,args | grep '[c]laude -p'`, one look). A
  release is merged and restarted as one guarded step, pinned to the reviewed commit; the steps, the checks and
  the back-out of every release are in SETUP §18. `sudo` needs a password here: end the service's main PID and
  systemd restarts it.
- Never pipe a server's start through `tail` or `head`: the pipe never closes.

**Privacy**
- No secrets, runtime data or per-person config in git (`.env`, `config/factotum.yaml`, `data/`). No task's text,
  person's name, address or host name in a document, a test or a report: fixtures use made-up names.

## Rules

- `main` only, small commits, `pytest` green at every commit. Commit messages end with
  `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>`.
- When a decision changes, update `SPEC.md`; when a setup or deploy step changes, update `docs/SETUP.md`.
- Prefer a config key over a code branch when the difference is between users.
- **Keep this file short.** A new convention goes in its area file under `docs/conventions/`, with the date, the
  code and the test that pins it; what a stage left open goes in `docs/OPEN_POINTS.md`; what a stage built goes in
  `docs/HISTORY.md` and `SPEC.md`. This file gains at most one line under "What exists", and a rule under "Rules
  that apply to every change" only when it truly applies to almost any change. If it passes 250 lines, move
  something out.
