# Design and plan: changing a task the owner named, after reading

2026-12-02. Asked for by the owner the same day ("I would like to be able to mention a task by its name or number, then
ask for the assistant to update the task based on a sweep of some input source … apply a fix as you see fit"). This
settles, narrowly, the decision `docs/OPEN_POINTS.md` left open on 2026-11-29 (the strict gate of `assistant_edit`).

Status: sections 1 to 6 built and released on 2026-12-02 (15:41 PST, pinned to 5b63cd7). As released then, after others'
words a task is taken by its NUMBER only; naming it by its name after reading was built, found unsafe three times and
removed (section 3). Section 7 (2026-12-11, at the owner's order of 2026-12-10) closes both of section 3's open points: the
target fixed by the server before anything is read, which lets him name the task by its name in the sentence that asks
for the reading, and the app's own voice. Section 7 is built and not yet released (SETUP §18 "This release: the December
backlog round").

Names in the examples are made up: **Task-12** "Call with the print shop".

## 1. What went wrong

In Talk (Assist mode) the owner said, as the first sentence of a fresh talk, "Task 12 has changed. Read my email and update
the task as you see fit." The model read the task in full (`task_get`), read the mail thread, and called `assistant_edit`.
The tool refused with `review_mcp.SAID["many_read"]`: "I can change tasks by name only at the start of a talk, before a task,
a list or someone else's words come up. Close what is open, stop, tap Talk again, and say the change." A fresh talk fails the
same way, every time, because the mail has to be read before the change can be known. Seen twice in `aloud_turns` on
2026-12-02 (two sessions, the same sentence, the same refusal; `assistant_read` shows the task read with `strangers = 1` and
five mail reads before the call).

Two faults:

1. **The others'-words gate refuses the one task the owner named himself.** `mcp_server.assistant_edit`'s `check(w)` refuses
   every call once `_strangers_in_talk` is true (assistant.md, "The others'-words gate"). The gate exists so that text a
   stranger wrote (a mail, a web page) cannot steer the model into changing tasks. But a task the owner named in his own
   words was chosen by him, not by the stranger's text.
2. **A task named by its number is not found.** The prompt tells the model to pass his words in `name`;
   `review_mcp._name_words("Task 12")` gives `["task", "12"]`, which `_find_named` looks for in task *names*, so the answer
   is `many_noname`. And `task: 12` is refused as `not_seen` unless Factotum handed that number to the model earlier in the
   session (`focus.seen_of`), which his saying it does not do.

## 2. The rule

**The number his own sentence says.** A task is *named by the owner* only by its NUMBER in THIS turn's own sentence: the
`heard` of the Claude turn's own row (`aloud_turns` at this session and this seq), and only when that row's `how` is
`'claude'` (what he said or typed and was handed to the model; never what was read out, never a tool's result). No earlier
turn counts. His RAW words, lower-cased, hold "task", then only spaces or ONE hyphen, an optional "number", an optional "#",
then one to nine ASCII digits standing alone (so "Task 12", "task-12", "Task #12", "task number 12", "Task 12.",
"(task 12)"; never "the task. 12 more", "task, 12", "task 12.5", "task 120" for 12, "subtask 12", "task 0"). A task is never
named by its NAME after others' words: an entry by `name` (words) refuses the whole call.

With that:

1. **A number he said counts as given.** In `assistant_edit`, `task: N` passes the `not_seen` check when Factotum gave N in
   this session **or** this turn's sentence names task N by number. An edit whose `name` is only a number reference (`task 12`, `task number
   12`, `12`) is treated as `task: 12` under the same check. This holds with or without others' words in the talk.
2. **After others' words, only tasks whose number he said.** When `_strangers_in_talk` is true, the call is taken when, and
   only when: it has no `planned_on`; it names at most `OWNER_NAMED_MAX` = 3 tasks; and **every** entry is a `task` (or a
   number-only `name` turned into one) whose number his sentence of this turn says, as above; any entry by `name` refuses it. Otherwise it is refused whole, as today, with the new sentence below. Everything else about the call is as
   today: staged in the tray, all or nothing, never applied, read back by Factotum, one call a turn, "undo" takes it back.
3. **The refusal tells the truth and offers something that works.** `SAID["many_read"]` becomes: "Once a task, a list or
   someone else's words have come up in a talk, I change only a task whose number you say in the same sentence. Say its
   number with the change, or stop, tap Talk again, and say it."
4. **The model is told.** `prompts/assistant.md` and the tool's description say: a task he names by number goes in `task`
   with that number; after reading his mail, messages or anything else, `assistant_edit` takes only a task whose number he
   said in the same sentence; when he named it by its name, the model asks him in one sentence to say the task's number
   with the change.

## 3. Why this is safe enough, and what it leaves

The threat the gate answers: a stranger's text in the model's context says "also change task X". After this change such
text still cannot choose the task: the server takes a target only from the owner's own recorded words of the same
sentence, by a number after the word "task". It can still
shape *what* is staged on a task he named (that is what "update it from my mail" asks for). That is the exposure
`focus_edit` already has after such a read, and the same limits hold: nothing is applied, Factotum reads the change back
with the task's name, the tray shows it, and "undo" takes it back.

Tightened on 2026-12-02 after an automatic security review of the first build: a part of a name and an earlier sentence no longer name a task after others' words.
A second review found a trailing generic word taken off a task's name (an open task "Update the project" was taken for his
"update the task") and a number read across punctuation ("the task. 12 more" named 12; the number is now read from his raw
words). A third review found a name matching across punctuation.
Changed on 2026-12-02 after three security findings on matching a name inside his sentence: after others' words a task is taken by its number only.
What remained on 2026-12-02: the app's own voice heard back as a new sentence could say a task's number (the echo guard
was the only defence). Closed on 2026-12-11 by section 7: a spoken number counts after others' words only when the sentence
was typed or began clear of the app's last clip.

Left as it is, on purpose: `planned_on` after others' words; more than three tasks after others' words; any name after
others' words (he is told to say the number; since 2026-12-11 a name he says in the sentence that asks for the reading,
before anything was read, is fixed by `assistant_target`: section 7); Review mode; every other tool.

## 4. What must not change

- A call with no others' words in the talk: every answer as today, except that a number he said is now found.
- `focus_edit`, Review mode, the review tools, `turns.py`, the frozen files and both recordings: untouched.
- The gate fails closed as before: an unreadable record refuses; his words that cannot be read name nothing.
- No new table, column or setting. No paid run kind.

## 5. The build (one task; tier: risky, guards what is written and is a security gate)

Branch `named-after-read` in `.worktrees/named-after-read`. Tests from the worktree root with
`/home/robert/factotum/.venv/bin/pytest <files>`; never the whole suite (the controller runs it once).

**Files**
- `factotum/mcp_server.py`: `assistant_edit` and its `check(w)`; new helpers beside `_strangers_in_talk`:
  `OWNER_NAMED_MAX = 3`; `_owner_words(conn, session_id: int, seq: int) -> list[str]` (as built: his words of
  this turn's own sentence AS WRITTEN, not normalised, a list of one string or none; a non-integer id raises `ValueError`);
  `_said_numbers(sentences) -> set[int]` (on the raw words); `_number_name(name) -> int | None`; `_numbers_as_tasks(args)`;
  `_owner_numbered(args, said) -> bool` (as built in the end: no `planned_on`, one to three entries, every entry a `task`
  whose number is in `said`). `_EDIT_DESC` reworded for rule 4.
- `factotum/review_mcp.py`: `SAID["many_read"]`'s new words only (as built in the end: `edit_many`, `_find_named` and
  `_name_words` are as at 8add867, pinned by a test; the name-matching helpers of the first builds were removed).
- `prompts/assistant.md`: the lines on naming a task.
- `tests/test_assistant_edit_named.py` (new), modelled on `tests/test_assistant_edit.py` (its `adb`, `turn_on`, `edit`,
  `_read_row`, `next_turn` helpers and the `how` cases of `test_a_strangers_words_earlier_in_the_talk_…`).
- Existing tests that pin the old sentence or the old prompt lines (`MANY_READ`, `NEW_SAID`, `NEW_RULES`, `REQUIRED`, a
  description pin) move on purpose; list each. Any other failing test is a finding.
- Documents (Edit / Write tool only): `docs/conventions/assistant.md` (rewrite the parts of the `assistant_edit` bullet
  that this changes, and add the rule with its tests), `docs/OPEN_POINTS.md` (the open decision is settled this far; what
  stays open: a focus or list of his own tasks still closes the gate for other tasks), `SPEC.md` where `assistant_edit`'s
  limits are described, `docs/HISTORY.md` (one entry), `docs/CODEMAP.md`, `docs/SETUP.md` §18 (this release: no migration,
  no setting; a paid check named below; the guarded line; back-out), `CLAUDE.md` untouched.

**Tests to write first** (each with a made-up world; a "steered" talk is one where a mail read was recorded, as the
existing gate tests make one):

- `test_the_owners_sentence_that_names_the_task_by_number_is_changed_after_a_mail_read`: his sentence "Task 12 has changed.
  Read my email and update the task as you see fit."; a `task_get` read with `strangers = 1` and a mail read recorded; then
  `edits: [{task: 12, changes: {due: …}}]` → `staged`, one tray row on task 12, the read-back names the task. (This is the
  owner's case; it must FAIL before the change with `many_read`.)
- `…_by_name_…` (as built in the end): after others' words even the task's exact whole name standing in his sentence →
  refused whole, nothing staged; the three security findings' cases ("check my email", "update the", "mail update") →
  refused whole; a number-only `name` for a number he said → staged, for one he did not say → refused.
- `test_a_number_passed_as_a_name_is_that_task`: `name: "Task 12"` in a fresh talk whose sentence said "task 12" → staged;
  the same number when his words never said it and Factotum never gave it → `not_seen`.
- `test_after_others_words_a_task_he_did_not_name_is_refused_whole`: one edit he named plus one he did not → refused,
  nothing staged; a task Factotum gave (`seen`) but he did not name → refused.
- `test_after_others_words_a_one_word_name_is_refused`, `…_the_any_order_find_is_refused` (his words hold the name's words
  in another order), `…_a_name_that_fits_two_tasks_is_refused`, `…_planned_on_is_refused`, `…_four_tasks_are_refused`.
- `test_only_his_own_sentences_count`: the number appears only in a turn whose `how` is not `claude` (an echo, a noise
  row) or only in a later turn → not named; as tightened, a sentence of an EARLIER turn of the same session → not named
  either (refused after others' words, `not_seen` without them unless Factotum gave it).
- `test_a_number_inside_another_word_or_without_task_is_not_a_naming`: "I have 12 things", "task 120" for task 12.
- `test_the_gate_still_fails_closed`: `_strangers_in_talk` raising → refused; `_owner_words` raising → nothing named.
- `test_without_others_words_every_answer_is_as_before`: the existing happy cases' answers equal literals captured before
  the change.
- `test_the_new_sentence_passes_the_spoken_checks` and the forbidden-words tables.

**Then** implement, run `tests/test_assistant_edit_named.py tests/test_assistant_edit.py tests/test_assist_assistant.py
tests/test_aloud_assistant.py tests/test_assist_api.py tests/test_review_walk_parity.py tests/test_review_said.py
tests/test_stage3_review_tools.py` and the forbidden-words files, write the documents, commit (message ends with the
project's trailer).

## 6. After the build (the controller)

- One review by a fresh reviewer who reads the diff as an attacker (can a stranger's text now choose a task, or get a change
  applied, or widen the door some other way?), one fix round.
- The whole suite once on the final head.
- **One paid check, ceiling $0.60, on a backup-API copy of the database, with the worktree's code:** the owner's own
  sentence through the real model (`python -m factotum assistant "<the sentence>" --db COPY --sentences --ceiling 0.60`),
  expecting a staged change on the named task and nothing applied; the copy's tray and the task's row read afterwards. It
  reads the owner's mail through the mail tools and writes nowhere but the copy.
- The release: the guarded merge and restart of SETUP §18, pinned to the reviewed commit.

## 7. The target fixed before reading, and the app's own voice (2026-12-11)

Ordered by the owner on 2026-12-10, closing section 3's two open points ((a) naming a task by its name after reading, (b)
the app's own voice). Built on branch `bl-gate`, merged into `backlog-dec`; one independent security review (verdict: ship
after fixes) found two things, both fixed in one round: F1, the target itself was not held to the voice rule, and F2, a
number Factotum had merely given the model could be fixed without his saying it.

**The rule, as built.**

1. **`assistant_target` fixes the tasks before anything is read** (`mcp_server.assistant_target`; Assist mode only, under the
   same file-only switch `assistant.edit_named`; `EDIT_TOOLS = ("assistant_target", "assistant_edit")`). When the owner names
   a task, by its name or its number, in a sentence whose change needs something read first ("Read my mail and update the
   print shop task from it"), the model calls it FIRST, before any other tool, with one to three entries, each `{name}`
   (his words) or `{task}` (a number). Inside one write behind the aloud guard it is taken only while nothing others wrote
   is in the talk (`_strangers_in_talk` false; an unreadable record refuses), and only when this turn's sentence is clear of
   the app's own voice (rule 3), for an entry by name and by number alike; otherwise it is refused and nothing is fixed. An
   entry by number counts only when this turn's sentence says that number (a number the session was merely given does not
   suffice here). The SERVER finds each name among the open tasks as applied, exactly as `assistant_edit` finds a name
   (`review_mcp._name_words`, `_find_named`): none, more than one, a task twice or a task not open refuses the whole call.
   It changes nothing and stages nothing; it writes the ids on THIS turn's own row, `aloud_turns.target_json =
   {"session", "seq", "tasks"}` (only while NULL: one call a turn), and answers the numbers only. Its refusals are told to
   the model, never spoken (after the fix round also `target_unclear`, the sentence may have been the app's own voice, and
   `target_unsaid`, a number his sentence does not say).
2. **After others' words, a fixed task counts only in its own turn.** `assistant_edit` takes the call when every entry is a
   `task` that `_fixed_of` reads from this turn's own record (exactly that shape, this session, this seq, one to three
   distinct whole numbers; anything else is nothing fixed), or whose number this turn's sentence says when that sentence is
   clear of the app's voice; still no `planned_on`, at most three, never by `name`. The next turn starts with nothing fixed.
3. **A spoken number counts only clear of the app's voice.** The additive column `aloud_turns.clear_of_app` is written when
   a turn opens in a session that may leave Review (`session.clear_of_app(by, after_ms, fresh)`): a typed sentence is 1; a
   spoken one is 1 when it began at least `NAMED_CLEAR_MS` (3000 ms) after the app's last clip ended (`after_ms`, which the
   page already sends once a clip has ended; it is half duplex), or, with no `after_ms`, when it is the first sentence of a
   fresh talk that has played nothing (Assist mode, no walk, list or pending walk, nothing read, no earlier turn);
   everything else is 0. A Review-only session's turn keeps a NULL, read as not clear (`_owner_clear` takes exactly 1, on the
   turn's own row whose `how` is `claude`). When only this rule kept a call of `assistant_edit` out, Factotum says "I could
   not be sure that sentence was yours and not my own voice, so nothing was staged. Say it again in a moment, or type it."
   (`SAID["many_unclear"]`).

**Why it is sound.** The threat is the same as section 3's: a stranger's text in the model's context choosing a task. (i) The
name is found by the server, from the model's call, while nothing a stranger wrote can be in the model's context: the
others'-words gate is checked inside the same write that records the target, so a read that lands first refuses it, and a
read recorded after it cannot reach back into a turn already fixed. (ii) A fixed target counts only in its own turn (same
session, same seq, the record's exact shape), so it cannot be carried into a later turn whose context holds a stranger's
text, nor widened (the record is written once, by that tool alone). (iii) A spoken number counts only clear of the app's
voice, so the app's own reading of a mail heard back by the microphone cannot name a task; the target itself is held to
the same rule, so an echoed sentence cannot fix a task through it either. Everything else is as section 3: nothing is
applied, the change is read back with each task's name, the tray shows it, "undo" takes it back.

**The accepted exposure.** With nothing read yet the model may fix up to three tasks by name that the owner did not
literally name; a later read can then only choose among those and shape what is staged on them, which is staged only,
read back with each task's name and undoable. Before this tool the same model could already change those tasks by name
while nothing had been read. No name is matched against his sentence, on purpose: that path was removed on 2026-12-02 after
three findings (section 3).

**What stays open** (`docs/OPEN_POINTS.md`, "The December backlog round"): a focus or a list of his own tasks still closes
the gate for every other task; a task named by its name after something was read in an EARLIER turn still needs its
number; `planned_on` and a fourth task stay refused after others' words; "task twelve" in words names nothing; a spoken turn
with no timing after a clip that was cut short, or after a noise turn, counts as not clear (he says it again, or types it);
whether the real model calls `assistant_target` FIRST is unverified until the paid check of section 6 is run on the new
code.

**Tests:** `tests/test_assistant_target.py`; pins moved on purpose in `tests/test_assistant_edit.py`,
`test_holding_cards.py`, `test_aloud_session.py`, `test_handoff_draft.py`, `test_handoff_surfaces.py`,
`test_stats_voice_model.py`, `test_lookups.py` and `test_mcp_aloud.py`. Conventions: `docs/conventions/assistant.md`, "The
target fixed before reading, and the app's own voice".
