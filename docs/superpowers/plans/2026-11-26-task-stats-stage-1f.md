# Task Stats, Stage 1f ("Follow-up questions on Review") Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The rows stage 1a makes in `followups` become items on the owner's daily Review: "About how much of your own time did it take?" for some finished tasks and "Why did it go?" for some dropped ones, answered on the page, by voice in Review aloud and through the Claude app's review tools; at most ten a sitting, back on later days until answered or "Not sure", gone after three weeks; counted in the number beside Review, on the app's icon and in the morning reminder.

**Architecture:** A third kind of Review item, key `f:<kind>:<task id>` (`f:took:412`, `f:dropped:388`), whose entry carries the closed task under `about` and has NO `task` key. `review_queue.items` gains a third list, `followups`, read from `followups.waiting` (the ten), placed in a new last tier of `review_queue.order_key`. An answer is a decision of Review's rule (`review_decide.plan`): one tray row under the item's own key that decides it, holding 1a's record op (`time_answer` or `followup_answer`, `how: review`), applied by `tray.apply`, which now passes `time_bounds`. The walk engine changes by two generic lines; Review's kind by its hooks. Review aloud and the review tools reach follow-ups through the spoken card, new `o_` templates and `match.SYNONYMS` entries; `turns.py` is not edited. The page draws a follow-up card; the aloud controller changes by one character class. No table, no column, no route, no Claude run is added.

**Tech Stack:** Python 3, SQLite (WAL), FastAPI, plain JS in `factotum/web/app.js`, pytest with pytest-xdist, node for the page tests.

**Spec:** `docs/superpowers/specs/2026-11-25-task-stats-design.md` (binding; for 1f: §4.8 whole, §4.5.1 and §4.5.2 for the answers, §17, §18, §19, §20 "Follow-up questions on Review" and class test 5, §21 T6, §22 the 1f row and its rehearsal, §23, §24 (b) 7 and 26, (c) 7, 12, 18, 24). Research: `docs/superpowers/research/2026-11-25-task-stats/followup-review-items.md` (round 1 §2 to §5 and §8 where round 2 did not replace them; round 2 R1, R2, R3.1, R4, R5). What 1a really built: the 1a plan's Planner's calls 1, 2, 5, 6, 7, 9, 10, 12 to 16 and 30, its task reports and the 1a ledger's parked lines. `CLAUDE.md`'s conventions, each naming its test. Where this plan and the spec differ, the difference is under "Found in the spec".

## Global Constraints

- Work only in a NEW worktree `.worktrees/stats1f` on the branch `task-stats-1f`, made from `main` AFTER stage 1a is merged and deployed (Task 0). The main checkout outside `.worktrees` is the LIVE system: never edit it, never run a command against its database, never start a server on port 8750. Every shell command starts with an explicit `cd` into the worktree.
- Never open, print or copy `.env` or `config/factotum.yaml`. Tests read `tests/fixtures/factotum.fixture.yaml`.
- Stage 1f builds exactly the row "1f Follow-up questions on Review" of spec §22 and nothing of 1s, 1v, 1b, 1t, 2 or 3: no Stats tab, no engine, no `tag` kind, no `kinds` wire field, no named-option rule in the matcher, no stats words by voice, no prompt line.
- **No recorded answer of Review moves.** `tests/golden/review_walk.json`, `tests/golden/review_said.json`, `tests/frozen/*`, `tests/js/*`, `tests/review_parity.py`, `tests/review_said.py`, `tests/test_review_walk_parity.py`, `tests/test_review_said.py`, `tests/test_golden_rerecording.py` and `tests/test_aloud_page.py` pass UNEDITED after every task. **No re-recording is planned and none is allowed**: neither recording's worlds can hold a follow-up (only the scheduler's job and the toast route write `followups`, and no recorded script runs either), and every new key is shipped only when an item carries it. If either recording test fails, that is a finding about the code, fixed in the code; it is never re-recorded to pass.
- **`turns.py` is not edited.** It hands any matched option to `review_mcp.decide`, which checks it against what the item offers. `match.py` gains table entries and ONE rule (Task 3), inert for every item that exists before 1f.
- **`walk.py` imports no Review module** and changes by exactly two lines (Task 1). Review's own changes go in `review_pass.py` (its kind's hooks and facade), `review_queue.py`, `review_decide.py` and `tray.py`.
- **Only the scheduler's job and the toast's route write `followups`** (`followups.make_rows`, `followups.toast_offer`, and from 1f `followups.seed`, called only by `make_rows`). No Review route, no review tool, no aloud turn and no `tray.apply` writes the table; "answered" and "waiting" are read, never stored; nothing is stamped when a question is shown.
- **The one function is `followups.waiting`.** Review's source, the number beside Review, the pass's "N left", the icon's badge and the morning reminder's number all count `followups.waiting(conn, cfg, today)` through `review_queue`; nothing counts follow-ups another way.
- Every key a Review answer may ship (`GET /api/review`'s `followups`, a label in `labels_shipped`, the tray summary's `answer` count) is shipped only when an item carries it. `REVIEW_LABELS` and `REVIEW_ORDER` are untouched; the two new labels are `lifecycle.MORE_LABELS` keys.
- The record ops stay closed to a connector, a skill and a chat turn (`mcp_server.STAGE_OPS`, the chat proposals, `apply_changes`); the Claude app reaches them only through Review's rule, as the owner's answer. `time_bounds` comes from the caller's config (`definitions.time_bounds(cfg)` in `tray.apply`), never from a page or a tool.
- No schema change: no table, no column, no `MIGRATIONS` entry, `PRAGMA user_version` stays 3; `__main__._not_migrated` stays `missing[:19]`. 1a's tables are never pruned.
- No new Settings key. `stats.time.ask` (1a's, on when absent, free) governs the "how long" kind on Review too. The file-only keys `review.followups.per_sitting` (10), `.keep_days` (21), `.delay_minutes` (10) are 1a's and already in the three YAML files.
- No Claude run is added; Review's follow-ups are free. Only the lead's paid check T6 (Task 6) spends, at most $0.10, inside the owner's $1.25 for all stages.
- The page: new code lives outside the voice controller, names nothing of it and reads no `aloud.`; the ONE controller edit is `aloudReadFront`'s `/^[tsg]:/` → `/^[tsgf]:/`, declared in the net (Task 4). Each new top-level function has its own `// ` comment line above it; never code after a `//` comment on a line; every task name and stranger's text through `esc`, never `md()`.
- Every fixed sentence the owner reads or hears is given verbatim in this plan and lives in a table a forbidden-words test reads (`spoken.TEMPLATES`, `review_mcp.SAID`, `review_pass.WORDS`, `review_decide.LABELS`, `aloud/guide.WORDS`, the page's `FOLLOW_WORD`). None says "blocked", "dependency", "worked", "logged", "spent", "weekend", "day off" or "working week".
- Privacy: no task text, name, address or host in a test fixture beyond made-up names ("Write the report", "Fix the bike"); nothing in this plan or a report quotes the owner's data.
- Tests: the plain test of each behaviour. Tests that try to break things only where named in a task (the matcher's collision sweep, the class-test-5 writer scan). A builder runs its own files and the named neighbours: `cd /home/robert/factotum/.worktrees/stats1f && /home/robert/factotum/.venv/bin/python -m pytest <files> -q -p no:cacheprovider`. The whole suite runs ONCE for the stage, by the lead (Task 6): `-n 8`, output kept in a file, one look before it (`ps -eo pid,args | grep -E "[p]ython3? .*/pytest .* -n 8"`). Never a `#` comment inside a continued line.
- Documents and any text holding backticks or `$( )` are written with Write or Edit, never an unquoted heredoc.
- Commit messages: one long plain sentence, a blank line, then exactly `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>` (CLAUDE.md's line). Never push.
- Lean regime: one builder per task; one review per task at most, at the level the task names; ONE whole-stage reviewer and ONE fix pass (Task 6). The ledger is `.superpowers/sdd/2026-11-26-task-stats-1f/progress.md` (not in git).

## Review Focus

Inputs and failures the spec implies and no task's tests would otherwise meet, most likely first. Each is pinned in the task that owns the code.

1. **The ten move under a live sitting.** A row made today, or the eleventh waiting row, must never enter the ten and push a question out mid-sitting (the pass would show it "settled"); an answered and APPLIED question lets the next row in, at the END of the live pass. Tests in Task 1 (`test_the_ten_are_stable_inside_a_day`, `test_the_row_after_an_applied_answer_arrives_at_the_end`).
2. **Every count agrees.** The number beside Review off Review, the pass's "N left", `GET /api/review/count`, the icon's badge and the nudge's number each add the same waiting follow-ups and each takes off a STAGED answer exactly as a staged card is taken off; a staged answer whose question left the ten (switch off) is not subtracted twice. Tests in Task 1 (`test_every_count_adds_the_waiting_followups_and_drops_a_staged_answer`, `test_the_nudge_is_sent_with_only_followups_waiting`).
3. **A staged answer whose time answer cannot be written.** 1a's `tray.apply` skipped a staged `time_answer` for want of bounds; after 1f it must write with the bounds of the config in force, store them on the row, and an `unsure` writes no bounds. Tests in Task 2 (`test_apply_writes_the_answer_with_the_configs_bounds`, `test_an_unsure_answer_has_no_bounds`).
4. **A changed mind, two devices, a Take back, History's Undo.** A second answer replaces the first (one row in the tray, the item still decided); Take back leaves it undecided; History's Undo of the Apply's batch brings the question back undecided in the same live pass and on Review tomorrow, with nothing else to restore. Tests in Task 2 (`test_a_second_answer_replaces_the_first`, `test_take_back_and_history_undo`).
5. **A follow-up answer that collides with a word the matcher already reads.** "a day", "a week", "tomorrow", "later", "next", "skip", "yes", "no", "wrong", "done" on a follow-up; any new word on a task's, a card's and a group's options. Tests in Task 3 (`test_no_new_word_changes_an_item_of_before`, `test_the_follow_up_words_are_taken_only_on_their_own_kind`).
6. **The task left its state between the reading and the press.** A follow-up whose task was reopened or merged while it was in front is "settled" with its own sentence; a press on it is answered as gone (404 on the page, `settled` from the tools), never staged. Tests in Task 2 (`test_a_followup_whose_task_reopened_is_settled`).

## Order, cuts and pins

**Order.** Task 0 (the lead's), then 1, then 2; Tasks 3 and 4 after 2 (they share no file and may be built side by side, each committing by path); Task 5 after 3 and 4; Task 6 (the lead's). Each task ends green by itself. **No cut ships alone**: Tasks 1 to 4 are one deploy (a count that includes questions the page cannot draw, or a page that draws what the voice cannot read, must never reach the owner).

**Pins that move on purpose** (each named again in its task, with the reason written beside it in the test):

| Pin | Where | Edit |
|---|---|---|
| `TYPED_STMTS` 255, `VOICE_STMTS` 149 | `tests/test_assist_api.py` | the measured new figures; the comment says "+N: Review's source and counts each read `followups` once (1f)". Measured in Task 1, again by any later task that moves them; the last figures are written by the last task that moves them |
| The writer scan's "untouched" half | `tests/test_followups.py::test_only_the_job_and_the_toast_route_write_the_table` | the SQL-writer scan stays as it is; the "no Review file names `followups`" half becomes "no file but `followups.py` names the table in SQL, and every Review file reaches it only through `followups.waiting`, `waiting_keys`, `items`, `item`, `KEY_RE` / `parse_key` / `key_of`, `ANSWERS` or `stage_entry`" (Task 2) |
| The page differential's EQUIVALENT list | `tests/test_aloud_page_parity.py` | one new entry, "a follow-up key read as an item", reversing the `[tsgf]` edit, which no Review aloud script can see (Task 4) |
| The review skill's version line | `skills/factotum-review/SKILL.md` | `<!-- skill-version: 2026-11-27 -->` or the day it is written (Task 3) |
| Any test that pins `lifecycle.MORE_LABELS`, `lifecycle.ORDER` or `review_queue.items`' keys exactly | found by the builders of Tasks 1 and 2 with `grep -rn "MORE_LABELS\|lifecycle.ORDER\|\"cards\"}" tests/` | widened by the two labels or the `followups` key, removing nothing, named in the task's report |

**Pins that must not move:** the two recordings and every file under `tests/frozen/` and `tests/js/`; `REVIEW_LABELS`, `REVIEW_ORDER`; the connector's and the skill's `tools/list` (no schema or description of the seven review tools changes, `review_mcp.GUIDE` included, since `review_start` returns it and the golden walk records it); the 31 names of `ASSISTANT_TOOLS`; `tests/test_aloud_match.py`'s corpus; `tests/test_stage3_review_tools.py`; `_not_migrated`'s nineteen; `tests/test_task_time.py` (its record-op tests stay true: `/api/batches/apply` still passes no bounds).

---

### Task 0: The worktree and the ledger (the lead's, before any builder starts)

- [ ] 1a is merged into `main` and deployed (its rows have been made for some days; the rehearsal of Task 6 wants real ones).
- [ ] `git -C /home/robert/factotum worktree add .worktrees/stats1f -b task-stats-1f main`; the 1a worktree's code is not used.
- [ ] One look that `followups.waiting`, `followups.waiting_all`, `task_records.answered`, `batches.RECORD_OPS`, `definitions.TIME_BUCKETS`, `TIME_LABELS`, `DROP_REASONS`, `DROP_LABELS` exist on that head as named here; record the base commit in the ledger.

---

### Task 1: The source, the order and every count

Builder: **Opus** (the counts sit under the owner's badge and two frozen recordings; small edits in many files). Review: **one reviewer (sonnet)**, for three things: every count reads the one function and subtracts a staged answer once; nothing in a zero-row world changes an answer the golden walk records; "made before today" is the owner's day.

**Files:**
- Modify: `factotum/followups.py` (keys, entries, the catch-up seed), `factotum/review_queue.py` (`items`, `order_key`, `followup_count`, `count`, `undecided_count`), `factotum/walk.py` (two lines), `factotum/lifecycle.py` (`MORE_LABELS`, `ORDER`), `factotum/scheduler.py` (`_review_push`), `factotum/api.py` (`_review`)
- Test: new `tests/test_review_followups.py` (its first half), `tests/test_followups.py` (the seed), `tests/test_assist_api.py` (the two pins)

**Interfaces:**
- Consumes: 1a's `followups.waiting`, `waiting_all`, `per_sitting`, `_took_ok`, `_ask_on`, `_day`, `_now`, `SINCE_KEY`; `definitions.TIME_BUCKETS`, `TIME_UNSURE`, `DROP_REASONS`, `took_eligible`; `task_records.answered`.
- Produces, in `followups.py`:

```python
ANSWERS = {"took": definitions.TIME_BUCKETS + (definitions.TIME_UNSURE,),          # the option ids, in the order drawn and said
           "dropped": definitions.DROP_REASONS + ("unsure",)}
KEY_RE = re.compile(r"f:(took|dropped):([1-9][0-9]{0,15})")                          # stage 1t widens the kinds
SEEDED_KEY = "state.followups.seeded"                                                   # the catch-up, written once
CATCHUP_DAYS = 30                                                                       # medium tasks closed this many days back
def key_of(kind: str, task_id: int) -> str: ...                                         # "f:took:412"
def parse_key(key) -> tuple[str, int] | None: ...                                       # ("took", 412), None for anything else
def waiting_keys(conn, cfg: dict, today: date) -> list[str]: ...                        # the ten's keys; [] when the table is missing
def items(conn, cfg: dict, today: date) -> list[dict]: ...                              # Review's source entries, in the one order
def item(conn, cfg: dict, today: date, key: str) -> dict | None: ...                    # one entry, only while it is among the ten
def stage_entry(kind: str, task_id: int, answer: str) -> dict: ...                      # the tray entry an answer stages (Task 2 uses it)
def seed(conn, cfg: dict, now_utc: datetime) -> int: ...                                # the catch-up rows; no commit
```

  An entry: `{"key": "f:took:412", "followup": "took", "about": {"id", "name", "effort", "project", "status", "closed_on", "context"}, "why": <the row's why>, "order": <its index in the ten>, "reasons": ["followup_took"], "primary": "followup_took", "recommendation": None, "rec_held": None, "evidence_lines": []}` (`followup_dropped` for the other kind). `closed_on` is `dates.parse_date(task["completed_at"])` as ISO, or None. **No `task` key**, so every path that asks "is this a task item" answers no (`review_decide.item_key` reads `key`; `review_pass._answered`, `groupable`, `_alike_of`, `spoken._task_sentences`, `recommend` all fail safe).
  `stage_entry`: `took` → `{"task_id": id, "op": "time_answer", "fields": {"bucket": answer, "how": "review"}, "label": "your time: " + definitions.TIME_LABELS[answer]}`; `dropped` → `{"task_id": id, "op": "followup_answer", "fields": {"kind": "dropped", "answer": answer, "how": "review"}, "label": "why it went: " + definitions.DROP_LABELS[answer]}`. The labels are History's words of 1a (`fieldSaid`), so the tray and History say one thing.
  `waiting_keys` catches `sqlite3.OperationalError` whose text holds "no such table" and returns `[]` (an older file the frozen harness may build); any other error raises.
  `items` is `waiting` (the ten, in its order) turned into entries: one `get_task` per row (a row whose task is gone is left out), `order` its index. `item` is the entry of `items` with that key, else None (so a question that left the ten, was answered and applied, or whose task left its state is `Gone` to the rule). Both read only; neither writes a stamp.
  The entry keeps no task text beyond what Review already ships for a task (the name, and the context for `more`); it is built in memory, never stored, so the table still holds none.
- Produces, the catch-up (spec §4.8.5): `seed` runs from `make_rows`, at the start of each run, while `SEEDED_KEY` is unset and `stats.time.ask` is on (off: nothing is seeded and the key stays unset, so switching it on later seeds). It inserts, `INSERT OR IGNORE`, `kind` `took`, `why` `catchup`, `batch_id` NULL, `made_at` = the run's now (so their 21 days run from the seed and they wait until the owner's next day): first every `done` task of effort `L` that passes `_took_ok`, newest `completed_at` first (none last), then every `done` task of effort `M` that passes `_took_ok` with `completed_at` within `CATCHUP_DAYS` days before the owner's today, newest first; in that order, so their ids order them. It writes `SEEDED_KEY` = `{"at": now, "rows": n}` and returns n. `make_rows`' line becomes "N questions made" plus, on the seeding run, "; N catch-up questions made" (None when both are zero, as before).
- Produces, in `review_queue.py`:
  - `items` returns `{"tasks", "cards", "followups"}`, `followups` = `followups.items(conn, cfg, today)` (a lazy import, as `review_cards` is); always present, possibly empty.
  - `order_key`: a first branch for `f:` keys: `(3, 0, definitions.due_sort({}, cfg), 0.0, (3, int(entry.get("order") or 0)))`, after every task (tiers 0 and 1) and card (tiers 1 and 2), never urgent (so `walk.plan` places an arrival at the end).
  - `followup_count(conn, cfg, today) -> int` = `len(followups.waiting_keys(...))`.
  - `count` = what it was + `followup_count`; `undecided_count` = what it was minus the staged answers: the `decides` values it already reads that are among `waiting_keys` (read ONCE per call: `undecided_count` reads the keys once and hands them to `count` through a private keyword, so a View costs one extra statement per count, not two).
- Produces, in `walk.py`: line 84's docstring names the third list; `plan`'s `entries = {...}` reads `list(source.get("tasks") or []) + list(source.get("cards") or []) + list(source.get("followups") or [])`; `item_kind`'s table gains `"f": "followup"`. Nothing else (the arrival hook already passes no member for a key that is not `t:`; Review's `_offered` therefore never sees an `f:` key).
- Produces, in `lifecycle.py`: `MORE_LABELS` gains `"followup_took": "A question about finished work"` and `"followup_dropped": "A question about a dropped task"`; `ORDER` gains both at its END (no task item carries them; `order_key`'s tier places the items).
- Produces, the nudge: `Scheduler._review_push`: `n = len(queue) + review_queue.card_count(self.conn) + review_queue.followup_count(self.conn, ecfg, today)`; names still from `queue[:3]`, so a day with only follow-ups sends "Review: N items" / "N items waiting" with no names (spec §4.8.7, [Call] told to the owner).
- Produces, `GET /api/review` (`api._review`): `labels` over tasks, cards and follow-ups; `"followups": q["followups"]` added to the answer ONLY when it is non-empty.

- [ ] **Step 1: Write the failing tests.** In `tests/test_review_followups.py` (closes made through `batches.apply`, rows made through `followups.make_rows` with `now_utc` and a `today` passed in; a made-up task set):
  - `test_a_followup_is_an_item_after_every_task_and_card`: an open task with a firm date today, a card and two follow-ups: `items` orders them task, card, `f:took:…`, `f:dropped:…`; `order_key(...)[0] == 3`; the entry has `about` and no `task`.
  - `test_the_ten_are_stable_inside_a_day` (Review Focus 1): twelve waiting rows; `items` holds ten; a row made "today" and the two left over never enter while the ten stay unanswered; `per_sitting: 3` gives three.
  - `test_the_row_after_an_applied_answer_arrives_at_the_end` (Review Focus 1): a live pass over the ten; one answer applied (Task 2's rule may be stood in for by `batches.apply` of a `time_answer` with bounds here); the next read of the pass holds the eleventh row LAST and the answered one `decided`.
  - `test_every_count_adds_the_waiting_followups_and_drops_a_staged_answer` (Review Focus 2): with three waiting and one task on Review: `count` 4, `undecided_count` 4; a tray row deciding `f:took:<id>` (written with `tray.write`, `decides` given) makes `undecided_count` 3 and leaves `count` 4; with `stats.time.ask` off the two `took` rows leave both counts, and their staged row is not subtracted.
  - `test_the_badge_the_view_and_the_checkpoint_count_them`: `app_push.with_badge` on a notice gives the same number as `count`; a live pass's View has the follow-ups in `counts.items`, `undecided` and `minutes_left`, and `counts.left` equals `undecided_count`; with `lifecycle.review_cap` 2 and three items before two follow-ups, the checkpoint comes after the second item looked at and the follow-ups after it.
  - `test_the_nudge_is_sent_with_only_followups_waiting`: no open task, two waiting rows: the push says "Review: 2 items" and "2 items waiting" with no names; with one task and one row, "Review: 2 items" and the task's name.
  - `test_get_review_ships_followups_only_when_there_are_some`: a zero-row world answers exactly the keys it answered before (`today`, `last_review_at`, `cap`, `total`, `labels`, `items`, `suggestions`) and `labels == lifecycle.REVIEW_LABELS`; with rows, `followups` and the two labels appear.
  - `test_the_source_tolerates_a_missing_table`: `followups.waiting_keys` and `review_queue.count` on a connection whose `followups` table was dropped: `[]` and the old count.
  In `tests/test_followups.py`:
  - `test_the_catch_up_is_seeded_once_large_first`: done L tasks (two closed long ago, one with no `completed_at`), M tasks closed 5 and 40 days ago, an S, an L with steps, an L closed by a merge: the seed makes rows for the three Ls first (newest close first, the undated last), then the 5-day M; `why` `catchup`, `batch_id` NULL; a second run seeds nothing; with `stats.time.ask` off nothing is seeded and the key stays unset.
  - `test_a_catch_up_row_waits_from_the_next_day_for_twenty_one_days`: seeded on day D: absent on D, present on D+1 and D+21, absent on D+22; it comes after a recent row made on D−1.
- [ ] **Step 2: Implement; run** `tests/test_review_followups.py tests/test_followups.py tests/test_review_pass.py tests/test_tray.py tests/test_stage8.py tests/test_review_fixes_c.py tests/test_walk_engine.py tests/test_review_walk_parity.py tests/test_review_said.py tests/test_golden_rerecording.py tests/test_assist_api.py`. The parity and said files must pass UNEDITED. `tests/test_assist_api.py::test_a_review_only_say_pays_only_for_the_session_thread` will fail on the statement count: read the measured `typed` and `VOICE` figures from its assertion, set `TYPED_STMTS` and `VOICE_STMTS` to them and write the reason beside each ("+N: Review's source and counts each read `followups` once (1f, Task 1)"); `conns` must stay 6 (a new connection is a finding). Then grep for any other statement-count pin on Review's path (`grep -rn "_STMTS\|len(stmts)\|_statements(" tests/`) and name each in the report with whether it moved.
- [ ] **Step 3: Commit.**

---

### Task 2: The rule, the tray and the pass

Builder: **Opus** (Review's rule and the tray's Apply are the write path for the owner's answers). Review: **one reviewer (opus)**, for three things: only Review's rule stages an answer and the bounds come from the config in `tray.apply` (no page, connector, skill or chat path can send one with bounds); the pass's hooks treat an `f:` key everywhere a `t:` or `s:` key is read (moves, settled, the list, Take back, after an Apply); class test 5's two guards really scan what they claim.

**Files:**
- Modify: `factotum/review_decide.py`, `factotum/tray.py`, `factotum/review_pass.py`
- Create: `tests/test_review_followups_guards.py` (class test 5's two guards, beside `tests/test_review_walk_parity.py`, which is not edited)
- Test: `tests/test_review_followups.py` (its second half), `tests/test_followups.py` (the pin edit)

**What needs no edit, checked against the code** (a builder who finds one of these wrong stops and reports): `review_decide.stage` (generic once `load_item` and `plan` know the key); `review_pass._stage` (`rec` and `keep_all` are refused by the rule's option check for an `f:` item); `review_pass._answered` and `groupable` (both need a `task`); `review_pass._staged` (its main row falls back to the first deciding row; its "beside" list is for `t:` keys only); `review_pass._offered` (never handed an `f:` key); `walk.after_apply` (gives any decided key its batch); `tray.decides_of` (the rule supplies `decides`); `tray.finishes` (a deciding row marks the day reviewed, as spec §4.8.7 wants); `review_queue.undecided_count`'s task and card parsing (an `f:` value is neither); the aloud say, speak and said routes (they read the View's entry by key).

**Interfaces:**
- Produces, in `review_decide.py`:
  - `OPTIONS["f"] = tuple(dict.fromkeys(followups.ANSWERS["took"] + followups.ANSWERS["dropped"])) + ("undecide",)` (no option id has a colon; none is the name of an existing option).
  - `item_key` unchanged (it reads `key`). `parse_item_key` UNCHANGED: it still refuses `f:` (and `g:`); every place that must know a follow-up asks `followups.parse_key` FIRST.
  - `load_item(conn, cfg, today, key)`: an `f:` key → `followups.item(...)`, else `Gone("that question was answered, or is no longer asked")`.
  - `plan(...)`: a first branch for an `f:` item: `reviews=False` → `Refused` as not offered; an option not in `followups.ANSWERS[kind]` and not `undecide` → `Refused(f"{option} is not offered on this item")`; a non-empty note → `Refused("a note goes with Done, Drop, Keep or Later; this answer has none")`; `undecide` deletes the rows that decide the item (as today); an answer puts ONE row `(key, followups.stage_entry(kind, task_id, option), key)` (the tray key IS the item key) and deletes an earlier answer's rows it did not put again (`decided()`), and judges no evidence. `p.said` stays "" (no toast).
- Produces, in `tray.py`:
  - `ITEM_RE = re.compile(r"[tsgf]:[A-Za-z0-9_:.-]{1,100}")`.
  - `summary`: a row whose `decides` starts with `f:` and whose key equals it counts as one `answer`; `decisions` gains `"answer": n` ONLY when n > 0 (the golden walk records `summary`-derived answers with the six keys).
  - `apply`: `batches.apply(conn, changes, source, today, cause=..., max_rows=max_rows, time_bounds=definitions.time_bounds(cfg))` (the 1a ledger's parked question, decided: the tray passes the bounds; the ops stay accepted by name; `/api/batches/apply` still passes none, so `tests/test_task_time.py` stays true).
- Produces, in `review_pass.py`:
  - `_decision` (REVIEW's `moves_on`): `f:` key → `option in followups.ANSWERS[kind]` (an answer moves on, as Done does; Take back does not).
  - `options(entry, rec, tray_entries, today)`: an `f:` key → one `_opt(answer, WORDS["f_" + answer], "answer_f")` per `followups.ANSWERS[kind]` in order (for `unsure`, `WORDS["f_unsure"]`), then `undecide` when the tray decides it. No `rec`, no Later's days, no Pin, no Long-term.
  - `_settled`: an `f:` key → `({"key", "followup": kind, "about": <the task's id, name, status>, "name": <its name>}, why)` where `why` is `WORDS["settled_applied"]` when decided, else `WORDS["settled_answered"]` when the task has a live answer of that kind, else `WORDS["settled_not_asked"]` (it left its state, or three weeks passed, or the switch is off).
  - `_line`: an `f:` key → `name` the task's, `why` `lifecycle.label(primary)`, `due` None.
  - `_entry`: unchanged but for `later_choices` and `evidence_lines` being `[]` for kind `followup` (they are, by its `kind == "task"` tests; a test pins it).
  - `WORDS` gains (the page's button words, `definitions.TIME_LABELS` capitalised where the toast keeps lower case): `"f_under_30": "Under 30 min"`, `"f_hour": "About an hour"`, `"f_few_hours": "A few hours"`, `"f_day": "About a day"`, `"f_few_days": "A few days"`, `"f_week_plus": "A week or more"`, `"f_not_needed": "Not needed any more"`, `"f_someone_else": "Someone else did it"`, `"f_no_time": "No time for it"`, `"f_decided_against": "Decided against it"`, `"f_not_real": "It wasn't a real task"`, `"f_unsure": "Not sure"`, `"settled_answered": "It was answered."`, `"settled_not_asked": "It is no longer asked."`.
- Produces, the guards (class test 5), in `tests/test_review_followups_guards.py`:
  - `test_the_recorded_worlds_hold_no_followup`: after `review_parity.golden_script`'s world, `review_said.said_script`'s world and one differential seed are built and run, `SELECT COUNT(*) FROM followups` is 0 in each (the same shape as `test_the_parity_world_holds_no_timed_later_of_its_day`).
  - `test_only_the_scheduler_and_the_toast_write_followups`: the SQL-writer scan of `factotum/` finds only `followups.py`; `tests/lookup_helpers.callers` finds `make_rows` named only by `scheduler.py`, `toast_offer` only by the toast route, `seed` only by `make_rows`; no Review route, no function of `review_mcp`, `tray`, `review_pass`, `review_decide`, `review_queue`, `aloud/*` or `mcp_server` names any of the three.
  - The edit of `tests/test_followups.py::test_only_the_job_and_the_toast_route_write_the_table` (pin): its first assertion stays; its "untouched" half becomes: no file but `followups.py` holds `followups` inside an SQL string, and the names the Review files take from the module are only `waiting`, `waiting_keys`, `items`, `item`, `KEY_RE`, `parse_key`, `key_of`, `ANSWERS`, `stage_entry`.

- [ ] **Step 1: Write the failing tests** in `tests/test_review_followups.py` (a live pass begun with `review_pass.begin_or_resume`; decisions through `review_pass.decide` and `POST /api/review/decide` as the page sends them):
  - `test_a_followup_offers_its_answers_and_nothing_else`: a `took` item's options are the six, Not sure and nothing else; a `dropped` item's the five and Not sure; after a staged answer Take back too; `done`, `keep`, `later`, `pin`, `rec`, `accept:1`, a note and `keep_all` are refused (400 from the route).
  - `test_an_answer_stages_one_row_and_moves_on`: `few_hours` on `f:took:<id>` in front: one tray row keyed `f:took:<id>`, `decides` the same, entry `time_answer` `{bucket: few_hours, how: review}` with label "your time: a few hours"; the cursor is on the next item; the press counted on a live aloud session (`aloud_session.pressed`).
  - `test_a_second_answer_replaces_the_first` (Review Focus 4): `hour` then `day` from a second device's route call: one row, `day`; the item still `decided`.
  - `test_take_back_and_history_undo` (Review Focus 4): Take back → undecided, no row; answer, Apply (`tray.apply`) → a `task_time` row `how review`, the item `decided` with the batch; History's Undo of that batch → the next read of the same pass has the item undecided again and `followups.waiting` holds it; nothing else of the task changed.
  - `test_apply_writes_the_answer_with_the_configs_bounds` (Review Focus 3): `stats.time.day_minutes: [480, 720]` in the config: the stored `lo_min` / `hi_min` of `day` equal `definitions.time_bounds(cfg)["day"]`; a `dropped` answer writes `task_answers` with `how review`, no `outcome`, no ripple queued, no `edited_at` change.
  - `test_an_unsure_answer_has_no_bounds` (Review Focus 3): `unsure` on both kinds: `task_time.bucket` `unsure` with NULL bounds; `task_answers.answer` `unsure`; both end the question.
  - `test_an_apply_of_answers_alone_marks_the_day_reviewed_and_ends_a_pass_with_nothing_left`: only follow-ups in the pass, all answered, Apply: `state.last_review_at` is today and the pass ends `applied`; with one skipped (Next) it does not end, and "end" (`move end`) ends it `finished`.
  - `test_a_followup_whose_task_reopened_is_settled` (Review Focus 6): the task reopened while its follow-up is in front: the View's current is settled with "It is no longer asked."; a decision on it is 404 and stages nothing; answered and applied, the settled sentence is "Its decision was applied.".
  - `test_a_followup_is_never_grouped_and_never_suggested`: three `took` follow-ups of tasks from one recording: three items, no `g:` key, `recommendation` None on each.
  - `test_the_tray_summary_counts_answers_only_when_there_are_some`: with no answer staged `summary(...)["decisions"]` has exactly the six keys; with two, `answer: 2`.
  - `test_no_outside_path_stages_an_answer`: a connector's and a skill's `stage_changes` and `apply_changes`, a chat proposal and `POST /api/tray/ops` with `decides: "f:took:7"` (the route drops a `decides` the page sends): none makes a row that decides the item; `/api/batches/apply` with a `time_answer` still skips it for want of bounds (1a's test, unedited).
  - `test_the_list_and_the_settled_screen_name_the_task`: the View's `list` row of a follow-up has the task's name, the label as `why` and no `due`; a settled one's entry carries `name`, so the page's `settledHtml` draws it unedited.
- [ ] **Step 2: Implement; run** the Task 1 list plus `tests/test_review_decide.py tests/test_tray_api.py tests/test_review_groups.py tests/test_task_time.py tests/test_press_routes.py tests/test_review_followups_guards.py`. Re-measure the two statement pins if they moved again (same rule as Task 1).
- [ ] **Step 3: Commit.**

---

### Task 3: Review aloud, the guide and the Claude app's review tools

Builder: **Opus** (the matcher and the recordings are the riskiest ground of the stage). Review: **one reviewer (opus)**, for three things: no word added changes what any item of before answers (and `turns.py` is unedited); every sentence is a template that passes the spoken checks; an answer through the tools is read out before it is decided, as every decision is.

**Files:**
- Modify: `factotum/spoken.py`, `factotum/aloud/match.py`, `factotum/aloud/guide.py`, `factotum/review_mcp.py`, `skills/factotum-review/SKILL.md`
- Test: new `tests/test_review_followups_voice.py`

**Interfaces:**
- Produces, `spoken.TEMPLATES` additions, verbatim:

| Key | Words |
|---|---|
| `f_took` | "A question about finished work: {name}, done {day}." |
| `f_took_bare` | "A question about finished work: {name}." |
| `f_dropped` | "A question about a dropped task: {name}, dropped {day}." |
| `f_dropped_bare` | "A question about a dropped task: {name}." |
| `q_took` | "About how much of your own time did it take? Under half an hour, about an hour, a few hours, about a day, a few days, or a week or more." |
| `q_dropped` | "Why did it go? Not needed any more, someone else did it, no time for it, decided against it, or it wasn't a real task." |
| `why_took` | "It is here because you finished it, and Factotum asks how long some finished tasks took." |
| `why_dropped` | "It is here because you dropped it, and Factotum asks why some dropped tasks went." |
| `staged_answered` | "answered" |
| `o_under_30`, `o_hour`, `o_few_hours`, `o_day`, `o_few_days`, `o_week_plus` | "under half an hour", "about an hour", "a few hours", "about a day", "a few days", "a week or more" |
| `o_not_needed`, `o_someone_else`, `o_no_time`, `o_decided_against`, `o_not_real` | "not needed any more", "someone else did it", "no time for it", "decided against it", "it wasn't a real task" |
| `o_unsure` | "not sure" |

  A test first asserts that none of these keys existed before (no template is overwritten).
- Produces, `spoken.entry` for kind `followup`: `say` = `f_<kind>` with `name` = `short(about.name, names=names, own=about.id)` and `day` = `dates.say_day(about.closed_on, today, time=False)`, or `f_<kind>_bare` when there is no day; `question` = `q_<kind>` (`q_decided` once staged, as today); `basis` ""; a decided item says `staged` with `what` = `staged_answered`; `more` = `{"why": why_<kind>, "text": flat(about.context, …), "links": "", "evidence": "", "number": number_task(about.id)}`; `options` through `_option_words` (the `o_<id>` templates, no new code there); `from_others` `[]` (a task's name is said as every task name is said today). The elapsed time is never said. `wants` reads `about.name` and `about.context` for `Task-N` references.
- Produces, `match.py`:
  - `SYNONYMS` gains one key per option id, verbatim (each `normalise`s to itself; none is in `COMMANDS`, `CONTINUE`, `YES`, `NO`, `NO_ASKED`, `BACKCHANNEL`, another option's words or another synonym list):
    - `under_30`: "half an hour", "less than half an hour", "under thirty minutes", "a few minutes", "ten minutes", "fifteen minutes", "twenty minutes"
    - `hour`: "an hour", "one hour", "about one hour", "an hour or so"
    - `few_hours`: "few hours", "a couple of hours", "two hours", "three hours", "four hours", "several hours"
    - `day`: "a day", "one day", "all day", "a whole day", "a full day"
    - `few_days`: "few days", "a couple of days", "two days", "three days", "several days"
    - `week_plus`: "a week", "about a week", "more than a week", "a couple of weeks", "two weeks", "weeks"
    - `unsure`: "no idea", "i dont know", "dont know", "i dont remember", "cant remember"
    - `not_needed`: "not needed", "no longer needed", "didnt need it", "it wasnt needed"
    - `someone_else`: "somebody else did it", "someone else", "someone else took it"
    - `no_time`: "no time", "ran out of time", "out of time", "too busy"
    - `decided_against`: "i decided against it", "changed my mind", "decided not to", "not worth it"
    - `not_real`: "not a real task", "a duplicate", "duplicate", "a mistake", "wrong task"
  - **The first small rule** (spec §4.8.8 (1), §22's "its first small rule"): in `_match`, after the checkpoint block and before `if t in YES_PLAIN`, when `t` is in `YES_PLAIN` or `NO` and exactly one OFFERED option has `t` in its `SYNONYMS`, that option is the answer (`M("decide", option=i)`). Inside a standing question yes and no still answer the question (that block comes first and is unchanged). Inert in 1f: no synonym above is a yes or a no word, and the test proves it; 1t's tag answers use it.
  - Nothing else in `match.py` changes: no COMMANDS, no pattern, no slot.
- Produces, `guide.py`: `WORDS` gains `"d_f_took": "Answers how much of your own time a finished task took."`, `"d_f_dropped": "Answers why a dropped task went."`, `"d_f_unsure": "Says you are not sure. The question is not asked again."`; `build_entries` gains, after the card entries, `Entry("review", _tpl("o_few_hours"), "d_f_took", "review followup took", ("decide", "few_hours"), ("TEMPLATES", "o_few_hours"))`, `Entry("review", _tpl("o_no_time"), "d_f_dropped", "review followup dropped", ("decide", "no_time"), ("TEMPLATES", "o_no_time"))` and `Entry("review", _tpl("o_unsure"), "d_f_unsure", "review followup took", ("decide", "unsure"), ("TEMPLATES", "o_unsure"))`; `_states` gains `"review followup took": rv("item", opts(*followups.ANSWERS["took"]))` and `"review followup dropped": rv("item", opts(*followups.ANSWERS["dropped"]))`.
- Produces, `review_mcp.py` (no schema, no `DESC`, no `GUIDE`, no `PROPS` change):
  - `SAID` gains: `"s_answer": "answered: {answer}"`, `"q_took": "say it took {answer}"`, `"q_dropped": "say {answer}"`, `"q_unsure": "say you're not sure"`, `"d_answer": "answered: {answer}"`, `"w_answer_one": "answer to a question"`, `"w_answer_n": "answers to questions"`, `"e_answered": "{name} was answered"`. `{answer}` is always an `o_` template's words, never anything typed.
  - `_name(e)`: `about.name` for a follow-up. `_decided_words`: op `time_answer` / `followup_answer` → `d_answer` with the answer's `o_` words. `_step_phrase`: an answer id → `s_answer`; `_q_step`: `q_unsure` for `unsure`, else `q_took` / `q_dropped` with the `o_` words. `_decisions`: `answer` after `dismiss` in its loop, worded `w_answer_one` / `w_answer_n`. `_what_happened`: `time_answer` / `followup_answer` → `e_answered`.
  - `item_out` unchanged: a follow-up rides with `kind` `followup`, its `say`, its options (seven at most, under `MAX_OPTIONS`), `decided`. A decision on one not read out by this driver is read back and asked first by the rule that exists (`unread`), e.g. "That's Fix the bike, not looked at yet. Say it took about a day?".
- Produces, `skills/factotum-review/SKILL.md`: one paragraph after the paragraph on suggestion cards, verbatim: "**Questions about finished work.** At the end of the queue Factotum may ask about a few tasks that are finished or dropped: how much of the owner's own time one took, or why one went. Read its `say` as it is. The answers are its options; pass the owner's choice as the decision (\"a few hours\" is `few_hours`, \"not sure\" is `unsure`). If the owner says something the options do not hold, offer the nearest option and ask; never answer for them. Next leaves the question for another day." and the version line.

- [ ] **Step 1: Write the failing tests** in `tests/test_review_followups_voice.py`:
  - `test_the_new_templates_pass_the_spoken_checks`: every new key through the same checks `tests/test_spoken.py` applies to `TEMPLATES` (its helper, imported), the forbidden-words lists of the stats wording included; no new key existed before.
  - `test_a_followup_is_said_without_its_elapsed_time`: an entry for a task closed yesterday says "A question about finished work: Fix the bike, done yesterday." and the `q_took` question; one with no `completed_at` says the bare form; `say` holds no digit; `more.number` is "Task " and the number in words.
  - `test_the_follow_up_words_are_taken_only_on_their_own_kind` (Review Focus 5): every `o_` word and every synonym of a `took` option is taken as that option on a `took` item's options, and as nothing on a `dropped` item's, a task's, a card's and a group's options (the option sets of `tests/test_assist_match.py`'s `OPTION_SETS`); the same for `dropped`.
  - `test_no_new_word_changes_an_item_of_before` (Review Focus 5; the one sweep that tries to break the matcher, because a wrong answer here stages a decision): for every word set of `tests/test_assist_match.py::_todays_words()`, plus "a day", "a week", "tomorrow", "later", "not sure", "two hours", on today's option sets, `match` answers as it answered before 1f's entries (computed by running the same call with the new SYNONYMS keys and the new `o_` words removed by monkeypatch); "a day", "a week", "tomorrow", "later" on a follow-up are never a Later; "next", "skip", "back", "repeat", "that's all" are still the moves and commands.
  - `test_the_first_small_rule_is_inert_today_and_works_when_planted`: today no SYNONYMS word is in `YES_PLAIN` or `NO`; with a planted option `x` whose synonyms hold "yes" (monkeypatch), "yes" on its item outside a question is `decide x`, inside a standing question it is `yes`, and on an item that does not offer `x` it is what it was.
  - `test_a_typed_review_aloud_turn_answers_each_kind`: a live session and pass with a `took` and a `dropped` item in front in turn (the harness of `tests/test_aloud_turns.py`): typed "a few hours" stages `few_hours` and the reply says "Answered: a few hours." then the next item; typed "no time" stages `no_time`; "yes" says the choices ("There's no suggested answer on this one. The choices: under half an hour, about an hour, …"); "undo" takes the answer back.
  - `test_the_review_tools_carry_a_followup`: `review_next` reaches it with `kind` `followup` and seven options; `review_decide` `day` on it after it was read out stages it and says "Answered: about a day."; on one not read out it answers `confirm` with "That's …, not looked at yet. Say it took about a day?"; `review_undo` with its ref takes it back; `review_apply` in apply mode reads back "Apply one decision: one answer to a question?"; the `tools/list` answer is byte-equal to before.
  - `test_start_and_status_count_them`: `review_start` on a pass of two tasks and two follow-ups says "Four to look at, about a minute." (the opening's words, the View's `undecided` and `minutes_left`); `review_status` "N left" includes them; `elsewhere` after an answer made on the screen says "<name> was answered".
  - `test_more_on_a_followup`: `review_more` with `all` gives `why_took`'s sentence, the task's text and "Task" and its number in words, nothing about links or evidence.
  - `test_the_guide_lists_the_followup_answers`: `tests/test_voice_guide.py`'s checks pass with the three new entries (run that file).

**Assist mode gains nothing.** A session in Assist mode never has a Review item in front; "back to review" brings Review mode and its item, follow-ups included, as it brings a task. No stage-2 row, no prompt line, no tool changes. A Review-mode session that may leave Review tries the stage-2 rows only after Review's table answered nothing, so a follow-up answer word is taken by Review's table first (`tests/test_assist_match.py::test_review_mode_takes_todays_table_first` grows with the tables and stays green).
- [ ] **Step 2: Implement; run** `tests/test_review_followups_voice.py tests/test_spoken.py tests/test_aloud_match.py tests/test_assist_match.py tests/test_voice_guide.py tests/test_catalogue.py tests/test_aloud_turns.py tests/test_aloud_sentences.py tests/test_stage3_review_tools.py tests/test_stage4_agent.py tests/test_review_said.py tests/test_review_walk_parity.py tests/test_golden_rerecording.py tests/test_assist_api.py`. `turns.py` shows no diff (`git diff --stat main -- factotum/aloud/turns.py` is empty); the recordings pass unedited.
- [ ] **Step 3: Commit.**

---

### Task 4: The page

Builder: **Sonnet** (markup and wiring in a known pattern; the net is the frozen-controller differential, which the brief spells out). Review: **one reviewer (sonnet)** for the net's entry and the settle guard; then **the lead's look** at desktop and 390 px on a copy (Task 6), which is the check of the layout.

**Files:**
- Modify: `factotum/web/app.js`, `factotum/web/app.css`
- Test: new `tests/test_review_followups_page.py` (node, programs on stdin), `tests/test_aloud_page_parity.py` (one EQUIVALENT entry)

**Interfaces:**
- Produces, in `app.js`, outside the controller:
  - `const FOLLOW_WORD = { took: 'A question about finished work', dropped: 'A question about a dropped task', qTook: 'About how much of your own time did it take?', qDropped: 'Why did it go?', done: 'Done {day}', droppedOn: 'Dropped {day}', skip: 'Skip for now', staged: 'Staged: {what}', takeBack: 'Take back', note: 'Your answer is staged in the tray; Apply writes it, and History undoes it. A question you skip comes back on later days, for three weeks.' };`
  - `followItemHtml(entry, v)`: `navHtml(v)`; a `.card.fcard` with `data-key`; the why line (`FOLLOW_WORD.took` / `.dropped`); the task's name as `<a href="/t/<id>" data-open-task="<id>">` through `esc`; the day line (`FOLLOW_WORD.done` / `.droppedOn` with `dayWords(about.closed_on)`, nothing when there is none); the question; a staged banner when the tray holds a row under the item's key (`FOLLOW_WORD.staged` with the row's label, Take back as `data-opt="undecide"`); the answers as `button[data-opt=<id>]` with the server's option labels in a `.fanswers` grid, every option but `unsure` and `undecide`; `sayHtml(entry)`; the `.rvbar` holding `rvnavHtml(v)` and a `.big two` with Not sure (`data-opt="unsure"`) and `FOLLOW_WORD.skip` (`data-opt="next"`); `FOLLOW_WORD.note` below.
  - `renderReview`: `c.kind === 'followup' ? followItemHtml(c.entry, c.pass)` before the task fallback.
  - `reviewRun`: after the card line, `if (cur.kind === 'followup') return followRun(id, cur);`. `followRun(id, cur)`: `undecide` → `takeBack(key)`; an id among the entry's options → `passAhead(); return decideOn(key, id, {}, { prov: [[key, <entry the rule would put: task_id, op, fields, label>]] })` where the label is built from `TIME_WORD` / `DROP_WORD` exactly as History's `fieldSaid` builds it ("your time: a few hours", "why it went: no time for it"); anything else does nothing.
  - `takeBack`: `/^f:(took|dropped):\d+$/` → `decideOn(key, 'undecide', {}, { prov: [[key, null]] })`.
  - `stageKey`: `time_answer` → `'f:took:' + id`; `followup_answer` → `'f:' + f.kind + ':' + id`. `changeWords`: `time_answer` → `'your time: ' + timeSaid(f.bucket)`; `followup_answer` → `'why it went: ' + (DROP_WORD[f.answer] || 'not sure')`.
  - No key binding (the keydown map acts on `c.kind === 'task'` only, a test pins it); the settle guard holds the answers (they are `data-opt` inside the card and not in `RV_FREE`); Skip for now is `next`, which `RV_FREE` leaves free.
  - Needs no edit, checked: `settledHtml` (the server's settled entry carries `name`); `listHtml` (the server's row has `name` and `why`); `passAhead`, `passAnswer`, `followCheck` (by key and View); the tray's drawing (the row's `label`); `decideOn` (given its `prov`); Review aloud's bar, hooks and press counting (a press on a `[data-opt]` inside the card counts as every Review control does). None of the new functions is glue: none names an `aloud…` function or `aloud.`.
  - Settings → Stats' sentence `TIME_WORD.askSub` becomes, verbatim: "After some tasks you finish, one line asks about how much of your own time it took: six answers, Not sure and Skip, at most three a day. The same question waits on Review for finished tasks it did not ask about. Free: no Claude run, and nothing leaves this machine. Off: nothing is asked, here or on Review."
- Produces, THE one controller edit: in `aloudReadFront`, `/^[tsg]:/.test(key)` → `/^[tsgf]:/.test(key)`. Nothing else of any `aloud…` function changes.
- Produces, `tests/test_aloud_page_parity.py`: one `EQUIVALENT` entry, `("a follow-up key read as an item", "controller", "/^[tsgf]:/.test(key)", "/^[tsg]:/.test(key)", "no Review aloud script holds an f: key, so the differential cannot see this line; tests/test_review_followups_page.py::test_review_aloud_reads_a_followup_in_front runs it", "whole_session/switch_off")`. No DRIFTS entry is removed or retargeted; if an anchor moved, the entry is renamed or retargeted, never deleted.
- Produces, `app.css`: `.fcard .fanswers { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }` and, in the phone block, two columns and buttons at least 44 px tall; nothing new pinned to the bottom (the `.rvbar` stays the one thing there).

- [ ] **Step 1: Write the failing tests** in `tests/test_review_followups_page.py` (node through `[NODE, "-"]` with `input=script`, the stubs of `tests/test_review_page.py` and `tests/test_tray_page.py`):
  - `test_each_kind_draws_its_card`: a View whose current is a `took` follow-up draws the why line, the name as a link, "Done Tue Nov 24", the question and six answer buttons plus Not sure and Skip for now; a `dropped` one five plus the two; a task name holding `<b>` is drawn as text.
  - `test_an_answer_goes_through_the_rule_and_moves_on`: a press on `few_hours` posts `/api/review/decide` `{key: "f:took:7", option: "few_hours", args: {}}` once, draws the provisional row "your time: a few hours" and the next item at the click; Not sure posts `unsure`; Skip for now posts the pass's `next` move.
  - `test_take_back_on_a_followup`: the staged banner's Take back posts `undecide` for that key.
  - `test_the_settle_guard_holds_the_answers`: a press within 400 ms of the card coming in front is dropped; Skip for now is not.
  - `test_no_key_answers_a_followup`: `d`, `k`, `s`, `x`, `a` on a follow-up in front post nothing.
  - `test_review_aloud_reads_a_followup_in_front`: the controller cut as `tests/test_aloud_page.py` cuts it, `rp.drawn = 'f:took:7'` with a View whose current has `spoken`: `aloudReadFront` asks the server to speak that key (it hushed before).
  - `test_the_words_pass_the_forbidden_lists`: every `FOLLOW_WORD` value and the new `askSub`.
- [ ] **Step 2: Implement; run** `tests/test_review_followups_page.py tests/test_review_page.py tests/test_tray_page.py tests/test_time_page.py tests/test_settings_nav.py tests/test_aloud_page.py tests/test_aloud_page_parity.py tests/test_assist_page.py` and `node --check factotum/web/app.js`. `tests/test_aloud_page.py` passes unedited.
- [ ] **Step 3: Commit.**

---

### Task 5: The documents

Builder: **Sonnet**. Review: **light: the lead reads the diff.**

**Files:** `SPEC.md` (§4: the follow-up item on Review, its key and that it writes no table; §5: who is asked where, the ten, the order, the counts, the catch-up; §9: the Review card, the controller's one edit; §10: the nudge's number; §15: the review tools carry follow-ups with no schema change), `docs/SETUP.md` (§18 a new "This release: follow-up questions on Review": the rehearsal as seen, the deploy, the checks after it, what the owner sees, T6's result, the back-out), `CLAUDE.md` (the phase paragraph's 1f sentence; "Where things live" rows for the follow-up item, its words and its card; the conventions this stage learned, each naming its test, at least: an `f:` key is asked of `followups.parse_key` before `parse_item_key`; the one function counts everywhere; `tray.apply` passes `time_bounds`; a new follow-up word is checked by `test_no_new_word_changes_an_item_of_before`; the controller's `[tsgf]` and its EQUIVALENT entry; "Known open points after task stats 1f"). Written with Write or Edit only.

- [ ] **Step 1: Write; commit** by path.

---

### Task 6: The whole suite, the rehearsal, T6, the whole-stage review, the fix pass, the deploy (the lead's)

- [ ] **Step 1: The whole suite once** on the Task 5 head, output kept in a file; the golden walk, the said recording, both differentials, `tests/test_aloud_page.py` and the frozen files passed unedited: say so by test name.
- [ ] **Step 2: The free rehearsal on a backup-API copy of the live data** (after 1a has run for some days, so real `took` and `dropped` rows exist), with a second server on the copy, `--no-scheduler`, port 8751, `PATH=/usr/bin:/bin` as its whole `PATH`. Never `python -m factotum tick` on the copy. Each result goes in SETUP §18:
  1. A free driver (a file with a distinctive name, run by its path) on the copy: `followups.make_rows` once (it seeds; the line names the catch-up count), then the seeded rows' and two real rows' `made_at` moved one day back ON THE COPY ONLY, so they wait today ("the forced date").
  2. At desktop and 390 px: Review shows the usual items, then up to ten follow-up cards of both kinds; each card drawn; an answer staged, taken back, staged again, applied; History's Undo of that Apply brings the question back; a question skipped (Next) is still there after "Finish for now" and a new sitting; the number beside Review and `GET /api/review/count` equal the tasks waiting plus the questions waiting, less the staged answers. Dark mode at both sizes.
  3. The same answered through a typed Review aloud turn: `python -m factotum assistant "back to review" "next" … "a few hours" --db COPY` (free: no `--sentences`), after a free driver moved the copy's pass to a follow-up with `review_pass.move(…, "goto", key=…)`; the reply and the staged row.
  4. The back-out on the same copy (below), with the deployed build.
- [ ] **Step 3: Paid check T6, at most $0.10** (spec §21; §24 (c) 7): on the copy, the pass's cursor on a `took` follow-up (step 2.3's driver), then `python -m factotum assistant "back to review" "most of the afternoon" --db COPY --sentences --ceiling 0.10`: whether the Review-mode model stages one of the offered answers for the item in front, which one, what the server reads back, the turn's cost. Recorded in SETUP §18 and the ledger; never written as passed unless it was.
- [ ] **Step 4: The whole-stage review** (one reviewer, opus, given the branch's diff and the spec, not this plan's conclusions), then ONE fix pass (its diff read by the lead), then a second whole-suite run on the fixed head.
- [ ] **Step 5: The deploy.** Before: no Claude run in flight that a restart would lose (`ps -eo pid,args | grep '[c]laude -p'`, one look); no local hand-off live (`GET /api/handoff/live`) unless linger has been seen; a backup through the backup API. No migration: the one guarded line of SETUP §18, the merge pinned to the reviewed commit. After: `PRAGMA user_version` 3; the GET routes 200 (`/api/review/count`, `/api/review/pass/now`, `/api/tray`, `/api/review/pass`); within five minutes the Log's `followups` row says "…; N catch-up questions made" and `state.followups.seeded` is set; the number beside Review is higher by the questions already waiting.
- [ ] **The back-out:** first end any live Review pass that holds an `f:` item ("Finish for now", or `POST /api/review/pass/<id>/move {"move": "end"}`) and Apply or take back any staged answer: the build before reads a stored `f:` key in front through `review_decide.parse_item_key`, which refuses it, so its View would fail while such an item is in front. Then the previous commit and a restart; no restore. What stays: the answers written (1a's tables, which the build before reads), the catch-up rows (waiting, unread by it), `state.followups.seeded`. Rehearsed in Step 2 item 4.
- [ ] **What the owner sees** (spec §22's 1f cell): at the end of his next Review, after the usual items, up to ten cards, "A question about finished work" (the task's name, the day it was finished, six answers, Not sure, Skip for now) and "A question about a dropped task" (five reasons, Not sure, Skip for now); from the next day the catch-up's large tasks first; a question he skips is there again the next day, for up to three weeks. The number beside Review and on the app's icon is higher by the questions waiting (up to ten while the catch-up lasts), and the morning reminder counts them and is sent on a day when only questions wait. Review aloud reads them last and takes "about a day", "a few hours", "no time for it", "not sure", "skip"; "N to look at" includes them; the Claude app's review offers them. Nothing paid runs.

---

## Planner's calls

Decisions the spec left open or stated two ways. Each is built as written; a word from the owner or the lead changes any of them.

1. **The option ids are the stored answer keys** (`under_30`, `hour`, `few_hours`, `day`, `few_days`, `week_plus`, `unsure`; `not_needed`, `someone_else`, `no_time`, `decided_against`, `not_real`, `unsure`), not the research's `took_30m` / `gone_need`: 1a fixed the stored keys (its call 30), one name per answer everywhere. None has a colon or is an existing option's name.
2. **The tray key of an answer is the item key itself** (`f:took:412`). It is unique per task and kind as the row is, `tray.KEY_RE` takes it, and `turns.of_item` reads it as "no task", so only the row that decides it is of the item (spec §4.8.6's fail-safe reading).
3. **`tray.apply` passes `time_bounds`; the record ops stay accepted by name** (the 1a ledger's parked question). Refusing them in `clean_entry` would refuse Review's own answers. `/api/batches/apply` still passes none.
4. **The first small matcher rule ships in 1f, inert** (spec §22's 1f row), so 1t adds only its named rule and its registry entry.
5. **No keyboard key on a follow-up** (research round 1 §3.2): a card has none either, and a digit would join the frozen controller's press keys.
6. **The answers sit in the card, Not sure and Skip for now in the phone's bottom bar**: seven buttons do not fit the bar, and "one thing at the bottom" holds. The lead's look decides it.
7. **Skip for now is a button for Next** (spec §4.8.6: Next is "skip for now"), so the card says what Next means here.
8. **Labels in the tray are History's words of 1a** ("your time: a few hours", "why it went: no time for it"), so the tray, History and the Log say one thing.
9. **The catch-up is seeded by the follow-up job's next run after the deploy**, gated on `stats.time.ask`, and its rows wait for the owner's next day (they are "made today"). The spec's "the thirteen large tasks come in the first two sittings" therefore starts the day after the deploy.
10. **The catch-up's `batch_id` is NULL for every row**, imported or not: the row says "ask this", and the close is read from the task.
11. **An answer staged before its task was reopened is still applied at Apply**: it is his answer about work he did, and the tray does not re-read the queue at Apply. The item reads "settled" meanwhile.
12. **The two new reasons go at the END of `lifecycle.ORDER`**: no task item carries them; any reader that iterates `ORDER` finds them; `REVIEW_ORDER` is untouched.
13. **`review_mcp.GUIDE` is not edited**: `review_start` returns it and the golden walk records it. The skill's text carries the one paragraph instead.
14. **The spoken day is `dates.say_day` of the close day** ("done yesterday", "dropped three days ago", "done November fourth"): the day of the close, not the task's elapsed time, which is never said.
15. **The synonym lists above are the plan's**, small, each phrase one answer only; "two hours" is "a few hours" (the read-back lets him correct it), "half an hour" is "under half an hour".
16. **The skill's paragraph lets the model offer the nearest option and ask**, never answer for him; the matcher's path (Review aloud) does not use the skill.

## Found in the spec

Where the code contradicts the spec, or the spec cannot be built as written for 1f, and what this plan does. The spec is not edited.

1. **"One pattern and one summary branch of `tray`"** (§4.8.9): the tray needs a third edit, `time_bounds` in `apply`, or every staged "how long" answer is skipped at Apply (1a's call 5). Built.
2. **"`turns.py` is not edited"** holds, and so does "a sentence the tables do not take goes to Claude": confirmed in `turns._act` (any `decide` match goes to `review_mcp.decide`, `_risky` asks first only for closes and dismissals), `turns.of_item` (an `f:` key has no digits after its prefix, so only the deciding row is of it) and `turns._item_key`.
3. **"Two generic lines of `walk`"**: confirmed: `plan`'s `entries` and `item_kind`. `_Write.arrive` already hands no member for a key that is not `t:`.
4. **The catch-up covers less than the 1a ledger hopes.** "A close applied within the delay before the job's very first run gets no question; 1f's catch-up covers it": the seed covers large tasks and medium ones of the last 30 days; a small task the draw would have asked about and a drop in that ten-minute window stay unasked. Built as the spec's seed; a known open point.
5. **"A task with two kinds waiting has two items"** (§20): with `took` and `dropped` only, one task cannot be waiting in both (it is done or dropped). The test pins that the key carries the kind; the two-item case is 1t's.
6. **"Why did it go?" has no off switch** (§17: `stats.time.ask` governs the time question only, and 1a makes `dropped` rows whatever it says). Built so; told at the deploy.
7. **The back-out is not "the previous commit and a restart" alone** (§22): the build before cannot draw a live pass whose item in front is an `f:` key. End the pass first (Task 6).
8. **Round 1 of the research** (one item a day, never twice, counted nowhere, an end rule that ignores follow-ups) is replaced by round 2 and D25 / D27; this plan follows round 2 and the spec.
9. **§4.8.8 says "the read-back ('answered: a few hours')"**; the read-back after a decision is `_phrases_join`'s, so it is said "Answered: a few hours." Built so.

## Open for the lead

1. **T6's set-up**: does `python -m factotum assistant "back to review" …` on a copy put the session's front on the pass's cursor as moved by a driver beforehand? Settled by step 2.3 of the rehearsal, free, before the paid turn.
2. **The phone layout of the card** (Planner's call 6): settled by the lead's look at 390 px.
3. **Whether any statement-count pin besides `TYPED_STMTS` / `VOICE_STMTS` sits on Review's path** (§24 (c) 12): settled by Task 1 Step 2's grep and the whole suite.

## After this plan

- **1s, the Stats tab**: reads the answers 1f collects; its "How long did these take?" list answers what three weeks left unanswered.
- **1t, the tag question on Review**: the third kind in `followups.ANSWERS` and `KEY_RE`, the named-option rule, the `kinds` wire field, the kind chips; the same guards as 1f.

## Not in this plan

The tag kind and everything of 1t; the Stats tab's list; a question for a drop or a small close in the window before 1a's first job run; a keyboard key for an answer; a toast on Review; a number of hours as an answer; any change to the seven review tools' schemas or descriptions; a prompt line for Review aloud's model.
