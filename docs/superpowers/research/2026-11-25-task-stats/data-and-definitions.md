# Task stats: the data and the definitions

Research for the task-stats feature (owner decisions D1–D8, proposals P1–P15). Written 2026-11-25 from the code on
`main` (6cd94ac) and read-only counts on the live database (`data/factotum.db`, schema `user_version` 3, read through
`sqlite3.connect("file:…?mode=ro", uri=True)`). "Today" in the counts is 2026-11-24, the owner's day; a due's day is
`definitions.due_day(due, zone)` with the owner's configured zone (a US zone, offsets −07/−08). Project names are
replaced by Project A, B, …; area names are the example config's.

## 0. The findings that matter most

1. **History starts on the owner's day 2026-11-01, not 2026-11-02.** The first batch is 2026-11-02T00:01Z, which is the
   evening of 2026-11-01 where the owner is; the import ran that day and stamped it on hundreds of rows. Every task
   created before then (394 rows: the reliable marker is a `links` row of kind `notion_page`, which only the importer
   writes) has **no actor and no history**: no batches, no changes, no reopen record, no due history, and its
   `last_reviewed_at` (322 rows) and `completed_at` (166 rows) are import stamps, not the owner's acts.
2. **P1 as written counts recording-made firm dates, and that halves the follow-through number.** Of the 139 firm-dated
   tasks (not merged away), 43 are recordings' dates the owner never acted on before the date; they hold all 12
   "lapsed" rows and most drops. The on-time share of closed firm-dated tasks is **49 %** under P1 as written
   (55 of 113) and **68 %** (46 of 68) under the rule recommended in §3.3 (an outside deadline, or a date the owner set,
   or one he acted on before it came due). With one day of grace it is **82 %** (56 of 68).
3. **`completed_at` is the day a close was recorded, not the day the work was done.** 10 of the 15 "late" commitments
   are late by exactly one day; Canvas items due 23:59 are recorded closed by the next sweep or Review session, and
   the first Review sessions after the import closed 70 old tasks on 2026-11-01/02. Lateness is an upper bound.
4. **The 166 faded and lapsed rows are all the import's classifier** (`closed_by = 'import'`, `completed_at =
   2026-11-01`), not the lifecycle over time. Since then the lifecycle has expired exactly one task (lapsed, batch 122,
   later dropped at Review). A Flow chart must not show a 166-close spike on 2026-11-01 as the owner's doing.
5. **Several things cannot be rebuilt later** and must be snapshotted from the first release: the Review queue's size
   and reasons, scores and priorities, fading/last-call state, "offered" history before 2026-11-20, and the config in
   force (project list, weights, effort minutes, tag lists, visibility). The stored `tasks.score` column is a frozen
   Notion-era value, never updated since the import. A daily snapshot of the counts plus one row per open task is
   under 5 MB a year (§2.3).
6. **Small numbers everywhere outside "all time":** 8 goals (2 reached), 6 long-term tasks, 31 firm-dated tasks since
   history began, 0 to 32 closes a week. Any per-week, per-type or per-project rate needs a floor (§4.1).

## 1. Inventory: what is recorded

Legend for "trust": **A** written by one code path with a clear meaning; **B** meaningful but with a known artefact;
**C** an artefact or overwritten, not usable for stats.

### 1.1 `tasks` (497 rows; 394 imported, 103 made since)

| Field | Kind | Who writes it | Filled | Trust and notes |
|---|---|---|---|---|
| `created_at` | time | importer (Notion `created_time`, minute precision, `…000Z`); `sync_file` (the **recording's start time**, `rec.start_utc`, `sync_file.py:194/278`); Canvas, planner, batches (`now_iso()`) | 497 | **B.** Three formats: `…000Z` (394), `+00:00` (101), naive (2 Plaud rows). For Plaud it is when the meeting happened, not when the task was written. UTC: convert to the owner's zone before taking a day (a review close shows a negative age of −1 day on 3 rows when compared raw). |
| `completed_at` | time (date only) | `batches._resolve` (`today` the caller passes: the owner's day in the routes, the automation's local day), importer (Notion "Completed", or the import day for re-classified rows) | 383 | **B.** A day, no time. The day the close was recorded. 46 closed rows have none (38 done, 8 dropped), all from the Notion era. Cleared by `reopen`. |
| `closed_by` | actor | `batches.apply(closed_by=)`: the batch source (`review`, `ui`, `connector`, `planner`, `ripple`…) or a caller's word: `canvas`, `voice` (a recording said done/drop), `mail-evidence`, `calendar`, `merge`, `undo`, `import`; NULL on Notion-era closes | 310 | **A** since 2026-11-01. NULL on 119 Notion-era closes (92 done, 27 dropped): actor unknown (the owner in Notion or the old sync). Overwritten by a later close; cleared by reopen. Live values: review 95, ui 30, canvas 10, voice 3, merge 4, planner 1, connector 1, import 166, NULL 119 (closed) + 68 (open). `mail-evidence` and `calendar` have never fired. |
| `status` | outcome | batches; importer | 497 | **A.** done 182, dropped 81, faded 154, lapsed 12, open 68. |
| `due`, `hard`, `due_is_datetime` | commitment | the creator (recording model, Canvas, importer, a `create`), then batches (`set`) | due 226, hard=1 145 (3 of them with no due) | **B.** Five shapes: date (145), local date-time with no offset (25), date-time with `+00:00` (24), `−07:00` (28), `−08:00` (4). 15 dues fall on a different owner's day than their written date. The value at creation is never a `changes` row for Plaud, Canvas and planner creates (they call `upsert_task` outside a batch: `sync_file.py:277`, `canvas.py:124`, `planner.py:182`). |
| `effort` | size | the creator's model or table (Canvas by item type, `canvas.normalize`), importer | 496 | **B.** A model's guess at creation; changed by the owner once in history. XS 84, S 204, M 158, L 50, none 1. |
| `project`, `area` | grouping | creator, batches | 497 / 497 | **A.** 14 projects (13 in the config, 1 with 5 tasks that is not), 4 areas (Work 306, Academics 122, Research 57, Personal 12). One project holds 183 tasks (37 %). |
| `source` | origin | creator | 497 | **B.** Plaud 374, Canvas 60, Email 21, Claude 20, Calendar 8, Mail 6, Chat 5, Manual 2, Planner 1. **`Email` (old sync) and `Mail` (Factotum) are the same origin under two labels.** `Claude` = made by a connector or skill (`batches.CREATED_SOURCE`). |
| `counterpart` | person owed | creator's model, batches | 70 | **B.** Free text a model extracted; 68 of the 70 are on tasks made since the import, so a "people" panel has almost no Notion-era data. Private only (names). |
| `waiting_on`, `waiting_since` | person waited on | batches | 4 / 0 | **C** for history: `waiting_since` is never filled; `legacy_status = 'Waiting'` (3 rows) is the Notion-era equivalent. |
| `top_rank`, `longterm`, `snoozed_until`, `manual_priority` | owner intent | batches | 2 / 6 / 16 / 1 | **A** since 2026-11-01 (their changes are recorded). |
| `last_reviewed_at` | time | Review decisions (Keep, Later and the card answers write it, `review_decide.plan`; Done/Drop do not), importer | 409 | **C as a column:** 322 rows hold the import day. Read Keep from `changes` (field `last_reviewed_at`, an owner batch) instead. |
| `last_offered_at` | time | `review_pass` arrival (direct `UPDATE`, `review_pass.py:231`) | 151 | **C for history:** overwritten, no record before the walk's `walk_items.arrived_at` (since 2026-11-20). |
| `mentions`, `last_mention_at` | count, time | `db.add_mention`; importer copied Notion's count | 497 | **B.** The `mentions` table has rows only since 2026-11-02 (96); the counter carries Notion-era counts with no rows. `last_mention_at` on imported rows is a proxy (`created_at` or Notion's last edit). |
| `why_now` | text | planner (241 rewrites in `changes`), importer | 410 | **C.** An automation artefact (CLAUDE.md); never evidence of anything. |
| `score`, `priority` | derived | importer only | 373 / 374 | **C.** Frozen Notion-era values: no code writes the column; scores are computed on read (`relations.score_one`, called from `views.py`). The 104 rows made since have NULL. |
| `edited_at`, `mirrored_at`, `notion_page_id`, `neighbours_seen_at`, `calendar_event`, `legacy_status` | | various | | **C.** `edited_at` is bumped by every batch, the planner's `why_now` included; `calendar_event` was set by the old sync on every dated task (CLAUDE.md). |
| `outcome` | text | the outcome question | 2 | Too sparse to use. |
| `context` | text | creator, batches (`add_note`, ripples, "Dropped by voice …") | 497 | Mixed authorship; the D1 rule keeps it out of anything public. |

### 1.2 `batches` and `changes` (150 batches, 1,155 change rows, since 2026-11-02T00:01Z)

- `batches`: `created_at` / `applied_at` (UTC instants), `source` (actor), `undone_at`, `cause_json` (since 2026-11-19 a
  tray Apply names `applied_by` and `staged_by`: page, carry, said, assistant, connector). Batch sources: review 44,
  ui 29, planner 27, plaud 21, connector 11, canvas 11, ripple 5, chat 1, automation 1. One batch undone. A batch where
  every change was skipped is deleted (`batches.apply`), so there is no record of attempts.
- `changes`: one row per field written (`_write_fields`), with JSON `old` and `new`, plus pseudo-fields `created`,
  `reminder`, `link`, `thread`, `evidence`. Fields written by source: review: `last_reviewed_at` 110, status 102, link 48,
  evidence 51, `snoozed_until` 18, reminder 14, created 7, due 5, longterm 5; ui: status 30, `top_rank` 10, reminder 7,
  due 4; connector: created 20, reminder 11, link 8; planner: `why_now` 241, evidence 31, status 1; canvas: status 10,
  due 7; plaud: context 22, `calendar_event` 8, status 3, hard 2, due 2.
- **Trust: A,** with four caveats. (1) An undo restores fields with a direct `UPDATE` and writes no `changes` row
  (`batches._undo_entries`); a reader must treat every change of a batch with `undone_at` as void (and an undo can
  skip fields "changed since", so a few may stand: check `undo_json` if exactness matters). (2) Creates outside a
  batch (Plaud, Canvas, planner, and Chat before 2026-11-10) have no `created` row: 2 of the 5 Chat tasks lack one.
  (3) Canvas rewrites a due to the same instant in another spelling: 6 of its 7 `due` changes move the day by 0.
  Compare days, never strings. (4) `completed_at` in a change is the caller's day, `batches.created_at` the UTC instant.
- Who is "the owner" in a batch: `ui`, `review`, `command`, `chat`, `ntfy` (a reminder's Done or Snooze), `said`
  (voice). `connector` is a Claude conversation the owner was in (claude.ai or a skill session); counted as his with a
  flag. `planner`, `plaud`, `canvas`, `ripple`, `automation`, `mail` are automations (`plaud` = what a recording said,
  which is the owner's voice but a model's reading of it). 201 distinct tasks were touched by an owner batch.

### 1.3 The other tables

| Table | Rows | Time / actor / outcome | Notes for stats |
|---|---|---|---|
| `relations` | 32 | `created_at`, `source` (batch source), `batch_id`, `removed_at` | part_of 24 (all since 2026-11-13), same_as 6 (2 from the import), waits_on 2; none removed. Never deleted. |
| `evidence` | 246 | `at`, `kind`, `judged_at`, `verdict` (applied / dismissed / reviewed / staged) | Never pruned. `at` is naive for the mail kinds and ICS (zone not checked), `+00:00` for proposals and link suggestions, `Z` for Slack: never compare as text across kinds. mail_new 146 (122 dismissed, 24 staged), proposal 39 (9 applied, 18 dismissed, 6 reviewed, 6 pending), link_suggestion 14 (13 applied). The source for P6's "how often he accepted". |
| `reminders` | 47 | `created_at`, `created_by` (batch source), `fire_at`, `status`, `sent_at` | Never deleted; `status` overwritten (pending / sent / snoozed / done). A reminder set by the owner is a commitment signal. |
| `mentions` | 96 | `at`, `source_kind` (plaud 89, canvas 7) | Since 2026-11-02 only. |
| `links` | 987 | `created_at`, `kind` | `notion_page` (394, the import marker), `plaud_note` 484, `note_page` 89, `mail_thread` 12, `calendar` 8. A thread link added by `follow_thread` is deleted by its undo. |
| `runs` | 648 | `started_at`, `kind`, `cost_usd`, `ok`, tokens since 2026-11-20 (`state.usage.complete_since`) | Never pruned. sync-file 49 (recordings processed), planner 28, mail triage 128. |
| `walks`, `walk_items` | 5 / 69 | `started_at`, `ended_at`; items `arrived_at` (offered), `done_batch_id` | Review passes since 2026-11-20 only. Not pruned for kind `review`. The only record of what Review offered and when. |
| `chat_threads`, `chat_messages` | 30 / 68 | `created_at`, `origin` | The owner can delete a thread; session threads are pruned. Not a stats source. |
| `aloud_*`, `cards`, `lookups`, `egress`, `handoffs` | small | | `aloud_turns` pruned after 90 days, cards after 90, egress after a year. Usage of the voice features only. |
| `settings` | 72 | `state.last_review_at`, `state.last_run.*` | Single overwritten values; no history. |

**Deleted by the code** (grep of `DELETE FROM`): batches (only an empty one), links (a thread link on undo; the old
`task` kind in migration 1), chat threads and messages, walk items, aloud and assistant records, cards, egress,
lookups, handoffs, push subscriptions, the ripple queue. **Never deleted:** tasks, changes, batches with content,
relations (soft-deleted), evidence, mentions, reminders, runs.

## 2. What can be rebuilt from history, and what must be snapshotted

### 2.1 Rebuildable

| Measure | From history since 2026-11-01 | Before |
|---|---|---|
| Created per day | `tasks.created_at` (owner's zone) | Yes (row creation in the old sync; for recordings, the recording's time) |
| Closed per day, by kind and actor | `changes` status rows (batch instant) or `completed_at` + `closed_by` | Partial: 46 closes have no date; 119 have no actor; 166 are the import's classifier on 2026-11-01 |
| Reopens | `changes` status → `open` (1 so far), minus undone batches | No |
| Open count on a day | created minus closed, replaying reopens and undone batches | Approximate (the 46 undated closes) |
| Overdue / slipped on a day | due and hard history: the first change's `old`, else the row's value, then each change | Assumes the date never moved |
| Later, Top, long-term, waiting on a day | `changes` of `snoozed_until`, `top_rank`, `longterm`, `waiting_on` | No |
| Review habit (days with decisions, decisions per session) | review batches; walks since 2026-11-20 | No |
| What Claude proposed and was accepted | evidence verdicts, `cause_json.staged_by` | Partial |
| Goals and steps over time | `relations.created_at` / `removed_at` and the steps' close history | n/a (part_of exists since 2026-11-13) |

### 2.2 Not rebuildable: snapshot from the first release

1. **Review queue size and reasons** (`review_queue.count` and `undecided_count`, reasons per item). They depend on
   flags from evidence judged later, the fade clock (mention history before 2026-11-02 is only a counter), the offered
   stamps (overwritten), the day's link-suggestion cap, and the config of that day.
2. **Score and priority** per open task: computed on read from config weights, links and mentions; the config is not
   versioned and the stored column is a Notion-era fossil.
3. **Fading-soon and last-call state** (`lifecycle.fade_at`, `last_call_at`) — same dependencies.
4. **What was offered on Review** before 2026-11-20 is gone; after it, `walk_items` keeps it while walks are not
   pruned. Snapshot the offered count anyway (pruning is an open point in CLAUDE.md).
5. **The config in force**: projects and aliases, weights, `never_fades`, `effort_minutes`, the tag lists (D5),
   the visibility settings (D2/P9), `lifecycle.*`. A config fingerprint per day, plus the values the stats read.
6. **Tags as they stood** (D5): if tags become a batch-written field their history is rebuildable; a backfill re-run
   with a changed list must be a batch too, or the old tags are lost.

### 2.3 The nightly snapshot

Taken once per owner's day (like the other daily jobs, keyed `state.last_run.stats_snapshot`), after `expire`, on the
scheduler's connection, committed by the caller. A missed night stays a gap, marked, never back-filled with rebuilt
figures that would look identical.

`stats_days` — one row a day: `day` (owner's day, PK), `taken_at` (UTC), `build` (the build stamp), `config_fp`
(hash of the keys the stats read), `config_json` (those keys: projects, weights, effort minutes, tag lists,
visibility), `zone`, `defs_version` (bumped when a definition in `definitions.py` changes meaning).

`stats_day_counts` — one row per day per scope (`all`, each area, each project; today 1 + 4 + 14 = 19):
`day, scope_kind, scope, open, open_firm, overdue, slipped, due_today, due_next_7, later, waiting_person, waits_task,
top, longterm, unsized, open_minutes_est, review_count, review_undecided, review_new, review_reasons_json,
fading_soon, last_call, offered_today, created, done, dropped, faded, lapsed, reopened`. About 19 × 365 ≈ 7,000 rows a
year, under 1 MB.

`stats_day_tasks` — one row per open task per day: `day, task_id, score, priority, due_class, why (the
`definitions.reason` code), reasons_json (Review reasons), top_place, offered (0/1), later (0/1)`. With ~70 open tasks,
≈ 25,000 rows a year, 2–3 MB with an index. It is the cheap insurance: any per-task measure invented later can be
rebuilt from it, which the aggregate table cannot do.

Total under 5 MB a year on today's volume; at three times the volume, under 15 MB.

## 3. The definitions, made precise

All of these belong in `factotum/definitions.py` (P15) as pure functions over rows already read (tasks, their
`changes` with batch source and instant, relations), so the private engine, the spectator bundle and the question
box's tool share them.

### 3.1 Common building blocks

- **History start** `history_since`: the instant of the first batch (2026-11-02T00:01Z here). Store it once in a
  `state.` key at the first release (a fresh install sets it at install). A task is **imported** when it was created
  before `history_since` or carries a `links` row of kind `notion_page` (394 here; 392 by date, 2 more by the link).
  For an imported task every owner-act test is "unknown", never "no".
- **The owner's day** of an instant: `definitions.today`-style conversion through `owner_zone(cfg)`; of a due:
  `definitions.due_day`. `completed_at` is already a day. A batch instant must be converted before it is compared with
  a due day (`batches.created_at` is UTC).
- **Owner batch**: `source ∈ {ui, review, command, chat, ntfy, said}`; `connector` counted as the owner's with a flag
  (decide once; see §5). **Void change**: any `changes` row of a batch with `undone_at`.
- **Not a task for counting**: the `src` of an active `same_as` relation (6 rows: 4 dropped with `closed_by = 'merge'`,
  2 from the import with other statuses, one of them `done`, which would otherwise count a finished thing twice).
  Count the survivor. Also exclude a create undone by History (`closed_by = 'undo'`, none today).
- **Owner act on a task before a moment**: a non-void change by an owner batch, before the moment, in one of
  `created`, `top_rank` (to a rank), `due`, `hard` (to 1), `last_reviewed_at` (Keep or Later), `reminder`,
  `longterm`, `snoozed_until`, `name`, `context`, `effort`, `counterpart`, `waiting_on`, `link`, `thread`. Close fields
  (`status`, `completed_at`, `closed_by`, `outcome`, `evidence`) never count: **the qualifying act must come strictly
  before the outcome**, or every closed task qualifies by its own close and the rate measures nothing (this selection
  bias is the main hole in "kept at Review" as P1 words it).

### 3.2 P1 as written, measured

"A firm date, or taken on by him (added by hand, pinned, given a date by him, kept at Review); a recording's task he
never touched is not one." Read literally (a firm date is enough), on today's data: **208 commitments**, of which 139
firm-dated and 69 undated. Firm-dated outcomes: on time 55, late 25 (11 by one day), done with no date 6, dropped 21,
lapsed 12, open 20 (4 overdue).

Weaknesses, with evidence:

1. **Recording dates.** 53 of the 139 firm dates were created by a recording (Plaud), 43 of them never acted on by the
   owner before they came due. A recording's "by Friday" is a model's reading of a meeting, sometimes someone
   else's deadline. These 43 hold all 12 lapsed rows and most drops.
2. **The 12 lapsed rows are the import's classifier** (hard date more than 7 days past, under 3 mentions,
   `lifecycle.classify_import`), stamped 2026-11-01. They say how the old sync's extracted dates aged, not how the
   owner kept his word.
3. **"Kept at Review" read from the column** counts 322 import stamps; it must be read from `changes`.
4. **"Kept" with no ordering** counts the close itself; see §3.1.
5. **"Email"-sourced firm dates** (10, all imported) came from the old sync's mail reading; nothing shows the owner
   accepted them.

### 3.3 Recommended rule: a commitment

A task (not merged away) is a **dated commitment** when it has a firm date (`hard = 1` and a due) and one of:

- (a) **an outside deadline**: `source` is a course or calendar system (`Canvas`, `Calendar`; configurable as a list
  in `definitions`), whatever the era;
- (b) **his own**: he made it (`source` Manual or Chat, or a `created` change in an owner batch), or an owner batch set
  its due or its hard flag;
- (c) **accepted**: an owner act (§3.1) before the end of the due day and before any close.

It is an **undated commitment** when it has no firm date and (b) or an owner act of kind created, pinned, kept,
reminder or long-term came before any close. (A soft date the owner set counts here as "given a date by him".)

Counts today: **86 dated commitments** (outside 64, his own 3, accepted 19) and **69 undated** (155 in all). The 43
untouched recording dates and the 10 imported mail dates are not commitments; they can still be shown privately as
"dates heard, not taken on".

Dated outcomes under this rule: on time 46, late by one day 10, late by two or more 5, dropped 7, lapsed 0, open 18
(2 overdue). Import era (Canvas and calendar only, plus 2 accepted): 59; since history began: 27.

### 3.4 Follow-through outcomes (dated commitments)

Evaluated on the task's final state, with the "due that counts" defined first:

- **The due that counts**: the due in force at the end of its own day while the task was open. A due moved forward or
  back **before** its day passed replaces the old one (renegotiated, not missed). A due moved **after** its day passed
  does not: the missed day stays the one judged (today: 4 moves of soft dates after they passed, none of firm dates;
  rebuilt from `changes.old`). Canvas's same-day rewrites move nothing (compare days).
- **Done on time**: `status = done` and the close is on or before the due that counts. With a time on both, compare
  instants (the close batch's instant against `due_at`); else days (`completed_at` ≤ `due_day`). **Late by N days**
  otherwise. Show "within one day" as its own band: 10 of 15 lates are one day, and a close is recorded when the
  sweep or the next Review sees it (Canvas closes on `submitted`/`graded`, `canvas.CLOSED_STATES`, at the next sweep).
- **Done, date unknown**: `done` with no `completed_at` (7 firm, all Notion era): counted as done, left out of the
  on-time rate's denominator, said so.
- **Dropped on purpose**: `dropped` by an owner batch or `voice` (a recording he made said drop it) or NULL (Notion
  era, actor unknown, label as such). Split **released before the date** (close before the due that counts) from
  **dropped after it passed**. `closed_by = 'merge'` is not a drop (excluded, §3.1). A drop by the planner (none yet) is
  an automation's and is shown apart.
- **Lapsed**: `status = lapsed` by the lifecycle (`closed_by = 'automation'`): the date passed, Review showed it at
  last call, he did not keep it. Import-classified lapses (`closed_by = 'import'`) are excluded from commitments by
  §3.3 anyway (none was a commitment). If a lapsed task is later dropped or done, the final state wins (one task
  today: lapsed by automation, then dropped at Review).
- **Open**: on track (due ahead) or overdue (`definitions.due_class` = `overdue`).
- **Reopened then closed again**: the final close and its date; the reopen is shown in the task's history, not
  counted as a miss. Today 1 such task.
- **Closed by an automation** (`canvas`, `planner`, `voice`, `mail-evidence`, `calendar`): counts as done (Canvas's
  submission is strong evidence), with the close day being "seen by" that day; keep the closer for a "who closed it"
  breakdown.
- **Faded**: only undated tasks fade (`lifecycle.fade_at` requires the backlog tier); it never occurs for a dated
  commitment. For **undated** commitments the outcomes are done / dropped / let go (faded or lapsed after the owner
  had been shown it) / open; P1's "fading stays out" fits the dated rate only. Today: done 14, dropped 9, faded 1,
  open 45.

### 3.5 P2: goals

- **Goal**: a task with at least one active `part_of` relation pointing to it (`dst`), not merged away. **Step**: the
  `src`. Membership over time comes from `relations.created_at` / `removed_at`. A step merged away follows its
  survivor. Chains (a goal that is itself a step) do not exist today; count every goal, and mark "top goals" (not a
  step of anything) for public use.
- **Long-term goal**: P2's rule makes every task with steps a goal; today that includes small deliverables of one or
  two steps. The schema already has the owner's own mark, `longterm = 1` (settable, undoable): recommend long-term goal
  = a goal with `longterm = 1`, or a long-term task he marked whether or not it has steps yet. Owner's call (§5).
- **Reached**: the goal's `status = done`, on its `completed_at`. A goal closed while steps are still open counts as
  reached with "N steps left open". A goal dropped is "set aside".
- **Progress over time**: steps closed done per period, against steps that belonged to the goal at that time.
- **Today**: 8 goals (1 long-term), 24 steps (5 done, 19 open), 2 goals reached, each with one or two steps. P13
  (highlights only for reached goals) would allow two highlights today.

### 3.6 P3: time spent (estimate)

- Rule: sum of `definitions.effort_minutes(cfg)[effort]` over tasks **done** in the period (by close day), excluding
  merged-away rows; sizes with no minutes (L, none) are counted separately as "N large tasks not in the estimate".
- The owner's config sets no `taxonomy.effort_minutes`, so the code's defaults apply (XS 15, S 60, M 240, L none).
- Today: **350 hours** over 168 sized done tasks (269 h imported, 78 h since history began), 13 done tasks unsized
  (L or none). M at 4 h makes 79 % of the total; the figure is mostly "number of M tasks × 4".
- Trust: effort is a model's guess made at creation (the recording model, Canvas's type table, the old sync), changed
  by the owner once. Label it "estimated from task sizes" everywhere (as P3 says); never call it time logged. Record
  the minutes table in the snapshot's config (a changed table changes every past figure).

### 3.7 P11's counted signals, checked

- **Started it himself**: `source ∈ {Manual, Chat}` (7) or a `created` change in a `ui`/`review`/`chat` batch whose
  task is not from a card of others' text; `Claude` (20, connector creates) as "via a Claude conversation", flagged.
  Note review-batch creates are mostly mail-triage and planner cards (`source` Mail, Planner): suggested, then accepted.
- **Outside deadline**: firm and `source ∈ {Canvas, Calendar}` (64).
- **Someone was waiting on it**: `counterpart` set (70; only 2 imported). A model's extraction.
- **Step toward a goal**: `part_of` src (24).
- **Size**: `effort`.

### 3.8 Sources (P4)

Map `Email` and `Mail` to one "mail"; `Claude` to "a Claude conversation"; `Planner` to "the planner". Plaud's
`created_at` is the recording's start, so "recorded on" is exact for those rows.

## 4. Traps a stats page must state or guard

1. **Small numbers.** Weekly closes ranged 1–32; 8 goals; 2 reached; 31 firm dates since history began. Show a rate
   only over at least ~10 items, else "3 of 4"; never a percentage on a split cell under the floor; on the public
   page, fold any project under the floor into "Other work".
2. **The import cliff (owner's day 2026-11-01).** On that day the import stamped `last_reviewed_at` (322 rows) and
   `completed_at` (166 re-classified rows), and the first Review sessions closed 70 old tasks over 2026-11-01/02. A
   Flow chart shows a spike that is cleanup, not work. Before it: no actors, no reopen or due history, 46 closes with
   no date. Mark the era on every chart and every figure whose rule needs history.
3. **Recorded-at is not done-at.** `completed_at` is when a close was recorded: next sweep for Canvas, next Review for
   most closes (median age at an owner close: 9 days), the next morning for the planner. Lateness and "busiest day"
   measure the recording habit as much as the work.
4. **Automation artefacts (do not read as the owner's):** `why_now` (planner, 241 rewrites), `score`/`priority` (frozen
   Notion values), `edited_at` (bumped by any batch), `calendar_event` (the old sync put every dated task on the
   calendar), `legacy_status`, `last_mention_at` on imported rows, the import's `last_reviewed_at` and
   `completed_at`, Canvas's same-day due rewrites, `effort` (a model's guess), `counterpart` (a model's extraction).
5. **Time zones.** `created_at` and batch instants are UTC (three spellings, two naive rows); `completed_at` and
   `last_reviewed_at` are owner's days; dues are dates, local times, or times with offsets (15 fall on another day once
   converted); evidence times are naive for mail (zone not checked), `Z` for Slack. The owner's zone crossed a DST
   change on 2026-11-01. Using the written date of a due instead of `due_day` flips 3 Canvas items from late to on
   time (the feature brief's 58 on time / 22 late versus 55 / 25 here). Weeks need a stated first day.
6. **Two labels for one source** (`Email`/`Mail`), and one project in the data that is not in the config (5 tasks).
7. **Undo leaves no `changes` row**; treat changes of undone batches as void.
8. **Creates outside a batch** (recordings, Canvas, planner) have no `created` row; their first due and hard are the
   row's own values or the first change's `old`.
9. **Concentration.** One project holds 37 % of the tasks and Plaud 75 % of the sources: "common task types" will be
   that project's meetings unless split.
10. **"Reviewed by him" (P12) must be true.** If tags are written by a model, the public line needs a measured share of
    tags he confirmed or edited; store a per-tag confirmation (or count tag changes by owner batches) so the line can
    say what is true.
11. **Survivorship in follow-through.** Any rule whose qualifying act can be the close itself inflates the rate (§3.1).

## 5. Questions only the owner can answer

1. Does a firm date heard in a recording count as his commitment when he never acted on it before it came due?
   (P1 as written: yes, 49 % on time; recommended: no, 68 %.)
2. On the public page, is a task recorded done within one day after its date "on time"? (68 % against 82 %.)
3. Does the public "all time" include the imported era (2026-09-04 to 2026-11-01), whose figures rest on the old
   sync's records and have no actors, or does public coverage start when history began?
4. Is a long-term goal any task with steps, or one he marks Long-term (the existing flag)? This decides what P13's
   highlights can be about.
5. Do tasks made through a Claude conversation (`connector`, source `Claude`) count as started by him, and its edits
   as his acts?

## 6. Not checked

- The zone of the naive evidence times (mail sweep, ICS) and the exact `today` older callers passed before 2026-11-19
  (`batches.apply` defaults to the machine's `date.today()`; the machine's zone appeared to be the owner's, not proven).
- Which writer sets `verdict = 'staged'` on `mail_new` rows, and whether `review_queue.count` differs from
  `undecided_count` enough to snapshot both (cheap, so the proposal keeps both).
- Undo entries skipped "changed since" (whether any void change still stands): one undone batch only.
- Whether the old sync's Notion "Completed" dates were set by the owner or the sync.
- The calendar-source tasks (8, all imported) were treated as outside deadlines; they may be meetings rather than
  deliverables.
