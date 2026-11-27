# Task stats: how it fits the application as built

Research for the task-stats design spec (2026-11-25). Scope: where each part of task stats should live in the
code as it stands at `6cd94ac`, which existing feature each part copies, and which conventions it must keep.
Everything here was read from the code or counted on the live database through a read-only connection; what was
not checked is listed at the end. No code, config, test or database was changed.

Shorthand: D1 to D8 are the owner's decisions, P1 to P15 the proposals, as numbered in the brief.

---

## 0. The findings that change the design most

1. **Tags must not be columns on `tasks`.** Review's golden recording (`tests/golden/review_walk.json`, never
   edited except by a deliberate re-recording) holds whole task rows: `review_queue.task_item` and `items` ship
   `SELECT * FROM tasks` rows, and the file contains `"neighbours_seen_at"` 93 times. A new column on `tasks`
   changes every recorded Review answer. Also `db.upsert_task` (used by Canvas, sync-file, the planner, the import
   and a batch `create`) rewrites every column in `TASK_FIELDS` and sets the ones a caller did not pass to NULL, so
   tag columns in `TASK_FIELDS` would be wiped by the next Canvas or recording upsert. A separate table, shaped
   like `relations` (soft-deleted, batch ids, its own undo entry), avoids both. See (d).
2. **A tagging batch breaks the voice's "undo" of a task just added, unless it is kept out of it.**
   `aloud/assist.py::changed_since` (and `card_changed`, which the card undo route uses) refuse to undo an add when
   ANY later batch, not undone, wrote a `changes` row for the task. Tagging "as tasks arrive" (D5) would write such
   a row within a minute of a voice add, and "undo" would answer "Undo it on the screen". Either tagging waits
   (a delay before a new task is tagged, which also batches arrivals and costs less) or `changed_since` skips the
   tag field, with a test; ideally both. `views.changed_since` is safe for the walks (`walk._changed` passes
   `compared_only=True`), but `views.still` (no caller found today) would report a tag as a change.
3. **"Touched by him" exists only from 2026-11-02, and one column lies about it.** `batches` / `changes` start
   on 2026-11-02. 318 tasks carry `last_reviewed_at = 2026-11-01` with no `changes` row: the Notion import stamped
   them. P1's "kept at Review" must be read from `changes` rows of `last_reviewed_at` in `review` batches that were
   not undone, never from the column. Read that way, P1 counts 210 commitments of 497 (142 with a firm date and a
   due, 7 Manual or Chat, 99 touched by a `ui`, `command`, `review` or `chat` batch on `created`, `due`, `top_rank`,
   `last_reviewed_at` or `longterm`; overlapping). The private and public pages must state that the "took it on
   himself" half starts on 2026-11-02 (D7's coverage line).
4. **Compute on read is cheap here; rollup tables are not worth their second implementation.** Measured on an
   in-memory copy (backup API from a read-only connection): reading the four tables the engine needs takes 1.0 ms
   at today's size and 8.3 ms at ten times (4,970 tasks, 3,360 relevant change rows); the aggregation passes cost
   0.3 ms and 2.5 ms. Recommend compute on read plus P7's nightly snapshot of what cannot be rebuilt. See (c).
5. **The vocabulary "lives in config", but nothing in Factotum writes the YAML.** No code writes
   `config/factotum.yaml` (checked: no `yaml.dump`, no YAML `write_text`). Additions Claude suggests and he accepts
   need a database home: a Settings key holding only the additions, merged with the file's lists in code. Never a
   Settings key named like the file's list itself: a Settings override REPLACES the dotted key wholesale
   (`config.effective` → `set_`), which is the "Settings-tab override hides a YAML edit" gotcha.
6. **`GET /api/stats` already exists** (`api.py`: `{"by_status", "cost_7d_usd"}`), and SETUP and the ops skill
   curl it as a health check. Keep its shape; put the new routes under `/api/stats/…`.
7. **Sources are spelt two ways.** `tasks.source` holds `Email` (the import) and `Mail` (since), plus Plaud,
   Canvas, Claude, Calendar, Chat, Manual, Planner. The Sources panel needs one grouping table in
   `definitions.py`, or "mail" splits in two.
8. **Due dates come in three shapes** (10, 16 and 29 characters: a date, a local date-time, a date-time with an
   offset from Canvas) and `completed_at` is a date only (10 characters; 114 closed or open rows have none).
   On time vs late must compare `definitions.due_day(due, cfg)` with the date of `completed_at`, never the strings
   (CLAUDE.md: no reader turns a due into a day by itself; `tests/test_due_day.py` scans `factotum/` for it).

---

## (a) Module, table, route, tool, CLI and page map

Each line names the existing pattern it copies.

### Python modules

| New piece | Lives in | Copies |
|---|---|---|
| The definitions the stats use: commitment (P1), the four follow-through outcomes, goal (P2), estimated minutes (P3), source groups, the derived signals (P11), the owner's-hand batch sources | `factotum/definitions.py` (pure: no connection, no clock but `today(cfg)`) | `due_class`, `is_later`, `effort_minutes`. The commitment test takes precomputed facts (the set of task ids his hand touched) so `definitions.py` stays pure, as `reason()` takes `top_pos` from its caller |
| The stats engine: one `read(conn, cfg)` of the rows, one `compute(rows, cfg, period, compare, split, audience)` per panel set | new `factotum/stats.py` | `usage.py` (reads only, owner's days via the zone, one predicate shared by every table: `COUNTS`) and `search.py` (read every row once, aggregate in Python, `normalise(params)`, `said(p)`) |
| The public bundle: the engine run with the visibility settings applied, then an allowlist of output keys | new `factotum/stats_public.py` (or a section of `stats.py`) | `session.public` / `PUBLIC` (an allowlist, so a key added later stays private), `cards.allowed` (checked again on read) |
| Tags: the vocabulary (file lists plus accepted additions), the stored tags, their batch op and undo | new `factotum/tags.py`, plus the op in `batches.py` | `relations.py` (soft-deleted rows with `batch_id`, `removed_batch_id`; `add`, `remove`, `restore`, `find`) and `batches._link_op` / `_undo_relation` |
| The tagging run: prompt, queue, apply, `run_queue` | new `factotum/tagging.py`, `prompts/tagging.md` | `filing.py` + `prompts/filing.md` (no tools, `allowed_tools=[]`, `tools=""`, a row cap, `prompts.fill` in one pass, values checked against config, ids checked against the rows shown, `runner.unavailable` / `note_unavailable`, dequeued before it runs) |
| The nightly snapshot (P7) | `stats.py` `snapshot(conn, cfg, today)` called from a new daily job in `scheduler.py` | `Scheduler._prune_cards` / `_prune_outside` (a savepoint whose failure costs only itself) and `_daily` |
| The staleness reminder (P10) | `scheduler.py` `_stats_stale`, plus one line in `brief.build` | `Scheduler._review_push` (`notify.providers`, `notify.send_each`, ntfy `click`, app push `path`, the Log says "nothing delivered" honestly), `brief.later_line` for the line |
| Publish (P10) | `stats_public.publish(...)` | `handoff.py`'s send: the `egress` row written and committed first, nothing held across the slow part, the outcome marked after; the hash drawn is the hash sent (`data-sha`) |
| Highlights (D1, P13): drafts, approval, withdrawal | new table and functions in `stats_public.py`; drafting is a paid run kind `highlight` | `ripple.py` / `filing.py` for the run; `cards.py` for a holding state the owner accepts or discards |
| The question box (P5) | `chat.py`: origin `stats` in `ORIGINS` and `BOX_ORIGINS`, `PLACE_TEXT["stats"]`, `stats_place(conn, cfg, today, params, attached)` | `chat.search_place` (the server runs the engine again from the page's parameters; the prompt gets the server's words as one JSON value on one line) |
| The resume export (P8) | `stats_public.resume(conn, cfg, from, to)` | the bundle's allowlist, with `resume` visibility instead of `public` |

### Tables (all additive; see (b))

| Table | Columns (sketch) | Copies |
|---|---|---|
| `task_tags` | `id`, `task_id`, `dim` (type, skill, signal), `value`, `by` (claude, owner), `batch_id`, `created_at`, `removed_at`, `removed_batch_id`; unique active index on `(task_id, dim, value) WHERE removed_at IS NULL`; index on `task_id` | `relations` exactly |
| `tag_state` | `task_id` PRIMARY KEY, `tagged_at`, `run_id`, `vocab_fp` | the "tagged once" mark (D5): a task whose run answered nothing for skills is still tagged; `vocab_fp` lets a later change of the lists decide what may be tagged again |
| `stats_days` | `day` PRIMARY KEY (the owner's day), `at`, `data_json` | `state.summary`'s shape, as a table because it keeps one row a day for good |
| `highlights` | `id`, `goal_id` (task), `text`, `state` (draft, approved, withdrawn), `drafted_at`, `run_id`, `approved_at`, `edited` | `cards` (a holding place, decided by a tap) |

Publish state (last bundle sha, its numbers' fingerprint, when, coverage, the reminder already sent for it) fits in
one settings key, `state.stats.published`, as `state.summary` and `state.refresh.last` do; the history of publishes
is the `egress` rows. `set_setting` is given the dict itself, never `json.dumps(...)` (CLAUDE.md, 2026-11-02).

### Routes

| Route | Kind | Copies |
|---|---|---|
| `GET /api/stats/panels?from=&to=&period=&compare=&split=` | reads only, on `_read_conn()` | `/api/egress`, `/api/voice/guide` (a `query_only` connection of the route's own) |
| `GET /api/stats/public` (the bundle as it would be published, with its `sha`) | reads only | same |
| `GET /stats/preview` and the preview's own files | an HTML page for an `<iframe sandbox>`, no-cache, NOT in `api.STAMPED` | `/sw.js` (served from its own route, never stamped) |
| `POST /api/stats/publish {sha}` | writes: egress row, files, state | `POST /api/handoffs/{hid}/send` |
| `POST /api/stats/highlights/{id}/approve`, `/edit`, `/withdraw`; `POST /api/stats/highlights/draft {goal_id}` | writes | card accept / discard; the draft request stores a request and wakes the scheduler (`/api/summary/refresh` → `app.state.scheduler.wake()`) because "the API never sweeps or runs the planner itself" |
| `GET /api/stats/resume?from=&to=&format=` | reads only; a download | `/api/egress` |
| `POST /api/stats/tagging/backfill` (only if the backfill is a tap; see (f)) | stores a request, wakes the scheduler | `/api/summary/refresh` |
| The tag edits | **no new route**: staged through `POST /api/tray/ops` and applied by `POST /api/tray/apply` / `POST /api/batches/apply`, like every other edit | the tray |

Every new POST is `NOT_PRESS` with a sentence (`tests/test_press_routes.py::test_every_write_route_is_classified`
walks `app.routes`): none of them stages, decides or moves an item a voice turn acts on. Tag edits ride routes that
are already `PRESS_ROUTES`.

### MCP tool

`tasks_stats` in `mcp_server.TOOLS` through `@tool(...)`, read-only annotations, NOT `skill_only` (so the chat turn,
and therefore the Stats tab's question box, has it), NOT in `ASSISTANT_TOOLS` (every assistant tool needs a
`Record` in `ALOUD_RECORDS` and `tests/test_mcp_aloud.py` pins the list at 31). Copies `tasks_search`: `normalise`
the arguments, call the engine, fit the JSON under `TOOL_BUDGET` by dropping whole rows from the end (`cut`), and a
`FRIENDLY` entry in `chat.py` ("Reading the stats"). It always answers with the private audience. Note that
`server.mcp_http_tools` absent serves every tool but two on `/mcp`, so the claude.ai connector gets it too; that is
the owner's own connector, which already reads every task. `skills/factotum-planner/SKILL.md` gains a line in its
tool table, and its `skill-version` is pinned by `tests/test_stage4_agent.py`.

### CLI

| Command | Shape | Copies |
|---|---|---|
| `python -m factotum stats [--from D --to D \| --period week\|month\|all] [--compare] [--split project\|area\|type\|skill\|signal] [--json]` | reads only, never migrates (`_open_reading`, `_not_migrated`), no database file → one stderr line, exit 2 | `view`, `aloud-report` |
| `python -m factotum stats --bundle DIR` | builds the public bundle into a named empty folder for inspection; reads the database only; never the configured publish folder | `walk_parity --out` refusing a non-empty folder |
| `python -m factotum tag ID [--dry-run]` and `tag --backfill [--limit N] [--dry-run]` | a paid run; runs `init_db` like `file-task` | `file-task` |

Publishing itself stays on the page (a tap, `egress.confirmed_by` `page_tap`); a CLI publish would need a new
`CONFIRMED` value and is not needed for D3.

### Page

- A Stats tab: `api.PAGE_TABS`, `web/app.js` `TABS`, a `<button role="tab" data-tab="stats">` in `index.html`, a
  `renderStats` in `render()`'s `fns` table. Place it after `chat` (or before `settings`):
  `tests/test_search_edit_page.py` pins the substring `'review', 'search', 'chat'` and Search's index next to Review.
- The question box: `DRAFT_BOXES` gains `stats-ask`, `draft.askStats`, `BOX_PLACE.stats`, its `typingNow` count,
  `placeOf('stats', null)`; copy `searchPlaceHtml` and Search's parameters riding in the turn body as `search` does
  (`api.chat_turn` passes `body.search` to `chat.search_place`; a `stats` body key goes to `stats_place`).
- Tags on the opened task: in `api.get_one`'s detail (beside `filing.chips`), drawn in the editor; edits staged with
  a tray key of their own (see (d)). Not in `GET /api/tasks` at first (its rows feed the screen-parity tests and the
  frozen page).
- The preview of the public page: an `<iframe sandbox>` pointed at `/stats/preview`, so the public renderer is a
  file of its own and app.js never holds it (see (e)).
- Settings → Stats: the tagging switch, the reminder days, the publish folder shown read-only (file only), the
  suggested vocabulary additions with Accept / Dismiss.

---

## (b) Schema change: additive

Everything above is new tables. They go in `db.SCHEMA` as `CREATE TABLE IF NOT EXISTS` (and any later column on
them in `db.MIGRATIONS`). No data is changed, so there is no `VERSIONED` step, no backup, and `PRAGMA user_version`
stays 3, exactly as stage 2A to stage 5 of the assistant did (`cards`, `lookups`, `egress`, `handoffs`,
`handoff_tokens`). The build before runs beside the new tables (it never reads them), so a rollback is the previous
commit and a restart. The tag backfill is a paid run, not a migration.

What `__main__._not_migrated` and its pinned tests need:

- It lists missing tables in `SCHEMA` order, then missing `MIGRATIONS` columns, and prints `missing[:9]`. New tables
  appended to `SCHEMA` come before the columns, so a file of before stage 2A would lose `aloud_sessions.mode` from the
  message. Raise the slice by the number of new tables (four tables above: `missing[:13]`), keeping the comment's
  reason.
- Tests that pin the exact message and will need the new names added (removing nothing, as stage 4 and 5 did):
  `tests/test_holding_cards.py:539` (`"it has no cards, lookups, egress, handoffs, handoff_tokens, assistant_read.runs_json"`),
  `tests/test_outside_schema.py:120`, `tests/test_handoff_schema.py:128` and `:134` (and its name says "nine"),
  plus `tests/test_assist_schema.py::test_the_read_only_commands_say_a_bb3ab54_file_is_older`, which must still reach
  the mode column. `tests/test_aloud_report.py:114` and `tests/test_view_cli.py:60` pin a message about a column only.
- `python -m factotum assistant` refuses a copy `_not_migrated` names, so a copy made before this release needs
  `FACTOTUM_DB=COPY python -m factotum init-db` first; SETUP's rehearsal says so already for earlier tables.

If tags were columns on `tasks` instead, the change would still be additive (`MIGRATIONS["tasks"]`), but it would
change Review's golden answers (finding 1) and need a deliberate re-recording: one more reason for the table.

---

## (c) How to build the engine

Measured on 2026-11-25 against an in-memory copy of the live database (`sqlite3` backup API from a `mode=ro`
connection; nothing written to disk), five reads averaged:

| Size | tasks | relevant `changes` rows | read tasks + changes⋈batches + relations + evidence | aggregate passes (flow, follow-through, projects, goals, verdicts) |
|---|---|---|---|---|
| today | 497 | 336 (of 1,155) | 1.0 ms | 0.3 ms |
| ten times | 4,970 | 3,360 | 8.3 ms | 2.5 ms |

On disk with a warm page cache expect a few times the in-memory figure; it stays well under 100 ms at ten times.
`changes` grows fastest (1,155 rows in 23 days, about 18,000 a year): it has no index on `field` or `task_id`, so
the read filters by `field IN (…)` and joins `batches` for `source` and `undone_at`; a full scan of 180,000 rows is
still tens of milliseconds.

**Option A: compute on read, every request.** One read of the rows per request, then pure aggregation for the
chosen period, comparison and split. Cost above. Always agrees with the panels, the question box's tool and the
public bundle because there is one code path (P15). Today's numbers are always current; an undo or a retag of last
month changes last month at once, as it should. Weakness: anything not in the tables (yesterday's open count,
yesterday's Review queue, yesterday's overdue count) cannot be computed later.

**Option B: nightly rollup tables** (per day × project × type counts). Reads would be a few rows, but: a second
implementation of every definition that must agree with the live one (against P15); stale for today until the next
night; wrong after any undo, reopen, merge or retag of an earlier day unless it rebuilds, at which point it is
Option A with a cache; and a new split (by skill, by signal) needs a new rollup. At this size it saves nothing
anyone can feel.

**Option C: compute on read, plus a nightly snapshot of only what cannot be rebuilt (P7).** Option A for every
panel, and one `stats_days` row a night with the open count, the overdue (firm, past) and slipped counts, Review's
queue size (`review_queue.queue` + `card_count`, as `_review_push` reads them) and the Top count, each by project.
About 15 projects × 365 days is one row a day and a few kilobytes a year. Taken in its own daily job ordered before
`expire` in `Scheduler.tick` (so the night's fading has not yet moved the counts), inside a savepoint whose failure
costs only itself, committed before `expire` reads (the `_prune_cards` pattern). Free (no Claude run).

**Recommendation: C.** If one request ever shows up slow, add an in-process cache keyed on what makes the answer
change (max batch id, max `changes` id, `tasks` count and max `edited_at`, max `task_tags` id, the owner's day,
the parameters), never a table. The public bundle is the same `compute` with `audience="public"` applied first
(P15), then an output allowlist.

Reading rules the engine must keep:

- Read on a connection of its own with `PRAGMA query_only` (`api._read_conn`), never the shared one, so it takes no
  `commit_lock` and never sees a half-written batch.
- The database as applied; never the tray. Stats are history, not plans (unlike `views.as_applied`).
- Days are the owner's (`definitions.today`, `definitions.due_day`, `usage._day_of` for stamps). `created_at`
  is an ISO stamp in UTC (24 or 25 characters; two rows 19); `completed_at` a date.
- Exclude from follow-through: tasks closed by `merge` (duplicates, 4 now) and by `undo` (a create taken back);
  done tasks with no `completed_at` (38 of the done) count as "done, date unknown", never on time.
- "His hand" is a batch whose `source` is `ui`, `command`, `review` or `chat` and `undone_at IS NULL`. Whether
  `connector` and a spoken Apply count is a definition to decide in the spec (the tray's `cause.applied_by` says
  who applied; `mcp_server.HAND_APPLIED` is `page`, `said`).

---

## (d) Where tags are stored

Three candidates against the five requirements (settable through a batch, undoable, searchable, shown and edited on
the task, mirrored or not):

| | Columns on `tasks` (`task_type`, `skills_json`, `signals_json`) | A `task_tags` table | Both |
|---|---|---|---|
| Batch and undo | free: `SETTABLE` plus `_write_fields`; undo is the generic field entry | a new op and undo entry, as `link` has | both |
| Review's golden file | **changes** (whole task rows are recorded) | untouched | changes |
| `upsert_task` | wipes them if they join `TASK_FIELDS`; must stay out of it (as `neighbours_seen_at` does) | untouched | risk |
| Multi-valued skills and signals | JSON text in a column; every reader parses | rows; a split is a `GROUP BY` | |
| Per-tag provenance (Claude's or his) | no | `by` per row | |
| Search | `search.COLS` gains columns | `search.run` reads the active tags once and attaches them | |
| Every `SELECT *` reader (Review, task_get, the frozen pages' data) | sees new keys | sees nothing | |

**Recommendation: a `task_tags` table only, shaped like `relations`.** Concretely:

- **The op.** A new `batches.OPS` entry, `tag`, with `fields: {dim, add: [...], remove: [...]}` (for `dim: type`,
  one value: setting it removes the old one in the same batch). Handled in `batches.apply` beside `link` / `unlink`
  (`_tag_op`), values checked against the vocabulary; an unknown value is skipped with a reason, never raised.
  One `changes` row per tag added or removed, field `tag`, `old` / `new` = `{"dim", "value"}`, so History and the
  Log name it. Undo entry `{"tag_id": n, "undo": "remove" | "restore"}`, and a branch in `batches._undo_entries`
  (an entry it does not know is `UNKNOWN_UNDO`, which would leave the batch "undone" with nothing restored).
  `ripple._what` ignores the field (it reads only status, name, due, hard, outcome, context, link), so a tag never
  queues a ripple. `tests/test_lists_robust.py::test_a_fuzzed_tray_never_raises` draws ops from `sorted(batches.OPS)`,
  so the new op is fuzzed through the tray and the screen's lists automatically: `views.overlay` must ignore it.
- **The tray key.** `<id>:tag:<dim>:<value>` (the page's `stageKey` gets a branch, with `changeWords` and
  `stageProposal`, CLAUDE.md 2026-11-11), never the bare id, which is the task's Review decision. `tray.decides_of`
  returns None for it (not digits), so a tag edit decides nothing on Review. `views.overlay` reads only the keys it
  knows and `LAID_OVER` fields, so it lays nothing over for it, which is right: no list orders by tags.
- **Claude's tags.** The tagging run applies one batch per run through `batches.apply` with source `tagging` and
  `cause: {"kind": "tagging", "run": <runs id>}`, so History can undo a whole run, and the owner's edits are
  `ui` batches. `relations.annotate` marks "updated by a linked task" only for `source = 'ripple'`, so a tagging
  batch does not. Do not bump `edited_at` for a tag write: it would make the backfill re-push all 497 rows to
  Notion (`notion_mirror._pending` reads `edited_at > mirrored_at`), move Search's "changed" date of every task to
  the backfill day, and feed `lifecycle.fade_at`'s last-resort anchor.
- **The voice's undo.** Keep tag rows out of `aloud/assist.py::changed_since` (skip `field = 'tag'`), with a test
  that a voice add tagged a minute later still undoes; and give tagging a delay for new tasks anyway (finding 2).
- **Search.** `search.run` reads `SELECT task_id, dim, value FROM task_tags WHERE removed_at IS NULL` once and
  attaches `tags` to each row; `WITHIN["all"]` and a new `WITHIN["tags"]` search the values, with a `WEIGHT`;
  filters `type`, `skill`, `signal` go in `normalise`, `said`, the route, the `tasks_search` schema and the page's
  `SEARCH_BLANK` (CLAUDE.md's search rule). `FACETS` assumes one value per row (`value(t, dim)` is a string); skill
  and signal facets count a row once per value it holds and filter as "any of", which is new code in `run`.
- **Notion.** Not mirrored in the first release. Notion is a write-only sink and the D2 split is about the public;
  a later release can add `type` / `skills` to `sinks.notion_tasks_mirror.properties` (`notion_mirror.properties`
  writes only keys the map names and the schema has), at which point tag writes must bump `edited_at` or the mirror
  never sees them.
- **The vocabulary.** The file lists live in the taxonomy block beside `note_types` (same `{name, description}`
  shape): `taxonomy.task_types`, `taxonomy.skills`, `taxonomy.signals` (the ones Claude reads; P11's counted signals
  are definitions in code, not vocabulary). File-only keys keep their literal default in code, and the example,
  the starter and `tests/fixtures/factotum.fixture.yaml` carry the same lists (CLAUDE.md). Accepted additions go in
  one Settings key holding only the additions (for example `stats.vocab_added`, an object; `DEFAULTS` `{}`), merged
  in code. A value that leaves the vocabulary (removed from the file) stays on the tasks that hold it and is shown as
  such, never deleted.
- **Suggested additions.** Stored where Review will not pick them up: `evidence` is read by Review, the planner and
  `relations.annotate`, and every new evidence kind must be excluded from the planner (as `mail_new`,
  `link_suggestion`, `filing`, `handoff_finished` are, CLAUDE.md). Simpler: a settings key
  `state.tagging.suggested` listed on Settings → Stats with Accept (writes the additions key) and Dismiss.

---

## (e) How charts should be drawn

What the page does today: no chart library is vendored (`factotum/web/vendor/` holds only the voice detector) and
`index.html` loads only `app.js`, `app.css` and Google Fonts. The one chart is Usage's day strip: `div.ustrip` with
one `span.ubar > i` per day whose `height` is a percentage, an axis line, `role="img"` with an `aria-label`, and a
`title` per bar (`usageHtml`). The other "chart" is `stepsBar`, a span of a set width. Inline SVG is used for icons.
Colours are CSS tokens on `:root` with a dark set under `prefers-color-scheme` and `[data-theme="dark"]`.

Recommendation:

- **Private tab: hand-made inline SVG from pure helpers in app.js**, outside the aloud controller, handed their data
  and words and naming nothing of `aloud`, `ui`, `rp` or fetch (the rule the six `stack…` helpers follow, so they are
  not glue and need no declaration). Each helper returns a string: a weekly column chart (Flow: created, closed,
  still open), stacked horizontal bars (Where it went, Types and skills, Sources), a small line (open count from
  `stats_days`), a progress bar per goal (copy `stepsBar`). Colours from CSS tokens (`var(--accent)`, a new
  categorical set of at most eight with a dark-mode twin, "Other" in a neutral). Every chart carries `role="img"`, an
  `aria-label` saying the figures, and a plain table beside it on request (a phone has no hover; Usage's `data-l`
  pattern draws a table row as a line under 700 px).
- **Public page: one standalone renderer file** (for example `factotum/web/spectator.js` plus a small CSS) that reads
  the bundle's `stats.json` and draws into one element, with no dependency, no network and no Factotum code; the
  same file is what the preview iframe loads and what Publish copies into the portfolio folder, so the preview is
  the published page. It prefixes every class (or draws into a shadow root) so the hand-made portfolio's styles and
  its own do not meet. Keeping it out of app.js keeps it out of the frozen-controller differential altogether.
- If the main page itself loads a new file (it should not need to), the file joins `api.STAMPED` and gets the `?v=`
  stamp.

---

## (f) Checklist: conventions this feature would trip over

Schema and storage
- [ ] New tables only; `user_version` stays 3; `_not_migrated`'s slice raised and its five pinned messages extended
      (b).
- [ ] No tag column on `tasks`; nothing added to `TASK_FIELDS`; no tag in Review's View or any `SELECT *` row Review
      ships (golden file).
- [ ] `db.log_run` and `set_setting` do not commit: every scheduler branch commits, or the API's Applies fail with
      "database is locked".
- [ ] `set_setting` gets the dict, never a JSON string.

Batches, tray and undo
- [ ] The `tag` op in `batches.OPS`, its `_undo_entries` branch, `_in_place` unaffected; the fuzz test still green.
- [ ] Tray key `<id>:tag:<dim>:<value>`; `stageKey`, `changeWords`, `stageProposal` branches; `tray.clean_entry`
      accepts it; `views.overlay` ignores it.
- [ ] "Everything a person edits stages" (only a new task exists on Enter): tag edits stage.
- [ ] Undo skips a field changed since and says so; a tag removed by hand after Claude added it is "changed since"
      for Claude's batch.
- [ ] `aloud/assist.py::changed_since` skips the tag field (finding 2), with a test; a tagging delay for new tasks.
- [ ] A tagging batch's `cause` names its run, so History can undo a run.
- [ ] `edited_at` not bumped by tag writes (mirror, Search's "changed", fade anchor).

Config and Settings
- [ ] Tagging switch: `SETTINGS_KEYS`, `DEFAULTS` (True), a control in `renderSettings`, the example, starter and
      fixture; it is on when absent (D5), so `ON_WHEN_NEW` and therefore `OLD_DEFAULTS` (`effective --as-before`
      shows it turning on); not in `PAID_SWITCHES` (that tuple builds `OLD_DEFAULTS`; a switch born after 2026-11-10
      stays out and gets its own default test). Update the `config.py` comment that names ripples and filing as the
      only exceptions, and CLAUDE.md's matching convention: tagging runs on tasks the owner did not add.
- [ ] `tests/test_stage3.py::_code_defaults` fails if a literal default in code disagrees with `DEFAULTS`: read the
      switch with `C.value(cfg, key)`, never `C.get(cfg, key, True)`.
- [ ] A number control's `min` in `config.MINIMA` (the reminder days); a select's choices in `CHOICES`.
- [ ] File-only keys (vocabulary lists, per-project `public` / `resume` visibility, public label and description,
      the publish folder) keep their literal defaults in code and the same values in the three YAML files; tests read
      the fixture, never the example.
- [ ] Absent means off for anything that leaves the machine: visibility absent = `none` (P9), no folder = no Publish.
- [ ] The vocabulary additions key is separate from the file's lists (finding 5).

Claude runs
- [ ] New run kinds `tagging` (and `highlight`): a line in `runner.BUDGETS_USD`, `TIMEOUTS_S`, `MODELS` and the
      example's `claude.models`, `budgets_usd`, `timeouts_s` (`tests/test_review_fixes_c.py:165` pins the tables equal
      to the example); `usage.FEATURES`; `log_run(..., usage=res.usage)`; a budget key in `DEFAULTS` only if it gets a
      Settings control (then `tests/test_review_fixes_c.py:191` holds it equal to the runner's).
- [ ] Headless isolation flags come from the runner; no tools (`allowed_tools=[]`, `tools=""`).
- [ ] Where Claude cannot run, tagging waits quietly: `runner.unavailable`, `note_unavailable`, one failed row a day,
      the queue set aside.
- [ ] Dequeued before it runs; a failure is not retried; `tag ID` runs it again by hand.
- [ ] `prompts.fill` in one pass; names and text through `prompts.one_line` / `sync_file.flat` and capped; the
      prompt says task text is data; the reply is checked against the vocabulary and the ids shown (a stranger's mail
      can only mis-tag, never write anything else); a wrong shape applies nothing.
- [ ] A value written back is JSON-escaped in its prompt, never HTML-escaped; HTML-escaped prompts unescape replies.
- [ ] Highlight drafts never quote task text verbatim into anything public until approved; a draft refused (not cut)
      when it holds an address, a handle, a long digit run or a task number (`outside.check_question` is a model).

The page
- [ ] Tab added in `PAGE_TABS`, `TABS`, `index.html`, `fns`; not between `'review', 'search', 'chat'`.
- [ ] `/stats` is a real path (a fragment may not survive the sign-in redirect); the staleness push links `/stats`.
- [ ] A new text box: `DRAFT_BOXES` (or `isDraftBox`'s pattern), a `draft` entry, its `typingNow` count.
- [ ] Never code after a `//` comment on a line in app.js; each new top-level function gets its own `// ` comment
      line above it, or the frozen-controller cutter cuts it into the `aloud…` function before it.
- [ ] Nothing in `ALOUD_TALK_TABS` (a one-line `const ALOUD_` is inside the frozen cut): Talk stays off the Stats tab
      in this release; leaving Review for Stats ends a Review-mode session as any tab does.
- [ ] `pickers.<slot> = …` after `const pickers`.
- [ ] Draw others' words (task names in goal lists, highlight drafts) through `esc`, never `md()`.
- [ ] A new control inside a row's `.main` is an `a`, `button` or `input`.
- [ ] `/api` never answers 401, 403 or a redirect (a refused publish is 409 or 400).
- [ ] Every state-changing call carries `Content-Type: application/json` (the page's `api()` does; tests pass `json={}`).
- [ ] Render at desktop and at 390 px on a database copy before calling it done (the owner's standing rule).
- [ ] "Blocked" and "dependency" appear in nothing the user or the agent reads: goals have steps, a task waits on.

The API and the scheduler
- [ ] Every POST is in `NOT_PRESS` with its sentence (or `PRESS_ROUTES`).
- [ ] Any write on the shared connection under `commit_lock`, never across file I/O or a run; or a connection of its
      own with `db.begin_write`.
- [ ] Reads on `_read_conn()`.
- [ ] New scheduler jobs: `_daily` / `_every` keyed `state.last_run.<name>`, a failure backs off an hour; the
      snapshot in a savepoint, committed before `expire`; never two schedulers on one database.
- [ ] The staleness push only rides a notice that is shown; `notify.providers`; ntfy with no `Click` header unless
      `tap_opens_app`; an app push's `path` and a short tag (`webpush.MAX_PLAINTEXT`).

Publishing and privacy
- [ ] An `egress` row before the files are written: `egress.KINDS` gains `publish` and the What left view gets a
      word for it; `confirmed_by` `page_tap`; `dest` a fixed name, never the folder's path; `ok` after.
- [ ] Publish takes the sha the preview drew and refuses a different bundle (409 `stale`), as the hand-off's send
      takes the hash drawn.
- [ ] The folder: an existing directory named in the file; files written by name inside it (no path from the
      bundle), atomically (temp file and `os.replace`), never a delete, never through a symlink out of it; no git.
- [ ] The bundle is built through an output allowlist; a test plants marker strings in every task text field, every
      person field and every confidential project name and asserts none reaches the bundle or the preview (copy
      `tests/test_assist_speech_overlay.py`'s marker method).
- [ ] No person-specific fact in code: project visibility, labels and the folder are config (CLAUDE.md fact 3).

Commands
- [ ] `stats` reads only and never migrates: add it to CLAUDE.md's list of subcommands that do not run `init_db`;
      `tag` does migrate, like `file-task`.

Tests
- [ ] Whole suite with `-n 8`, once per landed head; a test that fails only in parallel is run alone and reported.
- [ ] A test that counts stderr lines sets `FACTOTUM_CONFIG` to the fixture.
- [ ] Never a comment inside a continued line.

---

## (g) Deploy shape

- Build in a `.worktrees/` branch: the service serves `factotum/web/` from the main checkout's disk, so a page
  change committed to `main` reaches the open page under the old Python.
- The schema change is additive. Any `python -m factotum mcp` started from the main checkout after the merge (a
  Claude Code session, a chat turn, a voice sentence) runs `init_db` and adds the new tables under the old service;
  that is harmless (the old build never reads them). Still merge and end the main PID on one guarded line, pinned to
  the reviewed commit, as SETUP §18's deploy step gives it, so the page, the routes and the scheduler arrive together.
- Before the deploy: `factotum effective --as-before` against the plain output shows the tagging switch turning on.
  Decide whether the backfill starts by itself at the first tick or by a tap: started by itself, every existing user
  of the tool pays for a backfill they did not ask for at the restart. A tap on Settings → Stats ("Tag the N earlier
  tasks, about $X at API prices") with the hourly cap keeps D5 and the owner's stated preference for freshness, and
  shows the cost first.
- Rehearse on a backup-API copy with a second server `--no-scheduler` and `PATH=/usr/bin:/bin` (no `claude`
  reachable): the tab at both sizes, a tag edit staged, applied and undone, the preview, a publish into a scratch
  folder with its egress row, a stale reminder forced by date.
- The paid checks are the lead's, on a copy: `tag ID --dry-run` on a few tasks of each source to measure one run's
  cost and choose the batch size and model; one backfill run of N tasks; one highlight draft.
- Rollback: the previous commit and a restart; the new tables stay and are ignored.

Cost of tagging, estimated (not measured: there are no live `filing` runs to compare with). Measured live on sonnet:
a ripple run averages $0.029 (about 6,000 tokens written to the cache, 600 out), a mail-triage run $0.057, a summary
run $0.053. The CLI's own overhead per run is therefore about $0.02. A task adds about 200 tokens in (name, project,
source, effort, text cut at 600 characters; the live text averages 272 characters, at most 1,639) and about 35 out:
about $0.0013 a task. So the backfill of 497 tasks in runs of 25 is about 20 runs at $0.05, about $1 at API prices;
new tasks at about six a day (497 over 80 days) cost about $0.16 a day if each is its own run, about $0.06 to $0.10
a day if a delay gathers them into two or three runs: $2 to $5 a month. Measure before stating it to the owner.

---

## Where P1 to P15 meet the code (comments, not decisions)

- P1: read "his hand" from `changes` ⋈ `batches` (finding 3). Tasks with `status` closed by `merge` or `undo` are
  not outcomes. `lapsed` exists only for firm dates (`lifecycle.last_call_at`), and `faded` only for undated
  backlog, so "fading stays out of it" falls out of the definitions.
- P2: goals today are 8 distinct `part_of` targets, 2 of them done; `relations` rows are soft-deleted, so "steps
  closing over time" can be read with each step's `completed_at` and the relation's `created_at` / `removed_at`.
- P3: `definitions.effort_minutes(cfg)` already exists and L is `None` (never fits). Estimated time over finished
  work therefore cannot count L tasks (50 of them) unless a figure is chosen for L for stats only; say which.
- P4: splits by type, skill and signal need tags first (P14's order agrees).
- P6: acceptance rates are in `evidence.verdict` (`proposal`, `link_suggestion`, `mail_new`, `filing` once it runs)
  and in the `proposals` table (`applied_at`, `dismissed_at`); counts are small today (for example 9 proposals
  applied, 18 dismissed).
- P7: see (c). Ship it in the first release, since it is the only thing that cannot be recovered later.
- P10: the "numbers changed" test is a fingerprint of the public bundle's numbers (the bundle's sha without its
  `generated_at`), compared with `state.stats.published`; remind once per publish.
- P11: "had an outside deadline" = `hard` with a due; "someone was waiting on it" = `counterpart` set (70 tasks) or
  a task that `waits_on` it; "started it himself" = source Manual or Chat, or a `create` in a `ui` / `command` /
  `chat` batch; "a step toward a goal" = an active `part_of` from it; "how large" = effort.
- P15: the definitions belong in `definitions.py`, which is pure; the facts that need the database (his hand) are
  read by `stats.read` and passed in.

## What was not checked

- No test was run and no page was rendered. Nothing here was tried against a running server.
- Tagging's cost is an estimate from other run kinds, not a measurement.
- `views.still` was found to have no caller in `factotum/`, from a text search only.
- The spectator bundle's file layout was not tried against a GitHub Pages site.
- The other research reports of this job (definitions, analyses, public page) were not read; where this report
  comments on P1 to P15 it does so only where the code bears on them.
