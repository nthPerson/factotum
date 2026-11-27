# Task stats: the analyses (research for the design spec)

Date: 2026-11-25.

Scope: what Factotum's record can say about the owner's work, for the private Stats tab, the resume export and the public (spectator) bundle. Also which numbers mislead, and what to start recording now.

Inputs: factotum/db.py (SCHEMA, MIGRATIONS), SPEC.md §4 and §5, factotum/batches.py, factotum/importers/notion_tasks.py, factotum/canvas.py, factotum/reminders.py, prompts/sync-file.md, config/factotum.example.yaml, read-only counts on the live database (2026-11-25, mode=ro), and generic web searches on prior art (sources at the end).

Nothing here names a task, a person, an address or a real project. Projects are "Project A" and so on, and project sizes are given as counts only.

---

## 0. Read this first: eight findings that change what gets built

1. There are two eras, and the first has no history. Everything before 2026-11-02 came from the one-time Notion import, which kept each task's final state only (no batches, no changes).
   - Any analysis of what happened to a task along the way exists only from 2026-11-02, about three weeks of data today. That covers who touched it, when a date moved, and when it was first accepted.
   - Every panel must say which era it reads.
   - On the public page, the "all time" history panels should start at 2026-11-02, or say why they cannot.

2. tasks.last_reviewed_at is not evidence that he kept a task.
   - The importer stamps it with the import day on every imported open row (importers/notion_tasks.py line 245: t["last_reviewed_at"] = today.isoformat()).
   - 322 of the 409 non-null values are 2026-11-01.
   - P1's "kept at Review" must be read from changes rows with field = 'last_reviewed_at' in a review batch (91 tasks so far), never from the column.

3. Defining a commitment by "he touched it" is circular unless the close itself is excluded.
   - Of the 201 tasks an owner batch (ui, review, chat, connector) ever touched, 94 were touched only by the close (status, completed_at, closed_by).
   - If pressing Done counts as taking a task on, every done task becomes a commitment and every untouched faded one does not. Follow-through then looks near-perfect by construction (survivorship).
   - The rule must be an owner act other than the closing act, made before the close and, for a dated task, before the due date.

4. Firm dates from recordings are the model's judgement, and they behave very differently from outside deadlines. Of the 145 firm (hard = 1) tasks:

   | Who set the date | Tasks | Done on time | Done late | Dropped | Lapsed | Open |
   |---|---|---|---|---|---|---|
   | Canvas | 59 | 44 | 7 | 1 | 0 | 7 |
   | Recordings | 57 | 16 | 23 | 15 | 12 | 6 |

   - prompts/sync-file.md asks the model to set hard for "submissions, registrations, cutoffs, promised …".
   - A follow-through rate that mixes the two measures the extraction prompt as much as the owner.
   - Split every follow-through number by who set the date:
     - an outside system (Canvas, a calendar, a deadline stated in mail);
     - the owner;
     - a recording, counted only once he confirmed it.

5. completed_at is a date: the day the task was marked done, on the machine's clock.
   - All 383 values are 10 characters. batches.apply writes today.isoformat() with today = today or date.today(), so the machine's day unless a caller passes one.
   - A task done on Friday and closed at Monday's Review counts as three days later than it was.
   - Canvas closes come from a sweep (1.25 sweeps a day measured). A Canvas task submitted at 11:50 pm and seen by the next sweep is one day "late". 8 of the 22 done-late firm tasks are exactly one day late.
   - Rhythm by hour can only come from batches.created_at (UTC, from 2026-11-02). That is the hour he told Factotum, not the hour he worked.

6. The 166 faded and lapsed tasks are the import's verdict, not lived fading.
   - All have closed_by = 'import' and completed_at = 2026-11-01.
   - The live lifecycle has lapsed one task and faded none so far (expire has run once, on 2026-11-19).
   - Week 2026-W43 therefore holds 199 closes, an artefact. Flow charts must either drop import closes from the weekly series or draw them as a labelled one-off.

7. Effort sizes are someone else's estimates, and the largest size counts as zero minutes.
   - Sizes come from the recording prompt ("XS ≤ 15 min, S ≤ 1 h, M half a day, L multi-day") or from Canvas's per-type map (sources.canvas.effort_by_type). The owner has changed an effort once.
   - effort_minutes has L = null, so the 13 done L tasks, the biggest work, add nothing to P3's "time spent". The 169 done XS, S and M tasks add up to about 350 estimated hours; the L ones are invisible.
   - P3 needs a stats-only value for L, an effort-points scale, or L reported beside the hours as "plus 13 multi-day tasks".

8. P13 (highlights only for reached goals) would launch an empty public page.
   - There are 8 goals (tasks other tasks are part_of) with 24 steps, and 2 goals are done.
   - Allow highlights also on a finished L task or a project milestone in a detail project. Claude still drafts each one and he approves it (D1 still holds).

---

## 1. What the record carries (inventory)

Counts are from the live database on 2026-11-25. "Since" says from when the data can be trusted for stats.

- **tasks.created_at.** When a task came to be. For a recording task it is the recording's time.
  - Since: 2026-09-04.
  - Caveat: import rows keep Notion's creation time; values come in three formats (19, 24 and 25 characters).
- **tasks.completed_at, closed_by, status.** How and when a task ended.
  - Since: the import has final states only; live data from 2026-11-02.
  - Caveat: a date only, the day marked. closed_by is NULL on 119 imported closes and "import" on 166.
- **tasks.project, area.** Where a task belongs.
  - Since: all rows.
  - Caveat: 14 projects with sizes 183, 89, 53, 33, 33, 32, 17, 11, 11, 9, 8, 7, 6 and 5. One project holds 37 % of all tasks. A project renamed in config leaves old rows under the old name.
- **tasks.effort.** XS, S, M or L.
  - Since: every row but one.
  - Caveat: a model's or a config map's estimate (finding 7).
- **tasks.due, hard, due_is_datetime.** A date and whether it is firm.
  - Since: 226 tasks are dated, 145 firmly, 81 with a time.
  - Caveat: who set hard matters (finding 4).
- **tasks.source, source_key, account.** Where a task came from.
  - Since: all rows.
  - Counts: Plaud 374, Canvas 60, Email 21, Claude 20, Calendar 8, Mail 6, Chat 5, Manual 2, Planner 1.
- **tasks.counterpart, waiting_on, waiting_since.** Who expects the task, and whom he waits on.
  - Counts: 70 tasks have a counterpart (27 distinct people); 4 have waiting_on.
  - Caveat: the names are other people's text, so private only. waiting_since is empty on every row.
- **tasks.context, why_now, name.** Free text.
  - Never public by itself (D1). Input to tagging.
- **tasks.mentions, last_mention_at, and the mentions table.** How often a topic came back.
  - Since: the counter covers all rows; mention rows exist from 2026-11-02 (96 of them).
  - Caveat: the counter is append-only. 85 tasks have two or more mentions.
- **tasks.top_rank, longterm, manual_priority.** What he said matters.
  - Current value only, so history lives in changes.
  - 7 tasks were ever pinned and 6 are long-term.
- **tasks.score, priority.** Factotum's ranking.
  - Current value only, overwritten daily, so there is no history of what was urgent when.
- **tasks.snoozed_until, last_offered_at.** Set for Later; last shown on Review.
  - Current value only. There have been 21 snoozed_until changes on 16 tasks.
- **tasks.outcome.** How a closed task ended.
  - 2 rows: too sparse to analyse, worth asking for (§6).
- **links.** Recordings (126 distinct), mail threads, calendar events, Notion pages.
  - All rows. A recording produced between 1 and 14 tasks, median 3.
- **relations.** part_of 24, same_as 6, waits_on 2.
  - Since 2026-11-10. Goals are barely recorded yet; he intends to record them.
- **batches and changes.** Every applied change, with its source, cause and old and new values.
  - Since 2026-11-02. 1,155 change rows: review 579, planner 275, ui 150, connector 54, plaud 46, canvas 41.
- **reminders.** Set, fired, snoozed, done.
  - Since the first reminder.
  - Caveat: status is overwritten, so there is no per-action log; sent_at is kept.
- **evidence and its verdict.** What the sweeps found and what was decided.
  - Since 2026-10-30.
  - Counts: mail_new 146 (24 staged), proposal 39 (9 applied), link_suggestion 14 (13 applied).
- **walks, walk_items.** Review passes, their items and arrivals.
  - Since 2026-11-20: 5 passes, 69 items.
- **runs.** Every automation and Claude run, with cost and tokens.
  - Since 2026-11-02: 648 rows, about $1 a day lately.
- **aloud_sessions, aloud_turns, cards, lookups, handoffs.** Voice, the holding place, web lookups, hand-offs.
  - Since 2026-11-22: 3 sessions and 11 turns; the other tables are empty.
- **New: type, skills, signals (D5).** What kind of work, which skills, which signals.
  - From the backfill. Made by the model; the owner's edits are batches.

Two facts make good analyses possible today:
- A recording task's created_at is when a meeting happened, so meeting rhythm is real data.
- Canvas tasks carry an outside deadline the owner did not choose, so they are the cleanest follow-through sample.

---

## 2. The catalogue (52 analyses)

Each entry gives:
- what it shows and why it matters;
- Needs: the fields it reads;
- Data:
  - Now: the whole record supports it;
  - 11-02+: only the batch era supports it;
  - New: only once something new is collected;
- Audience: Private, Resume or Public, and why;
- Misleads: the main trap.

★P marks the top twelve for the private tab and ★S the top eight for the public page (lists in §3).

### A. Flow and throughput

**A1 Flow per week ★P.** Created, closed (by kind: done, dropped, faded, lapsed) and the net change in open tasks per week. The backbone chart.
- Needs: created_at, completed_at, status, closed_by.
- Data: Now, with import closes drawn apart.
- Audience: Private. Public only as one total per period, never as a weekly bar chart: volume is the most gameable number there is.
- Misleads: "created" counts capture, not work (one recording made 14 tasks). The import week (W43) holds 199 closes.

**A2 Open load over time ★P.** How many tasks were open each day, by area. Shows whether the list is under control.
- Needs: rebuilt from created_at and completed_at; exact from P7's nightly snapshot.
- Data: Now, but approximate: reopens before 11-02 are unknown and import closes all land on one day. Exact from the first snapshot.
- Audience: Private.
- Misleads: a falling line can mean he is dropping things, not finishing them. Show it beside A6.

**A3 Time to close, as a survival curve ★P.** For tasks created in the period: the share still open after N days, by size, type and source (Kaplan-Meier, with open tasks censored), plus the median and 80th percentile.
- Needs: created_at, completed_at, status, effort, type.
- Data: Now.
- Audience: Private.
- Misleads: a plain average over finished tasks is survivorship, because it ignores the tasks still open; the survival curve fixes that.
- The live medians for done tasks are worth showing: S closes in 2.1 days, XS in 5.1, M in 10.2. The smallest tasks linger longer than the S ones. That is the classic "small things wait" pattern, or a sizing artefact.

**A4 Triage latency.** How long a task made by a recording, a mail or Canvas waits for his first decision on it (keep, date, drop, pin). Shows whether Review keeps up with what the machines capture.
- Needs: the first owner changes row per task.
- Data: 11-02+.
- Audience: Private.
- Misleads: Review sittings come in clumps, so latency is mostly "days since the last sitting".

**A5 Yield by source ★P.** For each source, the share of its tasks done, dropped, left to fade, or still open. Today Canvas has 51 of 60 done; recordings have 106 of 374 done and 150 faded. Tells him which inputs produce real work, and tunes the extraction bar (max_undated_per_recording).
- Needs: source, status.
- Data: Now.
- Audience: Private: it measures the tool as much as the person.
- Misleads: the low yield for recordings is partly the prompt over-extracting, not him failing.

**A6 How tasks end.** Done, dropped on purpose, faded or lapsed, per period and by type.
- Needs: status, closed_by.
- Data: Now, with the import's verdicts marked.
- Audience: Private; a reduced form is public (B10).
- Misleads: a rising drop share can be healthy pruning.

**A7 Age of what is open.** Open tasks in age buckets (under a week, one to four weeks, older), and the oldest per project. Today the oldest open task is 81 days old, and 18 of 68 are over a month.
- Needs: created_at, status.
- Data: Now.
- Audience: Private.
- Misleads: long-term tasks and goals are meant to be old. Exclude them or show them apart.

**A8 Finish rate by size.** Of the tasks of each size, how many were done, dropped or faded. Today 13 of 50 L tasks are done. Shows whether big work gets finished or quietly abandoned.
- Needs: effort, status.
- Data: Now.
- Audience: Private; Resume only through A3 and C1.
- Misleads: L is set by the model, so a "multi-day" task may be a vague wish.

### B. Follow-through and reliability

**B1 Follow-through on commitments ★P ★S.** P1's four outcomes over the commitments in the period: done on time, done late (with days late), dropped on purpose, lapsed. Split by who set the date: an outside system, the owner, or a recording he confirmed. This is the one number an employer asks about: does he do what he says.
- Needs: hard, due, completed_at, status, source, and owner changes before the due.
- Data: outside deadlines Now; his own commitments 11-02+ (finding 3).
- Audience: Public (as a share with its count, the two classes shown apart), Resume, Private.
- Misleads:
  - date-only marking (finding 5): allow a one-day grace for sweep-closed tasks, or record the evidence time;
  - small counts per year: show n, and below a floor write "fewer than 20" rather than a percent;
  - a rate that rewards taking on few, easy commitments: show the count and the size mix beside it.

**B2 How late, when late.** The distribution of days late for commitments done late. Today, of 22 done-late firm tasks, 8 are one day late, 13 are within five days, and 6 are over a week late. "When he misses, he misses by a day" is more honest and more useful than one rate.
- Needs: as B1.
- Data: Now.
- Audience: Private; Public as one figure shaped like a sentence ("most late items were within N days").
- Misleads: the one-day bucket is largely the marking artefact.

**B3 Early, on the day, or after.** For outside deadlines: how many days before the due date he finished. Today 38 of 87 done firm tasks closed on the due day itself, and 20 before it. A "deadline surfer" index.
- Needs: as B1.
- Data: Now.
- Audience: Private: fun, slightly unflattering, and noisy at day granularity.
- Misleads: closing on the due day is often the submission day by design (Canvas).

**B4 Renegotiated in advance vs missed ★P.** Of the commitments that did not close by their date: how many had the date moved, or were dropped with a word, before it passed, against those that simply went past it. Renegotiating ahead is what reliable people do, and what managers value most.
- Needs: changes on due, with the batch time compared against the old due date.
- Data: 11-02+. 15 tasks have had a due date changed, 3 of them more than once.
- Audience: Private now; Public later as a share, once n is meaningful.
- Misleads: rescheduling everything early would score perfectly. Pair it with B1's on-time share.

**B5 Owed to others.** Follow-through on tasks someone expects (a counterpart set): done, dropped, open, and time to close. Today 27 done, 11 dropped and 32 open of 70.
- Needs: counterpart, status, dates.
- Data: Now.
- Audience: Private (names); Public only as a share inside B1 ("commitments to others").
- Misleads: the model often fills the counterpart from a recording, and a name in the room is not always a person waiting.

**B6 Waiting on others.** How long he waits on people, how often he chases (reminders, sent_to_counterpart evidence), and what came of it.
- Needs: waiting_on, waiting_since, reminders, evidence.
- Data: New: waiting_since is empty on every row, and 4 tasks wait on someone.
- Audience: Private only.
- Misleads: it says more about the others than about him.

**B7 Reminder follow-through.** Of the reminders that fired: done within a day, snoozed, or ignored; snoozes per reminder.
- Needs: reminders (status, sent_at), the task's close.
- Data: Now for the final state; New for a history of each action.
- Audience: Private.
- Misleads: status is overwritten, so a reminder snoozed twice and then done reads as simply done.

**B8 Last call saves.** Dated tasks offered a Last call on Review, and how many were then kept and done rather than lapsed.
- Needs: the Review reasons at the time (not stored), status.
- Data: New.
- Audience: Private.

**B9 Promise to delivery on his own dates.** Dates he set himself (by hand, in Chat, or a date he gave): the share kept and how late. Separates keeping others' deadlines from keeping his own, which are different skills.
- Needs: a due set in an owner batch.
- Data: 11-02+ (7 tasks so far).
- Audience: Private; Resume once n allows.

**B10 Loops closed by a decision ★S.** The share of tasks that ended by his decision (done or dropped) rather than by neglect (faded or lapsed). An employer reads it as ownership: things do not rot.
- Needs: status, closed_by.
- Data: live closes from 11-02, with the import's fades excluded.
- Audience: Public, Resume, Private.
- Misleads: dropping everything at Review scores 100 %. Show done and dropped separately inside it.

### C. Focus and where effort goes

**C1 Where it went ★P ★S.** The share of estimated effort finished, by area, project and type (P3), with the count of L tasks beside it.
- Needs: effort, effort_minutes, project, area, type.
- Data: Now.
- Audience: Public through the visibility settings (detail projects named, aggregate ones in "Other work", none left out), Resume, Private.
- Misleads: the estimates are a model's; L is invisible today (finding 7); a project with many small Canvas items looks bigger than one long piece of writing.

**C2 Breadth: projects in flight.** How many projects had activity each week, and an "effective number of projects" (1 divided by the sum of squared shares). Shows juggling versus deep focus.
- Needs: project, created and closed dates, changes.
- Data: Now.
- Audience: Public as one figure ("typically N projects active at once"); Private as a line.
- Misleads: a project with one stray task counts as active. Require two events in the week.

**C3 Context switching.** Distinct projects closed per day and per Review sitting.
- Needs: closes by day.
- Data: Now, by the day marked.
- Audience: Private.
- Misleads: Review closes many projects at once by design.

**C4 Started himself vs handed to him.** The share of finished work he initiated (by hand, in Chat, a goal step he added) against work that arrived (Canvas, mail, meetings). An initiative signal (P11).
- Needs: source, tags.
- Data: Now, but tiny (Manual 2, Chat 5).
- Audience: Private now; Public once he captures more by hand.
- Misleads: capture habit. Most self-started work is spoken in meetings, so it is filed as a recording's.

**C5 Top list fidelity.** Of the tasks he pinned to Top: how many were done, how fast, and how long they stayed pinned. Does what he says matters get done?
- Needs: changes on top_rank, the close.
- Data: 11-02+ (7 tasks).
- Audience: Private.

**C6 Urgent vs important.** The share of finished effort that was urgent (due within two days at the close) against long-term (goal steps, longterm tasks, never-fade projects).
- Needs: the due date at the close, relations, longterm.
- Data: Now, roughly; better once goals are recorded.
- Audience: Private; Public as the share of effort on long-term goals, once goals exist.
- Misleads: it depends on whether he records goals at all.

**C7 Priority at the time vs what got done.** Did he finish what Factotum ranked highest that day?
- Needs: the score or priority at the close, and daily.
- Data: New: score is overwritten nightly.
- Audience: Private: it grades the scoring as much as him.

**C8 Size mix over time.** The share of finished work by size per month: stretches of many small tasks against a few large ones.
- Needs: effort, closes.
- Data: Now.
- Audience: Private.

### D. Goals and long arcs

**D1 Goals reached, with their arcs ★P ★S.** Each goal's steps closing over time (a burn-up), the date it was reached, and the time from first step to goal. Visible evidence of long-term achievement, which the owner named as the point of the public page.
- Needs: part_of relations, step and goal closes, created dates.
- Data: 11-10+ (relations). Today there are 8 goals, 2 reached; it grows as he records goals.
- Audience: Public for detail projects, with approved highlights; Resume; Private.
- Misleads: a goal can be made after the fact from steps already done, and a goal recorded on its last day looks effortless. Show when the goal itself was created.

**D2 Goal pace.** Steps closed per month per goal, and an extrapolated finish (given as a range, never a promise).
- Needs: as D1.
- Data: 11-10+.
- Audience: Private.
- Misleads: steps are of unequal size. Weight them by effort.

**D3 Project timelines.** One bar per project from its first to its last activity, with intensity by week. Shows sustained engagement over months without exposing a single task.
- Needs: project, created and closed dates, changes.
- Data: Now.
- Audience: Public (detail projects named; aggregate ones as one "Other work" lane in coarse bins, see §4), Resume.
- Misleads: a project kept alive by recordings that mention it looks active though nothing was done. Base intensity on closes and owner changes, not on rows created.

**D4 Persistence: things he came back to.** Tasks reopened by a new mention and later done; tasks mentioned in three or more recordings and what became of them (23 tasks have 3+ mentions). Shows that long threads get seen through.
- Needs: the mentions counter and table, reopen changes.
- Data: the counter Now, the events 11-02+.
- Audience: Private; Public as one count.
- Misleads: mentions reflect how often he talks about something, not how hard it was.

**D5 Recurring topics.** The topics that keep coming up across meetings, by type and project, with counts.
- Needs: mentions, tags.
- Data: Now.
- Audience: Private (names).

**D6 Share of work that served a goal.** Estimated effort on goal steps over all effort.
- Needs: relations, effort.
- Data: New in practice (few goals).
- Audience: Public later; Resume.
- Misleads: it rewards linking everything to a goal. Count only links made before the step closed.

### E. Types, skills and growth

**E1 Type mix by period ★P ★S.** The share of finished tasks and of estimated effort by type (the D6 list), compared with the period before.
- Needs: the type tag, effort, closes.
- Data: Now, after the backfill.
- Audience: Public, Resume, Private.
- Misleads: one task has one type, so a big piece of writing that needed analysis counts only as writing. Weight by effort, not by count.

**E2 Skills with evidence ★P ★S.** For each skill: finished tasks, estimated effort, first and last seen, and projects. The core of the resume context and of the public skills panel: each skill backed by a count and a span of time, not a self-rating.
- Needs: skill tags, effort, project, dates.
- Data: Now, after the backfill.
- Audience: Public (detail projects named, others counted), Resume, Private.
- Misleads: a model tags generously, and a skill seen on two XS tasks is not a skill. Set a floor before a skill is shown, for example at least 3 finished tasks or one M or L.

**E3 Skill growth.** Skills whose tasks grow in size, or move from study to engineering or presenting, over time; new skills by month. "Learned X in the spring, delivered with it by the autumn."
- Needs: skills, type, effort, dates.
- Data: Now, though it needs months to mean anything.
- Audience: Resume, Private; Public only through approved highlights.
- Misleads: a change in what he records looks like growth.

**E4 Skill by project matrix.** Which projects exercised which skills.
- Needs: skills, project.
- Data: Now, after the backfill.
- Audience: Resume (the best single input for bullet points); Public for detail projects.
- Misleads: one dominant project fills the matrix.

**E5 Signals profile.** Counts and effort shares of the P11 signals.
- Read by the model: led others, mentored, worked across teams, faced a client or stakeholder, delivered a finished piece of work, under pressure, learned something new.
- Counted from the record: started it himself, outside deadline, someone waiting, step toward a goal, size.
- Needs: signal tags, counterpart, hard, source, relations, effort.
- Data: Now, after the backfill.
- Audience: Public as counts and shares (the leadership panel), Resume, Private.
- Misleads: these are model-read signals, and one sentence in a recording ("I'll ask the team") is not leading. Ask the tagging run for an evidence-level confidence, and show only the high ones.

**E6 What he finishes and what he drops, by type.** Done, dropped and faded per type (is admin dropped more?).
- Needs: type, status.
- Data: Now, after the backfill.
- Audience: Private: honest and useful, unflattering in public.

**E7 Which kinds of work run late.** Lateness and time to close by type. The planning-fallacy literature finds coding and mail underestimated more than writing.
- Needs: type, B1's fields.
- Data: Now, after the backfill.
- Audience: Private.
- Misleads: small n per type.

**E8 Size estimate calibration.** For tasks where he states the real time (§6) or re-sizes them: estimated against actual, by type.
- Data: New.
- Audience: Private.

### F. Leadership and collaboration

**F1 People he works with.** The number of distinct people per period, new people, and people across more than one project.
- Needs: counterpart, waiting_on, project.
- Data: Now (27 distinct).
- Audience: Private, since names are other people's data. Public only as a count with a floor ("works with more than 20 people across 4 groups").
- Misleads: a name spelled two ways counts twice, and a name from a recording is not necessarily a collaborator.

**F2 Owed and owing.** Tasks owed to others against tasks waiting on others, over time.
- Needs: counterpart, waiting_on.
- Data: Now (thin).
- Audience: Private.

**F3 Delegated and followed up.** Tasks that went to waiting on someone, then closed, and how often he chased. Pairs with the "delegated" signal.
- Needs: changes on waiting_on, closes, reminders.
- Data: 11-02+ (2 changes so far).
- Audience: Private; Resume once there are enough.

**F4 Leadership share ★S.** The share of finished effort tagged leading and coordinating, mentoring and teaching, presenting, or planning and strategy, with the trend per quarter.
- Needs: type, signals.
- Data: Now, after the backfill.
- Audience: Public (the panel an employer reads for a lead role), Resume.
- Misleads: the same as E5. Also, coordination tasks are many and small, so a count share inflates them; use the effort share.

**F5 Meeting to action.** Per recording: the tasks it produced, how many he kept, and how many got done. Today there are 126 recordings, with a median of 3 tasks each. Shows whether meetings turn into delivered actions.
- Needs: plaud_note links, status, owner touches.
- Data: Now.
- Audience: Private; Resume as "action items from meetings delivered", counted over kept tasks only.
- Misleads: over-extraction drags the rate down. Count only the tasks he kept.

**F6 Responsiveness to mail.** From a mail suggestion (mail_new) to his decision; and from a task with a counterpart to his reply (sent_to_counterpart).
- Needs: evidence times and verdicts.
- Data: 11-05+.
- Audience: Private.

**F7 Across teams.** People or projects that span areas.
- Needs: counterpart, area.
- Data: Now.
- Audience: Private. The "worked across teams" signal carries it to the public side.

### G. Rhythm and habits

**G1 When work gets marked done.** A weekday-by-hour heatmap of owner closes, from batch times converted to owner.timezone.
- Needs: batches.created_at, changes.
- Data: 11-02+.
- Audience: Private only. A public schedule is a safety risk and an impression risk: late nights read either as dedication or as poor boundaries.
- Misleads: it shows the hour he told Factotum, not the hour he worked.

**G2 Meeting rhythm.** A weekday-by-hour view of recordings. Real data on when the meetings are.
- Needs: the created_at of recording tasks.
- Data: Now.
- Audience: Private.

**G3 Review habit ★P.** Sittings per week, items per sitting, items decided per minute, and days since the last sitting, with days off excluded.
- Needs: walks, walk_items, review batches.
- Data: review batches 11-02+ (14 days with a Review batch); passes 11-20+.
- Audience: Private.
- Misleads: never make it a streak (§5). An empty queue means there was nothing to review, not a skipped habit.

**G4 Busiest and quietest weeks.** Quiet weeks are labelled as quiet, never as failures.
- Needs: A1.
- Data: Now.
- Audience: Private; Public as "busiest month" in the year card.

**G5 The term's shape.** Course deadline waves, exam weeks, and the slack after them (the Academics area by week).
- Needs: due dates by area.
- Data: needs a full term or year.
- Audience: Private.

**G6 Capture vs finish by weekday.** The days things arrive (meetings) against the days they leave (Review).
- Needs: created and closed dates by weekday.
- Data: Now (closes by the day marked).
- Audience: Private.

### H. The system and its automation

**H1 Who changed what.** Changes by origin: him on the screen, by voice, Chat, the planner, a recording, Canvas, ripples. Today, in change rows: review 579, planner 275, ui 150, connector 54, plaud 46, canvas 41. Shows how much of the list maintains itself.
- Needs: batches.source, changes.
- Data: 11-02+.
- Audience: Private, plus a one-line method note on the public page (P12).
- Misleads: the planner writes why_now (241 rows), which is bookkeeping, not decisions.

**H2 How often he accepts what Claude proposes ★P.** Per proposal kind, with the trend:
- mail suggestions: 24 of 146 staged;
- planner and recording proposals: 9 applied and 18 dismissed of 39;
- link suggestions: 13 of 14 applied;
- also ripples, filing and chat proposals.

It says which automations earn their keep (P6).
- Needs: evidence.verdict, proposals, chat proposals, ripple batches and their undos.
- Data: 10-30+.
- Audience: Private.
- Misleads: "staged" is not "applied", and a dismissed suggestion may still have been useful as a reminder.

**H3 Recording extraction quality.** Of recording tasks: kept, done, dropped, faded, per recording and over time. Feeds the extraction bar.
- Needs: source, status, owner touches.
- Data: Now.
- Audience: Private.

**H4 Cost per finished task and per month.** Claude run cost (at API prices) over tasks done, by run kind.
- Needs: runs.cost_usd, claude, closes.
- Data: 11-02+.
- Audience: Private.
- Misleads: on a subscription it is not a bill; say so, as Usage does.

**H5 Undo rate.** Batches undone, per source. One review batch has been undone so far. A trust measure for each path.
- Needs: batches.undone_at.
- Data: 11-02+.
- Audience: Private.

**H6 Voice share.** Decisions made by voice against on the screen; sessions, turns, and fast-path turns against model turns.
- Needs: the aloud tables, batch causes.
- Data: 11-22+.
- Audience: Private.

### I. Fun and surprising

- **I1 The long haul.** The longest-lived task that finally got done, in days from capture to done, per period. Private (the name); Public only through an approved highlight. Data: Now.
- **I2 Fastest firm turnaround.** A commitment captured and done within a day. Private. Data: Now, at day granularity.
- **I3 The comeback.** Tasks that faded or lapsed, came back on a new mention, and were then done. Private; a count in public. Data: 11-02+.
- **I4 Most talked about.** The task or topic with the most mentions (one has 10). Private. Data: Now.
- **I5 Words of the month.** The commonest words in task names per month. Private only (task text). Data: Now.
- **I6 The meeting with the most actions,** and how many of them got done. Private. Data: Now.
- **I7 Good weeks.** Weeks in which the open count fell and nothing lapsed, shown as a count, never as a chain. Private. Data: Now, approximately; exact with snapshots.
- **I8 Firsts.** The first task in a new skill or type, the first goal reached, the first hand-off. Private; Public through approved highlights. Data: Now, after the backfill.
- **I9 The deadline-day share.** "38 of 87 firm tasks closed on the very day." Private: fun, slightly needling.
- **I10 Estimated hours as a familiar comparison.** "About 350 estimated hours finished, roughly nine working weeks." Private, and Public with "estimated" in the sentence.

### J. Year-in-review style

**J1 The period in numbers ★S (as the page's header).** Commitments kept (B1), estimated effort (C1), goals reached (D1), projects active (C2), skills with evidence (E2), and the coverage dates. Built from the panels, with no number of its own.
- Audience: Public, Resume, Private.
- Misleads: it inherits every panel's traps. Never turn it into a single productivity score.

**J2 Top projects of the period,** with the months each was active. Public (detail projects), Resume.

**J3 Month by month.** Each month's dominant type, its busiest week, and one approved highlight. Private; Public with approved highlights only.

**J4 Compared with the year before.** Every panel's compare switch set to a year. Needs a year of data (from 2027-09). Private.

**J5 The arcs of the year.** The goals reached and the long projects, D1 and D3 in one view. Public, Resume.

**J6 What changed.** New skills, new types, and shifts in where effort went (the biggest gains and losses in share). Private, Resume.

---

## 3. The short lists

### Top twelve for the private tab

1. B1 Follow-through on commitments, split by who set the date.
2. A1 Flow per week, with import closes drawn apart.
3. C1 Where it went: estimated effort by area, project and type.
4. E1 Type mix, with the compare switch.
5. E2 Skills with evidence.
6. D1 Goals reached and their arcs.
7. A3 Time to close, as a survival curve.
8. A2 Open load over time (exact once the snapshots run).
9. B4 Renegotiated in advance vs missed.
10. A5 Yield by source.
11. H2 How often he accepts what Claude proposes.
12. G3 Review habit, with no streak.

E5 (signals) is a close thirteenth; it is in the public list.

### Top eight for the public page

1. J1 The period in numbers, as the header (it adds no number of its own).
2. B1 Commitments kept, in two classes (outside deadlines, his own), with counts.
3. B10 Loops closed by a decision, with done and dropped shown inside it.
4. C1 Where effort went, detail projects named and the rest as "Other work".
5. E1 Type mix.
6. E2 Skills with evidence, with a floor per skill.
7. D1 Goals reached, with approved highlights.
8. F4 with E5 Leadership share and signals, as one panel.

D3 (project timelines) is the first alternate. It shows persistence well, but it is the panel most likely to leak an aggregate project's timing (§4), so build it after the visibility rules have been tested.

### For the resume export

- E2, E4 and E3 (skills, skills by project, growth).
- D1 (goals reached).
- E5 and F4 (signals and leadership).
- C1 per project: scale as estimated effort and task count, and the span of months.
- B1 as one line per period.
- F5: meeting actions delivered, over kept tasks only.
- The approved highlights.

All of it is restricted to resume-tagged projects (D2) and never published (P8).

---

## 4. Challenges and improvements to the proposals

**P1 (commitment).** Keep the idea and tighten the rule.
- "Kept at Review" comes from changes only (finding 2). It counts only for a Keep, a date, a pin or an edit made before the close and, for a dated task, before the due date (finding 3). The closing act never makes a task a commitment.
- Report two classes of commitment side by side:
  - Outside deadlines: Canvas, a calendar event, a deadline stated in mail. He did not choose them, but they are real obligations, and they are the only class with history before 2026-11-02.
  - His own: added by hand or in Chat, pinned, given a date by him, or kept at Review.
- A recording's firm date becomes a commitment only once he confirmed it (finding 4).
- Before 2026-11-02 only outside deadlines can be classified; say so on the panel.
- On time, at day granularity, means on or before the due day. Give sweep-closed tasks (Canvas) one day of grace until the evidence time is stored (§6 item 1).
- Keep fading out, as proposed. For the denominator's honesty, add a fifth bucket, "still open, not yet due", left out of the rate but counted beside it.

**P2 (long-term goal).** Fine as the definition, with two additions:
- Show a goal's creation date: a goal recorded after its steps were done is not a long arc.
- A longterm task with no steps can be shown as a goal in progress, but never as "reached" without his say.

The "all steps done" Review reason already exists for goals not closed, since closing never cascades (SPEC §5).

**P3 (time spent).**
- Keep "estimate" in every label.
- Fix L (finding 7) in one of two ways:
  - a stats-only minutes value for L under taxonomy.effort_minutes, as a new file-only key, so scoring's meaning of null is untouched;
  - or report L as a count beside the hours.
- The estimate is the model's at capture. Let an owner edit of effort win, and record the original (§6 item 6).

**P4 (Stats tab).**
- Rhythm must read batch times (UTC converted to the owner's zone) and say "marked", not "done".
- Each panel needs an era note (finding 1).
- The compare switch needs a minimum n per cell, or it shows noise as change.

**P6 (private panels).** H2 with its denominators per kind, as listed; F1 in aggregate only.

**P7 (nightly snapshot).** Good; extend it as in §6.

**P9 (visibility).** Design against three leaks:
- Differencing. With two fixed periods (all time, last 12 months) and an "Other work" total, subtracting one from the other reveals the older part. With per-month bars, "Other work" reveals when a confidential project was busy. Show "Other work" only as a share of totals, never on a time axis or in a per-month breakdown.
- Small cells. A breakdown cell (a skill, a type, a signal) fed mostly by an aggregate project can reveal what that project is about ("radar signal processing, 40 hours"). Rule: an aggregate project counts toward the overall totals and shares only, not toward any skill or signal cell, unless the owner turns that on per project. This is his decision (open question 1).
- Minimum counts. Suppress any public cell under a floor (5 tasks is a common choice), and any rate over fewer than about 20 items ("fewer than 20 commitments in this period").

**P10 (publish, staleness).** Agreed. Archive each published bundle locally (or its hash and a copy), so "what was public when" can be answered later.

**P11 (signals).** Good list.
- Ask the tagging run for a confidence or a quoted reason per model-read signal, and publish only the high ones.
- Compute the record-derived signals live, with no model, rather than storing them as tags.

**P12 (method line).** Add a short "How these numbers are made" note: what a commitment is, that effort is an estimate, the coverage dates, and that dates are recorded to the day.

**P13 (highlights only for reached goals).** Too narrow at launch (finding 8). Allow approved highlights on a reached goal, a finished L task or a project milestone, in detail projects only. Nothing appears until approved (D1).

**P15 (definitions in one place).** Agreed. These belong in factotum/definitions.py beside due_class and effort_minutes, so the panel, the question box and the bundle cannot disagree:
- the commitment rule;
- the follow-through buckets;
- the stats value for L;
- the era boundary (2026-11-02, the first batch).

---

## 5. Anti-patterns to keep out

1. Streaks of any kind.
   - A study of GitHub's removed streak counter found developers made one-contribution days to keep the chain going, and the counter was criticised for guilt and weekend pressure.
   - Todoist had to add vacation mode, days off, and support-restored streaks to soften its own.
   - Use rolling counts over days he marks as working ("Review on 9 of the last 14 working days"), or nothing.
2. Task counts as a score. Tasks closed per week rewards splitting work and closing trivia (Goodhart's law; SPACE warns activity counts must never be used alone). Volume appears only beside effort and outcome, never as a headline.
3. A single productivity number: a karma, a level, a score out of 100. Every panel answers a question, and none adds them up.
4. Rates without their count, such as "100 % on time" over 3 commitments. Always give n, set a floor, and below it write "fewer than N".
5. Anything that rewards a short or easy list. A follow-through rate improves by taking on less, so pair it with commitment counts and the size mix. Dropping improves "loops closed", so show done and dropped separately.
6. Penalising holidays and quiet weeks. Gaps are labelled quiet; never "you missed N days".
7. Output as a measure of effort: the number of recordings, mails, mentions or words. These measure talk.
8. Leaderboards against other users (an old Todoist year in review compared people). Never compare people.
9. Numbers an employer will discount: self-rated skills, total hours "worked", task counts, a perfect rate, an hour-of-day chart, anything that looks generated without definitions.
   - What reads as credible: a defined rate with its count and period, a span of months on a project, skills backed by finished work, and his own approved sentences.
   - That is the brag-document advice: make the work sound "exactly as good as it is".
10. Publishing anything derived from other people's words: counterpart names, a mail's subject, a recording's sentence, a summary the model wrote and he did not approve.
11. A public time-of-day panel: a safety risk, and it invites judgement either way.
12. Silent era mixing: an "all time" rate that quietly blends imported final states with the lived batch era.

---

## 6. Worth recording from the first release (it cannot be recovered later)

P7's nightly counts (open, overdue, Review queue size, by project) are right. Also record:

1. **The close's time, and the time of its proof.**
   - A done_at timestamp (full time, UTC) beside completed_at.
   - For a close based on evidence, the evidence's own time (a Canvas submission state change, a sent mail's time).
   - Without it, lateness stays a guess at the level of a day (finding 5). It is an additive column, with no data migration.
2. **Score, priority and Top rank, nightly.** They are overwritten, and C7 (what was most important) and C5 (Top fidelity) need their history. One row per open task per night is about 70 rows a day; alternatively store only the top 15 plus the Top rail.
3. **The commitment moment.** When a task first became his (the first owner act that is not a close), stored once as committed_at and committed_how.
   - It can be derived from changes after the fact, but only while changes are kept, and only from 2026-11-02.
   - Storing it makes P1 cheap and stable.
4. **The first due date and who set it.** A task's original due date and firmness, and the source that set them. Then B4 (renegotiated in advance) and B1 (who set the date) do not depend on reading every changes row.
5. **A drop reason, one tap, optional.** No longer needed, done elsewhere, someone else did it, or will not do.
   - The outcome field exists but holds 2 rows.
   - A fixed short list is far more likely to be used, and it makes "dropped on purpose" analysable.
6. **The original effort and, optionally, the real time.**
   - Keep the effort as captured. Owner edits are in changes from 11-02, but the model's first value on a create is not.
   - On closing an L or M task, offer an optional "about how long?" chip. It is the only way to calibrate P3's estimates (E8).
7. **Tag provenance.** For every tag: the model, the prompt version, the vocabulary version (the lists in config will change), the confidence, and whether he edited it. A tag edit through a batch is already undoable; the vocabulary version is what would otherwise be lost.
8. **Review offers and their reasons, per day.** Which items were offered, with which reason (Last call, Fading, New). last_offered_at is overwritten and reasons are not stored, so B8 (last call saves) would be impossible later.
9. **Reminder actions as events.** Each fire, snooze and done, with its time. reminders.status keeps only the last.
10. **Days off.** A one-tap "away" mark, or a list of weekdays in config, so habits (G3) and flow never count a holiday against him.
11. **Project renames, and the visibility settings at each publish.** tasks.project is text, so a project renamed in config splits its history. Keep a rename map, and keep each published bundle (P10).
12. **Waiting since.** waiting_since exists but is empty on every row. Set it when waiting_on is set, or B6 and F3 cannot be built.

---

## 7. Prior art, briefly (generic searches only)

- **SPACE (Forsgren, Storey and others, ACM Queue and CACM, 2021).**
  - Productivity has five dimensions: satisfaction, performance, activity, communication and collaboration, efficiency and flow.
  - Activity counts are error-prone and must never be used alone to reward or penalise; look at metrics held in tension.
  - This is directly behind anti-patterns 2 to 5.
- **Goodhart's law and surrogation.** A tracked count inflates and loses its meaning, and people forget what the number stood for.
- **GitHub streaks.** A study of the counter's removal found that single-contribution days fell once it was gone, so people had been feeding the chain. Criticism of guilt and weekend pressure ran for years.
- **Todoist (Karma, the Productivity view, year in review).**
  - Daily and weekly goals and streaks, softened by vacation mode, days off and support-restored streaks.
  - Year in review gives totals, averages and the most productive month; third-party analytics add the busiest hour and weekday.
  - It shows both what people enjoy (a year card, the busiest month) and the pressure it creates.
- **Spotify Wrapped and Strava Year in Sport.** What makes a recap delightful is personal fun facts and standout moments, designed as cards. A UX critique warns that the share card is the product and must be designed for what it exposes. This supports J1 to J6, and the per-panel switch instead of trimming (D7).
- **Personal informatics research (Li et al.'s stage model; Epstein et al.'s lived informatics, lapsing and abandonment).** People lapse and resume tracking, and abandonment is not failure. A stats feature should tolerate gaps and never demand upkeep. That fits Factotum, where the data is a by-product of using the list.
- **The planning fallacy (Buehler, Griffin and Ross 1994; diary studies of knowledge workers).** People underestimate their own task times, some kinds of task more than others, and recalling past completion times helps. Behind E7 and E8: the owner's own history is the debiasing tool.
- **Brag documents (Julia Evans) and work logs.** A running record of accomplishments used for reviews, promotions and job applications, written "exactly as good as it is". This is what the resume export is, and the approved-highlight rule matches its spirit.
- **Public "user manual" or "how I work" pages.** The search found guides but no reliable examples, and no evidence either way on whether employers trust self-published stats. My judgement, not a finding: credibility comes from defined terms, visible counts, coverage dates and the owner's own sentences, not from charts.

---

## 8. What I did not check

- In importers/notion_tasks.py I read only the lines that set closed_by, completed_at and last_reviewed_at. I do not know whether every imported created_at is Notion's creation time.
- I did not verify whether the Canvas planner API exposes a submission time. The normaliser in factotum/canvas.py reads only booleans: submitted, graded, missing, excused.
- I did not check whether "Last call offered" could be rebuilt historically. From SPEC §5 I inferred that reasons are not stored.
- Project counts are reported as sizes only. I did not look at which projects are confidential.
- I did not measure time-zone effects on completed_at (the machine's day). If owner.timezone equals the machine's zone on this install, finding 5's clock point does not matter here, but it can for other users.
- I did not estimate the cost of the tagging backfill; that belongs with the tagging research.

## Sources

- SPACE: https://queue.acm.org/detail.cfm?id=3454124 ; https://cacm.acm.org/practice/the-space-of-developer-productivity
- Surrogation: https://a4al6a.substack.com/p/the-developer-productivity-trap
- Gamification study (streaks): https://arxiv.org/pdf/2006.02371v3.pdf ; https://neverworkintheory.org/2021/10/03/how-gamification-affects-software-developers.html
- Contribution graph criticism: https://github.com/isaacs/GitHub/issues/627 ; https://www.hanselman.com/blog/github-activity-guilt-and-the-coders-fitbit ; https://zachholman.com/posts/streaks/
- Todoist: https://todoist.com/help/articles/introduction-to-karma-OgWkWy ; https://todoist.com/help/articles/turn-on-or-off-vacation-mode-in-todoist-pAQmRp ; https://todoist.com/help/articles/use-the-productivity-view-in-todoist-6S63uAa9 ; https://www.todoist.com/integrations/apps/analytics-for-todoist
- Wrapped and Year in Sport: https://uxdesign.cc/before-you-ship-your-wrapped-this-year-a0a47ee191f8 ; https://techradar.com/computing/software/stravas-year-in-sport-is-rolling-out-now-its-like-spotify-wrapped-for-your-activities
- Personal informatics: https://pmc.ncbi.nlm.nih.gov/articles/PMC5428074 ; https://my.eng.utah.edu/~cs5540/au16/readings/PersonalInformatics-Epstein2015.pdf
- Planning fallacy: https://bear.warrington.ufl.edu/brenner/mar7588/Papers/buehler-et-al-1994.pdf ; https://www.Wikipedia.org/wiki/Planning_fallacy ; https://discovery-pp.ucl.ac.uk/id/eprint/10126354/7/Brumby_CSCW_UCL_OA_1.pdf
- Brag documents: https://jvns.ca/blog/brag-documents/ ; https://blog.pragmaticengineer.com/work-log-template-for-software-engineers/
- Personal user manual guide: https://www.collaborationsuperpowers.com/wp-content/uploads/2023/11/Personal-user-manual-instructions-2023.pdf
