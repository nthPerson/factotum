# The assistant, stage 0 (definitions): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One set of definitions in Python ("today", overdue, slipped, the windows, what is left out, the effort minutes, the orders, the screen's groups) that Today, Timeline, the brief, the summary, `tasks_query` and a read-only `view` command all read, with the five visible changes S1 to S5 shown side by side, before and after, on a copy of his database: the lead looks at them before the deploy and sends them to the owner at the deploy (the owner's word, 2026-11-22: "I'm good with you deploying stage 0 when it's ready if everything has gone to plan"; `10-decisions.md` §8).

**Architecture:** `factotum/definitions.py` (new, pure) holds every rule; `dates.resolve_window` reads a spoken range; `factotum/views.py` (new, reads only) lays the tray over the open rows (`as_applied`, the twin of the page's `view()` / `overlayRel`), builds Today's and Timeline's groups (`screen_lists`, served by `GET /api/tasks` as `lists` and by a new `GET /api/lists`) and runs the named views (`resolve`, `run`, `still`); `spoken.py` gains the words for a task line and a list. The page keeps every drawing and stops grouping: it draws the server's groups and asks `GET /api/lists` after each tray acknowledgement. No Claude run, no schema change, nothing new by voice.

**Tech Stack:** Python 3.12, FastAPI, SQLite, plain JS (one script, no build step), pytest, node 20 for page tests (functions cut out of `app.js` or a frozen copy and run), Chromium through playwright for the look.

**Spec:** `docs/superpowers/specs/2026-11-22-assistant-design.md` (§5.8, §5.9, §9.1; §12.1 rows 9, 10, 24, 31, 39, 45), the note it rests on, `docs/superpowers/research/2026-11-22-assistant/design/03-views-and-words.md` (N3; §2.5 and §2.7a are copied from), and the owner's decisions `docs/superpowers/research/2026-11-22-assistant/10-decisions.md` (D8, D19). Where N3 and the design differ, the design wins; where this plan departs from either, "Planner's calls" says so.

## Global Constraints

- **Where.** Work in `/home/robert/factotum/.worktrees/spoken-review`, branch `assistant`, from `db82127` (its code is byte for byte `db5dfbc`'s: `git diff db5dfbc db82127 -- factotum tests config` is empty). `/home/robert/factotum` outside `.worktrees` is the owner's LIVE system: never written, its `.env` never read, its `config/factotum.yaml` never opened, printed, copied or quoted by a builder (the one exception is Task 11, where a dev server and one script are pointed at it through `FACTOTUM_CONFIG` so the look shows his own scores: the process reads it, the builder never does), its service on port 8750 never touched. The lead merges and deploys.
- **A database to try things on** is a copy made with the backup API, never `cp`:
  `/home/robert/factotum/.venv/bin/python -c "import sqlite3,sys; s=sqlite3.connect('file:/home/robert/factotum/data/factotum.db?mode=ro', uri=True); d=sqlite3.connect(sys.argv[1]); s.backup(d); d.close(); s.close()" "$COPY"`
- **A dev server** is started from the worktree as cwd, on its own line (never after `cd … &&`, never piped through `tail` / `head`), on port 8751 with `--no-scheduler`, with the tests' config (the worktree has no `config/factotum.yaml` and no `.env`):
  `FACTOTUM_DB="$COPY" FACTOTUM_CONFIG=/home/robert/factotum/.worktrees/spoken-review/tests/fixtures/factotum.fixture.yaml /home/robert/factotum/.venv/bin/python -m factotum serve --port 8751 --no-scheduler > "$SCRATCH/server.log" 2>&1 &` then `echo $! > "$SCRATCH/server.pid"`; ended with `kill $(cat "$SCRATCH/server.pid")`, never `pkill -f`.
- **Tests:** `/home/robert/factotum/.venv/bin/pytest -q -p no:cacheprovider` from the worktree, offline, green before every commit. The suite never needs a network, a GPU or a `claude` program.
- **No `claude` run in this stage at all**, paid or free. No `--sentences`, no `chat`, no `planner`, no `sync-file`.
- **The page.** After any edit of `factotum/web/app.js`: `node --check factotum/web/app.js`, AND a page load in a browser on a copy (a `const` used above its line throws only at load), never code after a `//` comment on a line; screenshots at 1280×900 and 390×844 (390 with touch and mobile emulation so `PHONE()` holds), looked at before the task is called done.
- **No person-specific fact in code or in a committed file.** `tests/fixtures/factotum.fixture.yaml` is the tests' config and may be named by tests; nothing of the owner's database (task text, ids, counts) is committed; screenshots and the look's page stay in the scratchpad.
- **Words.** The words "blocked" and "dependency" appear in nothing the owner or an agent reads. Every fixed sentence the voice will say goes in `spoken.TEMPLATES` (the forbidden-words test, `tests/test_stage4_agent.py:462`, reads it); every other fixed text a person reads (group titles, the brief's line) joins that test's list in the task that adds it. Every spoken string passes `tests/test_spoken.py`'s `FORBID` pattern and comes back unchanged from `review_mcp.speakable`.
- **Scoring** happens only through `relations.scored` / `relations.score_one` (`tests/test_stage4_derived.py:87`), and every new reader ranks annotated rows (`:93`, extended here).
- **Views and lists read only:** no write, no stamp, no commit; safe on a `query_only` connection; `GET /api/lists` takes no `commit_lock` (it writes nothing) and `tests/test_review_fixes.py::test_every_write_on_the_shared_connection_in_the_api_takes_commit_lock` stays green.
- **Read-only commands never migrate:** `view` opens the database as `aloud-report` does (`__main__._open_reading`, `_not_migrated`), never `init_db`.
- **File-only keys** keep their literal default in the code, and `config/factotum.example.yaml`, `config/factotum.starter.yaml` and `tests/fixtures/factotum.fixture.yaml` carry the same value (a test per key). Stage 0 adds no Settings key and no schema change.
- **Values copied from the design (verbatim where it gives them):**
  - S1 "Timeline's Overdue holds firm dates only; a new group, "Soft dates passed", follows it." S2 "Rows inside Today's Overdue, Due today and Due tomorrow, and Timeline's Overdue, are in Top-then-score order." S3 "A row moved by a staged date changes group one round trip after the tap; its chip still changes at once." S4 "The morning brief leaves Later tasks out of its urgent groups and counts them." S5 "`/api/tasks`, commands, the add line and Search use the owner's day; invisible where his zone is the machine's."
  - `important`: "the Top list's rank, then score, then due, then id" (D8: "Most important": the Top list, then the score).
  - "Overdue" = a firm date that has passed; "slipped" = a soft date that has passed; `week` = 2 to 7 days, `next_week` = 8 to 14. Left out (D8): set for Later, waiting on a person (`waiting_on` set, or the old Waiting status), waiting on another task, each counted and said. A firm-dated task that waits on someone is left out and counted (§12.1 row 10).
  - Windows: `today`; `tomorrow`; `week` ("this week", "the next week", "the next seven days": days 0 to 7); `days_n` ("the next N days"); `next_week` ("next week": days 8 to 14); `by_day` ("by Friday", "the end of the week"); `on_day`; `month`. A window that starts today says its overdue part first. The spoken head always says the span.
  - `taxonomy.effort_minutes`: file, `{XS: 15, S: 60, M: 240, L: null}`. "Every size of at most N minutes fits; when none does, the smallest (ten minutes is XS, D19). A task with no size is counted, never offered." `taxonomy.projects[].heard_as`: file, `[]`.
  - A task line: "the short name (at most eight words), the date fact, and at most one "why" sentence; never a task number or a score". A list: "the count, at most three names (D24), then "And N more."". A pick: the first task's line, then "{n} more after it.", n = the view's `total` less one ("One more after it." for one, nothing for none). A list's words are at most 60. A view keeps at most 500 keys.
- **Commits:** one per task unless the task says otherwise; the message is one long plain sentence, a blank line, then exactly `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>`.

## Review Focus

1. **Midnight where the owner's zone and the machine's differ.** Between his midnight and the machine's, `/api/tasks`, a command ("push 3 tomorrow"), the add line, Search's `later` flag and `tasks_query` must all name his day, so the screen, the brief and the tools never disagree by a day about "overdue". Pinned by Task 2's `test_the_owners_day_rules_every_surface_across_midnight`.
2. **A firm-dated task that waits on someone.** The screen keeps it in Overdue and under Ready now (as today); every view leaves it out and counts it as `waits_person` (D8 read literally, §12.1 row 10), so "top overdue" never reads a task he cannot act on, and the count says it exists. Pinned by Task 4's `test_a_firm_overdue_task_waiting_on_someone_stays_on_the_screen` and Task 5's `test_a_firm_overdue_task_waiting_on_someone_is_counted_not_offered`.
3. **A staged change before Apply.** A staged date, Later, done, drop, merge or link must change what a view lists and where the screen groups a row, exactly as the page's own overlay draws it; a staged create is in no view. Pinned by Task 3's `test_as_applied_matches_the_old_view_for_every_row`, Task 4's `test_screen_lists_follow_the_tray_by_revision`, Task 5's `test_views_read_the_tray_as_applied` and Task 7's `test_a_staged_date_moves_its_row_one_answer_later`.
4. **Nothing there.** An empty group draws no section and the right empty sentence (with the Later count); a view that finds nothing has no keys, says its "Nothing …" sentence and its left-out counts, and never an empty list or a crash. Pinned by Task 4's `test_every_group_is_present_even_empty`, Task 6's `test_nothing_found_says_its_sentence_and_the_counts` and Task 7's `test_no_rows_draws_the_empty_sentence_with_the_later_count`; and a database where no task has a size, by Task 5's `test_fits_with_no_sizes_anywhere`.
5. **Hundreds of open tasks.** `tasks_query` cut to the 400 newest rows before scoring (`mcp_server.py:326`), so an old, overdue, pinned task could be missing from Chat's answer; a view over 600 open tasks keeps 500 keys and counts the rest. Pinned by Task 9's `test_tasks_query_scores_before_the_cut` and Task 5's `test_a_view_keeps_at_most_500_keys_and_counts_the_cut`.

---

## Pre-flight map

| File | Responsibility | Task |
|---|---|---|
| `factotum/definitions.py` (new) | `today`, `days_to`, `due_class`, `is_later`, `offered`, `ready_now`, effort minutes, `reason`, `ORDERS`, `URGENT_ORDER`, `heard_as` | 1 |
| | `GROUPS`, `RECENT_CAP` | 4 |
| `factotum/dates.py` | `Window`, `WINDOW_KEYS`, `resolve_window` (added at the end; nothing existing changes) | 1 |
| `factotum/review_queue.py:75-79` | `today` forwards to `definitions.today` | 1 |
| the three YAML files | `taxonomy.effort_minutes`, `heard_as: []` | 1 |
| `factotum/api.py` | the owner's day in `list_tasks` (:548), `get_one` (:618), `parse_command` (:640), `add_preview` (:647), `search_advanced` (:660), `add_task` (:666), `apply_batch` (:685), the chat routes (:1845, :1859, :1892) | 2 |
| | `list_tasks` adds `lists`; new `GET /api/lists` | 4 |
| `factotum/mcp_server.py` | `Context.__post_init__` (:102) and `dispatch` (:1832) use the owner's day | 2 |
| | `tasks_query` (:299-344) | 9 |
| `factotum/__main__.py` | `today` (:389) and `search` (:461) use the owner's day | 2 |
| | `view` and `view sizes` (beside `aloud-report`, before `init_db`) | 6 |
| `factotum/app_push.py:318` | the badge count's day is Review's (`review_queue.today`) | 2 |
| `factotum/views.py` (new) | `overlay`, `as_applied` | 3 |
| | `screen_lists` and its private arrangement (`_arrange_today`, `_nest`) | 4 |
| | `VIEW_CAP`, `NAMES`, `VIEWS`, `Resolved`, `resolve`, `run`, `still` | 5 |
| `factotum/spoken.py` | new `TEMPLATES` keys (`v_…`), `MAX_LIST_SAY`, `LIST_NAMES`, `task_line`, `why_words`, `left_out_words`, `window_words`, `size_words`, `view_words`; `entry` and every existing key untouched | 6 |
| `factotum/web/app.js` | `todayGroups`, `timelineGroups`, `todayEmptyHtml`, `linkBarHtml` read `data.lists`; new `listsGroups`, `listsAsk`, `openNow`; `trayAnswer` calls `listsAsk`; `arrangeToday`, `nestWaiting`, `readyRow`, `dueDays`, `RECENT_CAP` removed | 7 |
| `factotum/brief.py` | `build`'s three urgent groups through the definitions; `LATER_LINE`, `LATER_LINE_1` | 8 |
| `factotum/summary.py` | `focus` through the definitions (same answer) | 8 |
| `tests/js/screen_db5dfbc.js` (new) | the old page's grouping and overlay, frozen at `db5dfbc` | 3 |
| `tests/screen_helpers.py` (new) | the world (fixture database) and the node runner for the frozen copy | 3 |
| `tests/test_definitions.py` (new) | Task 1 | 1 |
| `tests/test_owners_day.py` (new) | Task 2 | 2 |
| `tests/test_as_applied_parity.py` (new) | Task 3 | 3 |
| `tests/test_screen_parity.py`, `tests/test_screen_lists.py` (new) | Task 4 | 4 |
| `tests/test_views.py` (new) | Task 5 | 5 |
| `tests/test_spoken_views.py`, `tests/test_view_cli.py` (new) | Task 6 | 6 |
| `tests/test_screen_page.py` (new); `tests/test_tray_page.py` (one stub line) | Task 7 | 7 |
| `tests/test_brief_summary.py` (new) | Task 8 | 8 |
| `tests/test_tasks_query_views.py` (new) | Task 9 | 9 |
| `tests/test_stage4_derived.py` (`test_every_surface_reads_annotated_rows`) | extended | 4, 5 |
| `tests/test_stage4_agent.py` (`test_nothing_the_user_or_the_agent_reads_says_blocked_or_dependency`) | extended with group titles and the brief's lines | 4, 8 |
| `SPEC.md`, `docs/SETUP.md`, `CLAUDE.md` | the documents | 10 |
| scratchpad `stage0-look/` (never committed) | THE LOOK | 11 |

No two tasks edit the same function: `definitions.py` gains names in Tasks 1 and 4 only; `views.py` gains names in Tasks 3, 4 and 5; `api.py`'s `list_tasks` is touched in Task 2 (one line, its `today`) and Task 4 (`lists`), in that order.

---

### Task 1: The definitions, the windows and the effort keys

**Files:**
- Create: `factotum/definitions.py`, `tests/test_definitions.py`
- Modify: `factotum/dates.py` (append), `factotum/review_queue.py:75-79`, `config/factotum.example.yaml` (`taxonomy:`), `config/factotum.starter.yaml` (`taxonomy:`), `tests/fixtures/factotum.fixture.yaml` (`taxonomy:`)

**Interfaces:**
- Consumes: `reminders.local_now(cfg)` (`reminders.py:29-31`), `dates.parse_date`, `dates.resolve_spoken` (`dates.py:187-246`), `lifecycle.is_long_term` (`lifecycle.py:42-43`), `C.project_weight`, `C.get`.
- Produces:
```python
# factotum/definitions.py: pure (no connection, no I/O but the clock in today()); imports lifecycle and reminders lazily
EFFORT_MINUTES = {"XS": 15, "S": 60, "M": 240, "L": None}          # file-only taxonomy.effort_minutes
DUE_CLASSES = ("overdue", "slipped", "today", "tomorrow", "week", "next_week", "later_dated", "undated_longterm", "undated")
LEFT_OUT = ("later", "waits_person", "waits_task")
WHYS = ("top", "manual", "needed", "frees", "owed", "quick", "start", "mentions", "weight")      # first that holds wins
URGENT_ORDER = "important"          # S2's one switch: "due" puts the four urgent groups and the overdue view back in date order
def today(cfg: dict) -> date        # reminders.local_now(cfg).date(), looked up at call time (tests monkeypatch reminders.local_now)
def days_to(t: dict, today: date) -> int | None                     # by the date part of `due`
def due_class(t: dict, today: date, cfg: dict | None = None) -> str # undated_longterm: lifecycle.is_long_term(t, cfg) when cfg, else bool(t["longterm"])
def is_later(t: dict, today: date) -> bool                          # snoozed_until's date part after today
def offered(t: dict, today: date) -> str | None                     # None or the first of LEFT_OUT that holds
def ready_now(t: dict) -> bool                                       # app.js:1562: not waiting on an open task, or firm-dated
def effort_minutes(cfg: dict) -> dict[str, int | None]               # keys: the configured sizes (taxonomy.efforts, default XS S M L)
def sizes_for(minutes: int, cfg: dict) -> list[str]
def fits(t: dict, minutes: int, cfg: dict) -> bool | None            # None only when the task has no size
def reason(t: dict, today: date, cfg: dict, top_pos: int | None) -> dict   # {"fact", "fact_day", "why", "why_n", "why_ref", "why_day"}
def heard_as(cfg: dict) -> dict[str, list[str]]                      # project name → aliases (lower-cased strings; anything else dropped)
ORDERS: dict[str, Callable[[dict], tuple]]   # sort keys: important, due, score, added, slipped, waiting, later, top
# factotum/dates.py
class Window(NamedTuple): key: str; start: date; end: date; starts_today: bool
WINDOW_KEYS = ("today", "tomorrow", "week", "days_n", "next_week", "by_day", "on_day", "month")
def resolve_window(text, today: date) -> Window | None
```
- Rules a body must follow:
  - `due_class`: no date → `undated_longterm` or `undated`; past and `hard` → `overdue`; past and soft → `slipped` (Top or not); 0 → `today`; 1 → `tomorrow`; 2..7 → `week`; 8..14 → `next_week`; above → `later_dated`. A datetime due counts by its date (`"2026-11-22T17:00"` is today on 2026-11-22).
  - `offered`: `later` when `is_later`; `waits_person` when `waiting_on` holds a non-blank string or `legacy_status == "Waiting"` (`brief.py:67`); `waits_task` when `(t.get("rel") or {}).get("waits_on_open")` is non-empty. Order of the test: later, waits_person, waits_task. A firm overdue task waiting on a person is `waits_person`.
  - `effort_minutes`: start from `EFFORT_MINUTES` for each configured size (a configured size missing from it has `None`); a configured value that is an `int` (not `bool`) in 1..10080, or `None`, replaces it; anything else keeps the default.
  - `sizes_for`: the configured sizes whose minutes are set and at most `minutes`, in configured order; when none, the one with the smallest minutes; when no size has minutes, `[]`.
  - `fits`: `None` when `effort` is empty; `True` when `effort in sizes_for(...)`; else `False` (a size whose minutes are `None`, as `L`, never fits).
  - `reason.fact`: `overdue` / `slipped` / `due` (any future or today date) / `no_date`, with `fact_day` = the row's `due` string as stored (so a time is kept) or None. `reason.why`, first that holds: `top` (`top_pos` given; `why_n` = it), `manual` (`manual_priority` P0 or P1), `needed` (`rel.needed_by`: `why_ref` = `needed_by_id`, `why_day` = `needed_by`), `frees` (`rel.frees_open` non-empty: `why_n` = its length, `why_ref` = its first id), `owed` (`counterpart` set), `quick` (`scoring.quick_win`: 0 ≤ days_to ≤ `within_days` and effort in its `efforts`), `start` (`scoring.start_now` likewise), `mentions` (`mentions` ≥ 2: `why_n` = mentions), `weight` (`C.project_weight` is `high`); else None. Read from the row and `rel`, never from `score_reasons`.
  - `ORDERS`: `important` = (0 if `top_rank` else 1, `top_rank or 0`, −`score or 0`, `due or "9999"`, `id`); `due` = (`due or "9999"`, `id`); `score` = (−`score or 0`, `id`); `added` = `created_at` newest first, then `id` ascending; `slipped` = `due` newest first, then `id`; `waiting` = (`waiting_since or created_at`, `id`); `later` = (`snoozed_until`, `id`); `top` = (`top_rank`, `id`). Each is a key for `sorted(rows, key=ORDERS[name])` (`added` and `slipped` may need a two-pass stable sort; the tests fix the result).
  - `resolve_window`: lower-case, trim, drop a trailing `?.!`, collapse spaces; whole phrases only. `today`/`tonight` → (today, D, D, True); `tomorrow` → (tomorrow, D+1, D+1, False); `this week`, `the next week`, `the next seven days`, `in the next week`, `over the next week` → (week, D, D+7, True); `[in |over ]the next N days`, N 1..31 as digits or words (`resolve_spoken`'s number words) → (days_n, D, D+N, True); `next week`, `the week after` → (next_week, D+8, D+14, False); `by|before|until|till D` with D what `resolve_spoken` reads and not before today, and `the end of the week` (the coming Sunday; today on a Sunday) → (by_day, D0, D, True); `on D` or a bare D that `resolve_spoken` reads → (on_day, D, D, False); `this month`, `by the end of the month` → (month, D0, last day of the month, True); anything else None.

- [ ] **Step 1: Write the failing tests** (`tests/test_definitions.py`, `D = date(2026, 11, 22)`, a Sunday; rows built inline with `id`, `name`, `status="open"`, `due`, `hard`, …):
```python
def test_today_is_the_owners_day(monkeypatch, cfg):
    monkeypatch.setattr(reminders, "local_now", lambda c: datetime(2026, 11, 23, 0, 30))
    assert definitions.today(cfg) == date(2026, 11, 23) and review_queue.today(cfg) == date(2026, 11, 23)

@pytest.mark.parametrize("due,hard,extra,cls", [
    ("2026-11-21", 1, {}, "overdue"), ("2026-11-21", 0, {}, "slipped"), ("2026-11-21", 0, {"top_rank": 1}, "slipped"),
    ("2026-11-22T17:00", 1, {}, "today"), ("2026-11-23", 0, {}, "tomorrow"), ("2026-11-24", 0, {}, "week"),
    ("2026-11-29", 0, {}, "week"), ("2026-11-30", 0, {}, "next_week"), ("2026-12-06", 0, {}, "next_week"),
    ("2026-12-07", 0, {}, "later_dated"), (None, 0, {"longterm": 1}, "undated_longterm"),
    (None, 0, {"project": "BDA M.S."}, "undated_longterm"), (None, 0, {}, "undated")])
def test_due_class(due, hard, extra, cls, cfg): ...            # with cfg: the fixture's BDA M.S. is never_fade

def test_offered_in_its_order():
    # snoozed_until D+1 and waiting_on → "later"; snoozed_until D → None; waiting_on "Dana Lee" → "waits_person";
    # waiting_on "  " → None; legacy_status "Waiting" → "waits_person"; rel {"waits_on_open": [5]} → "waits_task";
    # due D-3, hard 1, waiting_on "Dana Lee" → "waits_person" (§12.1 row 10)
def test_ready_now(): ...                       # waits_on_open [5] and soft → False; and hard with a due → True; none → True
def test_effort_minutes_default_and_bad_values(cfg):
    assert definitions.effort_minutes({}) == {"XS": 15, "S": 60, "M": 240, "L": None}
    c = {"taxonomy": {"effort_minutes": {"XS": 10, "S": True, "M": "x", "L": 600}}}
    assert definitions.effort_minutes(c) == {"XS": 10, "S": 60, "M": 240, "L": 600}
    assert definitions.effort_minutes({"taxonomy": {"efforts": ["S", "XL"]}}) == {"S": 60, "XL": None}
@pytest.mark.parametrize("n,want", [(10, ["XS"]), (15, ["XS"]), (60, ["XS", "S"]), (240, ["XS", "S", "M"]), (1000, ["XS", "S", "M"])])
def test_sizes_for(n, want): ...                # and with taxonomy.efforts [S, M, L]: sizes_for(10) == ["S"]; with every minute None: []
def test_fits():                                 # effort None → None; "L" at 480 → False; "XS" at 10 → True; "S" at 10 → False
def test_reason_codes(cfg):
    # due D+5 hard, top_pos 1 → {"fact": "due", "fact_day": "2026-11-27", "why": "top", "why_n": 1, ...}
    # due D-3 hard, manual_priority "P1" → fact "overdue", why "manual"
    # rel {"needed_by": "2026-11-24", "needed_by_id": 12} → why "needed", why_ref 12, why_day "2026-11-24"
    # rel {"frees_open": [12, 14]} → why "frees", why_n 2, why_ref 12;  counterpart "Sam" → "owed"
    # effort "XS", due D+1 soft → "quick";  effort "L", due D+5 → "start";  mentions 3 → "mentions", why_n 3
    # project "DiCE Lab" (high in the fixture) and nothing else → "weight";  project "Unknown" (medium) → why None; no due → fact "no_date"
def test_orders():
    # 1 {top_rank 2, score 10, created "2026-11-01"}; 2 {top_rank 1, score 5, due "2026-11-30", created "2026-11-03"};
    # 3 {score 90, due "2026-11-25", created "2026-11-02"}; 4 {score 90, due "2026-11-23", created "2026-11-03"}; 5 {score 50, created "2026-10-30"}
    # important → [2, 1, 4, 3, 5]; due → [4, 3, 2, 1, 5]; score → [3, 4, 5, 1, 2]; added → [2, 4, 3, 1, 5]; slipped → [2, 3, 4, 1, 5] (undated last)
@pytest.mark.parametrize("text,want", [
    ("today", ("today", D, D, True)), ("Tonight", ("today", D, D, True)), ("tomorrow", ("tomorrow", D1, D1, False)),
    ("this week", ("week", D, D7, True)), ("the next week", ("week", D, D7, True)), ("The next seven days?", ("week", D, D7, True)),
    ("in the next week", ("week", D, D7, True)), ("the next 10 days", ("days_n", D, D10, True)), ("in the next ten days", ("days_n", D, D10, True)),
    ("next week", ("next_week", D8, D14, False)), ("the week after", ("next_week", D8, D14, False)),
    ("by friday", ("by_day", D, FRI, True)), ("until friday", ("by_day", D, FRI, True)), ("the end of the week", ("by_day", D, D, True)),
    ("on friday", ("on_day", FRI, FRI, False)), ("friday", ("on_day", FRI, FRI, False)),
    ("this month", ("month", D, date(2026, 11, 30), True)), ("by the end of the month", ("month", D, date(2026, 11, 30), True))])
def test_resolve_window(text, want): ...         # FRI = date(2026, 11, 27); D1, D7, D8, D10, D14 = D + n days
@pytest.mark.parametrize("text", ["", "what's due", "next month", "the next 40 days", "by yesterday", "whenever"])
def test_resolve_window_refuses(text): assert dates.resolve_window(text, D) is None
def test_effort_minutes_and_heard_as_in_the_three_files():
    # for example, starter, FIXTURE (as tests/test_aloud_tune.py:32-38 finds them): C.get(cfg, "taxonomy.effort_minutes") == {"XS": 15, "S": 60, "M": 240, "L": None}
    # and every project's heard_as, when present, is a list; the first project of each file carries heard_as: []
```
- [ ] **Step 2: Run** `/home/robert/factotum/.venv/bin/pytest tests/test_definitions.py -q -p no:cacheprovider`. Expected: FAIL (`No module named 'factotum.definitions'`).
- [ ] **Step 3: Implement** the names above. In the three YAML files under `taxonomy:`: `effort_minutes: {XS: 15, S: 60, M: 240, L: null}` (the example's comment: "file only. Minutes each effort size may take: a size fits an ask of N minutes when its minutes are at most N; with none, the smallest size; null never fits (docs/SETUP.md §24)"), and `heard_as: []` on the first project of each file (the example's comment: "file only. How the ear writes this project's name when he says it, lower case, e.g. [dice lab, dice]; tuned from what he hears"). `review_queue.today` becomes `return definitions.today(cfg)` with its docstring kept.
- [ ] **Step 4: Run** the file, `tests/test_review_pass.py tests/test_aloud_turns.py tests/test_stage3_review_tools.py` (they monkeypatch `review_queue.today`), then the suite. Expected: PASS.
- [ ] **Step 5: Commit** `git add factotum/definitions.py factotum/dates.py factotum/review_queue.py config/factotum.example.yaml config/factotum.starter.yaml tests/fixtures/factotum.fixture.yaml tests/test_definitions.py` with a message like: "Add the definitions every surface will read (the owner's day, overdue and slipped, what is left out, effort minutes, a task's reason codes and the orders), the spoken windows in dates.resolve_window, and the two file-only taxonomy keys in the three YAML files, with Review's day forwarding to definitions.today".

### Task 2: S5, the owner's day everywhere it means "today"

**Files:**
- Modify: `factotum/api.py` (:548, :618, :640, :647, :660, :666, :685, :1845, :1859, :1892), `factotum/mcp_server.py` (:102, :1832), `factotum/__main__.py` (:389, :461), `factotum/app_push.py:318`
- Test: `tests/test_owners_day.py`

**Interfaces:**
- Consumes: `definitions.today(cfg)` (Task 1). In `api.py` the config is `eff_cfg()` (or the route's `ecfg`); in `mcp_server.Context`, `self.cfg`; in `__main__`, `ecfg`; in `app_push`, `review_queue.today(cfg)` (the count is Review's, CLAUDE.md "Review's day is `review_queue.today(cfg)`").
- Produces: no new name. Left on the machine's day on purpose: `api.py:1188`, `:1217`, `:1629` (`runner.unavailable_today`, a per-day key the runner writes with its own clock), `db.py:313` (a migration has no config).

- [ ] **Step 1: Write the failing tests:**
```python
def test_the_owners_day_rules_every_surface_across_midnight(conn, cfg, tmp_path, monkeypatch):
    # the owner is already on 2026-11-23 at 00:30; the machine's date.today() is whatever it is
    monkeypatch.setattr(reminders, "local_now", lambda c: datetime(2026, 11, 23, 0, 30))
    # tasks: 3 (open), 4 (snoozed_until "2026-11-23")
    client = TestClient(create_app(cfg, db_path=str(tmp_path / "t.db")))
    assert client.get("/api/tasks").json()["today"] == "2026-11-23"
    assert client.post("/api/commands", json={"text": "push 3 tomorrow"}).json()["changes"][0]["fields"]["due"] == "2026-11-24"
    assert client.get("/api/add/preview", params={"text": "Call the lab tomorrow"}).json()["change"]["fields"]["due"] == "2026-11-24"
    later = client.get("/api/search/advanced", params={"flags": ["later"], "status": ["open"]}).json()
    assert 4 not in [r["id"] for r in later["results"]]             # snoozed until his today: no longer Later
    assert M.Context(connect(tmp_path / "t.db"), cfg).today == date(2026, 11, 23)

def test_no_machine_day_in_the_routes():
    src = inspect.getsource(api).splitlines()
    assert [l for l in src if "date.today()" in l and "unavailable_today" not in l] == []
    assert "date.today()" not in inspect.getsource(M.Context) and "ctx.today = date.today()" not in inspect.getsource(M)
    assert "today = date.today()" not in inspect.getsource(cli.main)
```
- [ ] **Step 2: Run** the file. Expected: FAIL (`today` is the machine's date; the source checks find the lines).
- [ ] **Step 3: Implement:** replace each listed `date.today()` with `definitions.today(<cfg>)`; in `__main__.main`, `today = definitions.today(ecfg)` and the `search` branch passes `today`.
- [ ] **Step 4: Run** the file, `tests/test_phase5.py tests/test_stage4_agent.py tests/test_search.py tests/test_stage6.py tests/test_stage8.py`, then the suite. Expected: PASS.
- [ ] **Step 5: Commit** with a message like: "Use the owner's day, definitions.today, wherever a route, the MCP server's context or the command line meant today (task lists, commands, the add line, Search, a task's details, a batch, the chat routes), and Review's day for the badge count, leaving only the runner's per-day unavailable key on the machine's clock".

### Task 3: The tray laid over, and the old page frozen beside it

**Files:**
- Create: `factotum/views.py` (`overlay`, `as_applied` only), `tests/js/screen_db5dfbc.js`, `tests/screen_helpers.py`, `tests/test_as_applied_parity.py`

**Interfaces:**
- Consumes: `tray.read(conn)` (`tray.py:127-133`: `{"rev", "entries": [[key, entry, meta], …]}`).
- Produces:
```python
# factotum/views.py
EDIT_FIELDS = ("name", "context", "why_now", "project", "effort", "hard", "who")        # app.js:6087
def overlay(rows: list[dict], entries: list[tuple[str, dict]], status_of: Callable[[int], str | None]) -> list[dict]
    # new dicts (rows never changed): app.js view() (:206-226) and overlayRel (:1379-1424) in Python, step for step:
    # fields from "<id>:due", then each "<id>:edit-<f>", then "<id>:top" / "<id>:lt" when op "set", then the decision "<id>";
    # a merge entry whose task_id is the row → status "dropped"; pin_top/unpin/longterm on ":top", ":lt" or the decision;
    # done/drop on the decision; rel: link/unlink/merge entries and judged suggestions ("e:<eid>" keys, or `ev` on any entry),
    # a link whose `other` is a string (a staged create's ref) ignored, needed_by cleared when frees_open empties and via is frees/chain.
    # status_of(id) answers for tasks outside `rows` (isOpenTask).
def as_applied(conn, rows: list[dict], *, entries: list[tuple[str, dict]] | None = None) -> list[dict]
    # entries default: the server's tray; status_of reads tasks.status
# tests/screen_helpers.py
D = date(2026, 11, 22)
def build_world(conn, cfg) -> dict[str, int]          # the fixture below: case name → task id; tray rows written with tray.write(origin "page") and committed
def page_input(client) -> tuple[dict, list[list]]     # (GET /api/tasks?status=open, GET /api/tray's entries)
def run_old(data: dict, entries: list, body: str) -> dict   # node: stubs + tests/js/screen_db5dfbc.js + `body`, which prints one JSON line
# pytest fixtures, imported by the test modules that use them (`from screen_helpers import world, world_client`):
@pytest.fixture
def world(conn, cfg, monkeypatch) -> dict[str, int]     # build_world, with the owner's day fixed to D (reminders.local_now → D 09:00)
@pytest.fixture
def world_client(world, cfg, tmp_path)                  # (TestClient(create_app(cfg, db_path=str(tmp_path / "t.db"))), world): the conn fixture's file
```
- **The frozen copy.** `tests/js/screen_db5dfbc.js` holds, as text cut from `git show db5dfbc:factotum/web/app.js` and never edited after: `TODAY` (:172), `byId` (:175), `BESIDE`, `view`, `openOnes`, `topList` (:205-228), `fmtDue`, `startOfDay`, `daysTo` (:233-247, `fmtWhen` excepted), `suggestionStaged` (:1330), `nameOf`, `isOpenTask`, `REL_OPS`, `emptyRel`, `overlayRel`, `isWaiting` (:1373-1425), `hasLinks` (:1500-1502), `effectiveLinkView` (:1560), `readyRow` (:1562), `under` (:1608), `nestWaiting`, `arrangeToday` (:1633-1671), `dueDays` (:2203), `todayGroups` (:2212-2223), `RECENT_CAP`, `timelineGroups` (:2240-2256), `EDIT_FIELDS`, `editKey` (:6087, :6089), and `esc` (:174). Its first lines are a comment: "The page's grouping and tray overlay as they were at db5dfbc, before stage 0 of the assistant moved the grouping into Python (factotum/views.py). Frozen: never edited. tests/test_screen_parity.py and tests/test_as_applied_parity.py compare Python with it; it is the only record of how the page grouped." `run_old` supplies `let data, staged, linkView` (staged = a `Map` from the tray entries, keys through the page's `trayKey` rule: digits → number) and nothing else: the frozen functions read no other global.
- **The world** (`build_world`; ids are the builder's; every case is a separate task unless it names two):

| Case | Row(s) | Reaches |
|---|---|---|
| `firm_yesterday` | firm, D-1 | today:overdue, timeline:overdue |
| `soft_yesterday` | soft, D-1 | timeline:slipped (S1); not on Today |
| `firm_old_top` | firm, D-5, top_rank 2 | first in the urgent groups under S2; Top |
| `reminded_overdue` | firm, D-2, a pending reminder at D 10:00 | today:overdue AND today:starting (the old page draws it twice) |
| `soft_today_heavy`, `firm_today_at_five` | soft D (a high-weight project); firm `"<D>T17:00"`, due_is_datetime 1 | today:today, timeline:today |
| `reminded_today` | soft D, a reminder at D 09:00 | today:today, not today:starting |
| `soft_tomorrow` | soft D+1 | today:tomorrow, timeline:week |
| `firm_tomorrow_waiting` | firm D+1, waiting_on "Dana Lee" | today:tomorrow; kept by Ready now; views: waits_person |
| `puller`, `firm_needed` | soft D+4; firm D+1 that waits_on `puller` | `puller` drawn in today:tomorrow just before `firm_needed`, which nests under it |
| `soft_day3`, `soft_day7`, `soft_day8`, `soft_day14`, `soft_day15` | soft at those days | today:week / timeline:week, nextweek, later boundaries |
| `later_today` | soft D, snoozed_until D+3 | timeline:today only; later_only |
| `waiting_parent`, `waiting_child` | soft D+4 both; child waits_on parent | child nested under parent; child hidden by Ready now |
| `firm_waiting_child`, `undated_parent` | firm D+5 waits_on an undated task | stays under Ready now; no nest on Today |
| `top_undated` | no date, top_rank 1 | timeline:backlog; Top first |
| `longterm_undated`, `never_fade_undated` | longterm 1; a never_fade project | timeline:longterm |
| `reminded_undated` | no date, a reminder at D+1 09:00 | today:starting |
| `freed`, `closed_done` | soft D+2 waits_on a done task | rel freed_at; a closed neighbour |
| `suggested` | a pending link_suggestion between `soft_day3` and `soft_day8`, judged in the tray (`e:<eid>`, dismissed) | rel.suggestions overlaid |
| `staged_date` | no date; tray `"<id>:due"` set due D+7 (its id above `soft_day7`'s) | today:week last, timeline:week (as_applied) |
| `staged_done`, `staged_drop` | soft D; firm D-1; tray decisions done, drop | gone from every group |
| `staged_merge`, `merge_target` | soft D+2 both; tray merge of the first into the second | the first gone |
| `staged_link_a`, `staged_link_b` | soft D+3 both; tray `rel:` link a waits_on b | a nested under b; a hidden by Ready now |
| `staged_later` | soft D; tray decision set snoozed_until D+2 | leaves Today; later_only |
| `staged_pin` | soft D+1; tray `"<id>:top"` pin_top | first in today:tomorrow under S2; last in Top |
| `staged_edit` | soft D+3; tray `"<id>:edit-project"` and `"<id>:edit-effort"` | as_applied fields |
| fillers | 24 undated tasks, mentions 1 to 5, distinct created_at | timeline:backlog by score; Recently added cut at 30 |

  No staged change touches a backlog row or a row of the four urgent groups but `staged_pin`, `staged_done`, `staged_drop` and `staged_later` (whose effects are membership): the old page keeps the server's score and order for staged rows (Planner's call 3).

- [ ] **Step 1: Write the failing tests** (`tests/test_as_applied_parity.py`; skipped when node is missing, as `tests/test_tray_page.py:19` does):
```python
FIELDS = ("status", "due", "hard", "top_rank", "longterm", "snoozed_until", "name", "project", "effort", "counterpart", "waiting_on", "why_now", "context")
def test_as_applied_matches_the_old_view_for_every_row(conn, cfg, tmp_path):
    # world; data, entries = page_input(client); old = run_old(data, entries, "print every row's view(t), its rel's compact keys")
    # new = views.overlay(<annotated open rows of the same db>, entries, status_of): for every id, FIELDS equal, and rel:
    # links as {(kind, dir, other)}, waits_on_open, frees_open, goal_id, steps_open, steps_total, needed_by, needed_by_id,
    # needed_by_via, and {s["evidence_id"]} of suggestions equal
def test_as_applied_reads_the_servers_tray(conn, cfg):        # as_applied(conn, rows) == overlay(rows, <tray entries>, …)
def test_overlay_never_changes_its_rows(conn, cfg):            # deep copies compared before and after
def test_the_frozen_copy_is_db5dfbc():
    # skip when `git` or the commit is unavailable; each function and const in tests/js/screen_db5dfbc.js equals the text cut
    # from `git show db5dfbc:factotum/web/app.js` with the brace rule of tests/test_tray_page.py::_fn
```
- [ ] **Step 2: Run** the file. Expected: FAIL (`No module named 'factotum.views'`).
- [ ] **Step 3: Implement** `overlay` and `as_applied`, the frozen copy (cut by a scratch script, pasted once, its header added) and `tests/screen_helpers.py`.
- [ ] **Step 4: Run** the file and the suite. Expected: PASS.
- [ ] **Step 5: Commit** with a message like: "Add views.overlay and views.as_applied, the Python twin of the page's view() and overlayRel, proven equal row by row in node against a copy of the page's grouping and overlay frozen at db5dfbc under tests/js, with a fixture world that reaches every group, every staged kind and every link arrangement".

### Task 4: The screen's groups in Python, behind a parity test written first

**Files:**
- Modify: `factotum/definitions.py` (`GROUPS`, `RECENT_CAP`), `factotum/views.py` (`screen_lists`, `_arrange_today`, `_nest`), `factotum/api.py` (`list_tasks`, new `GET /api/lists`), `tests/test_stage4_derived.py` (`test_every_surface_reads_annotated_rows`), `tests/test_stage4_agent.py:462` (group titles join its list)
- Create: `tests/test_screen_parity.py` (FIRST), `tests/test_screen_lists.py`

**Interfaces:**
- Consumes: Task 1's `due_class`, `is_later`, `ready_now`, `ORDERS`, `URGENT_ORDER`; Task 3's `as_applied`; `relations.annotate`, `relations.score_one`, `lifecycle.is_long_term`, `tray.rev`.
- Produces:
```python
# definitions.py: the screen's groups as data, in drawing order; "members" names a rule screen_lists applies, "order" a key of ORDERS
GROUPS = (
  {"key": "today:overdue",  "tab": "today", "title": "Overdue · hard deadlines", "cls": "crit", "members": "overdue",  "order": "urgent"},
  {"key": "today:today",    "tab": "today", "title": "Due today",               "cls": "warn", "members": "today",    "order": "urgent"},
  {"key": "today:tomorrow", "tab": "today", "title": "Due tomorrow",            "cls": "",     "members": "tomorrow", "order": "urgent"},
  {"key": "today:starting", "tab": "today", "title": "Starting soon · reminders set", "cls": "", "members": "starting", "order": "due"},
  {"key": "today:week",     "tab": "today", "title": "Rest of the week",        "cls": "",     "members": "week",     "order": "due"},
  {"key": "timeline:overdue",  "tab": "timeline", "title": "Overdue",            "cls": "crit", "members": "overdue",   "order": "urgent"},
  {"key": "timeline:slipped",  "tab": "timeline", "title": "Soft dates passed",  "cls": "",     "members": "slipped",   "order": "slipped"},
  {"key": "timeline:today",    "tab": "timeline", "title": "Today",              "cls": "warn", "members": "today",     "order": "due"},
  {"key": "timeline:week",     "tab": "timeline", "title": "This week",          "cls": "",     "members": "days_1_7",  "order": "due"},
  {"key": "timeline:nextweek", "tab": "timeline", "title": "Next week",          "cls": "",     "members": "next_week", "order": "due"},
  {"key": "timeline:later",    "tab": "timeline", "title": "Later",              "cls": "",     "members": "later_dated", "order": "due"},
  {"key": "timeline:longterm", "tab": "timeline", "title": "Undated · long-term", "cls": "",    "members": "undated_longterm", "order": "due"},
  {"key": "timeline:backlog",  "tab": "timeline", "title": "Undated · backlog",  "cls": "",     "members": "undated",   "order": "score"},
  {"key": "timeline:recent",   "tab": "timeline", "title": "Recently added · newest first", "cls": "", "members": "recent", "order": "added"})
RECENT_CAP = 30
# "urgent" means ORDERS[URGENT_ORDER] read at call time (a module attribute), so one assignment, or a monkeypatch, switches S2 everywhere.
# views.py
def screen_lists(conn, cfg, *, today: date | None = None, entries=None, keep_rows: bool = False) -> dict
  # → {"day": iso, "rev": tray revision laid over,
  #    "today": {"all": [G…5], "ready": [G…5], "later_only": {"all": [ids], "ready": [ids]}},
  #    "timeline": {"all": [G…9], "ready": [G…9]},
  #    "top": [ids by top_rank], "ready": [ids of open rows that are ready_now], "open": int, "rows": {id: row} only with keep_rows}
  # G = {"key", "title", "cls", "ids": [int], "under": [int], "pulled": {"<id>": int}}: every group always, empty or not
```
- Rules a body must follow: read every open row once with its pending and snoozed reminders (as `api.py:560`), `relations.annotate`, `as_applied`, then score every open row with `relations.score_one` and set `longterm_effective` with `lifecycle.is_long_term` (both after the overlay); rows closed by the overlay leave. Today's groups take the rows that are not `is_later`; Timeline's take every open row. `starting` = a reminder whose `fire_at[:10]` is at most one day after today (a past one included) on a row not in today:today or today:tomorrow (`app.js:2221`). `days_1_7` = tomorrow or week. `recent` = the `RECENT_CAP` newest by `added`. The Ready variants first keep only `ready_now` rows. Today's groups then go through `_arrange_today` (a port of `arrangeToday`, `app.js:1657-1671`, iterating the Today rows in `due` order, recording each pull in `pulled`) and `_nest` (a port of `nestWaiting`, `:1633-1652`, filling `under`); Timeline's are not arranged (`app.js:2257-2261`). `later_only` = the ids in Today's groups computed with Later rows kept, minus those in the groups without them, per filter (`todayEmptyHtml`, `:2235`).
- `GET /api/tasks` adds `"lists": views.screen_lists(conn, ecfg, today=today)` when `status == "open"` and no `project` is given. `GET /api/lists` returns `views.screen_lists(conn, eff_cfg(), today=definitions.today(eff_cfg()))`; a plain `def`, no lock, no write.

- [ ] **Step 1: Write the parity test first** (`tests/test_screen_parity.py`, node-skipped like Task 3's; for both link views `all` and `ready`, the old page's groups from `run_old` with `linkView` set, the new from `GET /api/tasks`' `lists`):
```python
def test_screen_lists_equal_the_old_page_but_s1_with_s2_off(world_client, monkeypatch):
    monkeypatch.setattr(definitions, "URGENT_ORDER", "due")
    # for every key but timeline:overdue and timeline:slipped: new ids == old row ids in order, new under == {ids of old rows with under: true}
    # S1: new timeline:overdue == [i for i in old timeline:overdue if hard(i)] in order, set(new timeline:slipped) == the old soft ones
def test_s2_orders_the_four_urgent_groups_top_then_score(world_client):
    # membership per key as above; today:overdue, today:today, today:tomorrow, timeline:overdue: ids, less the pulled and under ids (the arrangement's), == sorted by
    # ORDERS[definitions.URGENT_ORDER] over the rows as the old view() draws them (top_rank, due) with the score /api/tasks shipped;
    # firm_old_top first in both overdue groups; staged_pin first in today:tomorrow
def test_later_only_ready_and_top_equal_the_old_page(world_client):
    # later_only[lv] == ids(todayGroups(lv, true)) - ids(todayGroups(lv)); lists.ready == openOnes().filter(readyRow) ids; lists.top == topList() ids
def test_the_world_reaches_every_group(world_client):
    # every GROUPS key non-empty under "all"; puller in today:tomorrow before firm_needed with firm_needed in under; staged_done, staged_drop,
    # staged_merge in no group; waiting_child absent from every "ready" group
```
- [ ] **Step 2: Run** it. Expected: FAIL (`KeyError: 'lists'`).
- [ ] **Step 3: Write the other failing tests** (`tests/test_screen_lists.py`):
```python
def test_every_group_is_present_even_empty(conn, cfg):         # only undated rows: all 14 keys in GROUPS order, Today's five with ids == []
def test_s2_is_one_switch(world, monkeypatch):                  # URGENT_ORDER = "due": today:overdue in ORDERS["due"] order; "important": in ORDERS["important"]
def test_a_staged_date_orders_by_its_new_date(conn, cfg):       # two rows due D+5, D+6; a third undated staged to D+5 with a lower id: it is first in today:week
def test_a_staged_long_term_moves_its_row(conn, cfg):           # undated, tray "<id>:lt" longterm: in timeline:longterm, not timeline:backlog (S3)
def test_screen_lists_follow_the_tray_by_revision(conn, cfg):  # GET /api/lists rev == tray.rev; after a tray.write of "<id>:due" the next GET has rev+1 and the row in its new group
def test_the_lists_route_reads_only(conn, cfg):                 # conn.total_changes and tray.rev unchanged by GET /api/lists; a query_only connection serves screen_lists
def test_a_firm_overdue_task_waiting_on_someone_stays_on_the_screen(world):   # firm_tomorrow_waiting in today:tomorrow under "ready" too
def test_tasks_and_lists_answer_the_same(world_client):         # GET /api/tasks' lists == GET /api/lists
```
  Extend `test_every_surface_reads_annotated_rows`: `client.get("/api/lists").status_code == 200` and every score in `views.screen_lists(conn, cfg, today=D, keep_rows=True)["rows"]` is 77. Extend the forbidden-words test: `texts += [g["title"] for g in definitions.GROUPS]`.
- [ ] **Step 4: Implement** `GROUPS`, `RECENT_CAP`, `screen_lists`, `_arrange_today`, `_nest`, the two routes.
- [ ] **Step 5: Run** both files, `tests/test_stage4_derived.py`, `tests/test_review_fixes.py`, `tests/test_stage4_agent.py`, then the suite. Expected: PASS.
- [ ] **Step 6: Commit** (the parity test may be committed alone first, marked xfail, if the builder prefers; otherwise one commit) with a message like: "Move Today's and Timeline's groups into Python as definitions.GROUPS and views.screen_lists over the tray as applied, served as lists by GET /api/tasks and a read-only GET /api/lists, proven against the page's grouping frozen at db5dfbc with S1 and S2 the only differences and S2 behind the one switch definitions.URGENT_ORDER".

### Task 5: The named views

**Files:**
- Modify: `factotum/views.py` (`VIEW_CAP`, `NAMES`, `VIEWS`, `Resolved`, `resolve`, `run`, `still`), `tests/test_stage4_derived.py` (`test_every_surface_reads_annotated_rows`)
- Create: `tests/test_views.py`

**Interfaces:**
- Consumes: Tasks 1, 3, 4; `search.run` and `search.closeness` (`search.py:107-125`, `:356`), `spoken.person` (`spoken.py:324-338`), `review_queue.items` and `order_key` (`review_queue.py:82-96`, `:192-220`), `tray.rev`.
- Produces:
```python
VIEW_CAP = 500
NAMES = ("most_important", "ready", "overdue", "due", "project", "fits", "waiting", "owed", "top", "slipped", "later", "freed", "added", "all_open", "search", "review")
VIEWS: dict[str, dict]    # name → {"shape": "pick" | "list", "needs": tuple of param names, "order": ORDERS key or "urgent" or own, "leave_out": tuple}
class Resolved(NamedTuple): name: str; params: dict; said: dict; candidates: list | None; problem: str | None
PROBLEMS = ("unknown_view", "no_window", "no_project", "which_project", "no_person", "which_person", "no_minutes", "no_words")
def resolve(conn, cfg, name: str, words: dict) -> Resolved          # words: window, project, person, minutes, q (all strings or ints); never ids
def run(conn, cfg, name: str, params: dict, *, today: date | None = None, within_ids: list[int] | None = None,
        entries=None, keep_rows: bool = False) -> dict
  # ViewResult = {"view", "params", "said", "today": iso, "tray_rev", "keys": ["t:<id>"…] (≤ VIEW_CAP; the review view: its own keys),
  #   "parts": [{"part": "overdue" | "main", "keys": [...]}], "reasons": {key: definitions.reason(...)},
  #   "left_out": {"later"|"waits_person"|"waits_task"|"slipped"|"unsized"|"staged": [ids]} (only the non-empty), "total", "cut",
  #   "next_size": {"size", "count"} | None, and with keep_rows "rows": {id: row}, "names": {id: name} (every id a reason or a left-out row names)}
def still(conn, cfg, ids: list[int], *, since: str | None = None) -> dict[int, dict]
  # {id: {"status", "name", "merged_into": id | None, "changed": [fields changed by batches applied after `since`, not undone]}}
```
- Rules: `params` are JSON-safe (a window as `{"key", "start", "end", "starts_today"}`). `resolve`: an unknown name → `unknown_view`; a window through `dates.resolve_window` (none → `no_window`); minutes as digits or the closed words one to twenty, thirty, forty, forty-five, fifty, sixty, ninety, "an hour" 60, "half an hour" 30, "two hours" 120, in 1..480 (else `no_minutes`); a project: normalise (lower case, `-` `/` `.` to spaces) and compare whole with each configured name and each `heard_as` alias → taken, `said = {"project": name, "loose": False}`; else a project is a candidate when every heard word has `search.closeness ≥ 0.8` with a word of its name or of one alias; one candidate → taken, `loose: True`; two or more → `which_project` with the first two in config order; none → `no_project`; a person the same way over `spoken.person` of the open rows' `counterpart` and `waiting_on` (an address-only value is never a candidate); `search` needs `q` (`no_words`). `run` reads the open rows once, annotates, lays the tray over and re-scores as `screen_lists` does; `left_out.staged` = rows open in the database that the overlay closes; `top_pos` from the Top list's order. Definitions per view (design §5.8 table, N3 §2.4a):

| View | Keys | Order | Left out and counted | Shape |
|---|---|---|---|---|
| `most_important` (project opt.) | open, offered | `important` | later, waits_person, waits_task | pick |
| `ready` (project opt.) | as above | `important` | as above | list |
| `overdue` | `due_class` overdue, offered | `"urgent"` (ORDERS[URGENT_ORDER] at call time) | later, waits_*; `slipped` = every slipped open row not Later | pick |
| `due` (window) | part `overdue` (only when `starts_today`): overdue, offered, `important`; part `main`: due date within the window, offered, not overdue or slipped, `due` | as said | later, waits_* (of rows in the window or overdue); `slipped` when `starts_today` | list |
| `project` (project) | open, offered, that project | `important` | later, waits_* | pick |
| `fits` (minutes, project opt.) | open, offered, `fits` True | `important` | later, waits_* (of fitting rows); `unsized` (offered, `fits` None); `next_size` only when nothing fits: the first configured size after the largest of `sizes_for`, with the count of its offered open rows (None when 0 or no such size) | pick |
| `waiting` (person opt.) | `waits_person` rows not Later | `waiting` | later | list |
| `owed` (person opt.) | `counterpart` set, offered | `important` | later, waits_task | list |
| `top` | `top_rank` set, not Later | `top` | later | list |
| `slipped` | `due_class` slipped, not Later | `slipped` | later | list |
| `later` | `is_later` | `later` | nothing | list |
| `freed` | `rel.freed_at` within the last 7 days, no open task waited on, not Later | freed newest first | later | list |
| `added` (window opt., default today) | `created_at`'s date within the window | `added` | nothing | list |
| `all_open` (project opt.) | every open row | `important` | nothing | list |
| `search` (q) | `search.run(conn, cfg, today, q=q, mode="fuzzy", status=["open"], limit=VIEW_CAP)` | its own | nothing | list |
| `review` | every key of `review_queue.items`' tasks and cards, sorted by `order_key` | `order_key` | nothing | (Review's own words) |

  `within_ids` keeps only those ids (stage 3's `quick`; here only its plumbing). `total` = all keys before the cap, `cut` = `total - len(keys)`.

- [ ] **Step 1: Write the failing tests** (`tests/test_views.py`, on `build_world` and small inline databases; names from the fixture config):
```python
def test_resolve_projects(conn, cfg):
    assert views.resolve(conn, cfg, "project", {"project": "dice lab"}).params["project"] == "DiCE Lab"       # exact, case-insensitive
    r = views.resolve(conn, cfg, "project", {"project": "caltran"}); assert (r.params["project"], r.said["loose"]) == ("Caltrans", True)
    r = views.resolve(conn, cfg, "project", {"project": "bda"}); assert (r.problem, r.candidates) == ("which_project", ["BDA M.S.", "BDA 696"])
    assert views.resolve(conn, cfg, "project", {"project": "quantum"}).problem == "no_project"
    c = copy.deepcopy(cfg); <DiCE Lab's heard_as = ["dyce"]>; assert views.resolve(conn, c, "project", {"project": "Dyce"}).said["loose"] is False
def test_resolve_minutes_windows_and_names(conn, cfg):        # "ten" → 10, "an hour" → 60, "half an hour" → 30; "0", "500", "lots" → no_minutes;
                                                               # "this week" → week; "whenever" → no_window; "nonsense" view → unknown_view; search without q → no_words
def test_resolve_people_never_by_address(conn, cfg):          # counterpart "dana@x.org" only → "dana" is no_person; "Dana Lee <d@x.org>" → loose "Dana Lee"
def test_most_important_is_top_then_score_and_counts_what_it_leaves_out(world):   # keys start t:<top_undated> (Top 1), t:<firm_old_top> (Top 2); later_today and staged_later in left_out.later; firm_tomorrow_waiting in waits_person; waiting_child in waits_task
def test_overdue_is_firm_and_counts_slipped(conn, cfg):        # only soft past rows: keys == [], total 0, left_out["slipped"] == those ids
def test_a_firm_overdue_task_waiting_on_someone_is_counted_not_offered(conn, cfg):   # firm D-2 with waiting_on → not in keys, in left_out["waits_person"]
def test_due_this_week_says_overdue_first(world):              # parts == [overdue keys in URGENT_ORDER, main keys by due]; slipped counted; next_week window: no overdue part, no slipped
def test_fits_ten_minutes_is_xs_and_counts_the_unsized(conn, cfg):   # XS due tomorrow fits; S does not; no-effort rows in unsized; L never in unsized
def test_fits_with_no_sizes_anywhere(conn, cfg):               # every row effort None: keys [], left_out["unsized"] all, next_size None
def test_fits_counts_the_next_size_when_nothing_fits(conn, cfg):  # only S rows, 10 minutes: keys [], next_size == {"size": "S", "count": n}
def test_views_read_the_tray_as_applied(world):                # firm_yesterday staged to D+4 (tray write): out of overdue, into due this week;
                                                               # staged_done in left_out["staged"]; staged_later in left_out["later"]; a tray create is in no view
def test_a_view_keeps_at_most_500_keys_and_counts_the_cut(conn, cfg):   # 600 open rows: len(keys) == 500, total == 600, cut == 100
def test_the_review_view_is_reviews_own_order(conn, cfg):      # keys == [e["key"] for e in sorted(items["tasks"] + items["cards"], key=order_key)]
def test_still_reports_closed_merged_and_changed(conn, cfg):   # done → status "done"; merged → merged_into; a later set of due → changed ["due"]; an undone batch: nothing
def test_views_never_write(world):                             # every name of NAMES on a query_only connection; total_changes unchanged
def test_s2_switch_moves_the_overdue_view_too(world, monkeypatch):   # URGENT_ORDER "due" → overdue keys in ORDERS["due"] order
def test_the_owners_day_is_the_default(world, monkeypatch):    # run(...) without today uses definitions.today (monkeypatched local_now)
```
  Extend `test_every_surface_reads_annotated_rows`: every score in `views.run(conn, cfg, "all_open", {}, today=D, keep_rows=True)["rows"]` is 77.
- [ ] **Step 2: Run.** Expected: FAIL (`module 'factotum.views' has no attribute 'resolve'`).
- [ ] **Step 3: Implement.** **Step 4: Run** the file, `tests/test_stage4_derived.py`, the suite. Expected: PASS.
- [ ] **Step 5: Commit** with a message like: "Add the named views (most important, ready, overdue, due in a window, a project, what fits in N minutes, waiting, owed, top, slipped, later, freed, added, all open, search, and Review's as a name over its own queue) with their resolution from words, their left-out counts and a reader of a stored list, all read only over the tray as applied".

### Task 6: What is said for a task and a list, and the `view` command

**Files:**
- Modify: `factotum/spoken.py` (append the keys to `TEMPLATES`; new functions after `entry`), `factotum/__main__.py` (`view`, before `init_db` beside `aloud-report`)
- Create: `tests/test_spoken_views.py`, `tests/test_view_cli.py`

**Interfaces:**
- Consumes: Task 5's `run` (with `keep_rows`), `resolve`, `VIEWS`; Task 1's `reason`, `effort_minutes`; `spoken.short`, `person`, `count_words`, `_cap`; `dates.say_day`, `ordinal_words`; `__main__._open_reading`, `_not_migrated`.
- Produces:
```python
MAX_LIST_SAY = 60
LIST_NAMES = 3
def task_line(row: dict, reason: dict, today: date, names: dict, *, extra: str | None = None) -> str   # extra: "size" | "waits" | "owed" | "later"
def why_words(row: dict, reason: dict, today: date, names: dict) -> str     # the one "why" sentence, or ""
def left_out_words(result: dict, rows: dict, today: date) -> str
def window_words(window: dict, today: date) -> str
def size_words(size: str) -> str
def view_words(result: dict, rows: dict, today: date, names: dict, *, start: int = 0, shape: str | None = None) -> dict
    # {"say", "keys_said", "next_start", "from_others": ["names"] when a task name was said, else []}; raises ValueError for the review view
```
- **The templates.** Copy N3 §2.7a (`docs/superpowers/research/2026-11-22-assistant/design/03-views-and-words.md:227-246`) as it stands into `TEMPLATES` (`v_line`, `v_f_*`, `v_w_*`, `v_more*`, `v_h_*`, `v_l_*`, `v_minutes`, `v_hour`, `v_win_*`, `v_sz_XS` … `v_sz_L`), and add (the builder words in design §10, fixed here):

| Key | Words |
|---|---|
| `v_h_then_bare` | `Then {n} due {window}.` |
| `v_h_waiting_1` / `v_h_waiting_who_1` | `One waits on someone.` / `One waits on {person}.` |
| `v_h_slipped_1` / `v_h_open_1` / `v_h_search_1` | `One soft date has passed.` / `One open task.` / `One matches “{words}”.` |
| `v_l_task_1` / `v_l_slipped_1` / `v_l_unsized_1` / `v_l_next_size_1` | `One more waits on another task.` / `And one soft date has passed.` / `One has no size yet.` / `One sized {size} would take longer.` |
| `v_none_most_important` / `v_none_ready` / `v_none_overdue` / `v_none_due` / `v_none_project` / `v_none_fits` | `Nothing open is ready to work on.` / `Nothing is ready now.` / `Nothing firm is overdue.` / `Nothing is due {window}.` / `Nothing open for {project}.` / `Nothing sized for {minutes} is open.` |
| `v_none_waiting` / `v_none_owed` / `v_none_top` / `v_none_slipped` / `v_none_later` | `No one is listed as waiting.` / `Nobody is waiting on you.` / `Nothing is pinned.` / `No soft dates have passed.` / `Nothing is set for later.` |
| `v_none_freed` / `v_none_added` / `v_none_all_open` / `v_none_search` | `Nothing was freed this week.` / `Nothing was added {window}.` / `No open tasks.` / `Nothing open matches “{words}”.` |

- **How the words are put together** (the tests below fix the joins):
  - Counts in words (`count_words`), a sentence's first letter capitalised (`_cap`); names as `short(name, names=names)`, said as written; days as `dates.say_day(value, today)`; minutes as `v_minutes` with the number in words, 60 as `v_hour`; sizes through `v_sz_*`, else as written; a person through `spoken.person` ("someone" when empty).
  - A pick: [`v_h_project_loose` when `said.loose`] `task_line(first)` [`v_more_after_1` / `_n` with `total - 1` when ≥ 1] [left-out]. With `start > 0` (after "more"): no head, the next `LIST_NAMES` names as one sentence, then `v_more` for what is left.
  - A list: the view's head, then up to `LIST_NAMES` names in all (an overdue part takes its names inside `v_h_overdue`, the main part after `v_h_then`, or `v_h_then_bare` with no names left), then `v_more` with what was not named, then left-out. Names of a days view (`due`, `slipped`, `added`, `freed`) carry `, {day}`; three names are "A, B, and C", two "A, and B"; with days "A, Monday; B, Tuesday; and C, Friday".
  - Left-out: `slipped`, `unsized` and `next_size` clauses are always said when non-zero (D8's second clause; D19); of later, waits_person, waits_task each non-zero one is said when at most two are, else one `v_l_many` with their sum. `staged` is never said.
  - Nothing found: `v_none_<view>` then the left-out clauses.
  - At most `MAX_LIST_SAY` words: drop names from the end (the `v_more` count grows), then the set-aside clauses; the head and the first name always stay.
- **The command** (`__main__`, read only, as `_aloud_report`: `C.load()`, `C.db_path()`; no file → one stderr line, exit 2; `_not_migrated` → one line, exit 1; the effective config from the copy's Settings through `get_settings`):
  `python -m factotum view NAME [--window W] [--project P] [--person P] [--minutes N] [--q WORDS] [--say] [--json]` → `resolve` (a problem: `view: <problem>` and the candidates, exit 1), `run(keep_rows=True)`; prints `"<view> · <len(keys)> of <total>"`, then one line per key `"{i}. Task-{id} {name}"` (at most 50), then `"left out: later 2, waits_person 1"` when any; `--say` prints `view_words(...)["say"]` instead; `--json` prints the ViewResult without `rows` and `names`.
  `python -m factotum view sizes` → one line per configured size and one for none: `f"{size:<5} {count:>4}  " + ", ".join(f"{source} {n}")` over open tasks, sources by count.

- [ ] **Step 1: Write the failing tests** (`tests/test_spoken_views.py`, `D = date(2026, 11, 22)`):
```python
def test_task_line():
    assert spoken.task_line({"id": 7, "name": "Send the lab report", "due": "2026-11-27", "hard": 1},
        {"fact": "due", "fact_day": "2026-11-27", "why": "top", "why_n": 1}, D, {}) == "Send the lab report, due Friday, firm. It's first on your Top list."
    assert spoken.task_line({"id": 8, "name": "Renew the parking permit", "due": "2026-11-19", "hard": 1},
        {"fact": "overdue", "fact_day": "2026-11-19", "why": None}, D, {}) == "Renew the parking permit, was due three days ago, firm."
    assert spoken.task_line({"id": 9, "name": "Call the plumber", "due": "2026-11-21", "hard": 0},
        {"fact": "slipped", "fact_day": "2026-11-21", "why": None}, D, {}) == "Call the plumber, its soft date was yesterday."
    assert spoken.task_line({"id": 10, "name": "Order lab gloves", "mentions": 3}, {"fact": "no_date", "why": "mentions", "why_n": 3}, D, {}) \
        == "Order lab gloves, no date. It came up three times."
    assert spoken.task_line({"id": 11, "name": "Reply to the room booking", "due": "2026-11-23", "effort": "XS"},
        {"fact": "due", "fact_day": "2026-11-23", "why": "quick"}, D, {}, extra="size") == "Reply to the room booking, due tomorrow, sized extra small. It's small and due soon."
def test_why_words():                                          # frees 1 with names {12: "Book the room"} → "Book the room waits on it."; frees 3 → "Three tasks wait on it.";
                                                               # needed why_ref 12, why_day "2026-11-24" → "Book the room needs it by Tuesday."; weight on project "DiCE Lab" → "DiCE Lab counts for more."
def test_a_pick_says_the_first_line_the_count_after_it_and_what_was_left_out():
    # result: most_important, keys 3, total 3, left_out later [a], waits_person [b] (b's waiting_on "Dana Lee")
    # say == "Send the lab report, due Friday, firm. It's first on your Top list. Two more after it. One more set for later. One more waits on Dana Lee."
    # keys_said == ["t:7"], next_start == 1; a total of 1: no "more after it" sentence
def test_due_this_week_names_three_and_counts_the_rest():
    # overdue part 2 (Renew the parking permit, Pay the deposit), main 7 (first: Send the consent form, due Thursday), waits_person 2
    # say == "Two overdue: Renew the parking permit, and Pay the deposit. Then seven due in the next seven days: Send the consent form, Thursday. And six more. Two more wait on someone."
def test_nothing_found_says_its_sentence_and_the_counts():     # overdue, slipped 2 → "Nothing firm is overdue. And two soft dates have passed."
                                                               # fits 10, unsized 3, next_size S 2 → "Nothing sized for ten minutes is open. Three have no size yet. Two sized small would take longer."
def test_three_set_aside_kinds_are_one_clause():               # later 2, waits_person 1, waits_task 1 → ends "Four more are set aside or waiting."
def test_a_loose_project_is_said_first():                      # → "I took that as Caltrans. Three open. Draft the simulator plan, due Friday. Two more after it."
def test_more_after_a_pick_reads_the_next_three():             # start=1 of 7 → "Pay the deposit, Order gloves, and Call Sam. And three more."; next_start == 4
def test_a_list_stays_under_sixty_words():                     # three 8-word names with long days and four clauses: ≤ 60 words, the first name kept, the v_more count right
def test_every_view_word_passes_the_spoken_checks(conn, cfg):  # over build_world with test_spoken.DIRTY as task names: for every name in NAMES but review and both shapes,
                                                               # not FORBID.search(say); review_mcp.speakable(say) == say; from_others == ["names"] when a name was said
def test_window_and_size_words():                              # week → "in the next seven days"; days_n 10 → "in the next ten days"; by_day FRI → "by Friday";
                                                               # next_week → "from the thirtieth to December sixth"; month → "by the end of the month"; "XS" → "extra small"; "XL" → "XL"
def test_the_review_view_has_no_list_words(): ...              # view_words on a review result raises ValueError
```
  (`tests/test_view_cli.py`, a file database made by `init_db` then closed):
```python
def test_view_reads_only_and_never_migrates(tmp_path, monkeypatch, capsys):   # bytes of the file unchanged, no -wal / -shm left; an old schema → exit 1 with one line; no file → exit 2
def test_view_lists_and_says(tmp_path, monkeypatch, capsys):   # "view overdue" prints "overdue · 1 of 1" and "1. Task-3 …"; "--say" prints the sentence; "--json" parses and has no "rows"
def test_view_refuses_what_it_cannot_resolve(...):            # "view project --project quantum" → exit 1, "view: no_project"
def test_view_sizes(...):                                     # XS 1 (Plaud 1), none 2 (Manual 2) printed in the format above
```
- [ ] **Step 2: Run** both files. Expected: FAIL (`no attribute 'task_line'`; `invalid choice: 'view'`).
- [ ] **Step 3: Implement.** **Step 4: Run** both files, `tests/test_spoken.py`, `tests/test_stage4_agent.py` (the forbidden-words test reads the new keys), the suite. Expected: PASS.
- [ ] **Step 5: Commit** with a message like: "Add the words for a task and a list (the task line, the why sentence, the left-out clauses, windows and sizes, a pick and a list under sixty words with at most three names) as fixed templates in spoken.TEMPLATES, and a read-only python -m factotum view NAME command with --say and --json and view sizes that never migrates".

### Task 7: The page draws Today and Timeline from Python's lists

**Files:**
- Modify: `factotum/web/app.js` (`todayGroups` :2212-2223, `timelineGroups` :2240-2256, `todayEmptyHtml` :2232-2239, `linkBarHtml` :1621-1628, `trayAnswer` :776-794; remove `nestWaiting` and `arrangeToday` :1630-1671, `readyRow` :1562, `dueDays` :2203, `RECENT_CAP` :2240), `tests/test_tray_page.py` (one stub line in `_tray_script`: `const listsAsk = () => {};`)
- Create: `tests/test_screen_page.py`

**Interfaces:**
- Consumes: `data.lists` (Task 4's `screen_lists` shape) from `GET /api/tasks`; `GET /api/lists`.
- Produces (page):
```js
const LISTS_NONE = { rev: -1, today: { all: [], ready: [], later_only: { all: [], ready: [] } }, timeline: { all: [], ready: [] }, top: [], ready: [] };
const openNow = id => { const t = byId(id); return !!t && view(t).status === 'open'; };      // the page's own overlay: a staged close leaves at once
let listsReq = null;                    // the one GET /api/lists in flight; a call while it runs asks once more after it
function listsAsk()                     // GET /api/lists; an answer whose rev is below data.lists.rev is dropped; else data.lists = it and the
                                        // lists are redrawn through afterPress('lists', …) unless typingNow() (then the next render draws them)
function listsGroups(part, lv)          // part 'today' | 'timeline', lv 'all' | 'ready' → [{key, title, cls, rows, tag}] from (data.lists || LISTS_NONE):
                                        // ids → view(byId(id)), ids the page does not hold and rows openNow refuses skipped, ids in `under` drawn as under(x),
                                        // `tag` for timeline:recent as today (:2255)
function todayGroups(lv)                // { groups: listsGroups('today', (lv || effectiveLinkView()) === 'ready' ? 'ready' : 'all') }; the `withLater` argument is gone
function timelineGroups()               // listsGroups('timeline', effectiveLinkView() === 'ready' ? 'ready' : 'all')
```
- `todayEmptyHtml`'s Later count is `data.lists.today.later_only[<filter>]` filtered by `openNow`; `linkBarHtml`'s Ready count is `data.lists.ready` filtered by `openNow`. `trayAnswer` calls `listsAsk()` when the answer's `rev` differs from the one it replaced (after `trayCache()`, before the redraw). `renderToday`, `renderTimeline`, `groupsOf`, `findRow`, `jumpTo`, `group`, the Top rail and the tab count (:1912) are unchanged.

- [ ] **Step 1: Write the failing tests** (`tests/test_screen_page.py`: `listsGroups`, `todayGroups`, `timelineGroups`, `todayEmptyHtml`, `linkBarHtml`, `listsAsk`, `openNow`, `LISTS_NONE`, `under` cut out of `app.js` with `tests/test_tray_page.py::_fn`'s rule; stubs for `data`, `view`, `byId`, `api`, `afterPress`, `typingNow`, `render`, `effectiveLinkView`, `hasLinks`, `linkedGroups`, `esc`):
```python
def test_groups_come_from_the_servers_lists_in_its_order(): ...           # ids [5, 3, 9] → rows 5, 3, 9; an id not in data.tasks skipped; under ids drawn with under: true
def test_a_row_closed_in_the_tray_leaves_at_once(): ...                   # view() answers status 'done' for 3: rows 5, 9
def test_a_staged_date_moves_its_row_one_answer_later(): ...              # S3: a staged due on 9 (view() shows the new chip) leaves it in today:week;
                                                                          # after listsAsk resolves with rev+1 and 9 in today:tomorrow, the redraw shows it there
def test_an_older_lists_answer_is_dropped(): ...                          # data.lists.rev 7; an answer with rev 6 changes nothing and draws nothing
def test_no_rows_draws_the_empty_sentence_with_the_later_count(): ...     # every Today group empty, later_only.all [4, 6] → "except 2 tasks you set for later"
def test_lists_are_asked_after_each_tray_acknowledgement(): ...           # trayAnswer with a new rev calls listsAsk once; the same rev: not at all
def test_the_page_groups_nothing_itself():
    assert all(s not in JS for s in ("function arrangeToday(", "function nestWaiting(", "const readyRow", "const dueDays", "dueDays(x) < 0"))
```
- [ ] **Step 2: Run** it. Expected: FAIL (`listsGroups` not found).
- [ ] **Step 3: Implement**; add the stub line to `tests/test_tray_page.py`.
- [ ] **Step 4: Run** the file, `tests/test_tray_page.py`, `tests/test_review_page.py`, `tests/test_aloud_page.py`, `tests/test_search_edit_page.py`, `tests/test_merge_links_page.py`, the suite; `node --check factotum/web/app.js`. Expected: PASS.
- [ ] **Step 5: The browser check** (free): a fresh copy (Global Constraints), the dev server on 8751, a browser at 1280×900 and at 390×844 (touch, mobile), light and dark: Today, Timeline, Today under Ready now and under Linked, the empty Today on a copy where every task is set for Later (a scratch `UPDATE` on that copy only), a task opened on Today, `j` / `k` across a nested row, a Top tile's jump (`jumpTo`) into a folded group, the browser console free of errors. Then S3 by hand: `push <id> <day>` in the command box on a Today row; with `/api/lists` held 2 s by the browser tool's route, a screenshot at once (the chip changed, the row in its old group) and one after (moved). Name each screenshot for what it shows in the report; kill the server by its PID.
- [ ] **Step 6: Commit** with a message like: "Draw Today and Timeline from the server's lists, asked again after each tray acknowledgement and dropped when older than the ones held, with rows the page's own overlay closes leaving at once and a staged date regrouping one answer later, and remove the page's own grouping (arrangeToday, nestWaiting, readyRow, dueDays), which now lives only in the frozen copy under tests/js".

### Task 8: The brief (S4) and the summary on the definitions

**Files:**
- Modify: `factotum/brief.py` (`build`, :58-75 and the three sections at :111-113), `factotum/summary.py` (`focus`, :48-64), `tests/test_stage4_agent.py:462` (the brief's two lines join its list)
- Create: `tests/test_brief_summary.py`

**Interfaces:**
- Consumes: `definitions.due_class`, `is_later` (Task 1).
- Produces: `brief.LATER_LINE = "{n} more set for later."`, `brief.LATER_LINE_1 = "One more set for later."` (n in words, capitalised). `build`: Overdue, Due today and Due tomorrow take the rows of `due_class` overdue / today / tomorrow that are not `is_later`, ordered as today (`by_score`, :61); each of the three sections that left out a Later row ends with that line as a row with no meta, and a section with only the line is printed (not its `empty` sentence); the subject's counts follow (they count what is listed). "Hard deadlines this week", Top and Waiting on are unchanged. `summary.focus` returns exactly what it returns today, computed through `due_class` and `is_later`; `summary.FP` unchanged.

- [ ] **Step 1: Write the failing tests:**
```python
def test_the_brief_leaves_later_out_of_the_urgent_groups_and_counts_them(conn, cfg):   # TODAY of tests/test_core.py
    # firm overdue (Later), firm overdue; due today (Later), due today; due tomorrow (Later) only; firm D+3 (Later)
    # text: under "Overdue · hard deadlines" one task row then "One more set for later."; same under "Due today";
    # "Due tomorrow" printed with only "One more set for later."; subject ends "· 1 due today · 1 overdue"; the Later firm D+3 still under "Hard deadlines this week"
def test_the_brief_with_nothing_set_for_later_is_unchanged(conn, cfg): ...     # the fixture of tests/test_core.py:623: no "set for later" anywhere
def test_summary_focus_agrees_with_the_definitions(conn, cfg):
    # over build_world's annotated open rows: focus == {id: "overdue"|"due today"|"due tomorrow"|"pinned to Top"} built from
    # due_class and is_later and top_rank in that order, and equals an inline copy of today's summary.focus run on the same rows
    assert summary.FP == ("status", "due", "hard", "waiting_on", "snoozed_until", "waits_on_open")
```
- [ ] **Step 2: Run.** Expected: FAIL (the Later rows are listed; no line).
- [ ] **Step 3: Implement.** **Step 4: Run** the file, `tests/test_core.py`, `tests/test_stage4_derived.py`, `tests/test_phase9.py` (the summary's), `tests/test_stage4_agent.py`, the suite. Expected: PASS.
- [ ] **Step 5: Commit** with a message like: "Make the morning brief leave tasks set for Later out of Overdue, Due today and Due tomorrow and say how many under each, and compute the Today summary's urgent rows through the same definitions with the same answer".

### Task 9: `tasks_query` scores before it cuts

**Files:**
- Modify: `factotum/mcp_server.py` (`tasks_query` and its `@tool` description and schema, :299-344)
- Create: `tests/test_tasks_query_views.py`

**Interfaces:**
- Consumes: `definitions.offered`, `fits`, `reason`; `dates.resolve_window`; `spoken.why_words` (Task 6); `relations.briefs` for the names a why needs.
- Produces: open rows are read without a row cap (closed rows: still `ORDER BY id DESC LIMIT 400`; `status: all` = every open row plus the 400 newest closed); scored through `relations.scored` as today; the sort key of :338 unchanged; then `limit` and the result budget. Each open row gains `why` (the why sentence, absent when none) and `left_out` (`offered`'s answer, absent when None). New arguments: `offered` (boolean: only offered rows), `window` (words; a window `resolve_window` cannot read is a `ToolError`: "Factotum could not read that window. Say today, tomorrow, this week, next week, by a day, or the next N days."), `fits_minutes` (integer 1 to 480: only rows that fit). `total` counts every match. The description names the three and says Later rows are kept and marked unless `offered` is true.

- [ ] **Step 1: Write the failing tests:**
```python
def test_tasks_query_scores_before_the_cut(conn, cfg, tmp_path):
    # task 1: firm D-3, top_rank 1, created long ago; tasks 2..451: undated, newer
    res = _call(ctx, "tasks_query", limit=5)
    assert res["tasks"][0]["id"] == 1 and res["total"] == 451
def test_tasks_query_marks_later_and_gives_why(conn, cfg, tmp_path):   # a Later row has left_out "later"; a waiting_on row "waits_person"; a Top row why "It's first on your Top list."
def test_tasks_query_offered_window_and_fits(conn, cfg, tmp_path):     # offered=True drops those rows; window "this week" keeps D..D+7; fits_minutes 10 keeps XS only;
                                                                        # window "whenever" → the tool answers the error sentence
def test_tasks_query_schema_names_the_new_arguments(): ...              # "offered", "window", "fits_minutes" in the input schema; readOnlyHint unchanged
```
- [ ] **Step 2: Run.** Expected: FAIL (`total` 451 is 400-limited; no `why`).
- [ ] **Step 3: Implement.** **Step 4: Run** the file, `tests/test_stage4_agent.py`, `tests/test_phase5.py`, `tests/test_phase8.py`, `tests/test_stage4_derived.py`, `tests/test_mcp_aloud.py`, the suite. Expected: PASS.
- [ ] **Step 5: Commit** with a message like: "Make tasks_query read every matching open task before it scores and cuts, mark each row with why it ranks and why a view would leave it out, keep Later tasks marked by default, and take offered, a spoken window and minutes that a task must fit".

### Task 10: The documents

**Files:** Modify `SPEC.md`, `docs/SETUP.md`, `CLAUDE.md`.

- [ ] **Step 1: SPEC.md:** §5 (after the scoring table) "The definitions" — overdue and slipped, offered and the three left-out reasons, the windows, the effort minutes and fits, the reason codes, the orders, the S2 switch; §6 "Commands" — `view` and `view sizes` (read only, never migrate); §7 the brief's urgent groups without Later and its count line (S4); §9 Today and Timeline — groups from `screen_lists`, "Soft dates passed", the round trip after a staged change (S3), `GET /api/lists`; §9 "Configuration" the owner's day (S5); §15 `tasks_query`'s new arguments and fields.
- [ ] **Step 2: docs/SETUP.md:** a new §24 "The assistant's definitions (stage 0)": `taxonomy.effort_minutes` and what null means, `heard_as`, `python -m factotum view sizes` to see how many open tasks carry a size before trying "I've got ten minutes", `view NAME --say` to hear in text what an ask would say; §18 names `view` among the commands that read only.
- [ ] **Step 3: CLAUDE.md:** the phase paragraph gains one sentence for stage 0 of the assistant (2026-11-22, design `docs/superpowers/specs/2026-11-22-assistant-design.md`, plan this file); Where-things-live rows: the definitions (`factotum/definitions.py`: `today`, `due_class`, `offered`, `ready_now`, `effort_minutes`, `sizes_for`, `fits`, `reason`, `ORDERS`, `URGENT_ORDER`, `GROUPS`), the windows (`dates.resolve_window`), the views (`factotum/views.py`: `overlay`, `as_applied`, `screen_lists`, `resolve`, `run`, `still`), the words (`spoken.task_line`, `view_words`, the `v_…` keys), the page's lists (`app.js` `listsGroups`, `listsAsk`, `openNow`), the parity tests and the frozen copy; Commands: `view NAME …`, `view sizes`; Conventions, each dated 2026-11-22: "Overdue is a firm date that has passed; a soft one is slipped" (`definitions.due_class`); "One owner's day: `definitions.today(cfg)`; `review_queue.today` forwards; never `date.today()` where the owner's day is meant (the runner's per-day key excepted)"; "Today's and Timeline's groups are Python's (`definitions.GROUPS`, `views.screen_lists`); the page draws them and groups nothing; the old grouping lives only in `tests/js/screen_db5dfbc.js`, frozen"; "`views.overlay` is the twin of the page's `view()` and `overlayRel`: change both together (`tests/test_as_applied_parity.py`)"; "S2 is one switch, `definitions.URGENT_ORDER`, and the `overdue` view follows it"; "The page asks `GET /api/lists` after each tray acknowledgement and drops an answer older than the lists it holds; a staged close leaves at once, a staged move regroups one answer later"; "`taxonomy.effort_minutes` is file-only in the three YAML files; a size whose minutes are null never fits; a task with no size is counted, never offered"; "`tasks_query` reads every matching open task before it scores and cuts"; and the existing line "Every subcommand but `effective`, `links-check` and `aloud-report` runs `init_db`" names `view` too.
- [ ] **Step 4: Run** the suite. **Step 5: Commit** with a message like: "Bring SPEC, SETUP and CLAUDE.md up to date with stage 0 of the assistant: the definitions, the views, the words, the screen's lists, the owner's day, the brief's Later count, tasks_query's new arguments, the view command and the conventions that keep them one".

### Task 11: THE LOOK (for the lead before the deploy and for the owner at it; nothing committed)

All output goes to `SCRATCH=/tmp/claude-1000/-home-robert-factotum/9a480db7-2549-4c53-9cbb-0e57afb9e3a5/scratchpad/stage0-look`. Nothing of his data is committed or published.

- [ ] **Step 1: Two trees, two copies.** `BEFORE`: `git -C /home/robert/factotum/.worktrees/spoken-review archive db82127 | tar -x -C "$SCRATCH/before"` (the stage's base; no repository change). `AFTER`: the worktree at the stage's head. One fresh backup-API copy (Global Constraints) `"$SCRATCH/a.db"`, then `"$SCRATCH/b.db"` made from `a.db` by the backup API before either is served, so both builds read the same data. Both servers are started with `FACTOTUM_CONFIG=/home/robert/factotum/config/factotum.yaml` (the lead's amendment: the look must show his own projects and scores, so the server process reads his file through the environment variable, as every earlier stage's check did; the builder never opens, prints, copies or quotes that file, and nothing from it goes into `look.json` or `index.html` beyond the zone's name for S5). If a server refuses to start on it, stop and report; do not fall back to the fixture silently. One server at a time on 8751, `--no-scheduler`, started and killed by PID as the constraints say (`BEFORE` with `cwd` its tree and `/home/robert/factotum/.venv/bin/python`).
- [ ] **Step 2: Screenshots**, each at 1280×900 and 390×844 (touch, mobile), light, of both builds, named `<S>-<what>-<before|after>-<1280|390>.png`:
  - S1: Timeline, its Overdue and (after) Soft dates passed unfolded.
  - S2: Today's Overdue, Due today, Due tomorrow; Timeline's Overdue.
  - S3: on each build, `push <id> <day>` in the command box for a row of Today; BEFORE at once (moved); AFTER at once (chip changed, old group) with `/api/lists` held 2 s by the browser tool's route, and after the answer (moved). Nothing applied.
  - S4: `brief.build(conn, cfg, today)` run by a scratch script under each tree's code on its copy (`PYTHONPATH=<tree>`, the copy opened read only, `cfg` loaded by the product's own `config.load()` with the same `FACTOTUM_CONFIG`, never printed), its `html` written to `S4-brief-<before|after>.html` and screenshotted at both widths.
  - S5: both servers started again with `TZ=Pacific/Kiritimati` in their environment: Today's header date and `GET /api/tasks`' `today` for each, beside the owner's zone as `GET /api/tasks` or `factotum effective owner.timezone` reports it; screenshot of the header at both widths.
- [ ] **Step 3: The numbers, without task text.** A scratch script reads `GET /api/tasks` from each build (with the same `today`) and, for BEFORE, runs `tests/js/screen_db5dfbc.js` through `tests/screen_helpers.run_old` on BEFORE's answer to get the old groups; writes `$SCRATCH/look.json` and `$SCRATCH/index.html` holding, per change: S1 how many rows left Timeline's Overdue for Soft dates passed and how many stayed; S2 per urgent group how many rows changed place and whether its first row changed (ids only); S3 the measured time between the push's answer and the lists' answer; S4 how many Later tasks left each of the three brief groups and the subject line's two counts before and after; S5 the machine's zone, his configured zone and both builds' `today` with and without the `TZ` override; and `/api/tasks`' median time over five calls on each build (the extra `screen_lists`). `index.html` shows each before / after pair side by side under its S heading and its numbers. Also noted, unchanged by this stage: the Today tab's count (`app.js:1912`) still counts soft overdue and Later rows.
- [ ] **Step 4: How S2 is sent back** (in `index.html`, one paragraph for the lead): "Set `URGENT_ORDER = "due"` in `factotum/definitions.py`: the four urgent groups and the `overdue` view return to date order; the parity and S2 tests read the switch, so the suite stays green."
- [ ] **Step 5: Report** to the lead: the scratchpad paths, one line per S with its numbers, and anything that looked wrong. No commit. The lead looks at every pair, deploys if the stage has gone to plan, and sends `index.html`'s pairs and numbers to the owner at the deploy; S2 is the one he may send back (Step 4).

---

## What stage 1 needs from this stage

Nothing in code (design §9.2: stage 1 is deployed after stage 0 so each deploy changes one thing). What the later stages call, as built here:
- `definitions.today(cfg) -> date`; `due_class(t, today, cfg=None)`; `offered(t, today)`; `is_later`; `ready_now`; `fits(t, minutes, cfg)`; `sizes_for`; `reason(t, today, cfg, top_pos) -> {fact, fact_day, why, why_n, why_ref, why_day}`; `ORDERS`; `URGENT_ORDER`; `GROUPS`.
- `dates.resolve_window(text, today) -> Window | None`, `Window(key, start, end, starts_today)`.
- `views.resolve(conn, cfg, name, words) -> Resolved(name, params, said, candidates, problem)`; `views.run(conn, cfg, name, params, *, today=None, within_ids=None, entries=None, keep_rows=False) -> ViewResult`; `views.still(conn, cfg, ids, *, since=None)`; `views.as_applied(conn, rows, *, entries=None)`; `views.screen_lists(conn, cfg, *, today=None, entries=None, keep_rows=False)`; `views.NAMES`, `VIEWS`, `VIEW_CAP`. The `review` entry is a name over `review_queue.items` for stage 1's walk.
- `spoken.task_line(row, reason, today, names, *, extra=None)`, `why_words`, `view_words(result, rows, today, names, *, start=0, shape=None) -> {say, keys_said, next_start, from_others}`, `left_out_words`, `window_words`, `size_words`; stage 2 wraps them as `views.say_task` / `say_page` and picks a shape per utterance (§12.1 row 45).

## Planner's calls

1. **The owner's day reaches past the four surfaces S5 names** (`api.py:618`, `:685`, the chat routes `:1845`, `:1859`, `:1892`, `__main__.py:389`, `:461`), and the badge count's day becomes Review's (`app_push.py:318`). Left on the machine's clock: the runner's `unavailable_today` key (`api.py:1188`, `:1217`, `:1629`) and `db.py:313`. Trade: a few more lines touched; one "today" everywhere a person reads it.
2. **Every open row is re-scored after the tray is laid over** (N3 §2.4 re-scores only rows whose `rel` a staged link changed), so a staged date, effort or link reranks a view and the urgent groups. Trade: one meaning of "important" for screen and voice; the old page's staged rows kept their old score (the world keeps staged changes off score-ordered rows). **Amended for the screen by Ruling 16 (the whole-stage fix pass, 2026-11-22):** `views.screen_lists` still re-scores after the overlay, but a group ordered by score or by Top then score orders by the score and Top rank as stored until Apply, so a staged effort, person, project or Pin never moves a row inside its group; the views (`views.run`) keep this call as written.
3. **S3 is read as "a staged change that moves a row"**, not only a date: a staged Later, Long-term or link also regroups one answer later, and a staged date is placed by its new date. The old page placed a staged date by its stored date (it never re-sorted, `app.js:2214-2222`) and never moved a staged Long-term (`longterm_effective` is the server's, `:213`). These are not S1 or S2, so the parity world avoids them and `test_a_staged_date_orders_by_its_new_date` and `test_a_staged_long_term_moves_its_row` pin the new behaviour. The lead should name this in the look.
4. **The Top rail stays drawn from the page's own list** (`topList`, `:228`): a staged Pin shows in the rail at once, as today. `lists.top` exists for the parity test and the voice.
5. **`fits` is False for a size whose minutes are null** (L), not None as N3 §2.2 says: "N have no size yet" would be untrue of an L task.
6. **Singular forms, the `v_none_*` sentences and `v_h_then_bare` are worded here** (design §10 leaves wording to the builders; fixing it in the plan keeps the tests exact).
7. **Joins:** "A, and B" and "A, B, and C" (N3's trace), "A, Monday; B, Tuesday; and C, Friday" with days, so a day is never read as a name.
8. **Left-out clauses:** slipped, unsized and the next size are always said; of the three set-aside reasons, each is said when at most two are non-zero, else one `v_l_many`. Trade: D8's second clause is never merged away.
9. **The brief keeps its order by score** (`brief.py:61`); only membership and the count change (S4). "Hard deadlines this week" keeps Later rows (the design names only the urgent groups).
10. **The `overdue` view follows `URGENT_ORDER`**, so sending S2 back moves screen and voice together, as N3 §2.5 intends.
11. **"Soft dates passed"** is ordered due newest first and drawn plain (`cls: ""`, not red): a soft date is not a deadline.
12. **Every group is returned, empty or not, for both filters**; the page picks the filter it shows.
13. **`added` takes no `source`** (N3 had one; the design's table does not); its window defaults to today.
14. **The command takes `--person` and `--q`** beside the design's flags, so `waiting`, `owed` and `search` can be tried from a terminal.
15. **`still` takes `since`** (the moment a list was made), the only way "changed since" has a meaning without a walk.
16. **`GET /api/tasks` computes `screen_lists` separately** (a second annotate of the open rows): simpler than threading the decorated rows through; the look measures the cost.
17. **The old grouping is kept as a frozen file** (`tests/js/screen_db5dfbc.js`), checked against `git show db5dfbc` while git is there, so the parity proof outlives the page's change.
18. **The parity test is written first in Task 4** and may land as its own xfail commit; it compares with S2 switched off (exact order) and on (membership exact, order by the switch's key).

## Where the design and the code disagree

- **Machine's day:** the design lists `/api/tasks` (`api.py:548`), commands, the add line, Search and `tasks_query` (`mcp_server.py:102`). The code also uses it at `api.py:618`, `:685`, `:1845`, `:1859`, `:1892`, `__main__.py:389`, `:461`, `mcp_server.py:1832` and `app_push.py:318` (Review's badge count on the machine's day, against CLAUDE.md's "Review's day is `review_queue.today(cfg)`"). Planned: all switched (call 1).
- **Today's order:** N3 says rows come "in /api/tasks order (due, then id)"; it is the STORED due (`api.py:558`), so the old page draws a staged date in its old place. Planned: the as-applied date (call 3).
- **Timeline's "This week"** is days 1 to 7 (`app.js:2248`), so it holds tomorrow, while `due_class` `week` is 2 to 7. Planned: the group's members are tomorrow or week; nothing visible changes.
- **"Starting soon"** counts past reminders (`daysTo(...) <= 1`, `app.js:2221`) and can draw an overdue task twice (in Overdue and in Starting soon). Planned: kept exactly; the world pins it (`reminded_overdue`).
- **`longterm_effective`** is not laid over by the page (`app.js:213` copies the server's field). Planned: computed after the overlay (call 3).
- **`screen_lists`' answer** is `{today, timeline, top, rev}` in the design; N3 §2.5 adds `ready` and `later_only`; the code needs both filters (`app.js:2213`, `:2233-2235`). Planned: the shape in Task 4 (design §10 leaves it to the builders).
- **The `review` view:** design §9.1 builds it in stage 0; N3 §5 puts it in stage 1. Planned: stage 0, as the design says.
- **`fits` for a size without minutes:** N3 §2.2 says None. Planned: False (call 5).
- **`heard_as`** is a per-project key with default `[]`; "the three YAML files carry the same value" is met by `heard_as: []` on the first project of each, documented in the example.
- **Verified as the design cites them:** no test pins the page's grouping (a grep of `tests/` for `todayGroups`, `timelineGroups`, `arrangeToday`, `nestWaiting`, `readyRow`, the group keys and titles finds nothing); `tests/test_stage4_agent.py:462` is the forbidden-words test; `tests/test_stage4_derived.py:87` and `:93` are the scoring guards; `tests/test_core.py:623` is the brief's test; `mcp_server.py:326` is the 400-row cut and `:338` the sort; `brief.py:63-65` include Later rows; `summary.py:48-64` already leaves Later out and uses firm overdue, so its answer does not change.
- **Not in any S and left alone:** the Today tab's number (`app.js:1912`) counts soft overdue and Later rows; the look reports it for the owner to decide.
