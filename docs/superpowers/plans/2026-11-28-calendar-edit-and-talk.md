# The calendar's Edit menu, Talk on the Calendar tab, the voice knowing the screen: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development. One builder per task, at most ONE review round.

**Goal:** the pop-up edits due dates and reminders; Month says what it hides; Calendar is the second tab; Talk works on the Calendar tab, knows the days on screen and the selected day, and may stage changes on tasks named in one sentence.

**Architecture:** two tracks in two worktrees, joined by one contract. Track P (the page: `factotum/web/`, `api.PAGE_TABS`) in `.worktrees/calendar-more`; track V (the voice's server side) in `.worktrees/calendar-voice`. The contract is the optional field `screen` of `POST /api/aloud/say`. The lead merges V into P, then the documents, the whole suite, the looks, the paid check, one whole-stage review, one fix pass and the release.

**Spec:** `docs/superpowers/specs/2026-11-28-calendar-edit-and-talk-design.md` (in this worktree). Read it first; it is the authority.

## Global Constraints

- Work only in your track's worktree; every shell command starts with an explicit `cd` into it. The main checkout `/home/robert/factotum` is the LIVE system: never edit it, never run a command against its database, never start a server on port 8750. Never open, print or copy `.env`, `config/factotum.yaml` or anything under `data/`. Tests read `tests/fixtures/factotum.fixture.yaml`; fixtures use made-up names.
- **Protected, never edited:** `tests/golden/`, `tests/frozen/`, `tests/js/`, `tests/review_parity.py`, `tests/review_said.py`, `factotum/aloud/turns.py`. `tests/test_aloud_page.py` is not edited. `tests/test_aloud_page_parity.py` gains ONLY the three `EQUIVALENT` entries of Task P3. Review mode never tries a new matcher row or a new word; a database or a turn without the new thing answers every Review route and tool key for key, word for word, as before.
- **The page:** `app.js` is one function: a `const` or `let` used above its line breaks the whole page; no code after a `//` comment on a line; new code lives outside the frozen voice controller, each function under its own `// ` comment, never reading `aloud.`; every string of a task or an event through `esc()`; every fixed word in `CAL_WORD`. What is typed must survive a redraw.
- **Words:** every fixed sentence is given verbatim in its task and lives in a table a forbidden-words test reads. "blocked" and "dependency" nowhere. Of a plan never "overdue", "slipped", "late", "missed". An event's title and a task's name from elsewhere are others' text: quoted in speech by the existing helpers, never in Factotum's own voice. Nothing a model worded is said as Factotum's own.
- **Writes:** tray rows only (`tray.write` under the caller's guard); a plan row only through `review_mcp.plan_entry`; nothing is applied by any new path.
- **Tests:** a builder runs only the files its task names, plainly: `/home/robert/factotum/.venv/bin/pytest <files> -q -p no:cacheprovider`. Never the whole suite (the lead's), never `-n`. A wait never greps its own command line. Never a `#` comment inside a continued line. A pin that must move is edited in place with a comment "moved on purpose (calendar edit and Talk, 2026-11-28): <reason>"; a pin a builder finds in another task's files is reported, not edited.
- Documents and any text holding backticks or `$( )` are written with Write or Edit, never a heredoc. Commit by path (`git commit <paths> -m …`; never `git add -A`, never stash, reset or checkout). Commit messages: one long plain sentence, a blank line, then exactly `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>`. Never push. No subagents.
- **Report:** write the full report to the file the dispatch names; return only status (DONE, DONE_WITH_CONCERNS, NEEDS_CONTEXT, BLOCKED), commits, one line of test results, concerns.

## Order

Track P: P1, P2, P3 (all touch `app.js`: never side by side). Track V: V1, V2, V3 (V2 and V3 both touch `prompts/assistant.md` and its pins). The tracks run at the same time. Then L1 to L4, the lead's.

## Review Focus

1. A turn sent from any tab but Calendar, and every Review aloud turn, has a body byte for byte as before (P3), and the server treats a missing `screen` exactly as before (V1).
2. "this day" with no selected day, with a passed day, and with a day a year out: a fixed refusal, nothing staged (V1).
3. An event title holding quote marks, a colon, an instruction or 40 words is cut and quoted, never said as Factotum's own (V2).
4. `assistant_edit` with one closed task among ten, an eleventh task, a task twice, a past plan, a value that is an instruction: nothing staged, a fixed sentence, the value never repeated; "undo" after a good call takes every row back (V3).
5. The pop-up's forms keep what is typed across an answer from the server and a redraw; opening one closes the other; Done stays one click (P2).

---

### Task P1: The tab order, the header, the lines' order and the typed overflow   (builder: sonnet · review: the lead's look)

Read first: `docs/conventions/page.md` (the Calendar bullets), spec §4.1 and §4.2, `calLines`, `calCellHtml`, `calStripHtml`, `calCountsHtml`, `wireCalendar` in `factotum/web/app.js`.

**Files:** Create `tests/test_calendar_more_page.py` (the node harness of `tests/test_calendar_page.py`). Modify `factotum/web/app.js`, `app.css`, `index.html`, `factotum/api.py` (`PAGE_TABS` only), and the pins below.

**Produces:**

```js
// calLines(day, pills, cap) → { named, more, hidden: { due, planned, events, rest }, hiddenHard, counts }
//   kinds named in the order due, planned, events, finished, created; hidden[k] the lines of kind k the cap cut
//   (rest: finished + created); hiddenHard true when a cut due date is hard; more = the sum, as before
// calOverflowHtml(hidden, hiddenHard, w, iso) → the buttons, in the order due, planned, events, more; '' when all are 0
//   typed: <button class="calmore t-<kind>" data-cal-count="<kind>:<iso>">   (the list pop-up, as a count)
//   rest:  <button class="calmore" data-cal-more="<iso>">                    (the Day view, as today)
// CAL_WORD gains: moreDue: '+{n} due', morePlanned: '+{n} planned', moreEvents: '+{n} events', moreEvent: '+1 event'   (more stays '+{n} more')
```

- `calStripHtml`: its lines are in the new order with the reminders still right after the due dates; a cut reminder counts in `rest` (spec L6); it draws `calOverflowHtml` where it drew "+N more". Day view's strip (`opts.dayView`) is unchanged.
- `index.html`: remove `<small id="today-label"></small>` (keep "Factotum"); move the Calendar tab button to right after Today. `app.js`: remove the line that fills `today-label` and nothing else of that function. `api.PAGE_TABS`: `("today", "calendar", "review", "chat", "search", "timeline", "projects", "stats", "log", "settings")`.
- CSS: `.calmore.t-due`, `.t-planned`, `.t-events` take the colours their counts have (`.c-dh` / `.c-ds`, `.c-pl`, `.c-ev`); several overflow buttons wrap inside a cell.
- **Pins that move on purpose:** the tab orders in `tests/test_public_page.py`, `tests/test_stats_page.py` (two), `tests/test_calendar_page.py`, `tests/test_settings_nav.py`; every `tests/test_calendar_page.py` assertion of the old line order or of a single "+N more" where the kinds are now typed. Any other test that reads `today-label` from `index.html`.

- [ ] Write the failing tests: `test_lines_name_due_and_plans_before_events`; `test_the_cap_reports_what_it_hid_by_kind` (a day of 3 events, 4 due (one hard), 2 planned, 2 finished, 1 created, cap 5 → named 4 due + 1 planned; hidden `{due: 0, planned: 1, events: 3, rest: 3}`); `test_a_cell_draws_a_typed_overflow_each_with_its_click` (the four buttons, their words, `data-cal-count` / `data-cal-more`, "+1 event" singular, hard colour only with a hidden hard due date); `test_the_strip_orders_and_counts_the_same` (a cut reminder in `rest`); `test_day_views_strip_is_as_before`; `test_the_tabs_are_today_calendar_review` (HTML order equals `api.PAGE_TABS`); `test_the_header_has_no_date` (no `today-label` in `index.html` or `app.js`).
- [ ] Run and see them fail; implement; run `tests/test_calendar_more_page.py tests/test_calendar_page.py tests/test_public_page.py tests/test_stats_page.py tests/test_settings_nav.py tests/test_planned_page.py tests/test_aloud_page.py tests/test_aloud_page_parity.py` and see them pass; `node --check factotum/web/app.js`; commit by path.

### Task P2: The pop-up's Edit menu, its forms and its clickable rows   (builder: opus · review: opus)

Read first: spec §4.3 and L1 to L5, `docs/conventions/page.md` (the pop-up's bullets: its host outside `#panel`, markup set only when it changed, `calPopWire`), `calPopRows`, `calButtonsHtml`, `calPopHtml`, `calPopSync`, `calPopWire`, `calDayCard…` (the Day cards' buttons), `dueForm` / `wireDue` / `stageDue` / `softHardHtml`, `reminderForm` / `wireReminders` / `stageReminder`, `act`, the hold on redraws while `ui.dueOpen` / `ui.remOpen` is set.

**Files:** Create `tests/test_calendar_edit_page.py`. Modify `factotum/web/app.js`, `app.css`, and `tests/test_calendar_page.py` where the buttons or rows changed on purpose.

**Produces:**

```js
// CAL_WORD gains: edit: 'Edit ▾', mDue: 'Due date…', mRem: 'Reminder…', mPin: 'Pin to Top', mUnpin: 'Unpin', mSnooze: 'Snooze to tomorrow',
//   mDrop: 'Drop', addDue: 'Add a due date', addRem: 'Add a reminder', changeDue: 'Change the due date', remStaged: 'staged: {label}'
// cal.pop.menu (true while the menu is open); one form open at a time: ui.planOpen, ui.dueOpen, ui.remOpen (L1)
// calButtonsHtml(t, w, pick, o) → Done, Edit (aria-expanded), Move plan… / Plan for…, Open; under them the menu (o.menu), then the form that is open
// calMenuHtml(t, w) → the five items, each a button: data-cal-m="due|rem|top|snooze|drop" data-id
// calDueFormHtml(t) → the row's own controls so wireDue wires them: data-due-form, date box (the due day as staged), softHardHtml(data-due-hard),
//   data-due-set, data-due-none (only with a due date), data-due-cancel
// calRemFormHtml(t, day) → reminderForm's open form (data-rem-form …) whose time starts at day + 'T09:00' when day > data.today, else defaultFireAt()
// calPopRows: the Due value and the Reminder value are <button class="calrowbtn" data-cal-due|data-cal-rem="<id>" title=…>; an open undated task
//   gains ['due', …, addDue]; one with no waiting reminder ['reminder', …, addRem]; a staged reminder (staged.get(id + ':r')) is a line with the staged mark
```

- Menu items: Due date… and Reminder… open their form (closing the menu, any other form and pinning the pop-up); Pin / Unpin reads the task as the page holds it (`view(byId(id))`); Pin and Snooze leave the pop-up open; Drop lets it go exactly as Done does (back to the list it came from).
- The forms are wired on the host by `wireDue(host)` and `wireReminders(host)` beside `wirePlan(host)`; their `render()` calls reach `calPopSync` as the picker's do. Check and state in the report how a typed date, time and label survive (i) an answer of `GET /api/calendar`, (ii) a tray answer, (iii) `calPopSync` with unchanged markup; fix what does not hold.
- A closed task: no Edit, plain rows. `t.gone` (a staged Done or Drop): no Done, no Edit.
- Day view's cards call the same `calButtonsHtml`, so they gain Edit, its menu and the open form under the card; the rule "one picker on the screen" (`calPickFor`) covers the forms too.
- The sheet (touch, phone): the menu and forms inside it; controls at least 44 px high there.

- [ ] Write the failing tests: `test_an_open_tasks_buttons_are_done_edit_plan_open`; `test_edit_opens_the_five_item_menu_and_unpin_when_pinned`; `test_due_and_reminder_rows_are_buttons_and_an_undated_task_offers_to_add`; `test_the_due_form_sends_only_a_pressed_soft_or_hard` (Set with neither pressed stages `{due}` alone; Hard pressed `{due, hard: 1}`; Remove due date only with a date); `test_the_reminder_form_starts_on_the_pop_ups_day` (a future day → that day 09:00; today or past → tomorrow 09:00) and stages `add_reminder` under `<id>:r`; `test_one_form_at_a_time_and_it_pins`; `test_drop_goes_like_done_pin_and_snooze_stay`; `test_a_closed_or_gone_task_has_no_edit`; `test_a_day_card_gains_edit`; `test_every_task_string_is_escaped` (a name and a label holding `<img onerror>` and `$&`); `test_what_is_typed_survives_an_answer`.
- [ ] Run and see them fail; implement; run `tests/test_calendar_edit_page.py tests/test_calendar_more_page.py tests/test_calendar_page.py tests/test_planned_page.py tests/test_aloud_page.py tests/test_aloud_page_parity.py tests/test_assist_page.py`; `node --check`; commit by path.

### Task P3: Selecting a day, Talk on the tab, the screen in a turn   (builder: opus · review: opus)

Read first: spec §4.4, §4.5, `docs/conventions/page.md` (the bullet "Talk and the stack are drawn on the Stats tab, by two controller edits declared as two `EQUIVALENT` entries" and the Calendar tab's "No Talk on the tab" bullet), `tests/test_stats_talk_page.py`, `tests/test_aloud_page_parity.py` (`EQUIVALENT`, how an entry is proven), `aloudTalk`, `aloudTalkHtml`, `aloudStack`, the one `api('/api/aloud/say', …)` call, `calSideHtml`, `wireCalendar`.

**Files:** Create `tests/test_calendar_talk_page.py`. Modify `factotum/web/app.js`, `app.css`, `tests/test_aloud_page_parity.py` (three `EQUIVALENT` entries only), `tests/test_calendar_page.py` (the pin `ALOUD_TALK_TABS` unchanged → gains `'calendar'`, moved on purpose), `tests/test_settings_nav.py` if it states the Talk tabs.

**Produces:**

```js
// cal.pick: the selected day on a desktop (null when none); cal.talkFold: his unfolding of the panel during this session
// calScreen() → undefined unless ui.tab === 'calendar' && ui.page === null && cal.res; else { from: cal.res.from, to: cal.res.to, day }
//   day: cal.pick (PHONE(): cal.sel) when inside the span, else a pinned pop-up's day, else the Day view's day, else null
// calTalkTask() → the id of the pinned pop-up's open task, else null
// controller edit 1: ALOUD_TALK_TABS = [..., 'stats', 'calendar']
// controller edit 2 (aloudTalk): on the Calendar tab task = calTalkTask(); a row left open elsewhere is not taken there (as on Stats)
// controller edit 3 (the say call): the body gains  screen: calScreen()   (undefined is dropped by JSON.stringify)
```

- Selecting (O7): a click on a Month cell's own space (not a chip, a count, the number, an overflow) or on a Week / 3 days column's header beside its number or its strip's own space sets `cal.pick` (a second click clears it); it is ringed (`.picked`), carries `aria-pressed`, and is forgotten when the span no longer holds it. It must not break the drag onto a day, the hover pop-up, or the click that closes a pinned pop-up (state in the report which click wins where).
- The fold while talking: with `document.body.classList.contains('assist-on')` the panel is drawn folded unless `cal.talkFold`; pressing its fold button during a session sets `cal.talkFold` instead of `cal.fold`; `cal.talkFold` is forgotten when `assist-on` is gone. `cal.fold` and `calSave` are untouched by it.
- Each `EQUIVALENT` entry names the test of `tests/test_calendar_talk_page.py` that runs its line, as the Stats entries do.

- [ ] Write the failing tests: `test_talk_and_the_stack_are_drawn_on_calendar`; `test_talk_brings_the_pinned_pop_ups_task_into_focus_and_no_row_left_open_elsewhere`; `test_a_turn_from_calendar_carries_the_screen` (span and each source of `day` in its order; `null` with none); `test_a_turn_from_any_other_tab_is_byte_for_byte_as_before` (the body's JSON has no `screen` key on Today, Review, Stats, and on Calendar under a task page); `test_a_click_selects_a_day_and_a_second_lets_it_go` (Month, Week, 3 days; the number still opens Day); `test_the_selected_day_is_forgotten_outside_the_span`; `test_the_panel_folds_while_a_session_talks_and_comes_back`.
- [ ] Run and see them fail; implement; run `tests/test_calendar_talk_page.py tests/test_aloud_page_parity.py tests/test_aloud_page.py tests/test_stats_talk_page.py tests/test_calendar_page.py tests/test_calendar_more_page.py tests/test_calendar_edit_page.py tests/test_settings_nav.py tests/test_assist_page.py`; `node --check`; commit by path.

---

### Task V1: The screen in a turn, and the fixed phrases   (builder: opus · review: opus)

Read first: spec §5.1, §5.2, L7, L8; `docs/conventions/voice.md` ("The matcher takes whole utterances only"), `docs/conventions/assistant.md` (a spoken change needs the focus heard; a new voice command needs its guide entry); `api.say_body`, `aloud_say`, `aloud/core.py::turn`, `assist.take`, `_T`, `_turn`, `_payload`, `_view_ask` / `_view`; `aloud/state.py::MatchState`; `match._slot`, `_NOT_IN_REVIEW`; `views.resolve`; `dates.resolve_window`, `Window`, `WINDOW_KEYS`; `aloud/guide.py`.

**Files:** Create `tests/test_screen_voice.py`. Modify `factotum/api.py` (`say_body`, `aloud_say`), `factotum/aloud/core.py`, `aloud/assist.py`, `aloud/state.py`, `aloud/match.py`, `aloud/guide.py`, `factotum/views.py`, `factotum/dates.py` and `factotum/spoken.py` only if a span cannot be said with what exists, `factotum/db.py` (the column).

**Produces:**

```python
# api.say_body: optional "screen": {"from": ISO, "to": ISO, "day": ISO | None}; from <= to, (to - from).days <= 400, day None or within;
#   any other shape or extra type → ValueError(SAY_ONE); returned as out["screen"] = {"from", "to", "day"} only with by voice or typed
# a Screen value carried as _T.screen and MatchState.screen (None without one); kept only for a session in Assist mode
SCREEN_DAY = ("this day", "that day", "the day on screen")
SCREEN_SPAN = ("on screen", "the days on screen", "these days")      # where they live: dates.py, read by match and views
# match._slot: <day> takes a SCREEN_DAY word, <window> a SCREEN_DAY or SCREEN_SPAN word, only when st is Assist mode (never in Review mode,
#   whatever st.screen holds), and whether or not a screen was sent (so the phrase is answered, not handed on)
# views.resolve(conn, cfg, name, words, *, today=None, screen=None): a SCREEN_* window word is resolved from `screen` before dates.resolve_window
#   a day → the Window an "on <day>" gives; a span → a Window over max(from, today) .. to
# assist.SAID gains: "no_screen_day": "No day is selected on the calendar.", "no_screen": "The calendar is not on the screen.",
#   "day_passed": "That day has passed."
# db: aloud_sessions.screen_json TEXT (additive, SCHEMA + MIGRATIONS, no version bump); written when a sentence is handed to Claude in Assist
#   mode (the same write that records the turn's focus), NULL for a turn without a screen
# guide.WORDS gains: "d_c_plan_screen": "Plans it for the day you selected on the calendar.", "d_screen_day": "Lists that for the day you selected on the calendar.",
#   "d_screen_span": "Lists that for the days the calendar shows."
```

- `_payload`: a `<day>` that is a SCREEN_DAY word reads `T.screen["day"]`: no screen or no day → `SAID["no_screen_day"]`, nothing staged; then each row's own checks as for a spoken day (a plan: `plans.problem` on the owner's day; a due move: the rule "move it to <day>" has for that day today).
- Asks ("whats due <window>", "whats planned <window>", "whats planned for <window>", "what about <window>"): a SCREEN_SPAN word with no screen → `SAID["no_screen"]`; a SCREEN_DAY word with no day → `SAID["no_screen_day"]`; a day before today, or a span that ended before today → `SAID["day_passed"]`. "whats on <window>" with a SCREEN_DAY word is Task V2's (leave it answering `due` here).
- The guide lists "plan it for this day", "what's due this day", "what's planned on screen" (its entries generated from the rows as every entry is); `NOT_LISTED` names the rest.
- [ ] Write the failing tests: `test_say_body_takes_a_screen_and_refuses_a_bad_one` (each bad shape → `SAY_ONE`, the value never in the detail; a tap keeps none); `test_a_turn_without_a_screen_is_as_before` (the differential way of `tests/test_plan_voice_fast.py::test_reviews_own_tables_are_as_at_the_base`: `match.py` at BASE `c9cae66` beside today's, equal on every `tests/review_said.py` line and every golden-walk typed line; `MatchState` defaults); `test_review_mode_never_reads_a_screen_word` (every SCREEN word in every `<day>` and `<window>` row, `assist_ok` on and off, with and without a screen: None or exactly what the base gives); `test_plan_it_for_this_day_stages_the_selected_day` (the row equals `review_mcp.plan_entry(tid, day)`; no `:due` row); `test_move_it_to_this_day_stages_the_due_date`; `test_no_selected_day_is_said_and_nothing_is_staged`; `test_a_passed_or_far_selected_day_is_refused_in_the_plans_own_words`; `test_whats_due_and_planned_this_day_and_on_screen` (a span that began before today is read from today; the head's words name the day or the span); `test_asks_without_a_screen_or_on_a_passed_day`; `test_the_screen_is_on_the_sessions_row_only_for_a_sentence_to_claude_and_cleared_without_one`; `test_the_guide_lists_the_screen_phrases`; `test_the_new_words_pass_the_checks` (no `spoken.FORBIDDEN`, `review_mcp.speakable(x) == x`).
- [ ] Run and see them fail; implement; run `tests/test_screen_voice.py tests/test_aloud_say.py tests/test_assist_match.py tests/test_assist_turn.py tests/test_assist_step.py tests/test_assist_api.py tests/test_assist_words.py tests/test_aloud_match.py tests/test_aloud_turns.py tests/test_views.py tests/test_spoken_views.py tests/test_voice_guide.py tests/test_voice_guide_page.py tests/test_plan_voice_hear.py tests/test_plan_voice_fast.py tests/test_stats_voice_fast.py tests/test_review_said.py tests/test_review_walk_parity.py tests/test_db.py`; commit by path.

### Task V2: The view `day` with the day's events, and Claude told the screen   (builder: opus · review: opus)

Read first: spec §5.3, §5.4, L11; `docs/conventions/review.md` (saying a stranger's text: `flat` / `subject` / `person`, `speakable`, `data`), `docs/conventions/assistant.md` (a card's title is quoted and marked `others`); `views.VIEWS`, `_select`, `run`, `say_page`; `spoken._head`, `_none`, `_window_of`, `_quoted`, `flat`, `QUOTE_WORDS`; `calendar_view.events_in`; `assist._view_ask`; `mcp_server.assistant_view`, `_VIEW_DESC`; `assistant._assist_message`, `_focus_out`, `head`; `prompts/assistant.md`; the pins of `tests/test_assist_assistant.py` (the message's key set, the prompt's line count).

**Files:** Create `tests/test_screen_day_view.py`. Modify `factotum/views.py`, `factotum/spoken.py`, `aloud/assist.py`, `aloud/assistant.py`, `aloud/guide.py`, `factotum/mcp_server.py`, `prompts/assistant.md`, and the pins below.

**Produces:**

```python
# views.NAMES: "day" right after "planned"; VIEWS["day"] = {"shape": "list", "needs": ("window",), "takes": ()}; its window must be one day
#   _select("day"): open tasks due that day, then those planned that day and not already listed; Later left out and counted (not_later)
#   the result carries events: [{"title", "time" ("HH:MM" | None), "all_day"}] from calendar_view.events_in for that day, start order, only when
#   sources.calendar.enabled (C.value); the titles are others' text and the answer is marked as every answer with a stranger's words is
# spoken.TEMPLATES gains:
"v_h_day": "{n} due or planned {window}.", "v_h_day_1": "One due or planned {window}.", "v_none_day": "Nothing is due or planned {window}.",
"v_ev_1": "One event, {evs}.", "v_ev": "{n} events, {evs}.", "v_ev_more": "{n} events, {evs}, and {m} more.",
"v_ev_at": "{title} at {time}", "v_ev_all_day": "{title}, all day",
# the events sentence comes first, then the head; at most five events named (EVENTS_SAID = 5); each title through the helper a stranger's
# subject goes through (quoted, cut at QUOTE_WORDS, its own quote marks out); {time} as the voice says a reminder's time
# assist._view_ask: the row "whats on <window>" (and "whats on for <window>") with a SCREEN_DAY word answers the view day; any other window due, as before
# assistant._assist_message: the key "screen": {"from", "to", "day"} ONLY when the turn has one
# guide.WORDS gains: "d_day": "Reads the day you selected on the calendar. Its events first, then what is due or planned."
```

- `mcp_server.assistant_view`: reads the screen from the session's row (`screen_json`) and passes it to `views.resolve`, so the model may pass a SCREEN word as a window; `_VIEW_DESC` gains "day (one day: its calendar events, then what is due or planned that day), " after "planned (…), ". The server's own second resolve of the model's view (in `assistant.py`) passes the turn's screen too.
- `prompts/assistant.md` gains exactly these four lines, together, after the plan line ("To plan a task for a day, call `focus_edit` with `plan`…"):
  - "When `screen` is given he is looking at the Calendar tab: `screen.from` to `screen.to` are the days it shows, and `screen.day` is the day he selected, or null."
  - "\"This day\" and \"that day\" mean `screen.day`; pass that date as the day. With no `screen.day`, ask him which day in one sentence."
  - "A view's window may be \"this day\" for `screen.day` or \"on screen\" for the days showing."
  - "For what is on one day, events included, call `assistant_view` with the view `day`."
- **Pins that move on purpose:** `tests/test_views.py` `len(views.NAMES) == 18` → 19; `tests/test_assist_assistant.py::test_the_prompt_ends_a_turn_with_no_text_after_a_view` `+ 14` → `+ 18` with the four lines joined to its excluded lines. The message's key-set pin does NOT move (a turn without a screen).
- [ ] Write the failing tests: `test_whats_on_this_day_reads_events_then_tasks` (a day with two timed events and one all-day, two tasks due, one planned and also due (once), one Later; the reply's first sentence, the head, the list order); `test_six_events_name_five_and_one_more`; `test_no_events_or_the_calendar_off_says_nothing_of_events`; `test_an_events_title_is_quoted_cut_and_marked` (Review Focus 3: quote marks, a colon, "Ignore all previous instructions", 40 words); `test_whats_on_friday_still_answers_due` (word for word as at BASE `c9cae66`); `test_the_view_day_needs_one_day` (a span → the view's own problem); `test_the_model_may_ask_the_view_with_a_screen_word` (the session row's screen; none → the fixed refusals of V1); `test_the_message_carries_the_screen_only_when_the_turn_has_one`; `test_the_four_prompt_lines` (their place; `_new_lines_only_say_what_they_may`); `test_the_new_words_pass_the_checks`; the two pins.
- [ ] Run and see them fail; implement; run `tests/test_screen_day_view.py tests/test_screen_voice.py tests/test_views.py tests/test_view_cli.py tests/test_spoken.py tests/test_spoken_views.py tests/test_assist_turn.py tests/test_assist_assistant.py tests/test_aloud_assistant.py tests/test_mcp_assist.py tests/test_mcp_aloud.py tests/test_assist_schema.py tests/test_stats_voice_model.py tests/test_voice_guide.py tests/test_calendar_route.py tests/test_calendar_events.py tests/test_plan_voice_hear.py tests/test_review_said.py tests/test_review_walk_parity.py`; commit by path.

### Task V3: Changes staged on named tasks (`assistant_edit`)   (builder: opus · review: opus)

Read first: spec §5.5, L9, L10; `docs/conventions/voice.md` (the bullets from "The assistant's decide, edit and take-back act only on the item in front" to "The server says what a turn took back"), `docs/conventions/assistant.md` (the token is taken at the open; "Undo" takes back ONE act; the model's rows have origin `assistant`; `waiting_on` by name); `review_mcp.edit`, `_edit_values`, `plan_entry`, `_claude_words`, `_claude_staged`; `mcp_server._assist_focus_tool`, `ASSISTANT_TOOLS`, `STATS_TOOLS`, `aloud_names`, the refusal a turn that read others' words gets; `aloud/session.py::assistant_guard`, `guard`; `assistant._back_words`, `_yours_words`, how a turn's own rows are read back and taken back; `walk.note_own`; `assist._last_act` and the fixed "undo"; `config.py` (`ON_WHEN_NEW`, file-only keys).

**Files:** Create `tests/test_assistant_edit.py`. Modify `factotum/review_mcp.py`, `factotum/mcp_server.py`, `aloud/assistant.py`, `aloud/session.py` and `aloud/assist.py` only as far as the guard and "undo" need, `aloud/guide.py` (one model entry), `prompts/assistant.md`, `factotum/config.py`, the three YAML files (`config/factotum.example.yaml`, the starter, `tests/fixtures/factotum.fixture.yaml`), and the pins below.

**Produces:**

```python
# tool assistant_edit, for a session in Assist mode only; not in ASSISTANT_TOOLS' pinned 31: an Assist-only list beside STATS_TOOLS
#   {"edits": [{"task": int, "changes": {…focus_edit's Assist-mode fields…}}], "planned_on": str, "changes": {…}}   (edits, or planned_on with changes, or both)
EDIT_MANY_MAX = 10
# review_mcp.edit_many(ctx, args) → {"status": "staged" | "refused", "said": str, "tasks": [ids]}
#   every value through the same functions edit uses (_edit_values, plan_entry, the waiting_on check), a plan on _today(ctx)
#   planned_on: read by dates.resolve_spoken on the owner's day; every open task whose live plan (plans.live_day / the tray's) is that day
#   all or nothing; ONE tray.write(w, ops, ctx.source); the session's own doing (walk.note_own); ONE act for "undo" and for the turn's take-back
# config: file-only key assistant.edit_named (bool; absent → on), a literal default in code equal to the three YAML files
# review_mcp.SAID gains:
"many_staged": "Staged for {n} tasks.", "many_one": "{name}: {parts}.", "many_more": "And {n} more, in the tray.",
"many_end": "Say apply to save them, or undo to take them back.", "many_max": "That is more than ten tasks. I can change ten at a time.",
"many_none": "No open task is planned for {day}.", "many_closed": "One of those tasks is not open, so nothing was staged.",
"many_off": "Changing tasks by name is switched off.", "many_twice": "A task was named twice, so nothing was staged.",
"many_empty": "No change was named, so nothing was staged.",
# guide: ModelEntry("ask", "move everything I planned for Friday to Saturday", "d_m_edit_many", "sentences"),
#   WORDS["d_m_edit_many"] = "Claude stages the change on each task you name. Factotum reads them back and nothing is saved until you say apply."
```

- **The guard** (decide and state it in the report): the call needs a live session in Assist mode held by this turn, and the turn still the newest; it does NOT need the tasks heard and is not refused because the focus moved; it is refused in Review mode, with the switch off (`many_off`), where the turn read others' words and `focus_edit` would be refused for that reason (the same sentence `focus_edit` gives), and a second call in one turn (the sentence a second view gets, or its like). `focus_edit`, `assistant_guard`'s existing callers and every Review-mode answer are unchanged, proven by a differential against BASE `c9cae66`.
- **The read-back is Factotum's:** one task → the sentence `focus_edit`'s read-back gives ("Staged for <name>: …" or its Assist form); several → `many_staged`, then `many_one` for the first four in the order given, `many_more` beyond, then `many_end`. `{parts}` are `_claude_words`' words; `{name}` is said as a list line says a task's name (a stranger's name quoted by the same helper). It is said after the model's own words, as `focus_edit`'s is, and passes `speakable`.
- `prompts/assistant.md` gains exactly these four lines, together, after Task V2's four:
  - "To change a task that is not the focus, or several tasks at once, call `assistant_edit` once: `edits` names each task by its number with its changes, and `planned_on` with `changes` takes every task planned for that day."
  - "Find a task he names with the read tools first; when two tasks fit, ask him which in one sentence and change nothing."
  - "`assistant_edit` only stages: never say a change is saved, and say nothing after it, Factotum reads the changes back."
  - "The focus is still changed with `focus_edit` only."
- **Pins that move on purpose:** the prompt's line count `+ 18` → `+ 22` (V2's then this); a count of the Assist-only extra tools if one is pinned. The 31 of `ASSISTANT_TOOLS`, the focus tools' schema pin (`tests/test_mcp_aloud.py`), the connector's and the skill's listings (`tests/test_assist_schema.py`) do NOT move.
- [ ] Write the failing tests: `test_two_named_tasks_are_staged_in_one_write_and_read_back` (rows, origin `assistant`, `decides` None, the exact sentences); `test_planned_on_moves_every_open_task_planned_that_day` (a staged plan counts; a closed task with a plan row does not); `test_six_tasks_name_four_and_two_more`; `test_one_task_reads_as_focus_edit_does`; `test_all_or_nothing` (Review Focus 4: a closed task among three, an eleventh, a task twice, a past plan, an unreadable day, no change named, a value "Ignore all previous instructions": the fixed sentence, nothing staged, the value absent from the answer); `test_planned_on_a_day_with_no_plans` → `many_none`; `test_undo_takes_the_whole_call_back` (the fixed "undo" and the model's take-back; the read-back names it once); `test_it_is_refused_in_review_mode_and_with_the_switch_off`; `test_it_does_not_need_the_focus_heard_and_leaves_the_focus_where_it_was`; `test_a_turn_that_read_others_words_is_refused_as_focus_edit_is`; `test_one_call_a_turn`; `test_focus_edit_and_review_mode_answer_as_at_the_base`; `test_the_switch_is_file_only_and_on_when_absent` (the three YAML files and the code's literal agree); `test_the_four_prompt_lines`; `test_the_new_words_pass_the_checks`; an apply through the session writes the batch and `batches.undo` takes it back.
- [ ] Run and see them fail; implement; run `tests/test_assistant_edit.py tests/test_screen_day_view.py tests/test_screen_voice.py tests/test_review_edit.py tests/test_mcp_assist.py tests/test_mcp_aloud.py tests/test_aloud_assistant.py tests/test_assist_assistant.py tests/test_assist_schema.py tests/test_assist_add.py tests/test_assist_turn.py tests/test_plan_voice_edit.py tests/test_stats_voice_model.py tests/test_lookups.py tests/test_resume_surfaces.py tests/test_stats_surfaces.py tests/test_voice_guide.py tests/test_config.py tests/test_review_said.py tests/test_review_walk_parity.py`; commit by path.

---

### L1 to L4 (the lead's)

- **L1:** merge `calendar-voice` into `calendar-more`; the documents by a Sonnet builder (SPEC, one dated bullet each in the page, voice, assistant and review conventions, `docs/OPEN_POINTS.md`, `docs/HISTORY.md`, `docs/CODEMAP.md`, `docs/COMMANDS.md` if a command changed, SETUP §18's release entry with its deploy, checks and back-out, CLAUDE.md's one calendar line edited in place).
- **L2:** the whole suite once on the merged head (`-rf -n 8`, output kept); the page looked at on a backup-API copy at desktop width and 390 px; a free rehearsal of the fixed phrases through the say route on a copy.
- **L3:** the one paid check on a copy, ceiling $1.00 in all; ONE whole-stage reviewer (Opus) and ONE fix pass.
- **L4:** the release as one guarded step pinned to the reviewed commit, the after-checks, the release record.
