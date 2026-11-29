# The calendar's Edit menu, Talk on the Calendar tab, and the voice knowing the screen: design

Date: 2026-11-28. Follows `2026-11-28-calendar-and-planned-day-design.md` (released the same day). Everything here
was asked for or chosen by the owner on 2026-11-28 after using the released Calendar tab; the lead's own calls are
marked "(lead)".

## 1. Why

The Calendar tab is where the owner now looks ahead. Three things got in the way on the first evening:

- From a task's pop-up he could only finish it, plan it or open it. A due date or a reminder meant leaving the
  calendar.
- Talk was not offered on the tab, so he could not talk while looking at the days he was talking about.
- Month hid due dates and plans behind "+N more" on days full of events, and "+N more" did not say what it hid.

He also wants to say things to Talk that the voice's rules do not allow today: "I learned something new about the
____ task, change it to match", and "move everything I planned for Friday to Saturday and update what else is
affected".

## 2. Goals, non-goals, anti-goals

**Goals**

1. Change or add a due date (soft or hard), add a reminder, pin, snooze and drop from the calendar's pop-up.
2. Talk on the Calendar tab, knowing the days on screen and the day he selected.
3. Talk may stage changes on tasks he names, several in one sentence, read back by Factotum, never saved unasked.
4. Month and the strip above Week and 3 days show due dates and plans first and say what each overflow hides.
5. The Calendar tab sits between Today and Review; the header no longer shows the date.

**Non-goals**

- Removing or editing an existing reminder from the pop-up (the task's own page does that).
- Clearing a plan from the pop-up (D12 of the first design stands: the editor's Clear plan).
- The calendar following the voice's focus (offered, not chosen).
- A fixed phrase for the bulk plan move (a sentence to Claude does it).
- Reading a passed day by voice: the views look forward, as before.
- Any change to Review aloud: its fixed table, its recordings and its one-item rule are untouched.

**Anti-goals** (the design has failed if any happens)

- A change by voice is saved without an Apply, or is staged without Factotum itself naming the task and the change.
- A Review aloud turn's request, answer or spoken words differ by a character from before.
- A task's or an event's text is said in Factotum's own voice (an event's title is someone else's text).
- The pop-up loses one-click Done.

## 3. Decisions

Owner's (O) and the lead's (L).

| # | Decision |
|---|---|
| O1 | The pop-up's buttons are Done, Edit, Move plan… / Plan for…, Open. Done stays one click. |
| O2 | Edit opens a menu: Due date…, Reminder…, Pin to Top (Unpin), Snooze to tomorrow, Drop. |
| O3 | The Due row and the Reminder row are clickable and open the same forms; an undated task shows "Add a due date", a task with no waiting reminder "Add a reminder". |
| O4 | Lines in a Month cell and in the strip above Week and 3 days are ordered due dates, plans, events, then finished and created. |
| O5 | The overflow is typed: "+N due", "+N planned", "+N events", and "+N more" for finished and created together. A typed one lists that day's items of that kind in the pop-up frame (as a count does); "+N more" opens the Day view. |
| O6 | Talk is drawn on the Calendar tab. While a session talks there, "Not on a day yet" folds and the stack takes the right column. |
| O7 | A click on a day selects it (ringed) in Month, Week and 3 days. "This day" is the selected day, else a pinned pop-up's day, else Day view's day. |
| O8 | By voice: plan or move the focus to this day; ask what is due or planned this day; ask what is due or planned on screen; "what's on this day" also reads the day's events. |
| O9 | Both ways: fixed phrases on the server, and Claude is told the screen for freer sentences. |
| O10 | In Talk only, Claude may stage changes on up to 10 tasks it names in one sentence; everything is staged, read back by Factotum, and waits for Apply or undo. |
| O11 | The Calendar tab is second, between Today and Review. The date leaves the header. |
| O12 | One release at the end, made when built, reviewed and looked at; no further word needed. |
| L1 | Opening one form in the pop-up closes any other (the plan picker, the due form, the reminder form) and pins the pop-up. |
| L2 | The due form is the row's own (`softHardHtml`, `stageDue`): only a pressed Soft / Hard is sent, Remove due date only when it has one. |
| L3 | The reminder form is the row's own (`stageReminder`); its time starts at 09:00 on the pop-up's day when that day is after today, else tomorrow 09:00 as on a row. |
| L4 | Drop lets the pop-up go as Done does; Pin and Snooze leave it open and show what was staged. |
| L5 | Day view's cards share the pop-up's buttons, so they gain Edit and its forms under the card. |
| L6 | A hidden reminder line of the strip counts in "+N more". |
| L7 | The screen travels as one optional field `screen` of `POST /api/aloud/say`, sent only from the Calendar tab. Nothing is stored about the screen except on the live session's row for the turn's own tools (as built: on the Claude turn's own row, `aloud_turns.screen_json`, and kept as long as that row is). |
| L8 | A selected day that has passed: a plan is refused in the plan's own words (`plans.PAST`), a due move follows the rule "move it to <day>" has today, and an ask answers "That day has passed." A span that began before today is read from today. |
| L9 | The multi-task tool is new and separate (`assistant_edit`); `focus_edit` and its guard are not loosened. It refuses whole: one bad entry stages nothing. It is one act for "undo". |
| L10 | A file-only switch `assistant.edit_named` (on when absent, as the assistant itself is) turns O10 off. |
| L11 | Events are read from the stored `calendar_events` table (the Calendar tab's own), at most five named, each title quoted and cut as a stranger's text is. |

## 4. The page

### 4.1 The header and the tabs

- `index.html`: the `<small id="today-label">` element is removed, with the line of `app.js` that fills it.
- Tab order: Today, Calendar, Review, Chat, Search, Timeline, Projects, Stats, Log, Settings, in `index.html` and
  `api.PAGE_TABS`. The tests that state the order move on purpose.

### 4.2 Lines and the overflow (O4, O5, L6)

`calLines(day, pills, cap)` names kinds in the order due, planned, events, finished, created, and answers
`{named, more, hidden, counts}` where `hidden` is `{due, planned, events, rest}`: how many lines of each kind the cap
cut (`rest`: finished and created, and the strip's reminders). `more` stays the total.

A cell or a strip draws, after its named lines, one button per non-zero entry of `hidden`, in that order:

| Words (`CAL_WORD`) | Class | Click |
|---|---|---|
| `+{n} due` | the due colour (hard when any hidden due date is hard) | the list pop-up of that day's due tasks |
| `+{n} planned` | the planned colour | the list pop-up of that day's planned tasks |
| `+{n} events`, `+1 event` | the event colour | the list pop-up of that day's events |
| `+{n} more` | as today | the Day view of that day |

A typed overflow opens the same list a count opens (`data-cal-count="<kind>:<day>"`), so it lists every item of that
kind on that day, not only the hidden ones. The strip keeps its reminders after the due dates.

### 4.3 The pop-up (O1 to O3, L1 to L5)

An open task's buttons: `✓ Done` (left out once a Done or Drop is staged), `Edit ▾`, `Move plan…` / `Plan for…`,
`Open`. A closed task: `Open` only, and plain rows.

`Edit ▾` opens a menu inside the pop-up, under the buttons (`cal.pop.menu`), with `aria-expanded` on the button:

1. `Due date…` opens the due form in place.
2. `Reminder…` opens the reminder form in place.
3. `Pin to Top` / `Unpin` (`act(id, 'top')`).
4. `Snooze to tomorrow` (`act(id, 'snooze')`).
5. `Drop` (`act(id, 'drop')`), last.

Rows: the Due row's value and the Reminder row's value are buttons (`data-cal-due`, `data-cal-rem`) that open the same
forms. An open task with no due date gains a Due row "Add a due date"; one with no waiting reminder a Reminder row
"Add a reminder". "More ▾" on a cut row still opens the row; it is not part of the button.

The due form: a date box holding the task's due day as staged, Soft / Hard (the task's own pressed until one is
pressed), Set, Remove due date (only with a due date), Cancel. The reminder form: when, repeat, label, Add, Cancel. A
staged due date or reminder shows in its row with the staged mark. While a form is open the page holds its redraws as
it does for a row's form (`ui.dueOpen`, `ui.remOpen`), so what is typed stays.

On a phone or a touch screen the pop-up is the sheet it is today; the menu and the forms open inside it.

### 4.4 Selecting a day (O7)

`cal.pick` is the selected day on a desktop (the phone keeps `cal.sel`). A click on a Month cell's own space, or on a
Week or 3 days column's header beside its number or its strip's own space, selects that day; a second click on it
lets it go. The day's number still opens the Day view. A selected day is ringed and has `aria-pressed`. It is
forgotten when the span no longer holds it. Selecting sends nothing.

`calScreen()` (pure, outside the voice controller): `undefined` unless the Calendar tab is in front with no task page
over it and an answer is drawn; else `{from, to, day}` with `day` the first of: `cal.pick` (a phone: `cal.sel`) inside
the span, a pinned pop-up's day, the Day view's day, `null`.

### 4.5 Talk on the tab (O6)

Three edits of the frozen voice controller, each declared in `tests/test_aloud_page_parity.py` `EQUIVALENT` as the two
of the Stats tab were, each with the test that runs it:

1. `ALOUD_TALK_TABS` gains `'calendar'`.
2. `aloudTalk`: on the Calendar tab the task brought into focus is the pinned pop-up's task (`calTalkTask()`, a page
   function), and a row left open on another tab is not taken (as on Stats).
3. The one place a turn is sent adds `screen: calScreen()`. `JSON.stringify` drops `undefined`, so a turn sent off
   the Calendar tab is byte for byte as before.

While `body.assist-on` is set, "Not on a day yet" is drawn folded unless he unfolded it during this session
(`cal.talkFold`); his own fold choice comes back when the session ends. What the voice stages reaches the calendar
through the tray as any staged change does.

## 5. The voice

### 5.1 The screen in a turn (L7, L8)

`api.say_body` takes an optional `screen`: an object with `from` and `to` (ISO days, `from <= to`, at most 400 days
apart) and `day` (null, or an ISO day from `from` to `to`). Anything else is `SAY_ONE`, as for the other optional
fields. It is kept only for a spoken or typed turn of a session in Assist mode.

It travels `aloud_say` → `aloud_core.turn` → `assist.take` → `_T.screen` → `MatchState.screen`, and is written to the
live session's row (`aloud_sessions.screen_json`, an additive column; as built: the Claude turn's own row, `aloud_turns.screen_json`, because a column of `aloud_sessions` changes the row a start returns and the golden walk records it, and it stays as long as the turn's row does) when a sentence is handed to Claude, so the
turn's tools read the same value. A turn without the field clears it.

### 5.2 Fixed phrases (O8), Assist mode only

Screen-day words: "this day", "that day", "the day on screen". Screen-span words: "on screen", "the days on screen",
"these days".

- `<day>` takes a screen-day word, so "plan it for this day", "move it to this day", "later this day" and "I meant
  this day" work as their rows do today. With no selected day: "No day is selected on the calendar."
- `<window>` takes a screen-day word or a screen-span word: "what's due this day", "what's planned that day",
  "what's planned on screen", "what's due on screen". With no screen: "The calendar is not on the screen."
- "what's on this day" (the row "whats on <window>" with a screen-day word) answers the new view `day`; with any
  other window it answers `due` as today.

None of these words is tried in Review mode. Each new phrase has its entry in the voice guide. (As built: the words are fixed phrases only when the turn carries a screen; off the Calendar tab they reach Claude as before, so "The calendar is not on the screen." is reached only through the model's own view call, and the guide's screen entries run only in states that carry a screen.)

### 5.3 The view `day` (O8, L11)

One day's events, then its tasks: every open task due that day or planned that day (once each, due first), Later left
out and counted as the other views do. Its head names the events from the stored table when
`sources.calendar.enabled`: none says nothing of events; one to five are named, each "“title” at ten" or "“title”,
all day", in start order; more than five names five "and N more". An event's title goes through the helpers a
stranger's text goes through (quoted, cut, its own quote marks out), and the answer is marked as holding others'
words. Then "N due or planned that day." and the list, whose lines say due dates and plans as every list does.

### 5.4 Claude knows the screen (O9)

The Assist message gains `screen` (`from`, `to`, `day`) only when the turn has one, so a turn without it is the
message it is today. `prompts/assistant.md` gains its lines: what `screen` is, that "this day" is `screen.day` and
"on screen" the span, that the window words of 5.2 may be passed to a view, and that with no `screen.day` it asks
which day. The views resolve those words from the session's row.

### 5.5 Changes on named tasks (O10, L9, L10)

A new tool for a session in Assist mode, `assistant_edit`:

```json
{"edits": [{"task": 212, "changes": {"plan": "saturday", "why_now": "…"}}],
 "planned_on": "friday", "changes": {"plan": "saturday"}}
```

- `edits`: tasks by number (as built: each entry names its task by `name`, the words he used, or by `task`, a number Factotum gave, exactly one, and the server finds a named task among the open tasks), each with the fields `focus_edit` takes in Assist mode. `planned_on` with `changes`:
  every open task whose plan is that day gets those changes. Either or both; a task named twice is refused.
- At most 10 tasks in all. Every task must be open. Every value is checked exactly as `focus_edit` checks it
  (the same functions), a plan on the owner's day.
- All or nothing: one refusal stages nothing and is said as a fixed sentence that never repeats a value.
- The rows are written to the tray in one write, origin `assistant`, and noted as the session's own doing; the call
  is ONE act: "undo" takes every row of it back.
- One `assistant_edit` a turn. It does not need the tasks heard and does not move the focus. It is refused in Review
  mode, with the switch off, in a turn that read others' words where `focus_edit` would be refused (as built: refused for the rest of the talk once others' words reached Claude: a fetching tool's read, a task or view read whose result held a stranger's text, or any turn whose message carried `data`, which `focus_edit` is not behind, with the sentence "I can change tasks by name only at the start of a talk, before a task, a list or someone else's words come up. Close what is open, stop, tap Talk again, and say the change." (so a talk started with a task open is refused at once); refused in a turn that opened in Review mode; and refused after an add in the same turn), and from a turn
  that is no longer the newest.
- Factotum reads it back, in its own words, after whatever Claude said: one task "Staged for <name>: <changes>.";
  several "Staged for N tasks." then "<name>: <changes>." for the first four, "And N more, in the tray." beyond, and
  "Say apply to save them, or undo to take them back." A task's name is said as a list line says it.

Fixed sentences: "That is more than ten tasks. I can change ten at a time." · "No open task is planned for {day}." ·
"One of those tasks is not open, so nothing was staged." · "Changing tasks by name is switched off." · "A task was
named twice, so nothing was staged."

`prompts/assistant.md` gains its lines: when to use `assistant_edit` (a task he names that is not the focus; several
tasks at once), that it finds a named task with the read tools first and asks when two fit (as built: Factotum finds the task, not the model: each entry names its task by `name`, the words he used, or by `task`, a number Factotum gave; "Do not look a task up before `assistant_edit`: pass his words in `name` and Factotum finds it; when it says more than one fits, ask him for more of the name in one sentence."; the server's sentences are "No open task has that name, so nothing was staged." and "More than one open task has that name, so nothing was staged. Say more of its name."), that it never applies,
and that the focus rule of `focus_edit` is unchanged.

## 6. Approaches considered

- **The pop-up's actions.** (a) Edit replaces Done; (b) Done kept, Edit beside it; (c) Done, Edit, Open with the plan
  inside Edit. Chosen: (b), with the rows clickable too. (a) and (c) each make a daily action two clicks.
- **The screen's way to the server.** (a) a field on each turn; (b) a route the calendar calls when the view changes;
  (c) Claude only, told in the prompt. Chosen: (a) with Claude told too. (b) cannot know which device talks without
  reading the voice's state, and stores a screen that goes stale; (c) makes every such sentence a paid run.
- **Changes beyond the focus.** (a) a new bounded tool, staged and read back; (b) only a bulk plan move; (c) leave
  the rule and use Chat. Chosen: (a). Loosening `focus_edit` itself was dropped by the lead: Review aloud shares it.

## 7. Tests, checks and the release

- Every Review pin holds: the said recording, the golden walk, the frozen page scripts, `turns.py`, the connector's
  and the skill's listings. Pins that move on purpose are listed in the plan with their reason.
- The page is looked at in a browser on a backup-API copy at desktop width and 390 px: the pop-up's menu and both
  forms, a selected day, Month's and the strip's overflow, the tab order, the header, Talk's button and the folded
  panel.
- One paid check by the lead on a copy, ceiling $1.00 in all: a plan for "this day", "what's on this day", a named
  task changed, and Friday's plans moved to Saturday.
- One release: merge and restart as one guarded step with a backup first. No data changes; one additive column.
  The back-out is the previous commit.

## 8. Left open

- The calendar following the voice's focus.
- A fixed phrase for the bulk plan move, if the sentence to Claude proves slow in use.
- Reading a passed day by voice.
- Removing a reminder from the pop-up.
