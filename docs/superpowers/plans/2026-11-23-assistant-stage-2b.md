# The assistant, stage 2B (the page: the bar, the focus and the stack on every task tab): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task by task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Put the voice where the tasks are. Talk sits in the header on Today, Timeline, Projects and Search, and in an opened task's top row on a phone. A bar with a focus line follows the session on every tab. The stack holds the numbered list and the last four exchanges. Opening a task or tapping a row sets the focus, and the listening device says its name before a spoken change can act. On a phone, the bar and the stack show on the task page. Review aloud stays byte for byte today's bar in Review mode. This is the deploy the owner notices.

**What this deploy changes for the owner:**
- Talk on every task tab, and the bar on every tab once a session is live.
- Asks 1, 2, 3, 4 and 6 by voice anywhere, with the list numbered on screen.
- A remote bar on a second device.
- Opening a task during Review aloud brings it into focus and says its name instead of pausing; "back to review" returns.
- Settings → Review shows the assistant's switch, Chat shows the session's thread read-only, and Help has a field list for his phone.

**Architecture:** design §5.10 and N4 §2.13's four commits, in order:
- (a) three helpers whose Review answer is today's literal test;
- (b) Assist mode beside it, split here into the bar (Task 2) and the stack (Task 3);
- (c) the two pinned "Review only" behaviours flipped in a commit of their own;
- (d) the phone's CSS, the header button and the task page.

Then Settings, Chat and the field list, the documents, and the look. The server is plan 2A's, deployed. This plan changes it only in `chat.threads` for Chat.

**Tech Stack:** plain JS in `factotum/web/app.js` (one script, no build step), `app.css`, `index.html`; node 20 for the page tests; Chromium through playwright.

**Spec:** design §5.10, §9.3 (the page's four commits; "In the browser at 390 px"), §12.1 rows 11 to 13 and 38; N4 (`design/04-page.md`) in full; plan 2A's routes.

## Design item → task

| Design item | Task |
|---|---|
| (a) `aloudSurface`, `aloudFrontKey`, `aloudMode`; no test edited | 1 |
| (b) Assist mode beside: `aloudFocusHtml()`, `aloudStack()` empty in Review mode; the 85 outputs unmoved | 2, 3 |
| (c) `test_the_hooks_sit_in_the_one_path` and `test_media_keys` rewritten; `render` no longer ends or pauses | 4 |
| (d) the phone's CSS, the header button, `body.page-on .aloud` removed, Talk on the task page | 5 |
| Focus line, `.unsaid`, in-place `.infocus`, opening sets the focus, `j` / `k` never do | 2 |
| Remote bar | 2 |
| Heard reports with the page token | 2 |
| Following through `GET /api/assistant/now` | 2 |
| The stack (`#assist`), numbered list, strip, pending list | 3 |
| `data-press`, presses on every tab | 3, 4 |
| `tests/test_assist_page.py` | 2, 3 |
| `assistant.enabled` control; Chat's read-only thread | 6 |
| The owner's field list | 6 |
| The browser at 390 px: the task page with a session; a task opened from Review during Review aloud | 8 |

## Global Constraints

- **Where, copies, dev servers, tests and commits:** exactly plan 2A's Global Constraints, from plan 2A's deployed head. That includes `PATH=/usr/bin:/bin`, `--no-scheduler`, and sentences off on every dev copy before any session (`PUT /api/settings` with `{"values": {"review.aloud.sentences": false}}`, confirmed through `GET /api/aloud`). The suite count is plan 2A's final count.
- **No `claude` at all in this plan.** It has no paid check; the free soak only.
- **Review mode byte for byte.**
  - `tests/test_aloud_page.py`'s 151 tests and its 85 `aloudBarHtml` outputs pass unedited, except the two tests Task 4 rewrites, in Task 4's commit alone.
  - `tests/test_review_page.py`, `test_tray_page.py`, `test_screen_page.py`, `test_aloud_field.py`, `test_review_said.py` and plan 2A's parity tests pass unedited.
  - In Review mode, `aloudFocusHtml()` and `aloudStack()` return `''`.
  - The soak's contract is unchanged: `#aloud`, `#aloud-row`, `.aword`, `#aloud-q`, `#aloud-type` and the `data-aloud` keys `start`, `resume`, `type`, `pause` and `stop`.
- **The page's rules:**
  - What is typed lives in `draft`. A new box joins `isDraftBox`, `DRAFT_BOXES` and `typingNow`.
  - The session never makes `typingNow()` true.
  - Nothing after a `//` comment on a line.
  - Timers use `setTimeout` and `performance.now()`, never differences of `Date.now()`.
  - The bar, `<audio>` and the new `#assist` live outside `#panel`.
  - Every stack redraw goes through `afterPress`.
  - A control inside a Review card is held by the settle guard (`rvSettles`).
  - On a phone, one thing at the bottom: the bar and the stack are never at the bottom, and `kb-open` is untouched.
  - The harness cuts the controller by pattern. So new state goes on the one `const aloud = …` line, and new functions are top-level `aloud…` functions, named so, with nothing renamed.
  - `ui.focus` (the keyboard's row) is never the voice's focus: the voice's mark is `.infocus`.
- **What the page must not do:**
  - write words beyond its fixed tables (`ALOUD_ASSIST`, `ALOUD_ROW`, `ALOUD_STRIP`), each read by a forbidden-words check in `tests/test_assist_page.py`;
  - rank, sort, filter or count a list;
  - send a sentence to be spoken or to a model;
  - keep the page token anywhere but in memory (`aloud.pageToken`).
- **Mutation sweep and reviewers' scratch copies:** as plan 2A.

## Review Focus

1. **Review aloud's bar moves.** A Review-mode session must draw exactly today's markup on Review, and nothing of the stack. Pinned by Task 1's unedited 180 tests plus Task 2's `test_review_mode_draws_no_focus_line_and_no_stack`.
2. **A page that does not hold the session reports "heard",** or a reloaded page keeps reporting with a lost token. Pinned by Task 2's `test_only_the_page_holding_the_session_reports_heard`.
3. **A tap on any tab does not drop a turn in flight**, or a counted control is drawn without `data-press`, so a late answer is drawn over the tap. Pinned by Task 3's `test_every_control_that_reaches_a_counted_route_carries_data_press` and Task 4's `test_a_key_on_today_stops_the_voice_and_counts_as_the_server_does`.
4. **Opening a task during Review aloud.** It must bring the task into focus, say its name and mark the focus line `.unsaid` until heard. It must never pause or end the session, and "back to review" must read the item in front again. Pinned by Task 4's `test_opening_a_task_during_review_aloud_focuses_it_and_says_its_name`.
5. **The phone's sticky height and the bottom.** At 390×844 a task page with a session, a list and a question must leave the bottom bar and the tray reachable, with nothing covered. Pinned by Task 5's `test_the_phone_bar_and_stack_never_sit_at_the_bottom` (CSS source) and by Task 8's screenshots.

---

## Pre-flight map (line numbers as of plan 2A's head; re-read before each task)

| File | Responsibility | Task |
|---|---|---|
| `factotum/web/app.js`: the aloud gates at `:2894` (`aloudRedraw`), `:3611` (`aloudMediaAction`), `:3841`, `:3857`, `:3996` (the answer's redraws), `:4150` (`aloudBar`) | the three helpers | 1 |
| `app.js`: `const aloud` `:75`; `aloudBarHtml` `:4109`; `aloudStart` (the start's body `:2901`); `aloudSend`; `aloudAnswer` `:3801`; `openTask` `:2144`; `openPage` `:2149`; `row` `:2031` | Assist mode in the bar | 2 |
| `index.html:41-44` (`#aloud`, `main`, `#panel`); `app.js` `aloudCounts` `:3041`, `afterPress` `:6302`; `app.css` desktop layout | the stack | 3 |
| `app.js` `render` `:1857-1858`, the `keydown` hook `:6305`, `aloudMediaAction` `:3611`; `tests/test_aloud_page.py` `:286`, `:2880` | the flip | 4 |
| `app.css:1206-1284` (`.aloud`, `:1283` page-on), `:354-355`; `app.js` header markup, `taskPageHtml` `:2117` | the phone | 5 |
| `app.js` `renderSettings` `:5436`, `renderChat` `:4728`; `factotum/chat.py` `threads`; `factotum/web/assist-field.html` (new); SETUP §25 (new) | Settings, Chat, field list | 6 |
| `SPEC.md`, `SETUP.md`, `CLAUDE.md` | documents | 7 |
| scratchpad `stage2b-look/` | the look | 8 |

---

### Task 1: (a) Three helpers whose Review answer is today's literal test

**Files:**
- Modify: `factotum/web/app.js`.
- Create: `tests/test_assist_page.py`. It imports the harness from `tests/test_aloud_page.py` (`_fn`, `_run` and its stubs), never edits it, and adds a `mode` switch to its stubs.

**Interfaces:**
```js
function aloudSurface() { return ui.tab === 'review' && ui.page === null; }   // is the bar drawn here (this task: today's test)
function aloudFrontKey() { return rp.drawn; }                                 // what the page names as `front` in a say
function aloudMode() { return 'review'; }                                     // the session's mode as the page knows it
```
Every gate inside an `aloud…` function that tests `ui.tab === 'review' && ui.page === null`, or sends `rp.drawn` as the front, calls them. `render`, `wire` and the `keydown` line are not touched.

- [ ] **Step 1: Write the test:**
```python
def test_the_three_helpers_answer_todays_tests_in_review_mode():
    # node: for tab review / today × page null / 5: aloudSurface() equals the old literal; aloudFrontKey() == rp.drawn; aloudMode() == 'review'
def test_no_aloud_function_tests_the_tab_itself():
    # source: "ui.tab === 'review' && ui.page === null" appears in no aloud… function but aloudSurface
```
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_assist_page.py tests/test_aloud_page.py tests/test_review_page.py tests/test_tray_page.py tests/test_aloud_field.py tests/test_screen_page.py` (all unedited), then the suite.
- [ ] **Step 5: Commit** with a message like: "Put the three questions Review aloud's controller asks of the page, whether the bar is drawn here, what it names as in front and which mode the session is in, behind three helpers that answer exactly today's tests, with no test edited".

### Task 2: (b) Assist mode in the bar: Talk, the focus line, heard reports, following, the remote bar

**Files:**
- Modify: `factotum/web/app.js`, `factotum/web/index.html` (`#aloud-talk` in the header, hidden), `factotum/web/app.css` (the focus line, `.unsaid`, `.infocus`).
- Append to: `tests/test_assist_page.py`.

**Interfaces:**
```js
// on the one `const aloud` line: mode: 'review', pageToken: null, focus: null, revs: null, remote: null, followT: null
function aloudSurface()      // now: a session live here and the tab one of today, timeline, projects, search, review, chat, log,
                             // settings; or Review with no page (today's)
function aloudFrontKey()     // Review mode: rp.drawn; Assist mode: aloud.focus && aloud.focus.token
function aloudMode()         // aloud.mode
function aloudTalk()         // the start from Talk: aloudStart({mode: 'assist', tab: ui.tab, task_id: ui.page}) inside the tap (audio
                             // unlocked and microphone asked before any await, as aloudStart)
function aloudFocusHtml()    // '' in Review mode; else the focus line: "▸ {n} · {name}" from the server, a button that jumpTo()s it,
                             // .unsaid with ALOUD_ASSIST.unsaid until the server says it was said here
function aloudHeard(token, keys)   // POST /api/assistant/heard {session_id, page_token, token, keys}; never without aloud.pageToken
function aloudFollow()       // every FOLLOW_MS while a session is live here or elsewhere, the page visible and signed in: GET /api/assistant/now;
                             // a moved rev reads that part and redraws through afterPress; said_here false here → the focus clips asked and played
function aloudOpened(id)     // openTask / openPage call it: one POST /api/assistant/focus {by: 'open'} when id is not the focus already and a
                             // session is live here or elsewhere; j and k never call it
function aloudRemoteHtml()   // "Talking on {device} · ▸ {focus}" with Take over (data-aloud="start") and Close
const ALOUD_ASSIST = {...}   // every word this adds
```
- **Rules:**
  - The start always sends `mode`: `review` from "Review aloud", `assist` from Talk.
  - Inside an Assist session, "Review aloud" calls `POST /api/assistant/review`.
  - A say sends `front: aloudFrontKey()`.
  - A clip tagged `focus` reports heard when it ended or a press cut it short. A list's clips report `keys` the same way.
  - `aloudEnd` clears `focus`, `pageToken`, `revs`, `remote` and `followT`.

- [ ] **Step 1: Write the failing tests:**
```python
def test_review_mode_draws_no_focus_line_and_no_stack()           # Review session on Review: aloudBarHtml() === today's (the harness's
                                                                   # REVIEW bar strings), aloudFocusHtml() === '', aloudStack() === ''
def test_talk_starts_assist_mode_with_the_tab_and_the_open_task()
def test_the_focus_line_is_unsaid_until_the_server_says_it_was_said_here()
def test_only_the_page_holding_the_session_reports_heard()        # no token: no POST; after aloudEnd: none; a 409 drops the token
def test_opening_a_task_sets_the_focus_once_and_j_k_never_do()    # source: openTask and openPage call aloudOpened; the key handler does not
def test_a_follow_redraws_only_what_moved()
def test_the_remote_bar_offers_take_over_and_draws_the_focus()
def test_the_assist_words_pass_the_forbidden_words_check()
```
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.**
- [ ] **Step 4: Run** the page test files (the 180 and the 8 unedited), then the suite.
- [ ] **Step 5: Commit** with a message like: "Add Assist mode beside Review aloud's bar: Talk starts a session from any task tab, a focus line shows what a spoken change would act on and stays dimmed until its name was heard on this device, only the page holding the session reports what was heard, opening a task sets the focus, a second device draws the remote bar, and Review mode's bar is exactly today's".

### Task 3: (b) The stack: the numbered list, the strip, presses declared in markup

**Files:**
- Modify: `factotum/web/index.html` (`<section class="assist" id="assist" aria-label="Assistant" hidden>` as a child of `main`, outside `#panel`), `factotum/web/app.js`, `factotum/web/app.css` (≥1280 px a sticky 340 px third column; narrower in flow above the panel).
- Append to: `tests/test_assist_page.py`.

**Interfaces:**
```js
function aloudStack()        // '' in Review mode on Review; else the list block and the conversation block, folds 'assist:list', 'assist:talk'
function aloudListHtml(w)    // the server's rows in the server's order with the server's n: <ol>, each <button data-wn data-press>,
                             // ALOUD_ROW for read / closed since / changed since / gone; the pending list drawn while its first page plays,
                             // the working list again if the reading fails; a walk of one draws no block
function aloudStripHtml(s)   // the last four exchanges: ALOUD_STRIP's label, the server's words, chips as <a class="lb" href="/t/N">,
                             // a staged chip; its heading links to the session's Chat thread
function aloudRowTap(n)      // POST /api/assistant/focus {by: 'list', n}; held for RV_SETTLE_MS after a new list is drawn
const ALOUD_ROW = {...}, ALOUD_STRIP = {...}
// aloudCounts(e) adds t.closest('[data-press]'); data-press marks every control that reaches a route in api.PRESS_ROUTES
```

- [ ] **Step 1: Write the failing tests:**
```python
def test_the_list_is_the_servers_and_numbers_never_move()     # a closed row stays struck through with its n
def test_a_pending_list_is_drawn_while_it_plays_and_the_working_one_comes_back_on_failure()
def test_a_row_tap_sets_the_focus_and_is_held_by_the_settle_guard()
def test_the_strip_keeps_four_and_escapes_the_servers_words()
def test_every_stack_redraw_waits_for_the_press()             # source: every assignment to #assist's innerHTML inside afterPress
def test_every_control_that_reaches_a_counted_route_carries_data_press()   # source: each function that calls a path of PRESS_ROUTES (read
                                                                            # from factotum.api) is reached only from markup with data-press
def test_the_stack_is_outside_the_panel()                     # index.html: #assist a child of main, not of #panel
```
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.**
- [ ] **Step 4: Run** as Task 2, then the suite.
- [ ] **Step 5: Commit** with a message like: "Draw the stack outside the panel on every task tab, the server's numbered list with numbers that never move and a pending list drawn while it is read, the last four exchanges, a tap on a row setting the focus behind the settle guard, every redraw held until the press ends, and every control that reaches a counted route marked so the page counts it as the server does".

### Task 4: (c) The two "Review only" behaviours flipped, in a commit of their own

**Files:**
- Modify: `factotum/web/app.js` (`render` `:1857-1858` no longer calls `aloudStop('left')` or `aloudPause('page')`; the `keydown` hook becomes `if (aloudOn()) aloudPress(e);` with the key table chosen by surface; `aloudMediaAction` acts wherever `aloudSurface()`).
- Modify tests: `tests/test_aloud_page.py::test_the_hooks_sit_in_the_one_path` and `::test_media_keys` only. Their other assertions are kept as they are.
- Append to: `tests/test_assist_page.py`.

- [ ] **Step 1: Rewrite the two tests and add:**
```python
# test_the_hooks_sit_in_the_one_path: render holds no aloudStop('left') and no aloudPause('page'); the keydown line is
#   "document.addEventListener('keydown', e => { if (aloudOn()) aloudPress(e); }, true);"; every other line of it unchanged
# test_media_keys: offReview and page now act (Next moves the current walk on Review, the focus elsewhere); the rest unchanged
def test_a_key_on_today_stops_the_voice_and_counts_as_the_server_does()
def test_a_tab_change_never_ends_or_switches_the_session()
def test_opening_a_task_during_review_aloud_focuses_it_and_says_its_name()   # Review session, openPage(5): no pause; aloudOpened(5);
                                                                            # the focus line .unsaid; "back to review" (say) reads the item
```
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.**
- [ ] **Step 4: Run** the page files; only the two named tests differ from plan 2A's head (`git diff` shows nothing else under `tests/`). Then the suite.
- [ ] **Step 5: Commit** with a message like: "Let the session live across tabs and under an opened task, so render no longer ends or pauses it, keys stop the voice and count on every tab, and the media keys act wherever the bar is, rewriting only the two tests that pinned Review-only behaviour".

### Task 5: (d) The phone: its CSS, the header button, the task page

**Files:**
- Modify: `factotum/web/app.css` (remove `:1283` `body.page-on .aloud { display: none }`; the bar and stack sticky at the top of the task page; the stack's 40 % list box; 44 px targets), `factotum/web/app.js` (Talk in the header with no session; in `taskPageHtml`'s top row on a phone), `factotum/web/index.html`.
- Append to: `tests/test_assist_page.py`.

- [ ] **Step 1: Write the failing tests:**
```python
def test_the_task_page_shows_the_bar_and_talk_sits_in_its_top_row()
def test_talk_is_in_the_header_only_with_no_session()
def test_the_phone_bar_and_stack_never_sit_at_the_bottom()   # app.css: no bottom: or fixed for .aloud / .assist; kb-open rules untouched;
                                                             # body.fab-on's rule unchanged
def test_every_target_is_44px_on_a_phone()                   # the list rows, the focus line, the fold toggles
```
- [ ] **Step 2: Run.** **Step 3: Implement.** **Step 4: Run.**
- [ ] **Step 5: Commit** with a message like: "Show the bar and the stack on the phone's task page with Talk in its top row and in the header when no session is live, keep both at the top so the one thing at the bottom stays the tray or the short bar, and remove the rule that hid the voice under an opened task".

### Task 6: Settings' switch, Chat's read-only session thread, the owner's field list

**Files:**
- Modify: `factotum/web/app.js` (`renderSettings`: `assistant.enabled` under Review aloud, its hint saying Assist mode's sentences follow "Answer sentences with Claude" and the measured cost from plan 2A's Task 11; `renderChat`: origin `assistant` threads listed with no composer), `factotum/chat.py` (`/api/chat/threads` passes `sessions=True`).
- Create: `factotum/web/assist-field.html`, `tests/test_assist_field.py`. Add SETUP §25 "The assistant on the phone", with the same items in the same order, linked from Settings by a real path.

- [ ] **Step 1: Write the failing tests:**
```python
def test_the_switch_is_drawn_and_saved_alone()        # data-key="assistant.enabled"; settingsDirty saves only it
def test_a_session_thread_is_listed_and_read_only()   # no composer, no Delete; its messages drawn
def test_the_field_list_matches_setup_and_names_no_one()   # as tests/test_aloud_field.py does for its own page
```
- [ ] **Steps 2 to 5** as above. Commit message: "Add the assistant's switch to Settings, list a session's whole conversation read-only in Chat, and give the owner a field list for his phone in SETUP and a page of its own".
- **The field list** (what no builder can check):
  1. On Today with nothing open, Talk: it listens and says nothing.
  2. "What's most important" and "read me the top overdue item" by voice; the list numbered on screen.
  3. "The second one" after a list; then "done": asked first.
  4. Tap another row at the desk while the phone listens; "done" before its name ends is asked, not staged.
  5. Open a task from Review during Review aloud: its name is said; "back to review" reads the item.
  6. The task page at 390 px with a session: the bar sticky, nothing at the bottom covered.
  7. The earbuds' keys on Today.
  8. Apply by voice on Today: the Log says it was applied by speech.
  9. A glance: whose turn, what is in focus, what was just said.
  10. Chat shows the session read-only.
  11. The iPhone's microphone permission across a reload, with Take over needed.

### Task 7: The documents

`SPEC.md` §9 (the bar on every tab, the stack, the remote bar, presses in markup), SETUP §23 and §25, and `CLAUDE.md` (the page conventions above, dated; where-things-live rows for the new `aloud…` functions and `#assist`). Run the suite. Commit.

### Task 8: The look and the rehearsal (for the lead; nothing committed)

- [ ] **Step 1: Copies and trees.** As plan 2A's Task 13: BEFORE = plan 2A's head, AFTER = this plan's head; sentences off on each copy, confirmed.
- [ ] **Step 2: Screenshots** at 1280×900 and 390×844 (touch and mobile emulation):
  - the bar with Talk and with a live session on Today, Timeline, Projects, Search, Review (both modes), Chat, Log and Settings;
  - a list read with the second row in focus;
  - the strip;
  - the remote bar (two contexts);
  - the phone's task page with a session live;
  - a task opened from Review during Review aloud.
  
  Each is named `<what>-<before|after>-<1280|390>.png`.
- [ ] **Step 3: Review unchanged.** The five Review aloud states on both builds; then `tools/aloud_soak.py --copy-of <copy>` free on both, with no finding.
- [ ] **Step 4: Timing.** The median of 20 `GET /api/assistant/now` and of a stack redraw; scroll stability when the stack grows, measured by eye on the 390 px screenshots.
- [ ] **Step 5: Report**, with the field list for the owner and what could not be shown.

---

## What stage 3 needs from this stage

- From 2A:
  - the kinds' `moves` hook (stepping adds next, back, first and continue);
  - `walk.step` to write;
  - `match_in`'s stage-3 rows (Walk, Capture, Card, "what's waiting", "step through them", "go through them") left out on purpose and pinned as not understood;
  - `card_said_json` and the message's `card`, empty;
  - `assistant_view`'s `step`, refused;
  - `assistant_read`, recorded;
  - `last_act_json`, carrying the tray kind only;
  - `revs.cards` at 0.
- From 2B: the stack's third block (Waiting) is not drawn; `/c/<id>` does not exist.

## Planner's calls

1. **Task 2 and Task 3 split design commit (b)** into the bar and the stack, so a reviewer can pass one and refuse the other. Both keep Review mode's bar unmoved.
2. **The page's start always names a mode from this deploy.** Review aloud's sessions become `assist_ok`, so "what's overdue" said during Review aloud makes a list and switches to Assist mode, as the design intends.
3. **The field list is a page and a SETUP section of its own.** `tests/test_aloud_field.py` pins the Review aloud list at 17 items.
4. **Chat lists the session's thread read-only** (design call 8). It needs one server change, `chat.threads(sessions=True)`.
5. **The desktop third column at ≥1280 px is in Task 3; the phone in Task 5.** Per design commit (d), which names only the phone's CSS.

## Where the design and the code disagree

- Line numbers as in plan 2A's list. Design N4 cites `:2847`, `:3564`, `:3794`, `:3810`, `:3949`, `:4103`; they are now `:2894`, `:3611`, `:3841`, `:3857`, `:3996`, `:4150`.
- N4 counted 151, 19 and 10 node tests and 8 field tests, unchanged. The 85 `aloudBarHtml` references are confirmed.
- N4's `/api/assistant/start` aliases do not exist. Plan 2A kept `/api/aloud/*` with new fields (design §13 A8).

## For the lead

1. **Opening a task during Review aloud brings it into focus instead of pausing** (design call 38). Name it to the owner at this deploy, with "back to review".
2. **Send the owner the field list (Task 6) with the deploy note.** His phone, voice and earbuds decide what the builders cannot.
