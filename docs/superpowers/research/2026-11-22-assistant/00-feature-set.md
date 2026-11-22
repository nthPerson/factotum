# The assistant: the set of features it needs

Synthesis of seven investigation tracks, 2026-11-22. For the owner, and for whoever writes the spec.
It says **what** the features are, not yet how to build them.

**How to read the evidence.** Every claim rests on one of the seven reports in this folder, named T1 to T7, and
through it on the code line, document or web page that report cites. A critic's reading of this document's first
version is kept beside them in `08-critique.md`.

| Key | Report |
|---|---|
| T1 | `01-asks-and-conversation.md` |
| T2 | `02-what-exists.md` |
| T3 | `03-focus-and-safe-change.md` |
| T4 | `04-outside-information.md` |
| T5 | `05-claude-code-handoff.md` |
| T6 | `06-away-from-the-screen.md` |
| T7 | `07-craft-and-prior-art.md` |

All seven were read in full. The code behind them was not re-read, except for spot checks at commit `db5dfbc`, which
all held: the 400-row read in `tasks_query` (`mcp_server.py:326`), `ASSISTANT_TOOLS` and `FRONT_BOUND`
(`mcp_server.py:1561-1565`), `front_of` (`aloud/session.py:244-259`), the page ending a session off Review
(`web/app.js:1897`, `4103`), `kept_init_ok` (`claude/runner.py:336-349`), `/api/tray/ops` counting no press
(`api.py:868-882`), the two meanings of "Overdue" in the page (`web/app.js:2218`, `2246`), `stage_changes` and
`apply_changes` served to the connector (`mcp_server.py:234-238`, `1170-1173`, `1198-1201`), the tools refused to the
session's Claude process (`runner.py:312`, pinned by `tests/test_runner_kept.py:115`), the two tests that end that
process when a built-in tool is listed (`tests/test_runner_kept.py:206`, `217`), and the two flags that switch skills
off on every run (`runner.py:142`, `331-332`). Anything marked **proposal** is this document's own and no report
supports it directly.

**Rules from the conversation that began this work.** The document cites them by number. They are of two kinds, and
the difference matters in §7. R1, R2, R3, R6, R9 and R10 are the owner's own words. R4, R5, R7 and R8 were proposed by
the lead in that conversation as a working shape; the owner did not object to them, and he has not been asked to
confirm their exact reach. Where a decision in §7 turns on how far one of those four reaches, it says so.

- **R1.** Everything must work by ear alone.
- **R2.** A list in Settings of the sources, skills and plugins he allows, "for tuning the assistant to what I find I
  want it to be capable of".
- **R3.** A drafted prompt is shown in the app; he copies it, or confirms sending it. It is never sent unconfirmed.
- **R4.** Whatever reads the open web holds no tool that changes anything, and the assistant he talks to never sees
  raw web pages.
- **R5.** Anything that leaves his machine needs his confirmation. (The lead's proposal; its examples were a sent mail,
  a push and a post. Whether a search question counts was not discussed: §7 decision 3.)
- **R6.** Some prompts must run on a specific machine; others can run anywhere.
- **R7.** An answer such as "most important" comes from Factotum's own ranking in Python, not from a model's impression.
- **R8.** A thing the assistant makes lands as a card he accepts, edits or discards. Anything he does to a task can be
  undone.
- **R9.** Drafting mail by voice is not in the first build.
- **R10.** Tapping and speaking mix freely: he can do either at any moment.

**Words used throughout, each defined once.**

The app's own words, for a reader who does not use it:

- **Review**: the tab that offers, one at a time, the tasks that need a decision today. **Review queue**: that list.
  **Review's pass**: one walk through the queue, held on the server with a cursor, so two devices follow one place.
- **Review aloud**: the feature that exists today. The page reads each Review item in a voice and listens for a short
  answer. It works only on the Review tab.
- **Tray**: the place where changes wait until the owner applies them. **Staged**: waiting in the tray. **Apply**:
  writing everything staged, in one batch that can be undone.
- **Top list**: the tasks he pinned to the top himself, in his order (up to seven).
- **Firm date**: a due date that cannot slip. **Soft date**: a due date that is a wish. **Slipped**: a soft date that
  has passed.
- **Later**: a task set aside until a day he names. **Keep**: Review's answer "leave it as it is"; it stamps the task
  as reviewed.
- **Score**: the number from 0 to 100 that Python gives each task from its date, project, mentions and links.
- **Effort size**: XS, S, M or L on a task. It carries no minutes today.
- **The brief**: the morning summary Factotum mails him.
- **Log → Usage**: the view that shows what each Claude run cost and used.

The build's words:

- **Session**: one stretch of talking with the assistant, from the start tap to "that's all".
- **The ear**: the speech recogniser that runs on his own machine. **The voice**: the reading voice that runs there too.
  No audio goes to anyone.
- **Half-duplex**: the page does not listen while the voice is speaking. He stops the voice with a tap, not by talking.
- **Focus**: the one task that "it", "done" or "move it to Friday" acts on. The server holds it, says it and shows it.
- **Read out**: said by the voice, from the database, and reported by the page as heard to the end or cut short by
  him. **Read-back**: the server saying what it understood or staged.
- **Working list**: the last list the assistant read out, kept in order on the server, so "the second one" has an answer.
- **Walk**: a working list with a cursor that steps through it one task at a time, as Review does today.
  **Checkpoint**: a pause after a set number of tasks in a walk, where it asks whether to go on.
- **Item in front**: today's name, in the code, for the item at the cursor of Review's pass. The focus is its general
  form. **Ordinal**: a place word, such as "the second one".
- **View**: a named question about the task list that Python answers the same way every time ("top overdue").
- **Fast path**: Python understands a whole short utterance with no model. **Model path**: the sentence goes to Claude.
- **The session's Claude process**: the one `claude` program kept open for a session, which answers the model path.
  "The assistant he talks to" means this process. **Start check**: the test at its start that ends it if it lists any
  tool that is not Factotum's.
- **Tool**: a function a model may call. **Factotum's server**: the program that offers Factotum's tools to a model
  (an MCP server). **The connector**: that server reached over the internet by the Claude app. **The skill server**:
  the same server started by Claude Code on his machine. **Chat turn**: a typed message on the Chat tab.
- **Press**: a tap the server counts; a spoken turn that began before it and has not yet written is dropped.
- **Lookup**: a question whose answer is not in Factotum: on the web, or in Claude Context.
- **Claude Context**: his own server that holds his memories, his notes and the transcripts of his Claude sessions
  from every machine.
- **Headless run**: Claude started from a command with no window, as Factotum starts all its Claude runs.
- **Reader run**: a separate headless run that reads an outside source and holds no tool that changes anything.
- **Finding**: what a reader run hands back, as data in fixed fields.
- **The three legs**: his private data; text written by others; a way to send data out. A model that holds all three
  can be steered into leaking. **Gate**: a request a model makes to Python, which Python checks and which goes ahead
  only on the owner's say. A gate is not a tool: the model cannot carry it out itself.
- **Prompt injection**: text written by someone else that tries to steer a model that holds tools.
- **Hand-off**: a prompt the assistant drafts for a Claude Code session, which the owner copies or sends to a machine.
- **Machine**: a named place a hand-off can run. **May run on**: the property of a hand-off that says which machines
  fit it. **Wrapper command**: the one small program on a machine that Factotum's key is allowed to run.
- **`claude -p`**: Claude Code run once from a command, with no window, ending when the work ends. **`claude --bg`**:
  Claude Code started in the background as a session he can attach to later. **Mode**: how much a coding session may
  do without asking (plan only, edits, auto). **Worktree**: a separate working copy of a repository, so a coding
  session does not touch the copy in use.
- **Card**: a thing on the screen that waits for the owner to accept, edit or discard it. **Holding place**: where
  cards are stored.
- **Mark of what a draft had read**: a line on a hand-off card that names the outside text the session had read
  before it drafted.
- **Single-use token**: a value the server makes for one question and takes back once, so a confirmation can only
  confirm the exact thing that was asked.
- **Strip**: the small panel that shows the conversation. **Chip**: a small label on it that names a task or a fact.
- **Sources list** (he calls it the whitelist): the list in Settings of the sources, skills and plugins he allows (R2).
- **Isolation flags**: the two options Factotum passes to every Claude run so that none of his own Claude settings,
  hooks, skills or plugins load into it.
- **The page**: Factotum's web app. **Installed app**: that page added to the iPhone's Home Screen.
- **Field checklist**: the owner's list of tests of Review aloud on his phone (`/static/aloud-field.html`). Item 8 is
  earbud presses; 8b is telling the phone when it speaks and listens; 9 is a short lock and an app switch; 10 is
  twenty minutes on the counter; 10b is earbuds off, a call, Siri.

---

## 1. The assistant in one paragraph

It is Review aloud's ease, everywhere tasks are. From any task tab the owner taps once and talks. He asks what matters
most, what is overdue, what fits ten minutes, what one project needs, what is due this week. The answer comes from
Factotum's own ranking in Python however he phrases it: a short fixed phrase is answered by Python alone, and a longer
sentence goes to Claude, which may only ask Python for the same named list. Either way the server says the list, and
draws it numbered so a glance catches up. The task just named is "in focus": he can say "done", "move it to Friday" or
"note the venue changed", and the change lands on that task and no other, waits in the tray, and is read back. The
numbers he heard keep their meaning until he asks for a new list. He can step through any list and tidy it by talking.
He can ask for outside information: the question is said back and shown, he says yes, and a separate reader fetches it
and hands back findings with their source. He can ask for a prompt for Claude Code; it appears as a card he can copy,
or send to a machine with one confirming tap. Every run's cost shows in Log → Usage.

**What leaves his machine, and on whose say.**

- **Without a yes, today and in the first build:** the text of each turn that goes to Claude. That is his words as
  heard, and whatever task, mail, Slack, calendar or recording text the assistant reads to answer him (T2 F9). Review
  aloud's sentences and the Chat tab already work this way. Nothing else leaves without a yes.
- **Only after a yes, by voice or tap:** a lookup's question, to a search provider through Claude, or to his own
  Claude Context server.
- **Only after a tap on the page:** a hand-off prompt, to the machine the confirmation names.
- **Never, on the page:** the sound of his voice. The ear runs on his machine.

**What needs the screen in the first build.** R1 says everything must work by ear. These do not yet; §5.2 gives the
reason for each.

- Starting a session, and resuming it after a lock, a call or a pause: one tap.
- Stopping the voice in the middle of a sentence: a tap.
- Sending a hand-off: a tap, by R3 and rule N7.
- Reading a whole drafted prompt, editing its text by hand, and picking the machine, folder and mode.
- A finding's link, and its sources beyond the one that is said.
- Anything at all with the phone locked or in a pocket.

---

## 2. The feature catalogue

Status is one of **exists**, **tied to Review** (exists, but only works on the Review tab or the Review queue) or
**new**. Size is S, M or L. Files are the ones the reports name. New since the critique: L10, G4, H11, H12, H13.

### 2.1 The conversation

| # | Feature | What it is | Utterances it serves | Today, and the files that matter | Needs | Main risk | Size |
|---|---|---|---|---|---|---|---|
| C1 | Session on every task tab | A session that starts, listens and speaks from Today, Timeline, Projects, Search or a task page, with or without a Review pass. The bar, the microphone and the media keys follow it. | all of them | **Tied to Review.** The page ends the session when he leaves Review and draws the bar only there (`web/app.js:1897`, `4103`, `6557`, `3564`, `4218`); the server reads the front from the Review pass (`aloud/session.py:244-259`). A session can already start with no pass (`session.py:128-131`), but nothing on the page starts one (T2 F4, F6). | F1 | About 900 tests pin today's shape (T2 table); iOS needs a tap to start (T1 table). | L |
| C2 | Fast answers outside Review | Python recognises whole short utterances from a fixed table (§2.1.1): a view asked in a short form, "the second one", "that one", "more", "what's staged". No model, no cost, no Claude wait. It never takes a value out of the middle of a longer sentence. | "top overdue"; "what's due this week"; "the second one"; "undo" | **Tied to Review.** The matcher takes one Review item's options (`aloud/match.py:297`) and its command table has no ordinals, list words or views (`match.py:27-45`). The whole-utterance rule and the noise tables carry over (T1 F7). | L4, F1 | A stranger's text becoming a command; the whole-utterance rule prevents it and must stay (T1 table). A table that grows without limit; it is kept small and explicit. | M |
| C3 | The model path as a general assistant | Sentences the fast path does not take go to the session's Claude process, with a prompt about a general assistant rather than "a spoken Review". Python tells it the focus and the working list as data. For a ranked or listed ask it must call the view tool (L10); it does not answer from its own reading of the task list. | his asks as he phrased them; "which of these is quickest?"; "what did her mail say?"; "any question" | **Tied to Review.** `prompts/aloud.md` and `assistant.message` are written for Review (T2 table); the process answers in a median 543 ms with no tool and 1.7 to 1.8 s with one (T1 F4). | C1, F1, L6, L10 | The model answering from its own impression instead of Python's (T1 F4); cost of a general turn not measured (T2 §6). | S |
| C4 | One conversation record | One record per session that the fast path and the model both write, so the model knows what Python just did and the screen can show it. Python also keeps there which outside text the session has read (for H11). | "where were we"; "what did you just say" | **Tied to Review.** `aloud_turns` is that record for a Review session; an exchange with no item is stored in no conversation because `assistant._thread` needs an item key (`aloud/assistant.py:1319-1330`) (T1 F10, T2 F6). | C1 | Low. | S |
| C5 | Words by ear: dates, names, projects | Spoken ranges ("the next week", "this week", "end of the month") and corrections ("I meant Friday week"); and fuzzy matching of a heard project, person or task name to the real one, always said back. Both paths use the same readers. | "what do I need done in the next week"; "for the DiCE Lab"; "what am I waiting on from Sam" | **Exists in part.** `dates.resolve_spoken` reads single days only: "next week" is a Monday, "this week" is nothing (T1 F6, run). Search has close spellings (`search.py` `closeness`). The ear gets no hint words, so names will be misheard (T1 F9, T3 F4). | none | A misheard name lands on the wrong project; how the ear hears his names is not measured (T1 §8, T3 §10). | M |
| C6 | Questions, recovery and limits | A "which one?" question with at most two named choices; a short varied reprompt, then examples, then quiet; one fixed sentence for each thing it cannot do; and "what can you do". The first build answers "what can you do" from fixed text; once the Settings list of sources exists (G1) the answer adds what that list allows. | "the recorder task" (two match); "send that mail"; "what can I say?" | **Exists in part.** Yes/no and "which day?" questions exist; the not-understood reply is one fixed sentence; the prompt has a can't-do line (T1 table, T7 F8). | G1 only for the longer answer | Loops of questions; pestering (T1, T7). | S |
| C7 | Session asks and noise rules | "What's staged", "undo", "apply", "pause", "that's all", "say that again"; and ignoring a TV, a back-channel "mm" or someone else in the room. | "undo that"; "apply"; "uh huh" | **Exists**, in Review aloud (`match.BACKCHANNEL`, `COURTESY`, `MIN_WORDS`, the spoken Apply) (T1 table). | C1 | Another person's sentence taken as his (T1 table). | S |

#### 2.1.1 Which path answers: the fast path's fixed table

The fast path takes an utterance only when the whole of it is an entry in a fixed table, after the matcher's usual
cleaning (case, punctuation, a courtesy word in front). An entry is fixed words, or fixed words with one value that a
closed reader reads: a day or a window, a number of minutes, a place in the list, or a name from his own
configuration. It never takes a value out of the middle of a longer sentence. That rule is today's (CLAUDE.md, "The
matcher takes whole utterances only … a part of a sentence is not an answer") and it stays, because it is what keeps a
stranger's words from becoming a command. Everything else goes the model path.

Both paths run the same Python views. So the list, the words and the focus are the same on either path; only the wait
and the cost differ. The table for the first build is small on purpose. The entries below are examples; the spec fixes
the exact list, and his real use tunes it (§7 decision 26).

| Kind | Whole utterances (examples) | Value read by |
|---|---|---|
| A view | "what's most important", "what should I work on", "top overdue", "read me the top overdue item", "anything overdue", "what's due today", "what's pinned", "who am I waiting on" | none |
| A view with a window | "what's due this week", "what's due next week", "due in the next week", "what's due tomorrow" | the spoken-date reader's ranges (C5) |
| A view with minutes | "I've got ten minutes", "I have twenty minutes" | a number |
| A view with a project | "DiCE Lab tasks", "for the DiCE Lab" | a project name, or an alias he has listed, exact after cleaning |
| A reference | "the first one" to "the last one", "that one", "the next one", "more", "read them again", "step through them" | a place in the working list |
| A change on the focus | "done", "drop it", "move it to Friday", "later Friday", "make it firm", "pin it" | a day, where one is needed |
| A session ask | "what's staged", "undo", "apply", "pause", "that's all", "say that again", "where were we", "what can you do", "what's waiting" | none |
| A finding or card just said | "add that to the task", "add it to this one", "accept", "discard" | none |
| An answer to a question | "yes", "no", a day, "the first" or "the second" of two named choices | a day, where one is asked |

A close spelling of a project ("dice lab", "dyce lab") is not an exact entry. It goes the model path, where the view
tool matches it with Python's fuzzy matcher (C5) and the server says what it understood.

### 2.2 Focus and change

| # | Feature | What it is | Utterances it serves | Today, and the files that matter | Needs | Main risk | Size |
|---|---|---|---|---|---|---|---|
| F1 | Focus | One task is in focus per session, held on the server. The server reads it out from the database and highlights it before any change can touch it. | "read me the top overdue item" then "done"; "move it to Friday" | **New** as a concept; today only the Review pass's cursor can be in front (`session.py:244-259`, `review_pass.py:1013-1031`) (T2 F1, T3 F1). | C1 | The base of every guard: wrong here means a change on the wrong task (T3 table). | L |
| F2 | Focus guard | Every write by voice or by the model is checked at the moment of writing: is the session live, is this still the focus, was the focus read out to the device that is listening, did a tap land, is this the newest turn. | every change | **Tied to Review.** `session.guard` (`session.py:262-280`), `assistant_guard` (`:453-467`), `FRONT_BOUND` (`mcp_server.py:1565`), the front check (`mcp_server.py:1677-1688`) (T2 F3, T3 F1). | F1 | The model setting focus silently (T1 table). | M |
| F3 | Bringing a task into focus | Four ways. By a view, which puts its first task in focus. By its place in the list just read ("the second one"), resolved by Python against the stored order. By a tap or an opened task on the screen, if he agrees (§7 decision 6); the server then says the task by name, on the listening device too. By a spoken name or number, or by the model naming a task id the server gave it; either only proposes a task, which the server then reads back. In every case a spoken change waits until the task has been read out (W2). | "the second one"; "the dentist one"; a tap on a row | **New**; parts exist: ordinal templates (`spoken.py:98-103`), `search.run`, `by_hand.search`, task ids in `commands` (T2 table, T3 F3, F4). | F1, L4, C5 | Names and numbers by ear are the weakest reference; how the ear writes "four twelve" is unknown (T3 F4). A tap at the desk moving the focus for a phone on the counter; rule W10 makes it said (T3 §8). | M |
| F4 | Changes on the focus task | Done, drop, keep, later, due date, firm, reminder, note, waiting on, pin, by voice, staged in the tray and read back by the server. A short fixed form takes the fast path. A change with free words (a note's text, a person's name) goes the model path, through a tool bound to the focus, as `review_edit` is bound to the item in front today. | "mark it done"; "make it firm"; "note that the venue changed" | **Tied to Review** one layer up. The decision rule works on any open task (`review_decide.py:258-271`); `review_mcp.edit` refuses unless the pass's cursor is the task and stages a due date through `review_pass.decide` (`review_mcp.py:1571-1577`, `1642`, `1645`) (T2 F2). | F1, F2 | A close heard loosely (T1 table). | M |
| F5 | Confirmation by what a wrong guess costs | A table in Python, not in the prompt: reading and moving act at once; a staged change acts at once and is said back; a close asks first when heard loosely, and always when the task came into focus by a spoken name; a lookup's question leaves only on a yes, by voice or tap; a hand-off is sent only on a tap on the page. | "done" after "the dentist one"; "send it" | **Tied to Review** (`turns._risky`, `review_mcp._ask`, the single-use token) (T3 §4, T7 F2). | F1 | Asking too often makes it tiring (T3, T7). | M |
| F6 | Taps count everywhere | A tap that stages, applies, adds or opens another task, on any tab and any device, stops a spoken turn in flight. | desk use; a glance and a tap at the counter | **Tied to Review.** Only four Review routes count a press (`api.py:918`, `959`, `1031`, `1045`); `/api/tray/ops`, `/api/commands`, `/api/add` and `/api/batches/apply` count nothing, and the page listens only to Review's controls (`app.js:2962-2969`) (T2 F3, T3 F7). | C1 | One missed route lets a stale turn write (T2 table). | S to M |
| F7 | One change to several tasks | "Push all three to Monday": every name is read back, then one yes. | "push all three"; "drop the first two" | **New**; only T3 asks for it. | L4, F5 | The wrong set (T3 table). | M |

### 2.3 Lists and walks

| # | Feature | What it is | Utterances it serves | Today, and the files that matter | Needs | Main risk | Size |
|---|---|---|---|---|---|---|---|
| L1 | Views ranked in Python | One Python function per common question, each with a fixed name, a fixed meaning and a reason it can say: most important now, top overdue, due in a window, by project, by person, waiting on others, fits in N minutes, ready now, pinned, how many. | "what's the most important thing"; "anything overdue?"; "what's pinned?" | **Exists in pieces.** `scoring.py:13-121` through `relations.scored`; the brief's buckets (`brief.py:58-66`); `tasks_query` sorts Top then score but reads the 400 newest rows first, returns no reasons and does not leave out tasks set for Later (`mcp_server.py:326`, `338`) (T1 F1, T2 F7, T3 F5). | owner's definitions (§7 decision 8) | Three meanings of "important" today: the Top list, the score, the model-written Today summary (T1 F1). | M |
| L2 | One definition of time windows | "Overdue", "today", "this week" worked out once, in Python, and read by both the screen and the voice. | "what's due today?"; "what do I need done in the next week" | **Exists only in the page's JavaScript**, and Today and Timeline disagree: Today's Overdue is firm dates only (`app.js:2218`), Timeline's includes soft ones (`app.js:2246`); `/api/tasks` uses `date.today()` where Review uses the owner's zone (`api.py:548`) (T1 F2). | none | Moving the rules can change what Today shows (T1 table). | M |
| L3 | Effort in minutes | A config map from each effort size to minutes, and a rule for tasks with no size. | "I've got 10 minutes" | **New.** Sizes XS, S, M, L carry no time (`config/factotum.example.yaml:60`); their meaning in time lives only in a recording prompt (`prompts/sync-file.md:35`) (T2 F8, T3 F6). | none | How many open tasks carry a size is unknown (T1, T2, T3). | S |
| L4 | Working list on the server | The list just read, as task ids in the order read, with the view and the parameters that made it, which items were read out, and the list before it. The order never changes under him. A reference resolves against the stored order. A task closed or changed since is named as such and is never replaced by another. Only an explicit new ask runs the view again, and the new list is read out before a place in it means anything (W8). | "the second one"; "and after that?"; "what about next week?" | **New** (T1 §4, T3 F3). The reason it must be the server's: a model has invented task ids before, and a guard can only check what the server holds (T3 F3). Review's pass already works this way: it keeps keys and order and lets a task that has gone fall away (CLAUDE.md, "A pass holds keys and order"). | C1 | A stale list after an Apply or another device's change (T1 table). The answer is to say what changed, not to re-rank. | M |
| L5 | Spoken task line and spoken list | Server-built words for one plain task (short name, the deciding fact, one reason) and for a list: the count, at most three names, "and four more". | "read me…"; "what's due this week" | **Tied to Review.** `spoken.entry` needs a Review entry (`spoken.py:870`); `short`, `flat`, `dates.say_day` and `review_mcp.speakable` are reusable (T1 F5). Three is the right page: task names run 4 to 5 s each (T1 F11, T7 F3). | L1 | A second copy of the spoken card (T2 table); `say`'s 45-word cap is too small for a list (T1 §4). | M |
| L6 | The model chooses only inside Python's candidates | For a judgement Python cannot make ("which fits now?"), the server hands the model a candidate set: the working list, or a view tool's result. The model may pick and order only those ids; the server speaks the names. | "I've got 10 minutes"; "which of these is quickest?" | **Pieces exist**: `chat._clean_proposals` and `summary.store` already check ids against a set (T3 §5). | L1, L4, L10 | A model sentence naming a task outside the set; it is dropped (T3 §5). | M |
| L7 | Walk over any list | Step through a list he chooses, one task at a time, with next, back, a change or a short discussion on each, a checkpoint, and the tray read back at the end. | "let's step through my tasks"; "go through the DiCE Lab ones"; "skip" | **Tied to Review.** `review_pass` walks only the Review queue, and only one pass can be live (`db.py:183`) (T2 table, T3 F1). | F1, L4, F4 | A second copy of the pass. The list changing under the walk: like Review's pass, a walk keeps ids and order, says so when it reaches a task that has gone, and never re-ranks. And Keep is not neutral: it stamps the task as reviewed, which changes what Review shows and what can fade (`batches.py:192`, `lifecycle.py:191-213`) (T3 F8). | L |
| L8 | Reading tools with the right filters | The tools the model reads get a score order, the reasons, a due window and an effort filter, and score before any cut. They serve open questions ("is there anything about the grant?"). They are not the answer to a ranked or listed ask; that is L10. A task the model finds this way is not in focus until the server has read it out (F3). | every open follow-up the model handles | **Exists with gaps** (T2 F7). | L1 | The 400-row cut (T2 F7). | S |
| L9 | Three ready-made asks | "What's on today" (the brief, by voice), "who am I waiting on" (oldest first), "what's next" (the next calendar event and its tasks). | "what's on today?"; "who's waiting on me?" | **Data exists** (`brief.py`, `waiting_tasks`, the calendar tool); only T7 asks for these (T7 table). | L1, L5 | Reading a long brief; calendar names are others' words (T7). | S, S, M |
| L10 | View tool for the model path | When a sentence goes to Claude and asks a ranked or listed question, the model calls one tool with the name of a view from L1's fixed set and its parameters as words: a project as heard, a window as said, a number of minutes. It passes no task ids. Python resolves the words (C5), runs the view, stores the result as the session's working list (L4), puts the first task in focus (F1), and returns the ids with server-built words (L5). The server says the list and the task lines. The model may add one sentence to introduce it. It may not reword the list or a task line. | his asks 1, 3, 4 and 6 as he phrased them; "what's on my plate for the lab this week?" | **New.** T1 names it as the second half of its pick: Python alone "for the closed set", and "the model calls a Python view tool" for the rest (T1 option 1). Today the model can only read `tasks_query` and retell it, which is the model's impression that T1 F4 rejects, and which leaves rules W3 and W4 with no list to check against. | L1, L4, L5, F1, C5 | The model retelling the list in its own words, or answering from `tasks_query` instead. The reply check drops task names the server did not say (W4); a prompt rule alone is not the check. A general turn with this tool has not been timed (§8). | M |

### 2.4 Capture

| # | Feature | What it is | Utterances it serves | Today, and the files that matter | Needs | Main risk | Size |
|---|---|---|---|---|---|---|---|
| K1 | A new task by voice | "Add a task to…" makes a task from his words: the name as heard, a day through the spoken-date reader, a project matched to the config's list, then a read-back. The sentence has free words, so it goes the model path: Claude calls a capture tool with the name and the day as words. Python makes the task at once only when the name is, word for word, a run of the words the ear heard in this turn, and the day's words were heard too. Anything else is a task the model composed, and it lands as a card (§7 decision 14). Which path takes it is a **proposal**; the reports do not say. | "add a task to call the dentist by Thursday"; "remind me to take the bins out at seven" | **Typed exists**: `by_hand.add` makes the task at once in one undoable batch (`by_hand.py:111`). The matcher has no "add" and the assistant cannot create (`runner.py:312`) (T2 F12, T3 §7). A composed task can use today's suggestion card, which is already task-shaped (T2 F11). | C5 | A misheard name kept as a task (T1, T3). | M |

### 2.5 The screen that follows along

| # | Feature | What it is | Utterances it serves | Today, and the files that matter | Needs | Main risk | Size |
|---|---|---|---|---|---|---|---|
| S1 | Conversation strip | A small panel on every task tab: what was heard, what was said (short), the tasks it named as chips, the focus marked. It keeps the last few turns after the voice has moved on. | every ask, at the counter and the desk | **Tied to Review, and thinner.** The bar is one line, drawn only on Review, keeps no history, and shows about a dozen characters on a phone (`app.js:4062-4113`) (T7 F5). | C4, F1 | Crowding a 390 px screen; it must answer "what is in focus, what did it say, is it my turn" in a two-second glance (T7 F6). | M |
| S2 | The list drawn numbered, the row read highlighted | The working list on screen in the spoken order with positions 1..N, the read ones marked, the one being read scrolled into view. A task closed since stays in its place, struck through, so no number moves. The numbering changes only when a new list has been read out. | "what's due this week" then a glance | **New** (T3 table, T7 F5). | L4 | Scrolling under his thumb (T7). | M |
| S3 | State by ear and by eye | Every state the screen shows is also said, briefly: whose turn, what is in focus, what was staged. A focus set by a tap is said (W10). Each turn ends on one question or on nothing pending. | all, most of all on the go | **Tied to Review** (`ALOUD_WORD` at `app.js:81`, `turns.SAID`) (T6 table, T7 F9). | C1 | Chatty if overdone (T6). | S to M |
| S4 | Wait line | For a slow turn only (a lookup, a draft), one short server-built line says what is being fetched. | "look up when registration closes" | **Partly exists** (a status word on screen, `assistant.py:958`). Delays over 4 s hurt; words help more than sounds (T7 F7). | O4 | Becoming a filler on every turn (T7). | S |
| S5 | Surviving a pause | The screen kept on; pause when the page is hidden; one tap resumes and re-reads the focus; "where were we" says the focus and the last thing staged. | a phone call; a lock; a glance away | **Tied to Review** (`aloudWake`, `aloudHidden` at `app.js:3320`); "where were we" is new (T6 table). | F1 | None new. | S |
| S6 | Short or full replies | A per-device choice between keyword replies and sentences. | all | **New**; only T7 raises it, as a "could" (T7 F4). | none | One more switch. | S |

### 2.6 Outside information

| # | Feature | What it is | Utterances it serves | Today, and the files that matter | Needs | Main risk | Size |
|---|---|---|---|---|---|---|---|
| O1 | Lookup request | The assistant never searches. It asks Python for a lookup. Python checks the question (short, no address, no URL, no long number, words mostly from his own sentence and the focus task's name), says it and shows it, and sends it only when he says or taps yes. The yes is his own word through the fast path, or his tap; no tool a model holds can give it. The request stores the task that was in focus when he asked. One request serves both kinds of source (O2). | "look up when the conference registration closes" | **New** (T4 §2.1). The yes is R5; T4 only asks it (its question 1). | F1, F5 | The question is a way for private text to leave (T4 §2.1). Python's check limits its form, but a model steered by a mail still chooses its words, so the check is not his confirmation. A yes on every lookup may tire him (§7 decision 3). | S |
| O2 | Reader run | One mechanism, two kinds of source. A reader is a separate headless Claude run that holds no tool that changes anything and none of Factotum's task, mail or calendar tools. The **web reader** holds web search only, and sees nothing of his but the confirmed question. The **Claude Context reader** holds only Claude Context's read tools, and no web tool. A check at its start ends a reader if any other tool is listed. | every lookup; "how did that session go?" | **New**, on an existing pattern (`kept_init_ok`, `runner.py:336-349`). Measured for the web: one search, 7.7 s and $0.030 on Sonnet; two searches, 15.7 s and $0.025 on Haiku (T4 §2.2). The Claude Context reader has not been run or timed. | O1 | Injected text in what it reads; cost (T4). | M |
| O3 | Findings checked and stored | Fixed fields, capped; each claim's source must be a page the web reader really fetched, or a session the Claude Context reader really read; sentences that address a reader are dropped; the result is stored as a card in the holding place, with the task its lookup was about. | every lookup | **New**; the cleaning patterns exist (`prompts.fill`, `mail_sweep.clean_body`, `review_mcp.DATA`) (T4 §2.4, §2.5). | G3 | A misleading but well-formed finding passes (T4 table). | M |
| O4 | Lookup in the background | After his yes the turn ends at once ("Looking that up"). The reader runs as a job; the answer is said at the next pause, never over an item or a question, and waits as a card if he has gone. A quick one (about 8 s) is said straight away. When it is said, the server first names the task the lookup was about ("Your lookup about the conference booking is back: …"), or says that it was about no task. | slow answers; on the go | **Partly exists** (`Reply`, the long poll, the scheduler's wake, push) (T4 §2.8). | O2, S1 | Talking over him; a stale answer (T4 table). By the time it is said, the focus may be another task; that is why the server names the lookup's task (W9). | M |
| O5 | Findings said with their source | "From postgresql.org: …", "one site says…", "from your Claude session of last Tuesday: …", low confidence said aloud, in the server's words from the stored fields. | every finding heard | **Tied to Review** (`spoken._quoted`, `from_others`) (T4 §2.4, T7 table). | O3 | A falsehood heard as fact (T4). | S |
| O6 | A finding into a task | "Add that to the task" means the task the lookup was about. The server brings that task back into focus and reads it out, then builds the note from the finding's fields and stages it; the read-back names the task. "Add it to this one" means the task now in focus, and the read-back names that one. A lookup that was about no task asks which task. A finding can support a note, never a Done or a Drop. | "add that to the task"; "add it to this one" | **Tied to Review** (`review_edit`'s note; `planner.NON_PROVING` is the rule's precedent) (T4 §2.6). Whether a note from the web may be staged by voice at all is his decision (§7 decision 11). | F1, F3, F4, O3 | The note landing on a task he did not just hear named. The read-out and the named read-back are what prevent it (W9). | S to M |
| O7 | Claude Context through a reader | His Claude Context server is read by a reader run, as the web is. The reader gets two or three of its read tools, capped and logged. Its three write tools are never offered to any run. What comes back is findings in fixed fields; the assistant he talks to never reads a transcript, a memory or a note directly. This is the recommended one of two options (§7 decision 2). The other option, read tools given straight to the assistant, is described there and nowhere else. | "what did I work out in Claude about the simulator last week?"; "how did that session go?" | **New.** The server has twelve read tools and three write tools; `save_memory` would plant text in every later session. Transcripts also hold tool output: web pages and mail fetched in other sessions. So the source is both private and written by others (T4 §2.7). T4 itself preferred read tools on Factotum's own server; the stricter route is this document's (§2.11). | O1, O2, O3, G1 | A wait of some seconds for each question, not measured. How the server is hosted and signed in to, and whether a headless run can reach it, are unknown (T4 §6). | M |

### 2.7 Hand-off to Claude Code

| # | Feature | What it is | Utterances it serves | Today, and the files that matter | Needs | Main risk | Size |
|---|---|---|---|---|---|---|---|
| H1 | Machines in configuration | Named places a hand-off can run, which he adds and edits: how it is reached, which folders and repositories it holds, the most it may do. Factotum reaches each machine with a key that can run one fixed wrapper command there and nothing else. The wrapper accepts only a prompt file, a folder from that machine's list, and a mode at or below that machine's highest. Otherwise that key is a shell on every machine for whoever controls the Factotum process. "Anywhere" is a pool of his machines; it is resolved to one named machine that is up and holds the repository before he confirms (H12). | "send it to the desk machine"; "run it anywhere" | **New.** No machine registry exists (T2 F11). Settings keys are a fixed whitelist (`config.SETTINGS_KEYS`), so a list of machines he can add to likely needs its own store (inferred); keys and tokens stay in `.env` and `~/.ssh` (T5 table). The restricted key is the critic's point; no report raised it. The usual means is a forced command on the key's entry in the machine's `authorized_keys` (inferred, not tested here). | none | A machine reached with more rights than he meant (T5). | M |
| H2 | Readiness check | Before Send: reachable within seconds, `claude` present and signed in, the folder trusted, the repository the expected one. Machines that are down are greyed with the reason. | every send | **New**; `claude auth status` gives the login's expiry (T5 F4). | H1 | A check that hangs holds the card (T5 table). | S |
| H3 | Hand-off drafter | The assistant fills a fixed brief: the goal and steps are the model's; Python adds the task, the repository, the limits, "done when", "report back" and a first step that checks the repository. Python also sets where the hand-off may run (H12) and records what the session had read before the draft (H11). | "write a prompt for Claude Code to fix the export bug"; "add that it should run the tests first" | **New**; the repository's own briefs already have this shape (T5 F7). | F1 | The model pasting a stranger's instruction into the brief, or putting it in its own words (T5 table). | M |
| H4 | Hand-off card | The prompt on screen in an editable box, with what it was drafted after reading (H11), where it may run (H12), Copy, a machine and folder picker that offers only machines that fit, the mode, Send, and the state afterwards. Send opens one confirmation that names the machine, the folder, the mode and what the draft had read. The confirming tap goes to a route only the page uses (H13). | "just let me copy it"; "send it to the desk machine" | **Tied to Review** as a pattern: the editable suggestion card and its conversation (`draft.sg`, `chat.suggestion_place`) (T5 F8). | H1, G3, H11, H12, H13 | A second Send must be the same session, not a second run (T5 table). | M |
| H5 | Launch routes | The ways a prompt reaches Claude Code. Only two start a session unattended: `claude -p` (or `claude --bg`) run on the machine, over SSH or locally; and a cloud scheduled task's `/fire` call. Everything else pre-fills a prompt or steers a running session, so Copy is the fallback there. | "this machine" against "anywhere"; the phone | **New** (T5 F1, F2, appendix). | H1, H2 | Each route fails differently; `--bg` and cloud scheduled tasks are previews (T5 table). | L |
| H6 | Status and result | Factotum pulls the state (sent, running, waits for you, done, failed), the cost and the session id from the run's own result, as fields Python reads. The card shows the run's last message for him to read. A summary of what the session did reaches the assistant only as a finding from the Claude Context reader (O7); the transcript itself never does. A coding session gets no way to write into Factotum. | "how did that go?"; "is it done?" | **New.** A `-p` run reports result, session id and cost; Claude Context indexes transcripts from synced machines within about a minute (T5 F6). | H5, O7 | A transcript is others' text; cloud runs are not indexed (T5). The last message on the card is model-written text; he reads it, the assistant does not. | M |
| H7 | Link to the task | The hand-off and its session are recorded on the task. A finished run may suggest, on Review, closing or updating it; it never closes it. | a delegated task finishes | **New**, on `links` and Review cards (T5 table). | H6 | A run that claims success may not be done (T5). | S |
| H8 | Quoted-material guard | Others' words go into a prompt only inside one fenced section headed as data. Python flags any line copied from them outside it. A finding quoted in a prompt is marked the same way, if he allows findings in prompts at all (§7 decision 12). | a brief built from a mail or a web finding | **New** (T5 table, T4 §2.5 item 5). | O3 | The main danger of the whole feature: a coding session has far more tools than anything in Factotum (T4 §2.5). It catches copied lines only. A model steered by a mail can write the same steps in its own words; that is what H11 is for. | M |
| H9 | Limits on the coding session | Per machine: the highest mode, work in a worktree, never push to main, a spend cap. The wrapper command (H1) enforces the folder and the mode on the machine itself. | every send | **New.** The docs say spend can pass the cap (T5 table). | H1 | A cap the tool overshoots. | S |
| H10 | Sending by voice | Later, not in the first build. A spoken summary, the machine, folder and mode named, then a yes bound by a single-use token to that exact prompt and machine. The yes must reach the server as his own word through the fast path. No tool a model holds may give it. It is refused for any card that carries a mark from H11. | "send it" while walking | **Tied to Review** (`review_mcp._ask`, `_confirm_take`) (T5 table, T6 table). | H4, F5, H11, H13 | Sending text he has not read; a misheard machine name (T5 option C). | S |
| H11 | Mark of what the draft had read | The card says what the assistant had read in that session before it drafted: "Drafted after reading a mail from Dana and one web finding." Python builds the line from its own record of the session's tool calls and findings, never from the model's words. The confirmation shows it. A later spoken send (H10) is refused for a marked card. The copied-line flag of H8 stays as well. | a brief written after "what did her mail say?" | **New** (the critic's point). T5 has the narrower rule "no voice send when the prompt quotes outside text" (T5 §4 C); T4 marks only a quoted finding (T4 table). The mark covers the session, not the turn, because the session's Claude process remembers its earlier turns. | H3, C4 | Most sessions will have read some mail, so most cards will carry a mark, and he may stop noticing it. Task text can itself carry others' words (a task made from a mail); the spec must say whether reading such a task marks the card. | S |
| H12 | Where a hand-off may run | Each hand-off carries "may run on": one named machine, or any machine in the pool that holds the repository. Python sets it from the repository and the folder, and he can change it on the card. Work that needs local files, a local database, his own tool servers or unpushed commits means one named machine (T5 F5). The picker offers only machines that fit. "Anywhere" is resolved to a named machine before the confirmation, and the confirmation and its token name that machine. | "run this one on the desk machine"; "run it anywhere" | **New** (R6; the critic's point; T5 F5 inferred the mapping). | H1, H2, H3 | Python guessing "anywhere" for work that needs unpushed commits. The safe default is the named machine that holds the task's repository. | S |
| H13 | Send only from the page | One route, used only by the page, draws the confirmation and takes the confirming tap. It makes the single-use token when the confirmation is drawn and takes it on the tap. No tool on any surface a model drives (the session's Claude process, the connector, the skill server, a chat turn) can confirm or send a hand-off. A test lists every tool on every surface and fails if one reaches the send or the token. | every send | **New** as a rule. The pattern proposed at first, the Review tools' ask-then-confirm token, cannot stop a model that holds the tool: "A token cannot stop a model that calls twice without asking; it guarantees the question reached it" (CLAUDE.md). The tests to copy: `tests/test_runner_kept.py:115` pins the tools the session's process is refused; `tests/test_mcp_aloud.py:108-110` pins its whole list. | H4 | A later convenience tool ("send it again") added to one surface; the test is what stops it. | S |

### 2.8 Away from the screen

| # | Feature | What it is | Utterances it serves | Today, and the files that matter | Needs | Main risk | Size |
|---|---|---|---|---|---|---|---|
| A1 | The assistant's core without the page | One server entry: words in, speakable sentences and staged rows out, with the focus and the list held on the server. The page is one caller; others can be added. | all, from any route | **New** (T6 table). Today a general spoken turn is taken only through the page's say route. The connector offers the Review tools, the read tools, `stage_changes` and, when direct writes are switched on, `apply_changes`; those two act on any task id, with no focus (`mcp_server.py:1170-1173`, `1198-1201`; T6 §2.3). | F1, L4 | It must keep "Claude decides, Python writes" (T6 table). | M |
| A2 | Earbud controls on every tab | A press stops the voice and listens; next and previous walk the spoken list. | on the go with earbuds | **Tied to Review** and off by default; presses arrive only while the microphone is closed, and it is unproven on his phone (`ALOUD_MEDIA`, `aloudMediaAction`, `app.js:3564`) (T6 §2.6). | C1, L4 | About a second's gap per turn (T6). | S |
| A3 | The assistant through the Claude app | Focus-and-stage tools on the connector, so the Claude app's voice mode can drive it, perhaps with the phone in a pocket. They would sit beside the connector's existing tools; they would not replace them. | pocket use; the car | **New.** Today the connector already has the Review tools, the read tools, `stage_changes` and, in apply mode, `apply_changes`, on any task id and with no focus (`mcp_server.py:1170-1173`, `1198-1201`, `1517-1552`) (T6 §2.3). The Claude app's own model may also hold web search and other connectors. | A1 | That route is outside the injection boundary and outside the focus rules. Factotum cannot stop that model holding his private data, others' text and a way out together, nor make it use the focus tools instead of `stage_changes`. That model also rephrases; whether voice mode survives a locked phone is not documented (T6). | M |
| A4 | A door for Siri shortcuts | A narrow endpoint behind its own token, for one question per call ("ask Factotum…"), from Siri, the Watch or the car. | "what's due today" from the Watch | **New** (T6 §2.5). | A1 | A second way into the server (T6 option C). | M |
| A5 | Native shell | A small iPhone app around the page that keeps the microphone alive with the screen off. | phone locked in a pocket | **New.** Verified on iOS 17.5 only; needs a Mac and a paid developer account (T6 §2.2). | A1 | Behaviour on current iOS unknown; upkeep (T6). | L |

The fact behind this group: the installed app works only in the foreground. The page pauses when hidden
(`app.js:3320`), and iOS takes the microphone from a Home Screen app when it is locked (T6 §2.1). So with the page, "on
the go" means screen on and phone out.

### 2.9 Settings and safety

| # | Feature | What it is | Utterances it serves | Today, and the files that matter | Needs | Main risk | Size |
|---|---|---|---|---|---|---|---|
| G1 | Sources list in Settings | One entry per source he allows: on or off, the exact tools, whether it is private, written by others or can send data out, which runs may use it, a budget, and the name of its secret. Every entry is read-only. What the list can do under the safety split: add a source for a reader run; and add a read tool to the assistant he talks to, when Factotum's own server passes the tool through from Python and the source cannot send data out. What it cannot do: add a tool that writes, to any run; add an outside server's own tools to the assistant he talks to; add a skill or a plugin to that assistant (G2). Python refuses any combination that rule I3 forbids. | "what can you do?"; tuning the assistant | **New** (T4 §2.7, T2 table). The limits follow from the start check, which ends the session's Claude process if it lists any tool that is not Factotum's (`runner.py:336-349`). | none | He asked for this list "for tuning the assistant" (R2). Under the split it tunes what the assistant can look up and read, not what it can do or how it behaves; he should know that before he relies on it (§7 decision 4). A careless entry reopens the danger the split was made to close (T4 table). | M |
| G2 | Skills and plugins on the list | Chosen skills and plugins loaded into a run, per run, from a folder built for that run. Under today's start check they could load at most into a reader run, never into the assistant he talks to: using a skill needs a built-in tool, and that process is ended when it lists one (the critic's inference from `runner.py:336-349`; the probe at §7 decision 4 tests it). Changing that check is his choice (§7 decision 4). | tuning | **New, and not known to be possible** as Factotum runs Claude today: every run passes the two isolation flags, which switch skills off (`runner.py:142`, `331-332`). Whether a per-run plugin folder can bring in a chosen skill without his own settings loading too is the probe whose result is recorded at §7 decision 4. A skill with scripts needs a shell, which neither a reader nor the assistant may have (T4 §2.7). | G1 | A third party's skill is someone else's text with instructions in it (T4 table). | L |
| G3 | Holding place for made things | A store and a card for things the assistant makes that are not task changes: a finding, a drafted prompt, later a mail draft. Accept, edit or discard, on the screen, or by voice for a card just said (G4). | every lookup; every hand-off | **New.** Today's holding places (the tray, proposals, suggestion cards) are all task-shaped (`tray.py:22`, `db.py:105-111`) (T2 F11). | none | Bending the task-shaped tables instead of adding one (T2 table). | M |
| G4 | Accept or discard by voice | When the server has just said a card (a finding, a task the model composed, a drafted prompt's short summary), a short fixed phrase acts on that card and no other. "Accept" keeps a finding, creates a composed task in one batch that can be undone, or keeps a prompt card. "Discard" removes the card, and "undo" brings it back. The phrase acts only while that card is the last thing the server named; anything said or tapped in between clears it. "What's waiting" says the cards he has not heard, one at a time, so the same two words reach them. Accept never sends a prompt. | "accept"; "discard that"; "what's waiting?" | **New** (the critic's point; R1). The pattern exists: a question kept on the session row, which a short answer takes only while it is the one shown (`session.question`, `showing`; CLAUDE.md, "A say names the question the page's bar shows"). "What's waiting" is a **proposal**. | G3, C2 | "Keep" is already a Review answer for a task, so the card's words must differ from task words. | S |

### 2.10 Cost and observability

| # | Feature | What it is | Today, and the files that matter | Needs | Main risk | Size |
|---|---|---|---|---|---|---|
| U1 | Usage for every new run | New run kinds (an assistant turn, a web lookup, a Claude Context lookup, a hand-off draft, a hand-off send) each get a line in Usage. Searches are counted from the per-model usage, because the plain counter read 0 in the probe. Fast-path answers are counted as free. | **Exists** (`usage.py:10-11`, `runner.BUDGETS_USD`); new kinds need lines (T2 table, T4 §2.2, T1 table). | none | Whether the search fee is inside the reported cost is unknown (T4 §6). | S |
| U2 | Session budget | A dollar cap per session, summed in Python. | **Exists**: $1.00 per Review aloud session (`runner.py:38-39`) (T2 table). | none | Whether one cap fits a long general session (T2). | S |
| U3 | A log of what left | Every lookup question and every hand-off send in the Log: what, where to, who confirmed, by tap or voice. A send by a route that reports no cost is marked "counted on your plan, not reported". | **Exists** (the Log); the entries are new (T5 table). | none | None. | S |

### 2.11 Where the tracks disagree, and which this document follows

| Question | The positions | Followed | Why |
|---|---|---|---|
| How to walk a list outside Review | T1 leans to a light cursor on the session row. T2 and T3 want Review's pass made general, with a single task in focus as "a walk of one" and Review as one kind of walk. | T2 and T3 for the concept; T1 for the first build's footprint. One server idea, "the list in front and its cursor", gives one guard, one way to draw and one ordinal resolver. In the first build the session takes its front from either the Review pass (as today) or the new list; Review's pass code is not rewritten. | T1's worry is real (the pass is built from the Review queue, and its tests are many), but two unrelated cursors would mean two guards. Moving Review itself onto the walk can come later. |
| Whether a list is re-run on every read | T3 describes a walk's view as "re-run on every read". T1 and T7 warn of ordinals drifting when the list changes under him. | T1 and T7. The ids and their order are stored and never re-ranked; the view is stored beside them and runs again only when he asks (W8). | A re-rank would make "the second one" mean a task he did not hear second. Review's pass keeps keys and order too. |
| Who answers a ranked ask in a long sentence | T1: Python alone for the closed set, a view tool the model calls for the rest. T2 and T3: every ranked ask in Python. | T1's two halves: the fixed table (§2.1.1) and the view tool (L10). | The whole-utterance rule means his long sentences reach the model; only a view tool keeps the answer Python's. |
| A task added by voice | T1: made at once when the words are his, a card when the model composed it. T2 leans to staging. T3 leaves it to him. | T1. | It matches R8: typed adds exist at once and can be undone; things the assistant makes land as a card. It is still his decision (§7 decision 14). |
| Sending a hand-off on a spoken yes | T5: allowed in a narrow case. T7: tap only. T6: asks him. | T7 for the first build, through a route only the page uses (H13). | R3 describes a prompt shown, then copied or confirmed. T5's narrow case can come later, through the fast path only (H10). |
| A yes before a lookup | T4 asks him (its question 1). T7 F2, as general guidance: a web lookup needs no confirmation. | His own rule R5: a yes each time, until he relaxes it (§7 decision 3). | T7's guidance is general; R5 is his. |
| How Claude Context reaches the assistant | T4 prefers read tools on Factotum's own server, as Slack is reached. The critic: transcripts hold web pages, so that breaks R4. | A reader run, as for the web (O7), until he decides (§7 decision 2). | It keeps R4 true with one mechanism for both kinds of source. |
| When a slow lookup is said | T4: in the background, said at once if back within about 8 s. T7: a spoken wait line for slow turns. | Both; they fit together (S4 with O4). | No conflict. |
| What the strip keeps | T2 asks where an off-Review exchange lives. T7: the last few turns. | T7 for the strip. Where the full session is kept is his decision (§7 decision 18). | |

---

## 3. His asks, traced

Task names, senders and sites below are invented for illustration.

**The two waits.** Each trace says which path the ask takes as he phrased it, and what a short form would take.

- **Fast path:** no Claude run and no cost. The wait is the ear and the voice only. The reports give no figure for
  the ear; the voice made twelve words in 0.6 s (CLAUDE.md, measured 2026-11-20). T1 calls this path "instant".
- **Model path with the view tool:** one Claude turn with one tool call. The figure measured for such a turn in Review
  aloud is 1.7 to 1.8 s (T1 F4); a general turn with the view tool has not been timed (§8). The ear and the voice
  come on top. It costs cents: Review aloud's turns cost $0.014 to $0.054 (T2 §6).

On both paths Python runs the same view and the server says the same words.

**Ask 1. "What's the most important thing I could be working on right now?"**

As he phrased it, this takes the model path. A sentence of thirteen words will not arrive word for word as a table entry.

1. The ear hears it. The fast path does not take it. The sentence goes to Claude (C3).
2. Claude calls the view tool with the view "most important now" and no parameters (L10). It does not read the task
   list itself.
3. Python runs the view (L1): his Top list first, then the score, leaving out tasks set for Later and tasks that are
   someone else's move, if he agrees (§7 decision 8).
4. The server keeps the top few as the working list (L4), puts the first in focus (F1) and builds the words (L5).
5. He hears, in the server's words: "Send the lab report. Due Friday, firm. It's first on your Top list. Two more after
   it." Claude may put one sentence in front; it may not reword these.
6. He sees: the strip with "Heard: what's the most important thing…", the task's row highlighted as the focus, the reason
   as a chip, "2 more" (S1, S2).
7. He can now say "done", "the second one", "why?" or "what else?" (F3, F4, C3).

Short form: "what's most important" is a table entry (C2). Steps 3 to 7 happen with no Claude turn.

Missing: his definition of "most important". The code has three today (T1 F1).

**Ask 2. "Read me the top overdue item."**

As he phrased it, this takes the fast path: it is short, it has no value in it, and it is a table entry. If the ear
writes it differently, it goes the model path and Claude calls the same view; the answer is the same.

1. Python runs the "top overdue" view (L1, L2).
2. Focus on the first (F1); the fuller spoken line for one task (L5).
3. He hears: "Renew the parking permit. It was due Tuesday, firm. It came from a mail from the campus office."
4. He sees it highlighted; the strip says how many others are overdue.

Missing: what "overdue" means. Today shows firm dates only; Timeline shows soft ones too (T1 F2). And a spoken detail
line for a plain task does not exist: `spoken.entry` reads only Review entries (T1 F5).

**Ask 3. "What should I be working on for the DiCE Lab?"**

As he phrased it, this takes the model path.

1. The sentence goes to Claude. Claude calls the view tool with the view "by project" and the project as heard (L10).
2. The ear may have spelt the project wrongly. Python matches the words to his configured projects (C5), and the
   server says what it understood.
3. Python runs the view, ranked (L1); the result is the working list (L4); the first task is in focus (F1).
4. He hears: "For the DiCE Lab: four. First, draft the consent form, due Thursday. Then the equipment order, then the
   pilot notes. And one more."
5. He sees the four, numbered, the first highlighted, the project as a chip he can tap off (S2).

Short form: "DiCE Lab tasks" takes the fast path only when the ear writes the project exactly as a configured name or
an alias he has listed. Any other spelling goes the model path, as above.

Missing: whether this project is a configured project or only words in task text is unknown; if the latter, the view
falls back to search (T3 §10). Whether to offer tasks that wait on another person is his call (T2 F7). How the ear
writes this project's name is not measured, so the aliases he needs are not known yet (§8).

**Ask 4. "I've got 10 minutes, find me the most important task that I could finish right now."**

As he phrased it, this takes the model path. The fast path may not take "ten minutes" out of the longer sentence.

1. The sentence goes to Claude. Claude calls the view tool with the view "fits in N minutes" and ten minutes (L10).
2. Python runs the view (L1) with the minutes map (L3), stores the list (L4) and puts the first task in focus (F1).
3. Optionally, in the same turn, the model picks the one that fits where he is, from that list only (L6). The server
   checks the id and speaks the name. With the pick the wait is longer than one tool call; it has not been timed.
4. He hears: "Reply to the room booking. It's sized extra small and due tomorrow."
5. He sees the task and the two runners-up.

Short form: "I've got ten minutes" is a table entry, a whole utterance of fixed words and a number. The fast path
gives Python's first answer, with no pick by the model.

Missing: sizes carry no minutes; how many tasks have a size is unknown; and the rule for tasks with none (T2 F8, T3 F6).
If few tasks carry a size, this ask will feel thin. Filing will not fix that as it stands: it only suggests a size as
a chip and writes none to the task (T2 F8). That needs a count from his database (§8).

**Ask 5. "I want to clean up my tasks, let's step through them and discuss changes and update."**

As he phrased it, this takes the model path for its first sentence, and the fast path for most of what follows.

1. The sentence goes to Claude, which asks Python for a walk and names no list. "My tasks" is too wide to walk blind,
   so the server asks one question with named choices (C6): "Everything open, or one project?" (a proposal for the
   wording; T3 §6 says the list is his choice). His short answer is taken by the fast path.
2. A walk begins over that list (L7). For each task: the spoken line (L5), then he says "next", "drop it" or "move it
   to the first" (fast path), or a sentence, which goes to the model on that task (C3, F4).
3. Each change is staged and read back by the server. A checkpoint comes after a set number; at the end the tray is
   read back and he says "apply" (C7).
4. He sees a Review-style card with "3 of 14" and the staged chips.

Short form: after any list has been read, "step through them" is a table entry and starts the walk with no Claude turn.

Missing: the walk itself outside Review; and a decision on whether "keep" in such a walk counts as reviewing the task
(T3 F8).

**Ask 6. "What tasks do I need to have done in the next week?"**

As he phrased it, this takes the model path.

1. The sentence goes to Claude. Claude calls the view tool with the view "due in a window" and the window as he said
   it, "the next week" (L10). Python's range reader turns the words into dates (C5); the model works out no dates.
2. Python runs the view (L1, L2); the result is the working list (L4); the first task is in focus (F1).
3. He hears: "Seven due by next Sunday. The first three: the consent form, Thursday; the lab report, Friday, firm; the
   reading response, Saturday. And four more." (L5)
4. He sees all seven, numbered, three marked as read (S2). "More" reads the next three.

Short form: "what's due this week" and "due in the next week" are table entries.

Missing: spoken ranges (`resolve_spoken` reads "next week" as one Monday, T1 F6); whether overdue tasks are included
(§7 decision 8).

**Ask 7. "Or any question that will enable this app to operate as more of a flexible personal assistant."**

This one is served in part, and it should be said plainly. The model path (C3) with the reading tools (L8) answers open
questions about his tasks, mail, calendar and recordings. Lookups (O1 to O7) answer questions about the world and about
his past Claude sessions, after a yes. Hand-off (H1 to H9, H11 to H13) covers delegated work. Beyond that it says what
it cannot do in one sentence (C6). Not served in the first build:

- drafting mail by voice (R9);
- acting on the calendar;
- speaking first without being asked (T7 advises against it; §7 decision 16);
- reading whole web pages: the web reader searches, and gets a search provider's summary and links (§7 decision 13);
- changing how the assistant itself behaves through skills or plugins (§7 decision 4);
- anything with the phone locked (T6);
- the things that need the screen (§5.2).

**A lookup: "Look up when the conference registration closes."**

The words are an example from T1's catalogue, not his own. The task "Register for the conference" is in focus.

1. The sentence goes to Claude (model path). Claude holds no search tool. It asks Python for a lookup, with a question
   in a few words (O1).
2. Python checks the question (I4) and stores the request with the task in focus. The server says and shows it:
   "Look up: conference registration closing date. Yes?" The strip shows the question with Yes and No.
3. He says "yes" (the fast path: a plain yes, heard clearly) or taps Yes. No tool can give this yes. "No" drops it,
   and nothing has left.
4. The server says "Looking that up." The turn ends. The web reader starts with the question and nothing else of his
   (O2). The question goes to the search provider through Claude; the Log records it and his yes (U3).
5. The reader takes 7.7 s for one search, 15.7 s for two (T4 §2.2, one easy question). If it is back within about 8 s
   the answer is said straight away; otherwise at the next pause (O4). Python checks the findings and stores a card (O3).
6. Meanwhile he has moved on; another task is in focus. He hears: "Your lookup about Register for the conference is
   back. From the conference's site: registration closes on the twelfth of January. One source." (O4, O5) He sees the
   card, with the host and the link.
7. He says "add that to the task". The server brings "Register for the conference" back into focus and reads it out,
   then stages the note: "Register for the conference, due the tenth, firm. Note staged: looked up 22 November,
   registration closes 12 January, from the conference's site." (O6, W9) "Add it to this one" would stage it on the
   task now in focus and name that one. "Discard" removes the card (G4).

The whole wait: one Claude turn, his yes, then the reader.

"What did I work out in Claude about the simulator last week?" goes the same way with the other reader (O7): the
question is said, he says yes, the Claude Context reader runs, and he hears "From your Claude session of last Tuesday
on the desk machine: …". Its wait has not been measured.

Missing: his decision on a yes each time (§7 decision 3); whether a note from the web may be staged by voice (§7
decision 11); page fetching is unproven (§8); whether a headless run can reach Claude Context (§8).

**The hand-off, as he described it (R3, R6).**

1. He asks: "Write a prompt for Claude Code to fix the export bug." The sentence goes to Claude, which fills the brief
   (H3). Python adds the task, the repository, the limits and the first step, sets where it may run (H12), and records
   what the session had read (H11). If it quotes a mail, the quote sits in its marked section (H8).
2. He hears two sentences: the goal, and that it is on the screen and needs a tap to send. If the session had read
   outside text, he hears that too: "It was drafted after reading a mail from Dana." By voice he can revise it ("add
   that it should run the tests first") or say "discard" (G4).
3. He sees the card: the full prompt, editable; the line about what it was drafted after; where it may run; Copy; the
   machine picker, which offers only machines that fit, with those that are down greyed (H1, H2, H4).
4. He taps Copy. Or he picks a machine, or "anywhere", which at once becomes a named machine that is up and holds the
   repository. Then he taps Send.
5. One confirmation: "Send to the desk machine, factotum folder, plan mode? Drafted after reading a mail from Dana."
   His tap goes to the route only the page uses, which takes the token bound to that prompt, machine, folder and mode
   (H13, N1, N7).
6. Factotum's key runs the wrapper on that machine (H1). Where the machine has a start route, a session starts (H5)
   and the card shows its state (H6). Where it has none, the card stays with Copy. Nothing starts without the tap.
7. Later he asks "how did that go?" He hears the state at once, from fields Python read: "Done, twenty minutes ago."
   A summary of what the session did is a lookup of Claude Context (O7), with its yes and its wait of some seconds.
   A suggestion to close or update the task appears on Review (H7).

---

## 4. What must be restructured in today's code, most disruptive first

1. **"The item in front" becomes the session's own, with more than one source.** Today the front is read from the
   Review pass in the session, the guard, the turn logic, the model's guard and the tools' front check
   (`aloud/session.py:244-280`, `453-467`; `aloud/turns.py:77-91`; `mcp_server.py:1565`, `1677-1688`). About 650 tests
   in the aloud files and about 900 across aloud, review and the stage-3 tools pin this (T2 table, option O1).
2. **The page's aloud controller leaves the Review tab.** Ending on tab change, the bar's place, "a new item came in
   front", the media keys and the start button are all wired to Review (`web/app.js:1897`, `2951`, `3564`, `4103`,
   `4218`, `6557`), pinned by 151 page tests (T2 F4). The phone's "one thing at the bottom" rule applies to the new strip.
3. **The edit and decide tools act on the focus, not the pass's cursor.** `review_mcp.edit` and its due and reminder
   paths go through `review_pass` (`review_mcp.py:1571-1577`, `1642`, `1645`); `review_more` and `review_status` read
   the pass (T2 F2).
4. **Today's and Timeline's groups move from JavaScript into Python**, and the page reads them. This is the only way the
   voice and the screen cannot disagree (`web/app.js:2212-2246`, `1657-1671`; `api.py:548`, `558`) (T1 F2). It can
   change what Today shows, so it wants its own review.
5. **The spoken sentences take a plain task and a list**, not only a Review entry (`spoken.py:870`) (T1 F5).
6. **The matcher takes a state, not one Review item**: a list in front, a task in focus, a question, a walk, a card
   just said; and its table gains the entries of §2.1.1 (`aloud/match.py:27-45`, `297`) (T1 F7).
7. **Every route a hand uses counts as a press** (`api.py:868-882` and the command, add and batch-apply routes), and
   the page's press listener covers every tab (`app.js:2962-2969`) (T2 F3, T3 F7).
8. **The conversation is stored without an item key** (`aloud/assistant.py:1319-1330`), and the prompt and message
   stop saying "Review" (T2 F6).
9. **`tasks_query` scores before it cuts, returns reasons and can leave out Later** (`mcp_server.py:326`, `338`) (T2 F7).
10. **The session's Claude process gets tools that are not named for Review**: the view tool (L10), the focus-bound
    edit and decide, the lookup request, the drafter, the capture tool. Its list is pinned today at 28 tools
    (`tests/test_mcp_aloud.py:108`).
11. **A holding place that is not task-shaped** (T2 F11), and **a store for machines and sources** beside the
    single-value Settings keys (T5 table).

What is **not** restructured, on purpose: the start check of the session's Claude process stays exactly as strict
(`runner.py:336-349`). Outside reading is a second, separate kind of run with a start check of its own, never a looser
check on the first (T2 F10, T4 §2.1). The one thing that would change this is his choosing option (b) in §7
decision 4. The speech layer needs no change (T2 F5).

---

## 5. The first build, and later

### 5.1 The smallest coherent first version

It is in five slices, numbered 0 to 4. Each is usable when it lands. The order is a **proposal**; T1 says the first
slice must come before any voice feature beyond Review (T1 headline).

| Slice | Features | What he can do after it |
|---|---|---|
| 0. Definitions | L1, L2, L3, L8, C5 (ranges) | Nothing new by voice yet. Today, Timeline, the brief and the tools agree on "overdue" and "most important". Free: no Claude run. |
| 1. The conversational core | C1, C2, C3, C4, C6, C7, F1, F2, F3, F4, F5, F6, L4, L5, L6, L10, S1, S2, S3, S5, A1, U1, U2 | Asks 1, 2, 3, 4 and 6 from any task tab, in his own phrasing or in a short form, with changes on the focus task. "What can you do" is answered from fixed text. |
| 2. Walks and capture | L7, K1, G4 for a task the model composed (on today's suggestion card) | Ask 5, and adding a task by voice. |
| 3. Outside information | G1, G3, G4 for findings, O1 to O7, S4, U3 | Web lookups and Claude Context, each after a yes, with findings as cards. "What can you do" now also says what the Settings list allows. |
| 4. Hand-off | H1 to H9, H11, H12, H13, G4 for a prompt card (keep or discard only) | A prompt as a card with Copy, and Send to a machine by one confirming tap on the page, through one start route: `claude -p` run detached on the machine (T5 option A). |

### 5.2 What needs the screen in the first build

R1 says everything must work by ear alone. These are the exceptions in the first build, each with its reason.

| What | Why it needs the screen | What he still gets by ear |
|---|---|---|
| Starting a session; resuming after a lock, a call or a pause | iOS gives a web page the microphone only on a tap (T1 table), and the page pauses when it is hidden (T6 §2.1). | "Where were we" once it is resumed (S5). |
| Stopping the voice in the middle of a sentence | Half-duplex: it does not listen while it speaks. Earbud keys off Review are left out (A2). | Answers kept to three sentences or three names, so there is little to stop. |
| Sending a hand-off | R3, and rule N7: the confirmation is a tap on the page. A coding session has far more tools than anything in Factotum, so he should be able to read what goes. | A two-sentence summary; what it was drafted after; "discard". |
| Reading a whole drafted prompt, or editing its text by hand | It is too long to follow by ear (T1 kind K). | Revising it by asking ("add that it should run the tests first"). |
| Picking the machine, the folder and the mode | The picker is on the card. A misheard machine name could run the brief in the wrong place (T5 §4 C). | Hearing where it may run. |
| A finding's link, and its sources beyond the one said | A web address is not speakable, and a link is a later click (T4 §2.5). | The host, said every time; "one source" or "sources disagree". |
| Anything with the phone locked or in a pocket | The installed app works only in the foreground (T6 §2.1). | Nothing. |

Not on this list, because a spoken way is specified: accepting or discarding a card that was just said, and hearing
the cards that waited (G4); hearing more of a list ("more"); applying the tray ("apply", as today).

### 5.3 What the first version leaves out

| Left out | Why | Report |
|---|---|---|
| Mail drafting by voice | His decision (R9). | R9 |
| Sending a hand-off by a spoken yes (H10) | R3 confirms on the screen; a prompt he cannot read is the risky case. | T7 option 2 |
| The `--bg` route, the cloud route, pre-filling links, steering a running session | One start route proves the design; the cloud needs pushed GitHub repositories and sends code off his machines. | T5 F3, options A and B |
| Skills and plugins loaded per run (G2) | Not known to be possible yet, and under today's start check they could not reach the assistant he talks to. The Settings entry is designed to hold them now. | T4 §2.7; §7 decision 4 |
| Fetching whole web pages | Unproven in a headless run with only the web tools listed. The web reader searches only, so some questions will get a thinner answer. | T4 §6; §7 decision 13 |
| One change to several tasks (F7) | Only one track asks; it adds a second confirmation shape. | T3 |
| The Claude app route, Siri shortcuts, a native shell (A3, A4, A5) | Each waits on a test on his phone. The Claude app route is also outside the injection boundary (§5.4). | T6 option A |
| Earbud controls off Review (A2) | Unproven on his phone even on Review. | T6 §2.6 |
| Moving Review itself onto the general walk | Not needed for any ask; most-tested code. | §2.11 |
| "What's next" from the calendar, the short-or-full switch | Could-haves. | T7 table |
| The assistant speaking first | Advised against; his to decide. | T7 table; §7 decision 16 |

### 5.4 What must be designed now so the later pieces fit

- **The core is callable without the page (A1).** Then the Claude app, a shortcut or a native shell is a new caller, not
  a rebuild (T6 option A).
- **The Claude app route sits outside the injection boundary and outside the focus rules.** That app's own model may
  hold web search and other connectors, and the connector already offers `stage_changes` and, in apply mode,
  `apply_changes` on any task id. When that route is built, the new focus tools sit beside those tools; they do not
  replace them. The rules of §6 are promises about the page route only, and the spec must say so.
- **The holding place holds kinds, not just prompts and findings (G3).** A mail draft is one more kind.
- **The confirmation token is general in what it binds, not in who may take it.** It binds the exact thing (a hash of
  the prompt), the named machine, the folder and the mode, so a later spoken send, and a later "send that mail", can
  reuse the binding (T5 table). Who may take it is fixed: the page's own route today (H13); later, the fast path as
  the owner's own word. Never a tool a model holds.
- **A machine entry names its route, and a hand-off names where it may run.** So `--bg` or a cloud task is one more
  value, and "anywhere" is a pool that resolves to a name (T5 F5, H12).
- **A card stores what its drafting session had read (H11).** So the later spoken send can refuse it.
- **A source entry names what it is, not only where.** Private, written by others, can send out. So skills, plugins and
  new servers fit the same rule (T4 §2.7).
- **The working list stores its ids and order, and beside them the named view and parameters that made it.** The view
  runs again only on his ask. So Review can later be the walk whose view is the Review queue (T3 §3).
- **Lists hold task ids, never names, and keep their order.** A rename or a re-rank mid-session cannot move "the
  second one" (T1 §4).

---

## 6. Safety in one place

Each line is a rule a builder could write a test for. Where the owner has not yet decided (§7), the rule is written
for the recommended option.

### 6.1 The injection boundary

| # | Rule | Report |
|---|---|---|
| I1 | The session's Claude process lists only Factotum's tools at its start, or it is ended. It lists no web tool and no outside server's tool. | T2 F10, T4 §2.1 |
| I2 | A reader run lists exactly the tools asked for, or it is ended: the web reader, web search only; the Claude Context reader, that server's read tools only. Neither lists a tool that reads his tasks, mail, Slack, recordings or calendar, nor any tool that changes anything. The web reader's prompt holds the confirmed question and nothing else of his. | T4 §2.2, table |
| I3 | A run may hold all three legs (his private data, text written by others, a way to send data out) only when every way out is a gate: a request that Python checks and that goes ahead only on the owner's say. It may never hold a way out as a tool the model itself carries out. There are exactly two gates: the lookup request (O1, rule I4) and the hand-off start (H13, rule N7). Python refuses to start a run whose tools and sources would break this, and the table below is the whole list of what each run may hold. | T4 §2.1, §2.7; the critic |
| I4 | A lookup's question is at most about 200 characters and holds no address, no URL and no long number. It is said and shown. It is sent only after his yes: a plain yes heard clearly through the fast path, or a tap. No tool on any surface can give that yes. | T4 §2.1; R5 |
| I5 | A finding has fixed fields with caps. Every source it names is a page that web reader really fetched, or a session that Claude Context reader really read. Sentences that address a reader are dropped. It reaches the assistant as one marked data value. | T4 §2.4, §2.5 |
| I6 | The voice reads a finding from its stored fields, with the host or the session. It never reads the model's retelling as the source. | T4 §2.4 |
| I7 | A finding never proves a Done or a Drop. A note from a finding is built by the server from the finding's id, never from free text. | T4 §2.5, §2.6 |
| I8 | Claude Context's three write tools are on no run's list. No tool the session's Claude process holds returns a transcript, a memory or a note; Claude Context text reaches it only as findings (I5). Claude Context and the web never share a run. | T4 §2.7; R4 |
| I9 | In a hand-off prompt, others' words appear only inside the one marked section. Python flags any line of theirs outside it. | T5 table, T4 §2.5 |
| I10 | A secret is never on a command line or in the Settings table: a 0600 file or `.env`. | T4 §2.7, T5 table |
| I11 | The state of a finished hand-off (done or failed, cost, session id) reaches the assistant only as fields Python read from the run's result. What the session did reaches it only as a finding (I5). | T5 F6; R4 |

**Which run holds which leg (rule I3).** A test builds each run's command and compares its tools with this table.

| Run | His private data | Text written by others | A way to send data out |
|---|---|---|---|
| The session's Claude process (the assistant he talks to) | Yes: tasks, mail, Slack, Discord, recordings, calendar (`ASSISTANT_TOOLS`, `mcp_server.py:1561-1564`). | Yes: the same mail, Slack and recordings; and findings, as marked data. | No tool. Two gates only: the lookup request and the hand-off start. |
| The web reader | No. Only the question he confirmed. | Yes: search results and a side model's summary of pages (T4 §2.2). | Yes, as a tool: a search query leaves. That is allowed because it holds no private data. |
| The Claude Context reader | Yes: his transcripts, memories and notes. | Yes: transcripts hold web pages and mail fetched in other sessions (T4 §2.7). | None. No web tool. Its read tools reach only his own Claude Context server, and its findings pass rule I5. Where that server is hosted is to be confirmed (§8). |
| The hand-off drafter, if it is built as a run of its own and not as a tool of the session's process | Yes: the task and the repository's name. | Possibly: a quoted mail or a finding, in the marked section. | None. Its output is a card. The prompt leaves only by the hand-off start gate. |

Two things are outside this table. Factotum's scheduled runs (the planner, mail triage and the others) are unchanged.
The coding session a hand-off starts is not a Factotum run: it holds whatever Claude Code holds on that machine, which
is why what goes into its prompt is guarded (I9, N10) and why it cannot write into Factotum (N2).

One honest note. The assistant already reads mail, Slack and recordings and can stage changes (T2 F9). That was
acceptable because it had no way to send anything out (T4 §2.1). The first build gives it two requests that lead out,
and rule I3 allows them only because each is a gate and not a tool. So the gates are the two places to review hardest:
that the lookup's yes (I4) and the send's tap (N7) can never be given by a model.

### 6.2 The wrong-task problem

| # | Rule | Report |
|---|---|---|
| W1 | A change by voice or by the model lands only on the session's focus. A write that names any other task is refused. | T1 F3, T3 F1 |
| W2 | A task is the focus for a spoken change only once the server has read it out from the database to the device that is listening. This holds however it came into focus: by a view, a place in the list, a name, a number, a tap or an opened task. | T3 §3 A |
| W3 | "The second one" is resolved by Python against the stored order of the working list. The model never resolves a reference. | T3 F3 |
| W4 | The model may name only task ids the server gave it in this session. Any other id or task name in its sentence is dropped. When a turn called the view tool, the server says the list, and task names in the model's own sentences for that turn are dropped. | T3 §5; T1 option 1 |
| W5 | A spoken name or number only proposes a task. A close on a task that came into focus that way always asks first. | T3 F4, §4 |
| W6 | Any tap that stages, applies, adds or opens another task, on any tab or device, drops a turn that has not yet written. | T2 F3, T3 F7 |
| W7 | The server, never the model, says what was staged, and names the task from the database. | T1 §4, T7 table |
| W8 | The working list keeps its ids in the order they were read. A reference resolves against that stored order, whatever has happened since: an Apply, a change from another device, a new recording. A task closed or changed since is named as such ("The second one, the lab report, was closed since") and is never replaced by another task. Only an explicit new ask ("read them again", "what about next week") runs a view again; the new list must be read out before a place in it resolves; until then the screen draws the old numbering. Test: read a list of three, close the first on another device, say "the second one"; the task that was read second comes into focus. | T1 §4, T7 table; the critic |
| W9 | When a finding is said, the server names the task its lookup was about. "Add that to the task" brings that task into focus and reads it out before the note is staged, and the read-back names it. A note lands on the task now in focus only when he says so ("add it to this one"), and the read-back names that task. Test: ask a lookup with task A in focus, move the focus to task B, hear the finding. "Add that to the task" stages on A after A is read out. "Add it to this one" stages on B. Both read-backs name the task. | T4 §2.5, §2.6; the critic |
| W10 | A focus set by a tap or by opening a task is said aloud by name before a spoken change can act on it. If the tap was on another device than the one listening, the listening device says it too. A change spoken before the name was heard is not staged; the server reads the task out and asks first. Test: tap task C on the desk machine while the phone listens; the phone says C; "done" spoken before that ends is not staged on any task. | T3 §8, question 6; the critic |
| W11 | A view tool call carries a view's name and its parameters as words, never task ids. The view must be one of the fixed set. Python, not the model, stores the result as the working list and sets the focus. Test: a call with an unknown view, or with ids, is refused and changes neither list nor focus. | T1 option 1; the critic |

### 6.3 Confirmation, by whether a thing can be taken back

| What | Rule | Report |
|---|---|---|
| Read, list, move | At once. | T3 §4 |
| A staged change on the focus | At once, and said back with the task's name. | T3 §4, T7 F2 |
| A close on the focus | Asked first when heard loosely, and always after a spoken name or number. | T3 §4 |
| A change on a focus set by a tap | Only after the server has said the task's name (W10). | T3 question 6 |
| A new task from his own words | Read back; "undo" takes it away (if he chooses "at once", §7 decision 14). | T1 option 4 |
| Apply | The tray read back, then a clear yes. As today. | T3 §4 |
| A lookup | The question said and shown, then his yes by voice or tap, each time, unless he relaxes it (§7 decision 3). | R5; T4 §2.1 |
| A note from a finding | Staged at once on the task the server names, and read back (if he agrees, §7 decision 11). | T4 §2.6 |
| A hand-off send | A confirming tap on the page, on a confirmation that names the machine, the folder, the mode and what the draft had read. Never by a tool. | R3; T5, T7 option 2 |
| Anything the assistant makes | A card; accept, edit or discard on the screen; "accept" or "discard" by voice for the card the server just named (G4). | R8, T2 F11 |

### 6.4 What leaves the machine

| # | Rule | Report |
|---|---|---|
| N1 | Nothing starts unconfirmed. A send needs a single-use token bound to that prompt's hash, the named machine, the folder and the mode. "Anywhere" is resolved to a named machine before the token is made. A second Send of the same card is the same session. | T5 table |
| N2 | A coding session has no way to write into Factotum. Results are pulled. | T5 option E |
| N3 | A finished run can suggest a change on Review. It never closes a task. | T5 table |
| N4 | Every lookup question and every send is in the Log with who confirmed and how: by voice or by tap. | T5 table |
| N5 | A hand-off's first step checks the repository's remote and stops if it is not the configured one. | T5 option C |
| N6 | The audio of his voice stays on his machine on the page route. | T6 routes table |
| N7 | Only the page can confirm a hand-off send, through a route only the owner's tap reaches; that route makes the token and takes it. No tool on any surface (the session's Claude process, the connector, the skill server, a chat turn) can confirm or send. Test, in the manner of the refused-tools tests (`tests/test_runner_kept.py:115`, `tests/test_mcp_aloud.py:108-110`): list every tool on every surface and fail if one reaches the send or the token. A later spoken send must come through Python's fast path as the owner's own word, never through a tool a model holds. | the critic; CLAUDE.md on the token |
| N8 | The picker and the send route refuse a machine that does not fit the hand-off's "may run on". | R6; T5 F5 |
| N9 | The key Factotum holds for a machine can run only that machine's wrapper command. The wrapper refuses any folder not on that machine's list and any mode above its highest. Test, on the wrapper: any other command, folder or mode is refused. | the critic |
| N10 | A card whose drafting session read a mail, Slack, Discord, a recording, a calendar event, a finding or a transcript carries a line saying so, built by Python from its record of the session. The confirmation shows the line. A spoken send is refused for such a card. | T5 §4 C; the critic |

What leaves, listed. Without a yes: the text of his turns to Claude, with the task and mail text the assistant reads
to answer, as today. After a yes: a lookup's question, to the search provider through Claude or to his own Claude
Context server. After a tap on the page: a hand-off prompt, to a machine of his over SSH (or, if he ever allows it, to
the cloud, with the code).

---

## 7. Decisions only the owner can make

They are in two lists. The first changes what gets designed, so it must be settled before the spec. The second is
habits and numbers: the recommendation will be taken unless he says otherwise. Each list has the most consequential
first. "Whose" says whether the recommendation is something a report found, or this document's own proposal.

### 7.1 Decide before the spec

**1. Is Review aloud one mode of the assistant?**

- (a) One session and one bar; Review is where the list is the Review queue. Costs the largest change to tested code
  (about 900 tests pin today's shape).
- (b) Two features side by side. Cheaper now; two guards and two bars for good.
- Recommendation: (a), with Review's pass code left as it is in the first build (§2.11).
- Whose: T2 option O1 and T3 §3.

**2. How do his Claude Context transcripts, and a finished hand-off's transcript, reach the assistant?**

Claude Context holds the transcripts of his Claude sessions. Those transcripts contain web pages and mail that other
sessions fetched (T4 §2.7). R4 says the assistant he talks to never sees raw web pages.

- (a) Through a reader run, as for the web. A separate run reads Claude Context and hands back findings in fixed
  fields; the assistant never reads a transcript. A finished hand-off's transcript is read the same way. This keeps R4
  true, with one reader mechanism for two kinds of source. It costs a wait of some seconds for "what did I work out
  about the simulator?" and for "how did that session go?" (not measured; the web reader took 7.7 to 15.7 s), a few
  cents a question (not measured), and a second kind of reader to build. The assistant cannot browse a session freely
  or quote it at length; it gets short findings.
- (b) Read tools given straight to the assistant, through Factotum's own server, as Slack is reached today. This is
  fast (one tool call, about 1.7 s as measured for Review aloud) and follow-up questions are natural. It costs R4: the
  assistant he talks to would read raw text that includes web pages from other sessions, in the same process that
  stages changes and asks for lookups and hand-offs. If he chooses this, decision 5 below becomes "mail, Slack,
  recordings and Claude Context transcripts", and rules I8 and I11 are rewritten.
- Recommendation: (a) for the first build. Every rule and trace in this document is written for (a).
- Whose: this document's own proposal, after the critic. T4 itself preferred the mechanism of (b).

**3. Must he say yes before a lookup's question leaves?**

R5 says anything that leaves his machine needs his confirmation. A lookup's question leaves: it goes to a search
provider through Claude, or to his Claude Context server. R5 was the lead's proposal and its examples were a sent
mail, a push and a post; whether a search question counts as "leaving" was never put to him. So this is an open
question for him, not a rule he has already set.

- (a) A yes each time. The question is said and shown, and it goes only when he says or taps yes. This is the strict
  reading of R5. It costs one more exchange on every lookup, by ear, every time.
- (b) No yes when every word of the question is a word he said in this turn; a yes when any word comes from a task, a
  mail or a recording. The case for it: the words that leave are his own, from this turn; nothing is taken from a
  task, a mail or a recording; and he still hears and sees the question before the answer comes. The case against:
  under anything looser than "every word is his", a model steered by a mail chooses the question's other words.
  Python's check limits the question's form, not its meaning, so Python's check is not his confirmation.
- (c) Never a yes, once the question is said and shown (T7 F2's general guidance). Fastest; it sets R5 aside for
  lookups.
- A question to his own Claude Context server goes to a server he runs. It could be treated apart from the web: no
  yes at all, since nothing reaches a third party.
- Recommendation (the lead's, after the critic): (b) for the web, and no yes for his own Claude Context server. The
  critic recommended (a) on the reading that he had accepted R5 for lookups; he had not been asked. Until he decides,
  every rule and trace in this document is written for (a), the strict form, and is loosened if he chooses (b).
- Whose: the lead's proposal. T4 asks the question (its question 1) and makes no recommendation.

**4. What may the Settings list of sources, skills and plugins tune?**

He asked for the list "for tuning the assistant to what I find I want it to be capable of" (R2). Under the safety
split it can do less than that sentence hopes.

- (a) Keep the start check as it is. Then the list can add a source for a reader run (a search provider, Claude
  Context, another read-only server), and it can add a read tool to the assistant he talks to, when Factotum's own
  server passes the tool through from Python and the source cannot send data out. It cannot add a tool that writes, to
  any run. It cannot add an outside server's own tools to the assistant he talks to. It cannot add a skill or a plugin
  to that assistant. A skill or plugin could load at most into a reader run, and only if a per-run plugin folder can
  bring in a chosen skill without his own settings loading too (the probe below). The cost: the list tunes what the
  assistant can look up and read, not what it can do or how it behaves.
- (b) Change the start check by an allowlist: the session's Claude process may also list the one built-in tool that
  runs a skill, and may load only the skills he has listed that contain no scripts. The gain: his chosen skills shape
  the assistant he talks to, which is what he asked for. The cost: it loosens the strictest check in the system (two
  tests pin it, `tests/test_runner_kept.py:206`, `217`); a skill is a text of instructions, and a third party's skill
  is someone else's instructions loaded into the one process that reads his mail and can stage changes; and that
  process could no longer pass both isolation flags. The start check would then also have to compare the skills the
  process lists with the ones he allowed, because anything else that loads beside them could be used too. A skill
  with scripts stays out either way, because it needs a shell. This option can be built only if a per-run plugin folder loads without his own settings loading too. If the
  probe shows that it does not, (b) is not available as described and (a) is the only choice until that changes. If
  the probe shows that it does, (b) is available at the cost above.

PROBE RESULT (run 2026-11-22, four headless runs, $0.0145, CLI 2.1.319; the note is `09-probe-skills.md`): a per-run
plugin folder DOES load while his own settings stay out. But a skill in it can be used only when the second isolation
flag (the one that switches skills off) is dropped, and dropping it also lets in the 22 skills that ship with Claude
Code (deep research, schedule, loop and others), not only the one he chose. The model also needs the built-in tool
that runs a skill; with every built-in tool taken away, as the session's Claude process has them today, the skill
stays listed and cannot be used. So (b) is available, at this cost: the start check accepts that one tool, the process
no longer passes the second flag, and the check must compare the skills the process lists with his list and end the
process on any other, the shipped ones included. That last comparison was not tested.

- Recommendation: (a) for the first build, with the Settings entry designed to hold skills. Decide (b) with the
  probe's result in hand, and for skills he wrote himself first. Never a skill in a run that reads the web.
- Whose: this document's own proposal. The facts are T4 §2.7 and the critic's reading of the start check.

**5. Should the assistant keep reading mail, Slack and recordings itself?**

- (a) As today: natural ("what did her mail say"), and it holds private text and others' text together.
- (b) Through a reader with no tool that changes anything, like the web: stricter, slower, a larger build.
- Recommendation: (a) for the first build, because its only ways out are the two gates (rule I3). This leaves mail,
  Slack and recordings looser than the web and Claude Context; that is today's behaviour, not a new risk. Look again
  before mail drafting arrives.
- Whose: this document's own proposal. T2 F9 and T4 §2.1 raise the question.

**6. Does a tap, or a task opened on the screen, set the focus for the voice?**

- (a) Yes. A tap that opens a task, or taps a task in the drawn list, sets the focus, and the server says the task by
  name: on that device, and on the listening device if it is another one. A spoken change can act only after that
  (W10). This is what R10 needs. It costs a short spoken line on each such tap during a session; a task name runs 4 to
  5 s (T1 F11).
- (b) No. Only the voice sets the voice's focus. Nothing is said on a tap. He taps a task, says "done", and is told
  nothing is in focus. R10 does not hold.
- A third way, a tap that sets the focus silently, is not offered. With one live session across devices, a tap at the
  desk would move the focus for the phone on the counter without a word, and "done" would land on a task the listener
  never heard.
- Recommendation: (a), under rule W10. The rule stands whichever he chooses.
- Whose: T7 option 1 picks the tap; the said-first rule is the critic's; T3 asks (its question 6).

**7. What does "on the go" mean in the first build?**

- (a) The page: screen on, phone out. Proven; never works in a pocket.
- (b) Also the Claude app: perhaps a pocket, but its model rephrases, it counts against the plan, and that route is
  outside the injection boundary and the focus rules (§5.4).
- (c) A native app: Factotum's own voice in a pocket; a Mac, a paid account, an iOS project.
- Recommendation: (a), with the core callable without the page; decide (b) after five short phone tests (§8).
- Whose: T6 option A.

**8. What do "most important" and "overdue" mean, who is offered, and what is "due in the next week"?**

- Important: the Top list then the score; the score only; or Today's page order.
- Overdue: firm dates only, or soft ones too.
- Offered or not: tasks that wait on a person, tasks that wait on another task, tasks set for Later.
- "Due in the next week": only dates inside the window, or tasks already overdue as well.
- Recommendation: the Top list, then the score (T1, T3). Overdue is firm dates, with slipped soft dates counted in a
  second clause ("and two soft dates have passed"). Leave out Later and anything waiting on a person or a task, and
  say how many were left out. For a window, say the overdue ones first, as their own clause ("Two are overdue. Seven
  more are due by next Sunday"), because what is already late is part of what he must have done.
- Whose: the order is T1's and T3's. The clauses, the leaving out and the overdue-first answer are this document's own
  proposals.

**9. Machines.**

- Which machines; reached how; which folders; the most each may do (plan only, edits, auto).
- "Anywhere" as a pool of his own machines, or also the cloud (code and prompt leave his machines; repositories must
  be pushed).
- The key: each machine needs one entry that lets Factotum's key run only the wrapper command (N9). That is a setup
  step on every machine he adds. Without it the key is a shell on every machine for whoever controls the Factotum
  process.
- Recommendation: a pool of his own machines, `claude -p` detached, in a worktree, never pushing to main, with a spend
  cap, and the restricted key on each. A plan first is the cautious default mode.
- Whose: T5 options A and B for the pool and the route. The restricted key is the critic's. The default mode is this
  document's own proposal.

**10. How is a hand-off confirmed?**

- (a) On the screen only: a tap, through the route only the page uses (H13).
- (b) Later, also by a spoken yes: only when the card carries no mark of outside text (H11), only on a machine marked
  for it, and only through the fast path as his own word.
- Recommendation: (a) now, as R3 describes. Build the token's binding so (b) can be switched on.
- Whose: T7 option 2 for (a); T5 option C for (b); the limits on (b) are the critic's.

**11. May a web finding be staged as a note by voice?**

- (a) Yes. The server builds the note from the finding's fixed fields, with the host and the date. It is staged, not
  applied; it is read back with the task's name; "undo" takes it away; Apply is still his.
- (b) No. A note from the web needs a look on the screen first: it can be staged only from the card. By ear he can
  only keep the card. This is safer against a false finding becoming lasting text on a task. It sets R1 aside for
  this one thing.
- Recommendation: (a).
- Whose: this document's own proposal. T4 asks (its question 4).

**12. May a finding's words go into a hand-off prompt?**

- (a) Never. A prompt holds only his words, the task and the repository. He retypes any fact he wants in it.
- (b) Yes, only inside the marked data section (H8). The card then carries the mark (H11), the confirmation shows it,
  and such a card can never be sent by voice.
- Recommendation: (b).
- Whose: this document's own proposal. T4 asks (its question 8) and describes the guard (T4 §2.5 item 5).

**13. Where may a web lookup read?**

- (a) Search only. The reader gets a search provider's summary and its links, not whole pages. Proven by the probe,
  about 3 cents and 8 to 16 s. Some questions will get a thinner answer.
- (b) Also fetching whole pages, from any site or only from hosts on a list he keeps. Richer. Unproven in a headless
  run (§8). A fetched address is a stronger way out than a search, because it can name any host, and whole pages are
  more of others' text (T4 table).
- Recommendation: (a) in the first build; run the fetch probe; if he then wants (b), start with a list of hosts.
- Whose: T4 kept to search only. The list of hosts is this document's own proposal; T4 asks (its question 2).

**14. A task added by voice.**

- (a) Exists at once, read back, undo takes it away. (b) Staged until Apply. (c) A card to accept.
- Recommendation: (a) for his own dictated words, (c) when the model composed it. The name is kept as heard.
- Whose: T1 option 4 and T3 §7.

**15. Does "keep" in a clean-up walk count as reviewing?**

- Yes: it stamps the task, which changes what Review offers and what may fade.
- No: the walk only moves on.
- Recommendation: no. In a walk, "next" moves on and stamps nothing; only Review reviews.
- Whose: this document's own proposal. T3 F8 raises it.

**16. Does the assistant ever speak first?**

Saying a lookup's answer when it comes back is not speaking first: he asked for it.

- (a) Never unprompted.
- (b) One line when a session starts ("Three due today, one overdue").
- (c) Also reminders and nudges by voice during a session.
- Recommendation: (a) in the first build. In the one field study found, wrong reminders and reminders for things
  already done were the top complaints (T7 F11).
- Whose: T7 ("leave out"); T7 asks (its question 8).

**17. Changing a task found by name.**

- Must it be read out first? Is a close always asked?
- Recommendation: yes to both. They are rules W2 and W5.
- Whose: T3 §4.

**18. Where is an exchange off Review kept?**

- Only the strip; the Chat tab; a new place.
- Recommendation: the strip for the last few turns; the whole session as one thread in Chat.
- Whose: T7 option 3 for the strip. The Chat thread is this document's own proposal.

### 7.2 Can default: the recommendation will be taken unless he says otherwise

| # | Decision | Recommendation | Whose |
|---|---|---|---|
| 19 | Minutes for sizes, and tasks with no size. | A map in config: XS 15 minutes, S 60, as the recording prompt already reads them (T2 F8). For ten minutes, XS only. Unsized tasks are not offered, but their count is said. | The map is T2's finding; the rest is this document's own. |
| 20 | When a lookup's answer is said, and which model reads. | Said at once if back within about 8 s, else at the next pause, and always kept as a card. Sonnet reads. | T4 options. |
| 21 | Claude Context in detail. | Search and read tools only; transcripts from every synced machine; no write tool ever. | T4 §2.7. |
| 22 | When a hand-off finishes. | Suggest closing or updating the task on Review; never close it. Say the result only when asked. | This document's own; T5 asks (questions 6, 7). |
| 23 | Budgets. | Keep $1.00 a session until a real session is measured. Cap a lookup near the probe's $0.15 ceiling. A cap per hand-off, set per machine. | T2 for the session cap, T5 for a cap per hand-off; the lookup cap is this document's own. |
| 24 | How lists and replies sound. | Three names before "and N more". Short replies. The source named in a few words every time. | T1 F11, T7 F3, F4. |
| 25 | Session habits. | Two minutes of silence before a pause, as today. Each session starts clean. One live session across devices, as today. Any tap on a task control stops the voice, as today. | Today's behaviour; "start clean" is this document's own. |
| 26 | The words. | "Accept" and "discard" for a card just said. The fast path's table as in §2.1.1, tuned from what he really says in the first weeks. | This document's own. |

---

## 8. What only a probe or his phone can settle

### On the machine (each small; paid ones need a stated ceiling)

| Question | Why it matters | Report |
|---|---|---|
| How many tasks are open, how many carry a size, and is the project in his example a configured one? A read-only count. | Whether the 400-row cut bites; whether "ten minutes" has anything to stand on; how ask 3 resolves. | T1 §8, T2 §6, T3 §10 |
| What a general assistant turn costs and how long it takes with the view tool, and with a pick on top. | Review aloud's turns cost $0.014 to $0.054 with a different prompt. The waits in §3 for the model path rest on Review aloud's figure. | T2 §6 |
| Does page fetching work in a headless run with only the web tools listed? Is the search fee inside the reported cost? What happens when the budget is crossed mid-search? What does a real multi-page lookup cost? | Decides search-only or search-and-fetch (§7 decision 13), and whether Usage tells the truth. | T4 §6 |
| Does a per-run plugin folder load skills under Factotum's isolation flags? | Decides whether skills and plugins can be put on the list at all, and whether option (b) of §7 decision 4 exists. Its result is recorded there. | T4 §6 |
| Can a headless run reach his Claude Context server, with what sign-in; can that server issue a read-only token; where is it hosted? How long does a Claude Context reader run take, and what does it cost? | Decides how O7 is built, and what option (a) of §7 decision 2 costs him in waiting. | T4 §6, T5 question 6 |
| Does a detached `claude -p` outlive its SSH session, and a restart of the Factotum service? Is the target folder trusted and the login fresh? Does a forced command on the key carry the prompt file, folder and mode cleanly? | Decides the launch route's exact form and the wrapper's. | T5 §6; the critic |
| How does the ear write a spoken task number ("four twelve"), and his project and people names? First with a synthetic voice, then his. | Decides how far a spoken name or number can be trusted, and which aliases the fast path needs for his projects. | T3 F4, T1 §8 |

### On his phone

| Test | Decides | Report |
|---|---|---|
| Claude app voice mode: lock the phone mid-answer. Does it keep talking and listening? The same in CarPlay with a Factotum question. | Whether the Claude app is a pocket route. | T6 §5 |
| A Safari tab (not the installed app), locked for two minutes: does the microphone stay live? | Whether a tab beats the installed app. | T6 §5 |
| A Siri shortcut that dictates, posts and speaks, run with the phone locked. | Whether the shortcut door is worth building. | T6 §5 |
| Review aloud's field checklist, items 8, 8b, 9, 10, 10b. | Earbud presses, and much of the page route. | T6 §5 |
| At the counter, with kitchen noise: can he stop it mid-sentence with a tap, given it does not listen while it speaks? Does another voice in the room get taken as his? | Whether half-duplex is livable there. | T7 §6, T1 table |
| The strip at 390 px: is the focus readable in one glance? | The strip's design. | T7 F6 |
| A week of real use: does a read-out before each change feel right or slow? Does a yes before each lookup, and a spoken line on each tap, feel right or tiring? What does he actually say? | The confirmation table; decisions 3 and 6; the fast path's table. The 62-utterance catalogue is constructed, not recorded. | T3 §10, T1 §8 |
