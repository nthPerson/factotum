# The Planned Day, Stage 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One optional planned day per open task, a day with no time that never counts as late. The owner plans from a row, a Review card, the task editor, the add line (`@fri`), a command (`plan 212 fri`), Chat and the Claude app; sees "Planned today" and "Planned earlier" on Today and in the morning brief and a "▸ Thu" mark on every planned row; and chooses Soft or Hard beside every date he sets. A planned task does not fade. A database with no plans answers every Review route and tool, and the brief, byte for byte as before.

**Architecture:** A side table `task_plans` written only by a new batch op `plan` in `batches.apply` (the `tag` op is the model: no `tasks` column, one `changes` row of field `planned`, no `edited_at`, no ripple, never "changed since"). A new read module `factotum/plans.py` holds the fixed sentences, the day check, the reads that put a `planned` key on a row that has a live plan (never on one that has none), and the two predicates Today, the brief and stage 2 share. Readers attach the key at the places C17 names; `relations.annotate` does not. `views.overlay` and the page's `view()` lay a staged `<id>:plan` tray row over the row. `lifecycle.fade_at` answers None for a row that carries `planned` (C6), so every Review and expire path reads its rows through `plans.open_rows`, one statement, so Review's statement pins stay.

**Tech Stack:** Python 3, SQLite (WAL), FastAPI, plain JS in `factotum/web/app.js`, pytest with pytest-xdist, node for the page tests.

**Spec:** `docs/superpowers/specs/2026-11-28-calendar-and-planned-day-design.md`, binding for stage 1: §5 whole; §2 G1, G2, G5 (all but voice), G6, the anti-goals on lateness, Stats and Review; §4 D4, D5, D6, D12 (clearing only on the task page), C1, C5, C6, C7, C8, C9, C11, C15 (the row half: a staged plan drawn at once), C17; §8; §9 stage 1; §10. Recon with file:line: `.superpowers/kept/calendar/recon.md`. Where this plan departs from the spec: "Found in the spec" at the end.

**Ships:** `task_plans`; the `plan` op, its undo, a merge's carry; `plans.py`; the fade rule; Today's two groups; the row mark on Today, Timeline, Projects, Search's open rows and the task page; the brief's section and line; `@day` on the add line; `plan N <day>` / `plan N none`; the op through `stage_changes`, `apply_changes` and a chat turn's proposals; `planned` on the MCP read tools; "Plan for…" on a row and a Review card; Planned and "Clear plan" in the editor; Soft / Hard on the quick due form, the editor, a suggested task's form, the phone's add sheet and the bulk bar; History, Log and tray words.

**Does not ship:** the Calendar tab, `/api/calendar`, `calendar_events` (stage 2); anything spoken: `spoken.TEMPLATES`, `review_mcp.edit`, the matcher, the voice guide (stage 3); the plan in the planner's prompt, the summary's fingerprint, the Notion mirror or Search's filters (non-goals); a plan on an assistant card's page (`cards.BODY_KEYS`, OPEN_POINTS).

**Files that change:** `factotum/db.py` (SCHEMA), `batches.py`, `lifecycle.py` (`fade_at`), `review_queue.py` (four reads), `scheduler.py` (`_open`), `__main__.py` (`_not_migrated`, `review`, `expire`), `stats.py` (three exclusions), `aloud/assist.py` (one SQL condition), `definitions.py` (`GROUPS`, `orders`), `views.py` (`overlay`, `_open_rows`, `_member`, docstrings), `api.py` (`list_tasks`, `get_one`), `brief.py`, `commands.py`, `by_hand.py`, `mcp_server.py`, `chat.py`, `prompts/chat-turn.md`, `skills/factotum-planner/SKILL.md`, `web/app.js`, `web/app.css`; new `factotum/plans.py`; tests named per task; the documents (Task 6).

**Untouched (protected):** `factotum/aloud/turns.py`, `walk.py`, `review_pass.py`, `review_decide.py`, `review_mcp.py`, `spoken.py`, `tray.py`, `relations.py`, `planner.py`, `summary.py`, `notion_mirror.py`, `search.py`; `tests/golden/*`, `tests/frozen/*`, `tests/js/*`, `tests/review_parity.py`, `tests/review_said.py`, `tests/test_review_said.py`, `tests/test_review_walk_parity.py`, `tests/test_golden_rerecording.py`, `tests/test_aloud_page.py`, `tests/aloud_frozen.py`. How a database with no plans answers Review as before: `plans.open_rows` and `plans.attach` add `planned` only to a row that has a live plan, so no row of a plan-less database gains a key; `fade_at` reads the key and nothing else; the two new groups are Today's lists, which no Review route or tool answers; `tray.decides_of` is not edited and answers None for `<id>:plan` (its key is not digits). Proved by the golden walk, the said recording and the differential passing unedited (Task 7 names them), and by `tests/test_planned_today.py::test_with_no_plans_every_reader_answers_as_before` (Task 2).

## Global Constraints

- Work only in a NEW worktree `.worktrees/planned-day` on the branch `planned-day`, made from `main` at `866f23c` or later (Task 0). The main checkout is the LIVE system: never edit it, never run a command against its database, never start a server on port 8750. Every shell command starts with an explicit `cd /home/robert/factotum/.worktrees/planned-day`. Never open, print or copy `.env` or `config/factotum.yaml`; tests read `tests/fixtures/factotum.fixture.yaml`; fixtures use made-up names.
- **The write path.** `task_plans` is written only by `batches._plan_write` (called by the `plan` op and by `merge`) and by `batches._undo_plan`. The op writes no `tasks` column (`edited_at` included), queues no ripple (`ripple._what` already tags no `planned` field: a test, no edit), and its field is in `batches.NOT_CHANGES` and in `aloud/assist.py`'s SQL twin. C5 is checked in the op, the one place every caller passes; the page, the add line and the validators check first only to say it sooner, with the same sentences. Undo and a merge's carry are not new intentions and skip C5.
- **Readers (C17).** `planned` is attached only through `plans.open_rows` or `plans.attach`, called as module attributes (`plans.attach(...)`, never `from .plans import attach`) so one monkeypatch reaches every call. Attached for: `GET /api/tasks`, `GET /api/lists` and `GET /api/tasks/{id}`; Review's items (`review_queue`), hence `/api/review`, the pass and the review tools; `task_get`, `tasks_query`, `tasks_search`; the brief; the nightly expire. Never in `relations.annotate`, `planner.py`, `summary.py`, `notion_mirror.py`. Only an OPEN task is read as planned (C8). A row read as of a batch that is undone is not live (an older build's undo marks the batch and leaves the row).
- **Review's statement pins stay:** `TYPED_STMTS` and `VOICE_STMTS` in `tests/test_assist_api.py` do not move, because `review_queue` reads its open rows with `plans.open_rows` (one statement, the plan read folded in) where it read `SELECT * FROM tasks WHERE status = 'open'`.
- **Words.** The word for a passed plan is "planned earlier"; "overdue", "slipped" and "late" are never said of a plan; "blocked" and "dependency" nowhere. Every fixed sentence is given verbatim in its task and lives in `plans.WORDS`, `brief.PLAN_WORDS`, `mcp_server.PLAN_HELP` or the page's `PLAN_WORD`, each read by a forbidden-words test.
- **Schema:** one additive table; no column on any table (`tests/test_stats_schema.py::test_nothing_was_added_to_tasks` unedited); `PRAGMA user_version` stays 3; no backup step; no config key.
- **Paid:** nothing paid runs in this stage.
- **Tests:** a builder runs only the files its task names, plainly: `cd /home/robert/factotum/.worktrees/planned-day && /home/robert/factotum/.venv/bin/pytest <files> -q -p no:cacheprovider`. The whole suite is the lead's (Tasks 0 and 7): `-rf -n 8`, output in `.superpowers/sdd/2026-11-28-planned-day-1/suite-<n>.txt`, one look before (`ps -eo args | grep "[p]ytest"`), never two at once. A test that fails only in parallel is run again alone and both results are reported. Tests never read `.env` or start a real `claude`. Never a `#` comment inside a continued line.
- **The page:** new code outside the frozen voice controller, each top-level function under its own `// ` line, never code after a `//` on a line, never reading `aloud.` or naming a controller name (`rvSettles`, `RV_SETTLE_MS`, `RV_FREE`, `ALOUD_*`); no `const` or `let` used above its line; others' words through `esc`; typed text in `draft` or the DOM box the existing `typingNow` already counts. Looked at once, by the lead, at the end of Task 5: desktop width and 390 px, light and dark, on a backup-API copy of the database (`sqlite3.Connection.backup`), served from the worktree with `PATH=/usr/bin:/bin .venv/bin/python -m factotum serve --port 8751 --no-scheduler --no-claude`; screenshots with the headless Chromium named at the end of the recon digest.
- Documents and any text holding backticks or `$( )` are written with Write or Edit, never a heredoc. Commit messages: one long plain sentence, a blank line, then exactly `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>`. Commit by path. Never push.
- **Lean regime:** one builder per task at the model named; at most one review per task at the level named, and ONE round: the review's Critical and Important findings go back to the same builder once, with no second review (the owner's instruction, 2026-11-28); ONE whole-stage reviewer and ONE fix pass (Task 7); minor findings go to one end-of-stage list in the ledger `.superpowers/sdd/2026-11-28-planned-day-1/progress.md`, not to a fix round per task.

## Order

Task 0; Task 1; then Tasks 2, 3 and 4 (they share no source file; Task 3 edits no file of Task 4's tests: the brief's words get their own test, and `tests/test_stage4_agent.py` is Task 4's alone), run one after another unless the lead chooses otherwise; Task 5 after 2, 3 and 4 (it reads their names); Task 6 after 5; Task 7 the lead's. A pin either finds in the other's files is reported, not edited.

## Pins that move on purpose

Each named again in its task, its reason written beside it in the test.

| Pin | Where | Edit | Task |
|---|---|---|---|
| `NOT_CHANGES`'s literal | `tests/test_tags_op.py::test_neither_reader_calls_it_changed_since` (`== ("time", "answer", "tags")`) | `("time", "answer", "tags", "planned")`, comment "the planned day, stage 1" | 1 |
| `_not_migrated`'s count | `factotum/__main__.py` `missing[:26]` and its comment | `missing[:27]`, comment gains "the planned day's task_plans" before "then chat_messages.about…"; `tests/test_stats_schema.py::test_not_migrated_names_nineteen` and any test that names the whole list (find by running Task 1's list) | 1 |
| Table-set pins | `tests/test_holding_cards.py`, `tests/test_assist_schema.py`, `tests/test_handoff_schema.py` (find by running them) | gain `task_plans`, lose nothing | 1 |
| Today's groups in the screen parity | `tests/test_screen_parity.py` | a declared `S3 = ("today:planned", "today:planned_earlier")`, below | 2 |
| `screen_lists`' docstring | `views.screen_lists` "[G…5]" | "[G…7]" | 2 |
| The connector's and the skill's `tools/list` | `tests/test_assist_schema.py::test_the_connectors_and_the_skills_tools_list_is_bb3ab54s_byte_for_byte` | below (Task 4) | 4 |
| The skill's version | `skills/factotum-planner/SKILL.md` and `tests/test_stage4_agent.py::test_the_planner_skill_names_the_new_tools_and_phrases` (`2026-11-27`) | the day Task 4 is committed (`date +%F` in the owner's zone), the same string in both; the test's comment says "the planned day moved it on purpose: the skill names the `plan` op" | 4 |

**Pins that must not move:** everything under "Untouched"; `TYPED_STMTS`, `VOICE_STMTS`; `GET /api/tasks`' top-level keys (`tests/test_screen_lists.py::test_tasks_answers_what_it_answered_plus_lists`); `test_nothing_was_added_to_tasks`; the Review-only tool list (31) and every `review_*` tools/list hash; `REVIEW_LABELS`, `REVIEW_ORDER`, `lifecycle.ORDER`; `user_version` 3; every stats figure on `tests/stats_world.py`; the frozen page copies' answers under S1, S2 and the new S3 and P1 declarations.

---

### Task 0: The worktree, the ledger, the baseline   (the lead's)

- [ ] `git -C /home/robert/factotum worktree add .worktrees/planned-day -b planned-day main`; record the base commit in the ledger.
- [ ] The whole suite once on the base (the rules above), its counts in the ledger as the baseline.
- [ ] One look that these exist as named (they drift): `batches.apply`, `_apply_one`, `_merge`, `_tag_op`, `_undo_entries`, `_link_end`, `REF_RE`, `NOT_CHANGES`, `TAG_FIELD`; `lifecycle.fade_at`, `expire`, `review_reasons`; `review_queue.queue`, `items`, `task_item`, `count`; `relations.decorate`; `scheduler.Scheduler._open`, `_expire`; `views.overlay`, `_open_rows`, `_member`, `_grouped`, `screen_lists`, `changed_since`; `definitions.GROUPS`, `orders`, `due_class`, `is_later`; `aloud/assist.py::changed_since`; `stats._people`, `_claude`, `_lived`; `brief.build`, `later_line`; `commands.parse`, `parse_add`, `_date_at`, `_SECOND`; `by_hand.add`, `preview`; `mcp_server.STAGE_OPS`, `OPS_HELP`, `_validate_changes`, `ROWS_PER_OP`, `task_get`, `tasks_query`, `tasks_search`; `chat.CHAT_OPS`, `_clean_proposals`; `app.js` `view`, `stageExtra`, `stageDue`, `dueForm`, `wireDue`, `actionsHtml`, `editorHtml`, `edDue`, `editRefresh`, `taskItemHtml`, `chipsHtml`, `stageKey`, `changeWords`, `fieldSaid`, `addPreviewHtml`, `bulkBarHtml`, `shortBar`, the suggested task's form (`sg-hard-`), the phone sheet (`sheet-date`), `ui`.

---

### Task 1: The table, `plans.py`, the `plan` op and its undo, the merge's carry, the fade rule, Stats left alone   (builder: opus · review: opus)

Read first: `docs/conventions/core.md` (batches and undo, the whitelists), `docs/conventions/review.md` (the protected paths, the statement pins), the `tag` op in `batches.py` end to end. The reviewer checks four things: no path writes `task_plans` but the three functions named; undo restores only what the batch wrote; a database with no plans reads, fades and counts exactly as before; no Stats figure moves.

**Files:** Create `factotum/plans.py`, `tests/test_plans_op.py`. Modify `factotum/db.py` (SCHEMA, after `stats_publishes`), `batches.py`, `lifecycle.py` (`fade_at`), `review_queue.py` (`queue`, `items`, `task_item`, `count`), `scheduler.py` (`_open`), `__main__.py` (`_not_migrated`; the `review` and `expire` commands read `plans.open_rows(conn)`), `stats.py`, `aloud/assist.py` (`changed_since`'s SQL). Edit the Task 1 pins of the table.

**Interfaces.** Consumes nothing new. Produces:

```sql
CREATE TABLE IF NOT EXISTS task_plans (            -- a task's planned day, one row per task that has one (the planned day, stage 1; written only by batches' plan op)
  task_id INTEGER PRIMARY KEY REFERENCES tasks(id), day TEXT NOT NULL, set_at TEXT NOT NULL, batch_id INTEGER
);
```

```python
# plans.py: reads only; imports db (rows) and definitions; never batches
FIELD = "planned"                  # changes.field of the op, and the row key
SUFFIX = ":plan"                   # the tray key is f"{task_id}{SUFFIX}"
MAX_AHEAD = 366                    # days after today a plan may be
PAST = "A plan is for today or a later day."
FAR = "A plan is at most a year ahead."
SHAPE = "a plan's day is a date written YYYY-MM-DD, or null to clear it"
CLOSED = "Task-{tid} is {status}; a plan is for an open task"
WORDS = {"past": PAST, "far": FAR}                 # the page's PLAN_WORD.past / .far are held equal to these (Task 5)
def problem(day, today: date) -> str | None        # None for an ISO day from today to today + MAX_AHEAD; SHAPE for anything not a str that
                                                   # date.fromisoformat reads as YYYY-MM-DD (exactly 10 characters); PAST; FAR. A None day is the caller's (a clear)
def live_day(conn, task_id: int) -> str | None     # the task's live plan whatever its status: its row, its batch not undone (LEFT JOIN batches)
def of(conn, ids=None) -> dict[int, str]           # live plans of OPEN tasks, one SELECT (ids: a JSON list through json_each)
def attach(conn, rows: list[dict]) -> list[dict]   # in place: a row whose status is open and that has a live plan gains row[FIELD]; no other
                                                   # row gains a key; one SELECT (none for an empty list); returns rows
def open_rows(conn, task_id: int | None = None, ordered: bool = False) -> list[dict]
    # what SELECT * FROM tasks WHERE status = 'open' [AND id = ?] [ORDER BY COALESCE(due, '9999'), id] gives, each row with FIELD only when it
    # has a live plan, in ONE statement: SELECT t.*, (SELECT p.day FROM task_plans p LEFT JOIN batches b ON b.id = p.batch_id
    # WHERE p.task_id = t.id AND b.undone_at IS NULL) AS "__plan" FROM tasks t …; "__plan" popped from every row
def group_of(t: dict, dc: str, today: date) -> str | None
    # "planned_today" | "planned_earlier" | None: None unless t is open, t[FIELD] is a str and dc (definitions.due_class) is not "overdue" or
    # "today" (C: a row under Overdue or Due today is not repeated); then today's ISO → planned_today, an earlier one → planned_earlier
def not_on_a_day(t: dict, today: date) -> bool     # open, no FIELD, not definitions.is_later: stage 2's "Not on a day yet"
```

```python
# batches.py
OPS |= {"plan"}                        # not SETTABLE, not CREATABLE, not RECORD_OPS; in mcp_server.STAGE_OPS and chat.CHAT_OPS (Task 4)
PLAN_FIELD = plans.FIELD
NOT_CHANGES = RECORD_FIELDS + (TAG_FIELD, PLAN_FIELD)          # assist.changed_since's SQL becomes NOT IN ('time', 'answer', 'tags', 'planned')
PLAN_CHANGED = "Task-{tid}: its plan was changed after this batch; left as it is"
NO_PLAN_TASK = "a plan needs task_id: a task id, or the ref of a create earlier in this batch"
def _plan_op(conn, cur, ch: dict, batch_id: int, today: date, undo: list, skipped: list, refs: dict) -> bool
def _plan_write(cur, task_id: int, day: str | None, batch_id: int, undo: list) -> bool
def _undo_plan(conn, u: dict, skipped: list) -> int
```

- **The op** `{"op": "plan", "task_id": N | "<ref>", "fields": {"day": "YYYY-MM-DD" | null}}`, dispatched in `apply` beside `tag` (`elif op == "plan": applied += _plan_op(..., refs)`). The task: `_link_end(ch.get("task_id"), refs)[0]` (an int, a digit string, or a create's ref in this batch), else skipped `NO_PLAN_TASK`; no row: "no such task"; not open: `plans.CLOSED`; `fields` not a dict holding the key `day`, or a day neither None nor a str: `plans.SHAPE`; a day `plans.problem` refuses: that sentence. Then `_plan_write`.
- **`_plan_write`** (the one writer): reads the raw row (`SELECT day, set_at, batch_id FROM task_plans WHERE task_id = ?`) and `plans.live_day`; when the live day equals `day` (a clear of no plan included) it writes nothing and returns False. Else `DELETE` (day None) or `INSERT OR REPLACE (task_id, day, set_at = now_iso(), batch_id)`, ONE `changes` row (`field` `planned`, `old` the live day as JSON or null, `new` the day or null), and the undo entry `{"task_id": tid, "plan": {"old": [day, set_at, batch_id] of the raw row or None, "new": day}, "batch_id": batch_id}`. No `tasks` column.
- **Undo** (`_undo_entries`: `elif "plan" in u: restored += _undo_plan(conn, u, skipped); continue`, before the `"field" in u` branch): the raw row now must be this batch's write (`new` None and no row, or a row whose `day` is `new` and `batch_id` is the entry's), else skipped with `PLAN_CHANGED`; then `old` None → DELETE, else `INSERT OR REPLACE` the old three values. Not checked against C5 (it restores what was). Malformed → `UNKNOWN_UNDO`.
- **Merge (C8):** in `_merge`, after the due carry: `if plans.live_day(conn, goes) and not plans.live_day(conn, keep): _plan_write(cur, keep, <the duplicate's day>, batch_id, undo)`. The duplicate's row stays as its record. No C5 check.
- **C6:** `lifecycle.fade_at` begins `if task.get("planned"): return None` (its docstring: "a task with a plan has no fade day (C6): it neither fades nor is offered as fading while the plan stands"). `last_call_at` is not touched. Every path that fades or offers "fading" reads its rows through `plans.open_rows`: `review_queue.queue` (when it reads its own rows), `items`, `task_item` (`task_id=`), `count`; `scheduler.Scheduler._open`; `__main__`'s `review` and `expire`. `relations.decorate` needs nothing: its callers pass rows that already carry the key. `planner.py`'s `review_n` is left (non-goal; OPEN_POINTS).
- **Stats (C9 and the anti-goal):** `stats._people` and `stats._claude` skip `c["field"] in (TAG_FIELD, PLAN_FIELD)` where they skip `TAG_FIELD`; `stats._lived`'s `applies` leaves out a batch whose every `changes` row has field `planned` (a plan-only Apply is no Apply of the task list). Any other panel the stats test below finds moved leaves `PLAN_FIELD` out the same way; the builder names it in the report. `KEPT_CHANGE_FIELDS` is not widened.

- [ ] **Step 1: Write the failing tests** in `tests/test_plans_op.py` (a fixture DB from `init_db`, made-up task names, `TODAY = date(2026, 11, 26)` passed as `today`):
  - `test_the_op_writes_the_row_and_one_change_and_no_task_column`: plan Task-5 for `2026-11-27`: `plans.of(conn) == {5: "2026-11-27"}`; one `changes` row `("planned", None, "2026-11-27")` as JSON; `edited_at` unchanged; `notion_mirror._pending(conn, False)` as before; `res["ripple_queued"] == []` for a task that has a `waits_on` link.
  - `test_the_day_is_checked_in_the_op`: `TODAY` and `TODAY + 366` apply; `TODAY - 1` skipped with `"A plan is for today or a later day."`; `TODAY + 367` with `"A plan is at most a year ahead."`; `"2026-13-01"`, `"thu"`, `"2026-12-3"`, `5`, a missing `day` key each with `plans.SHAPE`.
  - `test_only_an_open_task_takes_a_plan_and_a_closed_one_keeps_its_own`: a plan, then `done`: the row stays, `plans.of` is `{}`, `plans.attach` adds nothing; a plan on the closed task is skipped with `"Task-5 is done; a plan is for an open task"`; `reopen`: `plans.of(conn) == {5: …}` again.
  - `test_the_same_day_or_a_clear_of_nothing_writes_no_batch` (`batch_id is None`).
  - `test_undo_restores_the_day_it_replaced_and_skips_a_plan_changed_since`: plan A then plan B; undo B → A's day, set_at and batch id back; plan C over B's undo, then undo of A's batch skipped with `"Task-5: its plan was changed after this batch; left as it is"` and the batch stays not undone.
  - `test_undo_of_a_clear_brings_a_passed_plan_back` (the restored day is before `TODAY`: no refusal).
  - `test_a_create_and_its_plan_travel_in_one_batch_and_one_undo`: `[{"op": "create", "fields": {"name": "Draft the poster", "ref": "new"}}, {"op": "plan", "task_id": "new", "fields": {"day": "2026-11-28"}}]` → one batch, `plans.of` names the new id; undo → the task dropped (`closed_by` `undo`) and no `task_plans` row.
  - `test_a_merge_carries_the_duplicates_plan_to_a_survivor_with_none`, `test_a_merge_keeps_the_survivors_own_plan`; undo of the carrying merge removes the survivor's row.
  - `test_an_older_builds_undo_leaves_a_row_that_is_not_live` (set `batches.undone_at` by hand: `plans.of`, `live_day`, `attach`, `open_rows` read no plan).
  - `test_neither_reader_calls_it_changed_since`: as the tags test: `views.changed_since` (both `compared_only`) has no `planned`; `aloud.assist.changed_since(conn, tid, add_batch)` is False after a plan batch and True after a rename; the SQL's `NOT IN (…)` equals `batches.NOT_CHANGES == ("time", "answer", "tags", "planned")`.
  - `test_a_plan_row_in_the_tray_decides_nothing_and_applies`: `tray.decides_of("7:plan", {"task_id": 7, "op": "plan", "fields": {"day": "2026-11-27"}}) is None`; `tray.write(conn, [{"put": "7:plan", "entry": …}], "page")` then `tray.apply(conn, cfg, TODAY)` writes it.
  - `test_a_planned_task_neither_fades_nor_is_warned_and_clearing_restores_both` (Review Focus 1): an undated backlog task quiet for 30 days and offered 10 days ago: with a plan (today's, then a passed one) `lifecycle.expire(plans.open_rows(conn), TODAY, cfg) == []`, `"fading" not in` its `review_queue.items(...)` reasons, `review_queue.count` is one less than without, `relations.decorate`'s `fade_at` is None; after a clear, expire answers `faded` and items say `fading`. A hard date past its last call with a plan still lapses.
  - `test_with_no_plans_review_reads_as_before`: on the same world without a plan, `review_queue.items`, `count` and `lifecycle.expire` answer equal JSON with `plans.open_rows` monkeypatched to the old `rows(conn, "SELECT * FROM tasks WHERE status = 'open'")`.
  - `test_a_passed_plan_leaves_due_class_and_the_score_as_they_were` (a soft-dated and a hard-dated task, each with a plan three days back: `definitions.due_class` and `relations.scored`'s score and reasons equal to the same rows without `planned`).
  - `test_a_plan_moves_no_stats_figure`: `stats_world.build`; `stats.run` for the parameter sets of `tests/test_stats_tags.py::test_with_no_tags_every_figure_is_as_before`; then three plan-only batches through `stats_world._act` (source `ui`, `cause={"applied_by": "page"}`: a plan, a passed plan restored by an undo, a clear); `stats.run` again: every panel equal.
  - `test_only_batches_writes_task_plans` (a scan as `tests/test_tags_review_guards.py::test_only_batches_writes_task_tags`: `INSERT|UPDATE|DELETE … task_plans` only in `factotum/batches.py`) and `test_no_review_module_names_task_plans` (`review_*.py`, `walk.py`, `followups.py`, `aloud/turns.py`, `aloud/match.py`).
  - `test_the_fixed_sentences_pass_the_forbidden_words` (`plans.WORDS`, `CLOSED`, `SHAPE`, `PLAN_CHANGED`: no "overdue", "slipped", "late", "blocked", "dependency").
- [ ] **Step 2: Run them and see them fail:** `cd /home/robert/factotum/.worktrees/planned-day && /home/robert/factotum/.venv/bin/pytest tests/test_plans_op.py -q -p no:cacheprovider`.
- [ ] **Step 3: Implement** as above; edit the Task 1 pins.
- [ ] **Step 4: Run** `tests/test_plans_op.py tests/test_tags_op.py tests/test_tags_review_guards.py tests/test_task_time.py tests/test_review_followups.py tests/test_review_later.py tests/test_lists_robust.py tests/test_stats_schema.py tests/test_stats_tags.py tests/test_stats_engine.py tests/test_holding_cards.py tests/test_assist_schema.py tests/test_handoff_schema.py tests/test_outside_schema.py tests/test_assist_api.py tests/test_review_walk_parity.py tests/test_review_said.py tests/test_core.py tests/test_stage4_derived.py tests/test_top_rank.py` and see them pass (`TYPED_STMTS`, `VOICE_STMTS` unmoved).
- [ ] **Step 5: Commit** by path.

---

### Task 2: Today's two groups, the overlay, the page's readers, the declared differences   (builder: opus · review: opus)

Read first: `docs/conventions/core.md` (the `overlay` twin, S2, Ruling 16 and 18), `tests/test_screen_parity.py`, `tests/test_as_applied_parity.py`. The reviewer checks: with no plans every group, every row and every route answer is what the frozen page and the old route gave; a planned row appears once on Today; a staged plan is laid over and taken off.

**Files:** Create `tests/test_planned_today.py`. Modify `factotum/definitions.py`, `views.py`, `api.py` (`list_tasks`, `get_one`), `tests/test_screen_parity.py`, `tests/test_as_applied_parity.py` (a test added; the frozen copy untouched).

**Interfaces.** Consumes `plans.FIELD`, `SUFFIX`, `attach`, `open_rows`, `group_of`. Produces:

```python
# definitions.GROUPS: two entries after "today:today", in this order
{"key": "today:planned", "tab": "today", "title": "Planned today", "cls": "", "members": "planned_today", "order": "important"},
{"key": "today:planned_earlier", "tab": "today", "title": "Planned earlier", "cls": "", "members": "planned_earlier", "order": "planned"},
# definitions.orders(cfg) gains
"planned": lambda t: (t.get("planned") or "", ds(t), t["id"]),       # oldest plan first
```

- **`views._member`:** `if rule in ("planned_today", "planned_earlier"): return plans.group_of(t, dc, today) == rule`. Later rows are already out of Today's groups (`screen_lists`), so Later still hides a planned task (C7).
- **`views._open_rows`:** `plans.open_rows(conn, ordered=True)` for its task read, the reminders read as now.
- **`views.overlay`** (and its docstring): `plan = staged.get(f"{tid}{plans.SUFFIX}")` joins the early-continue test (`… and plan is None`); after the `lt` update and before the decision's fields: when `plan.get("op") == "plan"`, `day = _fields(plan).get("day")`: None → `v.pop("planned", None)`; a str that fullmatches `\d{4}-\d{2}-\d{2}` → `v["planned"] = day`; anything else → nothing. The page's `view()` does the same (Task 5).
- **`api.list_tasks`:** `relations.decorate(conn, plans.attach(conn, rows(…)), today, ecfg)`. **`api.get_one`:** `plans.attach(conn, [t])` before `relations.decorate` (a closed task gains nothing). Search's open rows on the page are `GET /api/tasks`' rows, so `search.py` is not touched.
- **The declared differences.** In `tests/test_screen_parity.py`, beside S1: `S3 = ("today:planned", "today:planned_earlier")` with the comment "S3 (the planned day, stage 1, design §5.4): two Today groups the frozen page never drew; on a world with no plans both are empty for every link view, and every other group is the frozen page's". Every set comparison of new group keys against old subtracts S3 (`set(ng) - set(S1) - set(S3)`), line 130's key list leaves S3 out, and `_parity` asserts `ng[k]["ids"] == []` for each k in S3. `test_the_world_reaches_every_group` loops over `GROUPS` less S3 and asserts S3's groups empty. In `tests/test_as_applied_parity.py`: `test_p1_a_staged_plan_is_the_one_declared_difference` (below).

- [ ] **Step 1: Write the failing tests** (`tests/test_planned_today.py`, `D` and the helpers of `tests/test_screen_lists.py`):
  - `test_planned_today_and_planned_earlier_in_order`: Today's keys for both link views are `overdue, today, planned, planned_earlier, tomorrow, starting, week`; titles "Planned today" and "Planned earlier"; Planned earlier oldest plan first.
  - `test_a_row_due_today_or_overdue_is_not_repeated` (Review Focus 2): a task due today and planned today is in `today:today` only; an overdue firm one planned earlier in `today:overdue` only; a soft-dated task whose date passed (Review's, not Today's) and is planned today is in `today:planned`.
  - `test_later_hides_a_planned_task_from_today` (in `later_only`, in no Today group).
  - `test_a_staged_plan_moves_its_row_and_a_staged_clear_takes_it_out`: a `<id>:plan` tray row for today puts the task in `today:planned` before Apply; a staged `day: null` over a stored plan takes it out; `screen_lists(..., keep_rows=True)["rows"]` carries `planned` accordingly.
  - `test_overlay_lays_a_plan_only_from_a_plan_op_and_an_iso_day` (a `set` under `<id>:plan`, a day `"fri"`, a day `5`: no change; no `<id>:plan`: the row returned has no `planned` key).
  - `test_with_no_plans_every_reader_answers_as_before`: on `screen_helpers.world_client`, `GET /api/tasks?status=open` (less `lists`), `GET /api/lists` (less the S3 groups, which are empty), `GET /api/tasks/{id}?peek=1` for an open and a closed task, `GET /api/review`, and `GET /api/review/pass` after one `POST /api/review/pass` answer `json.dumps`-equal to the same calls with `plans.attach` and `plans.open_rows` monkeypatched to read no plan.
  - `test_a_planned_task_gains_exactly_one_key_everywhere`: plan one open task of that world; each answer above equals the plan-less one but for that task's row(s), which equal the old row plus `planned` (and `fade_at` None where it had one).
  - `test_p1_a_staged_plan_is_the_one_declared_difference` (in `tests/test_as_applied_parity.py`, the docstring naming P1): the frozen `view()` and `views.overlay` on hand-built rows and a tray holding `<id>:plan` rows agree on every `FIELDS` key and `REL_KEYS`; only `overlay` sets or removes `planned`; with no `:plan` key the new rows carry no `planned` key the base rows lack.
- [ ] **Step 2: Run** `tests/test_planned_today.py` and see them fail.
- [ ] **Step 3: Implement;** edit the parity tests as declared.
- [ ] **Step 4: Run** `tests/test_planned_today.py tests/test_plans_op.py tests/test_screen_lists.py tests/test_screen_parity.py tests/test_as_applied_parity.py tests/test_lists_robust.py tests/test_due_day.py tests/test_owners_day.py tests/test_top_rank.py tests/test_tasks_query_views.py tests/test_review_walk_parity.py tests/test_review_said.py tests/test_assist_api.py tests/test_search_edit_page.py`.
- [ ] **Step 5: Commit** by path.

---

### Task 3: The brief, the command, the add line   (builder: sonnet · review: sonnet)

Read first: `docs/conventions/core.md` (the add line bullets), `commands.parse_add`'s docstring.

**Files:** Create `tests/test_planned_brief.py`, `tests/test_planned_add.py`. Modify `factotum/brief.py`, `commands.py`, `by_hand.py`.

**Interfaces.** Consumes `plans.open_rows`, `group_of`, `problem`, `PAST`, `FAR`. Produces:

```python
# brief.py
PLAN_WORDS = {"title": "Planned today", "earlier": "{n} planned earlier and still open.", "earlier_1": "One planned earlier and still open."}
def earlier_line(n: int) -> str          # "One planned earlier and still open." for 1, else "{n}…" with n as spoken._cap(spoken.count_words(n))
# commands.py
VERBS["plan"] = "plan"
_SECOND["plan"] = "a second plan"
# parse_add's answer gains "plan": "YYYY-MM-DD" | None, and a part {"kind": "plan", "words": "@thu", "value": iso,
#   "label": f"▸ {d:%a %b} {d.day}", "legend": "is the planned day"}
```

- **The brief:** its open rows are `plans.open_rows(conn)` (so its Review count agrees with Review's, C6). `planned_today = by_score(t for t in open_tasks if not later(t) and plans.group_of(t, cls(t), today) == "planned_today")`; `n_earlier` counts the same with `"planned_earlier"`. Right after `section("Top", …)`: `section(PLAN_WORDS["title"], [row(t) for t in planned_today] + ([(earlier_line(n_earlier), "")] if n_earlier else []))`. With neither, `section` prints nothing (no `empty`), so the brief is byte for byte as before. The subject, the summary and the planner are not touched.
- **The command:** `plan 212 fri`, `plan Task-212 to fri`, `plan 212 213 tomorrow` → `{"task_id": n, "op": "plan", "fields": {"day": iso}}` each; `plan 212 none` → `"day": None`; no day, or words `resolve_when` cannot read → None (not a command: "plan my week" still goes to Chat). A past day is returned as the change; the op refuses it at Apply and the page before staging (Task 5). The module docstring gains `plan 212 fri -> planned for Friday (plan 212 none clears it)`.
- **The add line (C11):** in `parse_add`'s anywhere loop, a token starting with `@` is a plan candidate when what follows the `@` (lower case) is a day word of `_DAY_WORDS` or `_ISO_DAY`, or is `next` with the next token a weekday or `week`, or is a month word with the next token one or two digits (the two phrases `_date_at` reads after `by`); a two-token phrase registers both indexes in `anywhere` for one candidate dict, and `cands` takes the distinct dicts (`list({id(c): c for c in anywhere.values()}.values())`). Anything else starting with `@`, a bare `@`, and an address (`@` not first) are no candidate and stay in the name, unrefused. The plan block follows the due block: a second → `refuse(c, _SECOND["plan"])`; `resolve_when` None or ValueError → `"{words} is not a date"`; `plans.problem` → refused with its sentence lower-cased at the start and without its full stop (`"a plan is for today or a later day; kept in the name"`); else `plan = iso` and the part above. `by_hand.add` (text path only): when `pv["plan"]`, the create's fields get `"ref": "new"` and the batch is `[create, {"op": "plan", "task_id": "new", "fields": {"day": pv["plan"]}}]`, one `ui` batch; its answer's shape is unchanged.

- [ ] **Step 1: Write the failing tests.**
  - `tests/test_planned_brief.py`: `test_with_no_plans_the_brief_is_byte_for_byte_as_before` (`brief.py` at the base commit loaded beside today's as `tests/test_stats_tags.py::_engine_before` loads `stats.py`; the world of `tests/test_brief_summary.py`; `subject`, `text`, `html` equal); `test_planned_today_follows_top_with_the_earlier_line` (the text holds, in order, `"Top"`, `"Planned today"`, `"  Task-N …"` and `"  Two planned earlier and still open."`; with one: `"One planned earlier and still open."`; only passed plans: the section holds the line alone); `test_a_task_due_today_and_planned_today_is_listed_once` (under "Due today"); `test_a_later_task_is_not_listed`; `test_the_foot_counts_as_review_does_with_a_planned_fading_task`; `test_every_plan_word_passes_the_forbidden_words` (`PLAN_WORDS`, `earlier_line(1)`, `(2)`, `(12)`: no "overdue", "slipped", "late", "blocked", "dependency").
  - `tests/test_planned_add.py` (Review Focus 3): `test_plan_command_sets_and_clears` (the cases above on `today = date(2026, 11, 25)`, a Wednesday, with exact ISO days); `test_plan_fri_at_the_end_still_means_due` (`add Call the lab plan fri`: due Friday, "plan" in the name, no plan); `test_the_add_line_reads_an_at_day_anywhere` (`add Email the lab the dataset @thu #hardware ~S`: name "Email the lab the dataset", plan Thursday, project, effort; `add Pay the fee @dec 10`; `add Call the office @next fri`; `add Draft it fri @thu`: due Friday, plan Thursday); `test_an_address_a_bare_at_and_another_word_stay_in_the_name` (`add Ask dana@example.org about the form @fri`, `add Meet @ the library`, `add Lunch @noon`: names as typed but the plan, no refusal); `test_a_past_day_and_a_second_plan_are_refused_and_kept` (`@2026-11-01`: refused "a plan is for today or a later day; kept in the name", the token in the name; `@thu @fri`: "a second plan; kept in the name"); `test_an_add_with_a_plan_is_one_batch_and_one_undo` (Review Focus 4: `by_hand.add` → one batch with `created` and `planned` changes; undo → the task dropped, no plan row).
- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_planned_brief.py tests/test_planned_add.py tests/test_brief_summary.py tests/test_core.py tests/test_stage1.py tests/test_stage6.py tests/test_phase9.py tests/test_due_day.py tests/test_publish_stale.py tests/test_plans_op.py`.
- [ ] **Step 5: Commit** by path.

---

### Task 4: Connectors, the skill and Chat, the read tools   (builder: sonnet · review: sonnet)

Read first: `docs/conventions/core.md` (the validator is the check; `tools/list` pins).

**Files:** Create `tests/test_planned_connectors.py`. Modify `factotum/mcp_server.py`, `chat.py`, `prompts/chat-turn.md`, `skills/factotum-planner/SKILL.md`, `tests/test_assist_schema.py`, `tests/test_stage4_agent.py`.

**Interfaces.** Consumes `plans.problem`, `attach`, `of`, `CLOSED`. Produces:

```python
# mcp_server.py
STAGE_OPS |= {"plan"}                      # CHANGES_SCHEMA's enum is sorted(STAGE_OPS), so it gains "plan"
ROWS_PER_OP["plan"] = 1
PLAN_HELP = ("plan (fields: day = YYYY-MM-DD, today or a later day at most a year ahead: the day the user means to work on the task, "
             "never a deadline, so a plan never makes a task late; null clears it; task_id may be an earlier create's ref), ")
# OPS_HELP is the old text with PLAN_HELP inserted once, right before "done / drop (fields: optional outcome"
# chat.py
CHAT_OPS |= {"plan"}
```

- **`_validate_changes`:** a `plan` branch placed with link and merge (before the integer-only `task_id` rule): `task_end(i, "task_id", tid, True)`; an existing task not open → `f"#{i}: Task-{tid} is not open ({status})"`; no `day` key in fields → `f"#{i}: plan needs fields.day, YYYY-MM-DD or null"`; a day `plans.problem(day, ctx.today)` refuses → `f"#{i}: {why}"`; kept `{"task_id": tid, "op": "plan", "fields": {"day": day}}`.
- **The read tools:** `task_get`: `plans.attach(ctx.conn, [t])` before `relations.scored`. `tasks_query`: `plans.attach(ctx.conn, ts)` after the reads; a row gets `row["planned"]` only when `t` has it. `tasks_search`: `pl = plans.of(ctx.conn, ids of the results)`; a row of an open task with a plan gets `"planned"`. No tool description changes.
- **Chat:** `_clean_proposals`' `plan` branch after the task exists: not open → `f"{label}: Task-{tid} is not open"`; no `day` key or `plans.problem(day, definitions.today(cfg))` → `f"{label}: {why}"` (the missing key: `"plan needs fields.day"`); `f = {"day": day}`, kept as the other task ops are.
- **The prompt and the skill, one plain sentence each.** `prompts/chat-turn.md`, after the `add_reminder` bullet: "- `plan` fields: `day` (ISO date, today or later, at most a year ahead): the day the user means to work on the task, never a deadline, so it never makes the task late; `null` clears it." `SKILL.md`: the version line, and a row in the "Asked | Stage" table after "later / not now": "| I'll do it on `<day>` / plan it for `<day>` | `{"op": "plan", "fields": {"day": "YYYY-MM-DD"}}` (the day he means to work on it, never late; `null` clears it; leave `due` alone) |".
- **The `tools/list` pin moves on purpose.** In `test_the_connectors_and_the_skills_tools_list_is_bb3ab54s_byte_for_byte`: before the byte compare, `stage_changes` (and, in apply mode, `apply_changes`) are cut from both lists with `_without_tool`; then for each the new entry equals the old one but for exactly two things, asserted: `new["description"].replace(M.PLAN_HELP, "", 1) == old["description"]` and the `op` enum is `sorted(old_enum + ["plan"])`. The comment: "the planned day, stage 1, added the `plan` op on purpose: these two entries differ by PLAN_HELP and the enum's `plan` alone; never loosened further."

- [ ] **Step 1: Write the failing tests** in `tests/test_planned_connectors.py`: `test_the_validator_takes_a_plan_and_refuses_what_the_op_would` (today, today + 366, null, a create's ref in the same call; a past day `"#0: A plan is for today or a later day."`, a far day, `"fri"`, no `day`, a closed task, `True` as `task_id`); `test_stage_changes_then_the_trays_apply_writes_the_plan` (through `ctx.writer`, the proposal applied by `api` as today); `test_apply_changes_counts_one_row_a_plan` (`_rows_written`); `test_a_chat_proposal_takes_a_plan_and_refuses_a_past_day`; `test_the_read_tools_carry_planned_only_for_a_planned_open_task` (`task_get`, `tasks_query`, `tasks_search`: the planned open task has `planned`, an unplanned one and a closed planned one have no such key); `test_plan_help_passes_the_forbidden_words`. Edit the two pins (the table).
- [ ] **Step 2: Run** them and see them fail.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_planned_connectors.py tests/test_assist_schema.py tests/test_stage4_agent.py tests/test_review_fixes_a.py tests/test_review_fixes_c.py tests/test_search_edit_chat.py tests/test_tasks_query_views.py tests/test_mcp_assist.py tests/test_tags_op.py tests/test_review_followups_tag.py tests/test_phase4.py tests/test_plans_op.py`.
- [ ] **Step 5: Commit** by path.

---

### Task 5: The page   (builder: opus · review: opus)

Read first: `docs/conventions/page.md` whole, the voice controller rules in `docs/conventions/review.md` ("The settle guard…"). Then the lead's look (Global Constraints). The reviewer checks: the frozen controller and its glue untouched (`tests/test_aloud_page_parity.py` unedited and green); a date typed in an open form survives the Soft / Hard press; nothing stages a past or far day; every new word through `esc` where it is someone else's.

**Files:** Create `tests/test_planned_page.py`. Modify `factotum/web/app.js`, `web/app.css`.

**Interfaces.** Consumes `plans.PAST`, `FAR`, `SUFFIX`, the row key `planned`, the op `plan`, `parse_add`'s part kind `plan`, the command change shape. Produces (stage 2's pop-up reuses `planPickHtml`, `wirePlan`, `stagePlan`, `planRefusal`):

```js
const PLAN_WORD = { planFor: 'Plan for…', move: 'Move plan…', clear: 'Clear plan', planned: 'Planned', today: 'Today', tomorrow: 'Tomorrow',
  past: 'A plan is for today or a later day.', far: 'A plan is at most a year ahead.', staged: 'Plan staged · press Apply in the tray to save it',
  cleared: 'its plan cleared', plannedFor: 'planned for {day}', earlier: 'planned {day}', soft: 'Soft', hard: 'Hard',
  softDate: 'Soft date', hardDeadline: 'Hard deadline', keepEach: 'each keeps its own' };
function planRefusal(day)                 // '' or PLAN_WORD.past / .far, against TODAY() and TODAY() + 366 days
function planWords(day)                   // {text, passed}: '▸ today'; '▸ Thu' for 1 to 6 days ahead; '▸ Dec 10' from 7; passed: '▸ planned Tue' within
                                          // 6 days back, else '▸ planned Nov 20'
function planChipHtml(x)                  // '' without x.planned; else <span class="chip plan[ past][ staged]" title="Planned for Thu Dec 3">…</span>, not clickable
function stagePlan(id, day, quiet = false)        // planRefusal → toast it, stage nothing; else stageExtra(id + ':plan', id, 'plan', {day},
                                                  // day ? PLAN_WORD.plannedFor with dayWords(day) : PLAN_WORD.cleared, {}, quiet); not quiet: toast PLAN_WORD.staged
function planPickHtml(id)                 // Today, Tomorrow, the next five day names (data-plan-day="<iso>"), a date box (min today, max today + 366), Cancel
function planFormHtml(id, current)        // staged: its chip + Undo; ui.planOpen === id: planPickHtml; else one button: PLAN_WORD.planFor, or
                                          // "▸ Thu · Move plan…" with a current plan. No Clear here (D12)
function wirePlan(root)                   // data-plan-open / -day / -set (the date box) / -cancel / -undo; ui.planOpen; stagePlan
function edPlan(id, el)                   // the editor's Planned field, as edDue: the server's day again takes the key out
```

- **`view()`** reads `staged.get(t.id + ':plan')` as `views.overlay` does (Task 2): it joins the early return; when its op is `plan`, a `day` matching `/^\d{4}-\d{2}-\d{2}$/` sets `v.planned`, null deletes it.
- **`dayWords(iso)`** does not exist on the page today (Task 0's look): Task 5 adds it under its own `// ` line beside the plan code, answering "Thu Dec 3" for an ISO day (weekday, month, day, no year), unless the builder finds an existing helper that gives exactly that, which it then uses and names in its report.
- **Words of the op:** `stageKey`: `if (c.op === 'plan') return id + ':plan';` (before `if (suffix)`); `changeWords`: plan → `PLAN_WORD.plannedFor` with `dayWords(day)` ("planned for Thu Dec 3") or `PLAN_WORD.cleared`; `fieldSaid`: `if (c.field === 'planned') return v ? 'planned for ' + dayWords(v) : PLAN_WORD.cleared;`, so History reads "Planned for Thu Dec 3." / "Its plan cleared." and the Log and its digest the same. The tray's row shows the entry's label. The command handler sends a change whose op is `plan` to `stagePlan(c.task_id, (c.fields || {}).day)` instead of `stageChange`. `addPreviewHtml` gives a part of kind `plan` the class `plan`.
- **The mark:** `chipsHtml` gains `planChipHtml(x)` right after the due chip, so Today, Timeline, Projects, Search's open rows and the task page draw it; `wireDueChips` is not given it (§5.4: the due chip's click-to-cycle stays the only chip that acts).
- **Plan for… on a row and a card:** `actionsHtml`: `${dueForm(x.id, x.due, x.hard)}${planFormHtml(x.id, x.planned)}`; `taskItemHtml`'s extras row: `${dueForm(x.id, x.due, x.hard)}${planFormHtml(x.id, x.planned)}${reminderForm(x.id)}`. `wirePlan(panel)` beside `wireDue(panel)`. The card's form is wired like the due and reminder forms beside it, not through `data-opt` (it decides nothing and goes through no `review_decide` option); its opener only opens the picker, so a stray second tap of a double click stages nothing.
- **The editor (`editorHtml`):** the first `row2` holds Due, the Hard deadline checkbox (moved there, its id, words and `editRefresh` line unchanged), and Planned (`<input id="ed-plan-${id}" type="date" min max value="${esc(x.planned || '')}">`) with a "Clear plan" button (`data-ed-plan-clear`) only when `x.planned`; the second `row2` holds Project and Effort. Clear plan stages `day: null` (`stagePlan(id, null, true)`), the one button that clears (D12).
- **Soft or hard (§5.7):** `dueForm(id, current, hard)`; open, it shows the date box, then two buttons "Soft" and "Hard" (`data-due-hard="${id}" data-v="0|1"`, `aria-pressed`), then Set: the pressed one is `ui.dueHard` when not null, else the task's present value (`current && hard ? 1 : 0`; undated starts Soft). A press sets `ui.dueHard` and flips the two `aria-pressed` in place, with no render (the typed date lives in the box). Set calls `stageDue(id, v, false, ui.dueHard ?? present)`; `stageDue(id, due, quiet = false, hard)` sends `{due, hard}` when `hard` is given, else `{due}` as now, and labels "due Fri Nov 14 · hard deadline" / "· soft date"; `ui.dueHard` resets to null when the form opens or closes. The suggested task's form moves `sg-hard-` into the row with `sg-due-` (Project and Effort in the next row). The phone's add sheet shows "Soft" and "Hard" toggles beside its Due taps once a day is chosen (`s.hard`, sent as `fields.hard`, which `by_hand.FIELD_KEYS` takes). The bulk bar and its phone `shortBar` show "Soft" and "Hard" beside `bulk-date` with neither pressed ("each keeps its own"); a press sets `ui.bulkHard`, and Set due then sends `hard` with the date for every ticked task. `ui` gains `planOpen: null, dueHard: null, bulkHard: null` in its literal.
- **CSS:** `.chip.plan` (a teal tint from the existing tokens, both themes), `.chip.plan.past` (muted, dashed), `.chip.plan.staged` (the staged style), `.planpick` (wraps at 390 px, no sideways scroll), `.softhard` (two joined toggles).

- [ ] **Step 1: Write the failing tests** in `tests/test_planned_page.py` (node-run cuts of the named functions with stubs, as `tests/test_tray_page.py`; `TODAY()` stubbed to Wednesday 2026-11-25):
  - `test_view_lays_a_staged_plan_over_and_clears_it`, and equal to `views.overlay` for the same rows and tray (`plans.SUFFIX` keys, a `set` under `:plan`, a day `"fri"`).
  - `test_the_plan_chip_words` (`'▸ today'`; +1 `'▸ Thu'`; +6 `'▸ Tue'`; +15 `'▸ Dec 10'`; −1 `'▸ planned Tue'` with class `past`; −10 `'▸ planned Nov 15'`; staged: class `staged`; no plan: `''`; never "overdue" or "late").
  - `test_the_ops_words` (`stageKey({task_id: 7, op: 'plan', fields: {day: '2026-12-03'}}) === '7:plan'`; `changeWords` → `'planned for Thu Dec 3'` and `'its plan cleared'`; `fieldSaid({field: 'planned', old: null, new: '2026-12-03'})` → `'planned for Thu Dec 3'`; `historyWords` → `'Planned for Thu Dec 3.'` and `'Its plan cleared.'`).
  - `test_the_picker_offers_today_tomorrow_five_days_and_a_date_box` (seven `data-plan-day` buttons 2026-11-25 … 2026-12-01 labelled Today, Tomorrow, Fri, Sat, Sun, Mon, Tue; the box's `min` 2026-11-25 and `max` 2027-11-26, today plus 366 days).
  - `test_a_past_or_far_day_is_refused_with_the_servers_sentence` (`stagePlan` stages nothing and toasts; `PLAN_WORD.past === plans.PAST`, `PLAN_WORD.far === plans.FAR`, read from Python).
  - `test_the_due_form_has_soft_and_hard_with_the_tasks_value_pressed` (Review Focus 5: a hard dated task → Hard pressed; undated → Soft; a press flips `aria-pressed` and leaves the date box's value; Set stages `{due, hard}` under `<id>:due`; the same markup on a Review card's extras row).
  - `test_the_editor_rows` (the row holding `ed-due-` also holds `ed-hard-` and `ed-plan-`; "Clear plan" only with a plan; the suggested form's `sg-due-` and `sg-hard-` share a row).
  - `test_a_plan_command_goes_through_stage_plan` and `test_the_add_preview_draws_a_plan_part`.
  - `test_every_plan_word_passes_the_forbidden_words` (`PLAN_WORD`: no "overdue", "slipped", "late", "blocked", "dependency").
  - `node --check factotum/web/app.js`.
- [ ] **Step 2: Run** them and see them fail.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_planned_page.py tests/test_tray_page.py tests/test_screen_page.py tests/test_review_page.py tests/test_search_edit_page.py tests/test_merge_links_page.py tests/test_tags_page.py tests/test_time_page.py tests/test_assist_page.py tests/test_aloud_page.py tests/test_aloud_page_parity.py tests/test_stats_page.py tests/test_settings_nav.py tests/test_stage4_agent.py tests/test_review_fixes_c.py`.
- [ ] **Step 5: Commit** by path.
- [ ] **Step 6: The lead's look** (Global Constraints), on a copy where the lead plans three tasks (today, two days back, ten days ahead) through the page: Today's two groups and the marks; a row's Plan for… and its picker; a Review card's extras row with the due form open (Soft / Hard) and the picker open; the editor's first row; the task page; History and the Log after Apply and after Undo; the add line's preview of `@thu`; the phone's add sheet and bulk bar. Desktop (1280, 1440) and 390 px, light and dark. Findings go to the ledger's end-of-stage list or, when they block use, back to the builder now.

---

### Task 6: The documents   (builder: sonnet · review: none)

Written with Write or Edit only (never a heredoc). The lead reads the diff.

**Files:**
- `SPEC.md`: §4 the table and the op (C1, C5, C8, C9); §5 the planned day: what it means, Today's groups, the brief, every place it is set, soft or hard beside every date (§5.1 to §5.7 of the design, as built).
- `docs/conventions/core.md`: three dated bullets, each with its code and test: the `plan` op is the only writer and `NOT_CHANGES` holds `planned` (`batches._plan_op`, `_plan_write`, `_undo_plan`; `tests/test_plans_op.py::test_only_batches_writes_task_plans`, `::test_neither_reader_calls_it_changed_since`); `planned` is attached only through `plans.open_rows` / `plans.attach`, never in `relations.annotate`, and only for open tasks (`tests/test_planned_today.py::test_with_no_plans_every_reader_answers_as_before`); `__main__._not_migrated` names the first TWENTY-SEVEN missing items.
- `docs/conventions/review.md`: a planned task has no fade day and Review's reads go through `plans.open_rows` in one statement, so `TYPED_STMTS` and `VOICE_STMTS` stay (`::test_a_planned_task_neither_fades_nor_is_warned_and_clearing_restores_both`); `<id>:plan` decides nothing.
- `docs/conventions/page.md`: the tray key `<id>:plan` and its words; the mark is not clickable; Soft / Hard on every form that sets a date, a press never re-renders an open form; the card's Plan for… is wired like the due form, outside `data-opt`.
- `docs/conventions/inputs.md`: the add line's `@day` and the command `plan`.
- `docs/OPEN_POINTS.md` "Known open points after the planned day, stage 1": the planner's `review_n` reads no plan (a planned fading task is counted there and not on Review); an assistant card's page has no Soft / Hard (`cards.BODY_KEYS`); a planned-today task due tomorrow or within the week is listed in both Today groups, as the design says; the Review card's Plan for… is not held by the settle guard (its neighbours are not either); anything Task 7's review carried to the list.
- `docs/HISTORY.md`, `docs/CODEMAP.md` (the planned day: what to read first, `plans.py`'s functions, the table, the op, the tests), `docs/COMMANDS.md` (`plan N <day>` is a page command, not a `python -m factotum` one: one line saying so beside the grammar).
- `CLAUDE.md`: exactly one line under "What exists": "- **The planned day** (<the release day>, stage 1 of three): `…/2026-11-28-calendar-and-planned-day-design.md`; the Calendar tab and the plan by voice follow.", the release day written as the other lines write theirs.
- `docs/SETUP.md` §18: "This release: the planned day (stage 1)", in the shape of the last entry: the deploy line pinned to the reviewed commit; the checks after (below); the back-out (below); that the skill zip is uploaded again (the section that says how); what he sees.

- [ ] **Step 1: Write** (Task 7's results are filled in by the lead where marked); **commit** by path.

---

### Task 7: The suite, the rehearsal, the review, the fix pass, the release   (the lead's)

- [ ] **Step 1: The whole suite** on the Task 6 head, output in the ledger's folder; name by test that the golden walk (`tests/test_review_walk_parity.py`), the said recording (`tests/test_review_said.py`), the differential, `tests/test_aloud_page.py`, `tests/test_aloud_page_parity.py` and the screen and as-applied parities passed unedited but for S3 and P1.
- [ ] **Step 2: The rehearsal** on a backup-API copy, migrated by a `serve` started from the worktree on port 8751 (`--no-scheduler --no-claude`, `PATH=/usr/bin:/bin`), with the owner's config read, never edited, as the last release's rehearsal did: before any plan, `GET /api/tasks?status=open` and `/api/review` equal to the same calls against the deployed build's server on the same copy, but for S3's empty groups; `FACTOTUM_DB=COPY .venv/bin/python -m factotum brief` (prints, sends nothing) equal to the deployed build's output on the copy; then plans made through the page, a command and the add line; Apply, History, Undo; the brief printed again with its section. Results into SETUP §18. Never `tick` on a copy.
- [ ] **Step 3: The back-out tried** on that copy: the deployed build's server reads it (it never reads `task_plans`); a plan batch in History is worded by the old build's `fieldSaid` fallback and its Undo marks the batch undone and leaves the row (`UNKNOWN_UNDO`), which the new build then reads as not live (`test_an_older_builds_undo_leaves_a_row_that_is_not_live`).
- [ ] **Step 4: ONE whole-stage reviewer (opus)**, given the branch's diff and the design, not this plan's conclusions; ONE fix pass by a fresh builder with a precise brief (the review's findings, the look's, the end-of-stage list); the lead reads its diff; **the whole suite again** on the fixed head.
- [ ] **Step 5: The release WAITS FOR THE OWNER'S WORD** (a merge to `main` and a restart of the live service are his to order; the lead reports stage 1 ready and goes on to stage 2 on a branch made from this one). When he orders it: by SETUP §18's guarded line, merged and restarted as one step pinned to the reviewed commit, after one look that no Claude run is in flight (`ps -eo pid,args | grep '[c]laude -p'`) and a backup through the backup API. After: `user_version` 3; `task_plans` exists and is empty; `/api/tasks`, `/api/lists`, `/api/review` 200; Today looks as before (no plans yet); the connector's `tools/list` names `plan`. Then tell the owner: what he can do now and where; that a plan never makes a task late and keeps a backlog task from fading; that the skill zip needs uploading again.

---

## Review Focus

The five inputs most likely to bite the owner in use, most likely first; each has its test in the task named.

1. A backlog task he planned for next week: it must not fade or be offered as fading before (or after) that day, and fades and warns as before once he clears the plan. Task 1, `test_a_planned_task_neither_fades_nor_is_warned_and_clearing_restores_both`.
2. Today with a plan on a task that is also due: a task due today or overdue is listed once, under its due group, with the mark; a passed plan sits under "Planned earlier", oldest first, marked "▸ planned Tue" in the muted style, never "overdue"; Later still hides it. Task 2, `test_a_row_due_today_or_overdue_is_not_repeated`, `test_later_hides_a_planned_task_from_today`; Task 5, `test_the_plan_chip_words`.
3. The add line with an `@`: `@thu` anywhere plans Thursday; `dana@example.org`, a bare `@` and `@noon` stay in the name untouched; `@2026-11-01` is refused and kept; `plan fri` at the end still means due Friday. Task 3, `test_the_add_line_reads_an_at_day_anywhere`, `test_an_address_a_bare_at_and_another_word_stay_in_the_name`, `test_a_past_day_and_a_second_plan_are_refused_and_kept`, `test_plan_fri_at_the_end_still_means_due`.
4. Undo: one History Undo takes a plan back and restores the plan it replaced; a plan changed since is left with its sentence; undoing an add made with `@fri` drops the task and its plan together. Task 1, `test_undo_restores_the_day_it_replaced_and_skips_a_plan_changed_since`; Task 3, `test_an_add_with_a_plan_is_one_batch_and_one_undo`.
5. Soft or hard on the quick date form, on a row and on a Review card: the task's present value is pressed, a new date on an undated task stages soft, and pressing Hard keeps the date he typed. Task 5, `test_the_due_form_has_soft_and_hard_with_the_tasks_value_pressed`.

## Found in the spec

1. **The settle guard** (§5.6 "holds the new control as it holds the others"): the guard holds only `[data-opt]` presses; the card's due and reminder forms beside it are not held. Plan for… is wired as they are, and its opener only opens a picker, so a stray tap stages nothing. Holding it would mean naming `rvSettles` from new code, a glue change for no gain. OPEN_POINTS.
2. **Search's results** (§5.3): the page draws Search's open rows from `GET /api/tasks`' rows, so `search.run` needs no plan; `tasks_search` attaches its own.
3. **Stats' Applies** (C9 names People's "touched" and changes by source): the Lived panel's Apply count would count a plan-only Apply, which the anti-goal forbids; a batch of `planned` rows only is left out of it too.
4. **Review's statement pins:** a separate plan read on Review's path would move `TYPED_STMTS` and `VOICE_STMTS`; `plans.open_rows` folds it into the one read Review already makes.
5. **The planner's Review count** (`planner.py`) reads no plan, since the planner is not touched; it may count a planned fading task that Review does not offer. OPEN_POINTS.
6. **Listed twice** (§5.4): only Overdue and Due today keep a row out of the two new groups, so a task planned today and due tomorrow is in "Planned today" and "Due tomorrow", as "Starting soon" and "Rest of the week" already share rows.
7. **Any other form that sets a due date** (§5.7): the phone's add sheet and the bulk bar follow the rule; an assistant card's page cannot (its body's keys are `cards.BODY_KEYS`, the assistant's whitelist) and is left. OPEN_POINTS.
8. **A row ref for the add line** (§5.6, §12 "the builder chooses"): the create carries `fields.ref = "new"` and the `plan` op names `"new"` as its `task_id`, through `_link_end` as a link does.
