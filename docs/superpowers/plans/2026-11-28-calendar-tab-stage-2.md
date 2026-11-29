# The Calendar Tab, Stage 2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A tenth tab, Calendar, after Timeline at `/calendar`, that lays the owner's tasks on days at five zooms (Day, 3 days, Week, Month, Year) as five kinds (due, planned, created, finished, events), each named or counted by its pill; a pop-up on hover or one click that writes nothing; Done, Move plan… and Open from it; a "Not on a day yet" panel to drag onto a day; the phone's marks, strips and sheets. Google Calendar events are kept in the database by the scheduler, so the API never calls Google.

**Architecture:** One read route `GET /api/calendar` on a `query_only` connection of its own, laid out by a new read module `factotum/calendar_view.py` (never `calendar.py`: a standard module's name) from the open rows as `plans.open_rows` reads them, scored as stored, laid over the tray (`views.as_applied`, which stage 1 taught `<id>:plan`); closed tasks' created and finished days from Stats' own facts (`stats.read` + `stats.facts`), so "✓ 5 finished" and Stats agree by construction (C2); events from a new additive table `calendar_events`, written only by `gcal.store` and `gcal.prune`, filled by the existing sweep and by a new daily wide fetch `gcal.keep_job`. Every detail the pop-up and the Day view's cards show rides in the answer (`tasks`), so a hover fetches nothing. On the page the tab follows the Stats pattern (a state object `cal`, marked stale in `load()`, asked again by its own render when the answer's `rev` is behind `tray.rev`), and lays the page's own staged `<id>:plan` and Done rows over the answer at once (C15). The pop-up is a host outside `#panel` (`#cal-pop`), as `#pub-host` is.

**Tech Stack:** Python 3, SQLite (WAL), FastAPI, httpx (Google, with `transport=` in tests), plain JS in `factotum/web/app.js`, pytest, node for the page tests.

**Spec:** `docs/superpowers/specs/2026-11-28-calendar-and-planned-day-design.md`, binding for stage 2: §6 whole; §2 G3, G4, the anti-goals on legibility and on writing; §4 D1, D2, D3, D7 to D15, C2, C3, C4, C10, C12, C14, C15, C16; §8; §9 stage 2; §10. Stage 1's plan (`docs/superpowers/plans/2026-11-28-planned-day-stage-1.md` on `planned-day`) for the names consumed. Recon with file:line: `.superpowers/kept/calendar/recon.md`. Mockups: `.superpowers/kept/calendar/mockups/` (the spec wins where they differ). Where this plan departs from the spec: "Found in the spec" at the end.

**Ships:** `calendar_events` and its two file-only keys; `fetch_events`' window in the owner's zone; the sweep storing what it fetched; the daily wide fetch and the prune; `calendar_view.py`; `GET /api/calendar`; the Calendar tab: the bar, the five zooms, the pills and legend, the kinds' marks and counts, the hour grid, the Day view's cards, the Year view; the pop-up (hover, pin, More, sheet on touch), Done, Move plan… / Plan for…, Open and double-click; "Not on a day yet" (fold, Show more, the phone's bar and sheet); drag on a desktop; the phone's layouts; the tab's keys.

**Does not ship:** anything spoken, Talk on the tab (`ALOUD_TALK_TABS` untouched), the plan by voice (stage 3); a due date dragged; writing to Google; a Clear button in the pop-up (D12); an hours total (C10); a change to the brief, the planner, the summary, the recording sync or the MCP `calendar_events` tool beyond the window they ask for (§6.9); a Settings key.

**Files that change:** `factotum/db.py` (SCHEMA), `gcal.py`, `scheduler.py` (one job and the docstring), `__main__.py` (`_not_migrated`), `api.py` (`PAGE_TABS`, the route, the docstring's route list), `web/app.js`, `web/app.css`, `web/index.html`, `config/factotum.example.yaml`, `config/factotum.starter.yaml`, `tests/fixtures/factotum.fixture.yaml`; new `factotum/calendar_view.py`, `tests/test_calendar_events.py`, `tests/test_calendar_route.py`, `tests/test_calendar_page.py`; the pins below; the documents (Task 6).

**Untouched (protected):** `factotum/aloud/turns.py`, `walk.py`, every `review_*.py`, `tray.py`, `spoken.py`, `relations.py`, `views.py`, `plans.py`, `batches.py`, `brief.py`, `planner.py`, `summary.py`, `sync_file.py`, `mcp_server.py`, `stats.py`; `tests/golden/*`, `tests/frozen/*`, `tests/js/*`, `tests/review_parity.py`, `tests/review_said.py`, `tests/aloud_frozen.py`, `tests/test_aloud_page.py`, `tests/test_aloud_page_parity.py` (no new entry of any table: no glue statement changes; `onReturn`, `typingNow`, `trayAnswer` and `ALOUD_TALK_TABS` are not edited), `tests/test_calendar_fetch_parses_google_events` in `tests/test_core.py` (`fetch_events`' dict keeps its seven keys). Review reads nothing of the calendar, so a database with no events answers every Review route and tool as before by construction; the golden walk, the said recording and the differential passing unedited prove it (Task 7).

## Global Constraints

- Work only in a NEW worktree `.worktrees/calendar-tab` on the branch `calendar-tab`, made from the head of `planned-day` once stage 1's tasks are complete (Task 0). The main checkout is the LIVE system: never edit it, never run a command against its database, never start a server on port 8750. Every shell command starts with an explicit `cd /home/robert/factotum/.worktrees/calendar-tab`. Never open, print or copy `.env` or `config/factotum.yaml`; tests read `tests/fixtures/factotum.fixture.yaml`; fixtures use made-up names and made-up event titles. Never `python -m factotum tick` on a copy.
- **Reads write nothing.** `GET /api/calendar` runs on `_read_conn()` (`query_only`), never on the shared connection and never under `commit_lock`; it is a GET, so no `PRESS_ROUTES` / `NOT_PRESS` entry; no write route is added. Opening a pop-up, hovering, More, a zoom, a pill, the panel's fold and Show more send nothing but `GET /api/calendar` (no `GET /api/tasks/{id}`, which stamps `neighbours_seen_at`, and no `taskOpened`). Only Done, a plan picked or dropped, and Open act, each through what the page already has (`act`, `stagePlan`, `jumpTo`, `openTask`).
- **Days.** The owner's day is `definitions.today(cfg)`; a due's day `definitions.due_day`, its wall clock `definitions.due_at`; a created or closed stamp's day `definitions.owner_day` (through Stats' facts); a reminder's wall clock `definitions.due_at(fire_at, cfg)`; an event's stored text is already the owner's wall clock (Google answers in `owner.timezone`) and is parsed with `datetime.fromisoformat` / `date.fromisoformat`, never cut. No `date.today()`, no `[:10]` of a stamp, no UTC date (`tests/test_due_day.py`, `tests/test_owners_day.py` scan for them). Week starts come from `definitions.week_start(cfg)` (file-only `stats.week_starts`).
- **Events.** `calendar_events` is written only by `gcal.store` and `gcal.prune` (a scan test, Task 1). The API never calls Google. Declined events are stored and never drawn; with `sources.calendar.enabled` off the route answers `events_on: false` and no event. An event's title, a task's name, a why-now, a link's name and a reminder's label are others' text: drawn through `esc`, never logged, never in a Log row's summary (counts only), never in a report or a screenshot kept in git.
- **Words.** Every fixed word on the page lives in `CAL_WORD`, every fixed sentence of the route in `calendar_view.WORDS`, each read by a forbidden-words test: no "blocked", "dependency", "overdue", "slipped", "late", "worked", "logged", "spent". A configured or someone else's name put into a sentence goes through `.replace('{x}', () => name)`. A passed plan is "planned earlier" (stage 1's `PLAN_WORD.earlier`).
- **Schema:** one additive table and one index; no column on any table; `PRAGMA user_version` stays 3; no backup step; two file-only keys, each with a literal default in code equal to the example, the starter and the fixture; no Settings key.
- **Paid:** nothing paid runs in this stage. The one live call to Google (keys and types only, no title printed) is the lead's (Task 1, Step 6).
- **Tests:** a builder runs only the files its task names, plainly: `cd /home/robert/factotum/.worktrees/calendar-tab && /home/robert/factotum/.venv/bin/pytest <files> -q -p no:cacheprovider`. The whole suite is the lead's (Tasks 0 and 7): `-rf -n 8`, output in `.superpowers/sdd/2026-11-28-calendar-tab/suite-<n>.txt`, one look before (`ps -eo args | grep "[p]ytest"`), never two at once, once per landed head. A test that fails only in parallel is run again alone and both results are reported. Tests never read `.env`, never call Google (`fetch_events(..., transport=httpx.MockTransport(...))`, or a fake calendar module), never start a real `claude`. A day around midnight and around the zone's offset is tested with hand-built stamps in the fixture's zone (America/Los_Angeles). Never a `#` comment inside a continued line.
- **The page:** new code outside the frozen voice controller, each top-level function under its own `// ` line, never code after a `//` on a line, never reading `aloud.` or naming a controller name (`aloud*`, `ALOUD_*`, `rvSettles`, `RV_SETTLE_MS`, `RV_FREE`, `SILENT_WAV`); `CAL_WORD` and `cal` are declared on two lines right after the `RESUME_WORD` line near the top (a `const` used above its line breaks the whole page and `node --check` does not see it); the calendar's functions sit in one block right after `wireStats`'s closing brace, before the comment line that opens `statsAnswer`. The tab's two document listeners (`calKey` on `keydown`, `calDocClick` on `click`) are registered once at load, after that block; they name nothing of the controller, so they are no glue. The page tests cut functions by name and hand node the program on stdin (`[NODE, "-"]`, `input=script`). Looked at by the lead at the end of each page task: desktop width (1280 and 1440) and 390 px, light and dark, on a backup-API copy of the database (`sqlite3.Connection.backup`), served from the worktree with `PATH=/usr/bin:/bin /home/robert/factotum/.venv/bin/python -m factotum serve --port 8751 --no-scheduler --no-claude` reading the owner's config as stage 1's look did (its ledger names the command); screenshots with the headless Chromium named at the end of the recon digest, kept in the scratchpad, never in git.
- Documents and any text holding backticks or `$( )` are written with Write or Edit, never a heredoc. Commit messages: one long plain sentence, a blank line, then exactly `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>`. Commit by path. Never push.
- **Lean regime:** one builder per task at the model named; at most one review per task at the level named, and ONE round: the review's Critical and Important findings go back to the same builder once, with no second review; ONE whole-stage reviewer and ONE fix pass (Task 7); minor findings go to one end-of-stage list in the ledger `.superpowers/sdd/2026-11-28-calendar-tab/progress.md`, not to a fix round per task.

## Order

Task 0; Task 1; Task 2 (it reads Task 1's table); Tasks 3, 4 and 5 strictly one after another (all edit `app.js` and `app.css`), each ending in the lead's look; Task 6 after 5; Task 7 the lead's. `db.py` and `gcal.py` are Task 1's alone; Task 2 does not touch `PAGE_TABS` (Task 3 does).

## Pins that move on purpose

Each named again in its task, its reason written beside it in the test.

| Pin | Where | Edit | Task |
|---|---|---|---|
| `_not_migrated`'s count | `factotum/__main__.py` `missing[:27]` (stage 1's) and its comment | `missing[:28]`, the comment gains "the Calendar tab's calendar_events" after stage 1's "task_plans"; `tests/test_stats_schema.py::test_not_migrated_names_nineteen` and any test naming the whole list (find by running Task 1's files) | 1 |
| Table-set pins | `tests/test_holding_cards.py`, `tests/test_assist_schema.py` (:299), `tests/test_handoff_schema.py` (:115, :194) (find the exact sets by running them) | gain `calendar_events`, lose nothing, comment "the Calendar tab, stage 2 (moved on purpose: a new additive table)" | 1 |
| The tab list | `tests/test_settings_nav.py` `ORDER` (:18) | `["today", "review", "chat", "search", "timeline", "calendar", "projects", "stats", "log", "settings"]` | 3 |
| The tab list | `tests/test_stats_page.py` `order` in `test_the_tab_is_between_projects_and_log_and_has_an_address` (:122) and its harness `TABS` (:70); `tests/test_public_page.py` harness `TABS` (:43) | `'calendar'` after `'timeline'`; the test's name stays (Stats is still between Projects and Log) | 3 |
| `load()`'s harness | `tests/test_stats_page.py` `CONSTS` | gains `"cal"` (`load()` now sets `cal.stale`), comment "the Calendar tab: load() marks its answer stale" | 3 |

**Pins that must not move:** everything under "Untouched"; `TYPED_STMTS`, `VOICE_STMTS`; every `GLUE_CHANGES`, `GLUE_EDITS`, `OUTSIDE_SINCE`, `LISTENERS_SINCE`, `TOKEN_OFF_REVIEW_CHANGES`, `DRIFTS`, `EQUIVALENT` entry; `ALOUD_TALK_TABS` and the two tab loops of `tests/test_assist_page.py` (:134, :934: they name the tabs they test and do not need the new one); `GET /api/tasks`' top-level keys; `test_nothing_was_added_to_tasks`; `user_version` 3; the connectors' and the skills' `tools/list` (no tool changes); `api.STAMPED` (no new static file); `fetch_events`' seven keys (`tests/test_core.py::test_calendar_fetch_parses_google_events` unedited); `PRESS_ROUTES`, `NOT_PRESS`; every stats figure.

---

### Task 0: The worktree, the ledger, the baseline   (the lead's)

- [ ] Stage 1's Tasks 0 to 6 are committed on `planned-day` (its Task 7's review and fix pass may still be open; if its fix pass lands later, `calendar-tab` is rebased onto it before Task 7 here). `git -C /home/robert/factotum worktree add .worktrees/calendar-tab -b calendar-tab planned-day`; record the base commit in the ledger.
- [ ] The whole suite once on the base (the rules above), its counts in the ledger as the baseline.
- [ ] One look that these exist as named (they drift): `plans.FIELD`, `SUFFIX`, `PAST`, `FAR`, `open_rows`, `attach`, `not_on_a_day`; `views.as_applied` laying `<id>:plan`; `tray.read`; `stats.read`, `stats.facts` (keys `created_day`, `close_day`, `finished`, `answer`, `status`, `closed_by`); `definitions.today`, `due_day`, `due_at`, `owner_day`, `week_start`, `group_order`, `source_group`, `TIME_LABELS`, `TIME_BUCKETS`, `owner_zone`; `relations.scored`, `briefs`; `gcal.fetch_events`, `sweep`, `sweep_job`, `_cache`; `scheduler.Scheduler.tick`, `_daily`, `_every`, `_run`; `api.create_app`, `_read_conn`, `eff_cfg`, `PAGE_TABS`; `app.js` `TABS`, `render`'s `fns`, `wire`, `load`, `stv`, `RESUME_WORD`, `wireStats`, `statsAnswer`, `staged`, `tray.rev`, `stageExtra`, `act`, `jumpTo`, `openTask`, `PHONE`, `TOUCH`, `TODAY`, `esc`, `toast`, `afterPress`, `typingNow`, `publicHostSync` (the host pattern), and stage 1's `PLAN_WORD`, `planRefusal`, `stagePlan`, `planPickHtml`, `wirePlan`, `dayWords`, `ui.planOpen`. A name that differs is used as found and named in the ledger.

---

### Task 1: Events kept: the table, the window, the sweep's store, the daily wide fetch, the prune   (builder: opus · review: sonnet)

Read first: `docs/conventions/inputs.md`, `docs/conventions/core.md` (file-only keys, `db.SCHEMA`), `factotum/gcal.py` whole, `scheduler.py` `tick`, `_daily`, `_every`, `_run`, `_refresh`. The reviewer checks: no path writes `calendar_events` but `store` and `prune`; a naive window is the owner's local time and an aware one is unchanged; every scheduler path commits; no title reaches a Log row.

**Files:** Create `tests/test_calendar_events.py`. Modify `factotum/db.py` (SCHEMA, after stage 1's `task_plans`), `gcal.py`, `scheduler.py`, `__main__.py` (`_not_migrated`), the three YAML files. Edit the Task 1 pins.

**Interfaces.** Consumes `definitions.owner_zone`, `db.now_iso`, `db.set_setting`, `db.get_settings`. Produces:

```sql
CREATE TABLE IF NOT EXISTS calendar_events (     -- Google Calendar events kept for the Calendar tab (stage 2; written only by gcal.store and gcal.prune)
  id TEXT PRIMARY KEY, summary TEXT, start_at TEXT NOT NULL, end_at TEXT NOT NULL, all_day INTEGER NOT NULL DEFAULT 0,
  self_status TEXT, link TEXT, seen_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_calendar_events_start ON calendar_events(start_at);
```

`start_at` / `end_at` are the owner's wall clock `YYYY-MM-DDTHH:MM` for a timed event, or a day `YYYY-MM-DD` for an all-day one, whose `end_at` is the LAST day it covers (Google's end is the day after). Named `start_at` / `end_at`, not the spec's `start` / `end`: `END` is an SQL keyword, and every query would need it quoted.

```python
# gcal.py
KEEP_BACK = 90                 # file-only sources.calendar.keep_days_back (the three YAML files say 90)
KEEP_AHEAD = 370               # file-only sources.calendar.keep_days_ahead (370)
PRUNE_DAYS = 400               # an event that ended more than this many days before today is deleted (code, no key)
KEPT_KEY = "state.calendar.kept"   # {"from": iso, "to": iso}: the days events are kept for, written by keep_job
def _instant(v: datetime, cfg) -> str          # what fetch_events sends as timeMin / timeMax: an aware v as v.isoformat(); a naive v is the owner's
                                               # wall clock (definitions.owner_zone, UTC when none): v.replace(tzinfo=zone).isoformat()
def _local(v: datetime, cfg) -> datetime       # the owner's naive wall clock of v (an aware v converted to the owner's zone; a naive one as it is)
def stored_row(e: dict, seen_at: str) -> dict | None
    # fetch_events' dict → the table's row {id, summary, start_at, end_at, all_day 0|1, self_status, link, seen_at}; an all-day end_at is
    # date.fromisoformat(end) - 1 day, never before start_at; a timed event with no end: end_at = start_at; None without an id or a start
def _span(row: dict) -> tuple[datetime, datetime]    # (start, end) as naive wall clocks; an all-day row: (start 00:00, the day after end_at 00:00)
def store(conn, evs: list[dict], time_min: datetime, time_max: datetime) -> dict
    # in the window [_local(time_min), _local(time_max)): every row whose _span overlaps it and whose id Google did not return is deleted; every
    # returned event is INSERT OR REPLACEd (seen_at now_iso()); rows outside the window are left. Candidates are read with
    # "SELECT * FROM calendar_events WHERE start_at < ? AND end_at >= ?" (the window's end as a wall clock string, its first day's isoformat()),
    # the overlap decided in Python with _span. {"kept": n, "removed": n}; no commit
def prune(conn, today: date) -> int     # DELETE ... WHERE end_at < (today - PRUNE_DAYS).isoformat(); the count; no commit
def keep_job(conn, cfg, now_local: datetime) -> str
    # the window: (today - keep_days_back) 00:00 to (today + keep_days_ahead + 1) 00:00, naive (the owner's wall clock); events(); store();
    # prune(today); KEPT_KEY = {"from": max(min(old from, first day), today - PRUNE_DAYS), "to": today + keep_days_ahead} through set_setting
    # (passed the dict); conn.commit(); returns "kept {n} events from {from} to {to}; {r} removed, {p} pruned" (counts and days only)
```

- **`fetch_events`:** `timeMin` / `timeMax` become `_instant(time_min, cfg)` / `_instant(time_max, cfg)`; nothing else changes (its seven keys, `timeZone`, the paging). This alone puts every naive caller (`sweep_job`, `brief.py:185`, `planner.py:293`, `sync_file.py:480`, `calendar-check`) on the instants it meant; the MCP tool passes an aware time and is unchanged. No caller is edited.
- **`sweep_job`:** `evs = events(...)` as now; then `store(conn, evs, lo, hi)` with the same two bounds and `conn.commit()`; then `return sweep(conn, cfg, evs, now_local)` as now. `_cache` and its line are removed (written, read nowhere; recon C).
- **`keep_job`** reads `int(C.get(cfg, "sources.calendar.keep_days_back", 90))` and `int(C.get(cfg, "sources.calendar.keep_days_ahead", 370))`, each with the literal default.
- **The scheduler:** inside `if C.get(ecfg, "sources.calendar.enabled") and self.calendar:`, before the `_every("calendar_sweep", …)` line: `self._daily("calendar_keep", "00:00", now, st, did, lambda: self.calendar.keep_job(self.conn, ecfg, now))` (once per owner's day, at the first tick after midnight; a failure retries after an hour through `_run`, which commits on every path). The module docstring gains `calendar_keep   once a day when the calendar is on: the wide fetch that keeps the Calendar tab's events (gcal.keep_job)` after `calendar_sweep`. Refresh's sweep and `sweep calendar` store through `sweep_job` with no edit.
- **The three YAML files:** under `sources.calendar`, after `sweep_minutes`: example `keep_days_back: 90          # file only: how many days back the Calendar tab's events are kept (one wide fetch a day)` and `keep_days_ahead: 370        # file only: how many days ahead`; the starter's line becomes `calendar: { enabled: false, keep_days_back: 90, keep_days_ahead: 370 }`; the fixture gains the two keys with the same values.

- [ ] **Step 1: Write the failing tests** in `tests/test_calendar_events.py` (a DB from `init_db`; the fixture's config, zone America/Los_Angeles; Google faked with `httpx.MockTransport`, or `gcal.events` monkeypatched; made-up titles such as "Seminar A", "Lab sync"):
  - `test_a_naive_window_is_the_owners_local_time`: `fetch_events(cfg, "tok", datetime(2026, 11, 1), datetime(2026, 11, 8), transport=...)` sends (the request's decoded query values) `timeMin=2026-11-01T00:00:00-07:00` and `timeMax=2026-11-08T00:00:00-08:00` (the DST change between them); an aware `datetime(2026, 11, 1, tzinfo=ZoneInfo("America/Los_Angeles"))` is sent as its own `isoformat()`; with no `owner.timezone` a naive time is sent as `+00:00`. The returned dicts keep exactly the seven keys.
  - `test_an_all_day_end_is_the_last_day_it_covers`: `stored_row` of `{"start": "2026-12-03", "end": "2026-12-05", "all_day": True, …}` → `end_at == "2026-12-04"`; one-day `{"start": "2026-12-03", "end": "2026-12-04"}` → `"2026-12-03"`; a malformed end equal to the start → `end_at == start_at`; a timed one keeps `"2026-12-02T23:30"`; no id → None.
  - `test_store_replaces_inside_the_window_and_keeps_outside` (Review Focus 4): store A, B (inside), C (ended before the window), D (starts after); a second store of the same window returning A (retitled) only: A retitled, B deleted, C and D kept; an all-day row ending on the window's first day and a timed row crossing its start are inside (deleted when not returned).
  - `test_the_prune_deletes_only_what_ended_400_days_ago` (today 2026-11-28: an event ending 2025-10-23 goes, one ending 2025-10-24 stays).
  - `test_keep_job_fetches_the_wide_window_and_records_it`: the window asked is 2026-08-30 00:00 to 2027-12-04 00:00 in the owner's zone (90 back, 370 ahead, +1 day); `KEPT_KEY` is `{"from": "2026-08-30", "to": "2027-12-03"}`; a second day's run keeps `from` at the older day; after 400 days `from` rises to `today - 400`; the returned line holds no title; `conn.in_transaction` is False after it.
  - `test_the_sweep_stores_what_it_fetched_and_still_closes`: `sweep_job` with a fake `events` stores its rows, commits, and closes an accepted, passed, linked task as before (the existing test's world).
  - `test_the_scheduler_keeps_once_a_day_when_the_calendar_is_on`: a fake calendar `SimpleNamespace(sweep_job=…, keep_job=…)` recording calls; `sources.calendar.enabled` on; ticks at 00:05 and 10:00 on one day → `keep_job` once, the sweep on its interval; the next day once more; off → neither; a `keep_job` that raises → one failed `runs` row of kind `calendar_keep`, no retry within the hour, `conn.in_transaction` False.
  - `test_only_gcal_writes_calendar_events` (a scan as `tests/test_tags_review_guards.py::test_only_batches_writes_task_tags`: `INSERT|UPDATE|DELETE … calendar_events` only in `factotum/gcal.py`) and `test_no_review_module_names_calendar_events` (`review_*.py`, `walk.py`, `aloud/*.py`).
  - `test_the_keep_keys_are_the_codes_in_the_three_files` (as `tests/test_definitions.py::test_effort_minutes_and_heard_as_in_the_three_files`: example, starter and fixture say 90 and 370, equal to `gcal.KEEP_BACK`, `KEEP_AHEAD` and to the literals in `keep_job`).
  - `test_a_fresh_database_has_the_table_and_index` (`init_db`; `PRAGMA user_version` 3; `_not_migrated` of a stage-1 file names `calendar_events`).
- [ ] **Step 2: Run them and see them fail:** `cd /home/robert/factotum/.worktrees/calendar-tab && /home/robert/factotum/.venv/bin/pytest tests/test_calendar_events.py -q -p no:cacheprovider`.
- [ ] **Step 3: Implement** as above; edit the Task 1 pins.
- [ ] **Step 4: Run** `tests/test_calendar_events.py tests/test_core.py tests/test_phase3.py tests/test_phase6.py tests/test_phase9.py tests/test_phase10.py tests/test_stage3.py tests/test_stats_schema.py tests/test_holding_cards.py tests/test_assist_schema.py tests/test_handoff_schema.py tests/test_outside_schema.py tests/test_definitions.py tests/test_owners_day.py tests/test_due_day.py tests/test_brief_summary.py tests/test_stats_surfaces.py` and see them pass.
- [ ] **Step 5: Commit** by path.
- [ ] **Step 6: The live check (the lead's, before Task 2 starts).** A script in the scratchpad (written with Write), run from the MAIN checkout's interpreter against the main checkout's config and token (it reads no database and writes none; a token refresh rewrites the token file as the service does): one `GET …/events` through `gcal.access_token` and httpx with the window this task sends (`_instant` of today's 00:00 and +3 days 00:00, written out by hand in the script), printing only: the item count, the sorted set of each item's keys, the type and shape of `start.dateTime` (has an offset, 25 characters) and `start.date`, whether an all-day `end.date` is the day after `start.date`, the set of `attendees[self].responseStatus` values, and whether `htmlLink` starts with `https://`. No title, no id, no address printed. The answer's keys and types are written into the ledger; a difference from the fake is fixed in the fake and the code before Task 2.

---

### Task 2: The layout and the route   (builder: opus · review: opus)

Read first: `docs/conventions/core.md` (the API rules, `overlay`, the owner's day, a large read), `api.py` `/api/stats/panels` and `/api/stats/resume` (the model of a read route), `views.screen_lists` (how rows are read, scored as stored and laid over), `stats.read` / `stats.facts`, `relations.annotate`'s `rel`, Task 1's table. The reviewer checks: the route writes nothing anywhere (shared connection, the file, `neighbours_seen_at`); every day is an owner's day computed as Global Constraints say; finished and created agree with Stats; others' text is never in a sentence of the server's; the answer stays small enough (a Month on the owner's measured data, Task 7).

**Files:** Create `factotum/calendar_view.py`, `tests/test_calendar_route.py`. Modify `factotum/api.py` (the route inside `create_app`, after `/api/stats/resume`; the module docstring's route list).

**Interfaces.** Consumes `plans.open_rows`, `plans.not_on_a_day`, `plans.FIELD`, `plans.SUFFIX`, `views.as_applied`, `tray.read`, `relations.scored`, `relations.briefs`, `stats.read`, `stats.facts`, `definitions.*` (Global Constraints), `gcal.KEPT_KEY`, `db.get_settings`. Produces:

```python
# calendar_view.py: reads only, on the connection it is given; never calls Google; imports no Review module
MAX_DAYS = 400
DETAILS = ("days", "counts")
HEAD_CHARS = 280
WORDS = {"dates": "from and to are days written YYYY-MM-DD, from not after to.",
         "span": "A calendar read spans at most 400 days.", "detail": "detail is days or counts."}
def span(frm, to, detail) -> tuple[date, date, str] | str
    # each of frm, to a str of exactly 10 characters date.fromisoformat reads, frm <= to, else WORDS["dates"]; (to - frm).days + 1 > MAX_DAYS:
    # WORDS["span"]; detail None → "days"; not in DETAILS: WORDS["detail"]
def read(conn, cfg, frm: date, to: date, detail: str, today: date) -> dict      # the answer below; one read transaction (BEGIN … rollback)
def event_days(row: dict, frm: date, to: date) -> list[date]
    # an all-day row: every day from start_at to end_at inside [frm, to]; a timed row: the day of its start, when inside
def events_in(conn, cfg, frm: date, to: date) -> dict[str, list[dict]]
    # {} when C.get(cfg, "sources.calendar.enabled", False) is false; self_status "declined" left out; each day's items all-day first, then by start, then id
def links_of(conn, rows: list[dict]) -> dict[int, list[dict]]       # the pop-up's Linked row from each annotated row's rel (below)
def reminders_of(conn, cfg, ids) -> dict[int, list[dict]]           # waiting reminders (pending, snoozed), soonest first: [{"id", "at": "YYYY-MM-DDTHH:MM", "label"}]
```

**The route:** `GET /api/calendar?from=&to=&detail=` in `create_app`: `ecfg = eff_cfg()`, `today = definitions.today(ecfg)`, `got = calendar_view.span(frm, to, detail)`; a str → `HTTPException(400, got)`; else `c = _read_conn()`, `try: return calendar_view.read(c, ecfg, *got, today) finally: c.close()`. Never 401, 403 or a redirect; no `commit_lock`; no press.

**The answer (`detail=days`):**

```
{"from": iso, "to": iso, "today": iso, "detail": "days", "rev": <tray.read(conn)["rev"], read in the same transaction>,
 "week_start": definitions.week_start(cfg) (0 Monday … 6 Sunday), "events_on": bool, "kept": {"from": iso, "to": iso} | null (get_settings' KEPT_KEY),
 "days": {"YYYY-MM-DD": {                         # only days in the span that hold something
     "events":   [{"id": str, "title": str|null, "all_day": bool, "start": "HH:MM"|null, "end": "HH:MM"|null, "link": str|null}],   # timed: the wall clocks; an end on a later day "24:00"
     "due":      [{"id": tid, "time": "HH:MM"|null, "hard": bool, "staged": bool, "gone": bool}],    # hard first, then time (none first), then id
     "planned":  [{"id": tid, "earlier": bool, "staged": bool, "gone": bool}],                       # in the urgent order (below); earlier: the day is before today
     "finished": [tid, …],                       # by id
     "created":  [tid, …],                       # open (as applied) first, then closed, each by id
     "reminders": [{"id": rid, "task": tid, "time": "HH:MM"}]}},     # waiting reminders of open tasks on that day, by time (the hour grid)
 "tasks": {"<tid>": T, …},                       # every OPEN task (as applied, gone ones included) and every closed task drawn in the span
 "unplanned": {"ids": [tid, …], "n": int}}       # plans.not_on_a_day on the applied rows, in the urgent order; every one (the page shows twelve)
T = {"id", "name", "status" (as stored), "project", "effort", "due_day": iso|null, "due_time": "HH:MM"|null, "hard": bool,
     "created_day": iso|null, "origin": definitions.source_group(source) (e.g. "recording", "canvas", "mail", "hand"), "why_now": str|null,
     "planned": iso|null (as applied), "plan_staged": bool, "gone": bool, "finished_day": iso|null, "took": str|null,
     "links": [L, …], "reminders": [{"id", "at", "label"}], "head": str (only when from == to: context's first HEAD_CHARS characters, cut at the
     last space and ended with "…" when longer; absent otherwise)}
L = {"kind": "step_of", "other", "name", "n", "of"} | {"kind": "steps", "open", "total"} | {"kind": "waits_on", "other", "name", "open": bool}
  | {"kind": "frees", "other", "name"} | {"kind": "merged_into" | "merged_from", "other", "name"}      # in this order of kinds
```

**`detail=counts`** (the Year view): the same head keys (`from`, `to`, `today`, `detail`, `rev`, `week_start`, `events_on`, `kept`) and `"counts": {"YYYY-MM-DD": {"due": n, "hard": n, "planned": n, "created": n, "finished": n, "events": n}}`, only days with something, no `days`, `tasks` or `unplanned`; `planned` counts passed plans too; `hard` is the hard dues (also counted in `due`).

**Where each value comes from (decisions):**
- Open rows: `plans.open_rows(conn, ordered=True)`, then `relations.scored(conn, rows, today, cfg)` (annotated and scored AS STORED, as `screen_lists`' order reads, Ruling 16), then `views.as_applied(conn, rows, entries=[(k, e) for k, e, _ in tr["entries"]])`. An applied row whose status is not open is `gone` (a staged Done or Drop): its due and planned items stay, marked `gone: true`, so the page draws them struck through in the staged style until Apply. `staged` on a planned item: the tray holds `f"{tid}{plans.SUFFIX}"`; on a due item: the tray holds `f"{tid}:due"`, or the decision `str(tid)` is a `set` whose fields name `due`.
- Due (C16): open rows (as applied) with `definitions.due_day(due, cfg)` in the span; `time` is `definitions.due_at(due, cfg).strftime("%H:%M")` when `len(str(due).strip()) > 10`, else null.
- Planned: open rows (as applied) carrying `plans.FIELD`, on that day, Later or not (C7); `earlier` when the day is before `today`.
- The urgent order (planned lines and `unplanned`): `sorted(rows, key=definitions.group_order("urgent", cfg))` on the applied rows (their score is the stored one; `as_applied` does not re-score).
- Created and Finished: `facts = stats.facts(stats.read(conn, cfg), cfg, today)` once per answer. Created: every task whose `created_day` is in the span, except a create taken back (`closed_by == "undo"`), C3. Finished: `finished` true and `close_day` in the span, C2. `took`: `definitions.TIME_LABELS[a["bucket"]]` when `facts[tid]["answer"]` has a bucket in `TIME_BUCKETS`. A closed task's T takes `name`, `project`, `effort`, `status`, `origin` from its fact, `finished_day` from `close_day`; its `links`, `reminders` and `why_now` are `[]`, `[]`, null.
- Links: from the applied row's `rel["links"]` (relation id, kind, dir, other): `part_of` out → `step_of`, with `n` the 1-based place of that relation among the goal's active `part_of` relations ordered by relation id (as `mcp_server.goal_tree` orders steps) and `of` their count (one SELECT for every goal named); `part_of` in → one `steps` entry from `rel["steps_open"]` / `rel["steps_total"]`; `waits_on` out → `waits_on` (`open` from the other's status); `waits_on` in → `frees`; `same_as` out / in → `merged_into` / `merged_from`. Names and statuses from ONE `relations.briefs(conn, others)`. A link whose `other` is not an int (a staged create's ref) is left out.
- Reminders: `SELECT id, task_id, fire_at, label FROM reminders WHERE status IN ('pending','snoozed') AND task_id IN (json_each)`, each `at = definitions.due_at(fire_at, cfg).strftime("%Y-%m-%dT%H:%M")`, sorted by `at`; a day's `reminders` from the same rows.
- Events: `events_in` over `SELECT * FROM calendar_events WHERE start_at < ? AND end_at >= ?` (`(to + 1 day).isoformat()`, `frm.isoformat()`), the days by `event_days`, times through `datetime.fromisoformat`.
- The transaction: `conn.execute("BEGIN")` first and `conn.rollback()` in a `finally`, so the tray's revision and the rows are one snapshot (WAL); `stats.read` only sets `query_only`, which is already on.

- [ ] **Step 1: Write the failing tests** in `tests/test_calendar_route.py` (a `TestClient` on `api.create_app(cfg, db_path=tmp)`, the day fixed as `tests/test_stats_surfaces.py::fixed_day` fixes it at 2026-11-28, a Saturday; made-up names; hand-built stamps):
  - `test_days_around_midnight_and_the_zone_offset` (Review Focus 1): created `"2026-11-28T07:30:00+00:00"` → created on 2026-11-27; `"2026-11-28T08:30:00Z"` → 2026-11-28; a due `"2026-12-01T07:30:00+00:00"` → due on 2026-11-30 with time `"23:30"`; a due `"2026-12-01"` → 2026-12-01, time null; a reminder `"2026-12-02T09:00"` → 2026-12-02 at `"09:00"`; a done task whose `completed_at` is `"2026-11-26"` → finished on 2026-11-26; a timed event `"2026-12-02T23:30"`–`"2026-12-03T00:30"` → on 12-02 only, end `"24:00"`; an all-day event 12-03 to 12-04 (stored) → on both days, all_day true.
  - `test_finished_agrees_with_stats`: on `tests/stats_world.py`'s world, for every day of November the count of `days[d]["finished"]` equals the number of facts with `finished` and that `close_day` (`stats.facts` read the same way); a dropped, a faded, an undone-create and a changeover close are not finished; created holds faded and dropped tasks (closed after open) but not the undone create.
  - `test_due_is_drawn_for_open_tasks_only` (C16: a done task's due day holds no due item, it is finished on its close day; a dropped one is drawn nowhere but created).
  - `test_a_staged_plan_a_staged_done_and_a_staged_due_are_laid_over` (C15): tray rows through `tray.write`: `7:plan` day 12-03 → `days["2026-12-03"]["planned"]` holds `{"id": 7, "earlier": False, "staged": True, "gone": False}` and `tasks["7"]["planned"] == "2026-12-03"`, `plan_staged` True; `8` done → 8's items `gone`; `9:due` → 9's due moved and `staged`; `rev` equals the tray's.
  - `test_planned_earlier_and_later_tasks` (a passed plan on its day with `earlier`; a Later task's plan drawn, C7; a Later task absent from `unplanned`).
  - `test_unplanned_is_open_unplanned_not_later_most_pressing_first` (the order equals `definitions.group_order("urgent", cfg)` over the same rows; a staged plan takes a task out; `n` is the length).
  - `test_the_popup_details_ride_in_the_answer`: T for an open task holds every key above; `links` for a step 2 of 4 `{"kind": "step_of", "n": 2, "of": 4, …}`, a `waits_on`, a `frees`; two reminders soonest first; `origin` `"recording"` for source `Plaud`; `head` only when `from == to`, cut at a space with "…".
  - `test_a_read_writes_nothing` (Review Focus 2): counts of `changes`, `batches`, `runs`, `tray`, every `neighbours_seen_at`, and `app.state.conn.total_changes` equal before and after a days read, a counts read and a 400; `PRAGMA query_only` of the shared connection still 0.
  - `test_the_span_and_the_detail_are_checked`: no `from` → 400 `WORDS["dates"]`; `2026-13-01` → 400; `from` after `to` → 400; 401 days → 400 `WORDS["span"]`; 400 days → 200; `detail=week` → 400 `WORDS["detail"]`; never 401 or 403.
  - `test_counts_for_the_year`: `detail=counts` for 2026 answers only the head keys and `counts`; a day with two hard dues and a soft one has `due` 3, `hard` 2; `planned` counts a passed plan.
  - `test_declined_and_switched_off_events_are_not_drawn` (Review Focus 4): a declined event absent; with `sources.calendar.enabled` off, `events_on` false and no `events` key holds anything; `kept` is the stored `KEPT_KEY` or null.
  - `test_a_busy_day_answers_every_id`: 44 tasks created on one day → `days[d]["created"]` has 44 ids and `tasks` has 44 entries for them (the page cuts; the route does not).
  - `test_the_layout_reads_only` (a scan: `calendar_view.py` holds no `INSERT`, `UPDATE`, `DELETE`, `commit`, `date.today`, `[:10]`, no import of `gcal`'s network functions or of a `review_` module) and `test_the_words_pass_the_forbidden_list` (`WORDS`).
- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_calendar_route.py tests/test_calendar_events.py tests/test_press_routes.py tests/test_owners_day.py tests/test_due_day.py tests/test_top_rank.py tests/test_screen_lists.py tests/test_planned_today.py tests/test_stats_surfaces.py tests/test_stats_engine.py tests/test_review_fixes.py` and see them pass.
- [ ] **Step 5: Commit** by path.

---

### Task 3: The tab, the bar, Month, the pills, Year   (builder: opus · review: sonnet)

Read first: `docs/conventions/page.md` whole, the voice-controller and glue rules in `docs/conventions/review.md`, the Stats tab's `loadStats`, `renderStats`, `wireStats` and the `stv` line (the model), `listsTake` (when a redraw waits), `publicHostSync` (a host outside `#panel`). The reviewer checks: the frozen controller and its glue untouched (`tests/test_aloud_page_parity.py` unedited and green); no `const` used above its line; every name and title through `esc`; nothing but `GET /api/calendar` sent by a look.

**Files:** Create `tests/test_calendar_page.py`. Modify `factotum/web/app.js`, `app.css`, `index.html`, `factotum/api.py` (`PAGE_TABS` only). Edit the Task 3 pins.

**Interfaces.** Consumes the route's answer (Task 2), `tray.rev`, `staged`, `data.today`, `PLAN_WORD`, `dayWords`. Produces:

```js
const CAL_WORD = { title: 'Calendar', today: 'Today', prev: 'Back', next: 'Forward', legend: '✓ named · # counted',
  zooms: { day: 'Day', three: '3 days', week: 'Week', month: 'Month', year: 'Year' },
  pills: { due: 'Due', planned: 'Planned', created: 'Created', finished: 'Finished', events: 'Events' },
  counts: { dueHard: '⚑ {n} due', dueSoft: '⚐ {n} due', planned: '▸ {n} planned', created: '＋{n} made', finished: '✓ {n} finished', events: '{n} events', event: '1 event' },
  more: '+{n} more', kept: 'Events are kept from {from} to {to}.', loading: 'Reading the calendar…', failed: 'The calendar could not be read: {why}', retry: 'Try again',
  behind: '{n} behind', ahead: '{n} ahead' };      // Tasks 4 and 5 add their keys to this one line
const cal = { zoom: 'month', anchor: '', pills: { due: true, planned: true, events: true, created: false, finished: false }, fold: false, ws: 0,
  res: null, key: '', seq: 0, loading: false, error: '', stale: false, sel: null, more: false, pop: null, tap: { id: null, at: 0 }, hoverT: 0, leaveT: 0 };
try { Object.assign(cal, calClean(JSON.parse(localStorage.getItem('factotum.calendar') || '{}'))); } catch (_) {}
```

```js
function calClean(o)                       // {zoom, pills, fold, ws} from storage, each kept only when valid (zoom one of day|three|week|month|year; each pill a bool;
                                           // fold a bool; ws an int 0..6); anything else left out; never the anchor (the tab opens at today)
function calSave()                         // localStorage 'factotum.calendar' = JSON {zoom, pills, fold, ws}, in try/catch; the one key the tab writes
function calSpan(zoom, anchor, ws)         // {from, to} ISO: day: anchor; three: anchor..+2; week: the week holding anchor (first day ws, 0 Monday);
                                           // month: that week's first day − 7 .. + 34 (C4); year: Jan 1 .. Dec 31 of anchor's year. Dates at local noon, never UTC
function calMove(zoom, anchor, dir)        // the new anchor: ±1, ±3, ±7, ±28 days; year ±1 year (Feb 29 → Feb 28)
function calSpanWords(zoom, from, to)      // day 'Sat Nov 28, 2026'; year '2026'; else 'Nov 16 – Dec 20, 2026', or 'Dec 28, 2026 – Jan 31, 2027' across years
function calQuery(zoom, anchor, ws)        // {from, to, detail: zoom === 'year' ? 'counts' : 'days', key: `${from}|${to}|${detail}`}
function calNeeds(q)                       // true when no answer, cal.key !== q.key, cal.stale, or cal.res.rev < tray.rev; false while cal.loading, and
                                           // false after a failed ask of the same key until Try again or a new key (no loop)
async function calLoad(q)                  // ++cal.seq; GET /api/calendar?from&to&detail; an older seq dropped; on success cal.res, cal.key, cal.stale = false,
                                           // cal.error = ''; a week_start differing from cal.ws: cal.ws = it, calSave(), and asked again once; then
                                           // afterPress('calendar', render) only while ui.tab === 'calendar', ui.page === null and !typingNow()
function calLay(res, stagedMap, today)     // a copy of res.days in which the page's own staged rows are laid over at once (C15): for each key `<id>:plan`
                                           // whose entry's op is 'plan' and whose id is in res.tasks: the id leaves every planned list; a day matching
                                           // /^\d{4}-\d{2}-\d{2}$/ inside the span gains {id, earlier: day < today, staged: true}; a null day adds nothing;
                                           // for a bare id key whose op is done or drop: every item of that id gains gone: true. Anything else changes nothing
function calLines(day, pills, cap)         // a day of calLay's days → {named: [line…], more: n, counts: [{kind, n, hard}]}: named kinds in the order events,
                                           // due, planned, finished, created, cut at cap; off kinds as counts (due: hard true when any is hard); a kind
                                           // with nothing that day neither named nor counted. line = {kind: 'event'|'due'|'planned'|'finished'|'created', item}
function calCountsHtml(counts, w)          // the foot: CAL_WORD.counts, class c-dh / c-ds / c-pl / c-fi / c-cr / c-ev, each a button data-cal-count="<kind>:<day>"
function calLineHtml(line, res, w, opts)   // one line: due hard '⚑' class k-dh, soft '⚐' k-ds, planned '▸' k-pl (earlier: k-pe), created '＋' k-cr (a closed
                                           // task: k-cr closed), finished '✓' k-fi, event: its time in the mono face then its title, class k-ev; staged:
                                           // class staged; gone: class staged gone; a planned line ends in the task's effort (<small>); data-cal-id,
                                           // data-cal-kind, data-cal-day; every name and title through esc; a due with a time shows the time
function calBarHtml(res, w, q)             // ‹ · Today · › and calSpanWords; the zoom control (data-cal-zoom, aria-pressed); the pills (data-cal-pill, aria-pressed;
                                           // Events only when res && res.events_on) and the legend; under it, once, CAL_WORD.kept when events_on, kept is
                                           // not null and the span leaves it
function calMonthHtml(res, days, w, opts)  // five rows of seven cells from cal.ws: the weekday names, each cell's number (button data-cal-goday; today's
                                           // class today, ringed), up to five named lines, then CAL_WORD.more (button data-cal-more="<day>"), then the foot;
                                           // a past day's cell class past; data-cal-day on the cell (Task 5's drop target)
function calShade(n)                       // 0 for 0; 1 for 1; 2 for 2–3; 3 for 4–6; 4 for 7 and more
function calYearCount(c, pills)            // the day's count of the kinds whose pill is on (due, planned, created, finished, events: Year's rule)
function calMonthTotal(counts, pills, year, month, today)     // {behind, ahead}: day counts before today, and today and after
function calYearHtml(res, w, opts)         // twelve small months (button data-cal-month="<YYYY-MM>" on each name, its total: CAL_WORD.behind for a month
                                           // all past, .ahead for one all ahead, both joined by ' · ' for the month holding today, a zero part left out);
                                           // each day a button data-cal-goday, class s0..s4 (calShade) and past for a day before today; a red dot
                                           // (span.calhard) on a day whose counts.hard > 0, whatever the pills
function renderCalendar()                  // cal.anchor ||= data.today; q = calQuery(…); if (calNeeds(q)) calLoad(q); draws the bar, then loading / failed with
                                           // Try again / the zoom's view from calLay(cal.res, staged, data.today); a res whose key is not q.key draws as loading
function wireCalendar(panel)               // the bar's buttons (‹ › Today: calMove / today; a zoom; a pill: toggles, calSave(), render; Try again), data-cal-goday
                                           // (Day view of that day), data-cal-month (Month anchored at its first day), data-cal-more and data-cal-count (Task 5's
                                           // pop-up list; until then nothing); Task 5 adds the chips, the panel and drag
function calKey(e)                         // a document keydown registered at load: only on ui.tab 'calendar', ui.page null, no ui.sheet, no modifier, the
                                           // target not an input, select or textarea: ArrowLeft / ArrowRight move, Home goes to today, 1–5 the zooms (Day,
                                           // 3 days, Week, Month, Year), Escape closes a pinned pop-up (Task 5); preventDefault on what it takes
```

- **The tab:** `TABS` gains `'calendar'` after `'timeline'`; `api.PAGE_TABS` the same (its route `/calendar` comes from the existing loop); `index.html` gains `<button role="tab" data-tab="calendar" aria-selected="false">Calendar</button>` after Timeline's; `render()`'s `fns` gains `calendar: renderCalendar`; `wire()` gains `wireCalendar(panel);` after `wireStats(panel);`; `load()` gains `cal.stale = true;      // so does the Calendar tab (stage 2): an Apply or an Undo may move its marks` after `stv.at = 0;`. Nothing else of `render`, `wire`, `load`, `trayAnswer`, `onReturn` or `typingNow` changes: a new tray revision is seen by `calNeeds` (`cal.res.rev < tray.rev`) at the render every staged change already causes.
- **Year:** `detail=counts`; nothing drags; a day's button opens Day, a month's name opens Month at its first day.
- **CSS** (`app.css`, tokens only, both themes from `:root` and its dark blocks; no literal colour): `.cal` (the tab), `.calbar` (flex, wraps), `.calnav`, `.calspan`, `.calzoom` (a joined segment; `button[aria-pressed=true]` `--accent` / `--on-accent`), `.calpills` (one row; `button[aria-pressed=true]` `--accent-soft` fill, `--accent` border and text; off: `--surface`, `--muted`), `.callegend`, `.calnote`; `.calgrid` (7 columns `minmax(0, 1fr)`, `--line` borders), `.calcell` (min-height 104px, `--surface`; `.past` `--surface-2` background, text `--muted`; `.over` an `--accent` inset outline for Task 5's drop), `.caldn` (`.today`: `--accent` fill, `--on-accent`, pill radius); `.calln` (one line, `white-space: nowrap; overflow: hidden; text-overflow: ellipsis`, 11.5px, a 2px radius), `.k-dh` (`--crit-soft` fill, `--crit` text, bold, 3px `--crit` left edge), `.k-ds` (1px `--warn` outline, 3px `--warn` left edge, `--warn` text), `.k-pl` (`--accent-soft` fill, `--accent` text; its `small` at the right, `--muted`), `.k-pe` (1px dashed `--accent`), `.k-cr` (1px dotted `--muted`, `--muted` text; `.closed` opacity .7), `.k-fi` (`--ok` text), `.k-ev` (`--muted`; its time `var(--mono)`), `.staged` (as `.chip.staged`: `--accent` fill, `--on-accent`), `.gone` (`text-decoration: line-through`), `.calmore` (10px, `--muted`, a button), `.calfoot` (margin-top auto; `.c-dh` `--crit` bold, `.c-ds` `--warn`, `.c-pl` `--accent`, `.c-fi` `--ok`, `.c-cr`, `.c-ev` `--muted`); `.calyear` (4 months a row; 3 under 1100px; 2 under 701px), `.calmon` (its name a button, its total `--muted`), `.calyd` (square, `--surface-2`; `.s1`–`.s4` `color-mix(in srgb, var(--accent) 22% / 45% / 70% / 100%, var(--surface))`; `.past.s1`–`.s4` the same with `--muted`; `.today` a 2px `--fg` outline), `.calhard` (a 5px `--crit` dot). At `max-width: 700px`: the bar wraps (arrows, Today and the span on one line; the zoom control across the width; the pills one row with `overflow-x: auto` and no wrap), no element wider than the viewport.

- [ ] **Step 1: Write the failing tests** in `tests/test_calendar_page.py` (node-run cuts of the named functions with stubs, as `tests/test_stats_page.py`: `_fn` and `HTML`, `JS`, `NODE` from `tests/test_aloud_page.py`, `_const` for `CAL_WORD`, `cal`, `PLAN_WORD`; stubs for `api` (recording calls), `render`, `afterPress` (runs at once), `typingNow`, `toast`, `localStorage` (a Map, and one that throws), `tray = { rev }`, `staged = new Map()`, `data = { today: '2026-11-28' }`, `PHONE`, `TOUCH`, `ui`; answers built by `calendar_view.read` on a made-up world and passed in as JSON, so the page reads the real shape):
  - `test_the_tab_is_after_timeline_and_has_an_address` (`TABS`, `api.PAGE_TABS`, the `index.html` buttons in the order of the table; `/calendar` serves the page; `parseAddress()` on `/calendar` → `'calendar'`; `ALOUD_TALK_TABS`' line unchanged and without `'calendar'`).
  - `test_the_span_of_each_zoom`: anchor 2026-11-28, ws 0: day 11-28..11-28; three 11-28..11-30; week 11-23..11-29; month 11-16..12-20; year 2026-01-01..2026-12-31; ws 6: week 11-22..11-28, month 11-15..12-19; `calMove`: month +1 → 2026-12-26, −1 → 2026-10-31; week ±7; three ±3; day ±1; year +1 → 2027-11-28; 2028-02-29 year +1 → 2029-02-28; run with `TZ=Pacific/Kiritimati` and `TZ=America/Los_Angeles` in node's environment, the same answers.
  - `test_the_span_words` (`'Nov 16 – Dec 20, 2026'`, `'Dec 28, 2026 – Jan 31, 2027'`, `'Sat Nov 28, 2026'`, `'2026'`, `'Nov 23 – Nov 29, 2026'`).
  - `test_the_state_kept_in_this_browser` (first time: month and D7's pills; `calClean` drops a bad zoom, a pill that is not a bool, ws 7; the anchor is never stored; `calSave` writes only `factotum.calendar`; a throwing storage changes nothing and raises nothing).
  - `test_a_busy_day_draws_five_lines_and_the_rest_as_more` (Review Focus 5): `calLines` on a day with 2 events, 1 hard due, 2 planned, 3 finished, 44 created: default pills → the 2 events, the due and the 2 planned named, `more` 0, counts `✓ 3 finished`, `＋44 made`; Created on → 5 named (the 2 events, the due, the 2 planned), `more` 44, the one count `✓ 3 finished`, no created count; every pill off → no line, five counts; a kind with nothing is neither; the order events, due, planned, finished, created.
  - `test_the_counts_words` (`'⚑ 2 due'` class c-dh when one of two is hard, `'⚐ 1 due'` c-ds, `'▸ 2 planned'` with a passed plan counted, `'＋7 made'`, `'✓ 5 finished'`, `'2 events'`, `'1 event'`).
  - `test_the_month_grid` (35 cells; the weekday row from ws; today's number class today; cells before today class past; the marks' classes per kind: k-dh, k-ds, k-pl, k-pe, k-cr, k-cr closed, k-fi, k-ev; a planned line ends in its effort; a due with a time shows `23:59`; a name `<img src=x onerror=alert(1)>` and an event title with `"` drawn escaped; no Events pill when `events_on` is false; the kept sentence once when the span leaves `kept`, never when `kept` is null).
  - `test_staged_rows_are_laid_over_at_once` (`calLay`: `7:plan` day 2026-12-03 moves 7's planned line there with `staged`; day null removes it; a day outside the span removes it and adds nothing; a `set` under `7:plan`, a day `'fri'` and a day `5` change nothing; `8` done marks 8's lines `gone`; `res` itself is not changed).
  - `test_the_year` (`calShade` 0, 1, 2, 3, 4, 6, 7, 30 → 0, 1, 2, 2, 3, 3, 4, 4; days before today class past; a red dot where `hard > 0` with every pill off; a pill off leaves its kind out of the shade; totals: a past month `'70 behind'`, a later month `'25 ahead'`, November `'52 behind · 3 ahead'`, a month with nothing no total; a day's button opens Day on that day and a month's name Month at its first day).
  - `test_a_new_tray_revision_or_an_apply_asks_again` (`calNeeds`: true with no answer, a new key, `cal.stale`, `res.rev < tray.rev`; false while loading; false after a failed ask of the same key; `load()` sets `cal.stale`; an answer of an older seq is dropped; a different `week_start` stores ws and asks once more, never twice).
  - `test_a_look_sends_nothing_but_the_calendar_read` (Review Focus 2, the zoom and pill half: every zoom, a pill toggled, ‹ › and Today → the recorded calls are only `GET /api/calendar?…`).
  - `test_the_keys` (ArrowLeft / ArrowRight move, Home today, `1`–`5` the zooms; nothing in an input, with Ctrl, Meta or Alt, off the tab, or with a page or the sheet open).
  - `test_every_calendar_word_passes_the_forbidden_words` (`CAL_WORD` lower-cased: none of the eight words of Global Constraints).
  - `node --check factotum/web/app.js`.
- [ ] **Step 2: Run** them and see them fail.
- [ ] **Step 3: Implement;** edit the Task 3 pins.
- [ ] **Step 4: Run** `tests/test_calendar_page.py tests/test_stats_page.py tests/test_settings_nav.py tests/test_public_page.py tests/test_search_edit_page.py tests/test_publish_routes.py tests/test_assist_page.py tests/test_aloud_page.py tests/test_aloud_page_parity.py tests/test_tab_scroll.py tests/test_screen_page.py tests/test_tray_page.py tests/test_planned_page.py`.
- [ ] **Step 5: Commit** by path.
- [ ] **Step 6: The lead's look** (Global Constraints), Month and Year on the copy: the bar at 1280, 1440 and 390 px; the five pills on and off; a month of real data legible (the busiest created day, long names cut with an ellipsis); today ringed; past days dimmer; Year's ramps and red dots in both themes; no sideways scroll at 390 px; the network panel shows only `/api/calendar` while zooming. Timing of `/api/calendar` for Month and Year on the copy into the ledger. Findings to the ledger's list, or back to the builder now when they block use.

---

### Task 4: Week, 3 days and Day: the hour grid and the Day view's cards   (builder: opus · review: sonnet)

Read first: Task 3's block, the W1 mockup (`2-toggles-and-week.png`) and the "same Tuesday at each zoom" strip of `3-names-popup-year-phone.png`. One Sonnet review (the lead's ruling: no page task goes unreviewed); the lead's look and the whole-stage reviewer follow.

**Files:** Modify `factotum/web/app.js`, `app.css`, `tests/test_calendar_page.py`.

**Interfaces.** Consumes Task 3's names, `res.tasks`, `dayWords`, `PLAN_WORD`. Produces (`CAL_WORD` gains on its line: `allDay: 'all day'`, `head: '{day} · {n} planned'`, `headNone: '{day}'`, `notPlanned: 'not planned'`, `dueOn: '⚐ due {day}'`, `dueHardOn: '⚑ due {day}'`, `plannedOn: '▸ planned {day}'`, `kinds: { dueHard: 'Hard due date', dueSoft: 'Soft due date', planned: 'Planned', earlier: 'Planned earlier', plannedToday: 'Planned today', created: 'Created', finished: 'Finished', event: 'Event' }`, `origin: { recording: 'from a recording', canvas: 'from Canvas', mail: 'from a mail', hand: 'by hand', chat: 'from Chat', claude: 'by Claude', calendar: 'from the calendar', planner: 'by the planner' }`, `bell: '🔔'`):

```js
const CAL_HOUR_PX = 40;                    // on the CAL_WORD line's neighbour: px per hour of the grid
function calHours(days, isoList)           // {h0, h1}: 7 and 21, widened to the earliest whole hour of an event start, a reminder or a timed due on those
                                           // days and the latest end (rounded up), never outside 0..24
function calBlock(start, end, h0)          // {top, height} in px: top (start − h0) × CAL_HOUR_PX / 60 per minute; height at least 18; end '24:00' allowed;
                                           // no end: 30 minutes
function calSecond(line, t, w)             // 3 days' second line: '<project> · ' + the task's other date: a planned line → CAL_WORD.dueOn / dueHardOn with
                                           // dayWords(due_day), or nothing; a due line → plannedOn with dayWords(planned), or notPlanned
function calStripHtml(day, res, w, opts)   // the "all day" strip: due without a time, planned (with effort), named finished and created, then the counts;
                                           // names on up to two lines (class two); cut at 8 lines, then CAL_WORD.more; opts.wide (3 days): whole names and calSecond
function calGridHtml(isos, res, w, opts)   // the gutter (HH:00 in the mono face) and one column per day (data-cal-day): events as .calblk at their hours
                                           // (all-day events go to the strip), a reminder as .calbell (a dashed line, the bell and its time), a timed due as
                                           // .calduel (a --crit line, '⚑ HH:MM' and the name cut); the grid scrolls to h0 when drawn
function calWeekHtml(res, days, w, opts)   // seven columns (three wide ones for 3 days, opts.wide): a header per day (CAL_WORD.head with dayWords, the count of
                                           // planned tasks only, C10: no hours total; today's header marked), the strips, the grid
function calCardHtml(line, t, w, today)    // a Day view card: the kind and time as a small heading (kinds.*, 'PLANNED TODAY · M', 'HARD DUE DATE · 23:59'), the whole
                                           // name, the project, Task-N, origin words, its dates (due, planned, created, finished), why now, its links (calLinkWords,
                                           // Task 5; until then the kinds' plain words), the next reminder, head (where it stands), the pop-up's buttons
                                           // (calButtonsHtml, Task 5; until then none). Every value through esc
function calDayHtml(res, days, w, opts)    // the hour grid on the left, the cards on the right (on a phone under the grid): one card per task line of the day,
                                           // in the order events (no card), due, planned, finished, created; the day's header as Week's
```

- **CSS:** `.calwk` (grid: gutter 44px + N `minmax(0, 1fr)`), `.calwh` (`.today` bold `--accent`), `.calstrip` (`--surface`, min-height 48px; `.calln.two` `white-space: normal; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical`), `.calhours` (a scroll box, max-height 560px desktop), `.calgut` (`var(--mono)` 9.5px `--muted`), `.calcol` (relative; hour lines from a `linear-gradient` of `--surface-2` every `CAL_HOUR_PX`), `.calblk` (absolute; `--surface-2` fill, 3px `--muted` left edge, the time `var(--mono)` `--muted`), `.calbell` (absolute; 1px dashed `--muted` top), `.calduel` (absolute; 2px `--crit` top, `--crit` bold text), `.calday` (grid: hours 280px + cards `1fr`; one column under 701px), `.calcard` (`--surface`, 1px `--line`, 3px left edge in the kind's colour: `--crit`, `--warn`, `--accent`, `--muted`, `--ok`), `.calcard .ctx` (`--muted`). At 390 px 3 days keeps three columns with names on two lines; Day stacks.

- [ ] **Step 1: Write the failing tests** (in `tests/test_calendar_page.py`):
  - `test_the_hour_grid_spans_seven_to_nine_and_widens` (nothing → 7, 21; an event 06:30–07:15 → 6, 21; a reminder 22:10 → 7, 23; a due 23:59 → 7, 24; an event to '24:00' → 7, 24).
  - `test_a_block_sits_at_its_time` (`calBlock('10:00', '11:15', 7)` → top 120, height 50; `('10:00', '10:05', 7)` → height 18; `('23:00', '24:00', 7)` → top 640, height 40; no end → height 20).
  - `test_the_week_strip_and_grid` (headers `'Tue Dec 1 · 1 planned'` and a day with none `'Wed Dec 2'`; the strip holds the date-only due, the planned line with its effort, the named finished and created, the counts; a timed due is a .calduel in the grid and not in the strip; a reminder a .calbell with the bell and `09:00`; an all-day event in the strip, a timed one a .calblk; nine lines → 8 and `'+1 more'`; names class two).
  - `test_three_days_second_line` (`'Reading group · ⚐ due Tue Dec 8'` on a planned line; a hard due `'⚑ due …'`; a due line `'not planned'`; a due with a plan `'▸ planned Tue Dec 1'`; whole names, no ellipsis class).
  - `test_the_day_cards` (heading `'HARD DUE DATE · 23:59'` and `'PLANNED TODAY · M'` as drawn by CSS upper-case from `'Hard due date · 23:59'`; whole name; project; `Task-212`; `'from a recording'`; why now; head; a finished task's card says Finished with its day; an unknown origin says nothing).
  - `test_others_text_is_drawn_as_text_in_week_and_day` (an event title, a name, a why-now, a link's name, a reminder's label and a head each holding `<img src=x onerror=alert(1)> & "q"` appear only escaped).
- [ ] **Step 2: Run** them and see them fail.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_calendar_page.py tests/test_aloud_page.py tests/test_aloud_page_parity.py tests/test_stats_page.py tests/test_settings_nav.py`.
- [ ] **Step 5: Commit** by path.
- [ ] **Step 6: The lead's look:** Week, 3 days and Day at 1280, 1440 and 390 px, light and dark: the strip legible with two-line names, the grid's blocks at their hours and widened on a day with an early event, the bell and due lines, the Day cards beside (desktop) and under (phone) the grid, the grid scrolled to its first hour.

---

### Task 5: The pop-up, "Not on a day yet", dragging, the phone   (builder: opus · review: opus)

Read first: stage 1's `stagePlan`, `planPickHtml`, `wirePlan`, `planRefusal`, `act`, `jumpTo`, `openTask`, `wireRail`'s drag (the precedent), `wire()`'s hand-rolled double click (`lastTap`), `renderSheet` / `bottomRule` / the phone's one-thing-at-the-bottom rule (`page.md`), `publicHostSync`. The reviewer checks: nothing but Done, a plan and Open acts; a look writes and sends nothing; a past day stages nothing; nothing drags on a phone, a touch screen or Year; the pop-up's text through `esc`; the bottom bar joins the phone's bottom rules.

**Files:** Modify `factotum/web/app.js`, `app.css`, `tests/test_calendar_page.py`.

**Interfaces.** Consumes Tasks 3 and 4, `stagePlan`, `planPickHtml`, `wirePlan`, `planRefusal`, `PLAN_WORD`, `ui.planOpen`, `act`, `jumpTo`, `openTask`, `dayWords`, the answer's `took`. Produces (`CAL_WORD` gains `rows: { project: 'Project', due: 'Due', created: 'Created', whyNow: 'Why now', planned: 'Planned', linked: 'Linked', reminder: 'Reminder', finished: 'Finished' }`, `soft: 'soft date'`, `hard: 'hard date'`, `effort: 'effort {e}'`, `noPlan: 'Not on a day yet'`, `open: 'More ▾'`, `less: 'Less ▴'`, `otherLink: 'and 1 other link'`, `otherLinks: 'and {n} other links'`, `otherRem: 'and 1 other reminder'`, `otherRems: 'and {n} other reminders'`, `link: { stepOf: 'Step {n} of {of} of “{name}”', steps: '{done} of {total} steps done', waitsOn: 'Waits on “{name}”', waitedOn: 'Waited on “{name}”, now closed', frees: 'Frees “{name}”', mergedInto: 'Merged into “{name}”', mergedFrom: 'Merged from “{name}”' }`, `done: '✓ Done'`, `openTask: 'Open'`, `inGoogle: 'Open in Google Calendar'`, `took: 'took {t}'`, `side: 'Not on a day yet · {n}'`, `sideSub: 'Open tasks with no planned day, most pressing first. Drag one onto a day.'`, `sideSubPhone: 'Tap one to plan it.'`, `showMore: 'Show more'`, `noDate: 'no date'`, `fold: 'Hide'`, `unfold: 'Not on a day yet'`, `bottom: '{n} not on a day yet'`, `planSome: 'Plan some ›'`, `close: 'Close'`, `listHead: '{day} · {kind}'`):

```js
function calLinkWords(l, w)               // one L in words, every name through esc and put in with .replace('{name}', () => esc(name)); a waits_on whose other is
                                          // closed: waitedOn
function calPopRows(t, w, more)           // [[key, label, html, cut]] in the order Project, Due, Created, Why now, Planned, Linked, Reminder (D11); an open task:
                                          // a row with nothing is left out, except Planned, which says noPlan; Due '⚐ Tue Dec 8, soft date' / '⚑ Tue Dec 1,
                                          // 23:59, hard date'; Created '<day>, <origin words>'; Planned '<day> · effort M'; Why now, Linked and Reminder cut
                                          // (cut true) unless more has the key; Linked shows its first link + otherLink(s) cut, every link when opened;
                                          // Reminder '🔔 Tue Dec 1, 09:00 · <label>' + otherRem(s), every waiting reminder when opened. A closed task: Project,
                                          // Finished ('✓ Thu Nov 26' + ' · took about an hour' when took), Created. No 'Where this stands' (C14)
function calButtonsHtml(t, w)             // an open task: Done (data-cal-done), Move plan… (PLAN_WORD.move) or Plan for… (PLAN_WORD.planFor) when no plan
                                          // (data-cal-plan), Open (data-cal-open); with ui.planOpen === t.id the picker planPickHtml(t.id) under them. No Clear
                                          // (D12). A closed task: Open only
function calPopHtml(pop, res, w)          // pop = {kind: 'task'|'event'|'list'|'unplanned', id, day, ev, listKind, pinned, more: Set, x, y}: a task: 'Task-N · <status>',
                                          // the name (never cut), calPopRows (a cut row: class cut and a More button data-cal-rowmore="<key>"), calButtonsHtml;
                                          // an event: its title, its time ('All day' or 'HH:MM–HH:MM'), and the link only when it starts with 'https://'
                                          // (target _blank, rel noopener), no buttons; a list (a count or +N more): CAL_WORD.listHead, then one line per task of
                                          // that kind that day (data-cal-id), a line opening its pop-up in the same frame; 'unplanned': the panel's lines (phone)
function calPopSync()                     // creates #cal-pop (div.calpop, role dialog, hidden) beside #panel once; draws calPopHtml(cal.pop, …) only when the markup
                                          // changed (a typed date in the picker survives an answer), wires its buttons and wirePlan(el); positions it beside the
                                          // anchor's rect, kept inside the viewport (desktop) or as a bottom sheet (class sheet, TOUCH() or PHONE()); hidden with
                                          // no cal.pop, off the tab or under a page. Called from wireCalendar
function calPopOpen(p, pinned)            // cal.pop = p (pinned kept when it was already pinned for the same thing); calPopSync(). Sends nothing
function calPopClose()                    // cal.pop = null; ui.planOpen = null when it was the pop-up's task; calPopSync()
function calTap(id, kind, day, el)        // one click: pins the pop-up; a second click on the same id within 400 ms (cal.tap, by hand: a redraw can replace the
                                          // node) is the double-click: calOpen(id). On TOUCH(): the sheet, no double-tap
function calOpen(id)                      // PHONE() ? openTask(id) : jumpTo(id, false) (D13; a task on neither list opens its read-only page)
function calUnplanned(res, stagedMap)     // {ids, n}: res.unplanned.ids less every id with a staged '<id>:plan' day; ids whose staged plan is null and that are open
                                          // in res.tasks put first (staged), not already listed
function calSideHtml(res, w, opts)        // the panel (desktop; Day, 3 days, Week and Month): CAL_WORD.side, sideSub, twelve lines (cal.more: all) then showMore;
                                          // a line: the name on two lines, then '⚑ Dec 15' / '⚐ Dec 9' / noDate, and the effort; data-cal-id, data-cal-kind
                                          // 'unplanned', draggable="true" on a desktop; a fold button (cal.fold, calSave); the panel is a drop target
                                          // (data-cal-drop="panel")
function calDraggable(line, opts)         // true only for a planned line or a panel line, not gone, on a desktop (!PHONE() && !TOUCH()), zoom not year
function calDrop(id, from, day)           // from 'panel' or 'plan', day an ISO or 'panel': a day → stagePlan(id, day) (a past day: stagePlan refuses with
                                          // PLAN_WORD.past as a toast and stages nothing); 'panel' from 'plan' → stagePlan(id, null); anything else nothing
function calMarks(day)                    // the phone's Month marks: up to four of '●' m-dh (hard), '○' m-ds (soft), '●' m-pl (planned), '▪' m-ev (event),
                                          // in that order, then '+N' for the rest
function calSelHtml(res, days, iso, w)    // under the phone's Month and Week: the day's header ('Tue Dec 1 · 1 planned · 1 due'), every named kind with names on
                                          // two lines, then the counts; for Week also the day's strip and hour grid (Task 4's functions)
function calBottomHtml(res, w)            // the phone's bar: CAL_WORD.bottom and a planSome button (data-cal-sheet), drawn only when !staged.size (the tray
                                          // holds the bottom then) and on Day, 3 days, Week and Month
function calDocClick(e)                   // a document click registered at load: a pinned pop-up closes on a click outside it and outside a chip
```

- **Hover and pin (desktop):** `pointerenter` on a task chip or a panel line starts `cal.hoverT` (350 ms) → `calPopOpen(p, false)`; `pointerleave` from the chip and from `#cal-pop` starts `cal.leaveT` (200 ms) → `calPopClose()` unless pinned; one click pins; More pins; Esc (`calKey`) and a click elsewhere (`calDocClick`) close a pinned one. No hover on a touch screen; a tap opens the sheet (D15).
- **Wiring in `wireCalendar`:** `[data-cal-id]` chips and lines (hover, `calTap`, `dragstart` with `text/plain` `"<id>:<plan|panel>"` when `calDraggable`), `[data-cal-day]` cells and grid columns (`dragover` adds `.over`, `drop` → `calDrop`), `[data-cal-drop=panel]`, `[data-cal-more]` and `[data-cal-count]` (`calPopOpen({kind: 'list', …}, true)`), the fold and Show more, `[data-cal-sheet]` (`calPopOpen({kind: 'unplanned'}, true)`), the phone's day taps (`cal.sel`), then `calPopSync()`. Done: `act(id, 'done')`; Move plan… / Plan for…: `ui.planOpen = id` and a redraw of the pop-up (the picker's day buttons and date box through stage 1's `wirePlan`, which stages through `stagePlan`); Open: `calOpen(id)`.
- **The phone (D15, §6.7):** Month draws `calMarks` per cell and `calSelHtml` of `cal.sel` (today when unset) under the grid; Week a strip of seven cells with marks and `calSelHtml` of the selected day with its strip and hour grid; 3 days and Day as Task 4 (Day's cards under the grid); Year two months a row (Task 3's CSS); the panel is the bottom bar and the `unplanned` sheet; nothing drags.
- **CSS:** `.calpop` (fixed, max-width 380px, `--surface`, 1px `--line`, radius 8px, a shadow, `z-index` above the panel and under the tray; `.sheet`: bottom 0, full width, max-height 80vh, scrolls), `.calpop .num` (`var(--mono)` `--muted`), `.calpop .rows` (grid 84px `1fr`), `.calpop .cut` (two lines clamped as `.calln.two`), `.calpop .rowmore` (a link-styled button, `--accent`), `.calside` (230px, `--surface`, 1px `--line`, radius 6px; `.folded` a 28px strip with the unfold button; `.t` lines with `cursor: grab`, `small` `--muted`, `.h` `--crit` bold, `.s` `--warn`; `.over` an `--accent` outline), `.calmain` (flex: the view, then the panel), `.calmarks` (`.m-dh` `--crit`, `.m-ds` `--warn`, `.m-pl` `--accent`, `.m-ev` `--muted`), `.calsel`, `.calbottom` (fixed bottom bar on a phone; `body.kb-open .calbottom { display: none }`; never drawn with the tray, the sheet or a page). At 390 px: no element wider than the viewport, the pop-up a sheet.

- [ ] **Step 1: Write the failing tests** (in `tests/test_calendar_page.py`; stubs for `act`, `stagePlan` (stage 1's, cut with `planRefusal` and `PLAN_WORD`, `stageExtra` recorded), `jumpTo`, `openTask`, `planPickHtml`, `wirePlan`, a fake `#cal-pop` element and `document.getElementById`):
  - `test_the_popup_rows_in_order` (D11: an open task with everything → keys `project, due, created, whyNow, planned, linked, reminder` in that order; the name and Project, Due, Created, Planned never cut; Why now, Linked, Reminder cut with a More; `'⚐ Tue Dec 8, soft date'`, `'⚑ Tue Dec 1, 23:59, hard date'`, `'Wed Nov 25, from a recording'`, `'Tue Dec 1 · effort M'`, `'Step 2 of 4 of “Give the talk”'` + `'and 1 other link'`, `'🔔 Tue Dec 1, 09:00 · Start the slides'` + `'and 1 other reminder'`; with More opened every link and reminder listed; a task with no project, why now, links or reminders → Project, Why now, Linked, Reminder rows absent, Planned `'Not on a day yet'`, and the button `'Plan for…'`; no row and no button says Clear; no "Where this stands").
  - `test_a_finished_task_an_event_and_a_count` (`'✓ Thu Nov 26 · took about an hour'`, one button Open; an event: title escaped, `'10:00–11:15'`, a link only for `https://`, a `javascript:` link drawn as no link, no buttons; `+3 more` and `'✓ 5 finished'` list their tasks in the frame and a line opens that task's pop-up there).
  - `test_a_look_sends_nothing_but_the_calendar_read` extended (Review Focus 2): hover, pin, More, Less, a count's list, the panel's fold and Show more, Esc → no recorded call at all, no `/api/tasks/` path, `taskOpened` never called, `staged` unchanged.
  - `test_done_move_and_open` (Done → `act(212, 'done')`; Move plan… → `ui.planOpen === 212` and the picker in `#cal-pop`; a picked day → `stagePlan(212, '2026-12-03')`; Open on a desktop → `jumpTo(212, false)`, on a phone → `openTask(212)`; two clicks on a chip 300 ms apart → Open; 500 ms apart → pinned, no Open; a finished task's Open → `jumpTo`).
  - `test_drop_stages_a_plan_and_refuses_a_past_day` (Review Focus 3: a panel line onto 2026-12-03 → a `7:plan` row with day 2026-12-03; a planned chip onto 2026-12-05 → the same key, the new day; a planned chip onto the panel → day null; onto 2026-11-27 → the toast `PLAN_WORD.past` and nothing staged; due, created, finished and event lines carry no `draggable`; nothing draggable with `PHONE()`, `TOUCH()` or the Year zoom; a gone line not draggable).
  - `test_the_staged_plan_is_drawn_at_once` (after `calDrop`, the next draw of the same `res` shows the line on its new day with class staged and the task out of the panel; a cleared one first in the panel, staged).
  - `test_the_panel` (heading `'Not on a day yet · 37'`; twelve lines then Show more, all after it; a line: the name, `'⚑ Dec 15'` with class h, `'⚐ Dec 9'` class s, `'no date'`, the effort; the fold kept in `factotum.calendar` and read back by `calClean`; no panel on Year).
  - `test_the_phone_month_week_and_bottom_bar` (`calMarks`: hard, soft, planned, event in that order, four then `'+2'`; a tap selects a day and `calSelHtml` draws its header `'Tue Dec 1 · 1 planned · 1 due'`, two-line names and counts; Week's strip and the selected day's grid; the bar `'37 not on a day yet'` and `'Plan some ›'` only with an empty tray; it opens the `unplanned` sheet; a line there opens its pop-up, whose Plan for… plans it).
  - `test_esc_and_a_click_elsewhere_close_a_pinned_popup` (and a hover pop-up closes on leave after the delay; a pinned one does not).
  - `test_hostile_text_in_the_popup` (every value of T and an event as in Task 4's hostile test, escaped; a name with `$&` drawn as written).
- [ ] **Step 2: Run** them and see them fail.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_calendar_page.py tests/test_planned_page.py tests/test_tray_page.py tests/test_screen_page.py tests/test_aloud_page.py tests/test_aloud_page_parity.py tests/test_assist_page.py tests/test_stats_page.py tests/test_settings_nav.py tests/test_public_page.py tests/test_review_page.py`.
- [ ] **Step 5: Commit** by path.
- [ ] **Step 6: The lead's look** on the copy, at 1280, 1440 and 390 px, light and dark, every zoom: hover and pin a pop-up beside a chip near each edge of the screen (kept inside the viewport); More and Less; a long why-now and eight links; a finished task and an event; a count's list; Done, then the tray and Apply, then Undo from History (the chip comes back); drag from the panel onto a day, a planned chip onto another day and onto the panel, a drop on yesterday (the toast); the panel's fold and Show more; on the phone the marks, a tapped day's list, the Week strip, the bottom bar and its sheet, a pop-up as a sheet with Plan for…; nothing sideways at 390 px. Then, on the same copy, the database checked by hand: `changes`, `runs` and every `neighbours_seen_at` as before the looks except for the batches the lead applied.

---

### Task 6: The documents   (builder: sonnet · review: none)

Written with Write or Edit only (never a heredoc). The lead reads the diff.

**Files:**
- `SPEC.md`: §6 the events table and the daily wide fetch (`calendar_events`, `keep_days_back` / `keep_days_ahead`, the prune, the window in the owner's zone, declined events not drawn); §9 the Calendar tab (§6.1 to §6.8 of the design, as built, with this plan's decisions: the answer's shape in brief, `+N more` listing in the pop-up, the keys).
- `docs/conventions/page.md`: dated bullets, each with its code and test: the tab after Timeline, its state in `factotum.calendar` and stale in `load()`, asked again by its own render when `rev < tray.rev` (`calNeeds`; `::test_a_new_tray_revision_or_an_apply_asks_again`); the page lays its own staged plan and Done over the answer (`calLay`; `::test_staged_rows_are_laid_over_at_once`); the pop-up is `#cal-pop` outside `#panel`, drawn only when its markup changed, and a look sends nothing (`::test_a_look_sends_nothing_but_the_calendar_read`); only planned chips and panel lines drag, never on a phone, a touch screen or Year (`::test_drop_stages_a_plan_and_refuses_a_past_day`); the bottom bar joins the phone's one-thing rule; the keys (`calKey`); no Talk on the tab.
- `docs/conventions/core.md`: `GET /api/calendar` is a read route on `_read_conn()` with one read transaction, never `commit_lock`, no press entry (`tests/test_calendar_route.py::test_a_read_writes_nothing`); its finished and created come from `stats.facts` (`::test_finished_agrees_with_stats`); `__main__._not_migrated` names the first TWENTY-EIGHT missing items.
- `docs/conventions/inputs.md`: `calendar_events` written only by `gcal.store` / `prune` (`tests/test_calendar_events.py::test_only_gcal_writes_calendar_events`); the sweep stores what it fetched, `calendar_keep` once a day; a naive window is the owner's wall clock (`::test_a_naive_window_is_the_owners_local_time`); an all-day `end_at` is the last day covered; `start_at` / `end_at` and why.
- `docs/OPEN_POINTS.md` "Known open points after the Calendar tab, stage 2": a timed event that crosses midnight is drawn on its first day only; the `calendar_events` rows of a changed `calendar_id` outside the window stay until pruned; the calendar's answer reads Stats' whole record (its measured time, Task 3's ledger line); anything Task 7's review carried to the list.
- `docs/HISTORY.md`, `docs/CODEMAP.md` (the Calendar tab: what to read first, `calendar_view.py`'s functions, the route, `gcal`'s new functions, the table, the page's `cal…` functions, the tests).
- `skills/factotum-ops/SKILL.md`: one row in a new short table after the task stats one, "The Calendar tab (<the release day>)": `calendar_keep` | once a day after midnight, when the calendar is on | one wide read of Google Calendar into `calendar_events` (90 days back, 370 ahead; free); off with the calendar; and the version line moves to the day Task 6 is committed.
- `CLAUDE.md`: stage 1's line under "What exists" becomes "- **The planned day and the Calendar tab** (<stage 1's day>, <the release day>; stages 1 and 2 of three): `…/2026-11-28-calendar-and-planned-day-design.md`; the plan by voice follows." (no new line).
- `docs/SETUP.md` §18: "This release: the Calendar tab (stage 2)", in the shape of the last entry: the deploy line pinned to the reviewed commit; the checks after (below); the back-out (the previous commit and a restart; `calendar_events` and `state.calendar.kept` stay, unused); that the ops skill zip is uploaded again; what he sees.

- [ ] **Step 1: Write** (Task 7's results are filled in by the lead where marked); **commit** by path.

---

### Task 7: The suite, the rehearsal, the review, the fix pass, the release   (the lead's)

- [ ] **Step 1: The whole suite** on the Task 6 head, output in the ledger's folder; name by test that the golden walk (`tests/test_review_walk_parity.py`), the said recording (`tests/test_review_said.py`), the differential, `tests/test_aloud_page.py`, `tests/test_aloud_page_parity.py`, the screen and as-applied parities and `tests/test_core.py::test_calendar_fetch_parses_google_events` passed unedited.
- [ ] **Step 2: The rehearsal** on a backup-API copy, migrated by a `serve` started from the worktree on port 8751 (`--no-scheduler --no-claude`, `PATH=/usr/bin:/bin`), the owner's config read, never edited: `calendar_events` exists and is empty; the copy's events filled by ONE call of the worktree's `gcal.keep_job` on the copy (a scratchpad script; it prints its summary line only; it is free and writes only the copy); `GET /api/calendar` for this Month, this Week, a Day and this Year 200, each timed; the answer's size for Month; `/api/tasks`, `/api/lists`, `/api/review` equal to the deployed build's server on the same copy (nothing of them changed); the brief printed by the worktree (`FACTOTUM_DB=COPY … brief`, prints, sends nothing) and by the deployed build: they may differ only in the events at the window's edges (the window fix), which the lead names. Results into SETUP §18. Never `tick` on a copy.
- [ ] **Step 3: The back-out tried** on that copy: the deployed build's server reads it (it never reads `calendar_events` or `state.calendar.kept`) and answers its routes.
- [ ] **Step 4: ONE whole-stage reviewer (opus)**, given the branch's diff from `planned-day` and the design, not this plan's conclusions; ONE fix pass by a fresh builder with a precise brief (the review's findings, the looks', the end-of-stage list); the lead reads its diff; **the whole suite again** on the fixed head.
- [ ] **Step 5: The release WAITS FOR THE OWNER'S WORD**, and after stage 1's (stage 2 is merged after stage 1, never alone). The lead reports stage 2 ready, with its looks and its timings. When he orders it: by SETUP §18's guarded line, merged and restarted as one step pinned to the reviewed commit, after one look that no Claude run is in flight (`ps -eo pid,args | grep '[c]laude -p'`) and a backup through the backup API. After: `user_version` 3; `calendar_events` exists; the Log shows one `calendar_keep` row within the first tick (the calendar on) and `state.calendar.kept` set; `GET /api/calendar` for this month 200; the tab at `/calendar` draws on a desktop and a phone. Then tell the owner: what the tab shows and how to plan by dragging or Plan for…; that the pills name or count; that opening a pop-up changes nothing; that the ops skill zip needs uploading again.

---

## Review Focus

The five inputs most likely to bite the owner in use, most likely first; each has its test in the task named.

1. **The wrong day.** A task created late in the evening, a due with an offset, a finished task: each on the owner's day, and "✓ 5 finished" equal to what Stats counts for that day. Task 2, `test_days_around_midnight_and_the_zone_offset`, `test_finished_agrees_with_stats`; Task 3, `test_the_span_of_each_zoom` (run in two zones).
2. **A look that writes.** Hovering, pinning, More, a count, a zoom or a pill must send nothing but the calendar's own read, and that read must write nothing (no `neighbours_seen_at`, no `changes`, no `runs`). Task 2, `test_a_read_writes_nothing`; Tasks 3 and 5, `test_a_look_sends_nothing_but_the_calendar_read`.
3. **Planning by dragging.** A task from the panel onto Thursday shows there at once as staged and leaves the panel; a planned chip moves or goes back to the panel; yesterday is refused with "A plan is for today or a later day." and nothing staged; nothing drags on the phone. Task 5, `test_drop_stages_a_plan_and_refuses_a_past_day`, `test_the_staged_plan_is_drawn_at_once`; Task 3, `test_staged_rows_are_laid_over_at_once`.
4. **Events that lie.** An event he deleted in Google still drawn, a two-day all-day event drawn three days, a declined meeting drawn, events drawn with the calendar switched off, or the window shifted by his zone's offset. Task 1, `test_store_replaces_inside_the_window_and_keeps_outside`, `test_an_all_day_end_is_the_last_day_it_covers`, `test_a_naive_window_is_the_owners_local_time`; Task 2, `test_declined_and_switched_off_events_are_not_drawn`.
5. **An unreadable month.** The day with 44 created tasks and long names: five named lines, "+N more", the rest as counts, names cut with an ellipsis, nothing spilling into the next day. Task 3, `test_a_busy_day_draws_five_lines_and_the_rest_as_more`, `test_the_month_grid`, and Task 3's look.

## Found in the spec

1. **"+N more"** (§6.1 says a click on it opens the Day view; §6.4 lists "+3 more" among the counts whose click lists the day's tasks in the pop-up frame): the plan follows §6.4 for "+N more" and for every count, and a day's NUMBER opens the Day view (§6.1), so both ways exist and neither leaves the month by surprise.
2. **The window fix and the other readers** (§6.9: "the fix belongs in `fetch_events` and those callers", and later "the other readers of events … are not changed"): the fix is in `fetch_events` alone (a naive time is the owner's wall clock), so no caller is edited; but the brief, the planner, the recording sync and `calendar-check` then ask Google for the instants they meant, so the events at their windows' edges change (today they ask a window shifted by the zone's offset). Their output's shape and words do not change. The rehearsal names the difference (Task 7, Step 2).
3. **Column names** (§6.9 suggests `start`, `end`): `start_at`, `end_at`, because `END` is an SQL keyword.
4. **Opening a pop-up without `GET /api/tasks/{id}`** (§6.4): the route's `peek=1` stamps nothing (api.py:922-931) but reads History, mentions and hand-offs on the shared connection; a hover per chip would make that a request per pointer move. The details ride in the calendar's answer instead (`tasks`), so a pop-up fetches nothing.
5. **Created counts every task** (C3): a create taken back by Undo (`closed_by` `undo`) never arrived and is left out; Stats' facts leave it out of its counts the same way.
6. **Finished** (§6.2, C2: `definitions.finished` on `definitions.close_day`): those two need the Canvas state, who closed it, whether it was imported and the history's first day; the route reads them from `stats.facts`, one `stats.read` per answer, the same reading the Stats panels make, so the two agree by construction. Its time on the owner's data is measured in Task 3's look and Task 7.
7. **Year's month totals** (§6.3: "Each month names its total"): a past month says "{n} behind", a later one "{n} ahead", the month holding today both ("52 behind · 3 ahead"), as the approved mockup labels them.
8. **"Events are kept from {day} to {day}"** (§6.9): before the first wide fetch there is no kept window; nothing is said then, and the events the sweep stored are drawn.
9. **Reminders** (§6.3 draws them in the hour grid; §6.2 gives them no kind or pill): drawn in the hour grid of Week, 3 days and Day whatever the pills, never in Month or Year, never counted.
10. **A key for Today** (§12: "clear of the keys rows already use"): `t` is a row key (Top), so Today is `Home`; ← → move; `1` to `5` choose the zoom.
11. **A new tray revision** (§6.8: "asks again when a new tray revision arrives, as the lists do"): the lists are asked from `trayAnswer`, which this plan does not edit; the calendar is asked by its own render when its answer's `rev` is behind `tray.rev`, and the page lays its own staged rows over the answer at once, so a drop shows where the task landed before any answer.
12. **"Staged plans counted as plans"** (§6.6): a staged clear (a chip dragged onto the panel) puts the task at the panel's top, marked staged, until the next answer orders it among the rest.
13. **A timed event across midnight** (§6.2: "its own day and time"): drawn on the day it starts, its block running to the grid's end; OPEN_POINTS.
