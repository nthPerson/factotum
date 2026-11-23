# The assistant, stage 1 (the walk, with Review on it and nothing visible): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task by task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build one general walk (an ordered list of item keys with a cursor, held on the server) and move Review's pass onto it, so that Review on the page, Review through the connector and the skill, and Review aloud answer exactly what they answer today. The owner's live pass, the tray and every `said` record are carried across a migration that keeps ids. The one deliberate visible difference is carried item 1 (a Later that carries a time keeps the task off Review all that day, as Today already hides it). It lands in its own task and commit, which the lead can hold back.

**Architecture:** A new `factotum/walk.py` is the engine. It holds the plan of states, the write (arrivals, the cursor, the checkpoint, compare-and-set on `rev`), begin, move, decide, regroup, end, after an Apply, and the drivers' record. A walk's *kind* is a bundle of hooks, and the engine has no branch on the kind. `factotum/review_pass.py` stays as Review's kind (`REVIEW`) and its facade: every public name and signature stays, the View code stays word for word, and every caller (routes, tools, aloud, tray) keeps calling the facade. Storage moves to two new tables, `walks` and `walk_items`, through `db.VERSIONED` migration 3. The migration copies every pass and item with their ids kept, takes a backup first when there is a row, and drops the old tables. `api.py`, `tray.py`, `aloud/session.py`, `aloud/assistant.py`, `mcp_server.py`'s aloud mode and the whole page are not edited. The proof has two parts, both written before any code moves:
- a golden recording of every Review answer, made end to end on the base code;
- a differential run of the new code against a frozen copy of the old `review_pass` module on the old tables.

**Tech Stack:** Python 3.12, FastAPI, SQLite 3.45.1 (expression and partial indexes), pytest, node 20 for the existing page tests (unchanged), Chromium through playwright for the look.

**Spec:** `docs/superpowers/specs/2026-11-22-assistant-design.md` §5.2, §5.15 ("Migration 3, exactly"), §9.2, §12.1 rows 1–4, 25, 26, 41, §14.1, and its note `docs/superpowers/research/2026-11-22-assistant/design/01-walk.md` (N1). The owner's decisions in `10-decisions.md` (approach C, D15) win over both. What stage 0's reviews left for this stage is in `/home/robert/factotum/.superpowers/kept/assistant/stage0/carried-to-stage-1.md`. Where this plan departs from the design, "Planner's calls" says so.

## Global Constraints

- **Where.** Work in `/home/robert/factotum/.worktrees/spoken-review`, branch `assistant`, from `00c6c5a` (equal to `main`; stage 0 was deployed from it on 2026-11-23). `/home/robert/factotum` outside `.worktrees` is the owner's LIVE system. A builder never writes there, never reads its `.env` or `config/factotum.yaml`, and never touches port 8750. The single exception is Task 9, where a server process is pointed at that config by `FACTOTUM_CONFIG`: the process reads it and the builder never opens it. The lead merges and deploys.
- **A database to try things on** is a copy made with the backup API, never `cp`, each copy in a folder of its own (two copies in one folder share `push-keys.json`, and the first `GET /api/push` on one empties the other's subscriptions):
  `/home/robert/factotum/.venv/bin/python -c "import sqlite3,sys; s=sqlite3.connect('file:/home/robert/factotum/data/factotum.db?mode=ro', uri=True); d=sqlite3.connect(sys.argv[1]); s.backup(d); d.close(); s.close()" "$DIR/copy.db"`
- **A dev server.** Start it from its tree as the working directory, on its own line. Never start it after `cd … &&`, never under `env`, never piped through `tail` or `head`. Its WHOLE `PATH` is `/usr/bin:/bin` (set it, do not prepend to it), so no `claude` can be found. It always runs with `--no-scheduler`, on port 8751 or above:
  `PATH=/usr/bin:/bin FACTOTUM_DB="$DIR/copy.db" FACTOTUM_CONFIG=/home/robert/factotum/.worktrees/spoken-review/tests/fixtures/factotum.fixture.yaml /home/robert/factotum/.venv/bin/python -m factotum serve --port 8751 --no-scheduler > "$DIR/server.log" 2>&1 &`
  Read its PID from `ss -ltnp 'sport = :8751'` and stop it with `kill <that PID>`, never `pkill -f`. A browser script types only lines that `factotum.commands.parse` reads (checked first), never into Chat or a conversation box.
- **Tests:** `/home/robert/factotum/.venv/bin/pytest -q -p no:cacheprovider`, run from the worktree, offline. It takes about ten and a half minutes; at `00c6c5a` it gives 3668 passed and 2 skipped. The suite is green before every commit, and its count only grows: no test is removed, skipped or marked xfail by this stage. The suite never needs a network, a GPU, a speech package or `claude`.
- **No `claude` in this stage at all.** The design names no paid check for stage 1 (§9.2), so a builder runs no `chat`, `planner`, `sync-file`, `ripple`, `file-task`, `--sentences` or `--real-claude`.
- **Nothing the owner can see, hear or type changes**, except Task 7 (carried item 1). Precisely:
  - **API answers.** Every `/api/review*` and `/api/tray*` route answers the same status, keys and values (timestamps aside) for the same inputs: `GET /api/review`, `/count`, `GET`/`POST /api/review/pass`, `/pass/now`, `/pass/{id}/move`, `/pass/{id}/group`, `/decide`, `/finish`, `/suggestions/*`, `GET /api/tray`, `/ops`, `/carry`, `/apply`. Every `detail` text stays the same, "no review N" included.
  - **The review tools.** The seven review tools and `review_edit` answer the same. `DESC`, `PROPS`, `SAID`, `GUIDE` and `DATA` are unchanged, and so is the skill's `skill-version`.
  - **Review aloud.** Every `/api/aloud*` answer, every sentence of `turns.SAID` / `session.SAID` / `assistant.SAID`, every guard and its drop reasons, and the rows written to `aloud_turns`, `aloud_read` and `aloud_sessions` stay the same.
  - **The Log and batches.** Batches keep their sources, causes (`{kind: review, pass, applied_by, staged_by}`), History and the Log's words.
  - **Files and settings.** At every commit, `git diff 00c6c5a -- factotum/web skills prompts config factotum/api.py factotum/tray.py factotum/aloud/session.py factotum/aloud/assistant.py` is empty, and `factotum/mcp_server.py` changes only in `tasks_query` (Task 5). There is no new Settings key, file-only key, template, `SAID` / `GUIDE` / `DESC` entry or fixed word. The single exception: `review_pass.WORDS` gains the key `not_found`, which holds today's text `"no review {id}"`, moved out of the code unchanged.
- **Existing tests pass unedited.** The only allowed edits are the names listed in Task 2 (34 SQL lines and four version pins), each a rename and nothing else. A builder who believes another existing test must change stops and reports to the lead: a changed assertion is a changed behaviour.
- **Writes.**
  - Every walk write starts with `db.begin_write(conn)` and reads after it.
  - Every walk write is compare-and-set on `rev`.
  - No walk function commits; the caller does.
  - Every write route keeps `commit_lock` and rolls back on every exception it does not answer. The routes are not edited.
  - A read never writes: `view`, `now`, `now_more`, `entry`, `live`, `walk.read`, `walk.members`, `walk.arrived` and `walk.started_at` work on a connection with `PRAGMA query_only = ON`.
  - `GET /api/review/pass/now` (the page's follow polls it every 3 s) stays two small reads with no lock.
- **The engine.** `factotum/walk.py` imports none of `review_queue`, `review_pass`, `suggestions`, `recommend` or `lifecycle` (a test reads its imports). A hook looks its callee up when it is called (a `def` or `lambda` calling `module.name`) and never binds the function object, so a test that monkeypatches `review_queue.items`, `review_queue.today` or `suggestions.session` still reaches the walk. Callers outside `review_pass` and `walk` keep calling `review_pass.<name>`: tests monkeypatch `after_apply`, `begin_or_resume`, `move`, `decide`, `regroup` and `entry` on the facade (`tests/test_review_pass.py:722`, `:799`; `tests/test_review_groups.py:437`; `tests/test_aloud_api.py:550`, `:572`).
- **The frozen files and the golden file are never edited after Task 1**: `tests/frozen/review_pass_00c6c5a.py`, `tests/frozen/review_pass_tables_00c6c5a.sql` and `tests/golden/review_walk.json`. If one looks wrong, stop and report to the lead.
- **Words.** "blocked" and "dependency" appear in nothing a person or an agent reads (`tests/test_stage4_agent.py:462`). Every spoken string still comes back unchanged from `review_mcp.speakable`.
- **No person-specific fact in code or in a committed file.** Nothing from the owner's database (task text, ids, counts) is committed. Reports that hold task text say so on their first line and stay in a scratchpad.
- **Mutation sweep.** Before committing, each implementer mutates its own new or changed code (a flipped comparison, a dropped `WHERE`, an off-by-one in a position or a sequence, a removed `begin_write`, a hook bound instead of looked up) and names any mutant that survives the task's tests in its report. A reviewer mutates in a `git archive` scratch copy, never in the worktree.
- **Commits:** one per task. The message is one long plain sentence, then a blank line, then exactly `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>`.

## Review Focus

These are the five ways this stage could hurt the owner that no single task's own tests would catch. Each is pinned by a named test in the task that owns the code.

1. **A pass open on his phone across the deploy.** The page holds the pass's `id`, `rev` and cursor. After the restart its follow must see the same `pass_id`, `rev`, `state` and `cursor_key` (or it redraws or calls the pass ended), and its next Next must move exactly as it would have before. Pinned by Task 2's `test_a_phone_following_across_the_deploy_sees_the_same_pass`.
2. **Two devices following one cursor.** A second device's Next that names the item the first already moved from must move nothing (`moved: false`), and two writers on one `rev` must never both land. Pinned by Task 4's `test_two_devices_one_cursor_the_stale_next_moves_nothing` and by the differential's two-device sequences (Task 1).
3. **A spoken turn's guard reading the front while the cursor moves.** A turn opened on `t:1` whose write starts while a press's move to `t:2` holds the write lock must wait, see the move and drop as `moved`, staging nothing. A stored cursor that lags the View (a group collapsed) must still pass through `front_seen`. Pinned by Task 4's `test_a_turn_whose_write_follows_a_move_mid_turn_is_dropped`.
4. **An Apply that ends the walk while aloud holds a question.** The tray's Apply (the page's, or a spoken "apply" plus "yes") that leaves nothing undecided ends the walk `applied` inside `tray._after_apply`'s savepoint. The question goes with the press, and the next "yes" says the session's `no_review` sentence, never an error. Pinned by Task 4's `test_an_apply_that_ends_the_walk_while_aloud_asks`.
5. **A migrated `said` record.** If `drivers_json` or `walk_items.arrived_at` were copied wrong, the connector would read an item out twice ("not looked at yet") or decide one it never read. Pinned by Task 2's `test_the_connectors_said_record_survives_the_migration`.

---

## Pre-flight map

| File | Responsibility | Task |
|---|---|---|
| `tests/frozen/review_pass_00c6c5a.py`, `tests/frozen/review_pass_tables_00c6c5a.sql` (new, frozen) | the old module and the old tables' DDL, byte for byte from `00c6c5a` | 1 |
| `tests/review_parity.py` (new) | `frozen`, `make_old_db`, `pass_tables`, `snapshot`, `norm`, `as_old`, `parity_world`, `golden_script`, `diff_run` | 1 |
| `tests/golden/review_walk.json` (new, recorded once) | every answer of the golden script at `00c6c5a` | 1 |
| `tests/test_review_walk_parity.py` (new) | the parity tests | 1 |
| `factotum/db.py` (`SCHEMA` :170-195, `VERSIONED` :320-323) | `walks`, `walk_items`, `idx_walk_live`; migration 3 | 2 |
| `factotum/review_pass.py` (SQL at :408, :413, :429, :517, :520, :524, :542, :567, :595, :647, :899-907, :926, :943, :951, :974) | the same SQL on the new tables | 2 |
| `factotum/review_mcp.py` (`_waiting` :554, `_arrived` :781), `factotum/aloud/turns.py` (`group_ids` :689) | the three raw reads on the new tables | 2; through `walk` in 3 |
| `tools/aloud_restart.py:68` | `ROWS` names `walks`, `walk_items` | 2 |
| 6 existing test files (the list in Task 2) | renames only | 2 |
| `tests/test_walk_migration.py` (new) | the migration on old-version databases | 2 |
| `factotum/walk.py` (new) | `Kind`, `Groups`, `Plan`, `plan`, the reads | 3 |
| | the writes | 4 |
| `factotum/review_pass.py` | `REVIEW` and its hooks extracted in place; `plan`, `_plan`, `_read`, `live`, `_row`, `_stored` delegate | 3 |
| | `begin_or_resume`, `move`, `decide`, `regroup`, `end`, `after_apply`, `seen`, `said_by` delegate; `_Write` removed | 4 |
| `tests/test_walk_engine.py` (new) | the engine with a test-only kind | 3, 4 |
| `factotum/definitions.py`, `brief.py`, `planner.py`, `mcp_server.py` (`tasks_query`), `views.py`, `summary.py`, `search.py` | items 2, 3, 9 | 5 |
| `tools/walk_parity.py` (new) | the old build against the new on two copies | 6 |
| `factotum/lifecycle.py:78-80`, `review_pass.py` (`_settled` :1126) | item 1 | 7 |
| `SPEC.md`, `docs/SETUP.md`, `CLAUDE.md` | the documents | 8 |
| the lead's scratchpad `stage1-look/` (never committed) | THE LOOK and the rehearsal | 9 |

The order matters. `review_pass.py` is edited in Tasks 2 (SQL only), 3 (reads and hooks), 4 (writes) and 7 (one line of `_settled`), in that order, and no other task touches it.

---

### Task 1: The parity harness, on the old code

**Files:**
- Create: `tests/frozen/review_pass_00c6c5a.py`, `tests/frozen/review_pass_tables_00c6c5a.sql`, `tests/review_parity.py`, `tests/golden/review_walk.json`, `tests/test_review_walk_parity.py`

**Interfaces:**
- Consumes: `review_pass.*` (today's), `review_mcp.TOOL_FNS`, `mcp_server.Context`, `aloud.session` (`start`, `said`, `open_turn`), `aloud.turns.take` / `front_seen`, `tray.apply`, `batches.undo`, `api.create_app`, `stage4_helpers.mk`, `test_review_groups.new`, the `cfg` / `conn` fixtures.
- Produces:
```python
# tests/review_parity.py
BASE = "00c6c5a"
D = date(2026, 11, 19)                       # Review's day of the worlds (a Thursday, as tests/test_review_pass.py)
OLD_PASS_COLS = ("id", "day", "started_at", "started_by", "cursor_key", "state", "lap", "looked", "rev", "moved_at", "moved_by",
                 "drivers_json", "ended_at", "end_why")
OLD_ITEM_COLS = ("pass_id", "key", "pos", "kind", "members_json", "added_at", "arrived_at", "passed_at", "passes", "done_batch_id")
def frozen() -> types.ModuleType             # tests/frozen/review_pass_00c6c5a.py loaded once with importlib as "factotum.review_pass_00c6c5a"
                                             # (so its relative imports resolve to today's factotum package)
def make_old_db(path) -> sqlite3.Connection  # connect + init_db, DROP walk_items / walks / idx_walk_live IF EXISTS, the frozen DDL,
                                             # PRAGMA user_version = 2, committed: a database as 00c6c5a's init_db leaves it
def pass_tables(conn) -> dict                # {"passes": [...], "items": [...]} under OLD_*_COLS, read from review_passes /
                                             # review_pass_items when they exist, else from walks / walk_items (walk_id AS pass_id),
                                             # ordered by id and by (pass_id, key)
def snapshot(conn) -> dict                   # pass_tables + tray rows (key, entry, decides, origin, device, rev) + tasks
                                             # (id, status, last_offered_at, last_reviewed_at, snoozed_until, top_rank) + aloud_sessions
                                             # (id, pass_id, presses, items_read, turn_seq, question_json) + aloud_turns (seq, how, what, front)
                                             # + batches (id, source, cause_json, undone_at), all through norm
def norm(x) -> object                        # every ISO-8601 datetime string → "<t>"; dicts and lists recursively; nothing else
@contextlib.contextmanager
def as_old(mod)                              # `factotum.review_pass`, sys.modules["factotum.review_pass"] and the `review_pass`
                                             # name in api, review_mcp, aloud.session, aloud.turns and aloud.assistant point at `mod`
def parity_world(conn, cfg) -> dict[str, int]
def golden_script(tmp_path, cfg, monkeypatch) -> tuple[list[dict], set[str]]   # (steps, labels exercised)
def diff_run(seed: int, cfg, tmp_path, steps: int = 30) -> list[str]           # differences, [] when none
```
- **The frozen files.** `review_pass_00c6c5a.py` is `git show 00c6c5a:factotum/review_pass.py`, with one header comment added: "Review's pass as it was at 00c6c5a, before stage 1 of the assistant moved it onto factotum/walk.py. Frozen: never edited. tests/test_review_walk_parity.py runs it on the old tables beside the new code." `review_pass_tables_00c6c5a.sql` is `00c6c5a`'s `db.py` lines 170-195 (the two `CREATE TABLE`s and the index), as text.
- **The world** (`parity_world`). Ids are the builder's; the config used is `cfg` with `lifecycle.review_cap` 3, `review.recommend` and `review.group_alike` on. It holds:
  - a new task that suggests Keep;
  - a task with a firm date tomorrow (urgent);
  - a fading task with no suggestion;
  - three new tasks from one recording (a group, through `test_review_groups.new`);
  - a task with a planner proposal (accept / dismiss);
  - a task with a mail `follow_thread` evidence (follow / not about);
  - a pending link suggestion between two tasks;
  - a planner create with no task (a card `s:<eid>`).
  
  It is held back for mid-script use: a plain new task and a task with a firm date today (arrivals), and one more recording's three tasks (an arriving group). No task has a `snoozed_until` holding a time on D (Task 7's corner, checked by a test).
- **The golden script** (`golden_script`). It runs on a fresh database with a `TestClient(create_app(cfg, db_path=…))`, the review tools through `mcp_server.Context` (driver `connector`, then `skill`, `apply_writes=True`), and an aloud session through `session.start` / `said` / `turns.take(by="typed")`. Review's day is fixed (`review_queue.today` → D, `review_mcp._local_now` → D 08:30), and `review_mcp.secrets.token_urlsafe` is patched to a counter. After every call it records `{"n", "call", "args", "status", "answer": norm(answer), "tables": snapshot(conn)}` and a label for what the call exercised. The labels it must exercise are `REQUIRED`:

  | Area | Labels |
  |---|---|
  | begin and reads | `get_null`, `begin`, `resume`, `fresh`, `another_day`, `reread_get`, `review_queue`, `review_count`, `pass_now`, `tray_read` |
  | moves | `next`, `next_stale_from`, `back`, `back_at_first`, `goto`, `goto_gone_refused`, `first`, `continue`, `end`, `checkpoint`, `came_round` |
  | options | `done`, `keep`, `later_day`, `drop`, `pin`, `unpin`, `longterm`, `accept`, `dismiss`, `follow`, `not_about`, `link_answer`, `not_related`, `card_create`, `card_dismiss`, `undecide` |
  | suggested answers, groups | `rec_task`, `rec_group`, `rec_stale`, `keep_all`, `keep_all_except`, `take_out`, `one_by_one` |
  | queue changes | `arrival_plain`, `arrival_urgent`, `arrival_group`, `gone` |
  | Apply | `apply_ends_applied`, `undo_brings_back`, `two_devices` |
  | tools | `tool_review_start`, `tool_review_next`, `tool_review_more`, `tool_review_status`, `tool_review_decide`, `tool_confirm`, `tool_review_undo`, `tool_review_apply_ask`, `tool_review_apply`, `elsewhere`, `driver_connector`, `driver_skill`, `driver_aloud` |
  | aloud | `aloud_said`, `turn_keep`, `turn_next`, `turn_back`, `turn_later_friday`, `turn_yes_rec`, `turn_undo`, `turn_apply_yes`, `turn_dropped_pressed` |
- **Recording.** Set `FACTOTUM_RECORD_GOLDEN=1`. The recorder refuses unless `git diff --quiet 00c6c5a -- factotum` holds. It runs the script twice and refuses if the two runs differ. Then it writes the file as JSON Lines: line 1 is `{"recorded_at": "00c6c5a", "steps": n}`, then one step per line. Report the file's size; it is expected well under 2 MB.
- **The differential** (`diff_run`). It builds `parity_world` twice: an old world (`make_old_db`, driven by `frozen()` inside `as_old`) and a new world (`init_db`, driven by `review_pass`). It then draws `steps` operations from `random.Random(seed)`:
  - begin, resume, fresh;
  - each move, with a right or a stale `from`;
  - decide with every option in the table above, with the steps shown for `rec`;
  - `keep_all` with and without an exception;
  - both regroups;
  - an arrival (plain, urgent, a group);
  - a task closed by a direct batch (gone);
  - `tray.apply` (the whole tray, `cause={"applied_by": "page"}`) and `batches.undo` of it;
  - `seen` by `connector`, `skill`, `aloud` with `said` records;
  - Review's day moved to D+1 and back.
  
  It applies the same operations to both worlds. After each one it compares, under `norm`:
  - the return value, and any exception as `(category, str(e))`, with categories `no_pass`, `ended`, `refused`, `gone`, `stale`;
  - `view`, `now`, `now_more`, `entry` of every key in the list, and `said_by` for each driver;
  - `snapshot`.
  
  It answers the differences, `[]` when there are none.

- [ ] **Step 1: Write the tests** (`tests/test_review_walk_parity.py`):
```python
def test_the_frozen_copies_are_00c6c5a():
    # skip when `git` or the commit is unavailable; frozen module == `git show 00c6c5a:factotum/review_pass.py` after its header;
    # the .sql file == lines 170-195 of `git show 00c6c5a:factotum/db.py`
def test_review_walk_answers_as_recorded_at_00c6c5a(tmp_path, cfg, monkeypatch):
    steps, _ = golden_script(tmp_path, cfg, monkeypatch)
    golden = load_golden()                         # header first: recorded_at == "00c6c5a"
    assert len(steps) == golden["steps"]
    for got, want in zip(steps, golden["lines"]):
        assert got == want, f"step {want['n']} {want['call']}"        # the first difference, by step
def test_the_golden_script_covers_every_move_option_tool_and_turn(tmp_path, cfg, monkeypatch):
    assert REQUIRED <= golden_script(tmp_path, cfg, monkeypatch)[1]
def test_the_parity_world_holds_no_timed_later_of_its_day(conn, cfg):
    parity_world(conn, cfg)
    assert not [r for r in conn.execute("SELECT snoozed_until FROM tasks") if r[0] and "T" in r[0] and r[0][:10] == D.isoformat()]
@pytest.mark.parametrize("seed", range(int(os.environ.get("FACTOTUM_PARITY_SEEDS", "12"))))
def test_the_walk_answers_as_the_frozen_pass(seed, cfg, tmp_path):
    assert diff_run(seed, cfg, tmp_path) == []
def test_a_read_runs_no_more_statements_than_the_frozen_pass(cfg, tmp_path):
    # both worlds after the same 10 operations; statements counted with conn.set_trace_callback for view, now, now_more,
    # entry(current key), turns.front_seen: new count <= old count for each
def test_a_read_never_writes(cfg, tmp_path):
    # a world with a live pass; a second connection with PRAGMA query_only = ON: view, now, now_more, entry, live,
    # turns.front_seen and TestClient GET /api/review/pass, /pass/now, /api/review, /count answer (no OperationalError)
```
- [ ] **Step 2: Record** the golden file on the untouched base: `FACTOTUM_RECORD_GOLDEN=1 /home/robert/factotum/.venv/bin/pytest tests/test_review_walk_parity.py -k answers_as_recorded -q -p no:cacheprovider`.
- [ ] **Step 3: Run** the file. Expected: PASS, because old and new are the same code here, which proves the harness and the old-table path work. Measure the time: the file must finish within 90 s on this machine (lower the default seeds if not, and say so). Then run the suite.
- [ ] **Step 4: Mutation check of the harness.** In a scratch copy, break `review_pass` three ways (Next forgets `passes`, `arrive` skips the offered stamp, `seen` keeps 39). Each must fail at least one of the golden or the differential tests. Report which.
- [ ] **Step 5: Commit** with a message like: "Add the parity harness for moving Review onto the walk: a frozen copy of review_pass and its tables as they were at 00c6c5a, a golden recording of every Review answer through the routes, the seven review tools and typed aloud turns made on that commit, a differential run of seeded move, decision, arrival, Apply and undo sequences against the frozen pass, a statement count per read and a check that no read writes".

### Task 2: The storage move: `walks`, `walk_items` and migration 3

**Files:**
- Modify: `factotum/db.py` (`SCHEMA` :170-195 replaced; `VERSIONED` :320-323 gains 3), `factotum/review_pass.py` (the SQL lines listed in the map), `factotum/review_mcp.py:554`, `:781`, `factotum/aloud/turns.py:689`, `tools/aloud_restart.py:68`
- Modify, renames only (the complete list of edits to existing tests in this stage):

  | File | Lines | Edit |
  |---|---|---|
  | `tests/test_review_pass.py` | 101, 104, 105, 128, 129, 223, 341, 424, 491, 494, 505, 507, 521, 524, 604, 612, 631, 691, 694, 708, 709, 720, 725 | `review_passes` → `walks`, `review_pass_items` → `walk_items` |
  | `tests/test_review_groups.py` | 55, 291, 293, 504 | the same |
  | `tests/test_stage3_review_tools.py` | 656, 1450, 1452, 1670 | the same |
  | `tests/test_aloud_session.py` | 474, 791 | the same |
  | `tests/test_stage5.py` | 535 | the same |
  | `tests/test_usage.py` | 182, 190, 199, 207 | `schema_version(c) == 2` → `schema_version(c) == max(m.version for m in VERSIONED)` (import `VERSIONED` from `factotum.db` on line 137) |

  No line names `pass_id` in SQL, so no `walk_id` rename is needed.
- Create: `tests/test_walk_migration.py`

**Interfaces:**
- Consumes: `db.migrate`, `db.backup_copy`, `db.Migration`; Task 1's `make_old_db`, `frozen`, `as_old`, `pass_tables`, `parity_world`, `norm`.
- Produces:
```sql
-- factotum/db.py SCHEMA, in place of review_passes / idx_review_pass_live / review_pass_items
CREATE TABLE IF NOT EXISTS walks (                 -- an ordered list of item keys with a cursor (factotum/walk.py); Review's pass is kind 'review'
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,                              -- review (stage 1); list, one (stage 2)
  session_id INTEGER,                              -- NULL: shared by every device (Review); else the aloud session owning it (stage 2)
  parent_id INTEGER,                               -- the walk it was copied from (stage 2)
  view_json TEXT,                                  -- the view that made a list (stage 2)
  stepping INTEGER NOT NULL DEFAULT 0,             -- a list steps as Review does once asked (stage 3)
  cursor_rev INTEGER NOT NULL DEFAULT 0,           -- +1 whenever the item in front or the state changes (stage 2's focus token)
  day TEXT NOT NULL, started_at TEXT NOT NULL, started_by TEXT, cursor_key TEXT,
  state TEXT NOT NULL DEFAULT 'item', lap INTEGER NOT NULL DEFAULT 1, looked INTEGER NOT NULL DEFAULT 0,
  rev INTEGER NOT NULL DEFAULT 1, moved_at TEXT, moved_by TEXT, drivers_json TEXT, ended_at TEXT, end_why TEXT
);                                                 -- the last twelve: review_passes' columns, same names, same meanings
CREATE UNIQUE INDEX IF NOT EXISTS idx_walk_live ON walks(kind, IFNULL(session_id, 0)) WHERE ended_at IS NULL;
CREATE TABLE IF NOT EXISTS walk_items (
  walk_id INTEGER NOT NULL REFERENCES walks(id), key TEXT NOT NULL, pos REAL NOT NULL, kind TEXT NOT NULL,
  members_json TEXT, added_at TEXT NOT NULL, arrived_at TEXT, passed_at TEXT, passes INTEGER NOT NULL DEFAULT 0,
  done_batch_id INTEGER, read_at TEXT,             -- read_at: a list row read out (stage 2)
  PRIMARY KEY (walk_id, key)
);
```
```python
# factotum/db.py
def _migration_3(conn) -> None
def _migration_3_needs_backup(conn) -> bool        # review_passes exists and holds a row
VERSIONED += [Migration(3, "Review's passes become walks", _migration_3, _migration_3_needs_backup)]
```
- **Migration 3, exactly:**
  1. If `review_passes` is not in `sqlite_master`, return (a fresh database; only the version is set).
  2. If `walks` holds a row, raise `RuntimeError("walks already holds rows; migration 3 copies into empty tables only")`. `migrate` then rolls back, and the service does not start half-migrated.
  3. Insert into `walks`, ordered by id, every `review_passes` row: `kind='review'`, `session_id`, `parent_id` and `view_json` NULL, `stepping` 0, `cursor_rev` 0, and the twelve old columns copied **by name**. Only columns present in both tables are copied; one missing from the old table takes its default.
  4. Insert into `walk_items` every `review_pass_items` row: `pass_id` → `walk_id`, the other nine by name, `read_at` NULL.
  5. Set `sqlite_sequence` for `walks` to max(the old table's `sqlite_sequence` value, the largest id copied), but only when that is above 0. Upsert the row; do not trust the implicit raise.
  6. `DROP INDEX IF EXISTS idx_review_pass_live`, then `DROP TABLE review_pass_items`, then `DROP TABLE review_passes`. This order matters: `foreign_keys` is on, and the items reference the passes.
  
  It runs inside `migrate`'s transaction, after `backup_copy(conn, "before-v3")` when `_migration_3_needs_backup` is true. `PRAGMA user_version` becomes 3, and a second `init_db` runs nothing.
- **`review_pass`'s SQL** reads and writes the new tables with today's meaning:
  - `live`: `SELECT * FROM walks WHERE kind = 'review' AND IFNULL(session_id, 0) = 0 AND ended_at IS NULL ORDER BY id DESC LIMIT 1`. The expression must match the index (Task 3 pins its use).
  - `_row`: `… WHERE id = ? AND kind = 'review'`.
  - The insert writes `kind = 'review'`.
  - Items use `walk_id`.
  
  The three raw reads move in place: `_waiting` reads `walks.started_at`, `_arrived` reads `walk_items.arrived_at`, `group_ids` reads `walk_items.members_json`. `tools/aloud_restart.py`'s `ROWS = ("tray", "tray_rev", "walks", "walk_items")`.

- [ ] **Step 1: Write the failing tests** (`tests/test_walk_migration.py`). Each old-version database is built by `make_old_db`, and its passes are made by `frozen()` under `as_old`, so the rows are the old code's own.
```python
def test_a_fresh_database_has_walks_and_no_pass_tables(conn):
    # tables: walks, walk_items present; review_passes, review_pass_items absent; index idx_walk_live present,
    # idx_review_pass_live absent; schema_version == 3
def test_migration_3_on_a_fresh_database_copies_nothing_and_backs_up_nothing(tmp_path):
    # executescript(SCHEMA) at user_version 0, init_db: no walks rows, no backups dir file, version 3
def test_migration_3_drops_empty_old_tables_without_a_backup(tmp_path):
    # make_old_db with no pass: after init_db old tables gone, no "*before-v3.db", no sqlite_sequence row for walks
def test_migration_3_copies_an_ended_pass_with_its_ids_and_backs_up_once(tmp_path, cfg):
    # frozen: begin, decide keep, end "finished"; pass_tables before == pass_tables after (same OLD_* columns, same values);
    # walks.kind == 'review', session_id NULL, cursor_rev 0, walk_items.read_at NULL; one "*before-v3.db" whose
    # user_version is 2 and holds the pass; init_db again: still one backup, same rows
def test_migration_3_carries_a_live_pass_mid_way_exactly(tmp_path, cfg):
    # parity_world; frozen: begin; keep t:A (decided via the tray); judge the planner evidence of t:B through the tray
    # (answered); Next from t:C (passes 1, passed_at set); the recording's group in the pass; seen by connector and skill
    # with said records and by aloud; then old_view = frozen.view(...), old_now = frozen.now(...) on a backup-API copy
    # (unmigrated). init_db the original: pass_tables equal; norm(review_pass.view(...)) == norm(old_view);
    # review_pass.now(...) == old_now; said_by(live, d) equal for each driver
def test_the_tray_and_aloud_rows_are_untouched_by_the_migration(tmp_path, cfg):
    # a tray row deciding an item, an aloud session row with pass_id; tray, tray_rev, aloud_sessions, aloud_read byte-equal
def test_new_walks_continue_the_old_numbering(tmp_path, cfg):
    # old: five passes, sqlite_sequence for review_passes set to 7; after: sqlite_sequence walks == 7; a fresh begin's id == 8
def test_migration_3_refuses_a_walks_table_that_holds_rows(tmp_path, cfg):
    # an old db plus one row inserted into walks: init_db raises RuntimeError; user_version 2; review_passes rows intact;
    # walks holds only that row; not in a transaction
def test_the_read_only_commands_never_migrate_a_version_2_database(tmp_path, cfg):
    # old db with a live pass; run `python -m factotum aloud-report`, `links-check`, `effective`, `view most_important`
    # (subprocess, FACTOTUM_DB/FACTOTUM_CONFIG set, PATH=/usr/bin:/bin): user_version still 2, review_passes rows intact, no walks rows
def test_a_phone_following_across_the_deploy_sees_the_same_pass(tmp_path, cfg):
    # old db, live pass at t:2 after a Next; v = frozen view (the phone's). init_db; TestClient on it:
    # GET /api/review/pass/now has pass_id == v["id"], rev == v["rev"], state, cursor_key equal (the follow would not redraw);
    # POST /api/review/pass/{id}/move {to: next, from: v["cursor_key"]} moves, and its answer under norm equals what
    # frozen.move then frozen.view give on a backup copy of the unmigrated db
def test_the_connectors_said_record_survives_the_migration(tmp_path, cfg):
    # old db: connector review_start / review_next read t:1 and t:2 out (said); t:3 never read. After init_db:
    # review_decide keep on t:2 answers staged (no read-back); on t:3 answers the "not looked at yet" read-back
    # (the same answers a never-migrated database gives for the same calls, built by the new code)
def test_old_code_on_a_migrated_database_loses_only_the_cursor(tmp_path, cfg):
    # migrated db with a live walk and a tray row; executescript the frozen DDL (the old SCHEMA's part); frozen.begin_or_resume
    # begins a new pass (id 1 in the old table), the tray row still decides its item, walks untouched (the rollback the design describes)
def test_aloud_restart_snapshots_the_walk_tables():
    # text of tools/aloud_restart.py names "walks" and "walk_items" in ROWS and not "review_passes" (the tool is never imported)
```
- [ ] **Step 2: Run** the file. Expected: FAIL (no `walks` table).
- [ ] **Step 3: Implement** `SCHEMA`, migration 3, the SQL in `review_pass`, `review_mcp` and `turns`, and `ROWS`. Make the renames in the six test files listed, and nothing else in them.
- [ ] **Step 4: Run** the file, `tests/test_review_walk_parity.py` (the golden and the differential must pass unchanged across the storage move), `tests/test_review_pass.py tests/test_review_groups.py tests/test_stage3_review_tools.py tests/test_aloud_session.py tests/test_stage5.py tests/test_usage.py tests/test_stage4_store.py tests/test_merge_byhand.py`, then the suite. Expected: PASS.
- [ ] **Step 5: Commit** with a message like: "Move Review's passes into the general tables walks and walk_items through migration 3, which backs the database up when a pass exists, copies every pass and item with its ids, revision, cursor and drivers' record kept, continues the id sequence, refuses tables that already hold walks and drops the old tables, with the pass's SQL, the three raw reads and aloud_restart's snapshot on the new tables, test SQL renamed, and tests on databases built by the old code: empty, ended, live mid-way with a group and three drivers, a phone following across the deploy, the connector's said record and the read-only commands".

### Task 3: The engine, part one: the kind, the plan and the reads

**Files:**
- Create: `factotum/walk.py`, `tests/test_walk_engine.py`
- Modify: `factotum/review_pass.py` (the plan :81-295 and the reads :404-447 move to the engine; `REVIEW` and its hooks extracted in place), `factotum/review_mcp.py` (`_waiting`, `_arrived`), `factotum/aloud/turns.py` (`group_ids`)

**Interfaces:**
- Consumes: Task 2's tables; `tray.read`; `definitions.due_sort`; `review_decide.Refused` / `Gone` / `Stale`.
- Produces:
```python
# factotum/walk.py — the engine. Imports none of review_queue, review_pass, suggestions, recommend, lifecycle.
UNDECIDED = ("waiting", "passed"); SETTLED = ("decided", "answered")
MOVES = ("next", "back", "goto", "first", "continue", "end"); MAX_ITEMS = 500; SAID_KEPT = 40
Refused, Gone, Stale = review_decide.Refused, review_decide.Gone, review_decide.Stale
class NoWalk(LookupError)                     # text: kind.words["not_found"].format(id=str(walk_id)[:20])
class Ended(Exception)                        # text: kind.words["ended"]
Plan                                          # today's review_pass.Plan (:81-103), moved unchanged
@dataclass(frozen=True)
class Groups:
    alike: Callable[[sqlite3.Connection, dict, dict, date], dict[str, dict]]   # {member key: {base, prov}}
    form: Callable[[dict], bool]
    min: int
    max: int
@dataclass(frozen=True)
class Kind:
    name: str
    shared: bool                              # one live walk for every device, session_id NULL
    day_bound: bool                           # a write on another day's walk raises Ended; the next begin ends it another_day
    arrivals: bool                            # source items the walk does not hold arrive (False: only the keys given at begin)
    ends: tuple[str, ...]
    drivers: tuple[str, ...]
    words: dict[str, str]                     # needs not_found, ended, no_item, moved_meanwhile, not_group, not_member, group_note?, …
    source: Callable[[sqlite3.Connection, dict, date, dict], dict]   # {"tasks": [entry], "cards": [entry]}, each entry with "key"
    state: Callable[[str, dict | None, dict | None, dict, set, set], str]   # (key, stored, entry, deciding, keys, evs)
    place: Callable[[dict, date, dict | None], tuple] | None = None         # arrivals' order; urgent when place(...)[0] == 0
    groups: Groups | None = None
    cap: Callable[[dict], int | None] = lambda cfg: None                     # the checkpoint after this many; None: none
    on_open: Callable[[sqlite3.Connection, dict, date], None] | None = None
    on_arrive: Callable[[sqlite3.Connection, date, list[str], dict[str, dict]], None] | None = None   # (conn, today, keys, entries)
    stage: Callable[..., tuple[dict, object]] | None = None   # (conn, cfg, today, P, key, option, args, *, from_chat, origin, device)
                                                               #   -> ({keys, removed, said}, what moves_on judges)
    moves_on: Callable[[dict | None, str, object], bool] = lambda entry, key, decision: False
    ends_after_apply: Callable[["Plan"], bool] = lambda P: False
KINDS: dict[str, Kind]
def register(kind: Kind) -> Kind
def unregister(name: str) -> None             # for tests
def item_kind(key: str) -> str                # t → task, s → card, g → group (today's _kind)
def trows(tray_entries) -> list[tuple[str, dict, dict]]                     # today's _trows
def after(P: Plan, cur: str | None, skip_cur: bool = False) -> tuple[str | None, bool]   # today's _after
def plan(kind: Kind, row: dict, stored: list[dict], source: dict, tray_entries, today: date,
         alike: dict | None = None, form: bool = False, cfg: dict | None = None) -> Plan    # today's plan, Review's parts through hooks
def live(conn, kind: str, *, session_id: int | None = None) -> dict | None    # by kind and IFNULL(session_id, 0), through idx_walk_live
def row(conn, walk_id, *, kind: str | None = None) -> dict                     # NoWalk when missing or of another kind
def items(conn, walk_id: int) -> list[dict]                                    # ORDER BY pos (today's _stored)
def read(conn, cfg, today: date, row: dict, *, source: dict | None = None, tray_entries=None) -> tuple[dict, Plan]
def drivers(row: dict) -> dict; def said_by(row: dict, driver: str) -> dict
def members(conn, walk_id: int, key: str) -> list[int]       # members_json's ints; [] for none or unreadable
def arrived(conn, walk_id: int, key: str) -> bool             # arrived_at is set
def started_at(conn, walk_id: int) -> str                     # "" when none
# factotum/review_pass.py — Review's kind and facade
REVIEW: walk.Kind     # name "review", shared, day_bound, arrivals; ends ENDS; drivers DRIVERS; words WORDS (+ "not_found": "no review {id}");
                      # source → review_queue.items; state → _state; place → review_queue.order_key; groups → Groups(alike,
                      # lambda cfg: bool(C.value(cfg, "review.group_alike")), GROUP_MIN, GROUP_MAX); cap → _cap; on_open → _open
                      # (suggestions.session); on_arrive → _offered (the stamp and the entries in memory, :544-552); stage → _stage
                      # (:709-730, answering (out, the option or the rec dict)); moves_on → _decision; ends_after_apply → not P.undecided()
plan = functools.partial(walk.plan, REVIEW)
Plan = walk.Plan; UNDECIDED = walk.UNDECIDED; SETTLED = walk.SETTLED; SAID_KEPT = walk.SAID_KEPT
NoPass = walk.NoWalk; Ended = walk.Ended
def live(conn) -> dict | None                # walk.live(conn, "review")
def _row(conn, pass_id) -> dict; def _stored(conn, pass_id) -> list[dict]
def _plan(conn, cfg, today, row, queue, tray_entries=None) -> Plan; def _read(conn, cfg, today, row, queue=None) -> tuple[dict, Plan]
def _drivers(row) -> dict                    # walk.drivers
```
  Kept in `review_pass`, because other modules or tests use them: `_read`, `_plan`, `_drivers`, `_decision`, `_cap`, `_entry`, `_title`, `groupable`, `alike`, `options`, `WORDS`, `GROUP_MAX`, `DRIVERS`, `driver_of`. `_state`, `_answered`, `EVIDENCE_REASONS`, `ANSWERABLE`, `groupable`, `alike`, `_alike_of`, `_shown`, `_group_rec`, `_keep_all_steps`, `_stage_steps`, `_stage_many` and `_decision` stay there as Review's own. `_mstate`, `_gstate` and the group placement go to the engine. In this task `review_pass`'s writes keep their code but call the extracted hooks (`_open`, `_offered`, `_stage`), so nothing behaves differently. `review_mcp._waiting` uses `walk.started_at`, `_arrived` uses `walk.arrived(w, pass_id, key) and key in review_pass.said_by(...)`, and `turns.group_ids` uses `walk.members(conn, p["id"], front)`.
- Rules a body must follow: `walk.plan` is today's `plan` line for line, with four substitutions:
  - `review_queue.order_key` → `kind.place`;
  - `_state` → `kind.state`;
  - `GROUP_MIN` / `GROUP_MAX` → `kind.groups.min` / `.max`;
  - with `kind.arrivals` False, no queue item arrives, and with `kind.groups` None, nothing is grouped or dissolved.
  
  `walk.read` finds the kind by `row["kind"]`. Its `source` defaults to `kind.source(conn, cfg, today, row)`, and it passes `alike` / `form` from `kind.groups` when there are groups.

- [ ] **Step 1: Write the failing tests** (`tests/test_walk_engine.py`). Its fixture `test_kind` registers a kind `test_list` and unregisters it after: not shared, not day-bound, no arrivals, no groups, cap None. Its source builds an entry `{"key": "t:<id>", "task": row}` for every stored key whose task exists. Its state is `decided` when the tray decides the key, `closed` when the task is not open, else `passed` / `waiting`. Its words are `{"not_found": "no test walk {id}", "ended": "test walk ended", "no_item": "not in this test walk", "moved_meanwhile": "test walk moved", "not_group": "no groups here", "not_member": "no member"}`.
```python
def test_the_engine_imports_none_of_reviews_modules():
    # ast of factotum/walk.py: no import (top-level or inside a function) of review_queue, review_pass, suggestions, recommend, lifecycle
def test_review_pass_plan_is_the_engines_plan_with_review(conn, cfg):
    # parity_world, a live pass: review_pass.plan.func is walk.plan and .args == (review_pass.REVIEW,); _read's Plan == walk.read's
def test_a_kind_without_arrivals_keeps_its_stored_order(conn, cfg, test_kind):
    # stored t:3, t:1, t:2 (pos 1, 2, 3) and t:4 open in the db: plan order == ["t:3", "t:1", "t:2"]; t:4 never arrives
def test_a_closed_task_keeps_its_place_in_a_test_walk(conn, cfg, test_kind):
    # t:1 done by a batch: states == {"t:3": "waiting", "t:1": "closed", "t:2": "waiting"}; shown() keeps it; undecided() leaves it out
def test_a_kind_without_groups_never_groups(conn, cfg, test_kind):
    # three tasks of one recording stored: no members, no dissolved, no regrouped
def test_walk_live_reads_through_its_index(conn, cfg):
    # EXPLAIN QUERY PLAN of the statement walk.live runs mentions "idx_walk_live"
def test_live_is_per_kind_and_session(conn, cfg, test_kind):
    # a live review walk and a live test_list walk for session 7: live(conn, "review") is the first, live(conn, "test_list",
    # session_id=7) the second, live(conn, "test_list") None
def test_a_walk_of_another_kind_is_not_reviews(conn, cfg, test_kind):
    # a test_list walk id: review_pass._row raises review_pass.NoPass with text "no review <id>"; TestClient
    # POST /api/review/pass/<id>/move answers 404 {"detail": "no review <id>"}
def test_members_arrived_and_started_at_read_the_walk(conn, cfg):
    # a pass with a group: walk.members == the group's ids; arrived True for the front, False for one not reached;
    # started_at == the row's; review_mcp._waiting / _arrived and turns.group_ids answer as before (the golden covers the rest)
def test_the_reads_run_on_a_query_only_connection(conn, cfg, tmp_path):
    # walk.live, row, items, read, members, arrived, started_at on PRAGMA query_only = ON
```
- [ ] **Step 2: Run** the file. Expected: FAIL (`No module named 'factotum.walk'`).
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the file, `tests/test_review_walk_parity.py`, `tests/test_review_pass.py tests/test_review_groups.py tests/test_stage3_review_tools.py tests/test_aloud_turns.py tests/test_mcp_aloud.py`, then the suite. Expected: PASS, with no existing test file changed.
- [ ] **Step 5: Commit** with a message like: "Add factotum/walk.py with the kind, the plan of states and the walk's reads, make review_pass's plan the engine's plan with Review's kind and extract Review's hooks in place (its source, states, arrivals' order, alike groups, cap, the day's suggestions, the offered stamp, staging and moving on), and read a group's members, an arrival and a pass's start through the engine, with a test-only kind that keeps its order, keeps a closed task in place and never groups, and the engine importing none of Review's modules".

### Task 4: The engine, part two: the writes

**Files:**
- Modify: `factotum/walk.py`, `factotum/review_pass.py` (`_Write` :495-569 removed; `begin_or_resume` :574-616, `move` :619-680, `decide` :683-747, `regroup` :873-918, `end` :921-926, `after_apply` :929-951, `seen` :957-974 delegate), `tests/test_walk_engine.py` (append)

**Interfaces:**
- Consumes: Task 3's `Kind`, `REVIEW` and reads; `tray.read` / `rev` / `decided`; `db.begin_write`, `now_iso`.
- Produces:
```python
# factotum/walk.py
def begin(conn, cfg, today: date, kind: str, *, by: str, session_id: int | None = None, keys: list[str] | None = None,
          view: dict | None = None, parent_id: int | None = None, fresh: bool = False) -> tuple[dict, dict]   # (row, source)
    # shared kind: today's begin_or_resume to just before the View (another_day / replaced ends, on_open, insert, persist,
    # the first arrival, end / empty), else a resume (on_open, persist, save when dirty); IntegrityError → resume, as today.
    # session kind: the session's live walk of this kind ends `replaced`, a new row over `keys` (pos 1..n, in order; Refused
    # over MAX_ITEMS or with no keys), view_json / parent_id stored, the first key arrives. No commit.
def persist(conn, cfg, today: date, row: dict, *, by: str | None) -> tuple[dict, dict]
def move(conn, cfg, today: date, walk_id: int, to: str, *, key=None, from_key=None, by, kind: str | None = None) -> dict
def decide(conn, cfg, today: date, walk_id: int, key: str, option, *, args=None, note=None, from_chat=None, origin: str,
           device=None, by, kind: str | None = None) -> dict            # {keys, removed, said, advanced}
def regroup(conn, cfg, today: date, walk_id: int, key: str, op: str, *, task_id=None, by, kind: str | None = None) -> dict
def end(conn, walk_id: int, why: str) -> None          # ValueError for a why the row's kind does not end with; a missing row: nothing
def after_apply(conn, decided, batch_id, *, cfg=None, today=None, kinds: tuple[str, ...] | None = None) -> None
    # every live walk (of `kinds`; None: every kind) holding a decided key, or a group holding a decided member, gets done_batch_id;
    # with cfg and today, a walk whose kind's ends_after_apply holds (a day_bound walk only on its day) ends `applied`; rev + 1 otherwise when changed
def seen(conn, walk_id: int, driver: str, *, said: dict | None = None) -> None    # Refused for a driver its kind does not name
# factotum/review_pass.py — the facade, signatures unchanged
def begin_or_resume(conn, cfg, today, *, by, fresh=False) -> dict      # walk.begin(..., "review", ...) then _view(conn, cfg, today, row, source)
def move(conn, cfg, today, pass_id, to, *, key=None, from_key=None, by) -> dict          # walk.move(..., kind="review")
def decide(conn, cfg, today, pass_id, key, option, *, args=None, note=None, from_chat=None, origin, device=None, by) -> dict
def regroup(conn, cfg, today, pass_id, key, op, *, task_id=None, by) -> dict
def end(conn, pass_id, why) -> None
def after_apply(conn, decided, batch_id, *, cfg=None, today=None) -> None                 # walk.after_apply(..., kinds=("review",))
def seen(conn, pass_id, driver, *, said=None) -> None; def said_by(row, driver) -> dict
```
- Rules a body must follow:
  - The write is today's `_Write`: `persist`, `arrive`, `forward` and `save`, with `kind.cap`, `kind.on_arrive` and the kind's words.
  - `save` is one `UPDATE walks SET …, rev = rev + 1[, cursor_rev = cursor_rev + 1] WHERE id = ? AND rev = ?`. `cursor_rev` rises exactly when the saved `(state, cursor_key)` differs from the row's.
  - `decide` is today's `decide`, with the staging and the rec checks through `kind.stage` and the moving-on test through `kind.moves_on`. The developer-facing texts (`unknown move …`, `unknown change …`, `unknown driver …`, `unknown end …`) move unchanged. Every other text a person reads comes from `kind.words`.
  - `kind=` on a write makes a walk of another kind raise `NoWalk`.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_walk_engine.py`):
```python
def test_every_walk_write_takes_the_write_lock_first_and_never_commits(conn, cfg):
    # for begin, move, decide, regroup, end, after_apply, seen: conn.in_transaction after the call; a spy on db.begin_write
    # (walk's name) sees the call before the first statement that reads walks
def test_a_stale_rev_writes_nothing(conn, cfg, tmp_path):
    # two connections read the walk at rev r; the first's move commits; the second's decide raises Stale "the review moved
    # meanwhile; read it again" and leaves the walk as the first left it
def test_cursor_rev_rises_only_when_the_cursor_or_the_state_changes(conn, cfg):
    # begin → cursor_rev c; seen → c; a Pin on the front (stays) → c; Next → c + 1; the checkpoint (state change, same key) → c + 2
def test_a_session_walk_begins_over_its_keys_and_replaces_the_sessions_last(conn, cfg, test_kind):
    # begin test_list for session 7 over [t:3, t:1]: order kept, cursor t:3, arrived_at set on t:3 only, no last_offered_at
    # written; a second begin for session 7 ends the first `replaced`; session 8's walk and the review walk stay live
def test_more_than_max_items_or_none_is_refused(conn, cfg, test_kind):
    # 501 keys → Refused, nothing written; [] → Refused
def test_one_live_walk_per_kind_and_session(conn, cfg, test_kind):
    # a direct INSERT of a second live test_list walk for session 7 raises sqlite3.IntegrityError
def test_a_test_walk_never_moves_on_and_never_ends_on_an_apply(conn, cfg, test_kind):
    # its stage hook stages done on the front through review_decide.stage; advanced False, cursor unchanged; tray.apply:
    # the item has done_batch_id via walk.after_apply(kinds=None), the walk is still live
def test_after_apply_tells_only_the_kinds_named(conn, cfg, test_kind):
    # review_pass.after_apply after an Apply deciding keys in both walks: only the review walk's items change
def test_every_sentence_a_walk_raises_is_its_kinds(conn, cfg, test_kind):
    # NoWalk "no test walk 99", Ended "test walk ended" (after end), goto a missing key "not in this test walk",
    # regroup "no groups here"
def test_hooks_look_their_callees_up_at_call_time(conn, cfg, monkeypatch):
    # monkeypatch suggestions.session and review_queue.items with spies: review_pass.begin_or_resume reaches both
def test_two_devices_one_cursor_the_stale_next_moves_nothing(cfg, tmp_path):
    # TestClient: Desk and Phone both read t:1 in front; Desk's next {from: t:1} moves to t:2; Phone's next {from: t:1}
    # answers moved False, why "moved", by "page · Desk", and the walk's rev is Desk's; the pass in both answers is the same
def test_a_turn_whose_write_follows_a_move_mid_turn_is_dropped(tmp_path, cfg):
    # tests/test_aloud_turns.py's Aloud world: a typed "keep" turn opened on t:1; on a second connection BEGIN IMMEDIATE and
    # walk.move next from t:1 held open; turns.take on a thread blocks; commit the move; the turn answers how "dropped",
    # what "moved" or "pressed", the tray holds no new row; a second case where the stored cursor lags (the group in front
    # collapsed to one task) passes the guard through front_seen and stages Keep on that task
def test_an_apply_that_ends_the_walk_while_aloud_asks(tmp_path, cfg):
    # one undecided item left, a risky close asked by a typed "done" (question stored); POST /api/tray/apply decides the
    # rest: the walk ends `applied` (walks.end_why), aloud_sessions.question_json is NULL, presses + 1; a typed "yes" then
    # answers the session's no_review sentence (turns.SAID) and stages nothing
```
- [ ] **Step 2: Run** the file. Expected: FAIL (no `walk.begin` and so on).
- [ ] **Step 3: Implement.** Remove `_Write` from `review_pass` once nothing calls it.
- [ ] **Step 4: Run** the file, `tests/test_review_walk_parity.py` (also once by hand with `FACTOTUM_PARITY_SEEDS=200`; report the time and the result), every test file that names `review_pass`, `tray`, `aloud` or `review` (the 31 files of `ls tests | grep -i -E "review|pass|tray|aloud|stage3"`), then the suite. Expected: PASS, with no existing test file changed.
- [ ] **Step 5: Commit** with a message like: "Move the walk's writes into the engine (begin and resume, the arrivals and the offered stamp through Review's hook, the cursor and its revision, the checkpoint, moves that name their item, decisions staged and moved on by the kind, regroups, ends, what an Apply tells a walk and what each driver read out), leave review_pass as Review's kind and facade with every public name and the View unchanged, and pin two devices on one cursor, a spoken turn overtaken by a move, an Apply that ends the walk while aloud asks, and a session walk over given keys for stage 2".

### Task 5: One reading of a Top rank, and the Top number said as the rail shows it (carried items 2, 3, 9)

**Files:**
- Modify: `factotum/definitions.py` (new `top_places`), `factotum/brief.py:75`, `factotum/planner.py:49`, `:84`, `factotum/mcp_server.py` (`tasks_query`: :390, :392-394), `factotum/views.py:405`, `:816`, `:933`, `factotum/summary.py:61`, `factotum/search.py:381`
- Create: `tests/test_top_rank.py`

**Interfaces:**
- Consumes: `definitions.top_rank`, `definitions.orders`, `definitions.is_later`.
- Produces:
```python
# factotum/definitions.py
def top_places(rows: list[dict], cfg: dict | None = None) -> dict[int, int]
    # the Top rail's numbers: every row whose top_rank(t) is not None, Later rows included, ordered by orders(cfg)["top"]; 1-based
```
- Rules a body must follow:
  - **Membership** at every listed site is `definitions.top_rank(t) is not None`.
  - **Sorts.** The brief's Top sorts by `definitions.top_rank`. The planner's and `tasks_query`'s orders read `top_rank(t)` where they read the raw value.
  - **The Top number.** `views.run` numbers with `top_places(rows, cfg)` over its as-applied rows. `tasks_query` numbers with `top_places(<every open row as stored>, ctx.cfg)`: the tool answers from the database as it is (stage 0), so it reads no tray, and a staged Pin is numbered once it is applied (the lead's amendment).
  - **Review is not touched.** Review's own readers keep their raw reads in this stage, so nothing on Review changes: `lifecycle.py:35`, `:66`, `:123`, `review_queue.py:236`, `review_pass.py:314`, `:1037`, `review_decide.py:541`.

- [ ] **Step 1: Write the failing tests** (`tests/test_top_rank.py`):
```python
def test_a_text_rank_never_fails_the_brief_the_planner_or_tasks_query(conn, cfg):
    # task 1 top_rank "2" (a hand edit, written by SQL), task 2 top_rank 1: brief.build, planner.bundle, mcp_server.tasks_query
    # answer; task 1 is not on the brief's Top list nor numbered by tasks_query; task 2 is first
def test_top_membership_is_top_rank_everywhere_outside_review(conn, cfg):
    # the same rows: views.screen_lists top == [2]; views.run("top") ids == [2]; summary.focus does not treat task 1 as Top;
    # search's "top" filter finds only task 2
def test_no_reader_reads_a_top_rank_by_itself():
    # scan factotum/*.py and factotum/aloud/*.py (but definitions.py) for `.get("top_rank")` and `["top_rank"]`; every hit is
    # in ALLOWED: the Review readers above ("stage 2 moves them with the walk's kinds"), the writers in batches.py, views' overlay
    # and LAID_OVER, spoken's change words, review_decide / review_mcp / tray reading a staged entry, planner.py:85's prompt text
def test_the_top_number_said_is_the_rails(conn, cfg):
    # ranks 1, 2, 3, 4; the third set for Later: views.run("most_important") and tasks_query say the fourth task's why as
    # "It's fourth on your Top list." (spoken.why_words); a staged pin_top on a fifth task numbers it 5 in views.run (as applied), while tasks_query (as stored) gives that task no Top why until the pin is applied
def test_top_places_is_the_rails_order():
    # rows ranks 3, 1, 2 and one with no rank: {id of 1: 1, id of 2: 2, id of 3: 3}; a Later row keeps its number
def test_nothing_but_tests_reads_definitions_ORDERS():
    # scan factotum/: no `definitions.ORDERS` / `Df.ORDERS` / `ORDERS[` outside definitions.py (orders(cfg) everywhere)
```
- [ ] **Step 2: Run** the file. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the file, `tests/test_tasks_query_views.py tests/test_views.py tests/test_brief_summary.py tests/test_screen_lists.py tests/test_lists_robust.py tests/test_definitions.py tests/test_review_walk_parity.py`, then the suite. Expected: PASS.
- [ ] **Step 5: Commit** with a message like: "Read a Top rank through definitions.top_rank wherever a reader outside Review orders by it or decides Top membership (the brief, the planner, tasks_query, the screen's Top list, the top view, the summary, Search's filter), so a rank written by hand as text no longer fails the morning brief, say the Top number the rail shows with Later rows kept in place through definitions.top_places, and pin that nothing outside the definitions reads ORDERS".

### Task 6: `tools/walk_parity.py`, the old build against the new on two copies

**Files:**
- Create: `tools/walk_parity.py`, `tests/test_walk_parity_tool.py`

**Interfaces:**
- Consumes: `git archive`, the backup API, `python -m factotum serve`.
- Produces:
```
python tools/walk_parity.py --copy-of DB [--old REV (default 00c6c5a)] [--new REV (default HEAD)] [--out DIR]
                            [--config PATH] [--port-old 8752] [--port-new 8753]
```
  The tool:
  1. Makes `git archive` trees of `--old` and `--new` under `DIR/old-tree` and `DIR/new-tree`.
  2. Makes two backup-API copies of DB, `DIR/old/copy.db` and `DIR/new/copy.db`; the source is opened read only, once.
  3. Records on the old copy: `PRAGMA user_version`, the row counts of `review_passes` and `review_pass_items`, and the live pass's id, rev, state, cursor_key, looked, lap and the sha256 of `drivers_json`. It also counts tasks whose `snoozed_until` carries a time on the owner's day; this needs the item-1 note in the report.
  4. Serves each tree on its own copy (the Global Constraints' way, its `PATH` whole, `--no-scheduler`). The new server migrates its copy.
  5. After the new server starts, records `user_version` 3, the counts of `walks` and `walk_items` (equal to the old counts), the live walk's same columns (equal), `sqlite_sequence` for `walks` (at least the largest id), no old tables, and one `*-before-v3.db` in `DIR/new/backups/`.
  6. Asks both servers the same reads (`GET /api/review/pass`, `/api/review/pass/now`, `/api/review`, `/api/review/count`, `/api/tray`), then the same script of writes: `POST /api/review/pass`; `next` from the front; `back`; a `keep` on the front through `/api/review/decide`; `undecide`; `one_by_one` on the first group, if any; `first`; `end`. It compares each answer normalised as `tests/review_parity.norm` does (the code is copied into the tool, not imported).
  7. Writes `DIR/walk_parity.md` and `.json`. The first line of each warns that they hold the owner's data and must never be committed. Every difference is listed by step, JSON path and the hashes of the two values, with no task text. It stops both servers by PID on every exit.
  
  Exit 0 when everything is equal, 1 on any difference or a count that does not match, 2 when it could not run. It refuses port 8750, an `--out` inside the repository, and a DB path that does not exist. It is free (no `claude` can be found on its servers' `PATH`) and is never imported by a test.

- [ ] **Step 1: Write the failing tests** (`tests/test_walk_parity_tool.py`, subprocess only):
```python
def test_the_tool_refuses_the_live_port_an_out_inside_the_repository_and_a_missing_db(tmp_path):
    # --port-new 8750 → exit 2 and "never port 8750" on stderr; --out <worktree>/x → exit 2; --copy-of /nope → exit 2;
    # nothing was started (no process listening on 8752 / 8753 afterwards)
def test_the_tool_says_what_it_does_in_its_help():
    # --help exits 0 and names --copy-of, --old, --new and "free"
```
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.** **Step 4:** Run the file, then the tool by hand once on a fresh copy of a test world (a database built by `tests/review_parity.parity_world` and written to the scratchpad, never the live one), with `--old 00c6c5a --new HEAD`. Expected: exit 0. Then run the suite.
- [ ] **Step 5: Commit** with a message like: "Add tools/walk_parity.py, run by hand and free, which serves the old and the new build on two backup-API copies of a database, checks that migration 3 carried every pass and item with the live pass unchanged, and compares Review's answers to the same reads and the same script of moves and decisions, reporting differences without task text".

### Task 7: Review reads a Later as Today does (carried item 1: THE ONE VISIBLE DIFFERENCE)

**What the owner would notice:** a task he set aside until a time today (a `snoozed_until` such as `2026-11-24T15:00`, which only a connector, a skill or a hand edit writes, since Review's own Later and the commands write dates) no longer comes back on Review, the Review count or the review nudge that day. It returns the next day, exactly as Today and Timeline already hide it (stage 0, Ruling 5). A Later of a date alone, and every other task, is unchanged. This task is its own commit, so the lead can deploy stage 1 without it by reverting that commit alone.

**Files:**
- Modify: `factotum/lifecycle.py:78-80` (`review_reasons`), `factotum/review_pass.py:1126` (`_settled`)
- Create: `tests/test_review_later.py`

**Interfaces:**
- Consumes: `definitions.is_later(t, today)`.
- Produces: no new name. `review_reasons` returns `[]` when `definitions.is_later(task, today)`; `_settled` words a task as set for later when `definitions.is_later(item["task"], today)`.

- [ ] **Step 1: Write the failing tests** (`tests/test_review_later.py`, D = 2026-11-24):
```python
@pytest.mark.parametrize("until,off", [("2026-11-24T15:00", True), ("2026-11-24", False), ("2026-11-25", True),
                                       ("2026-11-23T23:00", False), (None, False)])
def test_review_and_today_read_later_alike(until, off, cfg):
    # a task otherwise New: (lifecycle.review_reasons(t, D, cfg, None) == []) is off, and equals definitions.is_later(t, D)
def test_a_later_with_a_time_today_is_off_review_all_day(conn, cfg):
    # review_queue.items, undecided_count and count leave it out at 00:30 and at 23:30 of D (reminders.local_now patched)
def test_a_timed_later_item_left_in_a_walk_reads_set_for_later(conn, cfg):
    # a pass holding t:1; then snoozed_until "<D>T15:00" by a batch: the View's list row for t:1 is settled and
    # review_pass.entry(..., "t:1")["settled"] == "It is set for later."
```
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement** the two lines. **Step 4:** Run the file, `tests/test_review_walk_parity.py` (its worlds hold no timed Later, so it stays green), `tests/test_core.py tests/test_review_order.py tests/test_review_pass.py`, then the suite. Expected: PASS.
- [ ] **Step 5: Commit** with a message like: "Make Review read a Later through definitions.is_later as Today, the views, the brief and the summary do, so a task set aside until a time today stays off Review and its count all that day instead of coming back at midnight, and word such an item in a walk as set for later".

### Task 8: The documents

**Files:** Modify `SPEC.md`, `docs/SETUP.md`, `CLAUDE.md`.

- [ ] **Step 1: SPEC.md**:
  - §4: the `walks` and `walk_items` tables replace `review_passes` and `review_pass_items`, with each column's meaning and which stage uses it. "The pass" becomes "The walk, and Review's pass as its kind `review`". Migration 3 and `user_version` 3.
  - §5: Review reads a Later as `is_later` (Task 7), and the Top number said is the rail's (Task 5).
  - §15: `tasks_query`'s Top number.
- [ ] **Step 2: docs/SETUP.md §18**, a note for this release:
  - The first start runs migration 3, with a backup `data/backups/factotum-<time>-before-v3.db` when any pass exists.
  - A Review pass open at the deploy is carried, and the owner resumes where he was. A live Review aloud session ends at the restart, as at every restart.
  - Restart any Claude Code session that uses the `factotum-review` skill: its old server's review tools fail with "no such table: review_passes" until then (§22 gets the same line).
  - A rollback is the previous commit and a restart. The old code makes empty pass tables and begins a new pass, so Review's cursor, laps and the tools' `said` record are lost, never a decision or the tray. A second forward after a rollback resumes the walk as it was before the rollback, and passes made during the rollback stay unread in the old tables. The backup is the exact restore, at the cost of everything after it.
  - `tools/walk_parity.py` and what it proves.
- [ ] **Step 3: CLAUDE.md**:
  - The phase paragraph: one sentence for stage 1 (2026-11-2x, plan this file).
  - Where-things-live: a row for the walk (`factotum/walk.py`: `Kind`, `Groups`, `KINDS`, `register`, `plan`, `read`, `live`, `row`, `items`, `begin`, `persist`, `move`, `decide`, `regroup`, `end`, `after_apply`, `seen`, `said_by`, `members`, `arrived`, `started_at`, `MAX_ITEMS`). The Review-as-a-pass row names `REVIEW` and the facade. A row for the parity harness (`tests/frozen/`, `tests/review_parity.py`, `tests/golden/review_walk.json`, `tools/walk_parity.py`).
  - The tools list gains `walk_parity.py`.
  - Conventions, each dated:
    - "A pass holds keys and order" becomes "A walk holds keys and order", naming `walks` and `walk_items`.
    - "Review's pass is the walk of kind `review`; `review_pass` is its kind and facade, and every caller outside `walk.py` and `review_pass.py` calls the facade (tests monkeypatch it)".
    - "`walk.py` imports no Review module, and a hook looks its callee up when called".
    - "`cursor_rev` rises only when the item in front or the state changes".
    - "Migration 3 kept every pass id: `aloud_sessions.pass_id`, a batch's `cause.pass` and the confirm token's `pass` name walks".
    - "The frozen pass and the golden file are never edited; a change to Review's answers is a new recording made deliberately in a stage that changes them, never to make a test pass".
    - The Later convention (:1143-1148) is rewritten: Review now reads `is_later` too.
    - "Every reader outside Review reads a Top rank through `definitions.top_rank`; Review's readers move in stage 2".
    - "The Top number said is `definitions.top_places`, the rail's".
- [ ] **Step 4: Run** the suite. **Step 5: Commit** with a message like: "Bring SPEC, SETUP and CLAUDE.md up to date with stage 1 of the assistant: the walk and its tables, Review as its first kind behind the same facade, migration 3 with its backup, carried pass, rollback and the skill sessions to restart, the parity harness and tool, a timed Later off Review, one reading of a Top rank and the rail's number said".

### Task 9: THE LOOK, and the rehearsal on a copy (for the lead before the deploy; nothing committed)

All output goes to the lead's scratchpad folder `stage1-look/` (the lead names it; never inside the repository). Nothing of the owner's data is committed or published.

- [ ] **Step 1: Copies.** Make one backup-API copy of the live database (read once), then `a/copy.db` and `b/copy.db` made from it by the backup API, each in its own folder. Make the `BEFORE` tree with `git archive 00c6c5a` and the `AFTER` tree with `git archive <the stage's head>`, each in its own folder (the lead's amendment: never the worktree, where another agent may be writing). Both servers start with `FACTOTUM_CONFIG=/home/robert/factotum/config/factotum.yaml`, so Review shows his own items per sitting, recommendations and groups. The process reads that file and the builder never opens, prints or quotes it. If a server refuses to start on it, stop and report; do not fall back to the fixture silently. One server at a time, unless a step says two, each `--no-scheduler` with `PATH=/usr/bin:/bin`.
- [ ] **Step 2: The rehearsal.** On `b/copy.db`, before and after the new server's first start, record:
  - `PRAGMA user_version` (2, then 3);
  - the counts of `review_passes` / `review_pass_items` against `walks` / `walk_items`;
  - the live pass's id, rev, state, cursor_key, looked, lap and the sha256 of `drivers_json` against the live walk's;
  - `sqlite_sequence` for `walks`;
  - the backup file in `b/backups/`;
  - how long the start took (the log's timestamps).
  
  Start it a second time: no second backup, same rows. Then run `tools/walk_parity.py --copy-of <the one copy> --old 00c6c5a --new HEAD`. If the copy holds a task set aside until a time today (the tool counts them), run it also with `--new` at Task 6's commit and report Task 7's effect separately as the number of such tasks. Expected: exit 0.
- [ ] **Step 3: Screenshots**, each at 1280×900 and at 390×844 (touch and mobile emulation), of both builds with the same presses in the same order, named `review-<what>-<before|after>-<1280|390>.png`: the item in front; the list open; a group (if the copy has one); the checkpoint (Next until it shows); "Take back" on a decided item; the finished screen after End. Then two browser contexts on AFTER on one walk: one presses Next, the other shows "Moved on …" within 3 s.
- [ ] **Step 4: Review aloud.** Run `python -m factotum speech-check` on this machine. If it passes, run one session on each build in Chromium with its fake audio output and the real reading voice: typed "keep", "next" and "back", a tapped Yes to a question, Pause, Stop. Screenshot five bar states (Reading, Listening, a question with Yes / No, Paused, ended) at both sizes. If it does not pass, say so and show only what the page draws without a voice. Say plainly what cannot be shown without the owner: his own voice and words through the ear, his phone's microphone and earbuds, and the iPhone's permission across launches.
- [ ] **Step 5: The tools on copies.**
  - `tools/aloud_soak.py --copy-of <copy>` with no `--sentences` (free), once with `--app-root` BEFORE's tree and once with AFTER's tree: both must pass with no finding. If the speech environment cannot run here, report why.
  - `tools/aloud_restart.py --copy-of <copy>` on AFTER (stand-in Claude only, no `--real-claude`): what survived equals what it lists for BEFORE.
  - `FACTOTUM_PARITY_SEEDS=200` run of `tests/test_review_walk_parity.py`: its time and its result.
- [ ] **Step 6: Timing.** On each build, with the same copy state: the median of 20 `GET /api/review/pass/now` and of 10 `GET /api/review/pass`. AFTER must be within BEFORE × 1.25 + 5 ms; report both either way.
- [ ] **Step 7: Report** to the lead: the scratchpad paths, the rehearsal's before / after table, the parity result, the timings, the soak and restart results, item 1's count on his data, what could not be shown, and anything that looked wrong. No commit.

---

## What stage 2 needs from this stage

- **Tables.** `walks` with `kind`, `session_id`, `parent_id`, `view_json`, `stepping` and `cursor_rev` already present (unused but `cursor_rev`), and `walk_items.read_at` (unused). `idx_walk_live` on `(kind, IFNULL(session_id, 0))` for live walks, so one live walk per kind per session. No `ALTER` is needed.
- **Engine names, as built:**
  - `walk.Kind` (the fields of Task 3; stage 2 adds `offers` with a default, and the `list` / `one` kinds with `state` answering `closed`), `walk.Groups`, `walk.KINDS`, `walk.register`.
  - `walk.begin(conn, cfg, today, kind, *, by, session_id=None, keys=None, view=None, parent_id=None, fresh=False) -> (row, source)`: the session path is built and tested (ends the session's live walk of the kind `replaced`, at most `MAX_ITEMS` keys).
  - `walk.live(conn, kind, *, session_id=None)`, `walk.row(conn, walk_id, *, kind=None)`, `walk.items`, `walk.read(conn, cfg, today, row, *, source=None, tray_entries=None) -> (source, Plan)`, `walk.persist`.
  - `walk.move(conn, cfg, today, walk_id, to, *, key=None, from_key=None, by, kind=None)` (raises `cursor_rev` on a cursor or state change), `walk.decide(...)`, `walk.regroup(...)`, `walk.end(conn, walk_id, why)`.
  - `walk.after_apply(conn, decided, batch_id, *, cfg=None, today=None, kinds=None)`: stage 2 makes `tray._after_apply` call it with `kinds=None` (every live walk); `review_pass.after_apply` stays for Review.
  - `walk.seen`, `walk.said_by`, `walk.drivers`, `walk.members`, `walk.arrived`, `walk.started_at`, `walk.NoWalk`, `walk.Ended`, `walk.UNDECIDED`, `walk.SETTLED`, `walk.MAX_ITEMS`.
- **Review's kind.** `review_pass.REVIEW`. Its facade keeps every name of design §14.1, so Review mode's tools and `said_by(row, "aloud")` (the read-out rule of §5.3) are unchanged.
- **Left for stage 2, by the design:** `walk.front`, `walk.front_seen` (today's `session.front_of` and `turns.front_seen` still read the facade), `snapshot`, `mark_read`, `end_session`, `of_session`, the kinds `one` and `list`, `review_decide.plan(reviews=False)`, and Review's own readers of a raw `top_rank` (Task 5's ALLOWED list).
- **Proof kit.** `tests/review_parity.py`, the golden file and `tools/walk_parity.py` for stage 2's own "Review exactly as today" proof. Stage 2 changes Review mode's tool names, so it re-records the golden file as a deliberate step of its own plan.

## Planner's calls

1. **The storage move before the engine** (the design orders engine first, on the old tables). The engine is written once against its final tables, with `kind` and `session_id` to read by, and needs no table-name indirection. The migration, the riskiest part, then lands early and every later task runs on it. Trade: Task 2 renames the pass's SQL in place, and Tasks 3 and 4 move that code again.
2. **Two parity proofs instead of one.** The design's golden file, recorded end to end (routes, tools, typed aloud turns), proves exact answers on one script. A differential run against a frozen copy of the old module on the old tables proves breadth over seeded sequences, in the manner of stage 0's frozen page. A statement count per read stands in for "not slower" inside the suite. Trade: about 90 s more suite time, two frozen files and a golden file to keep.
3. **The golden file is recorded at `00c6c5a`, not `db5dfbc`**, because stage 0 changed `review_pass`, `review_mcp` and `spoken`. The recorder refuses to run on changed code.
4. **The facade keeps the private names other modules use** (`_read`, `_plan`, `_drivers`, `_decision`, `_cap`, `_entry`, `_title`), and `NoPass is walk.NoWalk`, `Ended is walk.Ended`. Trade: a few underscored names that are really interfaces; renaming them is stage 2's choice.
5. **`walk.begin` returns `(row, source)`** (the design says `-> dict`), so the View is built from the queue the begin read, as today. That is one queue read per begin, not two. Trade: a tuple where the design wrote a row.
6. **Every column of `walks` and `walk_items` is in stage 1's `SCHEMA`** (design §10 left it open). They cost nothing in a new table, and stage 2 needs no `ALTER`. Trade: six unused columns for one stage.
7. **`cursor_rev` is maintained from stage 1**, inside the same compare-and-set update, so stage 2's focus token starts on a tested counter. Trade: one invisible column written in Review.
8. **The session-kind path of `begin` is built and tested now** with a test-only kind (design: stage 2). The design's test-only kind needs a walk with no arrivals over given keys, so that path is needed now, and stage 2 starts on it tested. Trade: more code in this stage.
9. **A live pass is carried, not ended.** With ids, `rev`, cursor and `drivers_json` kept, the owner resumes exactly where he was, his phone's follow sees no change, and the connector keeps its `said` record. Ending it would show "this review has ended" at his next press and begin a new pass. Trade: the copy must be exact, which Task 2's tests pin column by column.
10. **The migration copies by named columns, refuses a `walks` table that holds rows, drops the items before the passes (foreign keys are on), and sets the sequence to max(old sequence, largest id).** It refuses rather than merges, because a non-empty `walks` before migration 3 means something unexpected happened, and the service then does not start half-migrated. Trade: a start that fails loudly in a case that should never occur.
11. **Carried item 1 is the last code task and its own commit**, with `_settled`'s wording following it (one reading everywhere). The parity worlds hold no timed Later, so the proof of "nothing else changed" stays exact. Trade: Review's View code changes in one line in this stage.
12. **Item 2's scope is every reader outside Review.** Review's own readers (`lifecycle`, `review_queue`, `review_pass`, `review_decide`) keep the raw rank, so stage 1 changes nothing on Review even for a hand-edited rank. A scanning test lists them as allowed until stage 2. Trade: two readings of a text rank for one more stage, on hand-edited data only.
13. **Item 3: the number is the rail's.** It is computed over the open rows as applied, Later rows kept in place, ordered as the rail sorts. The lead's amendment: `tasks_query` numbers over the rows as stored and reads no tray (the tool answers from the database as it is), while `views.run` numbers over the rows as applied. Trade: while a Pin is staged the tool and the rail differ by that one task.
14. **Carried items 4 to 13.**
    - Taken: 9 (`ORDERS` read only by tests), as a scanning test in Task 5.
    - Left, because each changes something the owner sees, hears or reads, or a screen this stage does not touch: 4 (a screen parity gap; take it with the next change to `screen_lists`); 5 (a Log row is visible); 6 (Ruling 16's cost on the page); 7 (the twin clocks are a suggestion behaviour, the owner's or the lead's call); 8 (`owner.timezone` missing, configuration); 10 (view words are first heard in stage 2: fix them there); 11 (the page is untouched in this stage); 12 (the brief's lines); 13 (`tasks_query` arguments; stage 2 rewrites the tool list).
15. **`tools/walk_parity.py` is committed** (the design names it) and, like the other hand-run tools, never imported by a test. A subprocess test pins only its refusals. Stage 2 reuses it.
16. **`front` and `front_seen` stay where they are** (design: stage 2). The aloud files change only in `turns.group_ids`, which keeps Review Focus 3's code untouched.
17. **`review_pass.WORDS` gains `not_found`**, which holds today's "no review {id}", so the engine raises only its kind's words. The forbidden-words test then reads it too.
18. **`tools/aloud_restart.py`'s `ROWS` names the new tables.** The design did not list it; without it the tool would compare nothing silently on a migrated copy.

## Where the design and the code disagree

- **Line numbers in `review_pass.py`** are two lower than the design cites, because stage 0 edited the file: plan :182-295 (design :184-297), urgent arrivals :277-281, `_Write` :495-569, begin to after an Apply :574-951, `_cap` :396-401, `_read` :437-439, `_state` :136-143, decide's branches :711-730, `_decision` :800-821, `seen` / `said_by` :957-980, the View :1002-1310, `options` :1046-1089, the offered stamp :547-552, `suggestions.session` :591 / :610. Planned on the code's numbers.
- **`api.py`'s routes** are at :776-1091, not :934-1057. `_pressed` is at :932, and the routes that call it are at :952, :993, :1065 and :1079. **`mcp_server.py`'s front check** is at :1752-1759, not :1677-1695. Planned: none of these are edited.
- **The golden baseline** is `00c6c5a`, not `db5dfbc` (call 3).
- **`walk.begin`'s return** is `(row, source)` (call 5).
- **The order of steps 2 and 3** of design §9.2 is swapped (call 1).
- **Foreign keys.** `review_pass_items.pass_id REFERENCES review_passes(id)` with `foreign_keys` on, which the design does not mention, so the migration drops the items first. An explicit-id insert already raises the sequence of an AUTOINCREMENT table; the design's explicit set matters only when the old sequence is above the largest id, and it is kept (call 10).
- **`tools/aloud_restart.py:68` names the old tables**, which the design misses (call 18).
- **Test counts.** The design says about 990 of 1,858 test functions in Review's, aloud's and the tray's files. Today it is 1,045 `def test_` lines in the 31 files matching `review|pass|tray|aloud|stage3`, out of 2,131 in the suite; the run gives 3668 passed and 2 skipped. These were verified as the design cites them:
  - the 34 raw SQL lines (23, 4, 4, 2 and 1 per file);
  - the four version pins at `tests/test_usage.py:182`, `:190`, `:199`, `:207`;
  - the five monkeypatch sites;
  - the page's 180 node-run tests (151, 19 and 10) and the 8 field tests;
  - the three raw reads at `review_mcp.py:554`, `:781` and `turns.py:689`;
  - `aloud_sessions.pass_id` with no foreign key;
  - `db.py:170-195`, `:262` and `:281-289`.
- **Callers of `review_pass`** today, by grep: `review_mcp` 48 lines, `api` 29, `aloud/turns` 10, `aloud/session` 7, `aloud/assistant` 5, `tray` 4 (one call), `mcp_server` 1 and `spoken` 1 (docstrings). The design says 50, 29, 12, 7, 5, 3, 1 and 1. It changes nothing: every caller keeps the facade.
- **Other tests touched by migration 3.** `tests/test_stage4_store.py`, `tests/test_review_fixes.py:483`, `tests/test_merge_byhand.py` and `tests/test_aloud_session.py:1039` build databases without the old tables, so migration 3 is a no-op there and they pass unedited. Only `tests/test_usage.py`'s pins name version 2.

## For the lead

1. **Ship carried item 1 (Task 7) with this deploy?** It is the stage's one visible change: a task set aside until a time today stays off Review and its count until tomorrow, as Today already hides it. Recommended: yes, and name it to the owner in the deploy note in those words. To hold it, revert Task 7's commit alone; the rest of the stage does not depend on it.
2. **At the deploy, tell the owner** that any Claude Code session using the `factotum-review` skill must be restarted, and that a Review aloud session live at the moment of the restart ends, as at every restart. His open Review page continues where it was.
3. **Keep `data/backups/*-before-v3.db` and the pre-deploy backup until stage 2 is deployed.** They are the exact restore if the migration ever proves wrong; a rollback without them loses Review's cursor only.

**The lead's rulings on these (2026-11-23):** 1: yes, Task 7 ships with the stage and is named to the owner at the deploy. 2: yes. 3: yes.
