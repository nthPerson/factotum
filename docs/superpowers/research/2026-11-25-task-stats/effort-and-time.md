# Effort and time: what Factotum can measure, and what it must ask

Research for `docs/superpowers/specs/2026-11-25-task-stats-design.md` §4.5 and open question 6, after the owner rejected
counting a large (L) task as two working days: "Some large tasks take a few days, and others might take a few weeks. I
think we'll need a more sophisticated measure for how much effort and time a task takes than an arbitrary number."

Measured on the live database (read-only) on 2026-11-26: 500 tasks, 152 batches, 1,173 change rows. History of what
happened to a task begins 2026-11-02 (the first batch, 00:01 UTC); the 394 tasks imported from the earlier list carry
their final state only. "Lived" below means the 106 tasks made since history began; "imported" the rest. Counts and
shapes only: no task text, no name, no project. Builds on `data-and-definitions.md` and `analysis-ideas.md`, which it
does not repeat.

## 1. Recommendation in short

1. **Keep three measures apart and never add them up:** *effort* (his own hands-on time), *elapsed* (calendar days
   from when he was asked to when the close was recorded) and *active span* (first sign of work to the close). Today
   Factotum has a weak prior for the first, a fair measure of the second, and almost nothing for the third.
2. **Effort becomes his own answer, calibrated, shown as a range.** One optional row of six chips ("under 30 minutes",
   "about an hour", "a few hours", "about a day", "a few days", "a week or more") offered beside the close of some
   tasks he closes by hand, never twice for one task, and a "How long did these take?" list on the Stats tab to answer
   at leisure. The size the capture model gave stays the prior; his answers turn each size, then size by type, into
   a range with the number of answers behind it.
3. **No number for L until he has answered for L.** The evidence (§3.6) says L is at least five different things, with
   hands-on time from an hour or two to weeks. Until five L answers exist, every hour figure counts L beside itself
   ("plus 13 large tasks, a few days to several weeks each, not in the hours"), and shares of effort are said to be
   over sized tasks below L. A one-sitting backfill of the 13 finished L tasks (and the recent M ones), marked
   "answered later", would calibrate L within a day of the release.
4. **A task with steps counts through its steps**, never its own size as well (3 of the 8 goals are sized L and have
   L steps of their own).
5. **Record from the first release what cannot be had later:** the time answers and start marks (memory fades), and
   each recording's length (Plaud reports it to `sync_file.recording`, which drops it today; recordings can vanish
   from Plaud).
6. **Elapsed time is measured, not asked**, from the "learned on" day of spec §4.1 to the close day, as a survival
   curve (spec A3), with the Review lag said out loud.
7. **Public page: shares of effort only, and only once calibrated**; no absolute hours, no elapsed days. Private tab
   and resume export: ranges with "estimated from your answers on N tasks".

## 2. What the size is today

- **Who sets it.** `effort` is a model's or a table's guess at creation for almost every task:
  - recordings (377 of 500 tasks, `source = 'Plaud'`): the sync-file model, told "effort (XS ≤ 15 min, S ≤ 1 h, M half a
    day, L multi-day)" (`prompts/sync-file.md` line 35);
  - Canvas (60): `sources.canvas.effort_by_type` (`Quiz: S, Discussion: S, Assignment: M, Project: L`,
    `canvas.normalize`, default M);
  - a task added by hand: his `~effort` (`commands.parse_add`) or, with only a name, the filing run's proposal as
    evidence (`filing.py`, `prompts/filing.md`: "L: several days");
  - mail triage, Chat and connector creates: their model.
- **Corrections.** One `effort` change in all history: a Review edit from L to M. Sizes are not his estimates.
- **Distribution by source** (all statuses): recordings XS 67, S 147, M 119, L 44; Canvas S 31, M 25, L 4; old mail
  sync XS 11, S 8, M 2; connector (Claude) XS 3, S 11, M 5, L 1; Calendar S 4, M 4; Chat 5, Mail 6, Manual 2 (one L).
- **What the fixed table does.** Finished: XS 34, S 66, M 69, L 13 (no finished task is unsized). At XS 15, S 60,
  M 240 minutes the total is 21,030 minutes (350 hours), 79 % of it from M; L adds nothing (`definitions.effort_minutes`,
  L null by design so a minutes ask never offers it).
- **The prompt's words and the table agree** for XS, S and M (half a day = 240). For L the prompt says "multi-day" and
  filing says "several days": an open-ended class, which is why no single number fits it.

## 3. Measurements, signal by signal

### 3.1 Created to recorded close (elapsed), finished tasks

Day of `created_at` in the owner's zone to `completed_at`'s day. 38 finished tasks have no close day (all from the
earlier list) and are left out.

| Era | Group | n | median days | quartiles | max |
|---|---|---|---|---|---|
| imported | all | 104 | 10 | 2 to 25 | 80 |
| imported | XS / S / M / L | 18 / 42 / 40 / 4 | 10 / 3 / 15 / 20 | 3–15 / 0–17 / 7–45 / 6–38 | 44 / 80 / 80 / 40 |
| imported | firm date / soft date / undated | 66 / 8 / 30 | 7 / 9 / 15 | 0–26 / 2–20 / 11–33 | |
| imported | Canvas / recordings / old mail | 46 / 44 / 13 | 7 / 14 / 11 | 0–46 / 5–20 / 2–24 | |
| lived | all | 40 | 4 | 0 to 7 | 14 |
| lived | XS / S / M / L | 11 / 11 / 15 / 3 | 3 / 4 / 4 / 6, 6, 10 | 1–6 / 1–7 / 0–7 | 7 / 12 / 14 |
| lived | firm / soft / undated | 14 / 17 / 9 | 6 / 3 / 1 | | |

What it shows:

- **Elapsed does not separate the sizes.** In the lived era XS, S and M all finish in a median of 3 to 4 days; in the
  imported era XS (10) takes longer than S (3). Elapsed is set by when the date falls and when the close is recorded,
  not by how much work there was. **It cannot stand in for effort.**
- **The lived era is right-censored**: 25 days of history cap every value at about 25. Its medians are short because
  long tasks have not finished yet (12 open L tasks have a median age of 28 days, quartiles 10 to 44).
- **The start is when he was asked, not when he began.** For 377 of 500 tasks `created_at` is the recording's start
  (`sync_file.apply_result`, `at = rec.start_utc`); the task was written a median 3.3 hours later (quartiles 1.2 to 45
  hours, 66 lived tasks, from the `plaud_note` link's `created_at`). For Canvas it is when the sweep first saw the
  item. That is the right start for "turnaround from being asked", the wrong one for "time worked".
- **The close day is often a Review sitting, not the day the work ended.** Of the 91 recorded `done` closes, 61 were
  made in Review, on only 11 days (median 3, up to 15 closes in one sitting); 15 by a tap elsewhere (`ui`), 10 by the
  Canvas sweep, 3 by a recording, 2 by others. The spec's "within a day" band exists for this reason.

### 3.2 The owner's own touches

Owner batch sources: `ui`, `review`, `chat`, `connector`, `command`, `ntfy`, `said`. Undone batches excluded.

- Of the 90 finished tasks with a `done` change in history, **29 have an owner touch before the close** other than the
  close itself. From the first such touch to the close: median 6.0 days (quartiles 3.1 to 10.1; M 7.5 over 12, S 4.3
  over 12, XS 3 tasks, L 2).
- **Those touches are mostly triage, not work.** The owner's pre-close field writes: `last_reviewed_at` (Review's
  Keep) 119, `link` 60, `reminder` 32, `created` 28, `snoozed_until` 21, `context` 20, `due` 11, `top_rank` 11,
  `longterm` 7, `thread` 6, others under 6. Of about 30 finished tasks with any owner touch, only 13 have one beyond
  triage (a note, a Top pin, a date, long-term, the one re-size). "First owner touch" is therefore mostly "first time
  Review showed it", a lower bound for nothing.
- **Days on which he touched a task**: median 1 for every size (M max 4, L max 3). Batches per task (any source,
  planner rewrites included) median 1 to 3. Too few to draw an active span from.

### 3.3 Mentions, reminders, snoozes, date moves

- **Mentions** (`mentions` table, since 2026-11-02): 99 rows on 83 tasks; 69 tasks once, 12 twice, 2 three times. For
  the 14 mentioned two or more times, first to last mention spans a median 3.9 days (quartiles 1.0 to 7.4, max 14).
  A later mention is a recording in which he talked about the task: a real sign the task was live then, at day
  precision, but on 14 tasks. The `tasks.mentions` counter carries earlier-list counts with no dates (85 tasks above 1,
  11 of them L).
- **Reminders**: 49 on 25 tasks (set by Review 21, connector 14, a tap 7, a notification 4, a recording 3). From the
  first reminder's day to the close, for the 10 finished ones: median 3.5 days. A reminder is a plan, not work.
- **Snoozes**: 21 `snoozed_until` changes on 16 tasks; only 2 finished tasks were ever snoozed.
- **Date moves**: 20 `due` changes, 18 moving the day, on 13 tasks (Canvas 6, Review 5, a tap 4, a recording 2,
  connector 1). Too few for anything about effort.

### 3.4 Links that could carry a duration

| Link | Tasks | Duration available? |
|---|---|---|
| `plaud_note` (a recording) | 386 tasks, 128 distinct recordings (25 recordings with one task, 26 with six or more) | `plaud file <id>` reports `duration` (`plaud.details`); `sync_file.recording` reads `start_at` / `created_at` from the same dict and drops `duration`. Not stored anywhere. Its format was not checked. It is the length of the **meeting** where the task was named, not time spent on the task, except for tasks that are the meeting. |
| `calendar` (a task from an event) | 7 tasks (source Calendar: 8; 1 done, 6 dropped, 1 open) | Events have `start` and `end` (`gcal.fetch_events`), read live, not stored. For a meeting task the event length is the hands-on time. Too few to matter. |
| `tasks.calendar_event` | 56 | An artefact of the old sync, which made an event for every dated task (CLAUDE.md). Its length says nothing. |
| `mail_thread` | 10 tasks | Message times bound when a mail task was live; no work time. |
| `note_page` | 75 | Notion note pages; no time. |

### 3.5 Goals

8 goals (targets of an active `part_of`), 24 steps. Steps per goal: 8, 5, 3, 2, 2, 2, 1, 1. Two goals reached. Spans
(first step created to last step closed): about 9 weeks for the largest (one step done of 8), 8 days, 7 days, 1 day;
several goals were recorded after their first step (a goal created 6 weeks after its first step; another 3 weeks
before it). **Goals have their own size too**: 3 goals are sized L, 5 M, and one L goal has 3 L steps. Summing
`effort` over all finished tasks would count that work twice. Too few goals to calibrate anything; their spans are a
fair private "arc" once there are more.

### 3.6 The 50 L tasks

- **Status**: faded 16, done 13, open 12, dropped 8, lapsed 1. Half (25) ended without being done; for all sizes
  together the share is lower. 40 imported, 10 lived.
- **Source**: recordings 44, Canvas 4 (its `Project` type), one connector, one by hand. 9 projects, one of them 21 L
  tasks (Project A). Area: Work 29, Academics 12, Research 7, Personal 2.
- **Dates**: 19 dated, 12 firm. One flagged long-term. 3 are goals, 5 are steps.
- **Elapsed for the done ones**: 6 of 13 have no close day (earlier list); the other 7: median 7 days (quartiles 6 to
  34, max 40). Open L: median age 28 days.
- **Mentions**: 39 once, 10 twice, 1 three times.
- **What kind of thing is an L?** Read by hand (the names were read only to sort them; none is quoted):

  | Kind | Count | Hands-on time it implies |
  |---|---|---|
  | A software feature or change in an existing product | 17 | a day to a few days |
  | A deliverable with a date or a recipient (course project, report, paper, a work package) | 12 | a few days to two or three weeks, often spread over weeks |
  | Exploration, prototype, design or a plan | 11 | open-ended: hours to weeks |
  | A whole project or outcome (really a goal: "finish building…", "hit the benchmark…") | 6 | weeks |
  | An errand with a long wait (engage a professional, install hardware, move to production) | 3 | an hour or two of hands-on over weeks elapsed |
  | An event (an exam) | 1 | a few hours on the day, preparation elsewhere |

- **The same deliverable appears as several L tasks.** At least two course deliverables are each an L task from a
  recording and one or two L tasks from Canvas (5 tasks for 2 pieces of work). Merges (`same_as`, 6 rows) catch some
  twins; these were not merged.
- **Many L tasks are a meeting's ideas, not commitments.** 16 faded: most were feature ideas from a run of recordings in
  one week of September that nobody took on.

**Conclusion: L is not one size.** It holds an hour-long errand with a three-week wait and a three-week project. A
single number for it (960 minutes or any other) would be right for almost none of them, and the error would land on
exactly the work an employer reads for.

### 3.7 Hand-offs, voice sessions, chat threads, the session index

- **Hand-offs**: 0 rows. When used, a hand-off gives a Claude Code run's start, end and cost per task
  (`handoffs.sent_at`, `last_event_at`, `cost_usd`; one `runs` row and one `handoff_finished` evidence row at the end,
  `handoff.end`). The `handoffs` table is deleted by code (`data-and-definitions.md` §1.3); `runs` and `evidence` are
  never pruned. It measures Claude's run time, not his.
- **Voice sessions**: 3 (one in Assist mode); cards 0. Nothing to use.
- **Chat threads with a task**: 13 (all Review card conversations). They show he discussed a task, not that he worked on it.
- **The owner's Claude Code session index** (his own read-only source, `assistant.sources`, `factotum/sources.py`):
  its listing gives, per session, start and end, a project key (a repository), a machine, and counts of prompts,
  replies and tool calls. Checked on three recent sessions (field names only): their start-to-end spans were about 1, 7
  and 21 days, because a session stays open across days. **A session's span is not work time.** Active minutes would
  need per-message times (sum of gaps under, say, 15 minutes); whether `read_session` returns those was not checked.
  It is per repository, not per task, and covers only Claude-assisted coding. Using it from the stats is a new path
  out of the machine: today `sources.call` serves only an Assist-mode session with a Claude turn open, and writes an
  `egress` row per call.
- **The outcome question**: 2 answers in 500 tasks. It is shown only when the closed task frees an open task or is a
  step of an open goal (`hangsOn` in `app.js`, `reminders.hanging_on`), and then only behind a "Say how it went"
  button in the Apply toast, or the line after a reminder's Done. Its sparseness says little about whether a
  different question, offered more often, would be answered.

## 4. Three measures, kept apart

| Measure | Definition | Good for | How it misleads |
|---|---|---|---|
| **Effort** | His own hands-on time on the task. | Where his time went (shares by project, type, skill); the resume's scale of work; his own estimating. | Only he knows it. A prior from sizes is a model's reading of a sentence in a meeting. A task done with others or by Claude Code is not his time. Two twin tasks count twice. |
| **Elapsed** | Calendar days from the day he learned of the task (spec §4.1 "Learned on": the recording's day, Canvas's first sight, the creation) to the day the close was recorded. | Turnaround, follow-through beside on-time (spec A3, a survival curve with open tasks censored); how long work waits. | Waiting, scheduling and the date's position dominate it; it says nothing about effort (§3.1). The close day lags the real finish by a Review sitting. Right-censored in a short history. |
| **Active span** | First sign of work (a start mark; else a later mention, a note he added, a step closed) to the close. | Long work: a goal's arc, a deliverable's real working window; "worked on across 3 weeks". | Today there is no start signal for most tasks (§3.2, §3.3): built from proxies it is a lower bound and says so. |

Rules for every surface: never add elapsed or span into hours; never call any of them "logged" or "worked"; effort
is always "estimated", with the number of answers behind it.

## 5. What can be had today with no new collection

- **Elapsed**: yes, for every finished task with a close day, from day one; good as days (with the Review lag), poor as
  hours. The spec's Time to close panel (A3) already is this measure; it should be named "days from asked to finished"
  and never sit next to hours.
- **Effort**: the size prior only. Honest as *shares* within XS, S and M ("the same guess on both sides"); not honest
  as hours; nothing for L. The spec's §4.5 rule stays for XS, S and M with its label.
- **Active span**: only for goals (first step to last step), for the 14 tasks mentioned twice or more (first to last
  mention), and for tasks with a note he added (6). Private, as "at least from".
- **Not usable**: batches per task, touch days, reminders, snoozes, date moves (too few, and triage). The
  recording's and the event's durations (not stored; meetings, not work).

## 6. New collection, cheapest first

Each item says what he would see, how often, and how it is kept from nagging.

### 6.1 Passive, free, no question (first release)

- **Keep a recording's length.** `sync_file.recording` already receives Plaud's `duration`; keep it beside the
  recording (a column of a small additive table or the `plaud_note` link's row). Gives a measured figure, "hours in
  recorded meetings per project", which is real time (meetings he attended), private and resume. Nothing shown to him
  until the panel exists.
- **Keep the close's instant beside its day**: already kept (the batch's `created_at`); nothing to add.
- **Hand-off runs**: already kept in `runs` and `evidence`; a private line "Claude Code ran N hours on your tasks"
  needs no new table.

### 6.2 The time answer at a close (one tap, optional)

**What he sees.** After an Apply or a tap that finished a task he closed by hand, a second line in the toast,
separate from the outcome question and never replacing it:

```
About how much of your own time did Task-412 take?
[under 30 min] [about an hour] [a few hours] [about a day] [a few days] [a week or more]   Skip
```

- One tap saves it and the toast shows "Saved · Undo". Skip, Escape, or letting the toast go records nothing and the
  task is never asked again at a close.
- The question says "your own time", because elapsed is measured anyway and the errands among L tasks (§3.6) take
  weeks elapsed and an hour of work.

**When it is offered, so it never nags.**

- Only for a `done` he made (a tap, Review, Chat's or a connector's applied close; never Canvas, a recording, the
  planner, the calendar, a merge, a drop).
- Every L and M close; one in four XS and S closes (a deterministic draw on the task id, so a retry never changes it);
  never for a task already answered or already offered at a close.
- At most one task per Apply (the largest size, then the oldest), and at most 3 offers a day
  (`stats.time.ask_per_day`). A Review sitting that closes 15 tasks shows one line, not fifteen.
- Never while the outcome question is open: the outcome question keeps the toast first (the existing `asking` /
  `toast.held` order in `app.js`); the time line comes in the next toast. **What the outcome question does today is
  unchanged**: same trigger (`hangsOn`), same button, same batch, same ripple.
- Never on the Review card itself: Review's pass, options, golden file and spoken sentences stay as recorded (the
  toast is page-side, after `trayApply`).

**Later, by voice (not the first release).** In Assist mode, after a spoken "done" on an L or M task is applied, one
question "About how long did it take? You can say skip." with the six buckets as fixed words in the matcher's tables.
Review aloud is not touched (`turns.py` is never edited; Review mode's answers are the said recording's). Each bucket
phrase needs a guide entry (`aloud/guide.py`).

### 6.3 "How long did these take?" on the Stats tab

A short list of finished tasks not yet answered, newest first: the last 30 days' L and M tasks by default, the six
chips on each row, a "Not sure" that removes the row. No badge, no count on the icon, no notification. This is also
where the **one-time backfill** lives: the 13 finished L tasks and recent M tasks, answered from memory, marked
`answered later`, so the calibration need not wait months for L (13 finished L in about three months).

### 6.4 A start mark (optional, cheap)

"Working on it" on an opened task (and "I'm starting on Task-N" in Assist mode later): records the instant, nothing
else. It gives an active span where none exists; tasks without one keep "at least from" proxies. Shown on the task's
History. No reminder, no timer, no "you forgot to stop": a start mark is never a running clock.

### 6.5 Not proposed

- A running timer: it is time tracking, an anti-goal of the spec (§2), and would nag.
- Asking at creation: the size is the creation-time guess already; a second guess adds nothing.
- Asking why a task was dropped in the same line: a separate decision (spec E8).
- Reading his Claude Code session index for the stats: possible as a private "assisted coding time per project" line,
  but it is a new path out of the machine (§3.7); his call (question 4 below).

## 7. A calibrated estimate

### 7.1 The buckets as intervals

A bucket is an interval, never a point. With `d` the minutes in his working day (file-only `stats.time.day_minutes`,
default 360, to be asked):

| Bucket | Interval (minutes) | Middle used in sums |
|---|---|---|
| under 30 min | 5 to 30 | 12 |
| about an hour | 30 to 120 | 60 |
| a few hours | 120 to 0.75 d (270) | 180 |
| about a day | 0.75 d to 1.5 d (270 to 540) | 380 |
| a few days | 1.5 d to 5 d (540 to 1,800) | 990 |
| a week or more | 5 d to 15 d (1,800 to 5,400), the top open | 3,000, and "or more" said |

Middles are geometric (`sqrt(lo × hi)`). "A week or more" is right-censored: a total that holds one says "at least".

### 7.2 From answers to an estimate per size

- **Cells.** size; then size × type (once spec §6's types exist); then size × project. Each cell keeps its answers'
  log-middles.
- **Pooling at small n.** A cell's estimate is shrunk toward its parent (size × type → size → the prior) with weight
  `k = 3` pseudo-answers: `(n·mean_cell + k·mean_parent) / (n + k)` in log minutes. The prior for XS, S and M is
  today's table (15, 60, 240); for L it has no centre: L uses its own answers only.
- **When a figure is shown.**

  | Audience | Shown when |
  |---|---|
  | Private, per size | at least 5 answers for that size |
  | Private, per size × type or project | at least 5 answers in that cell (else the size's figure) |
  | Resume | at least 10 answers per size used, 30 in all |
  | Public | never absolute; shares only, once every size in the share is shown privately |

- **Presented as a range.** Per size: the interquartile range of its answers in buckets' words ("M tasks: a few hours
  to about a day, from 14 of your answers"). For a total: the sum of the lower quartiles to the sum of the upper ones,
  rounded as spec §16 rounds hours, with "estimated from your answers on N tasks"; answered tasks contribute their own
  interval, unanswered ones their cell's.
- **Answered tasks win.** A task he answered counts its own bucket, never its size's estimate, on every surface.

### 7.3 Effort counting rules (beside the estimate)

- A task with active `part_of` steps counts only its own answer, if any; its size is never added (its steps carry the
  work).
- A task merged away (`same_as`) counts nothing (spec already). Twins left unmerged (§3.6) are a known overcount; the
  method line says sizes may count one piece of work twice.
- Sizes changed by him win (the row's value), as now.

## 8. What replaces the null for L

- **Until 5 L answers exist** (private and resume): hours are computed over XS, S and M, and every hour figure says
  beside it "plus 13 large tasks, from a few days to several weeks each, not counted in the hours". Shares of effort
  are labelled "among tasks sized below large", with the count of large tasks per project beside each bar. No number
  is invented for L.
- **Once 5 L answers exist**: L uses its own answers (no prior), by type when a type cell has 5; its range is said
  ("large tasks: a few days to a week or more, from 7 of your answers").
- **Evidence for not picking a number:** L holds six kinds of work (§3.6) whose hands-on time runs from about an hour
  to weeks; half the L tasks were never done; at least five L tasks are two deliverables counted twice; three L tasks
  are goals whose steps are sized too. Any fixed value is wrong for most of them and puts its error on the largest work.
- **The size scale itself stays** (XS, S, M, L): `definitions.effort_minutes`, the views' "I've got ten minutes" and
  the capture prompt keep their meaning. A fifth size (weeks) was considered and left: it would change the capture
  prompt, filing, the matcher's words and Review, and the answers give the same information without it. If his L
  answers split clearly in two (a few days against a week or more), that is the moment to raise it.

## 9. What each audience may claim about time

| Claim | Private tab | Resume export | Public page |
|---|---|---|---|
| Effort as a range of hours, with N answers | yes | yes, once its floors are met, "estimated" | no |
| Effort as shares by project, type, skill | yes | yes | yes, once calibrated (§7.2); method line says "estimated from task sizes, checked against N of your own answers" |
| Large tasks as a count with "a few days to several weeks each" | yes | yes | yes (a count, no hours) |
| Elapsed (days from asked to finished, quartiles) | yes | for deliverables with a date only | no: the Review lag and coursework make it read as speed |
| Active span ("worked on across N weeks") | yes, "at least" | for reached goals only | no |
| Recorded meeting hours | yes | yes, as "about N hours of recorded meetings" | no |
| Claude Code run time on his tasks | yes | no | no |
| "Hours worked", "logged", "time spent" | never | never | never |

## 10. A private panel on his own estimating

"Your estimates", on the Stats tab, only once each line has its answers; never a score, a streak or a grade.

- "Your S tasks took a median of about an hour (9 answers). The capture model's S means up to an hour."
- "Large tasks: 4 of 7 took a few days, 3 a week or more."
- "Building tasks ran one bucket over their size 5 times in 8." (by type, once tags exist)
- "Your longest answered task: a week or more, finished on 12 November, 26 days after you first heard of it."
- "Of the time you answered for this month, 40 % went to Project A."
- One line on what the answers do: "Your answers set these ranges; nothing else changes."

## 11. Schema, config and conventions

- **A time answer is not task state.** It must not be a `SETTABLE` field: a `set` of `outcome` queues ripples
  (`batches.py`, the `outcome` branch at line 281), a set field is mirrored to Notion and would read as an edit. It is
  a record beside the task, written **through a batch op so it is undoable** (the owner's rule that anything he does to
  a task goes through a batch), the way `follow_thread` writes a `links` row and its undo deletes it.
- **New additive table**, no migration step, `PRAGMA user_version` stays 3 (as the cards, lookups, egress, handoffs and
  passkeys tables did):

  ```
  task_time (id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL, kind TEXT NOT NULL,   -- 'took' | 'start'
             bucket TEXT, lo_min INTEGER, hi_min INTEGER,                              -- 'took' only; bounds as of the answer
             at TEXT NOT NULL, how TEXT NOT NULL,                                      -- 'close' | 'later' | 'voice' | 'page'
             batch_id INTEGER NOT NULL, removed_batch_id INTEGER)                      -- soft-removed by undo, never DELETE
  ```

  The bounds are stored with the answer, so a later change of `day_minutes` or the buckets does not rewrite what he
  said. One live `took` row per task (a second answer replaces the first in the same batch, undo restores it).
- **New batch ops** `time_answer` (fields `bucket`, `how`) and `start_mark`, in `batches.OPS`, with undo; not in
  `CREATABLE`; refused from a connector unless added on purpose (`mcp_server._validate_changes` needs a line). Each
  writes a `changes` pseudo-field row (`time`) so History and the Log say it in words.
- **Recording length**: a column `duration_s` on a small additive `recordings (ref PRIMARY KEY, start_utc, duration_s,
  seen_at)` table written by `sync_file`, or the `plaud_note` link's `label`. The format of Plaud's `duration` must be
  checked against one live answer (keys only) before trusting it.
- **Config.**
  - Settings key `stats.time.ask` (on when absent: free, sends nothing, like `review.recommend`; not in
    `PAID_SWITCHES` or `ON_WHEN_NEW`), with `SETTINGS_KEYS`, `DEFAULTS`, a control in `renderSettings`, and lines in
    the example, the starter and the fixture.
  - File-only, in the three YAML files with the same literal in code: `stats.time.buckets` (labels and bounds in
    working days or minutes), `stats.time.day_minutes` (360), `stats.time.ask_sizes` ([L, M]), `stats.time.sample_small`
    (0.25), `stats.time.ask_per_day` (3), `stats.time.min_answers` ({private: 5, resume: 10, resume_total: 30}),
    `stats.time.pool_k` (3).
  - `stats.effort_minutes` (spec §18) loses its `{L: 960}` default: it stays as an override for XS, S and M only, or
    goes. `taxonomy.effort_minutes` is untouched.
- **Snapshot** (spec §7): add to `stats_days.config_json` the time keys; add to `stats_day_counts` "answered", "large
  open" so a later reader knows how calibrated the estimate was that day.
- **Definitions** (`definitions.py`, spec P15): `elapsed_days(task, cfg)`, `took(task)`, `estimate(cell, answers,
  cfg)` live beside `effort_minutes`, one version bump of `STATS_VERSION`.
- **Page**: the chips line is a new toast state, so it needs no text box (no `draft` / `isDraftBox` entry); it must
  sit outside the voice controller and be held to the toast's existing order with the outcome question. The Stats
  tab's list draws names through `esc`.

## 12. What to start recording in the first release

1. **Time answers and start marks**: they exist only if asked while he remembers; nothing rebuilds them. Even if the
   Stats tab ships later, the question (§6.2) and the table can ship first.
2. **The recordings' lengths**: Plaud returns them at sync and drops them; a recording can vanish from Plaud (CLAUDE.md,
   the five-hour gap of 2026-11-18).
3. **The nightly snapshot's L count and calibration state** (§11), so "how many tasks the hours left out" on a past day
   can be said.

Rebuildable, so not urgent: the size at creation (the first `effort` change's `old`, else the row), close instants
(batches), hand-off runs (`runs`, `evidence`), calendar event times (in Google while the event exists).

## 13. Not checked

- The format of Plaud's `duration` field.
- Whether the session index's `read_session` gives per-message times.
- Whether he would answer a time question: the outcome question's 2 answers in 500 come from a question shown rarely and
  behind a button; they do not predict a one-tap line shown at most three times a day.
- The type split of the estimate depends on spec §6's tags, not built.
- The kind counts in §3.6 are one reader's judgment from names, not a tagged count.
