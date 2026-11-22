# Area 1: the general walk, and Review moved onto it

Design note, 2026-11-22. Read-only work on `.worktrees/spoken-review` at `db5dfbc`. Nothing was run against any database, and no
server or `claude` was started. Marks: **V** = verified by reading the cited code, **I** = inferred, **U** = unknown.
Shared words as the lead set them. `10-decisions.md` decides wherever another document disagrees.

## 1. What exists today that this area stands on or replaces

| Piece | Where | What it does | Status after stage 1 |
|---|---|---|---|
| The pass tables | `db.py:170-195` | `review_passes` (day, cursor_key, state, lap, looked, rev, moved_by, drivers_json, end_why) and `review_pass_items` (pos REAL, kind, members_json, arrived_at, passes, done_batch_id). One live pass for the whole database: `idx_review_pass_live` (`db.py:183`). **V** | Replaced by `walks` and `walk_items` (§2.4) |
| The plan | `review_pass.py:184-297` | A pure reading of the stored items, the queue and the tray: states, arrivals (urgent ones go right after the cursor, `:279-283`), groups formed, dissolved and regrouped, an end with something undecided read as back on an item. **V** | Moves into the engine, with Review's parts behind hooks |
| The write | `review_pass.py:497-571` | `_Write`: persists what the plan found, `arrive` (writes `arrived_at` and the offered stamp `tasks.last_offered_at`, `:537-554`), `forward` (the checkpoint once `looked` reaches the cap, `:556-562`), `save` (compare-and-set on `rev`, `:564-571`). **V** | Engine, with the offered stamp as a hook |
| Begin, move, decide, regroup, end, after an Apply | `review_pass.py:576-953` | Begin or resume (the day's link suggestions, `:593`, `:612`); moves that name `from` (`:639`); `decide` staging through `review_decide.stage`, `_stage_steps`, `_stage_many` and moving on by `_decision` (`:685-749`, `:802-823`); groups (`:875-920`); `after_apply` sets `done_batch_id` and ends `applied` (`:931-953`). **V** | Engine; Review's staging and moving-on rule become hooks |
| What drivers read out | `review_pass.py:956-982` | `seen` and `said_by`, per driver in `drivers_json`, newest 40 (`SAID_KEPT`). **V** | Engine, unchanged |
| Review's View | `review_pass.py:1004-1314` | `view`, `entry`, `options`, `_line`, `_speak`, `_view`: the JSON the page, the tools and the voice read. **V** | Stays in `review_pass`, word for word |
| The rule | `review_decide.py:372-581` | Plans any option on any open task (`load_item`, `:258-271`). Keep stages op `keep`, which stamps `last_reviewed_at` (`batches.py:191-192`); Later stamps it too (`review_decide.py:447`); a decision judges pending evidence as reviewed (`:429-432`, `:461`). **V** | Unchanged for Review; one new argument for other walks (§2.6) |
| The tray's word on decisions | `tray.py:88-103`, `362-377`, `440` | `decides_of`; `_after_apply` calls `review_pass.after_apply` inside a savepoint. **V** | Unchanged in stage 1 |
| Routes | `api.py:934-1057` | `/api/review/decide` (through the pass when one is live, `:949-957`), `GET`/`POST /api/review/pass`, `/now`, `/{id}/move`, `/{id}/group`; each write route counts a press (`_pressed`, `:898`, `:959`, `:1031`, `:1045`). `GET /api/review` reads only the queue (`:742-768`). **V** | Unchanged; they keep calling `review_pass.*` |
| How the cursor is read elsewhere | `aloud/session.py:113-132` (`start` stores `pass_id`), `:244-259` (`front_of`), `:262-280` (`guard`), `:283-319` (`pressed`); `aloud/turns.py:77-91` (`front_seen` through `review_pass._read`), `:682-700` (`group_ids`, `front_keys`, raw SQL on `review_pass_items`), `:738-757` (`_catch_up`); `review_mcp.py:554` and `:781` (raw SQL); `mcp_server.py:1677-1695` (the front check). **V** | Unchanged in behaviour; the three raw SQL reads go through engine functions |

Callers counted by grep (**V**): `review_mcp` 50 calls into `review_pass`, `api` 29, `aloud/turns` 12, `aloud/session` 7, `aloud/assistant`
5, `tray` 3 (all `after_apply`), `mcp_server` 1, `spoken` 1 (a docstring).

The tests that pin it (**V**, counted as `def test_` lines): Review files 306 (`test_review_pass.py` 48, `test_review_groups.py`
30, `test_review_page.py` 19, `test_stage3_review_tools.py` 81, the fixes, order, decide, edit and cards files 128), aloud files
641 (`test_aloud_page.py` 151, `test_aloud_assistant.py` 112, `test_aloud_turns.py` 106, `test_aloud_session.py` 73 and the
rest), tray files 46: about 990 of the suite's 1,858. Three facts in them shape the design:

- They monkeypatch `review_pass.begin_or_resume`, `move`, `decide`, `regroup`, `entry` and `after_apply` and expect the routes,
  the session and the tray to reach those names through the module (`test_review_pass.py:722`, `:799`; `test_review_groups.py:437`;
  `test_aloud_api.py:550`, `:572`). So `review_pass` must stay a module with those functions, and callers must keep calling them.
- About 34 lines of raw SQL read or write `review_passes` / `review_pass_items` (`test_review_pass.py` 23, `test_review_groups.py` 4,
  `test_stage3_review_tools.py` 4, `test_aloud_session.py` 2, `test_stage5.py:535`).
- `test_usage.py:182`, `:190`, `:199`, `:207` pin `schema_version == 2`.

## 2. The design

### 2.1 What a walk is

A walk is a server-held, ordered list of item keys with a cursor. It never holds what an item says or what was decided.
Every read builds the items from the walk's source and their states from the tray's `decides`, exactly as the pass does today
(CLAUDE.md, "A pass holds keys and order"). Every write starts with `db.begin_write`, is compare-and-set on `rev`, and never
commits. A relative move names the item it moves from, and a move from an item no longer in front moves nothing. A read writes
nothing; the next write persists what a read found. That is all general. It is today's pass with nothing about Review in it.

What is Review's own, today woven into `review_pass.py`, becomes a **kind**: a named bundle of hooks the engine calls. The
engine (`factotum/walk.py`) has no `if kind == …`. A test pins that `walk.py` imports none of `review_queue`, `review_pass`,
`suggestions`, `recommend` or `lifecycle`.

### 2.2 The kinds

| Hook | `review` | `list` (a working list; stage 2, stepping in stage 3) | `one` (a walk of one; stage 2) |
|---|---|---|---|
| `shared` | yes: one live walk for every device, `session_id` NULL | no: owned by a session | no: owned by a session |
| `day_bound` | yes: a live walk from another day ends `another_day` at the next begin (as `:586-588`) | no | no |
| `source(conn, cfg, today, row)` | `review_queue.items` (today's `_read`, `:439-441`) | the stored keys only: each task's item (open or not), built in one read | the one key |
| `arrivals` | yes: queue items the walk does not hold arrive; `urgent` = `order_key(...)[0] == 0`, `place` = `order_key` | no. The order read is the order kept; only a new ask makes a new walk | no |
| `state(...)` | today's `_state` (`:137-144`): waiting, passed, decided, answered, gone | waiting, passed, decided (the tray decides it, or this walk's Apply did and that batch is not undone), **closed** (the task is not open and this walk did not close it). Closed keeps its place and its number | as `list` |
| `groups` | alike new tasks (`groupable`, `alike`, `GROUP_MIN/MAX`, `review.group_alike`) | none | none |
| `cap(cfg, row)` | `lifecycle.review_cap` (`_cap`, `:398-403`) | stepping: the same "Items per sitting"; not stepping: none | none |
| `on_open(..., begin)` | `suggestions.session` on begin and on every resume (`:593`, `:612`) | nothing | nothing |
| `on_arrive(conn, row, today, task_ids)` | the offered stamp `last_offered_at` (`:549-554`) | nothing (an arrival writes `arrived_at` only) | nothing |
| `offers(entry)` | today's options (`options`, `:1048-1091`) | done, drop, later, pin, long-term, due, remind, note, take back. Not `keep`, `rec`, `keep_all`: Review's answers | as `list` |
| `stage(...)` | today's three branches of `decide` (`:713-732`): `_stage_many`, `_stage_steps`, `review_decide.stage` | `review_decide.plan(..., reviews=False)` then `tray.write` | as `list` |
| `moves_on(row, entry, key, option)` | `_decision` (`:802-823`) after "settled before?" (`:739-740`) | stepping: as Review; not stepping: never (the focus stays on the task he just changed) | never |
| `ends_after_apply(plan)` | nothing left undecided ends it `applied` (`:947-951`) | never | never |
| `ends` | applied, finished, replaced, another_day | replaced, finished, session_ended | replaced, finished, session_ended |
| `words` | today's `WORDS` (the error texts, so a 404 still says "no review N") | area 3's | area 3's |

Groups are an engine concept (an item key with member keys, `members`, `member_of`, `mstates`, `regrouped`, `dissolved`, as in
`Plan`, `:82-104`); forming them is Review's hook. A later kind (area 5's "what's waiting", walked one card at a time) is a new
kind with keys of its own prefix and a source: no engine change.

### 2.3 Which walks live at once, and whose

- **Review's walk**: at most one live, shared by every device, one a day, surviving sessions. Exactly today's pass.
- **A session's walks**: at most one live `list` and one live `one` per session (the unique index enforces both). The session row
  (area 2's) holds two pointers: `walk_id`, the session's current walk, whose cursor **is the focus**; and `list_walk_id`, the
  working list. The current walk may be Review's.
- **No stack.** One current walk, Review's kept aside and always reachable by name, and the session's lists in order of asking.
  A new list ends the old one `replaced` (its rows stay). "Back to the list before" is a new walk copied from it (`parent_id`),
  cursor included, because an ended walk is final everywhere, as an ended pass is today.
- **In Review, "what is due this week"**: area 3 runs the view, the engine begins a `list` walk for the session, area 2 points
  `walk_id` and (once it is read out) `list_walk_id` at it. Review's walk is not touched: no Next, nothing marked passed, cursor
  where it was. **"Back to review"** points `walk_id` at the live Review walk; area 2 reads its item in front again before a
  spoken change acts (decision 6, rule W2). If another device moved Review meanwhile, he hears where it is now.
- Session walks end with the session (`walk.end_session`), from every path that ends one: stop, idle, take-over, restart.
  "Each session starts clean" (decisions 19-26).

### 2.4 Storage: new tables, a copy, the old tables dropped

```
walks       id PK AUTOINCREMENT, kind TEXT NOT NULL (review | list | one), session_id INTEGER (NULL: shared),
            parent_id INTEGER (the walk it was re-asked or copied from), view_json TEXT ({name, params}; list only),
            stepping INTEGER NOT NULL DEFAULT 0,
            day, started_at, started_by, cursor_key, state, lap, looked, rev, moved_at, moved_by, drivers_json,
            ended_at, end_why                       -- the columns of review_passes, same names, same meanings
            UNIQUE INDEX idx_walk_live ON walks(kind, IFNULL(session_id, 0)) WHERE ended_at IS NULL
walk_items  walk_id, key, pos REAL, kind, members_json, added_at, arrived_at, passed_at, passes, done_batch_id,
            PRIMARY KEY (walk_id, key)              -- review_pass_items with pass_id renamed walk_id
```

`db.VERSIONED` migration 3, "Review's passes become walks": `needs_backup` when `review_passes` has a row (a backup-API copy in
`data/backups/`, as today). In one transaction it copies every pass and item **keeping their ids**, sets `walks`' sequence to the
highest id, and drops `review_passes`, `review_pass_items` and `idx_review_pass_live`. A fresh database has no old tables and
copies nothing. `SCHEMA` loses the two old tables and gains the two new ones.

Keeping the ids keeps every answer the same: the View's `id`, `/now`'s `pass_id`, `aloud_sessions.pass_id`, and a page loaded
before the deploy that posts to `/api/review/pass/<id>/move`.

**Rollback** is the previous commit and a restart. The old `SCHEMA` creates empty pass tables and the unique index (dropping the
index in the migration is what lets it be created again); the next Review opens a new pass. The tray, the tasks and every batch
are untouched, so no decision is lost: only the cursor, laps, `passes` and the connector's `said` record. `user_version` 3 is
harmless to old code, which runs only versions up to 2. The backup is there for an exact restore, at the cost of everything after
it. Walks of later stages are invisible to old code.

### 2.5 The interface

`factotum/walk.py` (the engine). Errors: `NoWalk` (a LookupError), `Ended`; `Refused`, `Gone` and `Stale` are `review_decide`'s.

| Function | Takes → returns |
|---|---|
| `KINDS: dict[str, Kind]`; `register(kind)` | the kinds above |
| `begin(conn, cfg, today, kind, *, by, session_id=None, keys=None, view=None, parent_id=None, fresh=False) -> dict` | A shared kind resumes its live walk (ending one from another day, or the live one when `fresh`). A session kind ends that session's live walk of the kind `replaced` and inserts a new one over `keys` (at most `MAX_ITEMS`, 500). Returns the row. No commit |
| `live(conn, kind, *, session_id=None) -> dict | None`; `row(conn, walk_id, *, kind=None) -> dict` | reads |
| `read(conn, cfg, today, row, *, source=None, tray_entries=None) -> (source, Plan)` | the plan, pure but for its reads |
| `persist(conn, cfg, today, row, *, by) -> dict` | a resume: what the read found, written; the row again |
| `move(conn, cfg, today, walk_id, to, *, key=None, from_key=None, by) -> dict` | today's `move` (`next back goto first continue end`), the kind's cap and arrival hooks |
| `decide(conn, cfg, today, walk_id, key, option, *, args=None, note=None, from_chat=None, origin, device=None, by) -> dict` | the kind's `offers`, `stage`, `moves_on`; `{keys, removed, said, advanced}` |
| `regroup(...)` | only for a kind with groups; else Refused |
| `step(conn, walk_id, *, by) -> dict` | stage 3: a `list` walk starts stepping ("step through them") |
| `end(conn, walk_id, why)`; `end_session(conn, session_id, why="session_ended") -> int` | ends; never the tray, never a task |
| `after_apply(conn, decided, batch_id, *, cfg=None, today=None)` | every live walk holding a decided key gets `done_batch_id`; each kind's `ends_after_apply` |
| `seen(conn, walk_id, driver, *, said=None)`; `said_by(row, driver) -> dict` | today's, per walk |
| `front(conn, walk_id) -> str`; `front_seen(conn, cfg, today, walk_id) -> str` | the stored cursor and the cursor as the plan draws it, in `front_of`'s format (`checkpoint:<key>`, a key, `end`, `empty`, `none`) |
| `members(conn, walk_id, key) -> list[int]`; `arrived(conn, walk_id, key) -> bool`; `started_at(conn, walk_id) -> str` | the three raw SQL reads of today, in one place |
| `snapshot(conn, cfg, today, walk_id) -> dict` | for `list` and `one`: `{id, kind, rev, state, cursor_key, stepping, view, counts, items: [{key, n, task_id, state, changed}]}`, `n` the 1-based place as stored, never renumbered; `changed` when the task was edited after the item was added, other than by this walk's own Apply. Areas 3 and 4 build words and drawing from it |
| `of_session(conn, session_id) -> list[dict]` | a session's walks, oldest first |

`factotum/review_pass.py` stays: it is Review's kind and its facade. It keeps every public name with today's signature
(`live`, `begin_or_resume`, `move`, `decide`, `regroup`, `end`, `after_apply`, `seen`, `said_by`, `driver_of`, `now`, `now_more`,
`last_apply`, `view`, `entry`, `options`, `plan`, `groupable`, `alike`, `UNDECIDED`, `SETTLED`, `DRIVERS`, `WORDS`, `SAID_KEPT`,
`NoPass` = `walk.NoWalk`, `Ended` = `walk.Ended`). Each write delegates to the engine with `REVIEW`; the View and the entry code
stay as they are.

| Today | Stage 1 |
|---|---|
| `review_pass.live`, `_row`, `_live_row` | `walk.live(conn, "review")`, `walk.row(..., kind="review")`; a list walk's id at a Review route is 404 "no review N" |
| `begin_or_resume` | `REVIEW.on_open`, `walk.begin`, `walk.persist`, then `_view` |
| `move`, `decide`, `regroup`, `end`, `seen`, `said_by` | the engine's, with `REVIEW` |
| `after_apply` | `walk.after_apply` limited to Review's walk (tray still calls `review_pass.after_apply`) |
| `plan` (pure) | `functools.partial(walk.plan, REVIEW)` |
| `_stage_many`, `_stage_steps`, `_keep_all_steps`, `_group_rec`, `_shown`, `_decision`, `groupable`, `alike`, `_alike_of`, `_title` | stay in `review_pass` as `REVIEW`'s hooks |
| `view`, `entry`, `_view`, `_entry`, `options`, `_line`, `_speak`, `now`, `now_more`, `last_apply` | unchanged |
| `turns.group_ids` SQL; `review_mcp._waiting` and `_arrived` SQL | `walk.members`, `walk.started_at`, `walk.arrived` |
| `session.front_of`, `turns.front_seen`, every route, every review tool | unchanged |

So every route answers what it answers today, byte for byte, because the View code and the plan it reads are today's.

### 2.6 The rule outside Review

`review_decide.plan` gains `reviews: bool = True`. With False (the `list` and `one` kinds) a Later sets only `snoozed_until`, and a
decision judges no pending evidence. Keep is refused there before `plan` is reached. With True nothing changes, so Review is
untouched.

## 3. The owner's decisions that touch this area

- **1 (one session, one bar).** One engine, one tray, one guard shape. Review's walk is one walk the session can stand in.
- **6 (a tap sets the focus).** A tap begins a `one` walk, or moves a cursor with `goto`; the focus is a cursor, so the guard
  has one thing to check. Saying the name first is area 2's.
- **8 (definitions).** Not this area's. A view's ids arrive in the order area 3 ranks them, and that order is kept.
- **14 (adding by voice).** A task made by voice can begin a `one` walk, so "it" means the new task.
- **15 ("next" stamps nothing; only Review reviews).** Only `review` has `on_arrive` (the offered stamp), `keep`, `rec`, `keep_all`
  and `reviews=True`. `next` on a `list` marks `passes` on the walk's own item row, never a task.
- **17 (read out before change; a close asked first).** A `one` walk exists before any change can name the task; the read-out and
  the question are area 2's, through `walk.front`.
- **18, 19-26 (each session starts clean, one live session).** Session walks end with the session; Review's survives.
- **§5 (approach C, no visible change in the first stage).** §4 and §5.

## 4. What must not change, and the proof

Must not change: every answer of `/api/review/pass*`, `/api/review/decide` and `/api/review`; every review tool's answer; every
aloud turn's words; the offered stamp; the day's suggestions; ending `applied`; the page.

**Stage 1 in four steps, each with the suite green.**

1. **The parity harness, on the old code.** `tests/test_review_walk_parity.py` drives a fixed script through the API and the
   review tools on fixture databases (`stage4_helpers.mk`, `test_review_groups.new`): begin, resume, fresh, another day; every
   move; the checkpoint and coming round; every option; `rec` on a task and on a group; Keep all with exceptions; both regroups;
   an urgent and a plain arrival mid-pass; a gone item; Apply ending `applied`, Undo, a GET re-read; the connector's seven tools;
   matched aloud turns. Each answer is stored with ISO timestamps replaced by `<t>`, in `tests/golden/review_walk.json`,
   recorded at `db5dfbc`. Committed first, so it proves only that the recording is the baseline.
2. **The engine extracted, on the old tables.** `walk.py` and `REVIEW`; `review_pass` delegates. No test file changes. Add
   `tests/test_walk_engine.py` with a test-only kind (no arrivals, closed-in-place states, no cap) to prove the hooks carry
   everything without Review, and the import test of §2.1.
3. **The storage move.** Migration 3, the engine on `walks`, the three raw SQL reads moved. Tests that change, and only in
   names: the 34 SQL lines (`review_passes` → `walks`, `review_pass_items` → `walk_items`, `pass_id` → `walk_id` where an item is
   named), and `test_usage.py`'s four `== 2` pins (→ `max(m.version for m in VERSIONED)`). New tests: the migration copies ids,
   items and sequence; runs once; backs up only when there are rows; a fresh database copies nothing; the old index is gone.
4. **The proof on real data, before the deploy.**
   - `tools/walk_parity.py --copy-of DB` (hand-run, free): two backup-API copies; the old commit served from a worktree and the new
     code (migrated) on two ports, `--no-scheduler`; the same reads (`GET /api/review/pass`, `/api/review`, `/api/review/count`,
     `/pass/now` without the volatile fields) and the same short script of writes; the normalised bytes must be equal.
   - The soak, `tools/aloud_soak.py --copy-of DB` (free mode), on an old copy and a new one: both pass with no finding.
   - A browser check of Review at desktop and 390 px on the new copy (the standing rule).

Unchanged and green throughout: every other test file, `test_review_page.py`, `test_aloud_page.py` and `test_tray_page.py`
included (the page sees the same JSON).

## 5. What each stage builds of this area

| Stage | Builds | Usable after it |
|---|---|---|
| 0 | Nothing. | — |
| 1 | §4: the engine, the `review` kind, the tables, migration 3, the parity harness. | Review exactly as today. |
| 2 | Kinds `one` and `list` (not stepping); `session_id`, `parent_id`, `view_json`; `begin` for session kinds; `front`, `front_seen`, `snapshot`, `end_session`, `of_session`; `reviews=False`. | A focus on every tab: a tapped task, or the first of a list read out; "the second one" is `goto` on the stored order; "done" on the focus stays on it. |
| 3 | `step` and stepping (Next moves on, the checkpoint, Back, coming round, `moves_on`); `after_apply` for every live walk; nightly pruning of ended session walks over 31 days with `aloud_turns`. | "Step through them", the clean-up walk, the tray read back at its end. |
| 4 | Nothing, unless area 5 walks cards as a kind. | — |
| 5 | Nothing. | — |

## 6. Hard cases

1. **A Claude Code session started before the deploy** keeps the old stdio skill server, whose code still names
   `review_passes`. After migration 3 its review tools fail with "no such table" instead of writing a pass nobody reads.
   SETUP's deploy steps say to restart such sessions.
2. **A page loaded before the deploy** posts to `/api/review/pass/<id>/move` with the same id: it works. An id that is a list
   walk's: 404, "no review N".
3. **A task in two walks** (Review's and a list): one tray, one key `t:<id>`; decided in one, it reads decided in both. Review's
   cursor does not move.
4. **A list item closed by a recording**: it keeps its place and number, state `closed`; "the second one" is still that task;
   a change on it is refused by the rule (Gone).
5. **Apply while a list walk is live**: its decided items get `done_batch_id`; the list does not end; Review's may end `applied`.
   **Undo of it**: a batch undone no longer counts, and the items read undecided again.
6. **Take-over by another device**: the old session's walks end `session_ended`; Review's walk stays where it was.
7. **Midnight inside a list walk**: Review's walk ends `another_day` at its next begin or write, as today; the list goes on.
8. **"Keep" said in a list walk**: the engine refuses Keep; the matcher should have taken it as "next" (area 2). No stamp
   either way.
9. **Two asks at once for one session** (two devices): `BEGIN IMMEDIATE` serialises them; the second ends the first
   `replaced`; the unique index forbids two live.
10. **A view of 600 tasks**: `begin` refuses over `MAX_ITEMS`; area 3 caps. How long a read of 500 takes is U.
11. **A group in Review collapses while the session's focus is elsewhere**: as today; the focus is not on it.

## 7. Calls I made

1. **New tables, a copy, the old ones dropped**, against widening `review_passes` in place. Clean names; a rollback is a
   restart; a stale process fails loudly. It costs about 34 test lines, four version pins and a deploy note. Widening in place
   would leave a misnamed table and a rollback that cannot rebuild its unique index while list walks are live.
2. **`review_pass` stays as Review's kind and facade.** Every caller and every monkeypatch keeps working. The cost: a module
   called "pass" whose rows are walks.
3. **No stack.** Review's walk, the session's current walk, its lists in order. Going back to a list is a copy. It costs "back two
   lists", which nobody asked for.
4. **Ended is final**, for every kind, as it is today.
5. **A `list` walk does not step until "step through them".** "Done" on the focus then stays on the task, so "it" does not move
   silently; stepping (stage 3) moves on as Review does.
6. **A `one` walk never moves on**: Next ends it.
7. **Only Review reviews**, read wide: a Later in a list does not stamp `last_reviewed_at` and no decision there judges evidence.
   Decision 15 named Keep and Next; Later stamps the same column, so I applied it to Later too.
8. **The list's checkpoint uses "Items per sitting"** (`lifecycle.review_cap`): no new key.
9. **Closed stays in place in a list; gone still drops out of Review.** Review's numbering is unchanged; a list's never moves.
10. **The parity harness is committed before any code moves**, so the baseline is the old code's own answer.

## 8. What I assume from the other areas

- **Area 2**: the session row gains `walk_id` (the current walk; the focus is its cursor) and `list_walk_id` (the working list,
  set only once the list was read out). It calls `walk.begin(conn, cfg, today, "one" | "list", session_id=…, keys=…, view=…,
  by=…)`, `walk.move(..., "goto", key=…)` for an ordinal, `walk.decide(...)` for a change on the focus, `walk.end_session(...)` on
  every session end, and guards with `walk.front` / `walk.front_seen(conn, cfg, today, walk_id)`. `pressed()` stays as it is.
  The matcher takes "keep" in a non-Review walk as `next`.
- **Area 3**: `views.run(conn, cfg, today, name, params) -> {"ids": [int, ...], "view": {"name", "params"}}`, ids in its order,
  at most 500. It builds the words for a list and its items from `walk.snapshot`, closed items included.
- **Area 4**: Review is drawn from today's View, unchanged. A list is drawn from `walk.snapshot`, with `n` as the number. After
  an Apply the page reads with GET, as today.
- **Area 5**: if cards are to be walked one at a time, it registers a kind with keys of its own prefix and a source.

## 9. Questions only the owner can answer

None that change this design.

## 10. What I did not verify

- That SQLite copies the sequence and drops the old index as §2.4 says, on a copy of a real database (I).
- How long a `list` read of hundreds of keys takes (U).
- That replacing ISO timestamps is the only normalisation the golden file needs (U until it is recorded).
- That no page code reads a pass row field outside the View (I: the routes build every answer from named fields).
- Whether the owner's live database holds passes whose items name keys the queue no longer knows (U; the plan already reads such
  items as gone or decided).
