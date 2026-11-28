# The planned day and the Calendar tab: design

Date: 2026-11-28. Status: written from the brainstorm with the owner, awaiting his approval of this document.
Looking back on finished tasks (reading, editing and annotating them) was raised with this and deferred by the owner; it
is not in this design.

The mockups the owner approved are kept (not in git) under `.superpowers/kept/calendar/mockups/`: four screenshots
(`1-month-marks.png` … `4-popup-v2.png`) and the HTML fragments they were taken from. Where this document and a mockup
differ, this document wins. Every task name in them is made up.

## 1. Why

Today and Timeline answer "what do I have going on right now?". They do not answer "what do I have coming in the next
two weeks?", which is the question the owner asks when he decides where his time goes. He also looked on both tabs for
recently finished tasks and did not find them (only Search lists closed tasks).

Measured on his list on 2026-11-28: 59 open tasks, 23 of them with a due date (16 hard), 36 with none. A calendar of due
dates alone would show under half his open work. Two things close that gap: the day a task was created (every task has
one) and a new fact, the **planned day**: the day he means to work on a task.

The planned day also fixes a misuse. With no place to say "I will do this Thursday", he has set due dates and reminders
to mean it. A due date used that way makes the task overdue (or slipped) when the day passes and distorts Stats. A
planned day never does.

## 2. Goals, non-goals, anti-goals

**Goals**

- G1. An optional planned day on any open task: one day, no time, never a lateness.
- G2. Today shows what is planned for today and what was planned for an earlier day and is still open.
- G3. A Calendar tab that lays tasks on days at five zooms (Day, 3 days, Week, Month, Year), with due dates, planned
  days, created days, finished days and Google Calendar events as five kinds, each named or counted at his choice.
- G4. The calendar is a planning tool: a task is put on a day by dragging it there (desktop) or picking a day (phone),
  and marked done from the calendar.
- G5. The planned day can be set on a Review card, in the task editor, on the add line, by a command, by Chat and the
  connectors, and by voice in Review aloud and the assistant.
- G6. Wherever a due date is set, soft or hard is a visible choice.

**Non-goals** (each may come later; none is built here)

- Several planned days for one task, a planned stretch, or a planned time of day.
- Factotum suggesting a planned day. The owner wants this later, after some weeks of plans made by hand.
- Stats about plans (how often a plan held).
- The planned day in the Notion mirror, in Search's filters, in the Today summary's fingerprint, or as an input to the
  morning planner run.
- Dragging a due date on the calendar. A due date is changed from the task itself (the pop-up's Open).
- Writing to Google Calendar from the calendar tab. Events stay read-only.
- Talk (the voice button) on the Calendar tab.
- Changing which items Review offers. A task whose planned day passed is not brought to Review because of it.

**Anti-goals** (the design has failed if any of these happens)

- A planned day makes a task overdue, slipped or late anywhere, or moves any Stats number.
- A database in which no task has a planned day answers any Review route or review tool differently from before.
- A month of real data is unreadable: the calendar must stay legible with 60 open tasks whose names run 52 to 71
  characters and with days on which 44 tasks were created or 11 finished.
- Opening a pop-up, hovering, or changing a zoom writes anything.

## 3. Approaches considered

**The shape of a plan.** (A) one day per task; (B) several days per task; (C) a stretch from one day to another. The
owner chose **A**: it is enough for now, longer work is planned step by step through the existing steps of a goal, and
B or C can be added later.

**Telling the kinds apart in the month.** (A) every kind a chip on its day; (B) what is ahead by name, what is behind
as a count; (C) a bar from the day a task was created to the day it is due or finished. The owner chose **B** and
extended it: each kind has a pill, on names it as chips, off counts it. All on is A; all off is counts only.

**Week, 3 days and Day.** (W1) an hour grid with a strip above it for what has no hour; (W2) plain lists per day. The
owner chose **W1**.

**What a chip is called.** (1) a separate, shorter calendar name per task; (2) the task's own name, cut to fit; (3) the
task's number. The owner chose **2** after the measurement: cut to 22 characters only 3 of his 59 open names look like
another, cut to 45 none do; a second name would need writing for 500 tasks and would not be kept up.

**The order of building.** (A) the planned day first, then the calendar whole; (B) the calendar as a picture first,
then the planned day and the calendar reopened for it; (C) one release. The owner chose **A**, and added setting a plan
by voice to the build.

**Where the planned day is stored** (the lead's call, forced by the code). A column on `tasks` was the first idea and
is ruled out: Review's recorded answers hold whole task rows, the recordings may never be re-recorded, and a new column
adds a key to every one of them. The planned day is a record beside the task, the pattern task stats used for time
answers and tags (§5.2).

## 4. Decisions

The owner's, in his words or confirmed by him:

| # | Decision |
|---|---|
| D1 | The calendar shows due dates, created dates and planned days. It is "a picture of deadlines, origination dates, and a tool to help me decide which days work happens." |
| D2 | Zooms: Day, 3 days, Week, Month, Year. |
| D3 | Created dates sit behind a toggle, and it is visually obvious whether a mark is a created date or a due date. |
| D4 | A planned day is one optional day per task. It never counts as late. A plan that passes with the task open shows on Today under "Planned earlier" to re-plan. |
| D5 | Between making a plan and its day the task stays wherever it would be anyway, carrying a small mark; it is not hidden (that is what Later does). On the day it sits near the top of Today under "Planned today" and the morning brief names it. A plan does not ping; a reminder is still how to be pinged at an hour. |
| D6 | A due date can be set soft or hard wherever it is set. |
| D7 | Pills: a kind that is on is named as chips, a kind that is off is a count. Two states; nothing is hidden outright. Opens with Due, Planned and Events named, Created and Finished counted. |
| D8 | Week, 3 days and Day are an hour grid with an "all day" strip above. Detail grows as the span shrinks: Week like Month, 3 days more, Day the most. |
| D9 | A planned chip carries the task's effort size. A panel on the right, "Not on a day yet", lists open tasks with no planned day to drag onto a day; on a phone, tap and pick a day. |
| D10 | A chip shows the task's own name, cut to fit. |
| D11 | Hover or one click on a chip opens a pop-up with the full name and, in this order: Project, Due, Created, Why now, Planned, Linked, Reminder. Why now, Linked and Reminder are cut to two lines with a More that opens the row in place. |
| D12 | The pop-up's buttons are Done, Move plan (Plan for… when there is no plan) and Open. Clearing a plan is done on the full task page. |
| D13 | A double-click on a task's chip jumps to its row on Today, or on Timeline when Today does not list it. |
| D14 | Year: twelve small months, each day shaded by how much sits on it, a mark for a hard due date. |
| D15 | Phone: the month shows marks, not names, with the tapped day's list underneath; Week is a strip of seven days with the tapped day's hour grid under it; 3 days and Day are the hour grid; nothing drags. |
| D16 | Built in the order of §3: the planned day, then the calendar. Setting a plan by voice in Review aloud and the assistant is in the build. |

The lead's calls. Each is open to the owner's correction and is listed again where it applies:

| # | Call | Why |
|---|---|---|
| C1 | The planned day is a record beside the task, written by a new batch op, not a `tasks` column. | §3, last paragraph. |
| C2 | Finished means what Stats means by it (`definitions.finished`, on `definitions.close_day`): done by him or on evidence, not a close made at the changeover from the old tools, not an excused Canvas item or an automatic zero. Dropped, faded and lapsed tasks are not drawn on the day they closed. | The calendar's "✓ 5 finished" and Stats must agree for the same day; 154 tasks faded in November alone and would bury what he finished. |
| C3 | Created counts every task whatever its state now; when named, open tasks come first and closed ones are drawn muted. | It answers "what arrived that day" truthfully. |
| C4 | Month is five weeks: the week before the one holding the anchor day, that week, and three after. The arrows move four weeks. | A calendar month on the 28th is almost all past; the question is what is ahead. It is what the approved mockup showed. |
| C5 | A plan is for today or a later day, at most 366 days ahead. A past day is refused. | A plan is an intention. |
| C6 | An open task that has a plan, passed or not, does not fade and is not warned as fading, for as long as the plan stands. Lapsing (the last call on a hard date long past) is not changed. | A task he has put on next Thursday must not disappear on Tuesday, and "Planned earlier" must hold a task until he re-plans it or clears the plan, not for one night. |
| C7 | Later still hides a task from Today, planned or not. The calendar shows its plan all the same. | Later's rule is unchanged; the two are his two separate statements. |
| C8 | Closing a task keeps its plan as a record and stops drawing it. Reopening brings it back as it was. A merge carries the duplicate's plan to a survivor that has none. | Mirrors how a merge treats the due date. |
| C9 | A change of plan is not a change to the task: no `edited_at`, no ripple run, no Notion push, not "changed since" for the voice, and not counted by Stats (People's "touched", changes by source). | The anti-goal on Stats; the pattern tags and time answers set. |
| C10 | No hours total per day. A day's header says how many tasks are planned and each chip its size. | Effort sizes are upper bounds and L has none; a sum would look exact and not be. |
| C11 | On the add line a plan is written `@fri` (an `@` followed by a day). A command `plan 212 fri` sets one and `plan 212 none` clears it. | `plan fri` at the end of a name is read as a due date today and would silently change what existing input means. |
| C12 | Dragging a planned chip onto "Not on a day yet" clears the plan. | The natural reverse of dragging out. The pop-up has no Clear, as D12 says. |
| C13 | In Review aloud a plan is set through a sentence Claude reads (as a due date is there today), not by the fixed matcher. In Assist mode it is both a fixed phrase and a sentence. | The owner's standing ruling that Review mode's fixed table stays exactly as it is, and `aloud/turns.py` is not edited. |
| C14 | The pop-up leaves out "Where this stands". The Day view's cards and the task page have it. | Median 210 characters, up to 1,278. |
| C15 | A staged plan (in the tray, not yet applied) is drawn on the calendar at once, marked as staged, like a staged due date on a row. | Dragging must show where the task landed. |
| C16 | A due date is drawn for an open task only. A finished task shows once, as finished on its day; a dropped or faded one's date is not drawn. | Otherwise the past fills with the flags of abandoned work. |
| C17 | The plan is shown to the page, to Review's routes and tools, and to the read tools Chat and the connectors use. It is not given to the planner run's prompt, the Today summary's fingerprint or the Notion mirror. | Claude can set a plan, so it must be able to see one; the three left out are non-goals. |

## 5. Stage 1: the planned day

Nothing in this stage needs the calendar. After it the owner can plan from Review, the editor, the add line, a command,
Chat and the Claude app, sees his plans on Today and in the brief, and can choose soft or hard wherever he sets a date.

### 5.1 What it means

- A planned day is a date (`YYYY-MM-DD`) in the owner's calendar, read against `definitions.today(cfg)`. It has no time.
- A task has at most one. Setting another replaces it. Clearing removes it.
- Only an open task can be given one. A closed task keeps the one it had (C8).
- It is never read by `definitions.due_class`, by scoring, by Review's queue, or by anything that says overdue, slipped
  or late. The words "overdue" and "slipped" are never used of a plan; the word for a passed plan is "planned earlier".

### 5.2 Storage and the write path

- A new additive table, one row per task that has a plan (a suggested shape: `task_plans(task_id PRIMARY KEY, day,
  set_at, batch_id)`). No column is added to `tasks`; `tests/test_stats_schema.py::test_nothing_was_added_to_tasks`
  stays true.
- A new op in `batches.apply`, `plan`, with `fields.day` an ISO date or null to clear. It is not in `SETTABLE` or
  `CREATABLE` and is not a record op of task stats (the tray's record rule must not catch it). It writes the table row
  and one `changes` row whose `field` is `planned` (old and new are the days), and nothing in `tasks`.
- It is undoable like any batch: undo restores the day it replaced, and skips with the usual sentence if the plan was
  changed since.
- A `create` in the same batch can be planned (the add line, §5.6): the builder chooses how the new task is named to
  the `plan` op, as `link` does with a `ref`.
- C9 in code terms: the op bumps no `edited_at`; `ripple._what` gives `planned` no tag; the mirror is not woken;
  `planned` joins the fields that are never "changed since" (`batches.NOT_CHANGES` and its twin SQL in
  `aloud/assist.py`, which a test holds equal); Stats' counts of changes leave it out the way they leave tags out.
- C5 is checked where every caller passes: in the op. A refusal is one fixed sentence, "A plan is for today or a later
  day."
- C6: a task with a plan has no fade day (`lifecycle.fade_at`), so `expire` does not fade it and Review does not give
  "fading" as a reason to offer it. This is the one way a plan changes what Review offers, and only for a task that has
  one. `last_call_at` and lapsing do not read the plan. A database with no plans fades, warns and lapses exactly as
  before.

### 5.3 Reading it

- A task row that has a plan carries one more key (suggested `planned`, the day). **A row without a plan carries no
  such key.** This is what keeps the recorded Review answers true (the second anti-goal). A test like
  `test_with_no_tag_question_review_answers_as_before` pins it.
- The key is attached by a step of its own, at the readers C17 names: the page's task rows (`GET /api/tasks`, the
  lists, Search's results, the task page), Review's routes and the review tools, and the MCP read tools (`task_get`,
  `tasks_query`, `tasks_search`). It is not attached in `relations.annotate`, which the planner run, the summary and
  the mirror also read. With no plans, every one of those answers is byte for byte what it is now.
- The staged value: a plan staged in the tray is laid over the row for the page's lists and the calendar (C15).
  `views.overlay` and the page's `view()` change together; the frozen `tests/js/screen_db5dfbc.js` knows no such key, so
  the builder declares the difference the way S1 was declared, and a tray with no plan in it is laid over exactly as
  before.

### 5.4 Today

Two new groups on the Today tab, in this order with the existing ones: Overdue · hard deadlines, Due today,
**Planned today**, **Planned earlier**, Due tomorrow, Starting soon, Rest of the week.

- Planned today: open, not set for Later, planned day is today.
- Planned earlier: open, not set for Later, planned day before today. Ordered oldest plan first.
- A task already listed under Overdue or Due today is not repeated in the two new groups; its row carries the mark
  instead.
- `views.screen_lists` answers every group, empty or not, so its answer gains the two groups even with no plans. That
  is a declared difference from the frozen page, like S1 in `tests/test_screen_parity.py`, and the declaration covers
  the empty case. On the page an empty group is treated as the page treats any empty group today, so with no plans
  Today looks as it does now. (The key-for-key rule of the anti-goal is about Review's routes and tools, which gain
  nothing.)
- The mark: every row of a planned task, on Today, Timeline, Projects and Search, carries a small chip, "▸ Thu" for a
  plan within the next seven days, "▸ Dec 10" beyond, "▸ planned Tue" in the muted style for a passed one. It is not
  clickable on a row (the due chip's click-to-cycle stays the only chip that acts).
- Timeline gains no group.

### 5.5 The brief

- A section "Planned today" after Top, listing those tasks as the other sections do.
- One line when any plan has passed: "{n} planned earlier and still open." (singular: "One planned earlier and still
  open.").
- With no plans the brief is byte for byte what it is now. The new titles and sentences live in a table the
  forbidden-words test reads.
- The Today summary and the planner run are not touched (non-goals).

### 5.6 Setting it

Everything here stages a `plan` op in the tray (or, for a command and the add line, applies it as those do today). On
the page the tray key is one new key beside the decision, suggested `<id>:plan`. **It never rides in a `set` under the
bare id**, where it would sit next to `snoozed_until` and be taken for a decision; only the server sets `decides`.

- **The task editor** (the opened task, `editorHtml`): a Planned date field in the row with Due, and a "Clear plan"
  button when there is one. This is the one place a plan is cleared by a button (D12).
- **The quick form on a row** (`dueForm`'s neighbours in `actionsHtml`): "Plan for…" beside "Change due", opening the
  same small day picker the calendar's pop-up uses (§6.5): Today, Tomorrow, the next five day names, and a date box.
- **A Review card on the page**: the same "Plan for…" in the card's extras row, beside the due and reminder forms. It
  is a row beside the decision: it does not decide the item, is not one of the options `review_pass.options` offers,
  and may ride beside any decision (Keep and plan it for Thursday). The settle guard holds the new control as it holds
  the others; `RV_FREE` is not touched. New page code lives under its own `// ` line outside the voice controller.
- **The add line**: `@` and a day anywhere `#project` is read: `add Email the lab the dataset @thu #hardware ~S`. The
  day is whatever the add line's date reader takes after `by`. A bare `@` or an `@` that is not a day stays in the
  name, as an address like `dana@example.org` does. A refusal (a past day) is said in the add line's usual way.
- **A command**: `plan 212 fri`, `plan 212 none`.
- **Chat, the skills and the connectors**: `stage_changes` and `apply_changes` take the op (`{"task_id": 212, "op":
  "plan", "fields": {"day": "2026-12-03"}}`); `_validate_changes` checks the day; the chat turn's proposals take it.
  This changes the tool descriptions, which are pinned byte for byte by a test: that pin is updated on purpose, the
  skill version is bumped, and SETUP says the skill zips need uploading again. The words "blocked" and "dependency"
  stay out of the new help text.
- **By voice**: stage 3 (§7).

### 5.7 Soft or hard wherever a date is set

On the page the choice exists today as a checkbox in the opened task's editor and in a suggested task's form, each in
a different row from its date, and as `!` on the add line; the quick form that sets a date has none. By voice and
through the connectors it can already be said ("make it firm", `hard` in an edit or a `set`). The page's change history
shows it used once. The rule: **every form on the page that sets a due date shows the choice beside the date.**

- The quick due form on a row and on a Review card gains it: two buttons, "Soft" and "Hard", the task's present value
  pressed; a new date on an undated task starts Soft.
- In the editor and in a suggested task's form the "Hard deadline" checkbox moves into the row with the date. Any other
  form the builder finds that sets a due date follows the rule.
- The voice and the connectors are not changed.
- The words stay the page's: "Hard deadline" and "Soft date".
- Nothing about what hard and soft mean changes (`definitions.due_class`).

### 5.8 What the owner sees after stage 1

```
Today
  Overdue · hard deadlines
  Due today
  Planned today
     Draft the slides for the reading group talk on drift correction     ⚐ Dec 8  ▸ today  M
  Planned earlier
     Fix the sensor mount on the second rig                              no date  ▸ planned Thu
  Due tomorrow
  …
```

## 6. Stage 2: the Calendar tab

### 6.1 The tab

A tenth tab, "Calendar", after Timeline: Today · Review · Chat · Search · Timeline · **Calendar** · Projects ·
Stats · Log · Settings, at `/calendar`. It opens at today, at the zoom and pills last used in this browser (remembered
under one `factotum.calendar` key); the first time, Month with D7's pills.

The bar, left to right: ‹ · Today · › and the span in words ("Nov 16 – Dec 20, 2026"); the zoom control (Day, 3 days,
Week, Month, Year); the five pills with a small legend, "✓ named · # counted".

What each zoom spans, with `stats.week_starts` as the first day of a week:

| Zoom | Span | Arrows move |
|---|---|---|
| Day | the anchor day | one day |
| 3 days | the anchor day and the next two | three days |
| Week | the week holding the anchor day | one week |
| Month | five weeks (C4) | four weeks |
| Year | the calendar year holding the anchor day | one year |

Clicking a day's number, a "+N more", or a day in the Year view opens that day in the Day view. Clicking a month's name
in the Year view opens Month at its first day.

### 6.2 The five kinds and their marks

| Kind | Sits on | Mark as a chip | As a count |
|---|---|---|---|
| Due, hard (open tasks only, C16) | `definitions.due_day` of the due date | filled flag ⚑, red, bold, a red left edge | "⚑ 2 due" in red when any is hard |
| Due, soft | the same | hollow flag ⚐, amber outline | "⚐ 1 due" in amber when none is hard |
| Planned | the planned day (open tasks only) | ▸ on a teal tint, with the effort size at the right | "▸ 2 planned" |
| Planned earlier, still open | its passed planned day | ▸ in a dashed teal outline | counted with planned |
| Created | `definitions.owner_day` of `created_at` (C3) | ＋ in a dotted grey outline | "＋7 made" |
| Finished | `definitions.close_day`, for a task `definitions.finished` counts (C2) | ✓ in green | "✓ 5 finished" |
| Event | its own day and time | the time in the mono face and the title, no chip | "2 events" |

- A staged plan or a staged Done is drawn as staged (the page's existing staged style), C15.
- A pill that is on names its kind; a pill that is off counts it at the foot of the day (D7). A day shows counts only
  for kinds that have something that day.
- The Events pill is absent when `sources.calendar.enabled` is off. Declined events are not drawn.
- Colour is never the only signal: each kind has its glyph and its outline.
- A due date with a time shows the time; no day is ever computed by cutting a stamp's text.

### 6.3 What each zoom shows

- **Month.** A grid of days. Each day: its number (today's ringed), then up to five named lines in the order events,
  due, planned, finished, created, each on one line with the name cut; "+N more" beyond five; the counts at the foot.
  Past days are a shade dimmer.
- **Week.** Seven columns. A header per day ("Tue Dec 1 · 1 planned"). An "all day" strip holding what has no hour:
  due dates without a time, planned tasks, the named finished and created tasks, and the counts; names on up to two
  lines; up to eight lines then "+N more". Under it the hour grid, 07:00 to 21:00 and wider on a day that has something
  outside that: events as blocks, a reminder as a dashed line with 🔔 and its time, a due date with a time as a red line
  at its hour.
- **3 days.** The same with three wide columns. A chip shows the whole name and a second line: the project and the
  task's other date ("Reading group · ⚐ due Tue Dec 8", or "not planned" on a due chip).
- **Day.** The hour grid on the left, and on the right a card per task with everything: the kind and time as a small
  heading, the whole name, the project, the task's number, where it came from, its dates, the why-now line, what it is a
  step of or waits on, its next reminder, the first lines of where it stands, and the buttons of the pop-up (§6.4).
- **Year.** Twelve small months. Each day is a square shaded in four steps by how many marks of the switched-on kinds
  sit on it: a teal ramp for today and ahead, a grey ramp behind. A red dot marks a day with a hard due date. Each month
  names its total. In Year a pill that is on means "counted into the shade", off means left out.

The "Not on a day yet" panel (§6.6) sits at the right of Day, 3 days, Week and Month on a desktop.

### 6.4 The pop-up

- **Opening.** Hovering a task's chip for a short pause shows it; it goes when the pointer leaves both the chip and the
  pop-up. One click pins it until a click elsewhere or Esc. Using More pins it. On a touch screen a tap opens it as a
  sheet from the bottom. There is no hover card on the page today; this is new.
- **A task that is open** (D11, D12):

```
Task-212 · open
Draft the slides for the reading group talk on drift correction
Project    Reading group
Due        ⚐ Tue Dec 8, soft date
Created    Wed Nov 25, from a recording
Why now    The reading group moved the talk up a week, so the slides have
           to be with Priya by Friday for her to check…          More ▾
Planned    Tue Dec 1 · effort M
Linked     Step 2 of 4 of "Give the reading group talk on drift
           correction in the December session"   More ▾ · and 1 other link
Reminder   🔔 Tue Dec 1, 09:00 · Start the slides before seminar and
           block the afternoon for the…      More ▾ · and 1 other reminder
[✓ Done]  [Move plan…]  [Open]
```

- The name, Project, Due, Created and Planned are never cut. Why now, Linked and Reminder are cut to two lines with
  More; opened, Linked and Reminder list every link and every waiting reminder. A row with nothing in it is left out,
  except Planned, which says "Not on a day yet" and turns Move plan… into Plan for….
- **Done** stages `done` as the row's Done does (`act(id, 'done')`); everything that follows a Done on the page (the
  tray, Apply, undo, the time question) is unchanged.
- **Move plan… / Plan for…** opens the small day picker: Today, Tomorrow, the next five day names, a date box. It
  stages a `plan`. It offers no way to clear (D12).
- **Open**, and a double-click on the chip: on a desktop `jumpTo(id, false)`, which goes to the row on Today, else on
  Timeline, and for a task on neither (a finished one) opens its read-only page; on a phone `openTask(id)`.
- **A finished task**: its number and "done", the name, Project, "Finished ✓ Thu Nov 26" with the time answer when
  there is one, Created; the one button is Open.
- **An event**: its title, its time, and a link that opens it in Google Calendar. No buttons.
- **A count** ("✓ 5 finished", "＋7 made", "+3 more"): one click lists that day's tasks of that kind in the same frame;
  a line there opens that task's pop-up.
- Opening a pop-up writes nothing. In particular it must not go through `GET /api/tasks/{id}` as it stands, which
  stamps `neighbours_seen_at`; the builder ships what the pop-up shows with the calendar's answer or through a read
  that stamps nothing.
- Every piece of text in it that someone else wrote (a name from a mail, an event's title, a link's name) is drawn
  through `esc()`.

### 6.5 Dragging

On a desktop, with the precedents of the Top rail's drag:

- A task from "Not on a day yet" onto a day: stages a plan for that day.
- A planned chip onto another day: stages the move.
- A planned chip onto the panel: stages clearing the plan (C12).
- A drop on a past day is refused with the op's sentence as a toast. Nothing else drags: not a due chip, a created or
  finished chip, or an event.
- In the Year view nothing drags.

On a phone nothing drags (D15): the pop-up's Plan for… and Move plan… do it.

### 6.6 "Not on a day yet"

- Open tasks with no plan (staged plans counted as plans), not set for Later, most pressing first: the order Today's
  urgent groups use, then score.
- Each line: the name on up to two lines, then its due date with its flag or "no date", and its effort size.
- The heading counts them ("Not on a day yet · 37"). The first twelve are shown, then "Show more".
- A line takes the same hover, click and double-click as a chip.
- On a desktop the panel folds away and the choice is remembered. On a phone it is a bar at the bottom ("37 not on a
  day yet · Plan some ›") that opens the list as a sheet; a tap on a line opens its pop-up, whose Plan for… plans it.

### 6.7 The phone (390 px)

- The bar wraps: arrows, Today and the span; the zoom control across the width; the pills in one row that scrolls
  sideways.
- **Month**: each day holds its number and up to four marks (● red for a hard date, ○ amber for a soft one, ● teal for
  planned, ▪ grey for an event), and a small count when there are more. Tapping a day selects it and lists it under the
  grid: its header, then every named kind with names on two lines, then the counts.
- **Week**: the same strip of seven days with marks; under it the selected day's "all day" strip and hour grid.
- **3 days** and **Day**: as on a desktop, the Day view's cards under the hour grid instead of beside it.
- **Year**: two months to a row.

### 6.8 The route

- One read route, suggested `GET /api/calendar?from=&to=&detail=`, laid out by the server as Today's and Timeline's
  lists are (`views.screen_lists` is the model): for each day in the span, the items of each kind with what a chip and
  the pop-up need; for the Year view, counts per day only. It also answers the "Not on a day yet" list and the tray's
  revision it was laid over.
- It reads on a `query_only` connection of its own, never under `commit_lock`, and never calls Google.
- Days come from `definitions.today`, `definitions.due_day` and `definitions.owner_day`; never `date.today()`, a UTC
  date or a cut stamp.
- The page keeps the answer with a stamp, marks it stale in `load()` (which runs after every Apply and Undo and when
  the app comes back to the front) and asks again when a new tray revision arrives, as the lists do. That pattern needs
  no change to the glue statements the voice parity test compares.
- The span is bounded (a year and a few weeks); a wider ask is a 400.
- It is a GET, so it is not in `PRESS_ROUTES` or `NOT_PRESS`. If the builder adds a write route, it is classified.

### 6.9 Calendar events are stored

Today `gcal.sweep_job` fetches one day back to `days_ahead` (14) ahead every `sweep_minutes` (30), keeps the result in
a module-level dict that nothing reads, and every reader of events calls Google itself. The API must not.

- A new additive table holds events (suggested `calendar_events`: the event's id, title, start, end, all-day flag, the
  owner's answer, the link, when it was last seen).
- The existing sweep writes what it fetched into it.
- Once in the owner's day, a wide fetch refreshes a larger window: two new file-only keys, suggested
  `sources.calendar.keep_days_back: 90` and `sources.calendar.keep_days_ahead: 370`, each with a literal default in
  code equal to the three YAML files.
- Inside a fetched window, a stored event that Google no longer returns is deleted. Outside it, past events are kept
  (they do not change) and pruned after 400 days.
- Google gives an all-day event's end as the day after; the stored end is the last day it covers.
- The window sent to Google is the instants the caller meant. Today `sweep_job`, the brief and the planner pass a
  naive local time that `fetch_events` sends as UTC, while the MCP tool passes a time with its zone; the fix belongs in
  `fetch_events` and those callers, and the wide fetch is right from the start. The builder checks one live response
  (keys and types only) before trusting the fake.
- Outside the kept window the calendar draws no events and says so once under the bar: "Events are kept from {day} to
  {day}."
- An event's title is someone else's text: `esc()` on the page, made-up titles in fixtures, never in a log line or a
  report. The scheduler branch commits on every path.
- The other readers of events (the brief, the planner, the summary, the recording sync, the MCP tool) are not changed.

## 7. Stage 3: the plan by voice

Independent of stage 2; it needs only stage 1. `factotum/aloud/turns.py` and every frozen file stay as they are.

- **Hearing a plan.** A task's spoken line names its plan after its date: "planned for Thursday"; a passed one, "it
  was planned for Tuesday". The words go in `spoken.TEMPLATES`.
- **Assist mode, a fixed phrase.** "plan it for {day}" and "plan {reference} for {day}" (the day read by
  `dates.resolve_spoken`), and "clear the plan". A new row in the matcher's changes table, its entry in
  `confirm`, a branch that stages the `plan` op through the same staging the spoken "move it to {day}" uses, the asked
  and said sentences in the fixed tables, and its entry in the voice guide (the guide test requires every change to be
  listed).
- **Assist mode and Review aloud, a sentence through Claude.** The edit tool both modes use (`review_mcp.edit`) takes
  one more field, the plan. It stages `<id>:plan`, and the read-back comes from the tray as for every other edit
  ("planned for Thursday", "its plan cleared"); nothing the model words is said as Factotum's own. Review mode's
  refusal sentence, which lists the fields a change may name, gains the word; that pinned sentence and the pinned
  tools list are updated on purpose.
- **Review aloud's fixed table is not extended** (C13). With sentences through Claude switched off, "plan it for
  Thursday" at a Review item is not understood, exactly as "make it due Friday" is not today.
- **Asking.** In Assist mode, "what's planned today", "what's planned tomorrow", "what's planned this week": one new
  view with a window, said as the other views are. If this proves awkward against the frozen pieces the builder may
  leave it out and say so; setting a plan by voice is the part the owner asked for.
- A database with no plans, and a session that never says "plan", behave word for word as before.
- If the stage's plan names a paid check of the sentence path, it runs on a copy under a stated ceiling of $0.50.

## 8. Constraints the builder inherits

From CLAUDE.md and the conventions, the ones this design leans on:

- `batches.apply` is the only write path and every batch can be undone.
- Never edited, never re-recorded: `tests/golden/`, `tests/frozen/`, `tests/js/`, `tests/review_parity.py`,
  `tests/review_said.py`, `factotum/aloud/turns.py`. `walk.py` imports no Review module.
- A decision on a Review item goes through `review_decide.plan`; only the server sets a tray row's `decides`.
- `app.js` is one function: no `const` used above its line, no code after a `//` on a line, new code under its own
  `// ` line outside the voice controller and never reading `aloud.`. A change to a glue statement needs its declared
  entry in `tests/test_aloud_page_parity.py`.
- The tab list is pinned in several tests (`test_stats_page.py`, `test_settings_nav.py`, `test_assist_page.py`,
  `test_public_page.py`, `test_search_edit_page.py`, `test_publish_routes.py`); `TABS`, `api.PAGE_TABS` and
  `index.html` change together.
- A new table changes the exact table-set pins (`test_holding_cards.py`, `test_handoff_schema.py`,
  `test_assist_schema.py`) and `_not_migrated`'s count.
- `/api` never answers 401, 403 or a redirect. The API never sweeps.
- Every fixed sentence lives in a table a forbidden-words test reads; "blocked" and "dependency" appear nowhere.
- Page work is built in a `.worktrees/` branch and looked at in a browser at desktop width and at 390 px, on a
  backup-API copy, with `--no-scheduler --no-claude`, before it is called done.
- No task's text, person's name or host name in a document, a test or a report.

## 9. Checks

- The whole suite green at each landed head, run in parallel, once.
- Stage 1: a test that a database with no plans answers every Review route and tool as recorded, and every reader of
  §5.3 byte for byte as now; a test that a passed plan leaves `due_class`, the score and every Stats panel as they
  were; the op's undo; the add line's `@` (a name with an address in it is untouched); the fade rule (a planned task
  neither fades nor is warned; clearing the plan restores both); the brief unchanged with no plans.
- Stage 2: the route's days against hand-built rows around midnight and around the zone's offset; the all-day end; a
  month with a 44-task day; the pop-up writes nothing (the `runs` and `changes` tables and `neighbours_seen_at` are as
  before after a look); the looks at desktop width and 390 px for all five zooms, on a copy of the owner's database.
- Stage 3: the guide test; a session with no plan said, word for word as before.

## 10. Cost and release

- No new Claude run kind. Voice edits use the existing `aloud-turn` budget.
- Google Calendar: one wide fetch a day beside the existing sweep.
- Three releases in order (stage 1, stage 2, stage 3), each with its SETUP §18 entry, deploy line, checks and back-out.
  Stage 1's and stage 2's tables are additive: backing out leaves them in place and unused.
- Stage 1 changes the connectors' tool descriptions and the planner skill: the skill zips are uploaded again by the
  owner.
- SPEC.md gains the planned day (§4, §5), the tab (§9) and the events table (§6); `docs/conventions/` gains the bullets
  with their tests; CLAUDE.md gains one line under "What exists".

## 11. Left open

- Suggesting a planned day (the owner wants it after some weeks of plans by hand).
- Stats on plans; the plan in the Notion mirror, in Search and in the planner's input.
- Looking back on finished tasks (deferred with this design).
- Talk on the Calendar tab.
- A shorter generated name for chips, if cut names prove hard to read in use.

## 12. Left to the builder

- Every name suggested here (`task_plans`, `plan`, `planned`, `<id>:plan`, `calendar_events`, `/api/calendar`,
  `factotum.calendar`, the two config keys) and the shape of the route's answer.
- How a `create` and its plan travel in one batch.
- The exact pixel sizes, the hover delay, the hour grid's scroll, keyboard keys on the tab (at least ← → and a key for
  Today, clear of the keys rows already use).
- Whether the pop-up's details come with the calendar's answer or from a second read.
- The fixed wording of new sentences, within the rules of §8, where this document does not give it.
- How each stage is cut into tasks.
