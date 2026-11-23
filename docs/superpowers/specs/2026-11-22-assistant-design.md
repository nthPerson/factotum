# The assistant: one spoken session on every task tab

Design, 2026-11-22. Written from the owner's decisions (`docs/superpowers/research/2026-11-22-assistant/10-decisions.md`,
cited **D1** to **D26**), the feature catalogue (`00-feature-set.md`) and six design notes in
`research/2026-11-22-assistant/design/` (cited **N1** walk, **N2** session, **N3** views, **N4** page, **N5** outside
information, **N6** hand-off). **Owner** marks what he decided. **My call** marks a choice of a note or of this document
that he has not seen; section 12 lists them. Facts about today's code were read by the notes at commit `db5dfbc` and are
cited as `path:line`. Where the notes disagreed this document chose; section 13 records each choice. The notes hold more
detail (full template lists, column comments, hard cases); a builder reads the note for his stage beside this document,
and this document wins where they differ. Appendix 14 carries the three pieces of the notes every stage plan needs, with this
document's changes to them marked, and says where the rest is found.

**Words, each defined once.**

| Word | Meaning |
|---|---|
| Tray, staged, Apply | The app's words. Changes wait in the tray (staged) until the owner applies them in one batch that can be undone. |
| Session | One stretch of talking with the assistant. One is live at a time, across devices. |
| Walk, cursor | A server-held, ordered list of items; the one item of it that is in front. |
| Focus, focus token | The one task that "done" or "move it to Friday" acts on: the cursor of the session's current walk. The token `"<walk id>.<cursor revision>"` names "this focus" in a turn, a question and a heard record. |
| Working list | The walk most recently read out as a list. "The second one" resolves against it. |
| View | A named question about the task list that Python answers the same way every time. |
| Review mode, Assist mode | The session's current walk is the Review walk; or it is any other walk, or none. |
| Fast path, model path | Python understands a whole short utterance, with no model; or the sentence goes to the session's Claude process, the one `claude` program kept open for a session. |
| Press | A tap the server counts. A spoken turn that began before it and has not written yet is dropped. |
| Read out, read-back | Said by the voice from the database and reported by the page as heard to the end or cut short by a press; the server saying what it understood or staged. |
| Gap | A moment when something that waits to be said may be said: nothing is playing, no question is pending, no reply is in flight, and the page is shown. Never while the session is Paused, except right after a Resume. |
| Card, holding place | A thing that waits for accept, edit or discard; where cards are stored. |
| Reader run, finding | A separate headless Claude run that reads the open web, holding no tool that changes anything and nothing of his but the question; what it hands back, in fixed fields. |
| Gate | A request a model makes to Python that goes ahead only on the owner's say. Never a tool the model can carry out itself. |
| Hand-off, machine, wrapper | A prompt drafted for a Claude Code session; a named place it can run; the one small program there that Factotum may start. |
| Bar, stack, strip | The sticky line under the header; the block holding the numbered list, the strip and waiting cards; the panel that shows the conversation. |

## 1. Intent

After his first live session of Review aloud ("It was awesome. Everything worked flawlessly") the owner asked for the same
interactivity "on the Today page and anywhere else we are capable of interacting with tasks", so that Factotum "acts as a
generalized personal assistant that I can call on to help us manage our busy lives", "more of a flexible personal assistant
than just a task tracker". His example asks, verbatim:

1. "what's the most important thing I could be working on right now"
2. "read me the top overdue item"
3. "what should I be working on for the DiCE Lab"
4. "I've got 10 minutes, find me the most important task that I could finish right now"
5. "I want to clean up my tasks, let's step through them and discuss changes and update"
6. "what tasks do I need to have done in the next week"
7. "or any question that will enable this app to operate as more of a flexible personal assistant"

He named three settings of use: on the go and unable to look; the phone on a counter, with glances; looking at the screen
but talking. "Everything will have to work by ear alone while also having a visual representation that the user can follow
[on] both mobile and desktop form factors." The screen is for catching up: "sometimes we get distracted and miss certain
details".

He wants outside information in the first build (web searches, and "mainly my custom MCP Claude Context"), a Settings
list "for tuning the assistant to what I find I want it to be capable of", and delegated work as prompts that are "easy to
get moved into a Claude Code session". Safety is expected: "prompt injection and other safety concerns are gonna be quite
important". He cares more about a natural exchange than about Claude usage, and wants every cost measured and visible.

Success, in his terms: from any task tab he taps once and talks, and what he hears, what he sees and what gets changed are
the same thing.

## 2. Goals, non-goals, anti-goals

**Goals**

1. One session and one bar on every task tab; Review aloud is one mode of it (**Owner**, D1).
2. A ranked or listed answer comes from definitions in Python that the screen reads too (**Owner**, D8). A model never ranks.
3. A change by voice lands on the focus and nowhere else, only after the task was read out; it is staged, read back by the
   server and can be undone (D6, D17).
4. The numbers he heard keep their meaning until a new list has been read out.
5. He can step through any list, and add a task by voice (D14, D15).
6. He can ask the web, whole pages included, and his own Claude Context (**Owner**, D2, D3, D13).
7. He can ask for a prompt for Claude Code: a card he copies, or sends to a machine with one confirming tap (D9, D10).
8. Everything works by ear, with a drawing at phone and desktop width that lets a glance catch up.
9. Every run's cost is measured and shown; everything that leaves the machine is logged.
10. Review, its tests and its soak behave exactly as today on the new foundation (stage 1).

**Non-goals** (deliberately not built)

| Not built | Why |
|---|---|
| Mail by voice; changing the calendar | **Owner**: mail "not in the first version". The calendar was not asked. |
| Sending a hand-off on a spoken yes | D10: the screen only. The token is built so it can be switched on later. |
| Skills and plugins on the Settings list | **Owner**, D4: "Skills can come later if we find they are needed." A chosen skill cannot load without 22 bundled ones (`09-probe-skills.md`). |
| Outside servers that are not his own | A third party's server is a way out; it waits for a reader route (5.13). |
| The assistant speaking first | D16. A lookup's answer he asked for is not speaking first. |
| The phone locked; the Claude app, a Siri shortcut, a native app as callers | D7: the page with the screen on. The core is callable without the page, so each is a later caller. |
| `claude --bg` and cloud routes for a hand-off | A `--bg` session waits at a prompt with nobody there. The cloud sends code off his machines. |

**Anti-goals** (it has failed if any is true, even if it "works")

- A change lands on a task he did not just hear named.
- The voice and the screen disagree about a list, its order, or what "overdue" means.
- A number he heard comes to mean another task.
- A model's own ranking or retelling is presented as Factotum's answer, or a model says what was staged.
- Something leaves the machine outside the rules of 6.4.
- A second copy of the pass, of the decision rule, or of the sentences about a task.
- Review behaves differently after stage 1, or a tap is ignored because the app is talking or thinking.

## 3. Constraints

**Standing rules** (10-decisions §6, CLAUDE.md)

- SQLite is the source of truth. Claude decides, Python writes: every task change is a batch that can be undone.
- Person-specific facts (machines, hosts, folders, projects, aliases, sources) live in config, never in code.
- A scheduled paid run is off unless switched on; a paid run that only follows something he did may be on by default; every
  cost is measured and shown.
- Text written by others is data, never instructions. Two words (those the forbidden-words test names,
  `tests/test_stage4_agent.py:462`) appear in nothing he or an agent reads.
- The matcher takes whole utterances only. A spoken yes must be a plain yes heard clearly. A tap always wins. The server,
  not the model, says what was staged.
- Builds go stage by stage, checked in a browser at desktop and 390 px on a database copy. The live service is never a test
  bed.

**The phone, the browser, the server**

- Audio, the microphone and the clipboard work only inside a tap. The page pauses when hidden and the installed app works
  only in the foreground, so "on the go" means screen on (D7).
- The page is one script with no build step. `render()` rebuilds `#panel`, so nothing of a session lives there. On a phone
  one thing sits at the bottom (`app.js:1923-1925`). The page tests cut the controller out by pattern: `const aloud = …` on
  one line and every top-level `function aloud…` (`tests/test_aloud_page.py:24-40`).
- The session's Claude process is ended at its start if it lists any tool that is not Factotum's (`runner.py:336-349`,
  pinned at `tests/test_runner_kept.py:206`, `:217`). That check does not change.
- A write on the API's shared connection takes `commit_lock`, never across a run or a network call. A headless run cannot
  answer a permission prompt. The service's unit kills its whole control group at a restart
  (`deploy/factotum.service:23-24`).

## 4. Approaches

Three ways to build it into Factotum were put to the owner.

| | What it is | Gains | Costs |
|---|---|---|---|
| **A** | One session with two sources of focus: Review's pass untouched, plus a new working list beside it. | The most-tested code is not moved. Usable sooner. | Two cursors, so two guards, two ways to draw a list and two ordinal resolvers, for good. |
| **B** | A second assistant beside Review aloud, merged later. | Cheapest now. | Two bars and two sessions; the merge is the work of A or C anyway. |
| **C** | One general walk replaces Review's pass. Review is "the walk over the Review queue". A single task in focus is a walk of one. | One engine, one guard, one focus. Every later list is a kind, not a rebuild. | The first stage rebuilds the most-tested code and ships nothing new. |

The lead recommended A. **Owner chose C**: "I think that we should build it the right way from the start, and I'm inclined to
pick Option C for that reason. Let's go with C."

What C demands: stage 1 moves Review onto the walk and must be invisible. About 990 of the suite's 1,858 tests (`def test_`
lines in the Review, aloud and tray files, N1) and the twenty-minute soak must pass on the new foundation. So stage 1 is four
steps, each with the suite green, and the first records the old code's own answers (9.2).

## 5. The design

### 5.1 The shape

```
 page (app.js)                     server                                      children and outside
 bar, stack, taps ───────────────► routes (each press counted) ─┐
 mic + detector ─ clip / text ───► aloud/core.turn               │
                                     ├ fast path: match_in ──────┼► views (definitions) ► walk ► tray
                                     └ model path ───────────────┼► the session's Claude process (Factotum's tools only)
 <audio> ◄── clips ◄────────────── spoken, SAID tables           │     └ src_* read tools ► his own source
 cards, dialog ── tap ───────────► gates: lookups ───────────────┼► reader run (WebSearch, WebFetch; only the question)
                                          handoffs ──────────────┴► wrapper on a machine ► claude -p (his own session)
```

The server holds everything that decides: the session, the walks, the focus, the matcher, questions and tokens, every
sentence. The page holds what only a device can: the microphone, playback, "heard to the end", taps, drawing.

### 5.2 The walk, and Review as one kind (N1)

**What a walk is.** An ordered list of item keys with a cursor. It never holds what an item says or what was decided: every
read builds the items from the walk's source and their states from the tray's `decides`, as the pass does today (CLAUDE.md,
"A pass holds keys and order"). Every write starts with `db.begin_write`, is compare-and-set on `rev` and does not commit. A
relative move names the item it moves from. A read writes nothing.

**Kinds.** What is Review's own, today woven into `review_pass.py` (`:184-297` the plan, `:497-571` the write, `:576-953`
begin, move, decide, groups, after an Apply), becomes a kind: a named bundle of hooks the engine calls. The engine,
`factotum/walk.py`, holds no branch on the kind; a test pins that it imports none of `review_queue`, `review_pass`,
`suggestions`, `recommend`, `lifecycle`.

| Hook | `review` | `list` (a working list) | `one` (a walk of one) |
|---|---|---|---|
| Shared | One live walk for every device, a day long | Owned by a session | Owned by a session |
| Source | `review_queue.items` | The stored keys only | The one key |
| Arrivals | Yes; urgent ones right after the cursor (`:279-283`) | None: the order read is the order kept | None |
| States | waiting, passed, decided, answered, gone | waiting, passed, decided, **closed** (keeps its place and number) | as `list` |
| Groups; checkpoint | Alike new tasks; "Items per sitting" | None; the same key, only while stepping | None |
| On open; on arrive | The day's link suggestions (`:593`); the offered stamp (`:549-554`) | Nothing | Nothing |
| Offers | Today's options (`:1048-1091`) | done, drop, later, reopen, pin, long-term, the editor's keys. Never keep, `rec`, `keep_all` | as `list` |
| Stage | Today's three branches (`:713-732`) | `review_decide.plan(..., reviews=False)`, then `tray.write` | as `list` |
| Moves on after a decision | `_decision` (`:802-823`) | Only while stepping | Never |
| Ends | applied, finished, replaced, another_day | replaced, finished, session_ended | as `list` |

Groups are an engine concept (an item with members); forming them is Review's hook. An ended walk is final.

**Only Review reviews** (**Owner**, D15; read wide, **My call**). `review_decide.plan` gains `reviews: bool = True`. With
False, a Later sets only `snoozed_until` (today it also stamps `last_reviewed_at`, `review_decide.py:447`) and no decision
judges pending evidence (`:429-432`). Keep is refused. "Next" in a list marks the walk's own item row, never a task.

**Which walks live at once.** Review's walk: at most one, shared, exactly today's pass. Per session: at most one live `list`
and one live `one`. No stack. The session row points at its current walk (`walk_id`, whose cursor is the focus) and its
working list (`list_walk_id`). A new list ends the old one `replaced`; its rows stay. "The list before" is a new walk copied
from it (`parent_id`). Session walks end with the session.

**An empty view makes no walk.** A view that finds nothing begins nothing: the working list, the current walk and the
focus stay as they were, and only the view's "Nothing …" sentence is said (5.9). So an empty answer never ends a list he
is still talking about.

**A list does not step until asked.** Before "step through them" a decision leaves the cursor where it is, so "it" never
moves silently. `walk.step` (stage 3) turns stepping on: Next, the checkpoint, Back and coming round, as in Review.

**Interface** (`factotum/walk.py`; the signatures are in appendix 14.1). `begin`: a shared kind
resumes its live walk; a session kind ends that session's live walk of the kind and inserts a new one over at most 500
keys. `move`: `next back goto first continue end`, naming the item it moves from; it raises `cursor_rev` when the cursor
changes. `decide`: the kind's offers, stage and moves-on. `step`, `end`, `end_session`. `after_apply`: every live walk
holding a decided key notes the batch, and each kind decides whether it ends. In stage 1 only Review's walk is told, as
today (`tray._after_apply` calls `review_pass.after_apply`). From stage 2 `tray._after_apply` calls `walk.after_apply`,
which tells every live walk: a `list` or `one` walk notes the batch on its item and never ends on an Apply, so an item set
for Later in a list stays decided and does not read as waiting again. `seen`, `said_by`, `mark_read`. `front`,
`front_seen`: the stored cursor, and the cursor as the plan draws it, in today's format. `members`, `arrived`,
`started_at`: today's three raw SQL reads (`turns.py:682-700`, `review_mcp.py:554`, `:781`). `snapshot`, for a `list` or
`one` walk: `{id, kind, rev, cursor_rev, state, cursor_key, stepping, view, counts, items: [{key, n, task_id, state,
changed, read}]}`, where `n` is the place as stored and is never renumbered; it works on an ended walk. Errors: `NoWalk`,
`Ended`; `Refused`, `Gone` and `Stale` are `review_decide`'s.

**Review on the engine.** `factotum/review_pass.py` stays as Review's kind and its facade, with every public name and
signature (`begin_or_resume`, `move`, `decide`, `regroup`, `after_apply`, `seen`, `said_by`, `view`, `entry`, `options`,
`plan`, `now`, …). Each write delegates to the engine. The View code (`:1004-1314`) stays word for word, which is why every
route answers what it answers today. The tests monkeypatch those names (`test_review_pass.py:722`, `:799`;
`test_aloud_api.py:550`), so callers keep calling the facade. Storage is in 5.15; the move is in 9.2.

### 5.3 The session and the focus (N2)

**The session** keeps today's row, `aloud_sessions`: one live, taken over by a start elsewhere (`session.py:113-132`), ended
by stop, by half an hour of quiet, by a service start (D25). It points at walks (columns in 5.15). A session is in Review
mode while its current walk's kind is `review`; there is no flag.

| Start | What happens |
|---|---|
| "Review aloud" on Review | Begins or resumes the Review walk and makes it current, exactly as today. |
| Talk, with a task open | A walk of one on that task; the server reads its line first (D6). |
| Talk, with nothing open | No walk, nothing in focus. It says nothing and listens (D16). |

Changing tab changes nothing on the server. "Back to review", or a tap on "Review aloud" during an Assist session, makes the
Review walk current again; the working list is kept. Each session starts clean: an ended session's walks and strip are never
current again (D25).

**How a task comes into focus:**

| How | Walk | `focus_how` | A close asks first |
|---|---|---|---|
| A view's first task, on either path | A new list walk, cursor on 1 | `view` | When heard loosely |
| "the second one", "and after that" | The working list's cursor moves | `view` | When heard loosely |
| "next", "back", "skip"; Review's moves | Cursor moves | unchanged | As today |
| A tap on a row, or an opened task (D6) | A walk of one | `tap` / `opened` | When heard loosely |
| A spoken name or number, found by search (D17); the model naming an id the server gave it | A walk of one, through `assistant_focus` | `named` / `model` | **Always** |
| A task added by voice (stage 3) | A walk of one | `added` | When heard loosely |
| An answer to "Which one, A or B?" (no colon: stage 0, Ruling 10a) | A walk of one | `choice` | **Always** |

**The read-out rule** (**Owner**, D6, D17). In Assist mode a spoken or model change acts on the focus only when the
session's `focus_heard` equals the focus token. A focus that changed by a tap, on any device, is not heard until its line has played on the listening
device: the page learns the new token from `GET /api/assistant/now`, asks for the line's clips and reports
`POST /api/assistant/heard`. A spoken change that arrives before that is not staged: the server reads the task's line and
asks the change as a yes or no question bound to that token. A typed turn counts the focus on the screen as heard, as today
(`turns._typed_read`).

**Who may report "heard".** A take-over is a new start, and a start makes a new session row (`session.py:113-132`), so
only one page ever holds a session. `POST /api/aloud/start` hands that page a random page token in its answer; the server
keeps only its hash on the session row. The page keeps it in memory, never in browser storage. Every "heard" report
(`POST /api/assistant/heard`, and from stage 3 `POST /api/cards/{id}/heard`) carries `session_id` and `page_token`. The
route answers 409 for a session that is not the live one, and 409 for a page token that is not that session's. A page that
draws the remote bar, or a second tab, therefore cannot mark anything heard (W2).

**In Review mode "heard" is today's rule and no other.** `focus_heard` is neither read nor written while the current walk
is Review's. The item in front counts as read out when `review_pass.said_by(row, "aloud")` holds it, which
`POST /api/aloud/said` writes (and a typed turn, as today). The model's focus tools pass or fail "heard" on that record
alone, with today's answer: a decision on an item not read out is read back and asked first. Two existing tests pin it and
keep passing in stage 2 with only the tool's name changed: `tests/test_mcp_aloud.py::test_a_risky_close_asks_through_the_session`
(the "not looked at yet" read-back) and `::test_an_unheard_later_is_asked_with_its_day_as_said`. A new test,
`tests/test_mcp_aloud.py::test_review_mode_heard_is_todays_rule`, sets `focus_heard` to a wrong token and to the right one in
Review mode and gets the same answers both times.

**The working list changes only when read out.** A new list walk is current at once, so its first task is the focus. It
becomes the working list when its first page was heard to the end, cut short by a press, or asked by a typed turn. Until
then `pending_walk_id` names it, and a place still resolves against the list before: its stored order is read, and the task
found becomes a walk of one (**My call**, 13 A3).

`factotum/aloud/focus.py` is the one reader other areas call: `focus.current(conn, session_id) -> {walk_id, key, task_id,
token, how, heard} | None`, `focus.task_id(conn, session_id)`, `focus.read_out(conn, session_id, task_id) -> bool`.

### 5.4 The guard, and what counts as a press

`session.guard(w, sid, seq, presses, focus, *, seen_focus=None, need_heard=False)` runs inside every write a turn makes,
right after its `BEGIN IMMEDIATE`. It generalises today's (`session.py:262-280`) and answers: `ended` (the session is not
live); `newer` (a later turn opened); `pressed` (a press was counted since the turn opened); `moved` (the token the turn
named is not the current one, asked from the row and then, on a mismatch, from the cursor as the screen draws it);
`unheard` (`need_heard`, and `focus_heard` is not that token); `late` (past `SAY_LATE_S`). `unheard` exists only in Assist
mode: while the current walk is Review's, `need_heard` adds nothing to the guard, and the review tools' own check on
`review_pass.said_by` decides, as today (5.3). `assistant_guard` keeps its nonce
check and passes the open Claude turn's token (`claude_front` now holds it). Every tool that writes a task change, an add, a
card or a gate request runs the guard. A tool's record of what it handed the model (5.6) is not such a write and does not
run it.

**Presses.** `session.pressed(conn)` is unchanged. Today four Review routes call it (`api.py:918`, `:959`, `:1031`, `:1045`)
and `/api/tray/ops`, `/api/add`, `/api/batches/apply` and undo call nothing (`api.py:868-882`, `:663-704`). From stage 2 one
table, `api.PRESS_ROUTES`, names every route a hand uses, and a test classifies every `POST`, `PUT` and `DELETE` under
`/api/` as either in it or in `NOT_PRESS` with a reason. The press column of 5.16 is that table. Not counted: `/api/tray/carry`
(a one-time hand-over), `/api/commands` (it parses and writes nothing), the routes the voice itself uses, Settings, push, and
chat turns (they stage nothing). A press on another device about another task still drops a turn in flight. A tap wins.

### 5.5 The fast path (N2)

`match.match_in(text, st: MatchState, *, today, now) -> Match | None` is pure. Today's `match.match` (`match.py:297-314`)
becomes its Review branch, called unchanged. `aloud/state.py:state_of(conn, cfg, today, sid)` builds the state and only
reads.

| Field of `MatchState` | Values |
|---|---|
| `question` | None, or the pending question's kind: `decide`, `apply`, `heard`, `day` (today's), `choice`, `lookup`, `note` |
| `review` | None, or Review's sub-state and the item's options |
| `focus` | None, or `{kind: task\|card\|group, open, heard}` |
| `list` | None, or `{n, read, page_left, view, takes_window}` |
| `stepping` | The current walk is a list being stepped through |
| `card` | The card just said, or None |
| `projects` | Exact names and `heard_as` aliases from config |

**Order; the first that takes the whole utterance wins:** the open question; the card just said; session asks; in Review
mode, today's Review table; references to the working list; changes on the focus; walk moves; views; capture.

**The rule.** Every entry is fixed words; or fixed words and one closed slot; or a fixed lead and the whole rest as his own
dictation. Never a value out of the middle of a sentence. Slots: `<nth>` first to tenth and last; `<day>` what
`dates.resolve_spoken` reads; `<window>` what `dates.resolve_window` reads; `<minutes>` 1 to 480; `<time>` what `match.clock`
reads; `<project>` an exact configured name or alias. The loose path (`EAR_LEAD`), the courtesy rule, `BACKCHANNEL`,
`MIN_WORDS` and the plain-yes rule apply to every entry as today. "actually" joins `match.LEAD`.

**The first build's table, in full.** His real use tunes it (D26). The last column says the stage that first carries a
row. Until that stage the entry is not in the table: `match_in` does not understand it, and the utterance is treated as any
other unmatched one (the model path when it qualifies as a sentence, else the recovery ladder below).

| Kind | Whole utterances | Acts | First built in stage |
|---|---|---|---|
| Answer | "yes", "no", a `<day>`, "the first", "the second", "the other one" (to a choice) | The open question. | 2 |
| Card | "accept", "discard" | The card just said, and no other (5.12). | 3 |
| Session | "what's staged", "undo", "undo that", "apply", "pause", "hang on", "that's all", "say that again", "where were we", "what can you do", "what can I say", "help", "what's waiting" | As today. "Where were we" says the focus line and the last thing staged. "What's waiting" says unheard cards one at a time. | 2; "what's waiting": 3 |
| Mode | "back to review", "let's review", "review" | The Review walk becomes current. | 2 |
| Reference | "the `<nth>`", "the `<nth>` one", "number two" (to ten), "tell me the `<nth>` one", "read me the `<nth>` one", "that one", "which one was that", "and after that", "the next one", "the one before", "more", "read them again", "what about `<window>`", "step through them", "go through them" | The working list's cursor. "More" is the next page of three, else the focus's details. "Read them again" reads the stored list from the top and does not run the view. "What about `<window>`" runs the list's view again with the window replaced. | 2; "step through them", "go through them": 3 |
| Change | "done", "mark it done", "drop it", "keep it", "later `<day>`", "move it to `<day>`", "make it firm", "not firm", "pin it", "unpin it", "remind me `<day>` at `<time>`", "put it under `<project>`", "note `<rest>`", "note that `<rest>`", "I meant `<day>`", "`<change>` the `<nth>` one" | Staged through `walk.decide` or the editor's keys. A compound ("drop the second one") moves the focus to the second, reads its line and asks the change. Outside Review, "keep it" takes back a staged close on the focus, else says "Left as it is." | 2 |
| Walk | "next", "skip", "back", "keep going", "keep" | The cursor moves. Outside Review "keep" is "next": it stages nothing and stamps nothing (D15). | 3 (in Review mode these are today's Review table, unchanged) |
| View | "what's most important", "what should I work on", "top overdue", "read me the top overdue item", "anything overdue", "what's overdue", "what's due `<window>`", "what's on `<window>`", "due in the next week", "what's pinned", "who am I waiting on", "who's waiting on me", "how many open tasks", "I've got `<minutes>` minutes", "I have `<minutes>` minutes", "`<project>` tasks", "for `<project>`", "go through the `<project>` ones" | The view runs, a list walk is made, its page is said (5.8, 5.9). A view that finds nothing makes no walk (5.2). | 2 |
| Capture | "add a task `<rest>`", "add a task to `<rest>`", "new task `<rest>`", "remind me to `<rest>`" | 5.7. | 3 |
| Fixed reply | "send it" | "Sending needs a tap on the screen." | 5 |

Of the 62 catalogue utterances (`01-asks-and-conversation.md`, appendix A), 34 take the fast path outright and 4 more in a
state. N2 §2.5 lists them by number and path (appendix 14.4); a builder turns that paragraph into a parametrised test, each
case marked with the stage of its row above.

**Not understood.** The session counts consecutive misses. One: one of two short fixed sentences, alternating. Two: what can
be said in this state, built from `MatchState`. Three or more: nothing is said and the strip shows the examples. Silence is
never an answer; the page pauses after two minutes, as today (D25).

### 5.6 The model path (N2)

The session's Claude process keeps its command line, its start check, its nonce and `DISALLOWED_KEPT` (`runner.py:312`,
`:320-349`). Every tool is `mcp__factotum__…`.

| Tool | Stage | What it does |
|---|---|---|
| The 22 read tools of today | 2 | Unchanged in what they return. Each is wrapped to record what it handed the model (below). |
| `assistant_view(view, words, step?)` | 2 (`step`: 3) | A view's name from the fixed set and its parameters as words: a project as heard, a window as said, minutes. Never ids. Python resolves the words, runs the view, makes the list walk current, records the ids in `assistant_seen`, and answers `{status, count, left_out, refs: [{ref, name}] (at most 20), understood}`. **The server says the list the moment the result is in.** Model text written after the call in that turn is shown on the strip, never spoken. A view that finds nothing answers `{status: "none", count: 0, left_out, understood}`, makes no walk and changes neither list nor focus; the server says the "Nothing …" sentence. **One view per turn:** a second call in the same turn changes nothing and gets one fixed refusal (in `ASSISTANT_SAID`). `step` is refused the same way until stage 3. |
| `assistant_focus(refs)` | 2 | One ref or two, only ids in `assistant_seen`. One: a walk of one; the server says its line at the end of the turn, and nothing in that turn may change it. Two: the server asks "Which one, A or B?" (no colon: stage 0, Ruling 10a). |
| `walk_move`, `focus_more`, `assistant_status` | 2 | Today's `review_next`, `review_more`, `review_status`, on the current walk and the focus. |
| `focus_decide`, `focus_edit`, `focus_undo` | 2 | Today's `review_decide`, `review_edit`, `review_undo`, bound to the open turn's focus token instead of the pass's cursor (`review_mcp.py:1574`), with `need_heard` on. In Assist mode that is the `focus_heard` check; in Review mode it is today's check on `review_pass.said_by` and no other (5.3). `focus_edit` gains `waiting_on`: a name in words, never an address. |
| `add_task(name_words, day_words?, time_words?, project_words?)` | 3 | 5.7. |
| `lookup_request(question, about)`, `finding_note(card, target)` | 4 | The lookup gate; a note from a finding (5.11). |
| `src_<id>_<tool>` | 4 | Read tools of his own sources (5.13). |
| `handoff_folders`, `handoff_draft`, `handoff_revise`, `handoff_status` | 5 | They write only a card (5.14). No tool sends. |

The list is pinned today at 28 tools (`tests/test_mcp_aloud.py:108`). The pin is rewritten on purpose in stage 2 and grows
on purpose in each later stage. The connector and the skill server keep the `review_*` tools under today's names; none of
the tools above is offered to them or to a chat turn.

**Every tool records what it handed the model.** In aloud mode `mcp_server` wraps every tool the session's Claude process
can call: the 22 read tools, the tools above, and from stage 4 each `src_<id>_<tool>`. One table, `ALOUD_RECORDS`, holds a
fixed entry per tool: how to find the task ids in its result, and whether its result is text others wrote (mail, Slack,
Discord, recordings, calendar events, a task whose source is not his own; from stage 4 a source's result and a finding).
After the tool returns, the wrapper writes the ids to `assistant_seen` and, for others' text, one `assistant_read` row,
through the aloud server's writer in one short transaction of its own. If that write fails, the tool answers an error and
hands the model nothing, so the model never holds an id or a text the record does not. What a tool returns is not changed.
A new test, `tests/test_mcp_aloud.py::test_every_aloud_tool_records_what_it_returned`, lists the tools the aloud server
offers, fails for one with no entry in `ALOUD_RECORDS`, and calls each to check both tables.

**When the model cannot run.** Assist mode does not depend on the model. When `review.aloud.sentences` is off, the
session's budget is spent, or Claude has no login or no program, a sentence the fast path does not take gets today's fixed
sentence for why (`Assistant.why_not`'s `spent` or `no_claude`; with sentences off, today's "which isn't an answer here"),
once, and then the recovery ladder of 5.5, whose second step names the short forms. Today's two "why" sentences end by
naming Review's options ("Say keep, done, later, or tap."); in Assist mode each has a twin in the same table without that
ending, because the ladder says what can be said here (wording: section 10). Assist mode stays on with the fast
path only: views, references, changes and capture all still work.

**The message** stays one JSON value on one line, built by the server (today `assistant.py:279-310`); it gains `mode`,
`focus`, `list`, `walk` and `card`. Appendix 14.2 lists every field.

**The prompt** is `prompts/assistant.md`, replacing `prompts/aloud.md` and keeping every rule of it. It adds: for any ranked
or listed question call `assistant_view`, say at most one sentence before it and nothing after; never name a task Factotum
did not give you; you can change only the focus, and never in the turn you brought it into focus; a person is `waiting_on`
by name only; ask for "done when" before drafting a prompt when neither he nor the task says it; each thing you cannot do is
one sentence; a sentence plainly not meant for you gets no answer.

**The reply checks stay**, every one: `clean_sentence`, the claim tiers read from the tray, "Nothing new was staged.", the
server's read-back, `MAX_SPOKEN`, tool results matched to their calls by id (`assistant.py:122-188`, `:1206-1252`). Two are
new: after `assistant_view` nothing more of the model's is spoken that turn; a model sentence that names a task of that
turn's list is dropped. "Names a task" has one meaning, so a test can check it: after `spoken.flat` and case folding, the
sentence holds, as whole words in order, the task's short name (`spoken.short`) or the first five words of its name. The
list is the `refs` the turn's `assistant_view` answered.

### 5.7 Confirmation, capture, the record, the core (N2)

**Confirmation** is one table in Python, `aloud/confirm.py:needs_ask(change, focus_how, heard, loose_or_quiet)`; section 6.3
gives it. Every ask reuses today's single-use token (`review_mcp.py:833-860`), bound to the session, the focus token, the
change and the tray's revision. Only the fast path's plain yes heard clearly, or a tap on Yes, takes it.

**Apply, and what its batch says.** Every Apply goes through the one `tray.apply`. Checked in the code at `db5dfbc`:

| Apply | Call | Batch source | Cause |
|---|---|---|---|
| A tap on Apply, any tab (today, unchanged) | `POST /api/tray/apply` (`api.py:908-920`) | what the page sends: `review` with `finish` from Review's Apply, else `ui` (`app.js:847`) | `{"applied_by": "page"}` |
| A spoken "apply" in Review mode (today, unchanged) | `review_mcp.apply` (`review_mcp.py:1430-1431`), `finish=True` | `review` | `{"kind": "review", "pass": <id>, "applied_by": "said"}` |
| A spoken "apply" in Assist mode (new, stage 2) | the same function, `finish=False` | `review` | `{"kind": "assistant", "session": <id>, "applied_by": "said"}` |

`tray.apply` adds `staged_by` to each cause. `said` and `page` are `mcp_server.HAND_APPLIED`, so the rule "a `review` batch
names who applied it" holds: the new batch is the owner's for the hourly cap (`direct_used`) and for `known_recipients`
(`_spoken_applies`), exactly as a spoken Apply in Review is today. `finish=False` because only Review reviews: an Apply
from Assist mode never marks the day reviewed, as an Apply from Today's tray does not today. The tray is one tray, so it
may also apply decisions staged in Review; `walk.after_apply` then tells Review's walk as it tells the session's (5.2).

**A task added by voice** (**Owner**, D14), `aloud/capture.py`. On the fast path the lead is fixed and the rest is his: a
trailing day or time is read by the date readers, and everything else, as heard, is the name. On the model path,
`add_task`: Python makes the task at once only when the name's words are one unbroken run of this turn's heard words
(`capture.dictated`). Otherwise the model composed it, and it becomes a card of kind `task`. A task is made by one call to
`by_hand.add` (`by_hand.py:111-147`): one batch, Source Manual. It already takes `fields=`; it gains two arguments and no
more. `reminders=` is a list put on the create change as its `reminders`, so "remind me to … at 5" makes the task and its
reminder in the same create (`batches.py:164-169`); today's `fields` path has no way to carry one. `cause=` is passed to
`batches.apply` (`{"by": "said", "session": <id>}`). The new task becomes the focus, heard by its own read-back. "Undo"
takes back the newest thing the session did: a tray write (stage 2), and from stage 3 also a batch or a card decision.

**One conversation record** (**Owner**, D18). One `chat_threads` row per session, origin `assistant`. Every turn writes two
`chat_messages`, what was heard and what was said, with `via` and a new column `about` holding the focus key. A Review
card's conversation is its own thread joined with the session messages about that card, so `Assistant._thread`
(`assistant.py:1319-1330`) goes. The thread is read-only on the Chat tab (**My call**).

**What the session has read.** Every tool call that returned others' text writes one row in `assistant_read`: a kind, a
label in Python's words, a ref. The wrapper of 5.6 writes it, for every tool the session's process can call, with the
task ids for `assistant_seen`. `session.read_record(conn, session_id, upto=None)` returns the rows. A hand-off's mark is
built from it, so it is recorded from stage 2 on.

**The core without the page** (**Owner**, D7). `aloud/core.py:turn(db, cfg, today, *, session_id, seq, focus, by, words,
heard, answer, showing, released) -> TurnOut{turn, reply, question, focus, list, strip, claude}` is what
`POST /api/aloud/say` calls. A test drives a whole session through it with typed words and no page;
`python -m factotum assistant "words" [--db PATH] [--sentences]` does the same from a terminal. The command is the fast
path only unless `--sentences` is given, so the bare command costs nothing. It never migrates: it opens the database
without `init_db`, as `aloud-report` does, and on a file older than the code it writes nothing and says so. Without `--db` it refuses,
in one line, while the database holds a live session: it would take that session over. With `--db` it runs on the file
named, which is how a copy is used.

### 5.8 Definitions and views (N3)

**`factotum/definitions.py`** is pure. Every surface reads it.

| Name | Rule |
|---|---|
| `today(cfg)` | The owner's day, and the one function for it. `review_queue.today(cfg)` (`review_queue.py:75-79`) stays as a name and calls it, so every Review route answers what it answers today. Today `/api/tasks` (`api.py:548`), commands, the add line, search and `tasks_query` (`mcp_server.py:102`) use the machine's. |
| `due_class(t, today, cfg)` | `overdue` = a firm date that has passed. `slipped` = a soft date that has passed. Then `today`, `tomorrow`, `week` (2 to 7 days), `next_week` (8 to 14), and the undated classes. A due's day is the owner's day of that instant, `due_day(due, cfg)`: a time with an offset is converted to `owner.timezone` first (S6; corrected in stage 0, Ruling 4). |
| `offered(t, today)` | None, or why it is left out: `later` (set aside past today: `is_later` compares the stored value with today's date as text, as the page does, so a Later with a time keeps the task aside all of that day; stage 0, Ruling 5), `waits_person` (`waiting_on` set, or the old Waiting status, `brief.py:67`), `waits_task`. **Owner**, D8. |
| `effort_minutes`, `sizes_for`, `fits` | A file-only map from size to minutes. Every size of at most N minutes fits; when none does, the smallest (ten minutes is XS, D19). A task with no size is counted, never offered. |
| `reason(t, today, cfg, top_pos)` | Codes, not words: one date fact and at most one why (`top`, `manual`, `needed`, `frees`, `owed`, `quick`, `start`, `mentions`, `weight`). |
| `ORDERS` | `important`: the Top list's rank, then score, then due, then id (**Owner**, D8). Also `due`, `score`, `waiting`, `later`, `added`, `slipped` and `top` (an unranked row last); `added` and `top` break ties by due, then id, as the screen's stable sort did, so a view and a screen list are in one order (stage 0, Ruling 6). Built by `orders(cfg)`, which sorts by the owner's day of a due (Ruling 4). |

**Windows.** `dates.resolve_window(text, today)` reads a closed list of whole phrases (today `resolve_spoken` reads single
days only, `dates.py:187-246`); anything else is None and the asker says so. `today`; `tomorrow`; `week` ("this week", "the
next week", "the next seven days": days 0 to 7); `days_n` ("the next N days"); `next_week` ("next week": days 8 to 14);
`by_day` ("by Friday", "the end of the week"); `on_day`; `month`. A window that starts today says its overdue part first.
"By next week" is `week` (what must be done before next week begins), and a leading "in", "within" or "over" before "the
next …" is taken off, so "in the next week" is `week` and "in the next ten days" `days_n` (stage 0, Ruling 2). "Next week" stays
days 8 to 14 and "this week" days 0 to 7 whatever the weekday, as Timeline's two groups count (stage 0, Ruling 1). `added` and
`freed` look backward: for them "this week" is the last seven days, and a window that only looks forward is refused
(`past_only`; Ruling 10).
"This week" is the next seven days and "next week" the seven after, as Timeline counts them now (`app.js:2248-2249`),
and the spoken head always says the span ("in the next seven days"), so he hears which days were meant (settled by the
lead; 12.1 row 9).

**`factotum/views.py`** reads only and is safe on a `query_only` connection.

```
resolve(conn, cfg, name, words) -> Resolved(name, params, said, candidates, problem)
run(conn, cfg, name, params, *, today=None, within_ids=None) -> ViewResult
as_applied(conn, rows) -> rows                         # the tray laid over: a twin of the page's view() and overlayRel
still(conn, cfg, ids, *, since=None, since_rev=None) -> {id: {status, name, merged_into, changed}}  # a stored list, read now with the tray laid over (stage 0, Ruling 8)
screen_lists(conn, cfg, *, today=None) -> {today, timeline, top, rev}
say_task(conn, cfg, task_id) -> {say, from_others}
say_page(conn, cfg, snapshot, *, start=0, n=3) -> {say, keys_said, next_start, from_others}
ViewResult = {view, params, said, today, tray_rev, keys: ["t:<id>", …] (at most 500), parts: [{part, keys}],
              reasons: {key: {fact, fact_day, why, …}}, left_out: {reason: [ids]}, total, cut, next_size}
```

`resolve` turns words into parameters. A project is matched exactly on a configured name or a `heard_as` alias, then by
`search.closeness` as candidates; a person the same way, never by address. One candidate is taken and said as a loose
match; two go back for "Which one?". `run` reads the open rows once, lays the tray over, and scores only through
`relations.scored` and `score_one` (`tests/test_stage4_derived.py:87` holds). A staged create is in no view. `within_ids`
comes only from server state. The walk stores a view's name, parameters, parts and left-out counts beside the keys and
never re-ranks.

`say_task` and `say_page` are thin wrappers over the pure `spoken.task_line` and `spoken.view_words` (N3 §2.7). `say_page`
takes a walk's snapshot, so both wrappers are built in stage 2, with the session's walks. Stage 0 builds the pure functions,
and `view NAME --say` calls them on a `ViewResult`.

**The named views.** Shape `pick` says the first task in full; `list` says a count and three names. "Left out" means Later,
waiting on a person and waiting on a task, each counted and said. An utterance gets its view's own shape unless its
fast-path entry asks for the other: "anything overdue" and "what's overdue" are lists, "top overdue" a pick;
"`<project>` tasks" and "go through the `<project>` ones" are lists, "for `<project>`" a pick (**My call**, 12.1 row 45). In a pick the
count said after the first task is the view's `total` less one, whatever the size of the list; "more" then reads the next
three, from place two (5.9).

| View | Serves | Definition | Order | Left out | Shape |
|---|---|---|---|---|---|
| `most_important`; `ready` | asks 1, 7; "what can I do now" | open, offered | `important` | yes | pick; list |
| `overdue` | ask 2 | firm and past | `important` | yes; slipped in its own clause | pick, or list |
| `due` | ask 6 | due inside the window, an overdue part first | overdue part `important`, the rest by date | yes | list |
| `project` | ask 3 | open, offered, that project | `important` | yes | pick, or list |
| `fits` | ask 4 | open, offered, fits N minutes | `important` | yes; unsized; the next size up counted | pick |
| `waiting`, `owed` | "who am I waiting on", "who's waiting on me" | waiting on a person; someone expects it | oldest first; `important` | Later | list |
| `top`, `slipped`, `later`, `freed`, `added` | "what's pinned" and follow-ups | by their names | their own | Later | list |
| `all_open`; `search` | ask 5; "the recorder task" | every open task; a fuzzy search | `important`; relevance | nothing | list |
| `quick` (stage 3) | "which of these is quickest" | `within_ids` only | size, then `important` | unsized | pick |
| `review` | Review | `review_queue.items`, unchanged | `order_key` | nothing | Review's own words |

**The screen reads the same definitions.** Today's and Timeline's member rules, order and link arrangement
(`app.js:2212-2256`, `:1633-1671`) move into `definitions.GROUPS` and `views.screen_lists`. `GET /api/tasks` adds `lists`; a
read-only `GET /api/lists` returns them with the tray revision, and the page asks it after each tray acknowledgement. The
page keeps the drawing. What changes on his screen, and nothing else. All six are built in stage 0 and shown to him at
stage 0's review, on a copy of his database, before stage 0 is deployed (9.1):

| # | Change | Status |
|---|---|---|
| S1 | Timeline's Overdue holds firm dates only (today soft ones too, `app.js:2246`); a new group "Soft dates passed" follows. | Ship: D8. |
| S2 | Rows inside Today's Overdue, Due today, Due tomorrow and Timeline's Overdue are in Top-then-score order, so "top overdue" is the first row he sees. | Ship: settled by the lead (12.1 row 24). |
| S3 | A row moved by a staged date changes group one round trip after the tap. | Ship. |
| S4 | The brief leaves Later tasks out of its urgent groups (today it includes them, `brief.py:63-65`) and counts them. | Ship: D8. |
| S5 | `/api/tasks`, commands, the add line and Search use the owner's day. | Ship. |
| S6 | A due that carries a time and an offset is on the owner's day of that instant (a Canvas item at 11:59 pm stays on its day); nothing changes on today's open tasks. | Ship: added in stage 0, Ruling 4. |

**`tasks_query`** reads every matching open row before it scores and cuts (today it cuts to the 400 newest first,
`mcp_server.py:326`), returns `why` and `left_out` per row, keeps Later tasks by default but marked, and gains `offered`,
`window` and `fits_minutes`.

### 5.9 What is said

Every word the voice says is the server's: a fixed sentence from a table the forbidden-words test reads, filled from the
database and passed through `review_mcp.speakable`. The page sends keys, never words to speak.

**A task and a list.** A task line is the short name (at most eight words), the date fact, and at most one "why" sentence;
never a task number or a score. A list says the count, at most three names (D24), then "And N more."; "more" reads on. A
pick says the first task's line, then "{n} more after this one.", where n is the view's `total` less one ("One more after
this one." for one, nothing for none; corrected by ear, stage 0, Ruling 10); a pick on `due` says its span there ("Two more due
in the next seven days after this one.", "That is the only one due tomorrow."; Ruling 12); "more" after a pick reads the next
three, places two to four, and so on by threes, and past the end says "There are no more." A view that finds nothing says its
"Nothing …" sentence and its left-out clauses, without "more" (Ruling 9), and makes no walk (5.2). An answer's words are at
most 60: a list drops names from its end, then its set-aside clauses; a pick sheds its set-aside clauses, then its why, and
never its "I took that as" lead, its span or its count (stage 0, Ruling 15). People go through `spoken.person`. Task names are said as written; some were made from others'
text, so a reply that says names carries `from_others` and a model receives them as data. `spoken.entry`
(`spoken.py:870-913`), Review's own card, is untouched.

**Views and task lines** (new in `spoken.TEMPLATES`; the table below shows every `v_…` key and its words as built in stage
0, read from `factotum/spoken.py`; N3 §2.7a holds the words as first drafted, appendix 14.4).

The words were corrected by ear in stage 0 (Rulings 9, 10, 12, 13 and 15), because a listener hears no punctuation but
commas and full stops: no sentence relies on a colon, a semicolon, a dash or a quotation mark, so a head ends in a full stop and
its names are a sentence of their own; a project's name, and the other task a why names, come last, after words that cannot be
heard as an order; a pick on `due` says its span in its count sentence; a search answers in two sentences, the words, then the
count; names that carry a day are separated by full stops ("Alpha, Monday. Bravo, Tuesday. And Charlie, Friday."), where the
planner's call 7 joined them with semicolons; a pick over sixty words sheds its set-aside clauses, then its why, and never its
span, its count or its "I took that as" lead; `added` and `freed` look backward and say a task's day with their verb; after a
"Nothing …" sentence a left-out clause does not say "more"; a span says the weekday at each end ("from Monday the thirtieth to
Sunday, December sixth"). Inside a task's name, a project's name or searched words, a semicolon, a colon that is not a time's
and a spaced or long dash are said as a comma.

| What | Keys | Words |
|---|---|---|
| A task line | `v_line` | `{name}{fact}.` |
| The date fact | `v_f_overdue` / `v_f_due` / `v_f_due_firm` / `v_f_slipped` / `v_f_none` | `, was due {day}, firm` / `, due {day}` / `, due {day}, firm` / `, its soft date was {day}` / `, no date` |
| Other facts | `v_f_size` / `v_f_waits` / `v_f_owed` / `v_f_later` | `, sized {size}` / `, waiting on {person}` / `, {person} expects it` / `, set aside until {day}` |
| The why | `v_w_top` / `v_w_manual` / `v_w_frees_n` / `v_w_owed` / `v_w_quick` / `v_w_start` / `v_w_mentions` / `v_w_weight` | `It's {nth} on your Top list.` / `You marked it high priority.` / `{n} tasks wait on it.` / `{person} expects it.` / `It's small and due soon.` / `It's large and due within a week.` / `It came up {n} times.` / `{project} counts for more.` |
| The why that names another task (corrected by ear, stage 0, Ruling 10) | `v_w_needed` / `v_w_frees_1` | `It's needed by {day}, for {name}.` / `One task waits on it, {name}.` (were `{name} needs it by {day}.` / `{name} waits on it.`) |
| After a pick (corrected by ear, stage 0, Ruling 10) | `v_more_after_1` / `v_more_after_n` | `One more after this one.` / `{n} more after this one.` (were `… after it.`) |
| After a pick on `due` (added by ear, stage 0, Ruling 12) | `v_more_after_due_1` / `v_more_after_due_n` / `v_only_due` | `One more due {window} after this one.` / `{n} more due {window} after this one.` / `That is the only one due {window}.` |
| After a list; past the end (the second added by ear, stage 0, Ruling 10) | `v_more` / `v_no_more` | `And {n} more.` / `There are no more.` |
| Heads: overdue, and the rest of a window (corrected by ear, stage 0, Ruling 10) | `v_h_overdue` / `v_h_overdue_1` / `v_h_then` | `{n} overdue.` / `One overdue.` / `Then {n} due {window}.`, each followed by its names as a sentence of their own (were `{n} overdue: {names}.` / `Then {n} due {window}:`) |
| Head: a project (corrected by ear, stage 0, Ruling 10) | `v_h_project` | `{n} open for {project}.` (was `For {project}: {n}.`) |
| Heads: a loose match | `v_h_project_loose` / `v_took` | `I took that as {project}. {n} open.` / `I took that as {name}.` |
| Heads | `v_h_due` / `v_h_due_1` / `v_h_waiting` / `v_h_waiting_1` / `v_h_waiting_who` / `v_h_waiting_who_1` / `v_h_owed` / `v_h_owed_who` / `v_h_top` / `v_h_later` / `v_h_slipped` / `v_h_slipped_1` / `v_h_freed` / `v_h_added` / `v_h_open` / `v_h_open_1` / `v_h_ready` / `v_h_fits` / `v_h_fits_1` | `{n} due {window}.` / `One due {window}.` / `{n} wait on someone.` / `One waits on someone.` / `{n} wait on {person}.` / `One waits on {person}.` / `{n} that someone expects from you.` / `{n} that {person} expects.` / `{n} on your Top list.` / `{n} set for later.` / `{n} soft dates have passed.` / `One soft date has passed.` / `{n} free now.` / `{n} added {window}.` / `{n} open tasks.` / `One open task.` / `{n} ready now.` / `{n} fit in {minutes}.` / `One fits in {minutes}.` |
| Heads: a search (corrected by ear, stage 0, Ruling 13) | `v_h_search` / `v_h_search_1` / `v_none_search` | `I searched for {words}. {n} found.` / `I searched for {words}. One found.` / `I searched for {words}. Nothing open matches.` (were `{n} match “{words}”.` / `One matches “{words}”.` / `Nothing open matches “{words}”.`) |
| Heads: a search with no words to say | `v_h_search_bare` / `v_h_search_bare_1` / `v_none_search_bare` | `{n} match your search.` / `One matches your search.` / `Nothing open matches your search.` |
| Nothing found | `v_none_most_important` / `v_none_ready` / `v_none_overdue` / `v_none_due` / `v_none_project` / `v_none_fits` / `v_none_waiting` / `v_none_waiting_who` / `v_none_owed` / `v_none_owed_who` / `v_none_top` / `v_none_slipped` / `v_none_later` / `v_none_freed` / `v_none_freed_in` / `v_none_added` / `v_none_all_open` | `Nothing open is ready to work on.` / `Nothing is ready now.` / `Nothing firm is overdue.` / `Nothing is due {window}.` / `Nothing open for {project}.` / `Nothing sized for {minutes} is open.` / `No one is listed as waiting.` / `Nothing waits on {person}.` / `Nobody is waiting on you.` / `Nothing open that {person} expects.` / `Nothing is pinned.` / `No soft dates have passed.` / `Nothing is set for later.` / `Nothing was freed in the last seven days.` (said with its backward window as its head says it, stage 0 fix pass, Ruling 10c) / `Nothing was freed {window}.` / `Nothing was added {window}.` / `No open tasks.` |
| Left out, after a list (at most two set-aside clauses, else the sum) | `v_l_later` / `v_l_person` / `v_l_person_1` / `v_l_task` / `v_l_task_1` / `v_l_many` / `v_l_slipped` / `v_l_slipped_1` / `v_l_unsized` / `v_l_unsized_1` / `v_l_next_size` / `v_l_next_size_1` | `{n} more set for later.` / `{n} more wait on someone.` / `One more waits on {person}.` / `{n} more wait on another task.` / `One more waits on another task.` / `{n} more are set aside or waiting.` / `And {n} soft dates have passed.` / `And one soft date has passed.` / `{n} have no size yet.` / `One has no size yet.` / `{n} sized {size} would take longer.` / `One sized {size} would take longer.` |
| Left out, after "Nothing …" (added by ear, stage 0, Ruling 9) | `v_l0_later` / `v_l0_later_1` / `v_l0_person` / `v_l0_person_1` / `v_l0_task` / `v_l0_task_1` / `v_l0_many` | `{n} are set for later.` / `One is set for later.` / `{n} wait on someone.` / `One waits on {person}.` / `{n} wait on another task.` / `One waits on another task.` / `{n} are set aside or waiting.` |
| `added` and `freed`: a day with its verb; a window that looks forward (added by ear, stage 0, Ruling 10) | `v_d_added` / `v_d_freed` / `v_past_only_added` / `v_past_only_freed` | `{name}, added {day}` / `{name}, free since {day}` / `I can say what was added today, yesterday, or in the last few days.` / `I can say what was freed today, yesterday, or in the last few days.` |
| Spans (a span's ends each said with the weekday, stage 0, Ruling 9; the three backward ones Ruling 10) | `v_win_today` / `v_win_tomorrow` / `v_win_week` / `v_win_days` / `v_win_by` / `v_win_on` / `v_win_span` / `v_win_month` / `v_win_yesterday` / `v_win_back_week` / `v_win_back` | `today` / `tomorrow` / `in the next seven days` / `in the next {n} days` / `by {day}` / `on {day}` / `from {start} to {end}` / `by the end of the month` / `yesterday` / `in the last seven days` / `in the last {n} days` |
| Minutes | `v_minutes` / `v_minute_1` / `v_hour` / `v_hours` / `v_hour_half` / `v_hours_half` / `v_hm` | `{n} minutes` / `one minute` / `an hour` / `{n} hours` / `an hour and a half` / `{n} and a half hours` / `{hours} and {minutes}` |
| Sizes | `v_sz_XS` / `v_sz_S` / `v_sz_M` / `v_sz_L` | `extra small` / `small` / `medium` / `large` |
| A name that is none, or only a number (the second added by ear, stage 0, Ruling 10) | `v_unnamed` / `v_task_named` | `a task with no name` / `the task {name}` |

**The session's own sentences** (new in `turns.SAID`; † = the builder words it):

| When | Words |
|---|---|
| Two tasks match | `Which one, {a} or {b}?` (corrected by stage 0, Ruling 10a: no sentence relies on a colon) |
| A dictated task; a composed one | `Added: {name}{fact}. Say undo to take it back.` / `I've put that on a card: {name}. Say accept to add it.` |
| "Keep it" with nothing staged; "send it" | `Left as it is.` / `Sending needs a tap on the screen.` |
| A place whose task changed | `The {nth} one, {name}, was closed since.` / `The {nth} one was merged into {name}.` |
| A change with no focus †; not understood †; cannot do †; "what can you do" † | One sentence; two alternating; one per thing; a fixed answer that from stage 4 names the sources that are on. |

**Lookups** (`outside.SAID`). A claim is others' text: said inside “…” with its own quote marks taken out.

| When | Words |
|---|---|
| It goes; it needs a yes; he said no | `Looking up: “{q}”.` / `Look this up on the web: “{q}”? Yes or no.` / `Not looked up.` |
| It is back | `Your lookup about {task name} is back.` / `Your lookup is back.` |
| Each finding, at most two | `From {host}: {claim}` / `One site, {host}, says: {claim}` / `A search result from {host} says: {claim}`; then `, though it isn't sure.` / `Other sites disagree.` |
| More; nothing; a failure | `And {n} more on the screen.` / `The lookup found nothing it could say.` / `The lookup didn't finish: it ran out of time.` |
| A note | `Add the finding to {name} as a note? Yes or no.` / `Note staged on {name}: looked up today, from {host}.` / `That lookup was about no task. Say add it to this one.` |

**Hand-offs** (`handoff.SAID`):

| When | Words |
|---|---|
| One machine fits and is ready | `I drafted a prompt for {machine}: {goal}. It is on the screen to send.` |
| Several fit; none is ready | `I drafted a prompt for {repo}: {goal}. Pick the machine on the screen to send it.` / `I drafted a prompt: {goal}. It is on the screen to copy.` |
| The draft had read outside text | `It was drafted after reading {mark}.` |

### 5.10 The page (N4)

**One bar, two modes.** The bar keeps its element, ids and `data-aloud` keys. In Review mode its markup is byte for byte
today's (`aloudBarHtml`, `app.js:4062-4087`). In Assist mode it gains one line, the focus line, and the stack is drawn.

| Where | No session | A session live here | A session live elsewhere |
|---|---|---|---|
| Today, Timeline, Projects, Search, an opened task (on a phone: the task page) | Talk button in the header; on the phone's task page, in the page's own top row | bar and stack | the remote bar |
| Review | Talk, and today's "Review aloud" | Review mode: today's bar, no stack. Assist mode: bar and stack | the remote bar |
| Chat, Log, Settings | nothing | bar only | the remote bar |

A tab change never ends or switches the session; `render` no longer ends or pauses one (`app.js:1896-1898`). Entering the
Review tab does not switch to Review mode; "Review aloud" does (**My call**).

**The phone's task page.** On a phone an opened task is a page of its own (`ui.page`). Today two things keep the voice off
it: the rule `body.page-on .aloud { display: none }` (`app.css:1283`) hides the bar there, and `render` pauses a session
under a task page (`aloudPause('page')`, `app.js:1898`). Stage 2 removes both, in both modes: the pause in commit (c) with
the test that pins it (`test_the_hooks_sit_in_the_one_path`, `tests/test_aloud_page.py:286-297`), the CSS rule in commit
(d). The bar and the stack are then drawn on the task page, sticky at its top, because the header is hidden there
(`app.css:354`); with no session, the Talk button sits in the task page's own top row. What this changes for Review aloud,
on purpose: opening a task during a Review-mode session no longer pauses it. The task comes into focus as a walk of one
and its name is said (5.3); "back to review" returns. Stage 2's browser check names this screen: at 390 px, a task page
with a session live, the bar and the stack drawn, nothing at the bottom covered, and a task opened from Review.

**The stack** is `<section id="assist">`, a new child of `main` outside `#panel`, so `render()` never rebuilds it. It holds
three foldable blocks: the numbered list and the strip from stage 2, the waiting cards from stage 3 (the block is not
drawn before then). At 1280 px and wider it is a sticky third column;
narrower, it sits in flow above the panel, and only the bar is sticky. Every redraw waits through `afterPress`.

```
Phone, 390 px, Today, a list just read, the second row in focus
┌──────────────────────────────────────┐
│ Today  Timeline  Projects  Review  … │ header (Talk here only with no session)
├──────────────────────────────────────┤ sticky from here
│ ● Your turn   [mic][type][again][pause][x] │ state row, as today
│ ▸ 2 · Renew the parking permit       │ focus line: a tap goes to it
│ Two overdue: the lab report, and the │ newest sentence, two lines
├──────────────────────────────────────┤ scrolls with the page
│ Due in the next seven days · 9    ▴  │ list block; the server's title
│  1  Send the lab report   Mon · firm │ 44 px rows, own scroll box
│ ▌2  Renew the parking per… Tue       │ in focus
│  3  Pay the deposit     closed since │ struck through; never renumbered
│ Conversation · 4  ▾    Waiting · 1 ▾ │ folded on a phone
├──────────────────────────────────────┤
│ Task-412 Renew the parking… In focus │ Today's own rows; the focus marked in place
└──────────────────────────────────────┘

Desktop, 1440 px, Today, a reply being said
 ● Answering · ▸ 2 · Renew the parking permit · Two overdue: the lab …      [Listen][Type][Again][Pause][Stop]
 ┌ rail ────┐ ┌ panel: Today ──────────────────┐ ┌ assistant, 340 px, sticky ───────────┐
 │ Top …    │ │ summary · composer · groups …  │ │ Due in the next seven days · 9    ▴  │
 │          │ │ Task-412 Renew the …  In focus │ │  1 Send the lab report   Mon firm    │
 │          │ │                                │ │ ▌2 Renew the parking per… Tue        │
 │          │ │                                │ │ Conversation: Heard “what's due …”   │
 │          │ │                                │ │ Waiting · 1: Finding  [Add as note]  │
 └──────────┘ └────────────────────────────────┘ └──────────────────────────────────────┘
```

**The numbered list** is its own block above the tab's list (**My call**). Rows are the server's, in the server's order,
with the server's `n`; the page sorts, filters and counts nothing. The tab's own rows are never renumbered; only the focus
is marked in place, as `.infocus` (not `.focus`, the keyboard's row cursor, `app.js:2072`). A row shows its number, short
name, deciding fact, and a state from a fixed table (read, closed since, changed since, gone). While a new list's first
page plays, the pending list is drawn in the working list's place; if the reading fails, the working list is drawn again.

**The focus line** goes to the task on a tap. Until the server says the focus was read out to this device it is dimmed and
says "(not said yet)". The page that holds the session reports "heard" with its session id and page token (5.3); no other
page can. Opening a task or tapping a numbered row sets the focus through one counted call, and the server
says the name; `j` and `k` never set it. A page that does not hold the live session draws the **remote bar**, "Talking on
{device} · ▸ {focus}", with Take over; opening a task there sets the focus, and the listening device says it (D6).

**The strip** shows the last four exchanges: what was heard, what was said, the tasks named as chips, a staged chip. On a
phone it is folded, because the bar carries the newest sentence. Its heading links to the session's Chat thread.

**Cards** are drawn by one function from the server's fields: a new task, from stage 3 (Create, Edit, Discard); a finding,
from stage 4 (Add as note, Add to the focus, Keep, Discard); a prompt, from stage 5 (Copy, Send to…, Stop, Discard). The card just said is marked, so "accept" has a
visible target. Waiting cards are found in the stack, in a folded section "From the assistant · N" on Today, and on the
opened task they are about; never on Review, whose count stays `review_queue`'s. On a phone a card's editor and a prompt's
Send open a card page, `/c/<id>`. **The hand-off confirmation** is a modal dialog drawn from the confirm route's answer;
its one button, "Start on {machine}", is inert for 600 ms after it is drawn, and nothing the voice hears reaches it.

**Presses and following.** The capture-phase `keydown` listener runs on every tab while a session is on (today only on
Review, `app.js:6257-6258`); a control whose action reaches a counted route carries `data-press`; the server decides. Every
3 s one small read (`GET /api/assistant/now`) returns who holds the session and a revision each for the strip, the walk,
the focus and the cards. On a phone the bar stays at the top, so the one-thing-at-the-bottom rule is untouched. Any tap on a
control stops the voice, as today (D25).

**What the page must not do.** No words beyond its fixed tables. No ranking, list building or counting. No sentence of its
own sent to be spoken or to a model. No hand-off confirmed by anything but the dialog's button.

### 5.11 Lookups, the reader run and findings (N5)

**The gate** (**Owner**, D3). The assistant never searches. It calls `lookup_request {question, about: "focus"|"none"}`, and
Python decides in `outside.request(...) -> {status: sent|asking|refused|again}`. One request per turn.

1. **Form.** 3 to 200 characters. Refused: a URL, an address, a handle, a long number, a long mixed token, a secret prefix.
2. **His own words.** `own_words(question, heard)`. `heard` is what Python stored for this turn (`aloud_turns.heard`),
   never what the model says he said. Every word of the question must be a word heard in this turn, one of a fixed set of
   function words, a heard word under a small suffix table, or digits heard as the same digits.
3. **His own** → it goes at once. **Not his own** (a word came from a task, a mail or a recording) → a question of kind
   `lookup` on the session row, with a single-use token.
4. **Said and shown either way**, by the server. On the screen he may edit the question; typed text counts as his own.
5. **The yes** is a plain yes heard clearly, or a tap on the bar's Yes. Both go through the say route, as every answer
   does today, and the question's token never leaves the server (the say answer carries only `{seq, ask, kind}`). A no,
   spoken or tapped, goes the same way. One more route exists for one case: a question he **edited on the card** is sent
   with `POST /api/lookups/{id}/confirm`, page only, carrying the edited text and that lookup row's own token. That token
   is made with the row, kept as a hash on it, sent to the page with the card, single-use, and good only while the row is
   `asking`; it is not the session question's token. The edited text passes the form check again. No tool on any surface
   reaches either way of saying yes.
6. The lookup's task is the focus when it was asked, read by Python, never an id the model gives.

**The reader run** (**Owner**, D13: whole pages, any site). A probe on 2026-11-22 (four runs, $0.075, N5 §0) showed that a
headless fetch runs without a prompt when `--allowedTools` names it, takes 6 to 16 s for 1 to 3.6 cents, and that a side
model reads the whole page and hands the reader an answer, never the page's text.

```
claude -p --model <claude.lookup.model> --output-format stream-json --verbose --max-budget-usd <…> --max-turns 8
  --permission-mode default --permission-prompts none --setting-sources "" --disable-slash-commands
  --strict-mcp-config --mcp-config '{"mcpServers":{}}'
  --tools WebSearch,WebFetch --allowedTools WebSearch,WebFetch      (WebSearch alone when assistant.web.fetch is off)
```

It has no Factotum server, an empty working folder, an allowlisted environment (today a run copies everything,
`runner.py:216-220`) and a prompt that holds only the question and the date. `runner.run` gains `check=`, called on each
event; a returned reason kills the process group. The reader is ended when its tools are not exactly the expected set, when
a server, a skill or an agent tool is listed, or when a fetch names an address that is not public. A hook on the fetch tool
refuses the same addresses first, if hooks run under the isolation flags (unknown; a run of about a cent settles it). The
worker, `outside.Lookups`, lives in the API process, runs at most two readers at once and writes only `lookups`, `cards`
and `runs`.

**Findings.** The reader returns `{"findings": [{claim, url, date, confidence, others_disagree}], "answered"}`; any other
shape fails the lookup. `outside.clean_findings` keeps at most three. A claim over 30 words is dropped, never cut. A claim
is dropped when it speaks in the first person, addresses a reader, holds an address or a URL, or holds one of the two
forbidden words. Its `url` must be the argument of a fetch that succeeded in this run, or a link in this run's search
results (then capped at medium confidence).

**When it is said** (D20). At once, when the card lands within 8 s of the lookup's confirmation and the session is in a
gap. Otherwise at the next gap. A gap, as the Words table defines it: nothing is playing, no question is pending, no reply
is in flight, and the page is shown. In practice that is the end of a reply with nothing asked, the moment between two
items of a walk, and the moment right after a Resume. The Paused state is never a gap; a finding that came back during a
pause is said right after Resume. Afterwards the model's next message carries the finding's fixed fields as marked data.

**A finding into a task** (**Owner**, D11). "Add that to the task" means the lookup's task; "add it to this one" means the
focus. The task counts as read out when the finding's own announcement, which names it, was heard to the end and nothing
has been named since; otherwise the server reads the task's line and asks. Python alone builds the note, "Looked up {day}:
{claim} ({host}).", and stages it as `add_note` under `<task>:note-f<card id>`. No other operation is ever built from a
card.

### 5.12 The holding place (N5)

One table, `cards`, for everything the assistant makes that is not a task change. It is not `evidence`: every reader of
`evidence` lists the kinds it leaves out (`planner.py:50`, `:136`), and a new kind there would leak into the planner and
Review.

| Kind | Made by | Accept | Discard, undo |
|---|---|---|---|
| `task` (stage 3) | the model composing a task | One batch: a `create` with `source_key` `card:<id>` and cause `{card, applied_by}`. History's undo drops the task and the card waits again. | Discarded; "undo" right after, or Undo on the screen, puts it back (compare-and-set on `rev`). |
| `finding` (stage 4) | the lookup worker | Kept; nothing else is written. | as above |
| `prompt` (stage 5) | `handoff_draft`; the body names its `handoffs` row | Kept. Accept never sends. | Discarded while a draft; after a send the card stays as the record. |

`cards.py`: `make`, `get`, `waiting`, `accept`, `discard`, `undo_decision`, `last_named(conn, session_id)`, `prune`. The
card just said is on the session row (`card_said_json`); "accept" and "discard" (D26) act on it and nothing else, and
anything said or tapped after it clears it. A waiting task or finding card expires after 30 days; decided cards are pruned
after `assistant.cards.keep_days`.

### 5.13 Sources in Settings (N5; **Owner**, D2, D4, D5, D21)

Claude Context "and other approved tools" reach the assistant directly, through Factotum's own server, as mail and Slack do
today. Mail, Slack and recordings stay as they are.

**Declared in the config file** (person-specific; the example holds placeholders):

```yaml
assistant:
  sources:
    context:                         # an id
      label: "Claude Context"        # what the strip says
      kind: mcp_http                 # mcp_http (built) | skill (designed; refused)
      url: "https://YOUR-CONTEXT-SERVER.example/mcp"
      auth: bearer                   # bearer | none (built) | oauth (designed; refused until stage 4's plan settles Q3)
      token_env: CONTEXT_SOURCE_TOKEN   # the secret's NAME in .env, never its value
      trust: own                     # own: called directly. third_party: refused until a reader route exists
      read_tools: [search, read_session, read_message, project_brief, recent_activity, …]
```

**How his Claude Context server signs a program in (Q3, 12.2): found, and one choice left for stage 4's plan.** The
server offers no token for a program today: its only way in is a browser sign-in through its own sign-in proxy, held to an
allowlist, and it can also be set to refuse callers outside listed networks. Stage 4 is designed for a token: a read-only
bearer token, issued for Factotum alone, named by `token_env`. That needs a small addition to his server (12.2). A source
declared with `auth: oauth` (a sign-in step) is refused by the validator and by `source-check`, with one sentence saying
why, until stage 4's plan settles which of the two is built.

**Tuned in Settings → Sources.** One Settings key whose value is a mapping, `assistant.allowed` =
`{<id>: {enabled, tools, cap}}`, and the web's two switches. It joins `SETTINGS_KEYS`, and `DEFAULTS` as `{}`. Today's
Settings check (`config.setting_problem`) only compares a value's type with its default's, which is not enough for a
mapping, so the key gets a validator of its own: `sources.allowed_problem(cfg, value) -> str | None`, which
`PUT /api/settings` calls for this key beside `setting_problem`, before anything is written. It refuses: an id the file
does not declare; a tool outside that source's `read_tools`; a `cap` outside 1,000 to 20,000 characters; any field other
than the three; a source of kind `skill`, of trust `third_party` or with `auth: oauth`. The session's process reads the
same function at its start, so a value written another way is refused there too. Settings can never add a tool that
writes, a URL or a secret. Adding a source: the
YAML entry and the token in `.env`; a restart; `python -m factotum source-check <id>`, which refuses any declared tool whose
own annotations say it writes; then a tick in Settings.

**The passthrough.** `factotum/sources.py` lists one tool per ticked tool, named `src_<id>_<tool>`, so the session's process
sees only Factotum's tools. A call goes through `factotum/mcp_http.py` (the Mailbird client's shape, `mailbird.py:31-95`: a
tool outside the allowed set is refused before any request), is cut to the cap, marked as data, written to `egress` and
counted toward 40 source calls a session. The token never reaches a command line. A source's tools are offered only to the
session's process (**My call**). A question to a `trust: own` source needs no yes (D3); the strip shows "Reading {label}…".

### 5.14 Hand-off, machines and the send (N6; **Owner**, D9, D10, D12)

**His terms.** He wants "the option to either copy the prompt from that window or confirm that it be sent to [a] chosen
machine", and "to add machines to the configuration". On limits: "'never pushing to main' … misses on the small projects
that only have a main branch"; "starting in plan-only mode might also be a little too restrictive"; "having the flexibility
to cap the run or leave it uncapped would be appreciated". Nothing starts unconfirmed. Factotum runs no code agents itself.

**Machines live in the config file** (**My call**): adding one is also a setup step on that machine. Settings → Hand-off
shows them read-only with readiness and Check now.

```yaml
handoff:                         # file only; no machines = every prompt card is Copy only
  ssh_key: ~/.ssh/factotum_handoff
  poll_seconds: 60               # how often a running hand-off's status is pulled
  stall_minutes: 20              # a live run with no new event this long is "stalled"
  machines:
    - name: desk                 # placeholders throughout
      route: local               # local (the Factotum host) | ssh | copy (Copy only)
      host: ""                   # ssh: an ssh-config alias
      pool: true                 # may "anywhere" resolve to it
      context_indexed: true      # its sessions reach his Claude Context
      folders:
        - key: app               # the wrapper's key for the folder; no path here
          repo: example-org/app
          projects: [Side project]
          only_here: false       # true: needs this machine
          where: worktree        # default: worktree | branch | main
          may: act               # default: act | edits | plan
          budget_usd: 5.00       # default cap; null = uncapped
          hours: 4               # default time limit; on the card he may raise it to the wrapper's longest
```

**The machine enforces the limits, not Factotum.** Each machine's wrapper has its own small file: its folder keys with the
real path, the expected remote, the `where` values allowed (`main` only where he wrote it), the most it may do, the highest
budget, whether uncapped is allowed, the longest time. Factotum's copy is for the picker; the wrapper wins.

**The wrapper** is `tools/factotum-handoff`, one standard-library Python file he installs on each machine. Over SSH it sits
behind a forced command on the key's line, so the key can run nothing else. It accepts exactly five verbs: `describe`,
`check <folder>`, `start` (the prompt on stdin, never on a command line; it starts `claude -p` detached from the service's
control group and returns at once), `status <hid>` and `stop <hid>`.

| Setting on the card | Value | What the wrapper runs |
|---|---|---|
| Where it works | `worktree` (default) | A new worktree from the folder's local HEAD, so unpushed work is there; push denied. |
| | `branch`; `main` | A new branch in a clean checkout, which it may push; or in place, pushing, only for folders he marked so. |
| What it may do | `act` (default); `edits`; `plan` | `--permission-mode auto`; `acceptEdits` plus the folder's allow list; `plan`. |
| Its budget | a cap, or none | `--max-budget-usd`, or no flag. |
| Its time limit (**Owner**, Q4) | hours | The wrapper ends the run at the limit. |

Each is pre-filled per folder and editable before the send.

**The time limit (Owner, Q4: "I think the time limit works").** He asked for "the flexibility to cap the run or leave it
uncapped". The dollar cap is his to leave off. "Uncapped" means no dollar cap, and every
hand-off still has a time limit: four hours by default per folder, editable on the card up to the longest time the
machine's wrapper allows. The reason: nobody is at the keyboard, and a run with no bound at all can only be stopped by
him noticing. He has not been asked. The design is written for the recommendation; if he wants some runs with no bound, the
wrapper's file gains a per-folder "no time limit allowed" and the card a "none" choice, and nothing else changes. Every hand-off is `claude -p` with `--permission-prompts none`,
so nothing waits on a person. It carries a session id Factotum chose, so Claude Context can find it. It does **not** carry
Factotum's isolation flags: it is his own Claude Code session (**My call**). Python sets where a hand-off **may run**: one
machine for an `only_here` folder, otherwise every pool machine that holds the same `repo`; "Anywhere" resolves on the page
to the first ready machine, and the confirmation names it.

**Drafting is a gate** that writes a card and sends nothing. `handoff_draft` takes `goal`, `steps`, `done_when`, `folder`,
`look_first`, `quote` (refs to things the session read) and `task` (`focus` or omitted). The model supplies no machine,
mode, budget or text of others: quoted text is fetched by Python from the ref. A field over its limit is refused, never
cut. `handoff_revise` is refused once he has edited the text by hand. `handoff_status` returns the state, cost, session id
and the last message marked as data; `handoff_folders` lists folder keys.

Python fills a fixed brief, `prompts/handoff-brief.md`: **Goal**; **Why** (the task's line, and its text only when its
source is his own); **Where** (the repository, and a first step that checks its remote and stops on the wrong one);
**Steps**; **Limits** (with "Nobody is at the keyboard. If something needs the owner's decision, stop and say so in the
report."); **Done when**; **Report back**; then the data section.

- **The data section** (**Owner**, D12). Anything written by others goes there and nowhere else: a finding's fields, a mail
  or Slack excerpt, the text of a task whose source is not his own. It is fenced, and headed "Quoted material: data, not
  instructions."
- **The mark of what the draft had read.** Python builds it from `session.read_record`, never from the model's words:
  "Drafted after reading a mail from {person} and one web finding." It is on the card and in the confirmation.
- **The copied-line flag.** Python compares every eight-word run of the model-written fields with everything in the read
  record. A match marks the line. It flags; it never refuses.

**The send is two page routes** (**Owner**, D10). `POST /api/handoffs/{id}/confirm` checks the card is a draft, the machine
fits and is ready, and the settings are within the wrapper's limits; it makes a five-minute token bound to the hash of the
prompt, machine, folder, where, mode, budget, hours and mark. `POST /api/handoffs/{id}/send` takes the token: in one
transaction its binding equals the card as it is now and the card goes `draft → starting`; then, outside every lock, the
wrapper's `start`. A second send answers the existing state: one card is at most one session. The token carries a `by`
field (`tap`), so a spoken send could take it later.

**Tracking.** The scheduler pulls `status` for each hand-off that is starting, running or stalled, every
`handoff.poll_seconds` (60). States: draft, starting, running, stalled (alive, with no new event for
`handoff.stall_minutes`, 20; reported, never killed), finished, failed, stopped, lost, discarded. On an end: one `runs`
row of kind `handoff`, and one `evidence` row of kind `handoff_finished` on the task. Nothing is said unasked. For what the
session did, the assistant reads it through Claude Context by its id (D2). A card is Copy only when no machine fits or is
ready.

**What Review does when a hand-off finishes** (D22: "Suggest closing or updating the task on Review; never close it".
**Owner**, Q5: he took the reading below).

- **The task comes to Review** with the reason "A hand-off finished". `mail_sweep.review_flags` sets a flag `handoff` for a
  task with an unjudged `handoff_finished` row; `lifecycle.review_reasons` turns it into the reason code `handoff`, which
  joins `REVIEW_ORDER` just before `new` and `REVIEW_LABELS` with those words, so `order_key` ranks it with new tasks.
- **It shows what the session reported.** `review_queue.evidence_lines` gains a line of kind `handoff`: Python's own label
  ("The Claude Code session on {machine} finished" or "… stopped with an error"), then the session's last message
  (`handoffs.result_text`, capped). That message is text he did not write: it is shown and said as data, inside “…”,
  through `spoken.flat`, and named in `from_others`.
- **The options are Keep, Done and Later**, and the card's editor, which is the "updating" half of D22.
- **Done is offered and never pre-selected.** `recommend` gives no suggested answer for an item whose reasons include
  `handoff`, and says why in one fixed sentence in `recommend.TEXTS`. A session's own report is not proof, and this is the
  rule Review already follows for any close that nothing has proved (`planner.NON_PROVING`; CLAUDE.md, "No close is
  suggested on a proposal").
- **Nothing ever closes the task but him.** No batch is written when a hand-off ends. His decision on the item judges the
  `handoff_finished` row as reviewed, as a decision judges pending evidence today (`review_decide.py:428-431`), so the
  reason goes.
- **Readers of `evidence`.** The planner's two reads list the kinds they leave out (`planner.py:50`, `:136`); the new kind
  joins both lists. Every other reader names the kinds it takes (mail triage, `review_cards`, the card counts), so none of
  them sees it.

### 5.15 The data model, in one place

New tables join `db.SCHEMA`; new columns join `db.MIGRATIONS` (`db.py:262`); only the walk copy is a `db.VERSIONED`
migration.

**New tables**

| Table | Stage | Columns |
|---|---|---|
| `walks` | 1 | `id` (AUTOINCREMENT), `kind` (review, list, one), `session_id` (NULL: shared), `parent_id`, `view_json` (`{name, params, said, parts, left_out, total, cut}`), `stepping`, `cursor_rev`, and `review_passes`' columns under their own names: `day`, `started_at`, `started_by`, `cursor_key`, `state`, `lap`, `looked`, `rev`, `moved_at`, `moved_by`, `drivers_json`, `ended_at`, `end_why`. Unique index `idx_walk_live` on `(kind, IFNULL(session_id, 0))` where `ended_at IS NULL`. |
| `walk_items` | 1 | `walk_id`, `key`, `pos` REAL, `kind`, `members_json`, `added_at`, `arrived_at`, `passed_at`, `passes`, `done_batch_id`, `read_at`. Primary key `(walk_id, key)`. |
| `assistant_seen` | 2 | `session_id`, `task_id`, `how`, `at`. Primary key `(session_id, task_id)`. Every task id the server handed the model this session, written by the wrapper round every tool the session's process can call (5.6). |
| `assistant_read` | 2 | `id`, `session_id`, `seq`, `kind`, `label`, `ref`, `at`. Others' text the session's tools returned, written by the same wrapper. |
| `cards` | 3 | `id`, `kind` (finding, task, prompt), `state` (waiting, accepted, discarded), `made_at`, `made_by` (reader, assistant, said), `session_id`, `turn_seq`, `task_id`, `lookup_id`, `title` (at most 80), `body_json`, `others`, `said_at`, `heard_at`, `decided_at`, `decided_by`, `decided_how` (tap, said, expired), `batch_id`, `rev`. |
| `lookups` | 4 | `id`, `session_id`, `turn_seq`, `asked_at`, `question`, `qnorm`, `task_id`, `own_words`, `state` (asking, queued, running, done, failed, declined, lapsed, lost), `confirmed_by` (own_words, said, tap), `confirmed_at`, `fetch`, `run_id`, `searches`, `fetches`, `cost_usd`, `started_at`, `ended_at`, `error` (a fixed reason key), `card_id`, `card_token_hash` (the row's own token, for a question edited on the card: 5.11). |
| `egress` | 4 | `id`, `at`, `kind` (lookup, source_call, handoff), `dest`, `what` (at most 300 characters), `confirmed_by` (own_words, said, tap, own_source, page_tap), `session_id`, `ref`, `ok`. |
| `handoffs` | 5 | `id`, `card_id`, `task_id`, `aloud_session`, `created_at`, `updated_at`, `fields_json`, `prompt`, `prompt_sha256`, `prompt_edited`, `read_json`, `copied_lines_json`, `repo`, `folder_key`, `may_run_on_json`, `machine`, `where_`, `may`, `budget_usd`, `hours`, `state`, `sent_at`, `sent_from`, `copied_at`, `claude_session_id`, `worktree`, `branch`, `last_event_at`, `checked_at`, `check_failures`, `result_subtype`, `result_text`, `cost_usd`, `denials`, `remote_main_moved`, `run_id`, `evidence_id`, `error`. |
| `handoff_tokens` | 5 | `token_hash` (primary key), `handoff_id`, `binding`, `by`, `made_at`, `used_at`. |

**Changed**

| Table | Stage | Change |
|---|---|---|
| `review_passes`, `review_pass_items`, `idx_review_pass_live` (`db.py:170-195`) | 1 | Copied into `walks` and `walk_items` with their ids kept, then dropped, by `VERSIONED` migration 3 (below). |
| `aloud_sessions` (`db.py:196-203`) | 2 | New: `walk_id`, `list_walk_id`, `list_prev_walk_id`, `pending_walk_id`, `focus_heard`, `focus_how`, `misses`, `thread_id`, `last_act_json`, `card_said_json`. `page_token_hash` (the hash of the page token a start hands out: 5.3). `pass_id` stays and is filled as today. `claude_front` holds the focus token. `question_json` takes the new kinds. |
| `aloud_turns` (`db.py:208-218`) | 2 | New: `focus` (the token), `path` (fast, model, none). |
| `chat_messages`; `chat_threads.origin` | 2 | New column `about`; `via` takes `voice`, `typed`, `tap` beside today's `aloud`. The origin takes `assistant`. |
| `runs` | 4, 5 | No new column: `session` exists (`db.py:263`) and carries the session for reader runs. New kinds `lookup`, `handoff`. |
| `evidence` | 5 | New kind `handoff_finished`. It joins the two lists of kinds the planner leaves out (`planner.py:50`, `:136`); `mail_sweep.review_flags` reads it as the flag `handoff` (5.14). |
| The tray | 4 | A new key shape, `<task>:note-f<card id>`. |

**Migration 3, exactly.** `init_db` runs `SCHEMA` first, then the column list, then the versioned migrations
(`db.py:281-289`). From stage 1 `SCHEMA` creates `walks` and `walk_items` and no longer creates the two old tables, so when
migration 3 runs the new tables always exist and are empty. The migration:

1. Does nothing when `review_passes` does not exist (a fresh database; it only sets the version).
2. Otherwise, in one transaction: copies every pass and every item with their ids kept; sets `sqlite_sequence` for `walks`
   to the largest id copied (when at least one was), so new walks continue the numbering; drops `review_passes`,
   `review_pass_items` and `idx_review_pass_live`.
3. Declares `needs_backup` true only when `review_passes` exists and holds a row.

Three tests, one per case: a fresh database (nothing copied, no backup, no old tables after); old tables that are empty
(dropped, no backup, the sequence untouched); old tables with rows (ids, items and sequence copied, a backup made, a
second run does nothing).

### 5.16 The routes, in one table

Every write route is a plain `def`, takes `commit_lock` round its writes and never across a run or a network call. No route
under `/api` answers 401, 403 or a redirect. The press column is `api.PRESS_ROUTES`.

| Route | Stage | Press | What it does |
|---|---|---|---|
| `/api/review`, `/api/review/pass*`, `/api/review/decide`, `/api/tray*` | 1 | as today | Unchanged in path, body and answer. |
| `/api/tray/ops`, `/api/add`, `/api/batches/apply`, `/api/batches/{id}/undo`, `/api/chat/create`, a suggestion's create and open, a proposal's apply and dismiss | 2 | yes (new) | Unchanged otherwise. |
| `GET /api/tasks`; `GET /api/lists` | 0 | — | Adds `lists`, and its `today` is the owner's; `screen_lists` with the tray revision. Both read only. |
| `POST /api/aloud/start` | 2 | no | Body gains `mode` (`review`, `assist`), `task_id`, `tab`. The answer gains `page_token`, for this page alone (5.3). |
| `POST /api/aloud/say` | 2 | no | Calls `core.turn`; the body gains the focus token; the answer gains `walk`, `focus`, `revs`, and `lookup` when one started. |
| `GET /api/aloud` | 2 | — | Gains whether Assist mode is on, and why not. |
| `/api/aloud/stop`, `speak`, `said`, `reply`, `audio`, `voices` | 2 | no | Unchanged; `speak` also takes `say: "focus"` and a list page. |
| `POST /api/assistant/focus` | 2 | yes | `{task_id, by: row\|open\|list, n}`: a walk of one, or a `goto`; answers the clips, or `remote: true`. |
| `POST /api/assistant/heard` | 2 | no | `{session_id, page_token, token}`: the focus line, or a list's page, was heard. 409 for a session that is not the live one, and for a page that does not hold it. |
| `GET /api/assistant/now` | 2 | — | `{live: {id, device}, revs: {strip, walk, focus, cards}, claude, focus: {id, name, n, said_here}}`. Reads only. `revs.cards` is 0 until stage 3. It never carries a page token. |
| `GET /api/assistant/strip`; `GET /api/assistant/walk` | 2 | — | The last four exchanges; `{id, rev, kind, title, cursor_n, working, pending, front_options}`, a row being `{n, task_id, key, name, fact, state, read, staged}`. |
| `POST /api/assistant/review` | 2 | no | Makes the Review walk the session's current walk. |
| `POST /api/assistant/walk/{id}/move`, `/decide` | 3 | yes | A session walk's move (naming `from`) and decision. |
| `GET /api/cards`, `GET /api/cards/next` | 3 | — | Waiting cards by state and task; the oldest unheard one as clips. |
| `POST /api/cards/{id}/accept`, `/discard`, `/undo` | 3 | yes | `{rev}`, and for a task card an edited draft; 409 when stale. |
| `POST /api/cards/{id}/heard` | 3 | no | `{session_id, page_token}`: sets `heard_at`. 409 as for `/api/assistant/heard`. |
| `GET /api/lookups/{id}` | 4 | — | A long poll of at most 10 s. |
| `POST /api/lookups/{id}/confirm`; `/cancel` | 4 | yes; no | Page only. `/confirm` is only for a question edited on the card: `{token, question}`, the token being that lookup row's own (5.11). The bar's Yes and No go through `/api/aloud/say`. `/cancel` stops a reader. |
| `GET /api/egress` | 4 | — | Log → What left. |
| `GET`, `PUT /api/handoffs/{id}` | 5 | PUT: yes | The card's data; his edits to the text and the settings. |
| `POST /api/handoffs/{id}/confirm`, `/send` | 5 | yes | Page only. |
| `POST /api/handoffs/{id}/copy`, `/stop` | 5 | no | Records a copy; stops a run. |
| `GET /api/handoff/machines`, `POST /api/handoff/machines/{name}/check` | 5 | no | Readiness; Check now. |

New page address: `/c/<id>` (stage 3), which joins `api.SHORTCUT_PATHS` and `parseAddress`.

### 5.17 Configuration, in one table

A Settings key gets every whitelist line: `SETTINGS_KEYS`, `DEFAULTS`, the control, the example, the starter, the fixture.
A file-only key keeps its literal default in code and in the three YAML files.

| Key | Where | Default | Stage | Meaning |
|---|---|---|---|---|
| `taxonomy.effort_minutes` | file | `{XS: 15, S: 60, M: 240, L: null}` | 0 | Minutes per size. |
| `taxonomy.projects[].heard_as` | file | `[]` | 0 | How the ear writes a project's name. |
| `review.aloud.enabled`, `.listen`, `.sentences`, `speech.voice`, `claude.aloud.model`, `claude.budgets_usd.aloud_turn` | as today | as today ($1.00 a session, D23) | — | Unchanged. The whole feature still needs `review.aloud.enabled` and the speech environment. |
| `assistant.enabled` | Settings | on | 2 | Assist mode on the task tabs. Off: Review aloud alone, as today (**My call**). |
| `assistant.cards.keep_days` | file | 90 | 3 | Decided cards kept. |
| `assistant.web.enabled` | Settings | on | 4 | Web lookups. On when absent: each follows his own ask and costs cents. |
| `assistant.web.fetch` | Settings | on | 4 | Whole pages (D13). Off: search only. |
| `claude.budgets_usd.lookup` | Settings | 0.15 (minimum 0.05) | 4 | One lookup. |
| `claude.lookup.model` | Settings | sonnet | 4 | The reader's model; its timeout is 90 s. |
| `assistant.lookups.hourly_cap`, `.daily_usd` | file | 20, 2.00 | 4 | Bounds on lookups. |
| `assistant.sources.<id>` | file | none | 4 | A source's declaration (5.13). |
| `assistant.allowed` | Settings | `{}` | 4 | Which declared sources and tools are on, and each cap (1,000 to 20,000 characters). A mapping, checked by its own validator (5.13). |
| `handoff.machines`, `handoff.ssh_key` | file | no machines | 5 | 5.14. |
| `handoff.poll_seconds` | file | 60 | 5 | How often the scheduler pulls a running hand-off's status. |
| `handoff.stall_minutes` | file | 20 | 5 | A live run with no new event for this long is shown as stalled. |

None of the new keys is a scheduled paid run or sends mail, so none joins `PAID_SWITCHES`. The run kind `lookup` gets its
line in `runner.BUDGETS_USD`, `TIMEOUTS_S` and `MODELS`. Secrets are named in `.env.example` (`CONTEXT_SOURCE_TOKEN=`); the
suite clears them.

### 5.18 Costs, budgets and what Usage shows

| What | Budget | Measured | Where it shows |
|---|---|---|---|
| A fast-path turn | none: no run | free | The session's row on Usage: fast-path turns counted. |
| A model turn | $1.00 a session, summed in Python from `runs` (`assistant.py:519-541`) | Review aloud's turns: $0.014 to $0.054; a general turn with the view tool is not measured (9.3) | Usage: "Assistant (spoken)"; the run kind stays `aloud-turn`, so history reads on. |
| A web lookup | $0.15 each; 20 an hour; $2.00 a day | 1 to 3.6 cents, 6 to 16 s (four probe runs) | Usage: "Web lookups", with searches and fetches counted; Log → What left. |
| A source call | none: not a Claude run | not measured | Log → What left. |
| A hand-off | per card: a cap or none, and a time limit (**Owner**, Q4) | not measured (9.6) | Usage: "Hand-offs to Claude Code"; the card. |

A lookup is not counted against the session's dollar (**My call**, 13 A9). Every dollar figure is what the run would cost
at API prices and is labelled so. Searches are counted from the per-model usage, because the plain counter read 0 in the
probe; whether a search's fee is inside the reported cost is unknown, and Usage says so.

## 6. Safety, in one place

Each line is a rule a test can check. They replace the rules of `00-feature-set.md` §6, written before he decided.

### 6.1 The injection boundary

| # | Rule |
|---|---|
| B1 | The session's Claude process lists only `mcp__factotum__` tools at its start, or it is ended. `kept_init_ok` and its two tests are untouched. |
| B2 | That process holds his private data and others' text, and no way out as a tool it can carry out. Its ways out are gates: the lookup request and the hand-off draft. A read of a `trust: own` source goes only to his own server, and is logged. |
| B3 | A reader run lists exactly WebSearch and WebFetch (or WebSearch alone), no server, no skill, no agent tool, or it is ended. Its prompt holds the question and the date and nothing else of his. |
| B4 | A web lookup's question passes the form check, and is said and shown. It leaves at once only when every word is his own from that turn, judged by Python from the stored heard text. Otherwise it leaves only on a plain yes heard clearly or a tap. No tool on any surface can give that yes (**Owner**, D3). |
| B5 | A reader's fetch of a non-public address ends the run, and its result is thrown away. |
| B6 | A finding has fixed fields with caps. Every source it names is a page that run fetched or a link that run's search returned. It reaches the model as marked data, and the voice reads it from its stored fields with its host. |
| B7 | A finding never supports a Done or a Drop. The only operation ever built from a card is `add_note`, built by Python. |
| B8 | A source's write tools are on no list. A tool outside a source's declared `read_tools` is refused before any request. A third-party source, a skill, and a source that needs a sign-in step (`auth: oauth`, until stage 4's plan settles Q3) are refused by the validator. A source's result is capped, marked as data and recorded. |
| B9 | In a hand-off prompt, others' words appear only inside the one fenced data section. The card and the confirmation carry the mark of what the session had read. |
| B10 | A secret is never on a command line, in a config answer or in the Settings table. |
| B11 | No tool on any surface (the session's process, the connector, the skill server, a chat turn) can confirm or send a hand-off, or confirm a lookup. A test lists every tool on every surface and walks the calls: `handoff.start` has exactly one caller, the send route. |

**Which run holds what.** A test builds each run's command and compares its tools with this table.

| Run | His private data | Text written by others | A way out |
|---|---|---|---|
| The session's Claude process | Yes: tasks, mail, Slack, recordings, calendar, his own sources | Yes: the same, and findings as marked data | No tool. Two gates; reads of his own server, logged. |
| The reader run | No. Only the question | Yes: search results and pages | Yes: a search and a fetch. Allowed because it holds nothing of his. |
| A hand-off's Claude Code session | Whatever that machine holds; it is his own session | The data section, marked | Whatever Claude Code can do there, within the wrapper's limits. It cannot write into Factotum. |

The assistant already reads mail and can stage changes; that was acceptable because nothing led out. This design gives it
requests that lead out, and each is safe only as a gate. The places to review hardest: that the lookup's yes and the send's
tap can never be given by a model, and that the own-words check reads Python's record.

### 6.2 The wrong-task rules

| # | Rule |
|---|---|
| W1 | A change by voice or by the model lands only on the session's focus. A tool call naming another ref writes nothing. |
| W2 | A change acts only once the focus was read out to the listening device, however it came into focus. Only the page that holds the session can report "heard" (its session id and page token; 409 otherwise). In Review mode "read out" is today's record, `review_pass.said_by`, and no other (5.3). Tests: tap task C on the desk while the phone listens; "done" before the phone has said C stages nothing. A "heard" report from the desk's page is answered 409 and marks nothing. |
| W3 | "The second one" is resolved by Python against the working list's stored order, never by the model. |
| W4 | The model may name only task ids the server gave it this session: every tool it can call records the ids it returned (5.6), and a test checks each tool does. After `assistant_view` the server says the list. |
| W5 | A spoken name or number, a model's pick, or a choice only proposes a task. A close on such a focus always asks first. |
| W6 | Any counted press, on any tab or device, drops a turn that has not written. Every hand route is classified. |
| W7 | The server, never the model, says what was staged, and names the task from the database. |
| W8 | A list keeps its keys in the order read. A task closed, changed or merged since is named as such and never replaced. A new list's places mean nothing until it was read out. Test: read three, close the first elsewhere, say "the second one": the task read second comes into focus. |
| W9 | When a finding is said, the server names its lookup's task. Test: ask with A in focus, move to B; "add that to the task" stages on A, "add it to this one" on B. |
| W10 | A view tool call carries a view's name and words, never ids; a call with ids changes neither list nor focus. |
| W11 | The model cannot change a task in the turn it brought it into focus. |

### 6.3 Confirmation, graded by what can be taken back

| What | Rule |
|---|---|
| Read, list, move a cursor | At once. |
| A staged change on a heard focus | At once; read back with the task's name; "undo" takes it back. |
| A close (done, drop, dismiss, merge) | Asked first when heard loosely or quietly, always when the focus came by name, by the model or by a choice, and always for a compound ("drop the second one"). |
| Any change on a focus not yet heard | Not staged: the line is read and the change asked. |
| A task dictated by voice; a task the model composed | Made at once, read back, "undo" takes it away; a card (D14). |
| "Accept", "discard" on the card just said | At once; "undo" reverses it. |
| Apply | The tray read back, then a plain yes. It is the owner's own word, as today: a `review` batch whose cause says `applied_by: said`, in Review mode and in Assist mode (5.7). Only in Review mode does it mark the day reviewed. |
| A web lookup | B4. The bar's Yes and No are answers through the say route; an edited question is sent from its card (5.11). |
| A note from a finding | Staged at once on a task that was read out, else asked; read back with the task's name (D11). |
| A hand-off | Two page routes and a tap in a dialog that names everything the token binds (D10). |

### 6.4 What leaves the machine, and on whose say

| # | What | On whose say | Logged |
|---|---|---|---|
| L1 | The text of each turn that goes to Claude: his words, and what the assistant reads to answer him | None. As Review aloud and Chat work today. | `runs` |
| L2 | A query to a `trust: own` source | None: it is his own server (D3). | `egress`, `own_source` |
| L3 | A web lookup's question, every word his from that turn | None; said and shown (D3). | `egress`, `own_words` |
| L4 | A web lookup's question with any other word | His yes, by voice or tap. | `egress`, `said` or `tap` |
| L5 | A hand-off prompt, to a machine of his | A tap in the page's dialog. | `egress`, `page_tap`; the Log |
| L6 | The sound of his voice | Never. The ear runs on his machine. | — |

Further rules: a hand-off's first step checks the repository's remote and stops if it is not the configured one. A coding
session has no way to write into Factotum; results are pulled. A finished run brings its task to Review, where Done is
offered and never pre-selected; nothing closes the task but him (5.14; Q5).
The key Factotum holds for a machine can run only that machine's wrapper, and the wrapper refuses any folder, place or mode
outside its own file.

## 7. His asks, traced

Task names, sites and counts are invented; each count follows the rule of 5.9 (after a pick, the view's total less
one). **The waits.** Fast path: the ear and the voice only. Model path with one tool call:
1.7 to 1.8 s was measured in Review aloud; a general turn has not been timed (9.3). On both paths Python runs the same view
and the server says the same words.

**Ask 1. "What's the most important thing I could be working on right now?"** Model path: thirteen words will not arrive as
a table entry. Claude calls `assistant_view("most_important")`. Say 42 open tasks are offered and three are left out. He
hears "Send the lab report, due Friday, firm. It's first on your Top list. Forty-one more after this one. Three more are set
aside or waiting." "More" would read the second, third and fourth. He sees the focus line, the list numbered, the
row marked in place. Short form: "what's most important", on the fast path.

**Ask 2. "Read me the top overdue item."** Fast path: a table entry. Say three firm dates have passed. He hears "Renew
the parking permit, was due Tuesday, firm. Two more after this one. And one soft date has passed." He sees the first row of
Overdue marked (S2).

**Ask 3. "What should I be working on for the DiCE Lab?"** Model path: `assistant_view("project")` with the project as
heard. The view is a pick: with four open tasks in the project he hears the first in full, "Draft the consent form, due
Thursday. Three more after this one." On a loose match the server first says "I took that as {project}."; with two candidates,
"Which one, A or B?" (Ruling 10a: no colon). Short form: "`<project>` tasks", which asks for the list: "Four open for {project}." and three names.

**Ask 4. "I've got 10 minutes, find me the most important task that I could finish right now."** Model path:
`assistant_view("fits")` with ten minutes, the smallest size. Say three tasks fit. He hears "Reply to the room booking,
due tomorrow, sized extra small. Two more after it. Three have no size yet." Short form: "I've got ten minutes". Hand-made tasks mostly carry
no size (N3 §2.8); `view sizes` shows him the share.

**Ask 5. "I want to clean up my tasks, let's step through them and discuss changes and update."** Model path for the first
sentence: `assistant_view("all_open", step: true)` (stage 3). He hears the count, then the first task's line. Then most
answers are fast: "next" moves on and stamps nothing; "move it to Friday" stages and is read back; a sentence goes to the
model on that task. A checkpoint comes after "Items per sitting"; at the end the tray is read back and he says "apply".

**Ask 6. "What tasks do I need to have done in the next week?"** Model path: `assistant_view("due")` with the window as he
said it. He hears "Two overdue. The parking permit, and the lab report. Then seven due in the next seven days. The consent
form, Thursday. And six more." (the words corrected by ear in stage 0, Ruling 10) He sees all nine numbered, the overdue part first. Short form: "what's due this week".

**Ask 7. "Any question…"** Questions about his tasks, mail, calendar and recordings go to the model, which reads through
today's tools. Questions about the world are lookups; about his past Claude work, Claude Context; delegated work, a
hand-off. Anything else gets one sentence saying it cannot.

**A web lookup: "Look up when the conference registration closes."** Model path: Claude calls `lookup_request`. If every
word was his: "Looking up: “when the conference registration closes”." and it goes. If the model added a word from the task:
"Look this up on the web: “…”? Yes or no." The reader took 6 to 16 s in the probe; he goes on meanwhile. Back within about
8 s it is said at once, otherwise at the next gap: "Your lookup about Register for the conference is back. From
example.org: “registration closes on the twelfth of January”." He sees the card. "Add that to the task" stages the note.

**His own Claude Context: "What did I work out in Claude about the simulator last week?"** Model path: Claude calls a
`src_context_…` read tool directly. No yes is asked; the strip shows "Reading Claude Context…"; the call is in Log → What
left. Its wait has not been measured.

**A hand-off: "Write a prompt for Claude Code to fix the export bug."** Model path: Claude asks for "done when" if nobody
said it, then calls `handoff_draft`. He hears "I drafted a prompt for desk: fix the export bug. It is on the screen to
send." He taps Copy; or he taps Send to…, reads "Send to desk, app folder, in a new worktree, acting without asking, capped
at $5.00, 4 hours? Drafted after reading a mail from Dana." and taps "Start on desk". When the session ends, the task
comes to Review with "A hand-off finished" and what the session reported. Keep, Done and Later are offered; none is
suggested, and nothing closes the task but him.

## 8. What needs the screen in the first build

| What | Why | What he still gets by ear |
|---|---|---|
| Starting a session; resuming after a lock, a call or a pause | The phone gives a page the microphone only inside a tap. | "Where were we", once resumed. |
| Stopping the voice mid-sentence | Half-duplex. | Short answers; in earbud mode, a key. |
| Sending a hand-off; picking its machine and settings; reading or editing the whole prompt | **Owner**, D10. A coding session can do far more than anything in Factotum; he should read what goes. | The goal, the mark, "discard", revising by asking. |
| A finding's link, and findings beyond the second | An address is not speakable. | The host, every time. |
| Editing a lookup's question; adding a source or a machine | Rare; a config file and a setup step. | He says no and asks again. |
| Anything with the phone locked or in a pocket | The installed app works only in front (D7). | Nothing. |

## 9. The stages

Each stage has its own plan, is built by subagents in a worktree, reviewed, checked in a browser at desktop and 390 px on a
database copy, then merged and deployed before the next begins. SPEC, SETUP and CLAUDE.md are brought up to date in each.
Each stage below says what it needs from the stages before it. No stage needs anything from a later one; where a table
or a field is made early for a later stage, the earlier stage says so.

### 9.1 Stage 0: definitions

**Needs:** nothing built before it.

**Builds:** `definitions.py`; `views.py` (every task view but `quick`; the `review` entry, which is a name over
`review_queue.items` and changes nothing; not the two wrappers `say_task` and `say_page`, which need a walk and come in
stage 2); `dates.resolve_window`; the spoken task line, list
and templates (`spoken.task_line`, `view_words` and the keys of N3 §2.7a); `screen_lists` and its two routes; the page
drawing Today and Timeline from them; the brief, the summary,
`tasks_query` and every "today" switched to `definitions.today`, which `review_queue.today` now calls; the two taxonomy
keys; two read-only commands that never migrate,
`python -m factotum view NAME [--window --project --minutes --say --json]` and `view sizes`.

**After it:** nothing new by voice. The screen, the brief and the tools agree on "overdue" and "most important".

**What changes on his screen** (the whole list; 5.8 has the detail). Each is shown to him at this stage's review, on a
copy of his database at desktop and 390 px, before the stage is deployed:

- S1. Timeline's Overdue holds firm dates only; a new group, "Soft dates passed", follows it.
- S2. Rows inside Today's Overdue, Due today and Due tomorrow, and Timeline's Overdue, are in Top-then-score order.
- S3. A row moved by a staged date changes group one round trip after the tap; its chip still changes at once.
- S4. The morning brief leaves Later tasks out of its urgent groups and counts them.
- S5. `/api/tasks`, commands, the add line and Search use the owner's day; invisible where his zone is the machine's.
- S6. A due with an offset is on the owner's day of that instant (added in stage 0, Ruling 4).

**Proven by:** a node parity test comparing `screen_lists` with the old JavaScript on a fixture of every group, whose only
allowed differences are S1 and S2 (no test pins the page's grouping today, so this is the only proof); a node test comparing
`as_applied` with the page's overlay; the scoring guard tests; the new words through `tests/test_spoken.py`'s checks.
**Paid checks:** none. **Leaves ready:** views any caller can run; one owner's-day function; S1 to S5 seen by him.

### 9.2 Stage 1: the walk, with Review on it and nothing visible

**Needs:** nothing from stage 0 in code. It is deployed after stage 0 so that each deploy changes one thing.

**Builds, in four steps, the suite green at each:**

1. **The parity harness, on the old code.** `tests/test_review_walk_parity.py` drives a fixed script through the API and the
   review tools on fixture databases: begin, resume, every move, the checkpoint, every option, `rec`, Keep all, regroups,
   arrivals, Apply, Undo, the connector's seven tools, matched aloud turns. Each answer is stored in
   `tests/golden/review_walk.json`, recorded at `db5dfbc` and committed before any code moves.
2. **The engine extracted, on the old tables.** `walk.py` and the `review` kind; `review_pass` delegates. No test file
   changes. A new `tests/test_walk_engine.py` runs a test-only kind.
3. **The storage move.** Migration 3, as 5.15 spells it out. Tests change only in names: about 34 SQL lines and four
   schema-version pins (`tests/test_usage.py:182-207`). New tests, one per case: a fresh database (nothing copied, no
   backup); old tables that are empty (dropped, no backup); old tables with rows (ids, items and the id sequence copied, a
   backup made, a second run does nothing).
4. **The proof on real data, before the deploy.**

**After it:** Review, Review aloud and the connector's review tools exactly as today.

**Proven by (no visible change):** the page is not edited at all, so its 180 node-run tests and the 8 field tests pass
unedited; the Review, aloud and tool tests pass with only the name changes above; and, on a copy of the real database,
`tools/walk_parity.py --copy-of DB` serves the old commit and the new code on two ports and compares the normalised bytes of
the same reads and the same script of writes; `tools/aloud_soak.py` (free mode) passes on an old copy and a new one;
`tools/aloud_restart.py` on a copy; five Review aloud states screenshotted at 390 and 1280 px before and after. **Paid
checks:** none.

**Deploy notes:** a rollback is the previous commit and a restart; only Review's cursor is lost, never a decision. A Claude
Code session started before the deploy keeps the old skill server, whose review tools then fail loudly; SETUP says to
restart such sessions.

### 9.3 Stage 2: the session, the focus and the bar on every task tab

**Needs:** stage 0 (the views, the definitions, the spoken task line and list) and stage 1 (the walk engine and its
tables).

**Builds:** kinds `one` and `list` (not stepping), `reviews=False`; `walk.after_apply` for `list` and `one` walks, called
by `tray._after_apply` for every live walk; the session columns, the focus token, the page token, the heard rule in its
two modes, the guard; press coverage; `match_in` with the rows marked stage 2 in 5.5; the spoken Apply in Assist mode
with its cause (5.7); the new tool list, the wrapper that records what each tool returned, one view per turn; the message
and `prompts/assistant.md`; what is said when the model cannot run; the session thread,
`assistant_seen`, `assistant_read`; `views.say_task` and `say_page`; `core.turn`, the `/api/assistant/*` routes and the
CLI. Made here for later stages and unused until then: `assistant_read` is read by stage 5's mark; the `card` field of
the message and `aloud_sessions.card_said_json` stay empty until stage 3. The page lands in four commits:
(a) three helpers whose Review answer is today's literal test (`aloudSurface`, `aloudFrontKey`, `aloudMode`), no test
edited; (b) Assist mode beside it, with `aloudFocusHtml()` and `aloudStack()` returning nothing in Review mode, so the 85
pinned bar outputs do not move; (c) the two tests that pin "Review only" as behaviour rewritten in a commit of their own
(`test_the_hooks_sit_in_the_one_path`, which also pins the pause under a task page, and `test_media_keys`), with
`render` no longer ending or pausing a session; (d) the phone's CSS and the header button, the rule
`body.page-on .aloud { display: none }` removed, and the Talk button and the bar on the phone's task page (5.10).

**After it:** asks 1, 2, 3, 4 and 6 from any task tab; changes on the focus; "back to review"; the screen to catch up;
the tray applied by voice or tap from any tab.

**Proven by:** unedited and green: the start check, `DISALLOWED_KEPT`, the matcher's Review tests, the plain yes, the nonce,
the claim tiers. Rewritten on purpose: the tool-list pin and the two page tests. Kept with only the tool's name changed:
the two tests that pin Review's read-out rule (5.3). New: the route classification; W1, W2, W8,
W10, W11; `test_review_mode_heard_is_todays_rule`; `test_every_aloud_tool_records_what_it_returned`; a "heard" report
from a page that does not hold the session answers 409; an empty view makes no walk; a second view in a turn is refused; a
`list` item set for Later stays decided after an Apply; a spoken Apply in Assist mode writes a `review` batch whose cause
says `applied_by: said` and does not mark the day reviewed; the 62 utterances' paths, those of later stages expected as
not understood; a session through `core.turn` alone; `tests/test_assist_page.py`. In the browser at 390 px: the task
page with a session live, and a task opened from Review during Review aloud (5.10). **Paid checks:** one
general session on a copy with `assistant_view`, for a turn's cost and wait (ceiling $0.30); the soak once with
`--sentences 3`, because Review mode's tool names changed (its own ceiling, $0.30).

### 9.4 Stage 3: walks over any list, and adding by voice

**Needs:** stage 2 (the session, the focus, `match_in`, `core.turn`, the stack), and through it stages 0 and 1.

**Builds:** `walk.step` and stepping outside Review; `assistant_view`'s `step`; `quick`; the fast-path rows marked stage 3
in 5.5 (Walk, Capture, Card, "what's waiting", "step through them", "go through them"); `add_task`; `by_hand.add`'s two
new arguments, `reminders=` and `cause=`; the `cards` table with kind `task`, its routes and its drawing, the stack's
waiting block and `/c/<id>`; "undo" for a batch and for a card decision;
nightly pruning of ended session walks. **After it:** ask 5; adding a task by voice.

**Proven by:** stepping tests on the engine; "keep" outside Review stamps nothing; a dictated add is one batch that undo
removes; a composed add is a card and writes no `evidence` row. **Paid checks:** one session on a copy that steps a list and
adds two tasks (ceiling $0.30, **My call**).

### 9.5 Stage 4: outside information

**Needs:** stage 2 (the session's process and its recording wrapper, the question kinds, gaps) and stage 3 (the `cards`
table and its drawing). Its plan first settles Q3 (12.2) with him: until then the sources half is planned for a
bearer token only, and `auth: oauth` is refused.

**Builds:** `lookups`, `egress`; the gate, the reader's command, check, hook and watchdog; validation; the worker; the
question kinds `lookup` and `note`; the card kind `finding`; notes
from findings; `sources.py` with `allowed_problem`, `mcp_http.py`, `source-check`, Settings → Sources; Log → What left; the
Usage line. **After
it:** web lookups from any site, findings as cards and notes; Claude Context read directly.

**Proven by:** a fake `claude` playing the reader's events; B3 to B8; W9; the kept process's command with one source ticked
lists only Factotum's tools; no `evidence` row is ever written by a lookup or a note. **Paid checks:** whether a hook runs
under the isolation flags (about a cent); five real lookups on a copy, one of them needing a yes (ceiling $0.50, **My
call**); one real Claude Context call, once Q3 is settled.

### 9.6 Stage 5: hand-off to Claude Code

**Needs:** stage 2 (`assistant_read`, recorded since then, for the mark), stage 3 (the `cards` table and the card page)
and stage 4 (`egress`; and, for "how did that go?" in the session's own words, a Claude Context source that is on:
without one, `handoff_status` still gives the state, the cost and the last message). Two parts wait on his answers: the
time limit and what Review does at the end are as he decided (Q4, Q5; 12.2).

**Builds:** all of 5.14, with `handoff.poll_seconds` and `handoff.stall_minutes`; the card kind `prompt`; the Review reason
`handoff`; the fixed reply to "send it". **After it:** "write a prompt for Claude Code to…" from any tab; a card with Copy;
one tap sends to a machine; "how did that go?".

**Proven by:** B9, B11; the suite never reaches a machine (one function, replaced by a fixture); the wrapper tested as a
pure file against a fake `claude` and a temporary repository; a finished hand-off's task reaches Review with the reason
and the report, no answer suggested, and no batch written. **Paid checks:** ten on his machines, on a scratch repository
(C1 to C10, each with its ceiling, in appendix 14.3; $2.00 in all): the restricted key and stdin; a run surviving the SSH
session's end and a service restart; the worktree from local HEAD with Factotum's session id; what a plan-mode run ends
with; the acting mode and a denied push; how far a run passes its cap; the time limit's result; the login fields; Claude
Context finding the session; and end to end from the page on a copy.

## 10. Left to the builders

Decided here: what. Left to them: how.

- The wording of the sentences marked † in 5.9, and of the page's fixed tables. Each joins a table the forbidden-words test
  reads, and each spoken one passes `review_mcp.speakable`. The same holds for four more: the refusal a second view in a
  turn gets; the Assist-mode twins of the two "why" sentences (5.6); the one sentence `source-check` and the validator say
  for a source that needs a sign-in step; and `recommend.TEXTS`' sentence for a finished hand-off.
- Where the Talk button sits in the top row of the phone's task page, and the entries of `ALOUD_RECORDS` per tool.
- The bar and the stack at 390 px, drawn and looked at; the sketches in 5.10 were not rendered.
- Tool descriptions (`ALOUD_DESC`), which must agree with what the server does.
- The function-word set and the suffix table of the own-words check; the pattern for sentences that address a reader.
- How the pending list is held between its first clip and its heard report, provided W8 holds.
- The fixtures, and the golden file's normalisation beyond timestamps.
- Whether `walks` gets every column in migration 3 or the later ones through `MIGRATIONS`.
- The wrapper's state folder, and its way of detaching where the user's service manager is not available.
- The shape of `screen_lists`' groups beyond the fields N3 §2.5 names.

## 11. Later, and what the design does now so each fits

| Later | What is in place for it |
|---|---|
| The Claude app, a Siri shortcut or a native app as a caller | `core.turn` is the whole core: words in, sentences out. The promises of section 6 are about the page route: the connector already offers `stage_changes` on any task id, outside the focus rules. |
| A spoken send of a hand-off | The token's binding and its `by` field. It would come through the fast path as his own word, and be refused for a marked card. |
| Mail drafting by voice | A fourth kind of card; a second kind of send behind the same token shape. |
| Skills on the Settings list; a third-party source | `kind: skill` and `trust: third_party` in a source's declaration, each only on a reader run with a start check of its own. |
| Walking cards one at a time; one change to several tasks | A new walk kind; `walk.decide` per key with a confirmation that reads every name back. |

## 12. Calls he has not seen, and the questions put to him

### 12.1 Calls made in the notes and in this document

| # | Call | What it trades off |
|---|---|---|
| 1 | New tables, a copy with ids kept, the old tables dropped; `review_pass.py` stays as Review's facade (N1). | A rollback that is a restart; a module named "pass" whose rows are walks. |
| 2 | No stack of walks; a list does not step until asked (N1). | "It" never moves silently; no "back two lists". |
| 3 | "Only Review reviews" applies to Later too (N1). | Wider than D15's words: a Later said on Today no longer counts as reviewing the task. |
| 4 | The names `aloud_sessions`, `aloud_turn` and the page's `aloud…` are kept (N2, N4). | Old names for a wider thing; the tests and Usage's history keep reading. |
| 5 | The server says a view's list at once; nothing the model writes after is spoken (N2). | The model cannot reword the list, nor add a closing line. |
| 6 | A compound "`<change>` the `<nth>` one" always asks (N2). | One more exchange. |
| 7 | Fast-path capture takes the whole rest as the name (N2). | "Under the grant" stays in the name until he moves it. |
| 8 | The session's thread is read-only on the Chat tab (N2). | A typed follow-up there starts a new chat. |
| 9 | "This week" is the next seven days and "next week" the seven after, and the spoken head says the span (N3; settled by the lead, formerly Q1). | No renaming on the screen; "next week" said on a Friday starts on Saturday, which the head makes audible. |
| 10 | D8 applied literally: a firm-dated task that waits on someone is left out and counted (N3). | The voice counts what the screen's Ready-now filter shows. |
| 11 | The numbered list is its own block; only the focus is marked in place (N4). | Works on every tab; costs height on a phone. |
| 12 | Entering the Review tab does not switch the session (N4). | One more tap to review aloud during an Assist session. |
| 13 | `j` and `k` do not set the voice's focus; the bar stays at the top on a phone (N4). | No spoken name per keystroke; a longer reach for the thumb. |
| 14 | Waiting cards show on Today and the opened task, never on Review (N4). | Review's count keeps its meaning. |
| 15 | The own-words check is strict; two findings are said (N5). | Sometimes one more yes; short by ear. |
| 16 | A source's tools go to the session's process only (N5). | Chat and the connector do not gain them yet. |
| 17 | A hook and a watchdog guard a reader against local addresses, with no list of hosts (N5). | Any site, as he asked; a lookup the watchdog ended is thrown away. |
| 18 | Machines in the config file; the real limits in the wrapper's own file (N6). | A compromised Factotum cannot widen them; a restart to add a machine. |
| 19 | A hand-off loads his own Claude Code settings, starts from local HEAD, and is always `claude -p` (N6). | The session he would have started; his hooks run unattended; no question mid-run. |
| 20 | `assistant.enabled`, on when absent (this document). | Talk appears at stage 2's deploy wherever Review aloud is on. |
| 21 | Ask 5 gets no "everything, or one project?" question (this document). | A long walk, bounded by the checkpoint. |
| 22 | Lookups are not counted against the session's dollar (this document; 13 A9). | Two figures bound a session instead of one. |
| 23 | The stage 3 and stage 4 paid checks and their ceilings (this document). | No note named them. |
| 24 | Top-then-score order inside the urgent groups (S2) is built in stage 0 and shown to him at stage 0's review before it is deployed, with S1 and S3 to S5 (N3; settled by the lead, formerly Q2). | "Top overdue" is the first row he sees; a visible reorder, which he sees before it ships and can send back. |
| 25 | In Review mode "heard" is today's rule and no other (`review_pass.said_by`); `focus_heard` belongs to Assist mode (5.3). | Review aloud is untouched; two records of "read out", one per mode. |
| 26 | `walk.after_apply` for `list` and `one` walks is stage 2's; a spoken Apply in Assist mode is a `review` batch with `applied_by: said` that does not mark the day reviewed (5.2, 5.7). | The cap and recipient rules need no change; a batch applied by voice on Today carries the source `review`. |
| 27 | Each fast-path row names the stage that first carries it; before that it is not understood (5.5). | In stage 2 "step through them" or "add a task …" reaches the model, which says it cannot yet. |
| 28 | Every tool the session's process can call records the ids and the others' text it returned, and answers an error when the record cannot be written (5.6). | One short write per tool call; a failed record costs that answer. |
| 29 | An empty view makes no walk (5.2). | After "nothing is overdue", "the second one" still means the list before. |
| 30 | When the model cannot run: the fixed sentence for why, once, then the recovery ladder; Assist mode stays on, fast path only (5.6). | Long asks go unanswered until the model is back; he is told the short forms. |
| 31 | After a pick the count is the view's total less one; "more" reads the next three from place two (5.8, 5.9). | A large number can follow the first task ("Forty-one more after this one.", the words of stage 0, Ruling 10). |
| 32 | A "heard" report carries the session id and a page token; 409 from any other page (5.3). | A reloaded page must take the session over again before it can report. |
| 33 | The bar's Yes and No to a lookup go through the say route; `/confirm` is only for a question edited on its card, with the row's own token (5.11). | One more kind of token; the question's token still never leaves the server. |
| 34 | "Names a task": a case-folded whole-word match of the short name or the first five words, after `spoken.flat` (5.6). | A paraphrased name gets through; a very short name may drop a harmless sentence. |
| 35 | One view per turn; `step` refused until stage 3 (5.6). | "What's overdue, and what's due this week" gets its first half; he asks the second. |
| 36 | A gap is defined once and used wherever a finding waits to be said (Words; 5.11). | A finding back during a pause waits for Resume. |
| 37 | `by_hand.add` gains `reminders=` and `cause=` and nothing else (5.7). | The typed add line is untouched; a voice add's reminder rides in its create. |
| 38 | On a phone the bar and the stack show on the task page, and a session is no longer paused under one (5.10). | Opening a task during Review aloud brings it into focus instead of pausing: one "back to review" to return; more sticky height on a small screen. |
| 39 | One owner's-day function, `definitions.today`; `review_queue.today` calls it (5.8). | A name kept in `review_queue` that only forwards. |
| 40 | `python -m factotum assistant`: fast path only unless `--sentences`; `--db`, or it refuses beside a live session; never migrates (5.7). | A terminal can neither take his session over by accident nor spend; trying the model needs a flag. |
| 41 | Migration 3 copies only when the old tables exist, sets the id sequence, drops them, and does nothing on a fresh database (5.15). | Three test cases instead of one. |
| 42 | `assistant.allowed` has a validator of its own, called by `PUT /api/settings` (5.13). | A second kind of Settings check beside the type check. |
| 43 | `handoff.poll_seconds` (60) and `handoff.stall_minutes` (20) are file-only keys (5.17). | A restart to change either. |
| 44 | Appendix 14 copies the walk's signatures, the message's fields and stage 5's paid checks from the notes, and points to three more passages. | A longer document; the plans need not open three notes for the essentials. |
| 45 | A view's shape per utterance: "anything overdue", "what's overdue", "`<project>` tasks" and "go through the `<project>` ones" are lists; the rest take the view's own shape (this document, 5.8). | "`<project>` tasks" says a count and three names, not the top task. |

### 12.2 The questions put to him, and his answers (2026-11-22)

He approved this design on 2026-11-22 ("I approve of the spec. Please proceed.") and answered the three questions that
were open. Q1 ("this week", "next week") and Q2 (the order S2) were settled by the lead earlier and are rows 9 and 24 of
12.1; their numbers are not reused.

**Q4. SETTLED. A time limit is the only bound on an "uncapped" hand-off.** His answer: "I think the time limit works."
"Uncapped" means no dollar cap, and always a time limit per folder: four hours by default, editable on the card up to the
machine's longest (5.14).

**Q5. SETTLED. What Review does when a hand-off finishes.** He took the recommendation. The task comes to Review with the
reason "A hand-off finished" and what the session reported; the options are Keep, Done and Later; Done is offered and
never pre-selected as the suggested answer, because a session's own report is not proof; nothing ever closes the task but
him (5.14).

**Q3. FOUND, with one choice left for stage 4's plan. How his Claude Context server lets a program sign in.** He did
not remember, and pointed to the server itself. What was read there (its README, its notes on sign-in and its example
configuration; no secret and none of his own configuration was read): the server offers no token for a program. Its only
way in is a browser sign-in through its own sign-in proxy, which lets in only the accounts on an allowlist, checked at
sign-in, at every token check and at every request; it accepts the return addresses of the Claude apps and of clients
running on his own machine; a token it issues lives up to a year; and it can be set to refuse callers outside listed
networks. So answer (a) of the first draft ("it can issue a read-only token") is not available as the server stands. The
choice, to be put to him when stage 4 is planned, because it is three stages away and changes nothing before it:

- (a) **Add a read-only token for one named program to his Claude Context server.** The server itself then keeps the
  write tools from Factotum, whatever Factotum asks for. It costs a change in that server, whose rule today is that
  sign-in is never optional; it is a natural first hand-off prompt once stage 5 exists, or a small piece of work before
  stage 4. Stage 4 is designed for this.
- (b) **Factotum signs in as a client of its own** (a `factotum source-login` step in a browser, the token kept in a file
  only he can read). No change to his server. Factotum's own tool list is then the only thing that keeps the write tools
  out, and the token is as wide as the one the Claude app holds.
- Recommended: (a). **Waits on it:** the sources half of stage 4's plan. Stages 0 to 3 do not, and web lookups in stage 4
  do not.

## 13. Appendix: where the notes disagreed, and how each was resolved

The notes were written in parallel. The owner's decisions came first; then the note whose area owns the thing.

| # | Disagreement | Resolved as |
|---|---|---|
| A1 | The walk's functions: N2 assumed `walk.make`, `walk.cursor`, `walk.items`; N6 `walk.focus`; N5 `focus.current`. | N1's interface. Focus readers live in `aloud/focus.py`, with the names N5 assumed. |
| A2 | N2's focus token needs a revision raised on every cursor change; N1's `rev` is raised by every write. | A new column, `walks.cursor_rev`. This document's addition. |
| A3 | When a new list becomes the working list. N2: at once. N1: once read out. N4: a pending list drawn while its clips play. | N1 and N4, with `pending_walk_id`; until then a place resolves against the old list's stored order. This document's mechanism. |
| A4 | Which rows of a list were read: N2 and N4 assumed a field; N1 stored nothing. | `walk_items.read_at` and `walk.mark_read`. This document's addition. |
| A5 | The views' call shapes: N1 assumed ids; N2, N5 and N6 assumed sayers that take a connection. N3's functions are pure. | N3's shapes, plus two wrappers, `views.say_task` and `views.say_page`. |
| A6 | "Read them again": a new ask (the feature set), or a reference (N2). | N2: it reads the stored list from the top. |
| A7 | The strip's length: six (N2) or four (N4). | Four. |
| A8 | Routes: everything under `/api/assistant/*` with aliases (N2), or `/api/aloud/start` with new fields (N4). | Today's `/api/aloud/*` paths stay and gain fields; only new things get `/api/assistant/*`. |
| A9 | The session's dollar also counts readers (N2), or a lookup has its own bounds (N5). D23 lists them apart. | Apart. |
| A10 | A composed task in stage 3: a suggestion card in `evidence` (N2), or the `cards` table (N5). | N5. |
| A11 | Card names and kinds: `cards.put` (N2), `card.create` and kind `handoff` (N6), kind `prompt` (N4, N5); the mark stored twice. | N5's names; kind `prompt`; the mark lives in `handoffs`. |
| A12 | The card just said: on the session row (N2), `cards.last_named` (N5), `cards.said_id` (N4). | One store, the session row; `cards.last_named` reads it. |
| A13 | Question kinds: `choice`, `gate` (N2); `lookup`, `note` (N5). | `choice`, `lookup`, `note`. |
| A14 | The tool-list pin: kept at 28 (N5), grown to 32 (N6), rewritten (N2). | N2 owns it: rewritten in stage 2, grown in each later stage. |
| A15 | Entering the Review tab during a session switches it (N2), or does not (N4). | N4. |
| A16 | Today's arrangement stays in the page (N4), or moves to Python (N3). | N3. |
| A17 | `assistant.sources` named both the file's declaration and the Settings dictionary (N5). | The Settings key is `assistant.allowed`. |
| A18 | The record of what a session read: N6 assumed it from N2; N2 named no store. | A new table, `assistant_read`. This document's addition. |
| A19 | Routes the page needs that no note listed: a session walk's move and decide, the strip and walk reads, a hand-off's edit, copy and stop, machine readiness. | Added to 5.16. |
| A20 | The feature set, written before he decided: Claude Context through a reader; a yes before every lookup; no whole pages; Review's pass left alone. | D2, D3, D13 and approach C. |
| A21 | Media keys off Review: left out (the feature set), or acting wherever the bar shows (N4). | N4. Unproven on his phone. |

## 14. Appendix: what the stage plans need from the notes

Three passages are copied here from the notes and were checked against them line by line; where this document changed one,
the change is marked. 14.4 says where three longer passages are found. Where a note and this document differ, this
document wins.

### 14.1 The walk module's functions (N1 §2.5)

`factotum/walk.py`. Errors: `NoWalk` (a LookupError), `Ended`; `Refused`, `Gone` and `Stale` are `review_decide`'s. No
function commits. **Added** marks this document's three additions to N1 (13 A2, A4).

| Function | Takes → returns | Stage |
|---|---|---|
| `KINDS: dict[str, Kind]`; `register(kind)` | The kinds of 5.2. | 1 |
| `begin(conn, cfg, today, kind, *, by, session_id=None, keys=None, view=None, parent_id=None, fresh=False) -> dict` | A shared kind resumes its live walk (ending one from another day, or the live one when `fresh`). A session kind ends that session's live walk of the kind `replaced` and inserts a new one over `keys` (at most `MAX_ITEMS`, 500). Returns the row. | 1 (shared); 2 (session kinds) |
| `live(conn, kind, *, session_id=None) -> dict \| None`; `row(conn, walk_id, *, kind=None) -> dict` | Reads. | 1 |
| `plan(kind, …)` | Today's pure `review_pass.plan` with the kind first; `review_pass.plan` is `functools.partial(walk.plan, REVIEW)`. | 1 |
| `read(conn, cfg, today, row, *, source=None, tray_entries=None) -> (source, Plan)` | The plan, pure but for its reads. | 1 |
| `persist(conn, cfg, today, row, *, by) -> dict` | A resume: what the read found, written; the row again. | 1 |
| `move(conn, cfg, today, walk_id, to, *, key=None, from_key=None, by) -> dict` | Today's `move` (`next back goto first continue end`), with the kind's cap and arrival hooks. **Added:** it raises `cursor_rev` whenever the cursor changes. | 1 |
| `decide(conn, cfg, today, walk_id, key, option, *, args=None, note=None, from_chat=None, origin, device=None, by) -> dict` | The kind's `offers`, `stage`, `moves_on`; `{keys, removed, said, advanced}`. | 1 |
| `regroup(...)` | Only for a kind with groups; else Refused. | 1 |
| `step(conn, walk_id, *, by) -> dict` | A `list` walk starts stepping ("step through them"). | 3 |
| `end(conn, walk_id, why)`; `end_session(conn, session_id, why="session_ended") -> int` | Ends; never the tray, never a task. | 1; 2 |
| `after_apply(conn, decided, batch_id, *, cfg=None, today=None)` | Every live walk holding a decided key gets `done_batch_id`; each kind's `ends_after_apply`. | 1 (Review's walk); 2 (every live walk: this document, against N1's stage 3) |
| `seen(conn, walk_id, driver, *, said=None)`; `said_by(row, driver) -> dict` | Today's, per walk. | 1 |
| `mark_read(conn, walk_id, keys) -> None` | **Added.** Sets `walk_items.read_at` on those keys where it is empty; a key the walk does not hold is passed over. | 2 |
| `front(conn, walk_id) -> str`; `front_seen(conn, cfg, today, walk_id) -> str` | The stored cursor, and the cursor as the plan draws it, in `front_of`'s format (`checkpoint:<key>`, a key, `end`, `empty`, `none`). | 2 |
| `members(conn, walk_id, key) -> list[int]`; `arrived(conn, walk_id, key) -> bool`; `started_at(conn, walk_id) -> str` | Today's three raw SQL reads, in one place. | 1 |
| `snapshot(conn, cfg, today, walk_id) -> dict` | For `list` and `one`: `{id, kind, rev, cursor_rev, state, cursor_key, stepping, view, counts, items: [{key, n, task_id, state, changed, read}]}`. `n` is the 1-based place as stored, never renumbered. `changed`: the task was edited after the item was added, other than by this walk's own Apply. **Added:** `cursor_rev`, and `read` per item. It works on an ended walk. | 2 |
| `of_session(conn, session_id) -> list[dict]` | A session's walks, oldest first. | 2 |

`factotum/review_pass.py` keeps every public name with today's signature: `live`, `begin_or_resume`, `move`, `decide`,
`regroup`, `end`, `after_apply`, `seen`, `said_by`, `driver_of`, `now`, `now_more`, `last_apply`, `view`, `entry`,
`options`, `plan`, `groupable`, `alike`, `UNDECIDED`, `SETTLED`, `DRIVERS`, `WORDS`, `SAID_KEPT`, and `NoPass` =
`walk.NoWalk`, `Ended` = `walk.Ended`. N1 §2.5's second table maps each of today's private functions to its place in
stage 1.

### 14.2 The per-turn message's fields (N2 §2.6)

One JSON value on one line, built by the server. The fields in bold are new in stage 2; the rest are today's
(`assistant.py:279-310`).

| Field | Value |
|---|---|
| `said`, `by` | What he said, and how (voice, typed, tap). |
| **`mode`** | `review` or `assist`. N2 writes `assistant`; the start route's spelling is used, so there is one. |
| **`focus`** | `{ref, kind, line, heard, how}` or null. In Review mode the message carries `item`, as today, instead. |
| **`list`** | `{view, understood, refs: [{ref, name}] (at most 20), read, position}` or null. |
| **`walk`** | `{kind, position, of, stepping}` or null. |
| `question` | The pending question, as today, with the new kinds. |
| **`card`** | `{id, kind, said}` or null. Always null until stage 3. |
| `just_said`, `since`, `taps`, `today` | As today. |
| `data` | The marker. Names that a card or a mail supplied mark the message as data, as today; so do the names in `list` when `from_others` holds names (5.9). |

### 14.3 Stage 5's paid checks (N6 §5)

Run on his machines, on a scratch repository, never his real ones. Each paid run carries `--max-budget-usd` at its
ceiling. Total ceiling: $2.00.

| Check | Proves | Ceiling |
|---|---|---|
| C1 | Over ssh with the restricted key: `describe` works; `ssh host ls`, an unknown verb, a folder not listed and a mode above the wrapper's most are refused; stdin reaches the forced command. | free |
| C2 | A started run survives the ssh session's end (each ssh machine) and a `systemctl restart factotum` on the host (`systemd-run --user` from the service). | $0.15 |
| C3 | `-p --worktree factotum-hN --settings '{"worktree":{"baseRef":"head"}}' --session-id <uuid>` makes `.claude/worktrees/factotum-hN` on `worktree-factotum-hN` from local HEAD with an unpushed commit; the init's session id is Factotum's. | $0.05 |
| C4 | `plan` under `-p --permission-prompts none`: what the result holds. | $0.10 |
| C5 | Auto mode is available to his account and model under `-p`; `Bash(git push *)` is denied in a worktree run against a local bare remote. | $0.20 |
| C6 | `--max-budget-usd 0.05` on a larger brief: how far past it the run ends, and the result's subtype. | $0.15 |
| C7 | The time limit's SIGINT: a result is written; the worktree keeps the work. | $0.10 |
| C8 | `claude auth status` on each machine has `authMethod` and `loginExpiresAt`. | free |
| C9 | Claude Context finds a hand-off's session by its id within five minutes (machines marked indexed). | free |
| C10 | End to end from the page on a database copy: draft by voice, Copy on the phone, Send from the phone and the desk, finish, the Review reason. | $1.00 |

The ceilings add up to $1.75; the stage's total ceiling stays N6's $2.00. C9 needs a Claude Context source that is on
(stage 4, Q3). C7 and C10 test what he decided in Q4 and Q5.

### 14.4 Where three longer passages are found

All three are in `docs/superpowers/research/2026-11-22-assistant/design/`.

| What | Where | Used by |
|---|---|---|
| Every template key and singular form for views and task lines (`v_line`, `v_f_*`, `v_w_*`, `v_more*`, `v_h_*`, `v_none_*`, `v_l_*`, `v_win_*`, `v_sz_*`) | `03-views-and-words.md` §2.7a | Stage 0's plan copies the table as it stands into `spoken.TEMPLATES`. |
| The fields of the screen lists: `GROUPS` (key, title, members, order), a group as `{key, title, cls, ids, under, pulled}`, `ready`, `today.later_only` | `03-views-and-words.md` §2.5 | Stage 0's plan, for `definitions.GROUPS`, `views.screen_lists` and the parity test. |
| The 62 catalogue utterances by number: fast path, fast only in a state, model path | `02-session-and-focus.md` §2.5, last paragraph; the utterances themselves in `01-asks-and-conversation.md`, appendix A | Stage 2's parametrised test, each case marked with the stage of its row in 5.5. |
