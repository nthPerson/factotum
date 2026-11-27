# Task Stats, Stage 1a ("The record") Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** From this release on Factotum keeps what nothing can rebuild later: a nightly snapshot of the open list with the day's activity counts, what Canvas said of each item, each recording's length, the owner's own answers about how much of his time a finished task took, his start marks, and the rows that will ask "how long" and "why dropped" on Review.

**Architecture:** Eight additive tables and no migration step. Three new batch ops write records beside a task (never a task field) and are undone by marking the row removed. Two scheduler jobs are added: a daily `stats_snapshot` on the line before `expire`, and a five-minute `followups` job that is the only maker of question rows besides the toast's route. `canvas.sweep` and `sync_file.run` each gain one write of their own. The page gains one toast line after an Apply outside Review, a "Working on it" button, words for the new change fields and one Settings switch. Nothing on Review's path is edited and no Claude run is added.

**Tech Stack:** Python 3, SQLite (WAL), FastAPI, httpx (Canvas, with `MockTransport` in tests), plain JS in `factotum/web/app.js`, pytest with pytest-xdist, node for the page tests.

**Spec:** `docs/superpowers/specs/2026-11-25-task-stats-design.md` (binding; for 1a: §3, §4.1, §4.3, §4.5, §4.7, §4.8.1 to §4.8.5 and §4.8.11, §7, §17, §18, §19, §20, §22, §23, §24). Research where the spec points at it: `docs/superpowers/research/2026-11-25-task-stats/effort-and-time.md` (§6, §11), `followup-review-items.md` (R1), `data-and-definitions.md` (§2.3), `app-fit.md`. `CLAUDE.md` for the conventions, each naming its test. Where this plan and the spec differ, the difference is listed under "Found in the spec" with its reason.

## Global Constraints

- Work only in the worktree `.worktrees/stats1a` on the branch `task-stats-1a`, made from `main` after Task 0's documents commit. The main checkout outside `.worktrees` is the LIVE system: never edit it, never run a command against its database, never start a server on port 8750. Every shell command starts with an explicit `cd` into the worktree.
- Never open, print or copy `.env` or `config/factotum.yaml`. Tests read `tests/fixtures/factotum.fixture.yaml`.
- Stage 1a builds exactly the row "1a The record" of spec §22 and nothing of 1f, 1s, 1v, 1b, 1t, 2 or 3. In particular: no Stats tab, no engine, no `factotum/stats.py`, no tool, no `stats` command, no item on Review, no spoken word, no matcher entry, no guide entry, no catch-up seed, no tag code.
- **Nothing on Review's path is edited:** `review_queue.py`, `review_decide.py`, `review_pass.py`, `review_mcp.py`, `review_cards.py`, `walk.py`, `tray.py`, `recommend.py`, `spoken.py`, `lifecycle.py`, `aloud/*`, `mcp_server.py` and `prompts/*` are not touched, with ONE exception named in Task 4 (one SQL condition in `aloud/assist.py::changed_since`). `tests/golden/*`, `tests/frozen/*`, `tests/js/*`, `tests/test_review_said.py`, `tests/test_review_walk_parity.py`, `tests/test_aloud_page.py` pass unedited. `TYPED_STMTS` (255) and `VOICE_STMTS` (149) in `tests/test_assist_api.py` do NOT move in 1a: a builder who sees either move has put a read on Review's path and takes it out.
- The schema change is additive: `CREATE TABLE IF NOT EXISTS` in `db.SCHEMA`, no `MIGRATIONS` column, no `VERSIONED` step, no backup; `PRAGMA user_version` stays 3; nothing is added to `tasks` or `TASK_FIELDS`. The build before runs beside the new tables and never reads them.
- Claude decides, Python writes, and here no Claude run exists at all: every job of 1a is free. `db.log_run` is called without `usage`, so Usage counts none of them.
- Anything the owner does to a task goes through `batches.apply` and can be undone. A time answer, a start mark and a drop reason are records beside the task: never in `SETTABLE`, `CREATABLE`, `mcp_server.STAGE_OPS`, `chat.CHAT_OPS` or the planner's op sets; they bump no `edited_at`, queue no ripple, and are no "changed since" for either reader.
- No grade, score or points value of a Canvas submission is stored, logged, printed or returned anywhere: one yes / no / not-known flag is kept (`canvas_states.zero_unsubmitted`). No text column is copied into a snapshot or an activity count. The `followups` table holds no task text.
- Person-specific facts live in config: the neutral defaults (a working day of 360 to 480 minutes, 5 working days) are the literals in code and in the three YAML files (`config/factotum.example.yaml`, `config/factotum.starter.yaml`, `tests/fixtures/factotum.fixture.yaml`); the owner's own values are two lines in his own file, set by him before the deploy (Task 7).
- The owner's day is `definitions.today(cfg)`; an instant becomes a day through `definitions.owner_zone(cfg)`; stamps are parsed, never compared as text; a due becomes a day only through `definitions.due_day`.
- `db.log_run` and `set_setting` do not commit; every scheduler branch commits (`Scheduler._run` does for `_daily` and `_every`); `set_setting` is handed the value itself, never `json.dumps(...)`.
- Every write on the API's shared connection takes `commit_lock`; no lock is held across a network call. Every state-changing `/api` call carries `Content-Type: application/json`. `/api` never answers 401, 403 or a redirect. Every new write route is in `api.PRESS_ROUTES` or `api.NOT_PRESS`.
- The page: new code lives outside the voice controller, names nothing of it and reads no `aloud.`; each new top-level function has its own `// ` comment line above it; never code after a `//` comment on a line; others' words through `esc`, never `md()`; the toast's time line is a toast state, not a text box (no `draft` entry). `tests/test_aloud_page_parity.py` is edited only by a declared table entry with a real reason.
- No fixed word says "worked", "logged", "spent", "weekend", "day off", "working week", "blocked" or "dependency".
- Tests: one file with `.venv/bin/pytest <file>`; the whole suite `.venv/bin/pytest -q -p no:cacheprovider -rf -n 8`, its output kept in a file, once per landed head, never two at once (one look: `ps -eo pid,args | grep -E "[p]ython3? .*/pytest .* -n 8"`). A test that fails only in parallel is run again alone and both results are reported by name. Never a `#` comment inside a continued line.
- Documents and any text holding backticks or `$( )` are written with Write or Edit, never an unquoted heredoc.
- Commit messages: one long plain sentence, a blank line, then exactly `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>` (the line CLAUDE.md gives). Never push.
- Lean regime: one builder per task, checked one at a time; each task says how much review it needs; ONE whole-stage reviewer at the end (Task 7). The ledger is `.superpowers/sdd/2026-11-26-task-stats-1a/progress.md` (not in git).

## Review Focus

Inputs and failures the spec implies and no task's tests would otherwise meet, most likely first. Each is pinned in the task that owns the code.

1. **Two taps, or an Undo after a second answer.** Two different chips pressed in quick succession leave ONE live answer (the second), the same chip twice leaves one and writes no second batch, and the Undo of the first answer after the second was saved changes nothing and says so. Tests in Task 4: `test_a_second_answer_replaces_the_first_and_undo_restores_it`, `test_the_same_answer_twice_writes_nothing`, `test_undo_of_a_replaced_answer_is_skipped_and_says_so`.
2. **Midnight where the owner is, not in UTC.** A close at 23:50 his time whose row is made at 00:05 is "made today" and waits for tomorrow; the toast's three a day end at his midnight; an event at 23:59 his time is counted in his day's activity. Tests in Task 5 (`test_made_today_is_judged_on_the_owners_day`, `test_three_toasts_a_day_by_the_owners_day`) and Task 2 (`test_an_event_is_counted_on_the_owners_day`).
3. **An outside answer in a form nobody checked.** A Canvas submission answer with no `score`, a `score` of null beside an `entered_score`, a score as text, points of 0 or null, a 403, a 404, a timeout, a quiz with no assignment to ask about; a recording length of a form never seen ("1h02m", "45s", "", "n/a"). Each ends as "not known" (or no length), the sweep still closes what it closed before, the sync still syncs, nothing raises. Tests in Task 3: `test_zero_reading_trusts_only_what_it_can_read`, `test_a_failed_extra_read_never_fails_the_sweep`, `test_a_length_in_an_unknown_form_is_no_length`.
4. **The service was down at the snapshot's time, or the snapshot failed.** A start at 09:00 takes the snapshot before `expire`; a failure costs only itself, `expire` still runs that tick, and the retry's row says `after_expire`; a second tick the same day writes nothing; a day with no tick at all stays a gap in the state rows while its events are counted late and marked so. Tests in Task 2: `test_a_failure_costs_only_itself_and_the_retry_is_marked`, `test_a_missed_day_is_a_gap_for_state_and_filled_late_for_events`.
5. **The task changed under the question.** The close undone while the toast still offers the line (the chip is then answered 409 and nothing is written); a task reopened or merged away after its row was made (never waiting); a close undone before the job's delay passed (no row, ever, for that close). Tests in Task 4 (`test_the_time_route_refuses_a_task_that_is_not_finished`), Task 5 (`test_a_row_whose_task_left_its_state_is_not_waiting`, `test_a_close_undone_before_the_delay_makes_no_row`) and Task 6 (`test_a_refused_answer_says_so_and_offers_nothing_more`).

## Order, cuts and pins

**Order.** Task 0 (the lead's), then 1, 2, 3, 4, 5, 6, 7. Each of 1 to 6 ends green by itself. What nothing can rebuild comes first: **a cut after Task 3 is a release by itself** (the snapshot, the activity counts, the Canvas states and the recordings' lengths, with nothing for the owner to see but the Canvas note in History); Tasks 4 to 6 need each other before he sees the time line. Tasks 2 and 3 touch no file in common and may be built side by side; 4 before 5 before 6.

**Pins that move on purpose** (each named again in its task):

| Pin | Where | New value |
|---|---|---|
| The count `_not_migrated` names | `factotum/__main__.py` | `missing[:19]` (eleven plus eight tables) |
| A before-stage-3 file's message | `tests/test_holding_cards.py` | the sixteen names of Task 1 Step 3, ending `assistant_read.runs_json` |
| The same file's master set and `new` tuple | `tests/test_holding_cards.py` | plus eight tables and the two `idx_…_live` indexes |
| The table set after `init_db` on a bb3ab54 file | `tests/test_assist_schema.py` | plus the eight names |
| The two table sets on an older build's file | `tests/test_handoff_schema.py` | plus the eight names |
| `NOT_PRESS` | `factotum/api.py` | plus three routes, each with its sentence |
| `GLUE_EDITS`' `renderSettings` entry | `tests/test_aloud_page_parity.py` | one more exact edit (Settings → Stats), and only what the net demands for the start button |

**Pins that must not move:** `TYPED_STMTS` 255 and `VOICE_STMTS` 149; `tests/golden/review_walk.json` and `review_said.json`; the frozen pass and controller; the 31 names of `ASSISTANT_TOOLS`; the connector's and the skill's `tools/list`; `REVIEW_LABELS` and `REVIEW_ORDER`; `tests/test_outside_schema.py`; `tests/test_assist_schema.py::test_the_read_only_commands_say_a_bb3ab54_file_is_older`.

---

### Task 0: The documents commit, the worktree and the two live reads (the lead's, before any builder starts)

**Files:**
- Commit on `main` (documents only, no code): `docs/superpowers/specs/2026-11-25-task-stats-design.md`, `docs/superpowers/research/2026-11-25-task-stats/`, this plan. They are untracked today, so a worktree made now would not hold them.
- Create (not in git): `.superpowers/sdd/2026-11-26-task-stats-1a/progress.md`, `.superpowers/sdd/2026-11-26-task-stats-1a/live-keys.md`

**Interfaces:**
- Consumes: nothing.
- Produces: `live-keys.md`, which Task 3's builder reads before writing a line: the KEY NAMES and VALUE TYPES below, and nothing else.

- [ ] **Step 1: Commit the three documents on `main`** (documents only; the running service serves no document), then `git worktree add .worktrees/stats1a -b task-stats-1a`.

- [ ] **Step 2: One live Canvas read, keys and types only** (free; spec §24 (c) 9). A script in the scratchpad, never in the repository, that loads the config and the token the way `canvas-check` does, calls `canvas.fetch`, and prints only this function's output:

```python
def shape(v):                     # a value's type, and nothing of the value
    if isinstance(v, dict):
        return {k: shape(x) for k, x in sorted(v.items())}
    if isinstance(v, list):
        return [shape(v[0])] if v else []
    return type(v).__name__
```

  Record in `live-keys.md`: `shape` of one planner item of each `plannable_type` seen (assignment, quiz, discussion_topic); whether the course id is a top-level key of the item and under which name; whether a quiz's and a graded discussion's `plannable` holds an `assignment_id`; the key names of `submissions` and of `planner_override`; then, for ONE item whose flags say graded and not submitted (or, when there is none, any graded assignment), `shape` of `GET courses/<course>/assignments/<assignment>/submissions/self`, with the HTTP status, and whether `score`, `entered_score`, `submitted_at`, `workflow_state`, `excused`, `late_policy_status` and `graded_at` are among its keys. **Never recorded, never printed, never pasted into a report:** a score, a grade, points, a title, a name, a body, a comment, a URL, a course name, any value at all.

- [ ] **Step 3: One live Plaud read, keys and the length's shape only** (free; spec §24 (c) 10). For three recording ids taken from `links` rows of kind `plaud_note` whose ref starts `of_` (a `mode=ro` connection, the ids never printed), call `plaud.details(cfg, id)` and record: the sorted key names; for the key `duration` its value with every digit replaced by `9` (so `9m99s`, never the number); whether any of the three shows hours and in which form. Nothing else of the answer.

- [ ] **Step 4: Write both results into `live-keys.md`** and note in the ledger which names in Task 3 marked "(live)" differ from what was read. If the submission record cannot be read at all (no such route for this account, or no score before grades are posted), Task 3 still builds the read and the flag; the flag then stays "not known" in use, which the spec allows (§4.3 rule 5).

---

### Task 1: The tables, the config keys and the definitions

Review: **light** (the lead reads the diff). Nothing here acts; the risk is a pin moved wrongly, and each pin is named below.

**Files:**
- Modify: `factotum/db.py` (`SCHEMA`, appended after `idx_handoff_requests_handoff`), `factotum/__main__.py` (`_not_migrated`), `factotum/config.py` (`SETTINGS_KEYS`, `DEFAULTS`), `factotum/definitions.py`, the three YAML files
- Test: new `tests/test_stats_schema.py`, new `tests/test_stats_definitions.py`; edited on purpose: `tests/test_holding_cards.py`, `tests/test_assist_schema.py`, `tests/test_handoff_schema.py`

**Interfaces:**
- Consumes: nothing.
- Produces, the tables, in this order in `SCHEMA` (no `REFERENCES`, as `changes` has none):

```sql
CREATE TABLE IF NOT EXISTS stats_days (day TEXT PRIMARY KEY, taken_at TEXT NOT NULL, build TEXT, defs_version INTEGER NOT NULL,
  zone TEXT NOT NULL, config_fp TEXT NOT NULL, config_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS stats_day_counts (day TEXT NOT NULL, scope_kind TEXT NOT NULL, scope TEXT NOT NULL, counts_json TEXT NOT NULL,
  PRIMARY KEY (day, scope_kind, scope));
CREATE TABLE IF NOT EXISTS stats_day_tasks (day TEXT NOT NULL, task_id INTEGER NOT NULL, score INTEGER, priority TEXT, due_class TEXT, why TEXT,
  in_review INTEGER NOT NULL DEFAULT 0, reasons_json TEXT, top_place INTEGER, later INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (day, task_id));
CREATE TABLE IF NOT EXISTS canvas_states (task_id INTEGER PRIMARY KEY, state TEXT NOT NULL,
  excused INTEGER NOT NULL DEFAULT 0, graded INTEGER NOT NULL DEFAULT 0, submitted INTEGER NOT NULL DEFAULT 0,
  marked_complete INTEGER NOT NULL DEFAULT 0, late INTEGER NOT NULL DEFAULT 0, missing INTEGER NOT NULL DEFAULT 0,
  submitted_seen TEXT, graded_seen TEXT, zero_unsubmitted INTEGER, seen_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS task_time (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL, kind TEXT NOT NULL,
  bucket TEXT, lo_min INTEGER, hi_min INTEGER, at TEXT NOT NULL, how TEXT, batch_id INTEGER NOT NULL, removed_batch_id INTEGER);
CREATE UNIQUE INDEX IF NOT EXISTS idx_task_time_live ON task_time(task_id, kind) WHERE removed_batch_id IS NULL;
CREATE TABLE IF NOT EXISTS followups (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, task_id INTEGER NOT NULL,
  made_at TEXT NOT NULL, why TEXT NOT NULL, batch_id INTEGER, asks_json TEXT, toast_at TEXT, UNIQUE (kind, task_id));
CREATE TABLE IF NOT EXISTS task_answers (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL, kind TEXT NOT NULL,
  answer TEXT NOT NULL, detail_json TEXT, how TEXT NOT NULL, at TEXT NOT NULL, batch_id INTEGER NOT NULL, removed_batch_id INTEGER);
CREATE UNIQUE INDEX IF NOT EXISTS idx_task_answers_live ON task_answers(task_id, kind) WHERE removed_batch_id IS NULL;
CREATE TABLE IF NOT EXISTS recordings (ref TEXT PRIMARY KEY, start_utc TEXT, duration_s INTEGER, seen_at TEXT NOT NULL);
```

  Each table carries a one-line `--` comment saying what it is and which module writes it, as its neighbours do.
- Produces, in `definitions.py` (pure; no connection):

```python
STATS_VERSION = 1                       # bumped when a definition the stats read changes meaning; the snapshot records it
TIME_BUCKETS = ("under_30", "hour", "few_hours", "day", "few_days", "week_plus")     # task_time.bucket; never renamed
TIME_UNSURE = "unsure"
TIME_LABELS = {"under_30": "under 30 min", "hour": "about an hour", "few_hours": "a few hours", "day": "about a day",
               "few_days": "a few days", "week_plus": "a week or more", "unsure": "not sure"}
DAY_MINUTES = (360, 480)                # file-only stats.time.day_minutes: a working day, short to long
WEEK_DAYS = 5                           # file-only stats.time.week_days
ASK_SIZES = ("L", "M")                  # file-only stats.time.ask_sizes
SAMPLE_SMALL = 0.25                     # file-only stats.time.sample_small
ASK_PER_DAY = 3                         # file-only stats.time.ask_per_day: toasts a day
FOLLOWUPS_PER_SITTING, FOLLOWUPS_KEEP_DAYS, FOLLOWUPS_DELAY_MINUTES = 10, 21, 10      # file-only review.followups.*
DROP_REASONS = ("not_needed", "someone_else", "no_time", "decided_against", "not_real")       # task_answers.answer, kind dropped
DROP_LABELS = {"not_needed": "not needed any more", "someone_else": "someone else did it", "no_time": "no time for it",
               "decided_against": "decided against it", "not_real": "it wasn't a real task", "unsure": "not sure"}

def working_day(cfg) -> tuple[int, int, int]: ...          # (lo, hi, week_days); a value that is not usable is the default, never an error
def time_bounds(cfg) -> dict[str, tuple[int, int]]: ...    # every bucket's (lo_min, hi_min), spec §4.5.2
def time_draw(task_id: int, share: float) -> bool: ...     # the fixed draw: one small task in four
def took_eligible(task: dict, cfg: dict, *, has_steps: bool, canvas_zero: bool) -> bool: ...
def dropped_eligible(task: dict, cfg: dict) -> bool: ...
```

- Produces, config. Settings key `stats.time.ask`, `DEFAULTS` True, in neither `PAID_SWITCHES` nor `ON_WHEN_NEW`. File-only, the same value in code and in the three YAML files: `stats.time.day_minutes: [360, 480]`, `stats.time.week_days: 5`, `stats.time.ask_sizes: [L, M]`, `stats.time.sample_small: 0.25`, `stats.time.ask_per_day: 3`, `review.followups.per_sitting: 10`, `review.followups.keep_days: 21`, `review.followups.delay_minutes: 10`.

- [ ] **Step 1: Write the failing schema tests** in `tests/test_stats_schema.py`:
  - `test_the_eight_tables_and_their_columns`: after `init_db` on a fresh file each table's `PRAGMA table_info` names are exactly the DDL's, in order; `schema_version` is 3; `followups` refuses a second `(kind, task_id)`; `task_time` and `task_answers` refuse a second row for one `(task_id, kind)` while `removed_batch_id` is NULL and take one once the first has it set.
  - `test_the_tables_are_additive_beside_an_older_build`: a file made by `init_db`, the eight tables dropped, rows written to `tasks` and `batches`, then `init_db` again: every earlier row is as it was, `user_version` 3, no file appears in the backups folder.
  - `test_not_migrated_names_nineteen`: on a fresh file with the eight dropped, `_not_migrated(c) == "it has no stats_days, stats_day_counts, stats_day_tasks, canvas_states, task_time, followups, task_answers, recordings"`.
  - `test_nothing_was_added_to_tasks`: `set(db.MIGRATIONS["tasks"]) == {"last_offered_at", "mirrored_at", "close_on_sent_since", "close_on_sent_to", "outcome", "neighbours_seen_at"}`, and no name in `db.TASK_FIELDS` or in `PRAGMA table_info(tasks)` holds `time`, `took`, `tag` or `answer`.
- [ ] **Step 2: Run, expect failure. Add the DDL.** In `_not_migrated` change `missing[:11]` to `missing[:19]` and its comment to "nineteen: a bb3ab54 file's nine tables, stage 1a's eight, then chat_messages.about and aloud_sessions.mode". Run: PASS.
- [ ] **Step 3: Move the three older files' pins on purpose.** Run `tests/test_holding_cards.py tests/test_assist_schema.py tests/test_handoff_schema.py tests/test_outside_schema.py`. A test that makes its file with an OLDER build fails; one that drops named tables from a fresh file does not. Change only:
  - `tests/test_holding_cards.py`, the master-set assertion (near "and hand-off approval two more"): add `("table", t)` for the eight names and `("index", "idx_task_time_live")`, `("index", "idx_task_answers_live")`; its `new = (...)` tuple gains the eight names; its message pin becomes exactly `"it has no cards, lookups, egress, handoffs, handoff_tokens, passkeys, handoff_requests, stats_days, stats_day_counts, stats_day_tasks, canvas_states, task_time, followups, task_answers, recordings, assistant_read.runs_json"`.
  - `tests/test_assist_schema.py`, the table-set assertion (near "hand-off approval's two"): the set gains the eight names. `test_the_read_only_commands_say_a_bb3ab54_file_is_older` must pass UNEDITED (nineteen still reaches `aloud_sessions.mode`).
  - `tests/test_handoff_schema.py`, the two `_tables(c) == tables | {...}` assertions made on an older build's file: each set gains the eight names. Its three `_not_migrated` message assertions are made on fresh files and must pass unedited.
  - `tests/test_outside_schema.py` must pass unedited.
  Each edit adds names and removes nothing. Report every assertion changed, by test name.
- [ ] **Step 4: Write the failing definitions tests** in `tests/test_stats_definitions.py`:

```python
def test_each_answers_interval_from_a_day_given_as_a_range():
    assert D.time_bounds({}) == {"under_30": (5, 30), "hour": (30, 120), "few_hours": (120, 360), "day": (270, 720),
                                 "few_days": (540, 2400), "week_plus": (1800, 7200)}
    his = {"stats": {"time": {"day_minutes": [480, 720], "week_days": 7}}}
    assert D.time_bounds(his) == {"under_30": (5, 30), "hour": (30, 120), "few_hours": (120, 540), "day": (360, 1080),
                                  "few_days": (720, 5040), "week_plus": (3360, 15120)}

def test_week_days_moves_two_answers_and_no_other():
    a, b = D.time_bounds({}), D.time_bounds({"stats": {"time": {"week_days": 7}}})
    assert {k for k in a if a[k] != b[k]} == {"few_days", "week_plus"}

def test_a_working_day_that_is_not_usable_is_the_default():
    for bad in ([720, 480], [0, 480], [480], "8h", None, [480, 2000], [True, 480], [360.5, 480]):
        assert D.working_day({"stats": {"time": {"day_minutes": bad}}})[:2] == (360, 480)
    for bad in (0, 8, True, 2.5, "7", None):
        assert D.working_day({"stats": {"time": {"week_days": bad}}})[2] == 5

def test_the_draw_is_fixed_and_about_one_in_four():
    picks = [i for i in range(1, 4001) if D.time_draw(i, 0.25)]
    assert picks == [i for i in range(1, 4001) if D.time_draw(i, 0.25)] and 880 <= len(picks) <= 1120
    assert not any(D.time_draw(i, 0) for i in range(1, 200)) and all(D.time_draw(i, 1) for i in range(1, 200))
```

  `test_which_closes_are_asked_how_long`: `took_eligible` is True for a `done` L and a `done` M whatever the draw; for a `done` S, XS or unsized task exactly when `time_draw(id, 0.25)`; False for any status but `done` (open, dropped, faded, lapsed), with `has_steps=True`, with `canvas_zero=True`, and for a `dropped` task whose `closed_by` is `merge`; `stats.time.ask_sizes: [L]` asks an M only by the draw.
  `test_which_drops_are_asked_why`: `dropped_eligible` is True for a `dropped` L and M closed by `ui`, `review`, `plaud`, `planner`, `voice`, `mail-evidence`, `calendar` or nobody; False for S, XS and unsized, for `closed_by` `merge` and `undo`, and for `faded`, `lapsed`, `done` and `open`.
  `test_the_fixed_words_pass`: no value of `TIME_LABELS` or `DROP_LABELS` holds a word of the Global Constraints' list (whole words, case folded).
  `test_the_file_only_keys_are_equal_in_code_and_the_three_files`: each of the eight file-only keys above reads the same from the example, the starter, the fixture and the code's literal; `stats.time.ask` is in `SETTINGS_KEYS`, `DEFAULTS` is True, `C.value({}, "stats.time.ask") is True`, it is in neither `PAID_SWITCHES` nor `ON_WHEN_NEW`, and `OLD_DEFAULTS` holds it True (so `effective --as-before` shows it unchanged).
- [ ] **Step 5: Run, expect failure; implement.** `time_bounds` from `working_day`'s `(lo, hi, w)`: `under_30` (5, 30); `hour` (30, 120); `few_hours` (120, 0.75 hi); `day` (0.75 lo, 1.5 hi); `few_days` (1.5 lo, w hi); `week_plus` (w lo, 3 w hi), each rounded to an int. `working_day` takes `day_minutes` only as two ints (not bools) with 60 ≤ lo ≤ hi ≤ 1440 and `week_days` only as an int (not a bool) from 1 to 7. `time_draw` is `int.from_bytes(hashlib.sha256(f"took:{task_id}".encode()).digest()[:4], "big") < share * 2**32`. `ask_sizes` read from config, else `ASK_SIZES`. In the YAML files a new top-level `stats:` block with `time:` and the comment that these are a neutral working day, and `followups:` inside the existing `review:` block (the starter and the fixture write `review:` on one line: add the key there).
- [ ] **Step 6: Run** the two new files and `tests/test_stage3.py tests/test_recommend.py`: PASS. Commit.

---

### Task 2: The nightly snapshot and the day's activity counts

Review: **medium** (one reviewer reads the job against §7). What to look at: no text column copied; nothing written but the three tables; the job never commits and never holds the write lock past its return; `expire` untouched.

**Files:**
- Create: `factotum/stats_snapshot.py`
- Modify: `factotum/scheduler.py` (`Scheduler.tick`: one `_daily` line directly above the `expire` line)
- Test: new `tests/test_stats_snapshot.py`

**Interfaces:**
- Consumes: Task 1's tables and `definitions.STATS_VERSION`; existing `relations.scored`, `review_queue.queue`, `review_queue.card_count`, `review_queue.undecided_count`, `definitions.due_class`, `reason`, `top_places`, `is_later`, `lifecycle.last_call_at`; `aloud.report.keep_days`, `cards.keep_days`, `egress.KEEP_DAYS`.
- Produces:

```python
FILL_MAX = 30                           # an event day is filled late at most this many days back
def config_view(cfg: dict) -> dict: ...                 # the allowlisted values the stats read; never a secret
def fill_horizon(cfg: dict) -> int: ...                 # days back whose event rows are certainly all still there
def take(conn, cfg: dict, day: date, *, now_utc: datetime | None = None, after_expire: bool = False, build: str = "") -> str | None: ...
```

  `take` writes and never commits (its caller, `Scheduler._run`, does). It returns one line for the Log, like "71 open tasks in 19 scopes; activity counted for 1 day", or None when it wrote nothing.
- Produces, for stage 1s to read. **State**, written once per `day` (`INSERT OR IGNORE`; when `stats_days` holds the day, no state row is written):
  - `stats_days`: `day`, `taken_at` (UTC), `build`, `defs_version` = `STATS_VERSION`, `zone` (the owner zone's name), `config_json` = `config_view(cfg)` as canonical JSON (sorted keys), `config_fp` = the first 16 hex of its SHA-256.
  - `config_view` keeps exactly: `taxonomy.projects` as `[{name, area, weight, public, resume}]` (the last two only when present; never a description or an alias), `taxonomy.effort_minutes`, the whole `stats` block, `review.followups`, the whole `lifecycle` block, the whole `scoring` block.
  - `stats_day_counts` with `scope_kind` `all` (scope `all`), `area` (each area) and `project` (each project; `(none)` for no project). `counts_json` keys, every one an integer or a dict of integers: `open`, `open_firm`, `overdue`, `slipped`, `due_today`, `due_7`, `later`, `waits_person`, `waits_task`, `top`, `longterm`, `multistep_open`, `unsized`, `open_by_size` (`{XS, S, M, L}`), `finished_time` (`{size: {answered, unanswered}}` over `done` tasks; answered means a `task_time` row of kind `took` with `removed_batch_id` NULL whose batch has no `undone_at`, read here by the snapshot's own SQL, the rule Task 4 names `task_records.live`), `review_queue`, `review_reasons` (`{reason: n}`), `fading_soon` (the reason `fading`), `last_call` (`lifecycle.last_call_at` on or before the day). The `all` row alone also holds `review_cards`, `undecided`, `v` = 1 and, only when true, `after_expire`.
  - `stats_day_tasks`: one row per open task: `score` and `priority` from `relations.scored` that night, `due_class`, `why` (the code `definitions.reason` returns), `in_review`, `reasons_json`, `top_place`, `later`.
- Produces, **activity**: `stats_day_counts` with `scope_kind = 'activity'`, `scope = 'all'`, one row per event day, `counts_json`: `{"v": 1, "counted_at": <UTC>, "late": bool, "sessions": {<mode>: n}, "turns": {"by": {...}, "how": {...}}, "items_read": n, "cards": {"made": {<kind>: n}, "accepted": n, "discarded": n, "expired": n}, "lookups": {"asked": n, "asked_first": n, "sent": n, "ended": {<state>: n}}, "egress": {"kind": {...}, "confirmed_by": {...}}, "review_sittings": n}`. Inner keys are the tables' own column values (`aloud_sessions.mode`, `aloud_turns.by` and `.how`, `cards.kind`, `lookups.state`, `egress.kind` and `.confirmed_by`); `review_sittings` counts `walks` of kind `review` by `started_at`. A day is counted when it is before `day`, has no activity row yet, and lies within `fill_horizon(cfg)`; `late` is true when it is counted later than the day after it. Counts only: `heard`, `said`, `question`, `title`, `what`, `dest` and every other text column are never selected.
- `fill_horizon` is `min(report.keep_days(cfg) or 3650, cards.keep_days(cfg), egress.KEEP_DAYS) - 1`, at least 1, at most `FILL_MAX`.

- [ ] **Step 1: Write the failing tests** in `tests/test_stats_snapshot.py` (the `conn` and `cfg` fixtures; tasks through `conftest.task`):
  - `test_once_a_day`: `take` twice for one day leaves the first call's rows byte for byte and the second returns None for the state part; a call for the next day adds that day.
  - `test_the_counts_of_a_small_world`: a world of a dozen tasks built so that every `counts_json` key of scope `all` has a known value (one overdue firm, one slipped soft, one due today, one within 7 days, one Later, one waiting on a person, one waiting on a task, one on Top, one long-term, one with two open steps, one unsized, two `done` tasks of size M of which one has a live `took` row): each key equals its value, and the `project` rows sum to the `all` row for every key the scopes share.
  - `test_one_row_per_open_task`: `stats_day_tasks` holds exactly the open ids; a row's `score` equals what `relations.scored` gives that day; a closed task has none.
  - `test_it_writes_no_task_and_no_text`: `tasks`, `batches`, `changes` and `settings` are unchanged by `take` (dump before and after); markers planted in a task's name and context, a turn's `heard` and `said`, a card's `title`, a lookup's `question` and an egress row's `what` and `dest` appear in no column of the three tables.
  - `test_it_never_commits`: after `take`, a second connection sees no new row until the caller commits.
  - `test_an_event_is_counted_on_the_owners_day`: with `owner.timezone` set to a zone eight hours behind UTC, a turn stamped 07:59Z on the 2nd is in the 1st's row and one stamped 08:00Z in the 2nd's.
  - `test_activity_counts_before_the_prunes`: rows of every counted table dated yesterday; `take` for today; then `Scheduler._expire`'s prunes with keeps short enough to delete them: yesterday's activity row still holds the counts.
  - `test_a_missed_day_is_a_gap_for_state_and_filled_late_for_events`: `take` on day 1 and on day 4: `stats_days` has no row for days 2 and 3, the activity rows for days 2 and 3 exist with `late` true and day 3's (counted the day after) with `late` false; a day older than `fill_horizon` gets no activity row.
  - `test_the_horizon_follows_the_shortest_keep`: `assistant.cards.keep_days: 3` gives 2; the defaults give 30.
  - `test_the_job_runs_on_the_line_before_expire`: a `Scheduler.tick` at 03:31 with a task due to fade tonight: the snapshot's `stats_day_tasks` still holds it and its `all` row has no `after_expire`; `state.last_run.stats_snapshot` is the day; the rows are there as seen from a second connection (the tick committed); a `runs` row of kind `stats_snapshot` exists with `claude` 0. A tick at 09:00 on a day with no earlier tick does the same.
  - `test_a_failure_costs_only_itself_and_the_retry_is_marked`: with `stats_snapshot.take` made to raise, the tick still runs `expire` (the task fades), `state.last_fail.stats_snapshot` is set, no partial row is left; a tick 61 minutes later writes the day's rows with `after_expire` true in the `all` row.
- [ ] **Step 2: Run, expect failure; implement.** In `tick`, directly above the `expire` line: `self._daily("stats_snapshot", C.get(ecfg, "lifecycle.expire_time", "03:30"), now, st, did, lambda: stats_snapshot.take(self.conn, ecfg, today, after_expire=st.get("state.last_run.expire") == today.isoformat(), build=_build()))`, where `_build()` is a module function of `scheduler.py` that imports `api.build_stamp` inside a `try` and answers `""` when it cannot. `take` reads the open rows once (`relations.scored`), builds every scope from that one list, and writes with `INSERT OR IGNORE`.
- [ ] **Step 3: Run** `tests/test_stats_snapshot.py` and the files that drive a tick (`tests/test_phase2.py` and any file `grep -l "\.tick(" tests/` names): PASS. Commit.

---

### Task 3: What Canvas said, and each recording's length

Review: **full** for the Canvas half (an independent reviewer with the spec's §4.3 and `live-keys.md`): it edits the sweep that closes tasks and reads a record that holds a grade. The recordings half is light.

**Files:**
- Modify: `factotum/canvas.py`, `factotum/__main__.py` (`sweep`: `--states`, `--days-back`), `factotum/plaud.py`, `factotum/sync_file.py` (`recording`, `run`)
- Test: new `tests/test_canvas_states.py`, new `tests/test_recordings.py`; `tests/test_phase4.py`, `tests/test_stage4_merge.py`, `tests/test_stage7_detect.py`, `tests/test_phase3.py` pass UNEDITED

**Interfaces:**
- Consumes: Task 1's `canvas_states` and `recordings`; `live-keys.md` (Task 0). Names below marked (live) are Canvas's published names and are replaced by what Task 0 read where they differ; the builder says so in the report.
- Produces, in `canvas.py`:

```python
FLAGS = ("excused", "graded", "submitted", "marked_complete", "late", "missing")
STATE_NOTES = {"handed_in": "Canvas: handed in", "graded_only": "Canvas: graded, nothing handed in online",
               "zero": "Canvas: graded with no credit, nothing handed in", "excused": "Canvas: excused", "ticked": "Canvas: ticked off"}
ZERO_READS = 20                         # extra reads in one ordinary fetch
ZERO_READS_WIDE = 200                   # in the wider read
def flags_of(raw_item: dict) -> dict[str, int]: ...                    # the six flags as Canvas gave them, 0 or 1
def assignment_ref(raw_item: dict) -> tuple[str, str] | None: ...      # (course id, assignment id) to ask about, or None
def zero_reading(sub: dict | None, points) -> dict: ...                # {"handed_in": bool, "excused": bool, "zero": True | False | None}
def close_note(item: dict) -> str: ...
def record_states(conn, cfg: dict, items: list[dict], today: date, *, wide: bool = False) -> int: ...   # no commit
def fetch(cfg, token, today, transport=None, *, days_back: int | None = None, zero_reads: int = ZERO_READS) -> dict: ...
def states_job(conn, cfg: dict, now: datetime, days_back: int) -> str: ...      # the wider read; commits; changes no task
```

  `normalize`'s items gain `flags` (`flags_of`), `zero` (1, 0 or None) and `handed_in` (bool); every existing key stays as it is.
- Produces, the rules:
  - **The extra read** is made inside `fetch`, after the planner items, for an item whose flags say graded, not submitted and not excused and for which `assignment_ref` finds an assignment (an `assignment` item: its own id; a `quiz` or `discussion_topic`: its `plannable.assignment_id` (live); anything else None), at most `zero_reads` per fetch: `GET courses/<course>/assignments/<assignment>/submissions/self` (live). Any HTTP error, timeout or non-object answer is "not known" and never raises out of `fetch`. `fetch` keeps of the answer only `zero_reading(...)`'s three values on the raw item (key `_zero`); the score is a local variable of `zero_reading` and leaves it in no form.
  - **`zero_reading`**: `handed_in` when `submitted_at` (live) is non-empty or `workflow_state` (live) is `submitted` or `pending_review`; `excused` from `excused`; the score is `score`, else `entered_score` (live), taken only as an int or a float that is not a bool. `zero` is True when not handed in, not excused, `points` is a number above 0 and the score equals 0; False when the score is above 0, when handed in, when excused, or when the score is 0 on an item whose points are 0 or unknown; None when `sub` is None, not a dict, or holds no usable score.
  - **`record_states`** upserts one row for every item whose key matches a task's `source_key` (the row that IS the Canvas item, open or closed, a merged duplicate included): the six flags and `state` as read now; `submitted` stored 1 also when `handed_in`; `submitted_seen` and `graded_seen` set to `today` the first time that flag is 1 and never changed after (left NULL by a `wide` read that makes the row, which did not see the moment); `zero_unsubmitted` = 1 only when the reading's `zero` is True and the row has never seen `submitted`, 0 when the reading is False, and the stored value kept when the reading is None; `seen_at` now.
  - **`sweep`** calls `record_states` for the items first, then builds its changes exactly as today, adding `"note": close_note(it)` to each `done` change it makes; `batches.apply` puts it on the close's `changes` rows (History draws it after "Why:"). Which items close, and as what, is unchanged.
  - **`close_note`**: `excused` → `excused`; the `submitted` flag or `handed_in` → `handed_in`; `marked_complete` → `ticked`; graded with `zero` 1 → `zero`; graded otherwise → `graded_only`.
  - **The command** `python -m factotum sweep canvas --states --days-back N` (N from 1 to 730; either flag without `canvas`, or one without the other, is one stderr line and exit 2): `states_job` fetches with `days_back=N` and `zero_reads=ZERO_READS_WIDE`, normalizes, `record_states(..., wide=True)`, commits, and prints "Canvas states kept for N tasks; M read once more; K left for the next read". It creates, closes and moves no task and does not touch the announcements.
- Produces, in `plaud.py` and `sync_file.py`:

```python
def duration_seconds(text) -> int | None: ...       # plaud.py: "1m39s" -> 99; a form it does not know -> None
def keep_recording(conn, rec: dict) -> None: ...    # sync_file.py: upsert `recordings`; no commit
```

  `sync_file.recording`'s dict gains `duration_s` (`plaud.duration_seconds(d.get("duration"))`). `sync_file.run` calls `keep_recording` and commits as soon as `rec` is known, before the Claude run, and never in a dry run. The upsert keeps a stored `duration_s` and `start_utc` when the new value is None.

- [ ] **Step 1: Write the failing Canvas tests** in `tests/test_canvas_states.py` (items through a local copy of `tests/test_phase4.py`'s `_item`, extended with what `live-keys.md` shows a real item holds):
  - `test_the_sweep_records_every_item_that_has_a_task_open_or_closed`: an open item, a closed one and one whose task was merged away each get a row with the six flags, the state and `seen_at`; an item with no task gets none.
  - `test_an_item_handed_in_then_graded_keeps_its_submitted_flag`: flags `{submitted, graded}` give state `graded`, `submitted` 1 and `submitted_seen` set; a later sweep on another day does not move `submitted_seen`.
  - `test_the_closes_note_names_the_state`: each of the five notes, on the `changes` rows of the close; a `set` of a moved due carries no note.
  - `test_which_items_close_is_unchanged`: for a table of flag sets, the tasks' `status`, `closed_by` and `completed_at` after `sweep` equal what the function gave at `main` (the table's expected values are written from today's rules: the four `CLOSED_STATES` close as `done`, `missing` and `open` do not).
  - `test_zero_reading_trusts_only_what_it_can_read`:

```python
Z = canvas.zero_reading
assert Z({"score": 0, "submitted_at": None, "workflow_state": "graded", "excused": False}, 10) == {"handed_in": False, "excused": False, "zero": True}
assert Z({"score": 0.0, "submitted_at": None}, 10)["zero"] is True
assert Z({"score": 7.5, "submitted_at": None}, 10)["zero"] is False
assert Z({"score": 0, "submitted_at": "2026-11-20T10:00:00Z"}, 10) == {"handed_in": True, "excused": False, "zero": False}
assert Z({"score": 0, "excused": True}, 10)["zero"] is False
assert Z({"score": 0}, 0)["zero"] is False and Z({"score": 0}, None)["zero"] is False
assert Z({"score": None, "entered_score": 0}, 10)["zero"] is True
for sub in (None, [], "x", {}, {"score": None}, {"score": "0"}, {"score": True}, {"workflow_state": "graded"}):
    assert Z(sub, 10)["zero"] is None
```

  - `test_the_extra_read_is_made_only_for_graded_and_not_handed_in`: a `MockTransport` that records paths: one read for the graded, not submitted, not excused assignment; none for a submitted one, an excused one, an open one, or an item with no assignment to ask about; never more than `zero_reads`; and `fetch` takes no connection (`inspect.signature`), so the read cannot sit inside a database write.
  - `test_a_failed_extra_read_never_fails_the_sweep`: the transport answers 403, 404, 500, a timeout and a body that is not JSON in turn: `fetch` returns the items each time, the item's `zero` is None, and `sweep` closes it with the `graded_only` note.
  - `test_the_flag_follows_canvas_and_a_failed_read_keeps_it`: zero then credit: 1 then 0; zero then a failed read: stays 1; zero on an item whose row has seen `submitted`: 0.
  - `test_only_the_flag_is_kept`: with a planted score of 73.25 and a grade "ZZTOP": `PRAGMA table_info(canvas_states)` has no column named like score, grade or points; no row of any table, no `changes.note`, no item `normalize` returns, nothing `states_job` prints and nothing captured on stderr holds "73.25" or "ZZTOP".
  - `test_the_wider_read_writes_states_and_changes_no_task`: `tasks`, `batches`, `changes` and `settings` are dumped before and after `states_job`: equal; `canvas_states` has a row per item with a task, its two seen days NULL; the announcements setting is untouched.
  - `test_the_states_flags_are_refused_off_canvas` (a subprocess on a temp database with the fixture config): `sweep mail --states` and `sweep canvas --states` without `--days-back` exit 2 with one stderr line.
- [ ] **Step 2: Run, expect failure; implement; run** `tests/test_canvas_states.py tests/test_phase4.py tests/test_stage4_merge.py tests/test_stage7_detect.py`: PASS, the last three unedited.
- [ ] **Step 3: Write the failing recording tests** in `tests/test_recordings.py`:
  - `test_the_forms_of_a_length`: `"1m39s"` → 99, `"45s"` → 45, `"1h02m03s"` → 3723, `"2h5m"` → 7500, `"90"` → 90, plus every form `live-keys.md` recorded.
  - `test_a_length_in_an_unknown_form_is_no_length`: `""`, `None`, `"n/a"`, `"1:39"`, `"-5s"`, `"1m39"` followed by text, a 40-character string → None, never an exception.
  - `test_the_length_is_kept_at_a_sync`: `sync_file.run` with a stand-in `plaud_run` and runner: a `recordings` row with the ref, `start_utc`, `duration_s` 99 and `seen_at`; it is there when the Claude run fails too; a dry run writes none.
  - `test_a_resync_does_not_lose_it`: a second run whose details carry no `duration` keeps 99 and moves `seen_at`.
- [ ] **Step 4: Run, expect failure; implement; run** `tests/test_recordings.py tests/test_phase3.py`: PASS, the second unedited. Commit.

---

### Task 4: The three record ops, their undo, and the two task routes

Review: **full, with mutants.** `batches.apply` is the one write path and `undo` restores the owner's data. The reviewer plants at least: an op that bumps `edited_at`; an undo that DELETEs; an undo that restores the earlier answer without checking the row is still the live one; `time_answer` applied without `time_bounds`; the field left in one `changed_since` reader. Each must fail a test below.

**Files:**
- Modify: `factotum/batches.py`, `factotum/views.py` (`changed_since`: one condition), `factotum/aloud/assist.py` (`changed_since`: one SQL condition; the one edit this plan makes under `aloud/`), `factotum/api.py`
- Create: `factotum/task_records.py`
- Test: new `tests/test_task_time.py`; `tests/test_press_routes.py`, `tests/test_review_fixes.py`, `tests/test_lists_robust.py`, `tests/test_assist_add.py`, `tests/test_session_walks.py` pass unedited

**Interfaces:**
- Consumes: Task 1's tables, `definitions.TIME_BUCKETS`, `TIME_UNSURE`, `DROP_REASONS`, `time_bounds`.
- Produces, in `batches.py`:

```python
RECORD_OPS = frozenset({"time_answer", "start_mark", "followup_answer"})     # added to OPS
RECORD_FIELDS = ("time", "answer")      # changes.field of a record op: never a task field, never "changed since"
TIME_HOWS = ("close", "review", "later")
ANSWER_HOWS = ("review", "later", "check")
ANSWER_KINDS = {"dropped": definitions.DROP_REASONS + ("unsure",)}           # stage 1t adds "tag"
def apply(conn, changes, source, today=None, closed_by=None, cause=None, max_rows=None,
          time_bounds: dict[str, tuple[int, int]] | None = None) -> dict: ...
```

  A change: `{"op": "time_answer", "task_id": id, "fields": {"bucket": <a TIME_BUCKETS key or "unsure">, "how": <TIME_HOWS>}}`; `{"op": "start_mark", "task_id": id}`; `{"op": "followup_answer", "task_id": id, "fields": {"kind": "dropped", "answer": <ANSWER_KINDS[kind]>, "how": <ANSWER_HOWS>}}`.
  - Dispatched in `apply` beside `follow_thread`, before `_apply_one`, with NO rule about the task's status (a task that is `done` or `dropped` takes them; the only refusals are "no such task", a value outside its set, and `time_answer` in a batch applied without `time_bounds`: skipped with "a time answer needs the caller's bounds").
  - `time_answer` inserts a `task_time` row (`kind` `took`, the bucket, `lo_min` and `hi_min` from `time_bounds[bucket]`, both NULL for `unsure`, `at` now, `how`, `batch_id`), after marking the task's live `took` row, if any, removed by this batch; the same bucket as the live row writes nothing and is not an applied change. `start_mark` inserts a row of `kind` `start` unless one is live (then skipped: "Task-N is already marked as being worked on"). `followup_answer` does the same in `task_answers` for its kind.
  - Each writes ONE `changes` row: field `time` with `new` `{"kind": "took", "bucket": b, "how": h}` or `{"kind": "start", "at": iso}`, field `answer` with `new` `{"kind": k, "answer": a}`; `old` is the replaced record in the same shape, else null. No `tasks` column is written, `edited_at` included.
  - Undo entry: `{"task_id": id, "record": "task_time" | "task_answers", "row_id": n, "replaced_id": m | None, "batch_id": b}`. `_undo_entries` gains its branch: when the row is no longer live, skipped with "Task-N: the answer was changed after this batch; left as it is"; else the row's `removed_batch_id` is set to `b` and then the replaced row's is cleared where it equals `b`. Never a DELETE.
- Produces, in `task_records.py` (the one place that reads the two tables; a row is **live** when `removed_batch_id IS NULL` and its batch has no `undone_at`, so an answer a rolled-back build "undid" without knowing the entry is not counted):

```python
def live(conn, table: str, task_id: int, kind: str) -> dict | None: ...
def answered(conn, task_id: int, kind: str) -> bool: ...            # took -> task_time; dropped -> task_answers
def of_task(conn, task_id: int) -> dict | None: ...                 # {"took": {bucket, how, at} | None, "started_at": iso | None}; None with no live row
def answer(conn, cfg, task_id: int, bucket: str, how: str, today: date) -> dict: ...     # one `ui` batch; returns apply()'s answer
def start(conn, cfg, task_id: int, today: date) -> dict: ...
```

- Produces, routes (both `NOT_PRESS`; see Planner's call 9):
  - `POST /api/tasks/{task_id}/time` `{bucket, how}` → 200 `{"batch_id": int | None, "applied": 0 | 1, "bucket": str}`; 404 no such task; 400 a bucket outside the seven or a `how` other than `close` or `later`; 409 `{"detail": "Only a finished task takes a time answer."}` when the task is not `done`.
  - `POST /api/tasks/{task_id}/start` `{}` → 200 `{"batch_id": int, "at": iso, "already": false}`, or `{"batch_id": null, "at": <the live mark's>, "already": true}`; 404; 409 `{"detail": "Only an open task is marked as being worked on."}`.
  - `GET /api/tasks/{task_id}` gains the key `time` (`task_records.of_task`) ONLY when the task has a live record; without one the answer is today's, key for key.
  - `NOT_PRESS` sentences: for `/time`, "A time answer is a record beside the task: no task field, staged row or item in front changes."; for `/start`, "A start mark is a record beside the task: no task field, staged row or item in front changes."

- [ ] **Step 1: Write the failing op tests** in `tests/test_task_time.py`:
  - `test_the_ops_apply_on_a_task_that_is_already_closed`: `time_answer` on a `done` task, `followup_answer` on a `dropped` one, `start_mark` on an open and on a `done` one: each `applied` 1, one `changes` row of the right field, one table row; this is the test spec §24 (c) 11 asks for.
  - `test_the_bounds_are_stored_and_survive_a_change_of_the_working_day`: an answer `day` under the defaults stores (270, 720); the same task read after `time_bounds` changes still holds (270, 720); `unsure` stores NULL and NULL.
  - `test_a_time_answer_without_the_callers_bounds_is_skipped`: `batches.apply(conn, [time_answer], "ui")` applies nothing, keeps no batch row and says why; `POST /api/batches/apply` with one answers `applied` 0.
  - `test_a_second_answer_replaces_the_first_and_undo_restores_it`, `test_the_same_answer_twice_writes_nothing`, `test_undo_of_a_replaced_answer_is_skipped_and_says_so` (Review Focus 1): after the last, `batches.undo` answers `undone: False` with the reason and the second answer is still live.
  - `test_undo_marks_the_row_removed_and_never_deletes`: the row count of `task_time` is unchanged by an undo; `task_records.live` is None; the `changes` row stays.
  - `test_a_record_is_not_task_state`: after each op `tasks.edited_at` is byte equal, `notion_mirror`'s pending query returns nothing, `ripple_queue` is empty and `apply()`'s `ripple_queued` is `[]`, also on a task with an open step and an open task waiting on it.
  - `test_neither_reader_calls_it_changed_since`: `views.changed_since` (with `since` before the answer, `compared_only` False and True) lists no field for the task; `aloud.assist.changed_since(conn, task_id, add_batch)` is False after an answer and a start mark, and True after a rename. The voice's undo of an add made before the answer still drops the task (through the existing helper of `tests/test_assist_add.py`).
  - `test_no_outside_path_can_send_a_record_op`: `RECORD_OPS` is disjoint from `mcp_server.STAGE_OPS`, `chat.CHAT_OPS`, `planner.TASK_OPS | planner.LINK_OPS` and `sync_file.INSTRUCTION_OPS`; no `RECORD_FIELDS` name is in `SETTABLE` or `CREATABLE`; `stage_changes` and `apply_changes` reject each op by name; `chat._clean_proposals` rejects each.
  - `test_a_tray_row_holding_a_record_op_decides_nothing`: `tray.clean_entry` takes it (the tray reads `batches.OPS`), `tray.decides_of("5", entry)` is None, and `views.overlay` returns the row unchanged.
  - `test_a_bad_value_is_skipped_with_a_reason`: a bucket of `"2 hours"`, a `how` of `"voice"`, a kind of `"tag"`, an answer outside the five, a missing task: each skipped, nothing written.
  - `test_live_means_not_removed_and_its_batch_not_undone`: a row whose batch has `undone_at` but whose `removed_batch_id` is NULL (what an older build's undo leaves) is not live, and a new answer for that task applies.
- [ ] **Step 2: Run, expect failure; implement** the ops, the undo branch and `task_records.py`. In `views.changed_since` the APPLIED loop skips `f in batches.RECORD_FIELDS`; in `aloud/assist.py::changed_since` the statement gains `AND c.field NOT IN ('time', 'answer')`. Run the file and `tests/test_lists_robust.py tests/test_tray.py tests/test_session_walks.py tests/test_assist_add.py`: PASS.
- [ ] **Step 3: Write the failing route tests** (same file, the API client fixture other route tests use):
  - `test_the_time_route_writes_one_ui_batch`: 200, a batch of source `ui`, `GET /api/tasks/{id}` then holds `time.took.bucket`, and `POST /api/batches/{id}/undo` takes it back.
  - `test_the_time_route_refuses_a_task_that_is_not_finished` (Review Focus 5): open, dropped and a `done` task whose close was undone → 409, nothing written; `how: "review"` → 400.
  - `test_the_start_route_marks_once`: 200 then `already: true` with the same `at` and no second batch; a closed task → 409.
  - `test_a_task_without_a_record_answers_as_before`: the key set of `GET /api/tasks/{id}` for a task with no record equals the key set at `main` (no `time` key).
  - `test_the_two_routes_count_no_press`: with a live voice session, `presses` is unchanged by both routes; `tests/test_press_routes.py::test_every_write_route_is_classified` and `tests/test_review_fixes.py::test_every_write_on_the_shared_connection_in_the_api_takes_commit_lock` pass unedited.
- [ ] **Step 4: Run, expect failure; implement** the routes (each `with commit_lock:` around `task_records.answer` / `start`, which pass `time_bounds=definitions.time_bounds(cfg)`). Run `tests/test_task_time.py tests/test_press_routes.py tests/test_review_fixes.py`: PASS. Commit.

---

### Task 5: The question rows, the function that picks the waiting ten, and the toast's route

Review: **full** on two things only: who can write `followups` (the scan), and every reading of "today" and "made before today". The rest is the lead's read.

**Files:**
- Create: `factotum/followups.py`
- Modify: `factotum/scheduler.py` (`tick`: one `_every` line; `FOLLOWUPS_EVERY_MIN = 5`), `factotum/stats_snapshot.py` (one count), `factotum/api.py` (one route)
- Test: new `tests/test_followups.py`

**Interfaces:**
- Consumes: Task 1's `followups` and the two eligibility functions; Task 4's `task_records.answered`; Task 3's `canvas_states.zero_unsubmitted`.
- Produces, in `followups.py`:

```python
KINDS = ("took", "dropped")                    # stage 1t adds "tag"; the file-only keys' literals are Task 1's, in definitions.py
SINCE_KEY = "state.followups.since_batch"      # the highest batch id the job has looked at; written at its first run
def make_rows(conn, cfg: dict, now_utc: datetime | None = None) -> str | None: ...     # the scheduler's job; no commit
def waiting_all(conn, cfg: dict, today: date) -> list[dict]: ...        # every waiting row, in the one order; reads only
def waiting(conn, cfg: dict, today: date) -> list[dict]: ...            # the first review.followups.per_sitting of it
def toast_offer(conn, cfg: dict, batch_id: int, now_utc: datetime | None = None) -> dict | None: ...   # the toast's route; no commit
```

  A row as returned: `{id, kind, task_id, made_at, why, batch_id, toast_at}`. **Stage 1f relies on `waiting` as Review's source and on every count being `len(waiting(...))`; nothing in 1a calls it but the snapshot.**
- Produces, the rules:
  - **`make_rows`.** At its first run it writes `SINCE_KEY` = the highest batch id there is and makes nothing (closes from before this release are the catch-up's, stage 1f). After that it walks the batches above the mark in id order while each was applied at least `review.followups.delay_minutes` before `now_utc`, and stops at the first that was not; a batch with `undone_at` is passed over. For each `changes` row of field `status` whose `new` is `done` or `dropped`, it reads the task as it is NOW: `took` when `stats.time.ask` is on and `definitions.took_eligible` (with `has_steps` = an active `part_of` points at the task, `canvas_zero` = its `canvas_states.zero_unsubmitted` is 1); `dropped` when `definitions.dropped_eligible`. `INSERT OR IGNORE` with `why` `close` or `drop`, the batch id and `made_at` now. The mark moves to the last batch looked at. It returns "N questions made" or None.
  - **Waiting** (read, never stored): no live answer of its kind; the task still in the kind's state (`took`: `done` and not a Canvas zero; `dropped`: `dropped` and `closed_by` neither `merge` nor `undo`); the owner's day of `made_at` is BEFORE `today` and at most `review.followups.keep_days` days before it (a row made on day D waits on D+1 to D+21 and not on D+22); and, for `took`, `stats.time.ask` is on. Order: `(why == 'catchup', made_at, id)`.
  - **`toast_offer`**: None when `stats.time.ask` is off; when the batch does not exist, is undone or its source is not `ui`; when `stats.time.ask_per_day` rows already carry a `toast_at` on the owner's today. Else, among the tasks this batch set to `done` that are still `done`, pass `took_eligible`, have no live `took` answer and no row with `toast_at` set: the largest size first (L, M, S, XS, none), then the oldest (`created_at`, then id). It upserts that task's `took` row (`why` `close`, the batch, `made_at` and `toast_at` now; an existing row gets `toast_at` only) and returns `{"task_id", "name"}`.
- Produces, the route: `POST /api/stats/time/ask` `{batch_id}` → `{"task": {"id", "name"} | null}`. Under `commit_lock`: `toast_offer`, commit; any exception rolls back and answers `{"task": null}` (a failed write offers nothing). A body without an integer `batch_id` is refused by the body model, as every other route's is (422). `NOT_PRESS`: "The page asking which finished task to offer the time question for; it notes the offer and changes no task or item."
- Produces, in the snapshot: the `all` row's `counts_json` gains `followups_waiting` = `{"took": n, "dropped": n}` over `waiting_all`.
- Scheduler: `self._every("followups", FOLLOWUPS_EVERY_MIN, now, st, did, lambda: followups.make_rows(self.conn, ecfg))`, after the sweeps' lines and before `_ripples`.

- [ ] **Step 1: Write the failing tests** in `tests/test_followups.py` (closes made through `batches.apply` with the source each case names; `now_utc` passed in):
  - `test_the_first_run_marks_and_makes_nothing`: closes already there get no row; `SINCE_KEY` is the highest batch id.
  - `test_how_long_rows`: an L and an M closed by `ui`, `review`, `canvas`, `plaud`, `planner` each get a `took` row 11 minutes later and none 9 minutes later; an S only when the draw says so; a task with steps, a merged duplicate and a task whose `canvas_states.zero_unsubmitted` is 1 get none.
  - `test_why_dropped_rows`: a dropped L by `ui`, by `plaud` and by `planner` get a `dropped` row; a dropped S, a merge, a `faded` and a `lapsed` task get none; with `stats.time.ask` off `dropped` rows are still made and `took` rows are not.
  - `test_a_close_undone_before_the_delay_makes_no_row` (Review Focus 5): closed, undone at 3 minutes, job at 11: no row, the mark has moved past the batch, and a later run makes none either.
  - `test_one_row_per_task_and_kind_ever`: closed, reopened, closed again: one row, the first `made_at` kept.
  - `test_the_mark_never_passes_a_batch_that_is_too_young`: batches at −15, −5 and −12 minutes in id order: only the first is looked at; ten minutes later all three are.
  - `test_made_today_is_judged_on_the_owners_day` (Review Focus 2): zone eight hours behind UTC; a row made at 08:05Z on the 2nd (00:05 his 2nd) is not in `waiting(…, today=his 2nd)` and is in `waiting(…, today=his 3rd)`.
  - `test_waiting_for_twenty_one_days`: made on day D: absent on D, present on D+1 and D+21, absent on D+22.
  - `test_a_row_whose_task_left_its_state_is_not_waiting` (Review Focus 5): reopened; merged away; a `took` row whose task became a Canvas zero; each absent, and present again once the state returns within the 21 days.
  - `test_an_answer_or_not_sure_ends_it_and_undo_brings_it_back`: a `time_answer`, an `unsure`, a `followup_answer`; after History's undo of the answer the row waits again with nothing else to restore.
  - `test_the_order_and_the_ten`: twelve rows: `waiting` is the first ten of `waiting_all` in `(catchup last, made_at, id)`; `per_sitting: 3` gives three.
  - `test_the_toast_offers_one_task_of_an_apply`: a `ui` batch that closed an S, an M and an L: the L; asked again for the same batch: the M (the L now carries `toast_at`); a `review` batch, an undone batch, an unknown id and the switch off: None and nothing written.
  - `test_three_toasts_a_day_by_the_owners_day` (Review Focus 2): the fourth offer of his day is None; the first after his midnight is given.
  - `test_the_toast_row_is_the_jobs_row`: after an offer, `make_rows` 11 minutes later makes no second row and leaves `toast_at`; the row is on `waiting` from the next day unless answered.
  - `test_only_the_job_and_the_toast_route_write_the_table`: a scan of `factotum/` finds `INSERT INTO followups` and `UPDATE followups` only in `followups.py`; `tests/lookup_helpers.callers` finds `make_rows` named only by `scheduler.py` and `toast_offer` only by the one route; no file of the Global Constraints' untouched list names `followups`.
  - `test_the_route`: 200 with the task, `{"task": null}` for a Review batch, 422 for a body without an integer; no press is counted; the route is in `NOT_PRESS`.
  - `test_the_job_is_free_and_commits`: a tick 11 minutes after a close: a row exists as seen from a second connection, and any `runs` row of kind `followups` has `claude` 0.
- [ ] **Step 2: Run, expect failure; implement; run** `tests/test_followups.py tests/test_stats_snapshot.py tests/test_press_routes.py tests/test_review_fixes.py tests/test_assist_api.py`: PASS (the last proves the statement pins did not move). Commit.

---

### Task 6: The page

Review: **medium**, and it is LOOKED AT at both sizes before it is called done (Step 4). The reviewer reads the parity net's diff first: any entry added there must name exactly one statement and a real reason.

**Files:**
- Modify: `factotum/web/app.js` (`applyAll`, `toast`, `closeAsk`, `actionsHtml`, `fieldSaid`, `batchLine`, `RUN_NAMES`, `renderSettings`; new functions below), `factotum/web/app.css`
- Test: new `tests/test_time_page.py`; `tests/test_aloud_page_parity.py` only for declared entries (one `GLUE_EDITS` edit for Settings, and whatever the net demands for the start button's wiring); `tests/test_aloud_page.py`, `tests/test_assist_page.py`, `tests/test_review_page.py`, `tests/test_tray_page.py`, `tests/test_screen_page.py` pass unedited

**Interfaces:**
- Consumes: Task 4's two routes and the `time` key; Task 5's `POST /api/stats/time/ask`.
- Produces (all outside the voice controller, none reading `aloud.`, each with its own `// ` line above):
  - `TIME_WORD`: `{q: 'About how much of your own time did Task-{n} take?', under_30: 'under 30 min', hour: 'about an hour', few_hours: 'a few hours', day: 'about a day', few_days: 'a few days', week_plus: 'a week or more', unsure: 'Not sure', skip: 'Skip', saved: 'Saved', gone: 'Not saved: Task-{n} is not finished any more.', start: 'Working on it', started: 'Working on it since {day}', marked: 'Marked as being worked on'}`. A test holds the six answers and `unsure` equal to `definitions.TIME_LABELS`, case folded.
  - `timeLineHtml(task, words)` (pure): the question, the task's name through `esc`, seven answer buttons (`data-time="<bucket>"`) and Skip (`data-time-skip`).
  - `timeDue()`: when a batch waits in `toast.time`, no outcome question is open and no toast with the outcome button is showing, it asks `POST /api/stats/time/ask {batch_id}` once for that batch, clears the slot, and with a task draws the line (hold 20 s). `timeAnswer(id, bucket)`: `POST /api/tasks/{id}/time {bucket, how: 'close'}`, then `toast(TIME_WORD.saved, true, {batch: res.batch_id})` so Undo names the answer's batch and `lastBatch` is left alone. `startMark(id)`: `POST /api/tasks/{id}/start`, then the `marked` toast with Undo (or, for `already`, the `started` words and no Undo).
  - `statsSettingsHtml(st, words)` (pure): a "Stats" heading and one switch with `data-key="stats.time.ask"`, saved alone by the page's saver exactly as `handoffSettingsHtml`'s switch is. Label "Ask how long finished tasks took"; sub "After some tasks you finish, one line asks about how much of your own time it took: six answers, Not sure and Skip, at most three a day. Free: no Claude run, and nothing leaves this machine. Off: nothing is asked."
- Produces, the behaviour:
  - **When the line is offered.** `applyAll`, after an Apply that succeeded off the Review tab with a batch and at least one `done` that was not skipped, sets `toast.time = res.batch_id` (a newer Apply replaces an older one). On the Review tab it never does. With no "Say how it went" button in the Apply's toast the line is drawn in that toast, under the message and its Undo. With that button the Apply's toast is drawn as today and the line comes in the NEXT toast: when that toast's time ends, when the outcome question is closed with "Nothing to add" or Escape, or when the "Saved" toast after an outcome ends. The outcome question's trigger, button, batch and ripple are not changed. An answer from the server that arrives after another toast took the place waits for that toast's end.
  - **A press.** An answer or Not sure saves at once and the toast reads "Saved" with Undo. Skip, and the toast running out, send nothing. A 409 draws the `gone` words and nothing more.
  - **"Working on it"** is a button `data-start="<id>"` in `actionsHtml` (open tasks only; never `data-act`, which the voice controller reads as a press the server counts). When the task's loaded detail has `time.started_at` it reads "Working on it since <day>" and is disabled.
  - **Words.** `fieldSaid` for field `time`: "your time: a few hours", with " (was about a day)" when `old` holds an answer; "your time: not sure"; "started working on it"; for field `answer`: "why it went: no time for it". `batchLine`'s label for both fields is `fieldSaid`'s. History then reads "Your time: a few hours." through the existing fallback. `RUN_NAMES` gains `stats_snapshot: 'snapshot'` and `followups: 'follow-up questions'`.
  - **Settings.** `renderSettings` calls `statsSettingsHtml` between the hand-off section and Connections, declared as ONE more exact edit in `GLUE_EDITS`' `renderSettings` entry, its reason added to that entry's text.

- [ ] **Step 1: Write the failing page tests** in `tests/test_time_page.py` (node on stdin; functions cut by name and `document`, `api` and the timers stubbed, as `tests/test_outside_page.py` does):
  - `test_the_line_is_drawn_with_seven_answers_and_skip`: the buttons' `data-time` values are the six keys and `unsure`, in order, then Skip; a hostile task name (`<img onerror>`, a quote) is drawn as text.
  - `test_an_apply_on_review_asks_nothing`: no call to `/api/stats/time/ask`; nor for an Apply with no `done`, nor for one whose only `done` was skipped.
  - `test_the_line_comes_after_the_outcome_question_never_with_it`: with a close others hang on, the Apply's toast holds "Say how it went" and no `data-time`; after the question is closed, after an outcome is saved and its toast ends, and after the plain toast runs out, the line is drawn, once; the outcome's own calls are byte equal to a run without the feature.
  - `test_a_press_saves_at_once_with_undo`: one POST with `{bucket, how: 'close'}`; the toast reads "Saved" with an Undo that names the answer's batch; the variable the Apply's Undo reads is unchanged.
  - `test_skip_and_running_out_send_nothing`.
  - `test_a_refused_answer_says_so_and_offers_nothing_more` (Review Focus 5): a 409 draws the `gone` words; no retry, no second line.
  - `test_working_on_it_is_not_an_act_button`: the button has `data-start` and no `data-act`; a press posts `/start`; with `time.started_at` in the detail it is disabled and says since when; a closed task draws none.
  - `test_the_log_and_history_say_it_in_words`: `fieldSaid` and `batchLine` for the four change shapes hold no `{`, no `"kind"` and none of the forbidden words; `historyWords` gives "Your time: a few hours." and "Started working on it."
  - `test_the_words_are_the_servers` (Python side): `TIME_WORD`'s seven labels equal `definitions.TIME_LABELS`; `TIME_WORD` and the Settings sentences pass the forbidden-words list.
  - `test_settings_has_the_switch`: `statsSettingsHtml` draws `data-key="stats.time.ask"`, checked when the effective value is true.
- [ ] **Step 2: Run, expect failure; implement.** The start button is wired so that the parity file passes unedited if that is possible; where the net demands an entry (a new statement in `wire`, or a listener at load), declare exactly that entry with its reason, as stages 3 to 5 did, and loosen no table.
- [ ] **Step 3: Run** `tests/test_time_page.py tests/test_aloud_page_parity.py tests/test_aloud_page.py tests/test_assist_page.py tests/test_review_page.py tests/test_tray_page.py tests/test_screen_page.py tests/test_handoff_page.py`: PASS. Then `node --check factotum/web/app.js` and one page load (a `const` used above its line throws only at load).
- [ ] **Step 4: Look at it.** On a backup-API copy of the database (never the live file; `init-db` on the copy first, from the worktree), a second server from the worktree on a free port that is not 8750, `--no-scheduler`, with `PATH=/usr/bin:/bin` as its whole `PATH`. At 1280×900 and at 390×844, light and dark: finish a large task on Today and Apply (the line under "1 change applied · Undo"; press an answer; "Saved · Undo"; Undo; the task's History); finish a task another task waits on (the outcome button first, the line after it); Skip; let one run out; open a task and press "Working on it", then open it again; the Log's Changes view for the answer and the mark; Settings → Stats; the Review tab's Apply showing no line. At 390 px look at the toast with the line over the tray and the short bar, and that eight buttons wrap without covering the bottom bar's controls. The script types nothing into a command, Chat or conversation box. Fix what is wrong at either size. Screenshots go in the ledger's folder, not in git.
- [ ] **Step 5: Commit.**

---

### Task 7: The whole suite, the rehearsal on a copy, the documents, the deploy and the back-out

Review: **the whole-stage reviewer** (one, on the most capable model, given the branch and the spec, not this plan's conclusions), then one fix pass.

**Files:**
- Modify: `SPEC.md` (§4 the eight tables and the three ops; §5 the definitions of 1a; §6 `sweep canvas --states`; §9 the three routes, the toast's line, "Working on it"; §10 the two jobs), `docs/SETUP.md` (§18 a new "This release: task stats, the record": the owner's two config lines, the rehearsal as seen, the deploy, the checks after it, the wider Canvas read, the back-out), `CLAUDE.md` (the phase paragraph; "Where things live" rows for the snapshot, the Canvas states, the recordings, the record ops, the follow-up rows, the page's line; the conventions learned, each naming its test; `_not_migrated`'s nineteen; "Known open points after task stats 1a")
- No code, except a fix the suite or the rehearsal demands, made in the task that owns it.

**Interfaces:** consumes everything; produces the deploy steps the lead follows.

- [ ] **Step 1: The whole suite once** on the Task 6 head, output kept in a file. Any failure is fixed in the task that owns it and the run repeated. The golden walk, the said recording, both parity differentials and the frozen controller's files must have passed unedited: say so with their test names.
- [ ] **Step 2: The free rehearsal on a copy of the live data** (the backup API from `file:…?mode=ro`; the copy only; never `python -m factotum tick` on a copy with the owner's config: a tick runs every due job, the sweeps that reach Canvas and Mailbird and the review push to his phone included). Record each result in SETUP §18:
  1. `FACTOTUM_DB=COPY python -m factotum init-db` from the worktree adds exactly the eight tables and two indexes, `PRAGMA user_version` stays 3, no backup file appears; `effective` on the copy equals the deployed build's plus `stats.time.ask` on, and `effective --as-before` shows it unchanged.
  2. On the second server (Task 6's set-up): a close made by a tap on Today with the line offered, answered and undone; a Review Apply of several closes showing no line.
  3. From a quoted-heredoc Python driver on the copy: `followups.make_rows` twice (the first marks, the second, with `now_utc` 11 minutes after a close made in between, makes that close's row); `followups.waiting` for tomorrow's date holds it; `stats_snapshot.take` for today writes one `stats_days` row, the scopes and one row per open task, and activity rows for the past days still inside the horizon, each marked late; the counts of the `all` row are checked by eye against the copy's Today.
  4. A Canvas sweep against a stand-in (`canvas.sweep` with hand-made items through `normalize`, no network): an open item makes a task; the same item graded with nothing handed in and a zero reading closes it with "Canvas: graded with no credit, nothing handed in" in its History; `canvas_states` holds the flag and no number.
  5. The back-out: the deployed build started on the same copy afterwards reads its tables, draws its pages and answers `/api/review/count`, `/api/tray`, `/api/review/pass`; its History draws a time answer as a raw value (said in SETUP); its Undo of that answer's batch marks the batch undone and leaves the row, which the new build then reads as not live.
- [ ] **Step 3: Write the documents** with Write or Edit. SETUP's deploy section holds, in order:
  - **Before:** the owner adds his two lines to his own config, `stats.time.day_minutes: [480, 720]` and `stats.time.week_days: 7` (spec D22), BEFORE the restart: an answer stores its bounds for good. No Claude run in flight that a restart would lose (`ps -eo pid,args | grep '[c]laude -p'`, one look); no local hand-off live (`GET /api/handoff/live`) unless linger has been seen.
  - **The deploy:** the one guarded line of SETUP §18, the merge pinned to the reviewed commit. No migration, so no stop-first rule and no backup is needed; a backup through the backup API is still taken, as at every deploy.
  - **After:** `user_version` 3; the eight tables present and empty; the GET routes answering 200; `state.followups.since_batch` set within five minutes; the first `stats_snapshot` row in the Log at the next `lifecycle.expire_time` (if the deploy is after that time, the first snapshot is taken at the next tick and its `all` row says `after_expire`); then, once, `python -m factotum sweep canvas --states --days-back N` with the N the owner chose (free; it reaches Canvas; it writes `canvas_states` only).
  - **The back-out:** the previous commit and a restart; no restore. What stays: the eight tables and their rows, unread by the old build; the two state keys; what Step 2's item 5 saw.
  - **What the owner sees** (spec §22's 1a cell, word for word in substance): after some tasks he finishes outside Review, one line with six answers, Not sure and Skip, at most three a day; "Working on it" on an opened task; a Canvas close's History naming what Canvas said; an answer in History in words; Settings → Stats with one switch. He hears nothing new. Nothing paid runs. Rows for Review's questions are being made and wait, up to 21 days each, for stage 1f.
- [ ] **Step 4: Commit.** The lead then runs the whole-stage review and one fix pass, a second whole-suite run on the fixed head, and the deploy.

---

## Planner's calls

Decisions the spec left open or stated two ways. Each is built as written; a word from the owner or the lead changes any of them.

1. **`followup_answer` and `task_answers` are built in 1a, for kind `dropped` only.** §18 puts the table in 1a and §22 says "the ops for an answer and a start mark"; §24 (c) 11 asks for a test in 1a that an op applies on a dropped task. 1f then touches only Review's side.
2. **`followups.waiting` and `waiting_all` are built in 1a; the catch-up seed is not.** §22's table puts "the one function that picks the ten" in 1f, the lead's brief in 1a. It is a read that nothing on Review calls yet, the snapshot needs its count from the first night, and the toast needs the same reading of "answered". The seed stays in 1f because a seeded row's 21 days run from the seed.
3. **The six answers' keys and labels are code constants; `stats.time.buckets` is not built.** §17 lists it as a file-only table of labels and bounds. Stage 1f's spoken templates and matcher words are fixed per answer, so a configurable label would disagree with what is said; the bounds already follow `day_minutes` and `week_days`.
4. **1a ships only the config keys it reads** (eight file-only keys and `stats.time.ask`). `stats.time.min_answers`, `pool_k`, `stats.week_starts`, `stats.outside_sources` arrive with the engine (1s); `review.followups.tag_share` and `tag_per_week` with 1t.
5. **`time_answer` needs `time_bounds` from its caller**, as §23 gives the `tag` op its `tag_keys`: `batches.apply` takes no config, and a batch applied without the bounds skips the op. So `/api/batches/apply` cannot write an answer with bounds of the page's choosing.
6. **`tray.py` is not edited, so the tray accepts the three ops by name** (`tray.OPS` is built from `batches.OPS`). Nothing in the page stages one in 1a; a test pins that such a row decides nothing and lays nothing over a task. Excluding them would be an edit on Review's path that 1f would undo.
7. **A row is live when it is not marked removed AND its batch is not undone.** The spec says only "marked removed". The second half costs one join and makes the back-out safe: the old build's Undo does not know the entry and marks the batch undone without touching the row.
8. **One live start mark per task; a second press is answered `already`.** The spec says the mark "records the instant and nothing else". The first mark is the one an active span reads.
9. **The three new routes are `NOT_PRESS`.** §19 leaves it to the builder. §20 requires that the voice's "undo" of an add still works after an answer; a counted press would make that undo say there is nothing to undo. The page's own generous guess still drops its reply after such a tap, as it does for "Say how it went" today (known and left).
10. **The time route takes an answer only for a `done` task, with `how` `close` or `later`.** The op itself has no status rule (§20); the route is the question's own place and the question is about finished work. `review` is Review's, staged in 1f.
11. **The toast is offered from one place: the page's own tray Apply off the Review tab** (`applyAll`). See "Found in the spec" 2.
12. **A dropped task is asked "why" when its size is in `stats.time.ask_sizes`** (D32: large and medium). One key for both questions' "large and medium".
13. **An unsized finished task is drawn like a small one** (one in four). The spec's rule names sizes only.
14. **The draw is SHA-256 of `took:<id>`**, not `id % 4`: a recording's tasks have consecutive ids, and a hash keeps the share at any `sample_small`.
15. **The job runs every five minutes** (`_every`), so a row appears 10 to 15 minutes after a close. "On the tick" would write and commit a state row every 30 seconds.
16. **The job's starting mark is the highest batch id at its first run.** Closes from before the release are the catch-up's.
17. **The snapshot lives in `factotum/stats_snapshot.py`**, not in the engine's `stats.py` (which 1s creates), so that a rollback of the tab never takes the record with it (§22 rule 3).
18. **A snapshot taken after `expire` ran that day is written and marked `after_expire`**, instead of left as a gap. See "Found in the spec" 4.
19. **`build` is `api.build_stamp()` read through a lazy import**, empty when it cannot be read. It is the only build stamp the code has; it covers the page's files.
20. **Event days are filled late at most 30 days back, and never beyond the shortest keep in force.** §7 says "inside every keep window"; `assistant.cards.keep_days` may be set as low as 1.
21. **Activity's "by mode" is `aloud_sessions.mode` as it stands when counted** (the session's last mode), the only mode the row keeps.
22. **`canvas_states` is keyed by the task whose `source_key` is the item's**, also when that task was merged away; the engine follows `same_as` when it judges.
23. **The record's hand-in sets the stored `submitted` flag**, and a reading of "not known" never overwrites a known zero flag. §4.3 says the flag follows Canvas; a failed read is not Canvas saying anything.
24. **The wider read leaves the two first-seen days empty** on a row it makes: it did not see the moment. An ordinary sweep that first meets an item already graded stamps that day, which is what the column says.
25. **Two more close notes than the spec quotes**: "Canvas: excused" and "Canvas: ticked off", so every Canvas close says its state.
26. **At most 20 extra reads in an ordinary fetch and 200 in the wider read**; an item beyond the cap keeps its flag as it was and is read at the next sweep.
27. **The recording's row is written as soon as the recording is known, before the Claude run**, and never in a dry run: a failed run must not lose a length Plaud may not have tomorrow.
28. **`GET /api/tasks/{id}` gains `time` only when there is a live record**, the hand-off's way of keeping recorded answers as they are.
29. **Settings → Stats is one switch in 1a**; the tap for the wider Canvas read arrives with 1s, as §19 says.
30. **Names the spec does not give.** The answers' stored keys (`under_30`, `hour`, `few_hours`, `day`, `few_days`, `week_plus`, `unsure`) and the reasons' (`not_needed`, `someone_else`, `no_time`, `decided_against`, `not_real`); the `changes` field of a `followup_answer` (`answer`, beside the spec's `time`); the modules `task_records.py` and `stats_snapshot.py`; the state row `state.followups.since_batch`; the `counts_json` key names of Task 2. Stored keys are never renamed after the first deploy.

## Found in the spec

Where the code contradicts the spec, or the spec cannot be built as written for 1a, and what this plan does. The spec is not edited.

1. **The toast's row cannot be one "the job made ten minutes after the close"** (`followup-review-items.md` R1.5, which §4.8 follows): the toast is shown seconds after the Apply. §18 does allow the toast's route to write the table. *The plan:* the route makes the row, with `toast_at`, and the job's later `INSERT OR IGNORE` finds it.
2. **§4.5.1 and §4.8.3 list a reminder's Done, a spoken done in Assist mode and Chat's close among the closes that get the toast.** In the code the only place the page shows a toast after its own batch is `applyAll` (`web/app.js`); a reminder's Done is a notification button or the server-drawn `/r/<token>` page, and a spoken Apply has no toast (§4.5.1 itself leaves the spoken case "for later"). *The plan:* one call site; every other close is asked on Review through its row, which D24 already wants.
3. **"The outcome question keeps the toast first."** In the code the outcome question is not in the Apply's toast: the toast holds a button, "Say how it went", that opens it, and `toast.next` is one slot that `saveOutcome` overwrites. *The plan:* a slot of its own (`toast.time`) and three named moments at which the line is drawn.
4. **§7 says the snapshot "records the list as it stood before the night's fading" and also that a failure "backs off an hour".** The retry runs after `expire`. The same holds on the deploy day. *The plan:* the retry's rows are written and the `all` row says `after_expire`.
5. **§7 names "the build stamp".** `api.build_stamp` is a function of `api.py` over the page's files; the scheduler does not import `api`. *The plan:* Planner's call 19.
6. **§4.3: "History says 'Canvas: handed in'".** History draws a change's note after "Why:" (`historyHtml`), so it reads "Done. Why: Canvas: handed in". No page change is made for it.
7. **§23: "out of both `changed_since` readers".** Confirmed at HEAD: `views.changed_since` and `aloud/assist.py::changed_since` both count any `changes` row. Both get one condition; the second is the one edit under `aloud/`.
8. **§24 (c) 11, whether `batches.apply` takes a change on a closed task.** Read at HEAD: `_apply_one` has no status rule (the outcome question already sets a field on a task just closed); only `_follow_thread` and the link rules refuse a closed task. The new ops are dispatched beside `follow_thread` with no such rule, and Task 4's first test pins it.
9. **§4.8.9 lists the statement-count pins as moving.** That is 1f's. Checked: adding tables does not move them (they stayed 255 and 149 through four releases that added tables), and 1a puts no read on a say's path.
10. **§3 says a decided card "is deleted after 90"** and §7 builds "inside every keep window" on it; the keep is configurable from 1 day (`cards.keep_days`). *The plan:* `fill_horizon` reads the configured keeps.
11. **`data-and-definitions.md` §2.3 puts the snapshot after `expire`;** the spec, later, puts it before. The spec is followed.
12. **`tray.OPS` is `batches.OPS` plus one**, so a new batch op is a tray op the moment it exists; and `/api/batches/apply` passes the page's changes to `batches.apply`. The spec's "those chips do not stage" is true of the page, not of the server. *The plan:* Planner's calls 5 and 6.

## After this plan

One line for each later stage; none is planned here.

- **1f, follow-up questions on Review.** Review's side of "how long" and "why dropped": the `f:` item, its order, options and decisions, the counts everywhere, the catch-up seed, Review aloud's sentences and matcher words, the review tools' words, the page's cards, one pattern in the aloud controller. Waits on: this plan's `followups.waiting`, the three ops and `task_records.answered`; may be built beside 1a and deployed days after; paid check T6.
- **1s, the Stats tab.** The engine (`factotum/stats.py`) and the rest of §4's definitions, the panels, the sentence builder, the question box and `tasks_stats`, the `stats` command, "How long did these take?" (which posts to this plan's time route with `how: later`), Settings → Stats with the wider Canvas read as a tap. Waits on: 1a deployed (it reads the snapshot, `canvas_states`, `task_time`, `recordings`); paid check T4.
- **1v, stats by voice.** `assistant_stats`, the fixed questions, the span reader, four prompt lines, Talk on the Stats tab with its required looks. Waits on: 1s; paid check T5.
- **1b, tags.** The lists, the `tag` op and its tables, the tagging run and its queues, suggestions, Check tags, two panels and three splits. Waits on: 1s for the panels; paid checks T1 and T2; the backfill is the owner's tap.
- **1t, the tag question on Review.** The third kind of follow-up. Waits on: 1f and 1b, and on how often the first real runs find no kind.
- **2, the public page.** Visibility, highlights, the bundle, the preview, Publish, the staleness reminder. Waits on: 1s and 1b, the owner's settings per project, a title and a folder; paid check T3; a look on the phone.
- **3, the resume export.** The export and `stats_resume`. Waits on: 2's builder and visibility settings.

## Not in this plan

Everything of the stages above; a toast after a spoken done; a tap in Settings for the wider Canvas read; the Stats tab's list; any per-item override of a Canvas zero; a fifth task size; pruning of any of the eight tables (none is ever pruned).
