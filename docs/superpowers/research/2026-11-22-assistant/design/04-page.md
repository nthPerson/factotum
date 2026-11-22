# Area 4: the page — the voice bar on every task tab, the strip, the numbered list, cards, the phone

Design note, 2026-11-22, read-only, against `.worktrees/spoken-review` at `db5dfbc`. Nothing was run, rendered or measured.
Marks: **[V]** verified by reading the code cited, **[I]** inferred, **[U]** unknown. Where this note needs something another
area owns, it says what it assumes (section 8) and does not design it.

The shared words are the lead's: walk, cursor, focus, working list, view, session, fast path, model path, press, read out,
read-back, card, holding place, finding, reader run, gate, hand-off, machine, strip. Two more, this area's own: **the bar** (the
sticky line under the header that Review aloud has today) and **the stack** (the strip, the numbered list and the waiting
cards, drawn together outside `#panel`). **Review mode**: the session's current walk is the walk over the Review queue.
**Assist mode**: any other walk, or a walk of one, or no walk yet.

---

## 1. What exists today

| What | Where | Status |
|---|---|---|
| The controller's state, one line, and its fixed tables (`ALOUD_WORD`, `ALOUD_EAR`, `ALOUD_MIC`, `ALOUD_TYPED`, `ALOUD_REPLY`, `ALOUD_REACH`, …) | `web/app.js:75`, `:76-111` | [V] |
| The session ends when Review is left; a task page over Review pauses it | `app.js:1896-1898` (`render`) | [V] |
| The bar drawn only on Review with no task page; `#aloud-row` redrawn only when its markup changes; `body.aloud-on` | `app.js:4100-4113` (`aloudBar`, the gate at `:4103`) | [V] |
| The bar's markup: dot, state word (`role="status"`), clip text (`aria-hidden`), buttons, the question line with Yes / No | `app.js:4062-4087` (`aloudBarHtml`) | [V] |
| "A new item came in front", fired only from Review's draw; read only when the View's cursor is that key | `app.js:6557` (`wire`), `:2941-2954` (`aloudFront`, `:2951`) | [V] |
| The press hook: capture-phase `pointerdown` everywhere, `keydown` only on Review | `app.js:6257-6258`; `aloudPress` `:2962-2989` | [V] |
| What counts as a press on the page: Review's keys, a `[data-opt]` in `#panel` past the settle guard, the tray's Apply | `app.js:2994-3004` (`aloudCounts`), `ALOUD_NOT_PRESS` `:107`, `ALOUD_PRESS_KEYS` `:108`, `rvSettles` `:118-119`, `RV_SETTLE_MS` `:114` | [V] |
| Media keys only on Review with no task page, never hidden or signed out | `app.js:3563-3578` (gate `:3564`), `aloudMediaKeys` `:3537`, metadata title "Review aloud" `:3543` | [V] |
| The start button in Review's position line; a refused microphone beside it | `app.js:4215-4219` (`navHtml`), `:2824-2828` (`aloudStartHtml`), `:2804-2808`; wired at `:6537` | [V] |
| Every redraw after an answer re-renders only on Review | `app.js:2847` (`aloudRedraw`), `:3794`, `:3810`, `:3949` | [V] |
| Following the pass every 3 s, on Review only | `app.js:2352-2362` (`followPass`, `followTick`), `followCheck` `:2374` | [V] |
| The bar and the `<audio>` outside `#panel`; the typed row under the bar, never redrawn; `#aloud-hint` the one static live region | `web/index.html:41` | [V] |
| What is typed lives in `draft`; `aloud-type` in `DRAFT_BOXES`; a session never makes `typingNow()` true | `app.js:126-133`, `:529`, `:537-551`, `isDraftBox` `:4763` | [V] |
| A redraw during a press waits for the click | `app.js:6255` (`afterPress`) | [V] |
| The keyboard's row cursor is `ui.focus`, drawn as `.row.focus`; `d x s t l` act on it on list tabs | `app.js:2072` (`row`), `:6845-6857` | [V] |
| On a phone one thing at the bottom; `kb-open` hides them | `app.js:1923-1925` (`bottomRule`), `app.css:838-845`, `:914-919` | [V] |
| The bar sticky under the header; 44 px icon buttons and a three-line question on a phone; hidden under the phone's task page | `app.css:1206-1284`, `body.page-on .aloud` `:1283` | [V] |
| Review's list (`List ▾`, rows as `goto:` buttons) and its card | `app.js:4228-4237` (`listHtml`), `:4244` (`taskItemHtml`), `:2717` (`renderReview`) | [V] |
| Tabs and addresses: `/`, `/<tab>`, `/t/<id>`, `/new` | `app.js:6` (`TABS`), `:250-298`, `LIST_TABS` `:5782` | [V] |
| The page tests that run the controller in node: the controller is cut out by regex (`const aloud = …` on ONE line, every top-level `function aloud…`) and run with stubs for `api`, `fetch`, `<audio>`, `rp`, `ui` | `tests/test_aloud_page.py:24-40`, stubs `:43-137` | [V] |

Test counts, by `grep -c '^def test_'` [V]: `test_aloud_page.py` 151 (85 references to `aloudBarHtml`; about 79 drive the
front through `rp.view` / `rp.drawn`), `test_review_page.py` 19, `test_tray_page.py` 10 (these 180 run page code in node);
`test_aloud_field.py` 8; `test_usage_page.py` 13. Eleven more files read the page's source for a few assertions each. The
soak (`tools/aloud_soak.mjs`) drives `/review` at 390×844 through `#aloud`, `.aword`, `#aloud-q`, `#aloud-type` and the
`data-aloud` keys `start`, `resume`, `type`, `pause`, `stop` (`:312-605`) [V].

Only two tests pin "Review only" as behaviour: `test_the_hooks_sit_in_the_one_path` (the `render` lines and the `keydown`
line as source) and `test_media_keys` (`offReview`, `page`) [V]. The others that call `aloudStop('left')` call it directly
and still pass when `render` stops calling it [I].

---

## 2. The design

### 2.1 One bar, two modes, and where it shows

There is one bar and one session (decision 1). The bar keeps its element, ids and `data-aloud` keys; in Review mode its
markup is byte for byte today's. In Assist mode it gains one line, the **focus line**, and the stack is drawn.

| Where | No session | A session live here | A session live on another device |
|---|---|---|---|
| Today, Timeline, Projects, Search | Talk button in the header | bar + stack | the remote bar (below) |
| A task page (phone) or an opened row (desktop) | Talk button | bar + stack; opening the task sets the focus | remote bar; opening still sets the focus |
| Review | Talk button and today's "Review aloud" in the position line | Review mode: today's bar, no stack (Review's card and List are its drawing). Assist mode: bar + stack, and "Review aloud" switches the session to Review mode | remote bar |
| Chat, Log, Settings | nothing | bar only, with its focus line; listening goes on | remote bar |

Why Chat, Log and Settings keep the bar but get no stack and no start: they hold no task rows to follow with, and Settings
is full of fields that save on change. A session must never end because a tab changed, so the bar stays; starting there is
not offered because nothing on those tabs can be in focus. On Chat the session's own thread (decision 18) is the full record.

### 2.2 Starting, changing tab, Review mode

- **Talk** (header, mic icon, `id="aloud-talk"`, `data-aloud="talk"`): the same tap rules as today (`aloudStart`: audio
  unlocked and microphone asked before any await). It starts the session with `tab` and, when a task is open, `focus_task_id`.
  With no task open the session says nothing and listens (decision 16). With a task open the server reads its name (decision
  6: a focus set by the screen is said).
- **"Review aloud"** on Review: starts in Review mode exactly as today; during a live Assist session it asks the server to
  make the Review walk current, and the item in front is read (the slot rule `aloud-slot` stays, so nothing below moves).
- **A tab change** never ends or switches the session. The tab is a control, so the press stops the voice (today's
  `aloudPress`), uncounted, so a turn on its way is still drawn and a question stays (today's rule for a tab). `render` no
  longer calls `aloudStop('left')` or `aloudPause('page')`.
- **Leaving Review in Review mode** keeps Review mode. "Next" spoken on Today moves the Review cursor; the stack draws the
  Review walk's rows, and the bar's walk label ("Review · 5 of 17") is a link back to `/review`. The page never changes tab
  by itself.

### 2.3 The stack: where it sits

`<section class="assist" id="assist" aria-label="Assistant" hidden>` is a new child of `main`, outside `#panel`, so
`render()` never rebuilds it (the bar's own rule, CLAUDE.md "The aloud bar and `<audio>` live outside `#panel`"). It holds
three blocks, each foldable, in this order: the numbered list, the conversation (the strip proper), the waiting cards.

- **≥ 1280 px**: a third grid column, 340 px, sticky under the bar, its own scroll; `main` widens while it is on. Nothing
  covers the panel.
- **861–1279 px**: in the panel's column, above the panel, in flow.
- **≤ 700 px (phone)**: first in `main`, above the rail and the panel, in flow, never sticky. Only the bar is sticky.

Its height changes only when a new list, a new turn or a new card arrives, never inside a press: every stack redraw goes
through `afterPress('assist', …)`, and the list and the conversation scroll inside their own boxes (the list at most 40 % of
the viewport on a phone, five rows on a desktop column). Scrolling a row into view scrolls that box, never the page.

```
Phone, 390 px, Today, a list just read, the second row in focus
┌──────────────────────────────────────┐
│ ● Factotum  Sun 22 Nov               │ header (Talk icon here only when no session)
│ Today  Timeline  Projects  Review  … │
├──────────────────────────────────────┤ ── sticky from here
│ ● Your turn          🎙  ⌨  ↻  ❚❚  ✕ │ state row, as today
│ ▸ 2 · Send scenery screenshots       │ focus line: tap = go to it
│ Two are overdue. Seven more are due  │ newest sentence, two lines,
│ by Sunday: the lab report, …         │   aria-hidden (the voice says it)
├──────────────────────────────────────┤ ── scrolls with the page
│ Due this week · 7               ▴    │ list block (server's title)
│  1  Lab report draft      Mon · firm │ 44 px rows, own scroll box
│ ▌2  Send scenery screens… Tue        │ ← in focus (aria-current)
│  3  Book rehearsal room   Wed        │
│  4  ~~Pay the deposit~~  closed since│ never removed, never renumbered
│  ⋮                                   │
│ Conversation · 4                ▾    │ folded on a phone: the bar has the newest
│ Waiting · 1                     ▾    │
├──────────────────────────────────────┤
│ Top ▸ …                              │ the rail, then Today's own lists
│ Task-412 Send scenery …  ▌In focus   │ the row marked in place
└──────────────────────────────────────┘
```

```
Desktop, 1440 px, Today, the reply being said
 header ……………………………………………………………………………………………………………………………
 ● Answering · ▸ 2 · Send scenery screenshots · Two are overdue. Seven…   🎙 Listen  ⌨ Type  ↻  ❚❚ Pause  ✕ Stop
 ┌ rail 320 ┐ ┌ panel: Today ───────────────────┐ ┌ assistant 340, sticky ──────────────┐
 │ Top …    │ │ summary · composer · groups …   │ │ Due this week · 7                ▴  │
 │          │ │ Task-412 Send scenery… ▌In focus│ │  1 Lab report draft     Mon firm    │
 │          │ │                                 │ │ ▌2 Send scenery shots   Tue         │
 │          │ │                                 │ │  3 Book rehearsal room  Wed (read)  │
 │          │ │                                 │ │ Conversation                    ▴   │
 │          │ │                                 │ │  Heard “what's due this week”       │
 │          │ │                                 │ │  Two are overdue. Seven more are …  │
 │          │ │                                 │ │  [Task-388] [Task-412] [Task-397]   │
 │          │ │                                 │ │ Waiting · 1                     ▴   │
 │          │ │                                 │ │  Finding · about Task-405           │
 │          │ │                                 │ │  Registration closes 1 Dec.         │
 │          │ │                                 │ │  from example.org  [Add as note] …  │
 └──────────┘ └─────────────────────────────────┘ └─────────────────────────────────────┘
```

### 2.4 The strip (the conversation block)

It shows the last **four** exchanges of this session, newest last, from the server's record (decision 18; area 2 keeps
it). Each exchange: what was heard ("Heard “…”", "Typed “…”", "Tapped Yes": the label from a fixed table, the words the
server's), what was said as the server's sentences, the tasks it named as `<a class="lb" href="/t/N">` chips, and a staged
chip when the read-back said so. The sentence whose clip is playing carries `.now`; the page knows it by clip id. A new
session starts clean (decision 25): the page drops the strip, the list and the focus at `aloudEnd`.

A glance (R1, decision 2's "catch-up"): the sticky bar alone answers the three questions in one look — whose turn (state
word), what is in focus (focus line), what it just said (the newest sentence, two lines on a phone, one on a desktop). The
strip is for reading back further. On a phone the conversation block is folded by default because the bar carries the newest
sentence; on a desktop it is open. Fold state per browser under `folds['assist:list' | 'assist:talk' | 'assist:cards']`.

A slow turn (a lookup, a draft) shows the server's wait line where `aloudThinkingText` shows the tool at work today.

### 2.5 The numbered list

**Call: it sits above the tab's own list as its own block; the tab's rows are not renumbered or replaced, and only the
focus is marked in place.** Marking numbers in place fails whenever the working list is not this tab's list (asked for "the
DiCE Lab ones" on Today), when a row is in a folded section (`jumpTo`'s problem, CLAUDE.md), filtered out, or drawn twice
(Timeline). Replacing the tab's list takes away what he was looking at.

- Rows are the server's, in the server's order, numbered with the server's `n`. The page sorts, filters and counts nothing.
- Each row is a `<button data-wn="n" data-press>`: number, short name, the deciding fact as a chip, and a state from a fixed
  table: read (a light tick), `closed since` / `changed since` (struck through, still in place), gone. 44 px on a phone.
- The row being named by the voice is `.reading` while its clip plays (the clip carries `row: n`); the box scrolls it into
  view (`block: 'nearest'`) unless he touched the box in the last 3 s.
- **Numbers keep their meaning.** The page draws the server's *working* list. While a new list's clips play, the server's
  *pending* list is drawn in its place, marked `.reading-list`; if its reading fails, the working list is drawn again. Once
  the server says the pending list was read out, it is the working list. (W8: the server resolves "the second one"; the
  page only draws what the server holds.)
- **A tap on a row sets the focus** (decision 6): a counted press to the focus route; the server's clips say the name and the
  page plays them. A walk's row in front (stage 3) opens inline under its row with the server's options for it (`next`,
  `done`, `later`, …; never Keep, decision 15) as buttons with `data-press`.
- A settle guard like Review's: for `RV_SETTLE_MS` after a new list is drawn, a tap on its rows is dropped.
- A walk of one draws no block: the focus line and the in-place mark are its drawing.

### 2.6 The focus on the page

- **The focus line** in the bar: "▸ 2 · Send scenery screenshots" (`n` only when the focus is in the working list). It is a
  button: `jumpTo(id, true)`, which unfolds, opens the row, or opens the task page when no list holds it. Before the server
  says the focus was read out to this device, the line carries `.unsaid` (dimmed, "(not said yet)" from the fixed table):
  the eye sees what the ear has not heard yet (decisions 6, 17).
- **In place**: every drawn row of that task gets `.infocus` (a left bar and an "In focus" chip). Not `.focus`: that is the
  keyboard's row cursor (`ui.focus`, `app.js:2072`), a different thing. **Call:** `j` / `k` never set the voice's focus (one
  spoken name per keystroke would be unbearable); opening (`e`, a click on the row, the chevron, a badge, the task page) does.
- **Opening sets the focus** only when the opened task is not the focus already, and only while a session is live here or
  elsewhere. The page sends one counted call; the server says the name, here, or on the listening device.
- **The remote bar.** A page that does not hold the live session but sees one (its follow, 2.10) draws one line: "● Talking
  on iPhone · ▸ Send scenery screenshots" with Take over (`data-aloud="start"`, today's key) and Close (`dismiss`). Opening a
  task there sets the focus and the phone says it (decision 6, W10). It replaces today's "Review aloud moved to …" line,
  whose words stay in Review mode.

### 2.7 Cards and where waiting ones are found

One drawing function for every kind: `aloudCardHtml(card)`. Header: the kind from a fixed table (Finding, New task, Prompt
for Claude Code), when, and what it is about (a task chip). Body: the server's fields, each escaped as text, never as markup.
Actions by kind:

| Kind | Body (server fields) | Actions |
|---|---|---|
| Finding (stage 4) | the answer, its source host (and the link, shown, never spoken), the server's confidence words, the question asked | Add as note to Task-N (the lookup's task), Add to the focus (when another), Keep, Discard |
| New task the model composed (stage 3) | name, project, day in words, effort | Create, Edit (the editor fields, as `sgFormHtml` draws a suggestion card's draft), Discard |
| Prompt for Claude Code (stage 5) | the two-sentence summary, the prompt in a box, the server's mark of what the draft had read, where it may run, where it works, what it may do, its budget, the run's state and last message | Copy, Edit, Send to…, Discard |

- Every action is a button with `data-press`, calling area 5's or 6's route; the card is redrawn from the answer. An Undo
  after Discard comes back as the server's toast (`toast(…, true)`), as Undo does today.
- **The card just said** carries `.said-now` (accent border) while the server's `cards.said_id` names it, so the eye knows
  which card "accept" or "discard" would take (decision 26).
- **Found again**: (1) the stack's Waiting block while a session is live; (2) on Today, under the summary, a folded section
  "From the assistant · N" (fold key `today:held`) that lists every waiting card, session or not; (3) on an opened task (its
  details, after History) for the cards about it. Not on Review: Review's count and badge stay `review_queue`'s, and only
  Review reviews. On a phone a card's Edit and a prompt's Send open the **card page**, `/c/<id>`, drawn into `#panel` as the
  task page is, with its actions in a `.pagebar` at the bottom.
- **The hand-off confirmation** (decision 10, H13): Send to… asks the page-only route for a confirmation, which makes the
  token and returns its fields; the page draws them in a `role="dialog" aria-modal` box (a phone: the card page's lower half)
  naming the machine, the folder, where it works, what it may do, the budget and the server's mark line; one button, "Start
  on <machine>", disabled for 600 ms after it is drawn so a double tap cannot land on it; Cancel. The bar draws no Yes / No
  for it, and nothing the voice hears reaches it.

### 2.8 A press on every tab

`document.addEventListener('keydown', e => { if (aloudOn()) aloudPress(e); }, true)` replaces the Review-only line; the
`pointerdown` line is unchanged. Inside, the key table is chosen by surface: Review's `ALOUD_KEYS` on Review, `d x s t l e`
on the list tabs. **What the page counts is declared in markup, the server decides**: a control whose action reaches a route
the server counts carries `data-press`; `aloudCounts` adds `t.closest('[data-press]')` to today's tests. Marked: rows'
staging chips (`[data-due]`, Top, Later), the editor's Stage and Apply, opening a row or the task page, the numbered rows,
walk options, card actions, the add line's Enter (a key in a box: the server counts `/api/add`; the page's answer then
comes back `dropped`). The asymmetry is safe [I]: a control the page wrongly thinks uncounted only means a late answer is
drawn and the server's `how: dropped` draws nothing; one it wrongly thinks counted only loses a reply the tray poll then
catches up with. A source test lists the counted routes (area 2's list) and fails when a function that calls one is reached
from markup without `data-press`.

### 2.9 What is typed

The typed row under the bar exists on every tab where the bar is (it already lives outside `#panel`, `index.html:41`). Its
placeholder comes from a fixed table by mode: Review mode keeps "Type an answer: keep, done, later friday…"; Assist mode
"Type to the assistant…". `draft.aloudType` survives tab changes; it counts as typed only while its row is open (today's
rule). The Today box's "Ask Claude" conversation in place stays a separate typed feature. New boxes (a card's editor:
`card-name-<id>`, `card-text-<id>`) join `isDraftBox`'s pattern, a `draft.card` entry and `typingNow`.

### 2.10 Following the server

One follow for every surface: while a session is live here or elsewhere, the page is visible and signed in, every 3 s one
small read (area 2's `now`): who holds the session, and a revision each for the strip, the walk, the focus and the cards,
plus the open Claude turn. When a revision moved, that part is read and the stack redrawn through `afterPress`. A focus whose
`said_here` is false on the device that holds the session makes it ask for the name's clips and play them (half-duplex: the
detector is deaf meanwhile). On Review in Review mode, today's `followPass` keeps doing what it does; the new follow reads
nothing the pass follow reads. Answers of a say carry the same revisions, so a spoken turn redraws at once.

### 2.11 The phone

- The bar stays at the **top** (sticky under the header), so the "one thing at the bottom" rule (tray, short bar, pinned
  bars, the round button) is untouched; `kb-open` hides only bottom things, and the typed box at the top stays reachable
  above the keyboard [I].
- Sticky height, worst case: header about 86 px, state row 44, focus line 24, the question at three lines with Yes / No on
  their own 44 px row. The newest sentence gives its two lines to the question while one is asked.
- The task page (`ui.page`) shows the bar: `body.page-on .aloud { display: none }` goes in Assist mode.
- Every target 44 px: the bar's buttons (already), list rows, focus line, card actions, fold toggles.

### 2.12 Accessibility

- Kept: the state word, the stopped reason and the page's own sentence are `role="status"`; the clip text and the question
  are `aria-hidden` (the voice says them); `#aloud-hint` the one static live region.
- New, no live region: the strip (a plain `<ol aria-label="Conversation">`, readable, not announced: the voice has said it),
  the numbered list (`<ol>`, `aria-current="true"` on the focus row), the focus line (a button named "In focus: …, go to it").
- One new polite region: the Waiting block's count ("1 waiting"), changed only when the count changes.
- The hand-off confirmation is a modal dialog with focus moved into it; Cancel and Escape close it.

### 2.13 The controller, restructured so Review mode stays protected

Rules for every change: the namespace stays `aloud` (the harness cuts out `const aloud = …` from ONE line and every top-level
`function aloud…`); new state goes on that line (`mode`, `walk`, `focus`, `strip`, `cards`, `revs`, `remote`, `followT`);
new functions are top-level and named `aloud…`, so the harness picks them up; nothing is renamed; the ids and `data-aloud`
keys the soak uses are a contract; no code after a `//` on a line.

Order:

1. **Stage 1: no page change at all.** The proof that Review behaves the same on the walk is that the page is untouched and
   everything below passes.
2. **2a, a refactor with no change in behaviour.** Three helpers whose Review answer is today's literal test:
   `aloudSurface()` (is the bar drawn here: today `ui.tab === 'review' && ui.page === null`), `aloudFrontKey()` (today
   `rp.drawn`), `aloudMode()` (today `'review'`). Every gate inside an `aloud…` function (`:2847`, `:3564`, `:3794`, `:3810`,
   `:3949`, `:4103`) calls them. `render`, `wire` and the `keydown` line are not touched. Gate: the 151 + 19 + 10 + 8 tests pass
   with no edit.
3. **2b, Assist mode added beside it.** `aloudFocusHtml()` returns `''` in Review mode, so `aloudBarHtml`'s 85 pinned outputs
   do not move; `aloudStack()` draws `#assist` and is empty on Review in Review mode; the follow, the focus calls, the list,
   the strip. A new file, `tests/test_assist_page.py`, imports the harness from `test_aloud_page.py` (its 151 bodies
   unchanged) and runs the same controller in Assist mode.
4. **2c, the two pinned behaviours flipped, in one commit of their own:** `test_the_hooks_sit_in_the_one_path` (render no
   longer ends or pauses; the `keydown` line) and `test_media_keys` (`offReview`, `page`: keys now act on every surface, Next
   moving the walk). Nothing else in the 180 changes.
5. **2d, the phone CSS and the header button**, then the browser check at 390 px and desktop on a database copy.

### 2.14 What the page must not do

No words of its own beyond the fixed tables (new ones: `ALOUD_ASSIST` for the labels, `ALOUD_ROW` for row states,
`ALOUD_CARD` for kinds and actions, `ALOUD_STRIP` for "Heard / Typed / Tapped"; every other word is the server's). No
ranking, no list building, no counting of what is overdue or due: the list, its order, its numbers and its title are the
server's. No sentence written by the page is ever sent to be spoken or to a model: the page sends keys, ids, numbers, the
typed line and audio, as today. No confirmation of a hand-off by anything but the dialog's button.

---

## 3. The owner's decisions that touch the page

| # | How the page meets it |
|---|---|
| 1 | One bar, one session; Review mode is today's bar unchanged (2.1, 2.13). |
| 3 | A lookup that needs a yes is the bar's question with Yes / No (area 2's `question`, kind `lookup`); one that goes at once shows in the strip and the wait line. Either way the question is shown. |
| 6 | A tap on a numbered row, opening a row or the task page, sets the focus; the focus line stays `.unsaid` until the server says it was read out here; the remote bar lets a desk tap set the phone's focus (2.5, 2.6). |
| 7 | The page needs the screen on; it calls only server routes, so another caller can use the same core. |
| 8 | The page draws the server's groups and lists; stage 0 moves Today's and Timeline's membership out of JavaScript (section 5). |
| 10, 12 | Send only through the page's dialog; the card and the dialog show the server's mark of what the draft had read (2.7). |
| 11, 14 | A note from a finding and a task from his dictation show as the server's read-back in the strip with a staged chip; a composed task is a card. |
| 15 | A walk's options are the server's; the page draws no Keep there. |
| 16 | Starting on a tab with nothing open says nothing; the page never asks to speak on its own. |
| 17 | A task found by name shows `.unsaid` until read out; a close asked first is the bar's question. |
| 18 | The strip keeps four exchanges; the whole session is the Chat thread the strip's heading links to. |
| 20, 26 | A lookup's answer always lands as a card; the card just said is marked, so "accept" has a visible target. |
| 24 | The list block draws every row; the voice says three. |
| 25 | The two-minute pause stays (`ALOUD_IDLE_MS`); a session starts clean; one live session, with the remote bar elsewhere; any tap on a control stops the voice. |

---

## 4. What must not change, and how that is proven

| What | Proof |
|---|---|
| Review aloud on the walk (stage 1) | The page is not edited. The 180 node-run page tests and the 8 field tests pass unedited; the source checks in the 11 other files pass; `tools/aloud_soak.py` (free by default) passes on a database copy; `tools/aloud_restart.py` on a copy; five Review aloud states (reading, listening, a question, paused, stopped) screenshotted at 390 and 1280 px before and after on the same copy. The node tests stub the server, so only the soak and the screenshots prove the server still answers the page's shapes. |
| The Review-mode bar's markup | The 85 `aloudBarHtml` assertions, unedited; a new test that `aloudFocusHtml()` and `aloudStack()` give nothing in Review mode on Review. |
| The soak's selectors | `#aloud`, `#aloud-row`, `.aword`, `#aloud-q`, `#aloud-type`, the `data-aloud` keys: a new source test lists them. |
| Harness rules | `const aloud` on one line, top-level `aloud…` functions, no code after `//`: today's tests fail when broken. |
| Typing, focus of boxes, one thing at the bottom | `typingNow` never true for a session alone (pinned); new boxes in `isDraftBox`; the stack is never at the bottom. |
| Words | The forbidden-words test reads the new fixed tables. |

---

## 5. What each stage builds of the page

| Stage | Page work | Usable after it |
|---|---|---|
| 0 | Today's and Timeline's group membership read from fields Python sets (area 3), drawn by the same `group` / `arrangeToday` code; Timeline's Overdue follows decision 8 (firm; slipped soft dates in their own section). | The screen and the brief agree on "overdue". No voice change. |
| 1 | Nothing. | Review aloud exactly as today, on the walk. |
| 2 | 2a to 2d above: Talk in the header, the bar on every task tab, the focus line and in-place mark, opening sets the focus, the remote bar, the strip, the numbered list (asks 1, 2, 3, 4, 6 return lists), presses everywhere, the typed box everywhere, the follow. | His asks by voice from any task tab, changes on the focus, the screen to catch up. |
| 3 | A walk's row in front with its options; the first card kind (a task the model composed); Waiting on Today and on an opened task. | Ask 5 and capture by voice. |
| 4 | Finding cards; the lookup question in the bar; the wait line; Add as note. | Lookups with findings he can keep or add. |
| 5 | Prompt cards, the card page, Copy, the machine picker (only machines that fit, the reason for those that do not), the confirmation dialog, the run's state. | Hand-off with one confirming tap. |

---

## 6. Hard cases

| Case | What happens |
|---|---|
| He taps another tab while the voice reads a list | The press stops the voice; uncounted, so a turn on its way is still drawn and a question stays; the session stays live; the stack is drawn on the new tab (or only the bar on Chat, Log, Settings). |
| Review mode, he goes to Today and says "next" | The Review cursor moves; the answer's walk revision redraws the stack with the Review walk's rows; the page reads the new item from the answer path (not from `wire`, which fires only on Review's draw); the walk label links back. |
| He taps a task on the desk while the phone listens | The desk sends the counted focus call; a phone turn not yet written is dropped by the server; the phone's follow sees `said_here: false`, plays the name; a "done" said before the name ended was not staged (server). |
| A list is drawn; another device closes row 1 | Row 1 stays, struck through, "closed since"; no number moves. |
| A new list starts reading; the clip fails | The pending list was drawn while it played; on the failure the working list is drawn again, so the screen shows what "the second one" means. |
| Phone at 390 px with a list, the strip, a card and a question | Sticky: header, state row, focus line, the question in three lines and Yes / No. In flow: the list in its 40 % box, the conversation and Waiting folded to one line each. The tray, if anything is staged, at the bottom as ever. |
| He scrolls the list box while the voice moves on | The `.reading` row is not scrolled into view for 3 s after his touch; the highlight still moves. |
| A new list arrives under his finger | The stack's redraw waits for the click (`afterPress`); its rows ignore taps for `RV_SETTLE_MS`. |
| The focus task is in a folded section, or not on this tab | The in-place mark is not visible; the focus line's tap unfolds, opens the row, or opens the task page (`jumpTo`). |
| The same task drawn twice on Timeline | Both copies carry `.infocus`; details still open on the first copy only (today's rule). |
| The keyboard row cursor and the voice's focus differ | Two marks: `.focus` (keyboard), `.infocus` (voice). `d` acts on the keyboard row, "done" on the focus; each is what the person pointed at. |
| A card arrives while he is answering a walk item | Waiting's count changes (polite region); the server says it at the next pause; the card is marked `.said-now` only once said. |
| "Accept" said while two cards wait | The server takes the one it just said; the page marks only that one. |
| He double-taps Send to… then the confirmation | The confirm button is inert for 600 ms after it is drawn; a second Send of the same card is the same session (area 6). |
| Typing in the bar's box on a phone | `kb-open` hides the bottom bars; the box at the top stays; the detector is deaf while it has focus (today's rule). |
| The page is hidden, or signed out | As today: paused; media keys refuse; the follow stops; the remote bar is not drawn behind the sign-in screen. |
| A page from before stage 2 meets a session started by a new page | `onReturn` holds the reload while `aloudOn()`; the old page sees only today's `live` and its lost line [I]. |
| The service restarts mid-session | The session ends (today's rule); the bar's lost line; the stack is cleared. |

---

## 7. Calls I made

| Call | Trade-off |
|---|---|
| The numbered list is a block above the tab's list; only the focus is marked in place | Robust on every tab and in every case where the rows are not on screen; costs height on a phone and draws a task twice. |
| The stack is outside `#panel`; a third column only at ≥ 1280 px | Never rebuilt by `render`, never covers the list; between 861 and 1279 px and on a phone it pushes the panel down when it grows. |
| The bar stays at the top on a phone | Leaves the bottom rule alone and keeps the typed box above the keyboard; the thumb reaches the top less easily. |
| Entering the Review tab does not switch the session; "Review aloud" does | No surprise switch away from a walk he is in; one more tap to review aloud during an Assist session. |
| Leaving Review keeps Review mode | "Changing tab never changes the session" holds without exception; "next" on Today moves Review's cursor, which the focus line and walk label show. |
| Chat, Log and Settings get the bar but no stack and no start | No task to focus there; the session is never ended by a tab. |
| `j` / `k` do not set the voice's focus; opening does | No spoken name per keystroke; at the desk he opens a row (or taps a numbered one) to point the voice. |
| Presses declared with `data-press`, the server deciding | One mark per control and a source test; a wrong mark only delays a redraw. |
| Four exchanges in the strip; folded on a phone | Enough to catch up, little enough for 390 px; on a phone one tap to see them. |
| Waiting cards on Today (and the opened task), never on Review | Review's count and meaning stay; one more place to know about. |
| A card page `/c/<id>` on a phone | One thing at the bottom holds; a push could later link to a card; a new path for `SHORTCUT_PATHS` and `parseAddress`. |
| Keep the `aloud` names and prefix | The 151 tests keep driving the controller unedited; the code's names say "aloud" for an assistant. |

---

## 8. What I assume from the other areas

| Area | I assume | Shape the page relies on |
|---|---|---|
| 1 (walk) | Review's routes and View shape (`/api/review/pass*`, `rp.view`: `cursor_key`, `current.spoken`, `ahead`, `list`) are unchanged through stage 1 and stay Review mode's. | A non-Review walk view: `{id, rev, kind: 'review'│'list'│'one', title, cursor_n, working: {list_id, rows}, pending: {list_id, rows}│null, front_options: [{id, label, key}]}`; a row `{n, task_id, key, name, fact, state: 'open'│'closed'│'changed'│'gone', read, staged}`. Moves and decisions by routes that take `from` and count a press. |
| 2 (session) | `POST /api/aloud/start` takes `tab`, `focus_task_id` and `walk: 'review'│null`; a route that makes the Review walk current; every route a hand uses counts the press, and a list of those routes the page's test can read. | `GET` "now": `{live: {id, device}, revs: {strip, walk, focus, cards}, claude, focus: {id, name, n, said_here}}`; `GET` strip `?limit=4`: `[{seq, by, heard, said: [{text, clip_id}], tasks: [{id, name}], staged}]`; `POST` focus `{session_id│null, task_id, by: 'row'│'open'│'list', n}` → `{focus, clips}` or `{remote: true}`; speak `{say: 'focus'}`; the say answer carries `walk`, `focus`, `revs`; a question may be of kind `lookup`; `GET /api/aloud` says whether Assist mode is on. |
| 3 (views, words) | Every row's `name`, `fact` and the list's `title` are the server's words; a clip that names a row carries `row: n`; Today's and Timeline's membership is a field Python sets (stage 0). | — |
| 5 (cards) | A holding place readable by state and by task, with a revision; accept, discard, undo, edit by route, each counted; `said_id` for the card just said. | `{id, kind: 'finding'│'task'│'prompt', title, created_at, about: {task_id, name}│null, fields, said, state}`; finding fields `answer, source_host, source_url, confidence_words, asked`; task fields `name, project, due, due_words, effort`. |
| 6 (hand-off) | Prompt card fields; a page-only confirm route that makes the token and returns what the dialog names; a send route that takes it. | `summary, prompt_text, read_mark, may_run_on, machines: [{name, fits, ready, why}], folder, where, may_do, budget_usd│null, run: {state, cost, last_message}`. |

---

## 9. Questions only the owner can answer

None that would change this design. The one I weighed, whether entering the Review tab should switch a live session to
Review, I decided (section 7); he can reverse it later without a change of structure.

---

## 10. What I did not verify

- Nothing was rendered: the sticky heights at 390 px, the third column at 1280 px and the sketches are inferred from the CSS
  (`app.css:1206-1284`, `:47-56`), not seen.
- Whether iPhone Safari keeps the panel still when the stack above it grows (scroll anchoring) [U]: the design avoids growth
  inside a press but does not avoid it altogether.
- That only the two named tests pin Review-only behaviour: found by searching for the gates, not by running the suite with
  the gates removed.
- That a source test can tell which functions reach a counted route from `data-press` markup: plausible, not tried.
- That the soak's selectors are all it depends on: read in `tools/aloud_soak.mjs`, not run.
- The other areas' routes and shapes in section 8 are assumptions; none exists yet.
