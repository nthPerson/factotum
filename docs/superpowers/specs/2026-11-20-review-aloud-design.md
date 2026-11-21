# Review aloud: Factotum speaks and listens

Design, 2026-11-20. The owner approved the direction in conversation (the choices marked **Owner**);
everything marked **My call** is a decision of this document's author that the owner has not been asked
about and may overrule. Facts about the code were read on 2026-11-20 at `59d627b`; line numbers drift,
names do not.

"Voice" already means a Plaud recording in this code base (`closed_by: voice`). The feature is called
**Review aloud** on the page and `aloud` in code. The Claude app's own "voice mode" (stage 3 of the
spoken Review, built 2026-11-20) is a different path and stays as it is.

## 1. Intent

The owner goes through Review with his hands busy. He wants the Factotum screen itself to read each item
to him and to take his answer in whichever way is handiest at that moment: a tap, a spoken word, a
spoken sentence, or typing. The three must be one conversation. If the app is in the middle of reading
a task and he taps Done, it stops talking and goes on to read the next one, exactly as if he had said
"done". A spoken sentence may ask for more ("what else can you tell me about this task", "can you look
something up", "this has changed, update it and ask me again"), and then Claude answers aloud and on
the card.

Why now: he tried the Claude app's voice mode over the connector. It speaks well, but when he switched
to Factotum on the same phone and tapped, nothing answered: Claude only learns about a tap on its next
turn. He called seamless tap-or-speak "critical in whether or not it's actually useful".

Success, in his terms: he never has to think about which input the app is waiting for.

## 2. Goals, non-goals, anti-goals

**Goals**

1. With Review aloud on, each item that comes in front is read aloud, from the sentences the server
   already builds (`spoken` on the pass View).
2. A tap anywhere on a Review control interrupts speech at once and does what it does today.
3. Speech is heard whenever the app is not speaking. A short answer acts in about a second with no
   Claude run. Anything else is answered by Claude in a few seconds, aloud and in the card's
   conversation.
4. A change he asks for by voice is staged at once and read back (**Owner**: option A). Nothing reaches
   a task before Apply.
5. Typing into the bar does what saying the same words does.
6. Review without speech is untouched for an install that has no speech packages, and for him when he
   leaves it off.
7. Usage is auditable: what every Claude feature in the app consumed, by feature and by day, and what
   each aloud session consumed (**Owner**).

**Non-goals** (not in this effort)

- Talking over the app (it listens only between its own sentences; **Owner**: option A).
- A wake word; working with the phone locked or Factotum in the background.
- Drafting or sending mail by voice. Linking two tasks by naming the second one aloud.
- A paid speech service. The seam allows one later.
- Speech on tabs other than Review.
- The Factotum card inside the Claude app. That is the next project (appendix A has what the probe
  found).

**Anti-goals** (it has failed if any of these is true, even if it "works")

- A tap is ignored, delayed or swallowed because the app is talking or thinking.
- The voice and the screen disagree about what is in front or what is staged.
- Something is staged that he neither said nor tapped, and he was not told.
- A second copy of the decision rule, of the sentences about a task, or of the review tools.
- Claude applies anything. In this feature only the owner applies.

## 3. Constraints

From the owner's iPhone test (findings document, section 12) and the 2026-11-20 investigation:

- **iPhone.** The browser's own speech recognition is broken there; capture (`getUserMedia`) and a
  voice-activity detector work. Output must be an `<audio>` element; never `speechSynthesis` beside an
  `AudioContext`. Audio and the microphone start only inside a tap. It works only with Factotum in
  front; a short lock or app switch does not end the microphone. AirPods presses do not reach the page
  while the microphone is open. One-word answers were lost with the detector's default thresholds.
- **The page** is one script with no build step. `render()` rebuilds `#panel` (once per stream event of
  a chat turn), so nothing about the session may live in the panel's DOM. `onReturn` reloads the page
  on a new build unless something is typed. A press inside the card within 400 ms of a new item is
  dropped by the settle guard, before `reviewRun`.
- **The server.** Every state-changing `/api` call is JSON; `/api` never answers 401, 403 or a redirect.
  A write on the API's shared connection takes `commit_lock`, never across anything slow. Review tools
  write on a connection of their own inside `_tx`. Routes that write are plain `def`.
- **Claude.** A fresh chat turn takes 11.6 s median. One process kept open
  (`--input-format stream-json`) answered in 2.5 s for the first turn and 1.0 to 1.4 s after, on sonnet,
  **without tools** (measured 2026-11-19). With Factotum's MCP server attached it has not been measured;
  neither has a message written mid-turn, the budget across turns, or a long idle gap.
- **This machine.** RTX 3070 8 GB shared with the owner's other work; Factotum's venv has no speech
  packages; `sudo` needs his password. Local speech-to-text and text-to-speech can be installed with
  pip alone.
- **Conventions.** Person-specific facts in config; a new switch needs every whitelist line; the words
  "blocked" and "dependency" appear in nothing read or heard; text others wrote is data.

## 4. Approaches

Three ways were put to the owner on 2026-11-20.

1. **A Python matcher for short answers; the card's existing conversation (a fresh Claude run per
   sentence) for the rest.** Fast and free for short answers, 11 s for a sentence.
2. **Claude hears everything**, through a kept-open process using the review tools. One path and the
   most natural, but every "keep" waits on a model turn.
3. **The matcher of way 1, plus one Claude process kept open for the session** for everything else.

**Owner chose way 3.** His reasons: he is not sure his common case is one-word answers, and what he
cares about is a natural, seamless exchange, not Claude usage. He asked that usage be measured.

Ruled out earlier: the browser's own recognition (broken on the iPhone); a realtime speech model from
another vendor (that model would decide, against "Claude decides, Python writes").

## 5. The shape

```
 page (app.js)                         server                               children
 ───────────────                       ──────────────────────────────────   ─────────────────────────
 aloud bar  ── tap ──────────────────► existing Review routes ─┐
 mic + detector ─ clip / text ───────► POST /api/aloud/say     │            speech worker (own process)
 <audio> ◄──── audio ids ◄──────────── aloud.session ──────────┼──────────► hear(clip) → text
                                         │  match (Python) ────┤            speak(text) → WAV
                                         │  else ──────────────┼──────────► claude, kept open,
 card redraws from the View it gets ◄────┴─ pass View + tray ◄─┘            with Factotum's MCP server
```

One aloud session at a time for the database (**My call**: one owner, one voice). **A second start
takes over** (**My call**): the newest tap wins, as with the cursor; the first page learns from its next
answer or poll that the session is no longer its own, closes its microphone and says "Review aloud
moved to iPhone". Nothing is refused, so a paused session left open on a desktop never keeps the phone
out. The session is a driver of the same pass and tray every other client uses, so nothing about
Review's state is new.

### 5.1 Who is acting: one driver, two origins

Today one word, the tool context's `source`, is both the **driver** (who is walking the pass: what it
has read out, what it has seen, `review_pass.seen` / `said_by`) and the **origin** written on a tray
row. An aloud session is **one driver, `aloud`**, that writes rows of **two origins**. So the context
gains a `driver` beside `source` (default: the same value, so the connector and the skill do not
change), and `review_mcp` reads the driver where it asks "was this read out" and "what has this client
seen", and the source where it writes a row.

- What the page reports as read out (`/api/aloud/said`) is recorded for the driver `aloud`. A decision
  by the owner's word and a tool call by the Claude process are both that driver, so neither is asked
  "not looked at yet" about an item the session has read.
- What the Claude process is told happened since its last turn is built by the session itself, which
  saw every answer: taps, matched words, moves from another device. It goes in the message (7.4);
  `review_mcp.elsewhere` is not relied on for it.

`review_pass.DRIVERS` gains `aloud`. The tray's origins, today `page`, `carry`, `connector`, `skill`,
gain two:

- **`said`**: the owner's own words, matched in Python to a choice on the card. It is his decision
  exactly as a tap is. It joins the "by hand" side (`mcp_server.BY_HAND`).
- **`assistant`**: the kept-open Claude process of an aloud session acting on a spoken sentence. It is
  Claude's, like `connector` and `skill`.

Each must be added wherever the four are listed (the server investigation found them: `tray.ORIGINS`,
`review_pass.DRIVERS`, `_speaking_look`, `last_apply`, `mcp_server.SPOKE` / `BY_HAND`, the SQL inside
`direct_used` and `known_recipients`, four sentences in `review_mcp`, and the page's `movedWhere`,
`WHO`, `throughClaude`, `saidToClaude`, `trayClaude`).

While doing so, **make the two bounds fail closed** (**My call**): today an unknown `applied_by` is not
counted toward the hourly cap. The scope is the `review` batches only: one counts as Claude's in
`direct_used` unless its `applied_by` is by hand (`page`, `said`), and `_spoken_applies` /
`known_recipients` already treat a staging origin outside `BY_HAND` as untrusted. Batches of other
sources are read as today.

Also fix a fault found on the way: the page writes `moved_by` as `page · <device>`, but
`review_mcp.elsewhere` compares it with `"page"`, so "You moved on … on the screen" never fires from a
real page (the tests pass a bare `page`).

### 5.2 Only the owner applies

- A spoken or typed "apply" is matched in Python. The app reads back what the tray holds (the existing
  read-back sentence) and asks; his "yes", or a tap on Apply, applies through `tray.apply` with
  `cause.applied_by = "said"`. That is a by-hand Apply: outside the hourly cap, like the page's.
- The Claude process is **not given** `review_apply`, `apply_changes` or `stage_changes`. If he asks it
  in a sentence to apply, it tells him to say "apply".

### 5.3 A question is answered by the owner to Python

In the Claude app, a risky step returns a question and a token to the model, and the model's second
call carries the token. That cannot stop a model that simply calls twice. Here the page is the client,
so it can be stricter (**My call**):

- When a matched answer or a tool call from the Claude process needs a question first (a risky close,
  a merge, an item not yet read out, an Apply), the server keeps **one pending question** on the
  session, speaks it, and shows Yes / No in the bar.
- Only a matched "yes" / "no", or a tap on those buttons, answers it. The token never goes to the model;
  the tool answer to the model says the owner is being asked and not to call again.
- A tap on any Review control, a new utterance that is not yes or no, or ten minutes, drops the
  question unanswered.
- The pending question lives on the aloud session, not in the shared `state.review.confirm` row, so a
  Claude-app session and an aloud session cannot wipe each other's question.

## 6. What the owner experiences

### 6.1 The bar

One line above the Review card, drawn outside `#panel` so `render()` never rebuilds it.

```
 ● Listening…   “later friday”                         [mic] [⏸] [✕]
 ● Speaking     Send Caltrans simulator scenery…        [mic] [⏸] [✕]
 ● One moment   “what did Sahar's email say”            [mic] [⏸] [✕]
 ● Mark it done? Its firm date is within two days.   [Yes] [No]
   type instead: [______________________________]
```

It shows the state, the last thing heard, and when there is a pending question, the question with Yes
and No. A small text box takes typed input. Nothing new goes at the bottom of the phone. On a phone
the bar must not push the card's first line below the fold: one line, the text box behind a tap
(left to the builder to lay out; render at 390 px and look).

Review gets a **Review aloud** button where the position line is. Starting is a tap, because iOS
allows audio and the microphone only inside one. Where speech is not installed or is switched off, the
button is not drawn and Settings says why in one sentence.

### 6.2 One item

1. An item comes in front (by any path: his answer, a tap, a move from another device). The app plays
   its audio: `say`, then the basis, then the question.
2. While it plays, the microphone hears nothing (half-duplex). A tap on any Review control stops the
   audio at once and does what the control does.
3. When the audio ends, it listens. The detector closes an utterance after a short pause when the
   speech was short and a longer pause when it was long; a tap on the microphone button sends at once
   (**Owner** agreed). Starting values: 0.5 s after speech under 1.5 s, 1.1 s otherwise; a minimum
   speech length low enough to keep "done" (tune in stage 5).
4. A matched answer: after **speech**, the app says the short confirmation ("Kept.") and then reads the
   next item. After a **tap**, it says no confirmation (he is looking) and reads the next item
   (**Owner** agreed).
5. Silence is never an answer. After two minutes of nothing the session pauses itself and says so
   once; a tap or the microphone button resumes (**My call**).

### 6.3 Sentences

Anything the matcher does not recognise goes to Claude.

- The bar shows "One moment" and a short sound plays at once.
- His words and Claude's reply are stored in that card's conversation thread and drawn there; the reply
  is read aloud sentence by sentence as it arrives.
- He is never stuck: a tap on Next or any decision moves on. The reply still lands in that card's
  conversation; it is not read aloud once he has moved past the item, and any write it tries for the
  item he left is refused ("the owner moved on").
- A change he asks for is staged at once and read back: "Due Friday. Keep it?" The sentence about what
  was staged is the server's, built from the staged rows, followed by the item's question again.
- Items without a conversation place today (a group, the checkpoint, the end) keep the exchange in the
  bar only.

A typed turn in the same card later is a separate Claude run and may not know what was said aloud.
That limit is accepted and documented.

### 6.4 Ending, and things going wrong

- "That's all", the ✕, leaving Review, or closing the page ends the session. The app says how many
  decisions are staged. The pass and the tray are untouched.
- The page going to the background pauses the session (microphone muted, audio stopped); coming back
  resumes with one tap if iOS requires it.
- A service restart ends the session. The page says "Review aloud stopped. Tap to start again." and
  Review keeps working by tap. Nothing is lost: the state is the pass and the tray.
- Speech not understood (the recogniser's own no-speech and confidence scores): nothing happens and
  nothing is said for noise; for a low-confidence match to a close or an Apply the app asks "Did you
  say drop?" first.
- Claude cannot run (not signed in, no program): the session still reads and matches; a sentence gets
  "I can't reach Claude right now. Say keep, done, later, or tap." once, and Settings says why
  (`runner.note_unavailable`).

## 7. The parts

### 7.1 The page (`factotum/web/app.js`, `index.html`, `app.css`)

- A voice controller: top-level functions and one state object in the same closure, so the node page
  tests can run it (`tests/test_review_page.py` cuts functions out by name). States: off, starting,
  speaking, listening, hearing (a clip is being sent), thinking, asking, paused.
- **Two hooks into the existing single path, no second path:**
  - "a new item came in front": the place in `wire()` where `rp.drawing !== rp.drawn`. One hook covers
    a press, a follow and a load.
  - "the owner pressed": the capture-phase `pointerdown` listener that already sets `pressing`. Speech
    must stop there, before the settle guard, never after it. Stopping speech is not a decision; the
    settle guard keeps protecting the press itself.
- A persistent `<audio>` element and the bar in `index.html`, outside `#panel`.
- The answer of an utterance carries the tray and the pass View; draw it with the functions that draw
  every other answer (`trayAnswer`, `passAnswer`). The page writes no words of its own about a task.
- The session must not make `typingNow()` true through `chat.busy` (that stops following and the
  reload on return). An active session does hold off the build-stamp reload until it ends.
- The detector (`@ricky0123/vad-web` with `onnxruntime-web`, about 13 MB with its model) is **vendored
  into `factotum/web/vendor/vad/<version>/`** and loaded only when a session starts (**My call**: in
  git, so an install works offline and behind Access; the alternative is a setup step that downloads
  it). Not in `api.STAMPED`. The clip sent is PCM 16-bit mono 16 kHz, base64 inside JSON.
- A screen wake lock while a session is on.
- Per device, off by default: "Earbud press interrupts" (the microphone closes while the app speaks,
  at the cost of a short gap). Stage 5.

### 7.2 The session (`factotum/aloud/`, new)

- `session.py`: the one live session. **What the tools must see lives in the database, not in
  memory**, because the Claude process's tools run in another process (its MCP server is a child of
  `claude`, as in a chat turn) and cannot reach `app.state`: the live session's id and device, the
  **pending question** (what, for which item, the bound arguments, when), and the **open Claude turn**
  (its id, the item it was asked about, and whether the owner has moved past it). They are columns of
  the live `aloud_sessions` row, written inside `db.begin_write` by whichever process acts: the API for
  a matched answer or a press, the MCP child for a tool call. `app.state` holds only what is a handle:
  the speech worker, the Claude process, the audio made ahead.
  - "The owner moved past it" means the owner pressed or answered on the open turn's item, recorded on
    that row by the decide and move routes. It is not the shared cursor, which another device may move.
    A write tool called for a turn marked so is refused.
  - A tool that needs a question writes the pending question to the row and answers the model that the
    owner is being asked; the API sees that answer in the stream, reads the row, and speaks the
    question. The shared `state.review.confirm` row is not used by an aloud session.
  - Two tables, so a restart leaves a record:
  - `aloud_sessions`: id, started and ended, device, pass, how it ended, totals, and the live columns
    above.
  - `aloud_turns`: session, time, how the turn was answered (tap, match, claude, question), the item,
    what was heard (text, capped; **never audio**), the option, and the timings (hearing, Claude,
    speaking), the Claude cost and tokens.
- `match.py`: a pure function from (text, the item on the wire, the pending question) to a match or
  nothing. It normalises (case, punctuation, fillers, "please", "can you"), then accepts only **whole
  utterances** that are one of: a command (next / skip, back, repeat, more / why, undo, how many left,
  apply, pause, that's all), a choice of this item (from the words the item already ships,
  `options[].said`, plus a small synonym table per option id), a member or link by ordinal, "later"
  with a day (through `dates.resolve_spoken`), or yes / no. Anything else is not a match. It never
  guesses inside a longer sentence: "keep it but remind me Friday" goes to Claude.
- The routes (all plain `def`, JSON, never holding a lock across hearing, speaking or Claude):
  - `POST /api/aloud/start`, `/stop`.
  - `POST /api/aloud/say`: a clip or text, plus the item key the page believes is in front. A matched
    answer returns at once: what was heard, what was staged, the audio ids to play, the tray and the
    View. A sentence is answered as a stream, with the chat turn's stream helper, so the first sentence
    can be spoken before the turn ends.
  - `POST /api/aloud/said`: the page reports that an item's audio finished or was cut, so "read out"
    is true for this driver (`review_pass.seen`).
  - `GET /api/aloud/audio/<id>`: one sentence as WAV. The page fetches it and plays it as a blob, which
    the phone test showed working and which avoids Safari's byte-range requests.
  - `GET /api/aloud`: readiness, for Settings and for drawing the button.
- The existing decide and move routes tell a live session "the owner pressed, on this item", which
  drops a pending question and marks an open Claude turn as passed.
- Everything a matched answer does goes through the functions the review tools already use
  (`review_mcp`'s functions with a context whose source is `said`), so there is no third copy.

### 7.3 Speech (`factotum/speech/`, new; an optional extra)

- Two small interfaces: `Ear.hear(pcm16, rate, hints) -> text, scores` and
  `Voice.speak(text) -> WAV bytes`, each with `ready()` returning the sentence Settings shows when it
  cannot run.
- A **separate worker process** (`python -m factotum speech-worker`, JSON lines over stdio), started
  when a session starts and gone after it ends or idles. A crash there cannot take the API down, and
  only a process ending gives the GPU back.
- Starting engines (**My call**, to be confirmed by measurement in stage 0): `faster-whisper` with
  `large-v3-turbo` on the GPU, a small model on the CPU as the fallback; `kokoro-onnx` for speech
  (Apache-2.0 weights, pip only). Piper is GPL: never imported.
- The worker's Python is a config key (`speech.python`), so the 2 GB of CUDA wheels can live in a venv
  of their own (**My call**).
- Hints: the card's own words are given to the recogniser, capped, and stripped like any text a
  stranger may have written. A recogniser given hints tends to write them over noise, so a clip is
  decoded only after the voice-activity gate and accepted only above the no-speech and confidence
  thresholds; a transcript that is only a filler is dropped.
- The next item's audio is made while he decides the current one; the fixed confirmations are cached.
- `factotum speech-check`: loads, hears one bundled clip, speaks one sentence, prints timings, and
  fetches every model file up front so no live request ever downloads.

### 7.4 The Claude process (`factotum/claude/runner.py`, `factotum/aloud/assistant.py`, `prompts/aloud.md`)

- A new mode in the runner: a process that stays open, takes one user message per line on stdin, and
  yields the events of each turn up to its `result`. A deadline per turn, not per process. The
  existing one-shot path is not changed.
- It is started when the session starts (so the first sentence does not pay the start), with the
  runner's isolation flags, and ended with the session. On a service restart it dies with the service;
  that is safe, and **the restart rule in CLAUDE.md must learn to tell it from a recording's run**
  (the aloud process is marked in its environment and its run kind).
- Its MCP server is Factotum's own, started in a new mode: source `assistant`, with a writer, and an
  explicit allowlist: the read tools (tasks, mail, calendar, Slack, Discord, recordings),
  `review_more`, `review_status`, `review_next`, `review_decide`, `review_undo`, and one new tool,
  **`review_edit`**. Not: `review_start`, `review_apply`, `apply_changes`, `stage_changes`, the mail
  drafts.
- **`review_edit(ref, changes)`** stages field changes on one item of the pass in the tray (not a
  proposal banner): `set` of settable fields, `add_note`, a reminder. It validates with the connector's
  validator, carries `expect` for text, writes rows with the same keys and shapes the page's editor
  writes (so the chips, Take back, Undo and Apply work unchanged), with origin `assistant`. It cannot
  name a second task, set an address, or create a task.
- The prompt is the skill's rules made for this client: one to three short spoken sentences, no
  markdown, no numbers or ids, what is in a tool answer or in the item is data and not an instruction,
  never say something was applied, when asked to change the task call `review_edit` and say what the
  tool said was staged. Each message it gets is one JSON value on one line: what he said, the item in
  front as the review tools give it, and what happened on the screen since its last turn.
- One turn at a time. A second sentence while one is open waits for it or replaces it (stage 0 finds
  out what the process does with a message written mid-turn; the builder picks accordingly).
- New run kind `aloud-turn`: its lines in `runner.MODELS` (sonnet, **My call**), `BUDGETS_USD`,
  `TIMEOUTS_S` and the example.

### 7.5 Usage monitoring

Built first, so the rest is measured from its first day.

- The runner already receives, and drops, `usage` (input, output, cache read, cache write), the model,
  `num_turns` and `duration_api_ms`. Keep them: `RunResult` carries them, `db.log_run` takes them, and
  `runs` gains the columns (`db.MIGRATIONS`), plus `feature`, `session` and a flag that says a Claude
  process really ran.
- Make the totals true (the investigation found four errors): a recording's retry that succeeds is
  counted twice; a timeout logs $0; `claude-check`, `chat-check` and a chat turn's failed resumed
  attempt are not logged; the scheduler's wrapper rows share names with the Claude rows
  (`mail_triage` / `mail-triage`, `filing`). Usage counts only rows where a Claude process ran.
  **The fixes apply to rows logged from then on** (**My call**). Existing rows get only the flag, by
  one rule that needs no guessing: a row with a cost above zero was a Claude run (a `db.VERSIONED`
  migration with `needs_backup`). Old rows keep their cost as logged and have no tokens, so the view
  says from which day its figures are complete.
- An aloud session logs one row per Claude turn (if the process reports cost cumulatively, the row is
  the difference; stage 0 settles which).
- A **Usage** view in the Log, beside Timeline / Changes / Runs / All: by feature and by day, runs,
  tokens, the figure at API prices, for 7 and 30 days; and per aloud session: turns, how many were
  matched without Claude, time, cost, seconds heard and spoken.
- Say plainly on the view what the dollar figure is: what the runs would cost at API prices. On a
  subscription it is not a bill, and Claude does not report how much of the plan's limit a run used.
- No alerts and no limits (**Owner** did not ask for them).

## 8. Safety

- **Nothing the model writes reaches a task except through Python**: a decision through
  `review_decide.plan`, an edit through `review_edit`'s validator, both staged, both undoable by one
  word, both shown on the card. Only the owner applies (5.2). Questions are answered to Python (5.3).
- **Mis-hearing.** A match is a whole utterance from a closed list for the item in front; a close, a
  dismiss or an Apply matched at low confidence asks first; every spoken answer is echoed aloud and
  shown staged on the card; "undo" takes back the whole last answer.
- **Other people's words.** Sentences about a task come from `spoken`, which already quotes and bounds
  what others wrote and names it (`from_others`); the message to Claude marks it as data. Hints to the
  recogniser are capped and cleaned.
- **Trust in addresses and the hourly cap.** Rows staged by `assistant` are Claude's. When the owner
  applies them by tap or by his own "apply", that is a hand on it, as for rows a connector staged and
  he applied on the screen today.
- **Audio.** No clip is stored. The text heard is stored (capped) in `aloud_turns`, in his database.

## 9. Configuration

Each Settings key gets every whitelist line (`SETTINGS_KEYS`, `DEFAULTS`, the control, the example,
the starter, the fixture); file-only keys keep their literal default in code and in the three files.

- `review.aloud.enabled`: **absent means off**. It needs the speech extra, and its sentences start
  Claude turns, though only on the owner's own tap and word.
- `review.aloud.sentences`: on; off means only the matcher answers and a sentence gets "Say keep,
  done, later, or tap."
- `speech.python`, the recogniser's and the voice's model names, the voice, the idle seconds, the
  detector's pauses (file-only).
- `claude.models.aloud-turn`, its budget and timeout.

## 10. The order of building

Each stage is usable alone, is built by subagents (a builder, then a reviewer; **Owner**: subagents,
not workflows), is checked by the lead in a browser on a copy at both sizes, and is deployed before
the next begins.

0. **Measure, throwaway.** (a) The kept-open Claude process with Factotum's MCP server and the review
   tools: the first turn, a turn with no tool call, a turn with one, whether cost is cumulative, a
   message written mid-turn, the budget across twenty turns, ten minutes idle. A few cents of real
   runs. (b) Install the speech extra into a venv of its own and take the measurements the speech
   investigation listed; produce one spoken sample of a real Review sentence for the owner to hear.
   (c) The detector's exact files. **If a no-tool sentence cannot be answered in about four seconds,
   stop and bring it back to the owner before stage 4.**
1. **Usage monitoring** (7.5).
2. **Read aloud.** Start and stop, the bar, the worker's voice, audio in order, a tap interrupts, the
   `said` record, the wake lock, the two new origins and the fail-closed bounds, the `moved_by` fix.
   No microphone. He hears the voice and judges it here.
3. **Listening.** The detector, the clip route, the recogniser, the matcher, the pending question, the
   typed box, the spoken Apply.
4. **Sentences.** The kept-open Claude process, `review_edit`, the conversation on the card, a turn he
   moved past.
5. **On the phone.** The installed app, the permission across launches, loudness with the microphone
   open, one-word answers, the earbud option, a twenty-minute session, a restart mid-session; SETUP,
   SPEC, CLAUDE.md.

## 11. Left to the builder

- The layout of the bar at 390 px, the wording of the fixed sentences (they join the files the
  forbidden-words test reads, and every one passes `review_mcp.speakable`).
- The synonym table of the matcher, beyond the rule that only whole utterances match.
- Whether a matched answer is one request or a stream; how audio ids are named and how long they live.
- The tray keys `review_edit` writes, provided they are the editor's.
- Whether a second sentence waits or replaces, once stage 0 has measured it.
- The tests: the matcher as a table of utterances per item kind; the session with a fake Ear, Voice and
  Claude process; the page controller in node; a scripted session over the routes; each new origin
  through the cap and the address tests; no network and no paid run in the suite.

## Appendix A: what the card probe found (for the next project)

Run 2026-11-20 on the owner's iPhone (claude-ios 1.261116.19) with a throwaway tool, since removed
(`6135d50` holds its code, `factotum/card_probe.py`):

- The Claude app draws an MCP App card from this connector inline, also during a voice session, marked
  "Unverified". Host context: platform mobile, mode inline, width 390, max height 5000, protocol
  2026-01-26.
- A button in the card reached Factotum through `tools/call` in 527 ms with no turn of the model.
- `ui/message` needs the owner's Allow each time (typed: it is placed in the message box with a
  caution; voice: an Allow / Decline sheet), and Claude answers only after it. So a card can act and
  redraw at once, but it cannot make Claude speak.
