# Track 1: the asks and the conversation

Investigation, 2026-11-22, read-only, against the `review-aloud` worktree at `db5dfbc`. No paid run, no `claude`
command, no server started. Markers: **[V]** verified (read or ran), **[I]** inferred, **[U]** unknown.

Terms used once and then plainly:

- **Focus**: the one task that "it", "that one", "done" or "move it to Friday" refers to. Review aloud has it for free
  (the item in front); everywhere else it must be made.
- **Working list**: the last list the assistant read out, kept in order, so "the second one" and "and after that?" have
  an answer.
- **Fast path**: a whole utterance recognised by Python with no model (Review aloud's matcher). **Model path**: the
  sentence goes to the Claude process kept open for the session.

## 1. What I looked at

- The two designs: `docs/superpowers/specs/2026-11-20-review-aloud-design.md` (all), and
  `docs/superpowers/specs/2026-11-19-spoken-review-design.md` §6.10 (the spoken card), §8 (a sample session); the
  findings `docs/superpowers/research/2026-11-19-voice-review-findings.md` §5 (the conversation); research notes
  `kept-open.md`, `speech.md`, `one-word.md`.
- Code: `factotum/aloud/match.py`, `turns.py`, `assistant.py`, `prompts/aloud.md`, `factotum/spoken.py`,
  `factotum/dates.py`, `factotum/scoring.py`, `factotum/mcp_server.py` (`tasks_query`, `ASSISTANT_TOOLS`),
  `factotum/chat.py` (`PLACE_TEXT`), `factotum/by_hand.py`, `factotum/api.py` (`/api/tasks`), `factotum/web/app.js`
  (Today and Timeline groups, the Top rail, the aloud controller's idle timer).
- I ran `dates.resolve_spoken` on fourteen phrases (the factotum venv, `-I`, no database).
- Two general web sources on reading lists aloud (no personal detail in the query).

## 2. Findings, most important first

**F1. "Most important" has three different meanings in the code today, and none of them is "the answer".** [V]
(a) The owner's own **Top** list: tasks he pinned, in his order, up to `lifecycle.top_cap` (7)
(`app.js:228`, `api.py:583`). (b) The Python **score** and priority band (`scoring.py:13-121`: due date, firm, project
weight, mentions, owed, quick win, links). (c) The **Today summary**, a model's verdict kept in `state.summary`
(`summary.py:1-13`). The agent's `tasks_query` sorts Top first, then score (`mcp_server.py:338`), but it reads at most
the 400 newest rows before ranking (`mcp_server.py:326`) [V]; whether more than 400 tasks are open is [U]. The lead's
rule ("answers like most important come from Factotum's own ranking") needs one Python function that defines "most
important now", "top overdue" and "fits in N minutes", and both the fast path and the model must read it.

**F2. Today's and Timeline's time windows live only in the page's JavaScript, and they disagree.** [V] Today's
"Overdue" is firm dates only (`app.js:2218`); Timeline's "Overdue" includes soft ones (`app.js:2246`). Rows inside a
group come in due-date then id order from `/api/tasks` (`api.py:558`), not by score, and `arrangeToday` moves a task
that frees a firm-dated one into that task's group (`app.js:1657-1671`). "Read me the top overdue item" therefore has
at least two honest answers, and a voice that answers from Python while the screen draws from JavaScript would
disagree with what he glances at, which is the Review aloud design's own anti-goal ("the voice and the screen disagree",
design §2). `/api/tasks` also uses `date.today()` (`api.py:548`) where Review uses the owner's zone
(`review_queue.today`) [V]; on this machine they coincide [I].

**F3. The focus is the central safety problem, and Review's guard can be generalised rather than reinvented.** [V/I]
Review aloud is safe because writes are bound to the item in front: `FRONT_BOUND` (`mcp_server.py:1565`),
`session.assistant_guard`, presses counted on the session row. Outside Review the focus must be (1) set only by the
server, when it reads a task aloud or the owner picks one from the working list; (2) said and shown when it changes
("Send scenery screenshots. Due Friday, firm."); (3) the only task a change may land on. A model may ask for a focus
(it found a task by search) but the server announces it before any change lands. [I]

**F4. The common asks are a small closed set that Python can answer fast, free and consistently.** [I] Most of his
seven examples are "a named view, ranked, read out": most important now, top overdue, by project, fits in N minutes,
due within a window. The kept-open process answers a no-tool turn in a median 543 ms and a one-tool turn in 1.7-1.8 s
(`kept-open.md`, "In one line each") [V], so the model path is fast enough, but a model choosing what to say from a
40-row tool answer is exactly "the model's impression". Python should pick the rows; the model, when it is involved,
adds at most a sentence.

**F5. Words for the ear exist only for Review items.** [V] `spoken.entry` takes a Review View entry
(`spoken.py:870`); its building blocks are pure and reusable: `short` (a name in at most eight words,
`spoken.py:298`), `flat` (others' text, `spoken.py:289`), `dates.say_day` / `say_whose`, `review_mcp.speakable`. A
spoken task line (outside Review) and a spoken list (count, three items, "and four more") are new.

**F6. Spoken dates cover single days, not ranges or British corrections.** [V, ran on 2026-11-22, a Sunday]
`resolve_spoken`: "next week" → Monday 23 November (a day, not a week); "this week", "end of the month",
"end of next week", "Friday week", "tomorrow morning", "first thing tomorrow", "two weeks" → nothing; "in 2 weeks",
"next friday", "the 30th", "monday" → a day. "What do I need done in the next week" needs ranges; "I meant Friday
week" needs that form.

**F7. The matcher is built around one Review item.** [V] `match.match` takes the item's `options` and a state
(`match.py:297`); its command table (`match.py:27-45`) has next / back as pass moves and no ordinals, "that one" or
list words. The whole-utterance rule and the noise tables (`BACKCHANNEL`, `COURTESY`, `MIN_WORDS` 2) carry over.

**F8. "I've got 10 minutes" has nothing to stand on yet.** [V] Effort is XS / S / M / L
(`config/factotum.example.yaml:60`) with no minutes. How many open tasks carry an effort is [U] (I did not read the live
database). A config mapping of size to minutes and a rule for tasks with none are needed.

**F9. Names by ear will be misheard, by design.** [V] The ear gets no hint words (CLAUDE.md, "The ear gets no hint
words"; `speech.md` §4), so a project like "DiCE Lab" or a person's name may come back spelt otherwise. Resolution must
be fuzzy against the configured projects, task names and people (Search already has close spellings,
`search.py` `closeness`) and must say back what it understood.

**F10. Two conversations exist and do not know each other.** [V] The Today box runs a fresh chat turn per message
(`chat.py:64`, origin `today`; 11.6 s median per design §3); Review aloud keeps one process. The aloud prompt also
says outright "You cannot … search the web" (`prompts/aloud.md`) and the assistant is given no mail-draft tool
(`mcp_server.py:1561-1564`). One assistant needs one conversation record per session that the fast path and the model
both write (`aloud_turns` is that record today, per session) [I].

**F11. Lists by ear: say the count, read about three, let him choose by number or by name.** Amazon's list pattern:
a preamble that may give the count, up to five short distinct items, long items one at a time, paginate with "next",
"more", "go back", "repeat", select by ordinal and by partial name
(https://developer.amazon.com/en-US/alexa/alexa-haus/patterns-and-components/patterns-lists) [V, fetched]. Google's
designers argue for three spoken items with a screen for the rest (https://design.google/library/rule-of-three) [I,
search summary only]. Task names here run 4-5 s each (findings §5.1) [V], so three is the right number.

## 3. The catalogue and what each kind needs

Settings: **G** on the go (no screen), **C** counter (glances), **D** desk (looking). The full list of 62 utterances is
Appendix A. Kinds:

| Kind | Must be able to | Spoken answer | On screen |
|---|---|---|---|
| A. Pick one ("most important", "10 minutes", "for the DiCE Lab", "what next") | rank in Python, filter, set focus | one task: short name, the deciding fact, one reason in ≤ 8 words; ~6-10 s; no number | the task card, highlighted as focus, the reason as a chip; "2 more" link |
| B. A window ("due next week", "overdue", "today") | resolve a range, list, rank | count first, three items by short name and day, "and N more" | the whole list numbered 1..N, the read ones marked |
| C. A filter (person, waiting on, source, project) | resolve names fuzzily, filter | as B, with what was understood said first ("For the DiCE Lab: four.") | as B, with the filter as a chip he can tap off |
| D. One task in detail ("read me…", "what did her mail say") | read text, evidence, mail through tools | ≤ 3 sentences; others' words quoted and flattened | the card's details, the mail quote |
| E. Reference and navigation ("the second one", "that one", "and after that?", "no, the other one") | keep the working list and focus; ordinals; previous list | the new focus named ("The second: …") | focus moves visibly in the list |
| F. Change the focus task ("done", "move it to Friday week", "note the venue changed") | stage through the tray, read back by the server | "Due Friday the fourth. Staged." | staged chip on the card; tray count |
| G. Walk a list ("let's clean up my tasks") | a cursor over a chosen list, one task at a time | Review-style: say, question, short answer | Review-style card plus position "3 of 14" |
| H. Capture ("add a task to…", "remind me to…") | parse, create or stage, file | read back name, project, day | the new task or card |
| I. Session ("what's staged", "undo", "apply", "stop", "pause", "what can I say") | tray, undo, Python commands | fixed sentences | bar state |
| J. Outside information ("look up…", "what did I say in Claude about…") | a separate read-only fetcher, data back | "One moment" then ≤ 3 sentences with the source named | the findings with their sources |
| K. Hand-off ("write a prompt for Claude Code…", "send it to the desk machine") | draft, revise by voice, choose machine, confirm | a two-sentence summary, never the whole prompt; the machine named; "Send it?" | the full prompt, Copy, machine picker, Send |
| L. Cannot do ("send that mail", "book a table") | fixed refusal | one sentence saying what it can do instead | same |
| M. Noise (TV, "uh huh", talking to someone else) | ignore | nothing | the heard text faded, nothing else |

## 4. Conversation mechanics

**Memory within a session.** On the session row (as Review aloud keeps its open turn and question, CLAUDE.md "The open
Claude turn lives on the session row"): the working list (task ids in order, which were read, the query that made it,
so "what about next week" re-runs it with one part changed); the focus; the previous list (for "no, the other list");
the pending question with its kind; the last changes staged (for "undo"). Task ids, never names, so a rename mid-session
cannot move "the second one". [I]

**Ask or act.** Act without asking when the target is the focus and the change stages (it is undoable and read back),
as Review aloud does ("Do not ask before making a change he asked for", `prompts/aloud.md`). Ask first when: the target
is ambiguous (two tasks match "the recorder task"); the focus was set by the model and not yet read; a close was heard
loosely or at low confidence (`turns._sure_yes`, `LOW_LOGPROB`); anything leaves the machine (send a hand-off). A
clarifying question offers at most two named choices.

**Ending a multi-step exchange.** An exchange ends when the focus's question is answered, he says "that's all", or he
asks something new. Never re-ask a finished thing. At a session's end the server says what is staged (as today).

**Silence.** Silence is never an answer (design §6.2). Review pauses after two minutes (`ALOUD_IDLE_MS`, `app.js:76`)
[V]. On the counter that is right; on the go a shorter re-prompt would interrupt traffic noise. A choice for the owner.

**Stopping and redirecting mid-answer.** Today it is half-duplex: the detector never runs while a clip plays
(CLAUDE.md "Half-duplex"), a tap stops the voice, earbud mode adds media keys. Short answers (three items, three
sentences) keep that bearable. A new ask after an answer drops the old list only when it makes a new one.

**One conversation for both paths.** Python answers first; what it did is in the next model message (as `since` does
today, `assistant.py:300-302`), and the model's staged changes are read back by the server. The model gets the working
list and focus as data in its message, never as instructions.

**Which Review rules carry over.** Carry: short names, days in words, no numbers or addresses unless asked; others'
text flattened, quoted and marked as data; at most three model sentences through `clean_sentence`; the server says what
was staged; whole-utterance matching; a plain, clear yes for anything risky; the question the screen shows is the one
answered (`showing`); undo takes back the whole answer; only the owner applies; a tap stops the voice; no confirmation
after a tap. Do not carry: an item's fixed question after every read (outside Review it would nag); Review's per-item
options as the vocabulary; `say`'s 45-word cap (a three-item list needs ~40-60 words); "next" as a pass move (it means
"next in the list"); "read out" kept per pass driver (needs to become "read in this session").

## 5. Features this track says are required

| name | what it is | asks / situations | status | size | risk |
|---|---|---|---|---|---|
| Assistant session on every task tab | start, bar and voice usable from Today, Timeline, Projects, Search, a task page | all | exists but tied to Review | L | iOS needs a tap to start; on the go the tap must be one |
| Working list and focus on the server | the last list read, its order, the focus, the previous list | E, F, A, B | new | M | a stale list after an Apply or another device's change |
| Focus guard for changes | every change lands only on the announced focus (generalised `FRONT_BOUND`) | F, G | exists but tied to Review | M | a change on the wrong task if the model sets focus silently |
| Named views ranked in Python | most important now, top overdue, window, project, person, waiting, fits in N minutes, ready now | A, B, C | partly exists (score, Top, `tasks_query`) | M | three meanings of "important" (F1) |
| One definition of time windows | Today / Timeline groups computed once, in Python, read by page and voice | B | exists only in page JS | M | moving JS rules can change what Today shows |
| Spoken task line and spoken list | short name + deciding fact; count, three items, "and N more" | A-D, G | exists for Review entries only | M | long names; forbidden words in his own names |
| Visual transcript and list | what is being said, the numbered list, the focus highlighted, at 390 px and desktop | all, C and D settings | exists as the Review bar | M | crowding the phone's first screen |
| Ranges and corrections in spoken dates | "next week", "this week", "Friday week", "end of the month", "tomorrow morning" | B, F | partial (`resolve_spoken`) | S | British forms vs US reading |
| Fast-path grammar outside Review | ordinals, "that one", "and after that", "more", fixed view asks, commands | E, I, A, B | exists but tied to Review | M | a stranger's text becoming a command |
| Name and project resolution by ear | fuzzy match to projects, tasks, people, then said back | A, C, E | partial (Search close spellings) | M | misheard proper nouns land on the wrong project |
| Shared conversation record | one per session, fast path and model both write, model told what Python did | all | exists for Review (`aloud_turns`) | S | none new |
| Changes by voice on the focus | due, done, drop, later, note, reminder, waiting on, pin, firm | F | exists for Review (`review_edit`, decisions) | M | a close heard loosely |
| Walk-through over any list | a cursor over a chosen list with short answers | G | Review pass exists for the review queue only | M/L | a second copy of the pass |
| Voice capture | "add a task to…", "remind me to…" | H | typed add line and reminders exist | S/M | a misheard name created at once |
| Session asks | what's staged, undo, apply, stop, pause, what can I say | I | exists | S | low |
| Clarifying-question kinds | "which one?" (two named choices) beside yes/no and day | E, F, H | yes/no and day exist | S | loops of questions |
| Can't-do replies | one fixed sentence per thing it cannot do, saying what it can | L | partial (prompt line) | S | low |
| Noise rules for a kitchen | other voices, TV, back-channel | M | exists (gate, `BACKCHANNEL`, `MIN_WORDS`) | S | another person's sentence taken as his |
| Lookup asks (interface only) | "one moment", the answer with its source, data marked | J | new (other tracks) | L | injection; latency |
| Hand-off asks (interface only) | draft, revise by voice, choose machine, copy or confirm send | K | new (other tracks) | L | reading a long prompt aloud; sending unconfirmed |
| Usage by kind of ask | fast path vs model, per ask kind | all | Usage per session exists | S | low |

## 6. Options

1. **Who answers ranked asks.** (a) Python view, server speaks it, no model. (b) The model calls a Python view tool and
   reads its result. (c) The model picks from `tasks_query`. (a) is instant, free and matches the screen; (b) covers
   free phrasing; (c) is the model's impression. **Pick (a) for the closed set, (b) for the rest; never (c).**
2. **How focus is set.** (a) Only by the server reading a task. (b) Also by a model tool `focus(task)` that the server
   announces before anything lands. (c) Any write names its task. **Pick (b)**: (a) cannot serve "the recorder task"
   found by search; (c) is the wrong-task risk.
3. **Walk-through.** (a) Generalise the Review pass to any list. (b) A light cursor on the session row with Review's
   short answers. (a) reuses the guards but the pass is built from the review queue; (b) is simpler. **Lean (b)** [I].
4. **Capture.** (a) Exists at once, like the typed add line (`by_hand.add`, "Make a task now", `by_hand.py:113`), with
   read-back and undo. (b) A card to accept. **Pick (a) for his own dictated words, (b) when the model composed it.**
5. **Interrupting.** Keep half-duplex with tap and media keys, versus talking over the voice. Talking over was ruled
   out for Review (design §2). **Keep it; keep answers short.**

## 7. Open questions only the owner can answer

1. "Most important": his Top list first, then the score? The score only? Should the Today summary count?
2. "Overdue": firm dates only, as Today shows, or soft ones too, as Timeline shows?
3. Minutes for XS, S, M, L, and whether a task with no size can be offered for "I've got 10 minutes".
4. A task added by voice: made at once (undoable) or a card to accept?
5. May he change a task found by name without hearing it read first, or must it be read first?
6. Should Review aloud become one mode of the assistant, in the same session?
7. Silence: two minutes to pause everywhere, or shorter on the go?
8. Hand-off: is a two-sentence summary aloud enough before "send it", or must he hear the whole prompt?
9. Should a session remember yesterday's lists and focus, or start clean?

## 8. What I could not verify

- His real utterances and accent on his phone (the catalogue is constructed); how the ear handles project and people
  names.
- How many open tasks exist (the 400-row read in `tasks_query`) and how many carry an effort.
- Latency of a tool-heavy ask on the phone path; anything about web lookups, Claude Context or machines (other tracks).
- Google's three-item guidance was read from a search summary, not fetched.

## Appendix A. The catalogue (62)

| # | Utterance | Set | Kind |
|---|---|---|---|
| 1 | What's the most important thing I could be working on right now? | G C D | A |
| 2 | Read me the top overdue item. | G C | A/D |
| 3 | What should I be working on for the DiCE Lab? | G D | A/C |
| 4 | I've got ten minutes, find me the most important task I could finish now. | G C | A |
| 5 | What do I need to have done in the next week? | G C D | B |
| 6 | What's due today? | G C | B |
| 7 | Anything overdue? | G | B |
| 8 | What's on for tomorrow? | C | B |
| 9 | What about next week? | G C | B (follow-up) |
| 10 | And after that? | G C | E |
| 11 | What's next? | G C | A/E |
| 12 | Read them again. | G | I |
| 13 | Tell me the second one. | G C | E |
| 14 | That one: what's it about? | C | D/E |
| 15 | The recorder task, what's left on it? | G | C/D |
| 16 | No, the other one. | G C | E (correction) |
| 17 | Which one was that? | G | E |
| 18 | What's its number? | D | D |
| 19 | What am I waiting on from Sam? | G D | C |
| 20 | Who's waiting on me? | G | C |
| 21 | What did her mail say? | G C | D |
| 22 | Is there anything from the meeting yesterday? | G | C |
| 23 | What's pinned? | C D | C |
| 24 | How many open tasks do I have? | D | C |
| 25 | Which of these is quickest? | C | A |
| 26 | Mark it done. | G C D | F |
| 27 | Done. | G C | F |
| 28 | Move it to Friday. | G C | F |
| 29 | I meant Friday week. | G | F (correction) |
| 30 | Make it firm. | C | F |
| 31 | Push it to after the conference. | G | F (unclear day) |
| 32 | Note that the venue changed. | G C | F |
| 33 | Actually, keep it. | G | F (change of mind) |
| 34 | Drop the second one. | C | E/F |
| 35 | Pin that to the top. | D | F |
| 36 | It's waiting on Sam now. | G | F |
| 37 | Remind me tomorrow at nine. | G C | F |
| 38 | Let's step through my tasks and clean them up. | C D | G |
| 39 | Go through the DiCE Lab ones. | D | G |
| 40 | Skip. / Keep. / Later Friday. | C | G |
| 41 | Add a task to call the dentist by Thursday. | G C | H |
| 42 | Remind me to take the bins out at seven. | C | H |
| 43 | New task under the grant: draft the budget table. | D | H |
| 44 | Put that under the DiCE Lab. | G | H/F |
| 45 | What have I staged? | G C | I |
| 46 | Undo that. | G C | I |
| 47 | Apply. | C D | I |
| 48 | Pause. / Hang on. | C | I |
| 49 | That's all, thanks. | G C D | I |
| 50 | What can I say? | G | I |
| 51 | Look up when the conference registration closes. | G D | J |
| 52 | What did I work out in Claude about the simulator last week? | D | J |
| 53 | Find the paper I mentioned on Tuesday. | D | J |
| 54 | Write a prompt for Claude Code to fix the export bug. | D | K |
| 55 | Add that it should run the tests first. | D | K (revise) |
| 56 | Send it to the desk machine. / Run it anywhere. | D C | K |
| 57 | Just let me copy it. | D | K |
| 58 | Reply to her and say yes. | G | L (mail drafting is later) |
| 59 | What's the weather tomorrow? | C | L or J |
| 60 | Uh huh. / Mm. / Thanks. | C | M |
| 61 | (to someone in the room) Can you pass the salt? | C | M |
| 62 | (TV in the background) "…and now the news…" | C | M |
