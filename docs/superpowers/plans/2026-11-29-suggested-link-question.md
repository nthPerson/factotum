# The Suggested Link's Question on Review: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Review card with an unanswered suggested link asks the link's question first, on the page and by voice, offers both directions of a link whose kind is not known, and says truthfully what Keep does.

**Architecture:** The decision rule gains two answers (`has_step`, `frees`) and `review_pass.options` reorders a kind-`any` suggestion's options into Link…, Not related and five "ways". The spoken card, the matcher and `review_mcp` are changed only for a kind-`any` suggestion; the page moves and rewords the link block for every kind. `turns.py`, `walk.py`, the frozen files and both recordings are untouched.

**Tech Stack:** Python 3 (FastAPI, SQLite), one-function `factotum/web/app.js`, pytest, node for page tests.

**Spec:** `docs/superpowers/specs/2026-11-29-suggested-link-question-design.md` (read it whole before a task; this plan argues from it).

## Global Constraints

- Work only in the worktree `/home/robert/factotum/.worktrees/link-question` (branch `link-question`, cut from `main` at `bdeabbc` or later). Never commit to `main`, never touch `/home/robert/factotum/data/`, never restart or signal the service, never run `python -m factotum …` except where a step names it.
- Tests: from the worktree root, `/home/robert/factotum/.venv/bin/pytest <files>` (a plain run, no `-n`). Never run the whole suite from a task: the controller runs it once at the end. First check, once per task: `/home/robert/factotum/.venv/bin/python -c "import factotum; print(factotum.__file__)"` prints a path inside the worktree.
- Never edit: `factotum/aloud/turns.py`, `factotum/walk.py`, anything under `tests/golden/`, `tests/frozen/`, `tests/js/`, `tests/review_parity.py`, `tests/review_said.py`. `tests/test_review_walk_parity.py`, `tests/test_review_said.py` and `tests/test_golden_rerecording.py` must pass **unedited** after every task. If one fails, stop and report: do not re-record, do not edit it.
- The options of a `part_of`, `waits_on` or `same_as` suggestion stay identical key for key (no added key, no changed label, kind or order). An item with no suggested link answers every route and tool, and is drawn and said, exactly as before.
- Keep stages exactly what it stages today, on every card.
- The words "blocked" and "dependency" appear in no string a user or a model reads. Every new fixed sentence goes in the table named for it (`spoken.TEMPLATES`, `review_mcp.SAID`, `review_pass.WORDS`, `match` tables); page strings in `app.js`.
- A task's name is other people's text: `esc()` on the page, `spoken`'s own helpers (`short`, `_name_of`) in speech. Never matched by the matcher.
- `app.js` is one function: no `const` used above its line, no code after a `//` comment on a line; new page code outside the frozen voice controller, each function under its own `// ` line, never reading `aloud.`.
- No `#` comment inside a continued line. Documents and any text with backticks or `$( )` are written with the Write or Edit tool, never an unquoted heredoc or a double-quoted `echo`.
- Fixtures use made-up task names. No real task text, person, address or host name in a test, a document or a report.
- Commit after each task, message ending with the line `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>`.
- A non-frozen test that pins today's words for a **kind-`any`** option (for example "a step of it" as the `step` option's words) may be updated to the new words; list every such edit in the task's report. A test that fails for any other reason is a finding, not something to edit.

## Review Focus

1. **The second task's card after the first was answered.** One suggestion sits on two cards. After `has_step` on one, the other card's item is `answered`, shows the staged line and no question, and Remove there brings the question back on both. (Tests: Task 1 step 1 `test_either_answer_settles_both_cards`; Task 3 `test_the_other_tasks_card_shows_the_staged_link`.)
2. **A changed mind across tasks.** `step` then `has_step` on the same suggestion: the first row (on the card's task) is deleted when the second (on the other task) is staged; the tray never holds two rows for one `ev`. (Task 1 `test_a_second_way_replaces_the_first_across_tasks`.)
3. **Two suggestions on one card** (one kind `any`, one `part_of`): "yes" is not taken as Link, synonyms are not taken (only the ordinal words are), each Link… toggle opens alone, the question uses the ordinal. (Task 2 `test_two_suggestions_take_only_the_ordinal_words`; Task 3 `test_two_blocks_toggle_alone`.)
4. **The other task went** (closed, merged or the suggestion answered elsewhere) between the draw and the press: `has_step` / `frees` answer `Stale` or `Gone` (409 with the pass) as `step` does, and stage nothing. (Task 1 `test_a_way_on_an_answered_suggestion_is_stale`.)
5. **A way that cannot be written** (the reverse link already exists, or the pair is already linked): it is left out at Apply with the reason the batch gives today, the rest of the tray applies, and the suggestion's fate is whatever today's `step` gives in that case; the new answers must not differ from `step` there. (Task 1 `test_a_reverse_way_that_cannot_be_written_behaves_as_step_does`.)

---

### Task 1: The rule and the options (tier: risky, guards what is written; Opus builder, Opus review)

**Files:**
- Modify: `factotum/review_decide.py` (`OPTIONS["t"]`, `WITH_E`, `LINK_ANSWERS`, the `LINK_ANSWERS` branch of `plan`)
- Modify: `factotum/review_pass.py` (`WORDS`, the `link_suggestions` loop of `options`)
- Test: `tests/test_link_question_rule.py` (create). Model its world on `tests/test_review_decide.py` (its fixture that seeds `s_out`, `s_in`, `s_same`, `s_any` suggestions) and `tests/test_review_pass.py`.

**Interfaces:**
- Produces, answers (decision ids): `has_step:<E>`, `frees:<E>` beside today's `step:<E>`, `waits:<E>`, `same:<E>`, `link:<E>`, `not_related:<E>`.
- Produces, tray rows: `has_step` → `{"task_id": N, "op": "link", "fields": {"kind": "part_of", "other": card}, "label": change_words(c), "ev": E}`; `frees` → the same with `"kind": "waits_on"`; key `stage_key(c)`. `N` is the suggestion's `other`, `card` the item's task id.
- Produces, options of a kind-`any` suggestion, in this order: `_opt(f"link:{E}", WORDS["link_more"], "answer", evidence=E)`, `_opt(f"not_related:{E}", WORDS["not_related"], "answer", evidence=E)`, then `step`, `has_step`, `waits`, `frees`, `same` each as `_opt(f"{name}:{E}", <label>, "way", evidence=E)`; every one carries `staged: True` exactly when today's would. Labels (`review_pass.WORDS`): `link_more` "Link…", `way_step` "This task is a step of Task-{n}", `way_has_step` "Task-{n} is a step of this task", `way_waits` "This task waits on Task-{n}", `way_frees` "Task-{n} waits on this task", `way_same` "They are the same task (merge)" (`{n}` = the other task's id).
- Unchanged: `link:<E>` on kind `any` is still `Refused` by `plan` with today's text.

- [ ] **Step 1: Write the failing tests** in `tests/test_link_question_rule.py`:

```python
def test_has_step_and_frees_stage_the_row_on_the_other_task(...):
    # card 12, other 34, kind-any suggestion E
    # decide "has_step:E" -> exactly one new tray row: task_id 34, op link, fields {kind: part_of, other: 12}, ev E
    # decide "frees:E" on a fresh world -> task_id 34, fields {kind: waits_on, other: 12}, ev E
    # neither row has `decides`

def test_either_answer_settles_both_cards(...):
    # after has_step:E from card 12: the pass's state of t:12 and of t:34 is "answered"

def test_apply_writes_the_link_and_judges_the_suggestion_and_undo_takes_it_back(...):
    # tray.apply -> relations holds 34 part_of 12; evidence E judged "applied"; neither task is on Review for it
    # batches undo -> the relation gone, E unjudged, both items back

def test_a_second_way_replaces_the_first_across_tasks(...):
    # step:E then has_step:E -> one row with ev E, on task 34

def test_not_related_after_a_way_replaces_it(...):
    # has_step:E then not_related:E -> no link row with ev E; key e:E judges dismissed

def test_link_on_kind_any_still_stages_nothing(...):
    # review_decide.Refused, tray unchanged

def test_a_way_on_an_answered_suggestion_is_stale(...):
    # judge E elsewhere, then has_step:E -> review_decide.Stale, tray unchanged

def test_a_reverse_way_that_cannot_be_written_behaves_as_step_does(...):
    # world A: 12 part_of 34 exists, then step:E from card 34's side... build the two mirrored worlds so that
    # `step` on one and `has_step` on the other ask for the SAME link; assert the Apply results are equal
    # (applied / left out, the reason text, the evidence's verdict)

def test_options_of_a_kind_any_suggestion(...):
    # ids in order: [..., "link:E", "not_related:E", "step:E", "has_step:E", "waits:E", "frees:E", "same:E", "pin", "longterm"]
    # kinds: answer, answer, way x5; labels exactly the WORDS above with the other's id

def test_options_of_the_other_kinds_are_todays(...):
    # part_of out, part_of in, waits_on, same_as: the option dicts equal the literal dicts today's code gives
    # (write the literals out; do not compute them from the code under test)

def test_an_item_with_no_suggestion_has_todays_options(...):
```

- [ ] **Step 2: Run them, see them fail.** `/home/robert/factotum/.venv/bin/pytest tests/test_link_question_rule.py` → failures naming `has_step` / the option order.
- [ ] **Step 3: Implement.** In `review_decide`: add `has_step`, `frees` to `OPTIONS["t"]`, `WITH_E`, `LINK_ANSWERS`; in `plan`'s branch build their change as the table above (the existing `link` with `dir == "in"` is the model: the row is on `N`). In `review_pass`: the `WORDS` entries and the kind-`any` arm of the loop. Then `grep -n '"answer"' factotum/*.py factotum/aloud/*.py` and `grep -n "kind === 'answer'\|\.kind ===" factotum/web/app.js`: every reader of an option's `kind` must treat `way` as it treats `answer` unless Task 2 or 3 says otherwise; list what you found in the report (change only Python readers here; page readers are Task 3's).
- [ ] **Step 4: Run.** `/home/robert/factotum/.venv/bin/pytest tests/test_link_question_rule.py tests/test_review_decide.py tests/test_review_pass.py tests/test_review_groups.py tests/test_recommend.py tests/test_review_walk_parity.py tests/test_review_said.py tests/test_golden_rerecording.py tests/test_stage3_review_tools.py tests/test_spoken.py tests/test_aloud_match.py` → all pass (see Global Constraints for a failing kind-`any` word pin).
- [ ] **Step 5: Commit** (`git add` the three files; message: what changed and why, one sentence, then the trailer).

---

### Task 2: The spoken card, hearing, and the review tools (tier: risky, said aloud; Opus builder, Opus review)

**Files:**
- Modify: `factotum/spoken.py` (`TEMPLATES`, `_question`, the change-in-words helper near the `c_` templates)
- Modify: `factotum/aloud/match.py` (a name-keyed table for link answers, the hits loop, the plain-yes rule)
- Modify: `factotum/review_mcp.py` (`SAID`, `decide`, `_step_phrase`, `_q_step`'s map)
- Modify: `factotum/aloud/guide.py` (the link card's entries)
- Test: `tests/test_link_question_voice.py` (create). Models: `tests/test_spoken.py` (building a View entry), `tests/test_aloud_match.py`, the 1t voice tests (`grep -ln "which_kind\|Which kind" tests/`), `tests/test_stage3_review_tools.py`.

**Interfaces:**
- Consumes: Task 1's ids, option order and kinds.
- Produces, `spoken.TEMPLATES` (exact words):
  - `q_link_any`: "Link it, or not related?"; `q_link_any_n`: "Link the {nth}, or is the {nth} not related?"
  - `o_step_1`: "this one is a step of the other"; `o_has_step_1`: "the other is a step of this one"; `o_waits_1`: "this one waits on the other"; `o_frees_1`: "the other waits on this one"
  - `o_step_n`: "for the {nth}, this one is a step of the other"; `o_has_step_n`, `o_waits_n`, `o_frees_n` the same way
  - `o_link_1`, `o_link_n`, `o_not_related_1`, `o_not_related_n`, `o_same_1`, `o_same_n`: unchanged
  - `c_has_step`: "making {other} a step of it"; `c_frees`: "making {other} wait on it" (said when the staged row is on the other task; `{other}` is that task's name through the helper today's `c_` templates use)
- Produces, `spoken._question`: for a task item with no recommendation's question, no `same_as` suggestion, `primary == "link_suggested"` and at least one unanswered suggestion of kind `any` → `q_link_any` (one suggestion on the item) or `q_link_any_n` with the first unanswered suggestion's ordinal. Everything else as today.
- Produces, `match.py`: `LINK_SYNONYMS: dict[str, frozenset[str]]`, keyed by the answer's **name**, normalised words:
  - `link`: "link", "link it", "link them", "link these", "theyre linked", "they are linked", "accept the link"
  - `not_related`: "theyre not related", "they are not related", "not linked", "dont link them", "no link"
  - `same`: "same task", "the same", "theyre the same task", "they are the same task", "its the same task"
  - `step`: "a step of it", "its a step of it"; `waits`: "waits on it", "it waits on it"
  - Read only for an option whose id is `<name>:<digits>` with `<name>` one of `link`, `step`, `has_step`, `waits`, `frees`, `same`, `not_related`, and only when the item offers exactly ONE option of that name (one suggestion). `SYNONYMS.get(o["id"])` stays as it is for every other id.
  - The plain yes: `yes` (the `YES_PLAIN` words) is `M("decide", option="link:<E>")` only when `"rec"` is not offered, exactly one `link:<E>` is offered and a `step:<E>` with the same `<E>` is offered (that pair marks kind `any`). Otherwise today's answer. A plain no is never a link answer.
- Produces, `review_mcp`:
  - `SAID["which_way"]`: "Which way? You can say: {ways}." where `{ways}` is the item's spoken option words for `step`, `has_step`, `waits`, `frees`, `same` of that evidence, in that order, joined ", " with ", or " before the last.
  - `_which_way(e: dict, eid: int) -> str`; in `decide`, beside the 1t line that raises `_fail(_which_kind(e))`: a decision `link:<E>` whose suggestion on the item is of kind `any` raises `_fail(_which_way(e, E))`. Nothing staged, nothing stored.
  - `SAID["kept_link"]`: "Kept. The suggested link still waits, so it comes back." Said in place of the plain kept words when a `keep` was staged on a task item that still has an unanswered suggested link. First build it for every kind; if `tests/test_review_walk_parity.py` then fails, restrict it to items whose unanswered suggestion is of kind `any` and say so in the report (this one fallback is allowed).
  - `_step_phrase` and `_q_step`: `has_step` and `frees` map as `step` and `waits` do (`s_linked`, `q_linked`).
- Unchanged: a known-kind card's question, words and "yes"; every item without a suggestion; `review_mcp`'s tool schemas and descriptions (`grep -n "DESC\b\|GUIDE\b" factotum/review_mcp.py`: if a description names the old link answers, do not edit it; report it).

- [ ] **Step 1: Write the failing tests** in `tests/test_link_question_voice.py`:

```python
def test_a_kind_any_link_card_asks_the_links_question(...):
    # entry: primary link_suggested, one kind-any suggestion -> spoken["question"] == "Link it, or not related?"
    # and the option words are exactly the table above, in Task 1's order

def test_every_other_card_asks_what_it_asked(...):
    # part_of link-only (with its recommendation), same_as, new + any (primary new), fading + any, no suggestion:
    # question and option words equal the literals today's code gives (write them out)

def test_each_phrase_names_its_one_option(...):
    # parametrised over LINK_SYNONYMS and the new template words against a kind-any item's options
    # (the four decisions, the seven link options, pin, longterm): match(...).option == the expected id

def test_no_new_phrase_is_taken_on_a_card_without_the_option(...):
    # the same phrases against a plain task item's options and against a known-kind item's: None or today's answer;
    # "dismiss it", "ignore it", "not a task" against an item offering a proposal's dismiss:<E>: as today (None)

def test_yes_is_link_only_on_a_kind_any_suggestion(...):
    # kind-any item: "yes" -> decide link:E ; known-kind item with rec: "yes" -> decide rec ;
    # known-kind item, recommend off (no rec): "yes" -> as today ; "no" on the kind-any item -> as today (not not_related)

def test_two_suggestions_take_only_the_ordinal_words(...):
    # item with a kind-any and a part_of suggestion: "link it", "yes", "same task" -> not a link answer;
    # "for the first, this one is a step of the other" -> decide step:<first E>; question is q_link_any_n with "first"

def test_link_it_on_kind_any_asks_which_way_and_the_next_words_decide(...):
    # through review_mcp.decide (and once through turns.take, typed, as the 1t voice test does):
    # "link it" -> the reply is exactly "Which way? You can say: this one is a step of the other, the other is a step
    # of this one, this one waits on the other, the other waits on this one, or the same task." ; tray unchanged ;
    # no question stored on the session ; then "the other is a step of this one" -> the has_step row staged, the item
    # answered, the reply names the other task through c_has_step

def test_keep_on_a_link_card_says_the_link_still_waits(...):
    # keep on the kind-any link-only item: staged as today (the keep row equal to today's literal), reply holds
    # SAID["kept_link"]; keep on an item with no suggestion: today's reply

def test_what_are_the_options_names_link_first_then_the_ways(...):
def test_the_new_words_pass_the_spoken_checks(...):
    # run tests/test_spoken.py's checks (import its helpers) over the new templates and the which_way sentence
```

- [ ] **Step 2: Run, see them fail.**
- [ ] **Step 3: Implement** the Interfaces block. `match.py` imports only `dates` and `spoken`: keep it so (the answer names are written in `match.py`). The said-back for a row on the other task: find where today's `c_` words are chosen for a `link` op and choose `c_has_step` / `c_frees` when the row's `task_id` is not the item's task.
- [ ] **Step 4: Run.** `/home/robert/factotum/.venv/bin/pytest tests/test_link_question_voice.py tests/test_link_question_rule.py tests/test_aloud_match.py tests/test_spoken.py tests/test_stage3_review_tools.py tests/test_review_said.py tests/test_review_walk_parity.py tests/test_golden_rerecording.py tests/test_aloud_say.py tests/test_assist_api.py tests/test_assist_match.py tests/test_voice_guide.py` and every test file `grep -ln "forbidden\|FORBIDDEN" tests/*.py` returns → all pass. `tests/test_assist_api.py` counts statements per say (`TYPED_STMTS`, `VOICE_STMTS`): they must not move.
- [ ] **Step 5: Commit.**

---

### Task 3: The page (tier: risky, used daily; Opus builder, Opus review)

**Files:**
- Modify: `factotum/web/app.js` (`linkSuggestionsHtml`, the Review card's template in `taskItemHtml`, `reviewRun`'s answer pattern, new functions), `factotum/web/app.css`
- Test: `tests/test_link_question_page.py` (create). Models: `tests/test_followups_tag_page.py` (a toggle that is no press, the settle guard) and `tests/test_review_page.py` (how the page is run in node).

**Interfaces:**
- Consumes: Task 1's option ids (`data-opt="<name>:<E>"`), `item.link_suggestions` (`evidence_id`, `kind`, `other`, `other_name`, `dir`, `why`, `keep`), the tray mirror (`staged`, rows with `ev`, `task_id`, `label`).
- Produces, the block (one per unanswered suggestion), drawn in `taskItemHtml` **between `recHtml(entry)` and the note box** and no longer after the planner's lines. `T` = `<span class="code">Task-N</span>` plus the other's name through `esc()`.
  - kind `any`: question "Is this task linked to T?"; buttons "Link…" (`data-lways="<E>"`, `aria-expanded`, no `data-opt`) and "Not related" (`data-opt="not_related:<E>"`); when open, the line "How are they linked?" and five buttons: "This task is a step of Task-N" (`step`), "Task-N is a step of this task" (`has_step`), "This task waits on Task-N" (`waits`), "Task-N waits on this task" (`frees`), "They are the same task (merge)" (`same`).
  - `part_of` out: "Is this task a step of T?"; in: "Is T a step of this task?"; `waits_on` out: "Does this task wait on T?"; in: "Does T wait on this task?"; buttons "Link" (`link`, primary) and "Not related", as today.
  - `same_as`: question and buttons exactly as today.
  - under the blocks, once: "Keep leaves this question open: the card comes back until it is answered."
  - the chip "Suggested link" and the `why` hint stay.
- Produces: `ui.lWays` (`{ key, eid, at: rp.drawnAt }` or null), `linkWaysOpen(key, eid)`, `linkWaysToggle(key, eid)`, written as `ui.fKinds` / `followKindsOpen` / `followKindsToggle` are: the toggle sends nothing, is not counted as a press for Review aloud and is not held by the settle guard; another item drawn closes it. The five ways are `[data-opt]` and are held by the settle guard (do not add them to `RV_FREE`).
- Produces: `reviewRun`'s pattern gains `has_step|frees`.
- Produces, the staged line: for each of the item's suggestions that the tray answers (`suggestionStaged`), a line "Staged: <the row's label>" with a button "Remove" (`data-lunstage="<E>"`) that deletes from the tray every row whose `ev` is `<E>` and the key `e:<E>`, through the page's existing tray delete and `syncTray()`. Drawn where the block was, on either task's card.
- Produces, the help line: on a card with an unanswered suggested link the sentence "Keep = no change; the item will not be asked about again until something changes." is replaced by "Keep = no change; this card has a suggested link, and Keep leaves it waiting: the card comes back until you answer it." Every other card's help line is byte for byte today's.
- Produces, toasts (page-side; the server's `said` is not changed): after a link answer that leaves the item `answered`, "Link staged · press Apply in the tray to save it" in place of the server's words; after Keep on a card with an unanswered suggested link, "Kept · the suggested link still waits, so this card comes back after Apply".
- CSS: at 390 px the two top buttons stay on one line and the ways stack one per line; at desktop the ways wrap two per line.

- [ ] **Step 1: Write the failing tests** in `tests/test_link_question_page.py` (node, as the models do):

```python
def test_the_block_stands_above_the_decisions(...):          # index of the block's html < index of the note box < index of the decision bar
def test_a_kind_any_block_offers_link_and_not_related_and_link_opens_the_ways(...):
    # closed: no way button in the html; after the toggle: the five labels above with the right data-opt ids;
    # the toggle sent no request and counted no press; toggled again: closed; another item drawn: closed
def test_a_way_sends_its_id_and_is_held_by_the_settle_guard(...):
def test_the_known_kinds_ask_full_sentences_and_link_is_one_press(...):    # the four sentences, by kind and dir
def test_a_same_as_block_is_todays(...):                      # its html equals today's literal
def test_two_blocks_toggle_alone(...):
def test_the_other_tasks_card_shows_the_staged_link(...):     # a row {task_id: other, ev: E} -> "Staged: …" and Remove; Remove deletes it and the question is back
def test_the_help_line_changes_only_on_a_card_with_an_unanswered_suggestion(...):
def test_keep_and_a_settling_link_toast_the_new_words(...):
def test_a_card_without_a_suggestion_is_drawn_as_before(...): # its html equals what main draws for the same entry (render both, compare)
def test_the_new_code_names_nothing_of_the_voice_controller(...):          # as tests/test_planned_page.py's test of that name
```

- [ ] **Step 2: Run, see them fail.**
- [ ] **Step 3: Implement.** Keep `linkSuggestionsHtml`'s one caller. `node --check factotum/web/app.js` after every edit (it does not see a `const` used above its line: read your own diff for that).
- [ ] **Step 4: Run.** `/home/robert/factotum/.venv/bin/pytest tests/test_link_question_page.py tests/test_review_page.py tests/test_followups_tag_page.py tests/test_review_followups_page.py tests/test_aloud_page.py tests/test_aloud_page_parity.py tests/test_tray_page.py tests/test_planned_page.py` → all pass. If a frozen file (`tests/js/`, the parity page test) pins something this task moves or rewords, keep what it pins and report which goal that limits.
- [ ] **Step 5: Commit.** (The browser look is the controller's, after this task: a backup-API copy of the database, `serve --port 8751 --no-scheduler --no-claude` with `PATH=/usr/bin:/bin`, desktop width and 390 px: a kind-`any` card closed and open, a known-kind card, the other task's card after an answer.)

---

### Task 4: The documents (tier: plain; Sonnet builder; read by the whole-branch reviewer)

**Files (Write / Edit tool only):**
- Modify: `docs/conventions/review.md` (after "Keep does not answer a suggested link": the two new answers and where their row lives; the kind-`any` options and the `way` kind; "known-kind options are compared by the differential and never gain a key"; the recordings hold no kind-`any` suggestion), `docs/conventions/voice.md` (`LINK_SYNONYMS` and its two limits; the yes rule; "Which way?" as `_which_kind`'s twin; `kept_link` and which kinds it covers as built), `docs/conventions/page.md` (the block's place, the toggle that is no press, the staged line and Remove, the two page-side toasts, the help line), each bullet dated 2026-11-29 with its code and the test that pins it.
- Modify: `SPEC.md` (where Review's options for a suggested link are described), `docs/HISTORY.md` (one entry), `docs/CODEMAP.md` (the new functions, tables and test files), `docs/OPEN_POINTS.md` (what this left open: the owner's listening check of "this one / the other"; anything the builders reported as limited by a frozen file; a skill or guide text that still names old answers, if Task 2 found one), `docs/SETUP.md` §18 (this release's steps, checks and back-out, modelled on the last release's entry: no migration, no new setting, a restart).
- Do not edit `CLAUDE.md`.

- [ ] **Step 1:** Read the three task reports (the controller supplies them) and the diff `git diff main...link-question -- factotum/`; write only what the code does.
- [ ] **Step 2:** `grep -rn "blocked\|dependency" <each file you touched>` shows no new line of yours; `/home/robert/factotum/.venv/bin/pytest` on every test file that reads documents (`grep -ln "docs/conventions\|CODEMAP\|SPEC.md\|HISTORY.md" tests/*.py`) → pass.
- [ ] **Step 3: Commit.**

---

### After the tasks (the controller)

- One whole-branch review (Opus) of `main...link-question` against the spec and this plan; one fix pass.
- The whole suite once on the final head, from the worktree, output kept in a file: one look first that none is running (`ps -eo args | grep "[p]ytest"`), then `/home/robert/factotum/.venv/bin/pytest -q -p no:cacheprovider -rf -n 8`.
- The browser look (Task 3, step 5).
- Stop. The merge and the restart are one guarded step at the owner's word (SETUP §18), never part of this plan's execution.
