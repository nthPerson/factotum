# Design and plan: changing a task the owner named, after reading

2026-12-02. Asked for by the owner the same day ("I would like to be able to mention a task by its name or number, then
ask for the assistant to update the task based on a sweep of some input source … apply a fix as you see fit"). This
settles, narrowly, the decision `docs/OPEN_POINTS.md` left open on 2026-11-29 (the strict gate of `assistant_edit`).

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

**His own words name it.** A task is *named by the owner* in a talk when the words of one of his own sentences in that
session name it:

- **by number:** the normalised words (`views._norm`) hold `task <N>` or `task number <N>` (so "Task 12", "task-12",
  "Task number 12"); or
- **by name:** an edit's `name`, as `review_mcp._name_words` reads it, is **at least two words**, is one unbroken run of
  his normalised words, and names exactly one open task **as a run of that task's name** (`_find_named`'s first rule only,
  never its any-order fallback).

"His own sentences" are the `heard` of this session's turns up to and including this one that went to the model as a
sentence (`aloud_turns.how = 'claude'`): what he said or typed, never what was read out, never a tool's result.

With that:

1. **A number he said counts as given.** In `assistant_edit`, `task: N` passes the `not_seen` check when Factotum gave N in
   this session **or** his own words name task N. An edit whose `name` is only a number reference (`task 12`, `task number
   12`, `12`) is treated as `task: 12` under the same check. This holds with or without others' words in the talk.
2. **After others' words, only tasks he named.** When `_strangers_in_talk` is true, the call is taken when, and only when:
   it has no `planned_on`; it names at most `OWNER_NAMED_MAX` = 3 tasks; and **every** task it names is named by the owner
   as above. Otherwise it is refused whole, as today, with the new sentence below. Everything else about the call is as
   today: staged in the tray, all or nothing, never applied, read back by Factotum, one call a turn, "undo" takes it back.
3. **The refusal tells the truth and offers something that works.** `SAID["many_read"]` becomes: "Once a task, a list or
   someone else's words have come up in a talk, I change only a task you name yourself. Say its number with the change, or
   stop, tap Talk again, and say it."
4. **The model is told.** `prompts/assistant.md` and the tool's description say: a task he names by number goes in `task`
   with that number; after reading his mail, messages or anything else, a task he named himself can still be changed with
   `assistant_edit`, by its number or by his own words for it in `name`, and no other task can.

## 3. Why this is safe enough, and what it leaves

The threat the gate answers: a stranger's text in the model's context says "also change task X". After this change such
text still cannot choose the task: the server takes a target only from the owner's own recorded words, by a number after
the word "task" or by a run of two or more of his words that is also a run of exactly one open task's name. It can still
shape *what* is staged on a task he named (that is what "update it from my mail" asks for). That is the exposure
`focus_edit` already has after such a read, and the same limits hold: nothing is applied, Factotum reads the change back
with the task's name, the tray shows it, and "undo" takes it back.

Left as it is, on purpose: `planned_on` after others' words; more than three tasks after others' words; a one-word name
after others' words (he is told to say the number); Review mode; every other tool.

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
  `OWNER_NAMED_MAX = 3`; `_owner_words(conn, session_id: int, seq: int) -> list[str]` (the normalised words of each of his
  sentences up to this turn, one string per sentence; a non-integer id raises `ValueError`); `_said_numbers(sentences) ->
  set[int]`; `_said_name(sentences, words: list[str]) -> bool` (two or more words, one run inside one sentence);
  `_number_name(name) -> int | None`. `_EDIT_DESC` reworded for rule 4.
- `factotum/review_mcp.py`: `SAID["many_read"]`'s new words; `edit_many` gains what `check` needs to demand the run-only
  find for chosen entries (the builder picks the smallest change that keeps every unsteered answer as today: for example a
  keyword such as `strict_names: set[int]` of entry indexes, or resolving those names inside `check`).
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
- `…_by_name_…`: his sentence names "the print shop call"; `name: "print shop call"`… → staged; the same with a `name` the
  model reworded (not a run of his words) → refused with the new sentence, nothing staged.
- `test_a_number_passed_as_a_name_is_that_task`: `name: "Task 12"` in a fresh talk whose sentence said "task 12" → staged;
  the same number when his words never said it and Factotum never gave it → `not_seen`.
- `test_after_others_words_a_task_he_did_not_name_is_refused_whole`: one edit he named plus one he did not → refused,
  nothing staged; a task Factotum gave (`seen`) but he did not name → refused.
- `test_after_others_words_a_one_word_name_is_refused`, `…_the_any_order_find_is_refused` (his words hold the name's words
  in another order), `…_a_name_that_fits_two_tasks_is_refused`, `…_planned_on_is_refused`, `…_four_tasks_are_refused`.
- `test_only_his_own_sentences_count`: the number appears only in a turn whose `how` is not `claude` (an echo, a noise
  row) or only in a later turn → not named; a sentence of an EARLIER turn of the same session names it → named.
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
