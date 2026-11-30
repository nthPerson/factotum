# Design: the suggested link's question on Review

2026-11-29. Status: approved by the owner, built and released the same day (22:27 PST, pinned to aa245d5). Where the build
differs from this text (Keep's spoken sentence only on a kind-`any` card, the staged line's wording, the hold after a link
answer) is in `docs/OPEN_POINTS.md` and the conventions.

Names in the examples are made up: **Task-12** "Draft the talk" is the card in front, **Task-34** "Hand in the report"
is the task the suggestion names.

## 1. Why

On 2026-11-29 the owner pressed Keep, then Apply, several times on two Review cards, on the page and in Review aloud,
and both cards kept coming back. Nothing failed: each Keep was written. Both cards were on Review for one reason only,
one unanswered suggested link between the two tasks, and Keep does not answer a suggested link (review.md, "Keep does
not answer a suggested link", 2026-11-20). That rule stays. What failed is that neither the page nor the voice made
plain what the card was asking:

- **The page** draws the link's answers as four small buttons under Done / Keep / Later / Drop, worded "is a step of
  it", "waits on it", "is the same task", "Not related". No button says Link. "It" is the other task, which the reader
  has to work out, and it means the opposite thing on the other task's card.
- **The help line** under the card says "Keep = no change; the item will not be asked about again until something
  changes". For a card with an unanswered suggested link that is false.
- **Review aloud** ends such a card with "Keep, done, or drop?" (`spoken._question` falls through to `q_task`). The
  link answers exist as options, but the matcher takes them only as the exact template words ("a step of it", "waits
  on it", "the same task", "not related"). "Link them", "it's a step of it", "same task" and "they're not related"
  match nothing (measured against `aloud.match.match` on 2026-11-29).
- **One direction only.** When the suggester does not know the kind of link (kind `any`: a task's text names another
  task, or two tasks share a mail thread), a card can only say "this task is a step of / waits on the other". The
  other direction exists only on the other task's card.

## 2. How it works today (what a builder should read first)

- `review_pass.options` (review_pass.py, the `link_suggestions` loop): per unanswered suggestion, by kind:
  `same_as` → `merge:<E>`, `not_related:<E>`; `part_of` / `waits_on` → `link:<E>`, `not_related:<E>`; anything else
  (`any`) → `step:<E>`, `waits:<E>`, `same:<E>`, `not_related:<E>`. `<E>` is the evidence id.
- `review_decide.plan`, the `LINK_ANSWERS` branch: `not_related` judges the evidence `dismissed`; `link` stages the
  suggested link in the suggestion's own direction (and is `Refused` for kind `any`: "this suggestion names no kind of
  link…"); `step` / `waits` stage `part_of` / `waits_on` from the card's task to the other; `same` / `merge` stage a
  merge. Every staged row carries `ev: <E>`; the batch judges the evidence with the change.
- `review_pass._answered`: an item whose every reason is answered by the tray is `answered`, which is settled: the
  pass moves on and the item counts as decided. A row carrying `ev: <E>` answers the suggestion on **both** tasks'
  cards.
- The page: `linkSuggestionsHtml` (app.js) builds the block from `item.link_suggestions`; the Review card draws it
  after the decision bar and the planner's lines. The help line is the `.note` at the end of the card's template.
- The spoken card: `spoken._links_sentences` / `_link_phrase` say the suggestion ("One link suggested: it is related
  to …"), `spoken._question` picks the closing question, `spoken._option_words` gives each option its words from the
  `o_<name>_1` / `o_<name>_n` templates.
- A suggestion whose kind is known already has a suggested answer (`recommend._rule`, rule 5: "Link it?", or "Link it
  and keep it?" beside a reason Keep answers), and `spoken._question` says a recommendation's own question first. So a
  known-kind link card is already asked about its link by voice, and "yes" there means the recommendation. A kind-`any`
  suggestion gets no recommendation (`LINKABLE`), which is why those cards fall through to "Keep, done, or drop?".
- Hearing: `aloud.match.match` takes an option only when the whole utterance equals its template words
  (`TEMPLATE_WORDS`) or a phrase in `SYNONYMS[<id>]`, and only when exactly one offered option is named. The synonym
  lookup is by the **whole option id** (`SYNONYMS.get(o["id"])`), and a link answer's id carries its evidence
  (`link:190`), so today no synonym line can reach a link answer: only its template words can.
- A spoken decision goes `turns._decide` → `review_mcp.decide` → `review_pass.decide` → `review_decide.plan`. A
  `Refused` is said as "That can't be staged here: <why>." (`review_mcp._refused_why`).
- The precedent this design follows: stage 1t's tag question. On the page "Not right" on a kind is a toggle that
  opens the kinds and sends nothing (page.md, `data-fkinds`); by voice a bare "not right" is answered "Which kind was
  it? You can say …", stages nothing and stores no question, so the next utterance that names a kind decides it
  (voice.md, `review_mcp._which_kind`). `turns.py` was not edited for it.

## 3. Goals, non-goals, anti-goals

**Goals**

1. On a Review card with an unanswered suggested link, the link's question is the first thing to answer: it stands
   above Done / Keep / Later / Drop, as a sentence that names both tasks.
2. Every link card offers the same two top-level answers, **Link** and **Not related** (a `same_as` suggestion keeps
   Merge / Not the same). When the kind is not known, Link… opens the ways the two can be linked, both directions,
   each as a full sentence.
3. Review aloud asks the link's question on a card that is on Review for the link, hears natural answers to it, and
   can reach every way of linking by voice.
4. The card tells the truth about Keep: on the page, in the help line, and in what is said back.

**Non-goals**

- Keep is unchanged. It never answers, hides or sets aside a suggested link (the owner's decision, 2026-11-29: a
  card that loops should stay visible).
- No change to how links are suggested, to the daily cap, to the dashed badges and chips on Today or an opened task,
  to the merge question of a `same_as` suggestion, or to recommendations.
- No new switch: nothing here sends, runs a model or costs anything.

**Anti-goals** (it has failed if…)

- a card without a suggested link answers, draws or is said differently in any way;
- Keep on a link card stops the card coming back;
- a way of linking can be tapped but not said, or the reverse;
- the same words mean opposite directions on the two cards.

## 4. Constraints

- `factotum/aloud/turns.py` is not edited. `walk.py` imports no Review module. The frozen files and the recordings
  are never edited by hand (`tests/golden/`, `tests/frozen/`, `tests/js/`, `tests/review_parity.py`,
  `tests/review_said.py`).
- A decision goes through `review_decide.plan`; only the server sets a tray row's `decides`.
- The matcher takes whole utterances, and an option's words only from a fixed template or the synonym tables. A task's
  name is never matched.
- Every fixed sentence lives in a table the forbidden-words tests read (`spoken.TEMPLATES`, `review_mcp.SAID`,
  `review_pass.WORDS`, `review_decide.SAID` / `LABELS`). The words "blocked" and "dependency" appear nowhere.
- A task's name is the owner's or someone else's text: through `esc()` on the page, through `spoken`'s own helpers in
  speech.
- New page code lives outside the frozen voice controller, each function under its own `// ` line, never reading
  `aloud.`. Page work is built in a `.worktrees/` branch and looked at in a browser at desktop width and at 390 px, on
  a backup-API copy of the database.
- This design changes Review's answers on purpose, but only for an item that carries a suggested link of kind `any`.
  Neither recording holds one, so both must pass unedited (section 8).
- The differential run compares today's `options` with the frozen pass's and cannot be re-recorded. The options of a
  `part_of`, `waits_on` or `same_as` suggestion therefore stay identical, key for key, with no added mark.

## 5. Approaches considered

**What a card offers when the kind is not known** (the owner chose C, 2026-11-29):

- A. Six buttons at once: both directions of "step of" and "waits on", Same task, Not related. Always complete, but
  crowded.
- B. Today's one direction per card, spelled out with names. No server change, but the right answer is sometimes only
  on the other card.
- **C. Link… and Not related; Link… opens the named ways.** Every link card then looks alike at the top level, and
  the less common directions are one tap further. Chosen for consistency and room for the harder cases.

**How to build it** (one sensible way):

- **Chosen: the server decides the options.** The two missing directions become answers of the decision rule, so the
  page, Review aloud and the review tools all get them from one place.
- Not chosen: drawing the ways on the page only. The reverse directions would exist only on screen.
- Not chosen: a stored "which way?" question in Review aloud. It needs a new question kind in `turns.py`, which is
  frozen. The tag question's pattern (a spoken reply that lists the ways, nothing stored, the next utterance decides)
  gives the same exchange without it.

## 6. The design

### 6.1 The answers (the decision rule)

Two new answers for a suggested link, beside `step` and `waits`:

| Answer | Stages | Row |
|---|---|---|
| `step:<E>` (as today) | the card's task is a step of the other | `{task_id: card, op: link, fields: {kind: part_of, other: N}}` |
| `has_step:<E>` (new) | the other is a step of the card's task | `{task_id: N, op: link, fields: {kind: part_of, other: card}}` |
| `waits:<E>` (as today) | the card's task waits on the other | `{task_id: card, op: link, fields: {kind: waits_on, other: N}}` |
| `frees:<E>` (new) | the other waits on the card's task | `{task_id: N, op: link, fields: {kind: waits_on, other: card}}` |

The new rows are built exactly as `link` already builds a suggestion whose `dir` is `in`: the row is on the other
task, carries `ev: <E>` and its label from `change_words`. They are answers like the old ones in every list that names
them: `review_decide.OPTIONS["t"]`, `WITH_E`, `LINK_ANSWERS` (so also `REVIEWS_ONLY`).

`review_pass.options`, for a suggestion of kind `any`, now gives, in this order: `link:<E>` ("Link…"),
`not_related:<E>`, then the five ways `step`, `has_step`, `waits`, `frees`, `same`. The ways carry a mark the page and
the tools can read (a `kind` of their own, for example `way`) so they are drawn and said as the choices behind Link….
For `part_of`, `waits_on` and `same_as` suggestions the options are as today, key for key (section 4).

`link:<E>` on a kind-`any` suggestion still stages nothing: `review_decide.plan` refuses it as today. The page never
sends it (6.2); by voice it is the "which way?" exchange (6.4).

A way's label, and every sentence in 6.2, names tasks by code and uses **"this task"** for the card's own.

### 6.2 The page

On a Review card whose item has an unanswered suggested link, the link block moves from below the decision bar to
**above the note box and Done / Keep / Later / Drop**. One block per unanswered suggestion, as today. A suggestion
already staged is not drawn, as today.

Kind not known:

```
SUGGESTED: LINKED TO TASK-34?
Draft the talk
Task-12 · …
[✎ Edit this task]

 Suggested link                                — Task-12's text names Task-34
 Is this task linked to Task-34 Hand in the report?
 [ Link… ]  [ Not related ]

 Keep leaves this question open: the card comes back until it is answered.

 [ optional note ]
 [ Done ] [ Keep ] [ Later ] [ Drop ]
```

After Link… (a toggle; pressing it again closes it):

```
 Is this task linked to Task-34 Hand in the report?
 [ Link… ]  [ Not related ]
   How are they linked?
   [ This task is a step of Task-34 ]      [ Task-34 is a step of this task ]
   [ This task waits on Task-34 ]          [ Task-34 waits on this task ]
   [ They are the same task (merge) ]
```

Kind known (`part_of`, `waits_on`): the question is the full sentence, and Link is one press, as today:

```
 Suggested link                                — <why>
 Is this task a step of Task-34 Hand in the report?        (or: Is Task-34 Hand in the report a step of this task? /
 [ Link ]  [ Not related ]                                  Does this task wait on …? / Does Task-34 … wait on this task?)
```

`same_as` keeps its question and its Merge into … / Not the same buttons; only its place on the card changes.

- **Link… is a page toggle and no press**, as "Not right" on a kind is: it sends nothing, is not a `[data-opt]`, is
  not counted as a press for Review aloud and is not held by the settle guard. Its open state lives in `ui`, keyed by
  the item and the draw it was opened on, so it never carries to the next card. The five ways are ordinary
  `[data-opt]` answers with the server's ids and are held by the settle guard like the card's other controls.
- **The Keep line** ("Keep leaves this question open: the card comes back until it is answered.") is drawn in the
  block whenever the card has an unanswered suggested link.
- **The help line under the card**: on such a card the sentence about Keep reads "Keep = no change; this card has a
  suggested link, and Keep leaves it waiting: the card comes back until you answer it." On every other card the help
  line is byte for byte today's.
- **After an answer.** Today's toast is "Link staged · decide on the card, then Apply" whatever the card. When the
  answer settles the card (the link was all it was here for) the toast is "Link staged · press Apply in the tray to
  save it"; otherwise today's.
- **After Keep on such a card** the toast says "Kept · the suggested link still waits, so this card comes back after
  Apply".
- **What was staged shows on the card.** Today the card's "Staged:" line lists only rows on the card's own task
  (`stagedBannerHtml`), and Take back removes only rows that decide the item, which a link row never does. With the
  reverse directions a link row is often on the other task. So a card whose suggestion is answered in the tray shows
  that row ("Staged: Task-34 is a step of this task") with a control that removes it from the tray, found by the
  suggestion's evidence (`ev`), on either task's card. Removing it brings the question back.
- At 390 px the two top buttons stay on one line and the ways stack one per line.

### 6.3 The spoken card

A card whose suggestion has a known kind is already asked about its link ("Link it?", the suggested answer's own
question, section 2). It is said word for word as today.

The change is for a task item whose **primary reason is the suggested link and whose suggestion is of kind `any`**,
which has no suggested answer. Its closing question becomes

> "Link it, or not related?"

in place of "Keep, done, or drop?", in the words the known-kind cards already use. The sentences before it are today's
("One link suggested: it is related to Hand in the report."). An item with another primary reason keeps that reason's
question, word for word; its link answers stay sayable.

With more than one suggestion on the card the question is asked of them in the options' order, using the ordinal
words the options already have ("link the first", "the first is not related").

The options' words on a kind-`any` suggestion:

| Option | Words (one suggestion) |
|---|---|
| `link` | "link it" (the template's words, as on a known-kind card) |
| `not_related` | "not related" (as today) |
| `step` | "this one is a step of the other" |
| `has_step` | "the other is a step of this one" |
| `waits` | "this one waits on the other" |
| `frees` | "the other waits on this one" |
| `same` | "the same task" (as today) |

"This one" is always the card in front and "the other" the task the suggestion names, on both cards, so the same
words never mean opposite things. Today's words for `step` and `waits` ("a step of it", "waits on it") stay sayable
with today's meaning.

### 6.4 Hearing the answer

- **"Link it"** (also "link them", "link", "link these", "they're linked", "accept the link"; and **"yes"**, but only
  on a kind-`any` suggestion, which has no suggested answer: on a known-kind card "yes" keeps meaning the suggested
  answer, link and keep included):
  - kind known → the suggested link is staged, as "link it" does today.
  - kind not known → nothing is staged and nothing is stored as a question. The reply, in the server's words:
    > "Which way? You can say: this one is a step of the other, the other is a step of this one, this one waits on the
    > other, the other waits on this one, or the same task."

    The next utterance that names a way decides it. This is the tag question's "Which kind was it?" pattern: the
    refusal is answered by `review_mcp` before it would be said as "That can't be staged here…".
- **A way**, said at any time on the card (not only after "Which way?"): staged, and said back with both tasks'
  roles clear, for example "Staged: making it a step of Hand in the report." / "Staged: making Hand in the report a
  step of it." The reverse directions need their own `c_` templates in `spoken` ("making it a step of {other}"
  assumes the row is on the card's task); `review_mcp`'s own phrases ("linked", "link it as suggested") name no
  direction and need only the new answers' names.
- **"Not related"** (also "they're not related", "they are not related", "not linked", "don't link them", "no link"):
  as today, with whatever today asks before a dismissal.
- **"Same task"**, "the same", "they're the same task": as "the same task" today.
- **"No"** is not taken as Not related (my call: that answer is permanent, and "no" after a two-way question is
  unclear). It answers as it does today.
- **"Keep"** works as today and is said back as "Kept. The suggested link still waits, so it comes back."
- "What are the options" on such a card names Link and Not related first, then the ways.

Every new phrase is a template's own words or a line in the matcher's tables, and must pass the collision rule
(exactly one offered option named) against every option a task item can offer. Because the synonym lookup is by the
whole option id (section 2), the matcher needs a way to give phrases to a link answer by its name. It must reach only
the link answers: looking every id up by the part before the colon would also give a proposal's `dismiss:<E>` the
card-dismissal phrases ("dismiss it", "ignore it", "not a task") and change answers that exist today.

### 6.5 The review tools (the Claude app, the skill)

They read the same item, so they get the question, the options and the "Which way?" reply from the same code. Their
schemas and descriptions should not change (the pinned hashes hold); if the skill's or the guide's text names the old
link answers, the builder brings it in line and says so, because a changed skill text means the owner uploads the
skill zip again.

### 6.6 The voice guide

`/help/voice` gains the link card's entries: "link it", "not related", and one way as the example.

## 7. What must not change

- An item with no suggested link: every Review route, tool answer, spoken card, option list and page card, key for
  key and word for word as before.
- Keep, Done, Later, Drop, Pin, Long-term on any card: what they stage.
- `step`, `waits`, `same`, `merge`, `link`, `not_related`: what they stage. The old words for them stay sayable.
- `turns.py`, `walk.py`, the frozen pass, the frozen voice controller.
- "Keep does not answer a suggested link" (review.md): still true, and now the card says so.

## 8. The recordings

Nothing is re-recorded. `tests/golden/review_walk.json` holds only `part_of` suggestions and
`tests/golden/review_said.json` holds no link item at all (checked 2026-11-29), and this design changes what the server
answers only for a kind-`any` suggestion. So both recordings, the differential against the frozen pass and the
side-by-side tests must pass **unedited**. A builder who finds one of them failing has changed something this design
does not ask for, and stops to say so. (The said recording could not be re-made anyway: `record_said` refuses unless
`factotum/` is at its base.) The new behaviour is pinned by new tests on worlds of their own that seed a kind-`any`
suggestion.

## 9. How we will know it works

Tests (new, beside the existing ones):

- The rule: `has_step` and `frees` stage the row on the other task with `ev`; either answer makes both tasks' items
  `answered`; the Apply judges the evidence; Undo takes all of it back. `link` on kind `any` still stages nothing.
- The options: kind `any` gives Link…, Not related and the five ways; the other kinds as before; an item with no
  suggestion as before.
- The spoken card: the link's question only when the link is the primary reason; every other primary's question
  unchanged; all words pass `tests/test_spoken.py`'s checks and the forbidden-words tests.
- The matcher: each new phrase names its one option; "link it" on kind `any` is answered "Which way?…" and the next
  utterance decides; the collision sweep holds; a Review-only session's other answers are unchanged.
- The page (node, as `tests/test_tray_page.py` and the 1t page tests do): the block is above the decision bar; Link…
  toggles and sends nothing; a way sends its id; the help line changes only on a card with an unanswered suggestion;
  the settle guard holds the ways.
- Keep on a link-only card: staged and applied as today, the item is back afterwards, and both the toast and the said
  reply say so.

Looked at in a browser, desktop and 390 px, on a copy: a kind-`any` card, a known-kind card, a `same_as` card, a card
with a link beside another reason, and the second task's card after the first was answered.

The owner's own check, after the deploy: one link card answered by voice ("link it", then a way), since only
listening shows whether "this one" and "the other" are clear by ear.

## 10. Left to the builder

- The ids of the two new answers and of the ways' option kind (`has_step`, `frees`, `way` are proposals).
- How `review_mcp` answers "link it" on kind `any` without `turns.py`: `review_mcp.decide` already catches the tag
  question's bare "not right" before the rule (`_which_kind`), and `turns.py` says the reply and stores no question.
- How the matcher gives phrases to a link answer by name, and how "yes" reaches a kind-`any` `link` only (the plain
  yes is read before the suggested answer, so a "yes" phrase on a known-kind `link` would take that card's yes away).
- The exact synonym lists, within the collision rule.
- If a frozen file pins something this design moves or rewords on the page, the frozen file wins: the builder keeps
  what it pins and reports which goal that limits.
- The question's words when a card holds several suggestions, built from the ordinal templates the options have.
- Where the Keep toast and the settled-link toast are decided (the route already answers `finished`).
- The block's styling, in the page's existing classes where they fit.
- Which documents change at the build: review.md, page.md, voice.md, SPEC.md, HISTORY.md, CODEMAP.md, and the
  release's steps in SETUP §18.

## 11. Calls made in writing this up (the owner did not decide these; say so if any is wrong)

1. The block moves up on **every** card with an unanswered suggested link, not only link-only cards. The spoken
   question changes **only** on a card that is on Review for a link whose kind is not known: a known-kind card is
   already asked "Link it?" and is left word for word as it is, which also keeps both recordings untouched. The new
   question is worded to match it: "Link it, or not related?".
2. Sentences say "this task" for the card's own task and the code and name for the other, instead of two codes side
   by side (two similar numbers were part of the original confusion).
3. By voice the two tasks are "this one" and "the other".
4. "They are the same task" under Link… says "(merge)", because that is what it stages.
5. Keep's effect is unchanged, but its toast and its said-back reply now mention the waiting link.
6. "Yes" at the new question means Link; "no" is not taken as Not related.
7. A way can be said straight away, without "link it" first.
8. No new setting.
9. A card shows the link staged for its suggestion, and lets it be removed, even when the row is on the other task.
   Today it shows nothing there, which the reverse directions would make common.
