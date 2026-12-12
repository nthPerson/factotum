# Conventions: Review (the decision rule, the tray, the pass and the walk, suggested answers, the spoken card, the review tools, the recordings)

Moved whole from `CLAUDE.md` on 2026-11-26 (nothing reworded). Read this file before touching this area; each bullet names the
code and, where one exists, the test that pins it. The always-loaded rules are in `CLAUDE.md`; the other areas are beside this file.

- **A suggestion card's draft never stages** (2026-11-18): no task exists, so it lives in `draft.sg[<evidence id>]` and rides in Create's body only
  when it differs from the suggestion (`sgDirty`); an untouched card is created exactly as before. On that card a reply's `create` is the revised
  draft (`cardDraft`): "Use on this card", never Create or Stage, or the card would stay and a second task would be made. The body can set only
  what `chat.clean_draft` keeps; source, key, source link and account are the card's.
- **Review's editor reads the task with `?peek=1`** (2026-11-18): the plain `GET /api/tasks/{id}` stamps `neighbours_seen_at`, which would take a
  "linked task changed" card out of the queue for having been edited. `ensureDetails` reads a peeked answer again when the task is really opened.
- **What stands above the editor in a Review card is redrawn through `afterPress`** (2026-11-18): the name, the why-now line and the chips. A line
  more or less there moved the fields between the mousedown and the click that left one, and the effort tap after typing was lost.
- **Apply on a Review card's editor line is not a decision** (2026-11-18): no finish stamp, no pause; the queue is read
  again and the card stays unless the edit removed its reason. Since 2026-11-19 the server says so (`tray.finishes`, the answer's
  `finished`), not the page.
- **`expire` only touches rows Review has offered** (`last_offered_at`, stamped when the task comes in front in a Review pass,
  `review_pass` arrival; since 2026-11-20, before by `GET /api/review`'s page of 15). A row the owner never reached stays open
  however old it is, by design; Next on a fading item does not save it.
- **One thread per task for a Review card and an opened task; one turn per thread** (2026-11-11; 409): the
  page runs one turn at a time and gives the text back when it cannot send.
- **The Review count is `review_queue`'s, and it reads only** (2026-11-11): a new place that shows how many items wait on
  Review uses `review_queue` (`count` for a push, `undecided_count` for the tab), never its own `build_review_queue` call.
  Opening Review is a write (`POST /api/review/pass`: the day's suggestion session, the pass, the offered stamp), so it is
  never called for a number either.
- **The tray is on the server** (2026-11-19, `factotum/tray.py`): the page's `staged` Map is a mirror; every write site ends
  in `syncTray()`, and only `carryOldTray` reads `localStorage['factotum.staged']`. Nothing caches or sends before `trayBoot`
  has read `factotum.tray` (review 2026-11-19: a return before load() overwrote the unsent changes the cache kept), and what is
  still to send is worked out against the base with the acknowledged ops laid over it, never the old base less what was sent
  (a change taken back while its send was in flight came back with the answer). `tests/test_tray_page.py` runs the mirror in node.
- **An item is decided when a tray row `decides` it, and only the server says which** (2026-11-19, `tray.decides_of`): the
  routes drop a `decides` the page sends. A digit tray key is a task's decision only for done, drop, keep, reopen or a set of
  `snoozed_until`; Pin and Long-term are `<id>:top` and `<id>:lt` on every tab, and the carry moves an old bare-key one there.
- **A decision on a Review item is `review_decide.plan`** (2026-11-19): a new button, key, conversation path or tool that
  decides goes through it (`stage`, `POST /api/review/decide`, the page's `decideOn`) and never stages an op alone. Since
  2026-11-20 every press on Review does (`reviewRun`); due and remind still stage through the page's own forms, beside the decision.
  `prop` and `also` (`FROM_CHAT_ARGS`) come only from a stored proposal, never from a caller, and a proposal the server marked
  applied is refused (`stored_proposal`).
- **Every tray write starts with `db.begin_write` and reads after it** (2026-11-19): `BEGIN IMMEDIATE`, so the API's
  connection, the connector's writer and the stdio server take turns; `commit_lock` covers only the API's own requests. A
  tray route rolls back on every exception it does not answer (review 2026-11-19: a reminder's `repeat` sent as an object
  raised TypeError after the lock was taken and left the shared connection inside the transaction, which would have made
  every scheduler write fail with "database is locked").
- **`tray.apply` deletes the rows in the batch's transaction** (2026-11-19): both or neither; `batches.apply` commits even
  when every change was skipped, so the rows go then too. A row written after the revision the caller saw refuses the Apply.
- **Review's day is `review_queue.today(cfg)`** (2026-11-19): the date where the owner is, for every Review route, the rule,
  the finish stamp and Create on a card; never `date.today()`.
- **A card's Create ref is `card<eid>`** (2026-11-19, `review_cards.card_changes`): two cards created in one batch never
  share a ref; `tray.apply` finds the new task with `res["refs"]["card<eid>"]`.
- **The tab's number is `review_queue.undecided_count`, the icon's push number still `review_queue.count`** (2026-11-19): the
  tab leaves out what the tray decides; until an Apply the two may differ. On Review the tab reads the pass's `counts.left`,
  which is `undecided_count` too (2026-11-20); the review nudge keeps `review_queue.count` and the lifecycle's order, so its
  three names may not be the pass's first three. `undecided_count` still counts an *answered* item as undecided.
- **`GET /api/review` reads only** (2026-11-20): the whole queue in Review's order (`review_queue.items`, `order_key`), decided
  items listed; `exclude`, `cap` and `total` stay for a page loaded before the change. The day's link suggestions are written by a
  pass's begin and asked again by every resume (`suggestions.session` tops the set up), and the offered stamp when an item comes in
  front. Never make a read write again: the page's follow polls every 3 s.
- **A walk holds keys and order, never what an item says or what was decided** (2026-11-20, `review_pass`; since 2026-11-23 the
  engine's, `walk.py`, in `walks` / `walk_items`): every read builds the items from the kind's `source` (Review's `review_queue.items`)
  and the states from the tray's `decides` (the kind's `state`); a read never writes (what it finds changed, an arrival, is persisted
  by the next write). Every walk write starts with `db.begin_write`, reads after it, never commits and is compare-and-set on `rev`; a
  pass route rolls back on every exception it does not answer, as the tray's do.
- **Every relative move names the item it moves from** (2026-11-20; `walk.move`'s `from_key` since 2026-11-23): `next` and `back` carry `from`; a cursor elsewhere answers
  `moved: false` and moves nothing. The page sends moves through the tray's queue (`tray.busy`) behind the decisions pressed
  before them (review 2026-11-20: a Next on the item a Keep drew at the click reached the server first and was lost).
- **Only a decision moves on from an item that was settled already** (2026-11-20, `review_pass._decision`; since 2026-11-23 REVIEW's
  `moves_on` and `steps`, applied by `walk.decide`): on an undecided item
  in front, anything that settles it moves on; on one reached with Back, Pin, Long-term or an answer stay on it (they moved on, and
  the next key landed on the next task). The page draws the next item at the click only for a decision (`passAhead`).
- **After an Apply or an Undo on Review the page reads the pass with GET, never POST** (2026-11-20, `passReread`): a POST would
  begin a new pass over one the Apply just ended `applied`. An Undo of that Apply clears the "nothing left" screen.
- **`tray.apply` tells the pass what it applied inside a savepoint** (2026-11-20, `tray._after_apply`, through `review_pass.after_apply`,
  which is `walk.after_apply` with `kinds=("review",)` since 2026-11-23): the batch has committed by
  then, so a failure there, or a write lock it cannot take, skips the follow-up and never fails the Apply.
- **A Review note belongs to its item** (2026-11-20, `ui.rvNotes`): it counts as typed only while its item is in front with the box
  drawn (`rvNoteNow`), and a decision takes only its own item's note.
- **Review's pass is the walk of kind `review`; `review_pass` is its kind and its facade** (2026-11-23, `review_pass.REVIEW`,
  `walk.KINDS["review"]`): every caller outside `walk.py` and `review_pass.py` (the routes, `review_mcp`, `tray`, `aloud.session`,
  `aloud.turns`) calls the facade, whose names, signatures, error texts and View are the old pass's, because tests monkeypatch it and
  the parity harness swaps it; the only exceptions are three reads that call the engine (`review_mcp._waiting` → `walk.started_at`,
  `review_mcp._arrived` → `walk.arrived`, `turns.group_ids` → `walk.members`), each with its frozen twin in
  `tests/frozen/raw_reads_00c6c5a.py`. `live` and `_row` return the whole `walks` row, its new columns too (Ruling 5): no route or tool
  sends the row out whole, and the golden test would show a new key. A change to Review goes in its kind's hooks or the facade, not
  in the engine. A session's own walks (`list`, `one`, since 2026-11-23) are not Review's: `focus`, `session_walks`, `aloud.assist`,
  `mcp_server`, `review_mcp`'s Assist branches and the `/api/assistant/*` routes call `walk` for them directly, and only for a session
  whose `walks_open` is 1 or whose mode is `assist` (below).
- **`walk.py` imports no Review module, and a hook looks its callee up when called** (2026-11-23,
  `tests/test_walk_engine.py::test_the_engine_imports_none_of_reviews_modules`, `test_reviews_hooks_look_their_callees_up_when_called`):
  never `review_queue`, `review_pass`, `suggestions`, `recommend` or `lifecycle`, no `importlib` or `__import__` (it takes
  `review_decide`'s three exceptions, the tray and the definitions). Each of REVIEW's hooks is a lambda that names its callee at call
  time, so a monkeypatch of `review_queue.items` or `_stage` is reached; a function object bound at registration would be skipped
  silently. The engine has no words of its own: `walk.register` refuses a kind whose `words` lack one of `WORDS_NEEDED`
  (`GROUP_WORDS_NEEDED` too with groups) and a second kind under a taken name. No keys, a key twice or more than `MAX_ITEMS` at a
  session begin, and a regroup on a kind without groups, are `ValueError`, a caller's bug, whose text a route that catches
  `ValueError` would show as a 400: a route checks its input before it calls the engine. `Kind.ends` is what a caller may end a walk
  with; the engine's own ends are always written. The public `walk.persist` takes the write lock and reads the walk by id (a row passed
  in only names it), raising `Stale` on a lost compare-and-set; Review's resume uses the private `_persist` (one read, a lost save
  dropped, as the old pass did).
- **`cursor_rev` rises only when the item in front or the state changes** (2026-11-23, `walk._Write.save`,
  `tests/test_walk_engine.py::test_cursor_rev_rises_only_when_the_cursor_or_the_state_changes`): in the same UPDATE as `rev + 1`,
  exactly when the saved (state, cursor_key) differs from the row read inside the write, while `rev` rises on every save. Stage 2's
  focus token reads it and nothing in stage 1 does, so a write that sets the state or the cursor outside `_Write.save` breaks it
  without a sound.
- **Migration 3 kept every pass id** (2026-11-23, `db._migration_3`): `walks.id` is the old `review_passes.id` and its sequence
  continues the old one, so `aloud_sessions.pass_id`, a `review` batch's `cause.pass` and the review tools' confirm token's `pass`
  (`state.review.confirm`) name walks. Never renumber a walk; a new reference to Review's pass stores the walk id. The migration copies
  by column name into empty tables and refuses tables that hold rows (a start then fails loudly).
- **The frozen pass and the golden file are never edited** (2026-11-23, Ruling 4; `tests/frozen/review_pass_00c6c5a.py`,
  `review_pass_tables_00c6c5a.sql`, `raw_reads_00c6c5a.py`, `tests/golden/review_walk.json`; `tests/review_parity.py`,
  `tests/test_review_walk_parity.py`): the golden test holds every answer of a fixed script (the page's routes, the seven review tools
  as the connector and the skill, typed Review aloud turns, with the tables each step left) to what 00c6c5a gave, and the
  differential drives the frozen pass on the old tables beside today's on today's (`FACTOTUM_PARITY_SEEDS` raises its 12 seeds). A
  change to Review's answers is a new recording made deliberately in the stage that changes them, as a step of that stage's plan
  (`FACTOTUM_RECORD_GOLDEN=1`; `record_golden` refuses unless `factotum/` is unchanged from the base it names), never to make a test
  pass. What a later change can break silently: `as_old` swaps by identity every name a loaded factotum module binds to the live
  module or to one of its functions, and the three raw reads; the tripwire replaces the code of every function of the live
  `review_pass` and every public function of `factotum.walk`, but not closures, partials or private walk functions, so a call that
  escapes `as_old` through one of those is not caught; a returned pass or item row is compared under the old column names only
  (Ruling 5); the clock is replaced only where a loaded factotum module binds the names `datetime` and `date`, so a new clock read
  on Review's path uses those names; and `LoseRace` forces a lost compare-and-set by bumping `rev` right after the first statement
  inside a write that reads `walks`, so a write's first read of `walks` must be the row it later compares, or the differential gives a
  loud false alarm.
- **Keep leaves a suggested link of no known kind unlinked; a known kind's still waits** (2026-12-11, the owner reversed the rule of
  2026-11-20, "Keep does not answer a suggested link", after a kept pair of cards kept coming back; `review_decide.plan`'s `unlinked`,
  `KEEP_SETTLES`, `LABELS["not_linked"]`): Keep on a task item also puts, for each of its `link_suggestions` of kind `any` that nothing in the
  tray answers (no row whose `ev` is its evidence and no `e:<E>`, the item's own earlier decision left out, as `judges()` reads evidence),
  `e:<E>` → `{"task_id": <card's task>, "op": "judge_evidence", "fields": {"evidence_id": E, "verdict": "dismissed"}, "label": "not linked
  to Task-<other>"}` deciding `t:<id>`: Not related's write, so the pair is never suggested again, linking by hand stays possible, Take back
  and a second decision remove it with the Keep, and the batch's Undo brings the question back. Only Keep: Done, Drop, Later, the answers
  and `reviews=False` are as before, and `recommend`'s link_keep stages the link first, which answers it. Kind `any` only because a Keep
  on the goal end of a `part_of` suggestion is in the golden walk (step 67, `t:7`), never re-recorded; a known kind's kept card comes back
  as before. The review tools and Review aloud say "Kept, and not linked to the other task." (`review_mcp.SAID["kept_unlinked"]`,
  `_keep_unlinks`; it replaced "Kept. The suggested link still waits, so it comes back."). Tests:
  `tests/test_link_question_rule.py::test_keep_on_a_link_card_settles_the_link_as_left_unlinked`,
  `::test_keep_on_a_known_kinds_link_card_leaves_the_link_waiting_as_before`, `::test_take_back_removes_the_keep_and_its_dismissal_and_a_second_decision_replaces_both`,
  `::test_only_keep_settles_the_link`, `::test_keep_after_an_answer_leaves_the_answer_alone`, `::test_an_answer_after_keep_replaces_its_dismissal`,
  `::test_a_suggested_answer_that_links_and_keeps_never_also_dismisses`, `tests/test_link_question_voice.py::test_keep_on_a_link_card_says_it_is_left_unlinked`.
- **A suggested link whose kind is not known is answered in both directions, and its row lives on the task it changes** (2026-11-29;
  `review_decide.OPTIONS`, `WITH_E`, `LINK_ANSWERS`, `WAY_KINDS`, `plan`; `review_pass.WAYS`, `WORDS` `way_*`, `options`): a kind-`any`
  suggestion's options are `link:<E>` (Link…), `not_related:<E>` and the five ways `step`, `has_step`, `waits`, `frees`, `same` (option
  kind `way`). `step` / `waits` stage the row on the card's task; `has_step` / `frees` stage it on the other task, as a suggestion from the
  other side does, so the one card that asks can say which way the two are linked. `link:<E>` on kind `any` stages nothing and is refused in
  the old words. One row per evidence: a second way deletes the first. A way on an answered suggestion is `Stale`/`Gone` as `step` is, and
  one that cannot be written at Apply is skipped with `step`'s reason. **Since 2026-12-11 a kind-`any` suggestion is asked on ONE card**, the
  card of the task its row lives on (its `a`, `dir` "out"): `relations.asks_here(s)` is false only for kind `any` with `dir` "in", and
  `lifecycle.review_reasons` (`link_suggested` only when one is asked here), `lifecycle.reason_texts` (the first asked here) and
  `review_queue._finish` (`link_suggestions` only those asked here) use it; `rel["suggestions"]` and `relations.pending_suggestions` still list
  it at both ends (the row badges, the opened task, `views`, `api`, `mcp_server`), and no SQL statement was added (`tests/test_assist_api.py`'s
  counts). The other task, on Review for another reason, shows no question for it and an answer there is `Stale`. Before, one undirected
  question put two cards on Review. A `part_of`, `waits_on` or `same_as` suggestion is asked on both cards as before. Tests:
  `tests/test_link_question_rule.py::test_has_step_and_frees_stage_the_row_on_the_other_task`, `::test_an_answer_settles_the_one_card_that_asks`,
  `::test_a_second_way_replaces_the_first_across_tasks`, `::test_a_way_on_an_answered_suggestion_is_stale`,
  `::test_a_reverse_way_that_cannot_be_written_behaves_as_step_does`, `::test_asks_here_is_false_only_on_the_other_end_of_a_kind_any_suggestion`,
  `::test_a_kind_any_suggestion_is_asked_on_its_own_card_only`, `::test_the_other_task_on_review_for_another_reason_shows_no_question`,
  `::test_a_known_kinds_suggestion_is_still_asked_on_both_cards`, `::test_the_reason_text_is_about_the_first_suggestion_asked_here`.
- **The options of a `part_of`, `waits_on` or `same_as` suggestion, and of an item with none, never gain a key** (2026-11-29;
  `review_pass.options`): they are compared key for key with literals taken from the code before the change, alone, all four on one card and
  with `link:<E>` staged. The recordings (`tests/golden/`, `tests/frozen/`) hold no kind-`any` suggestion, which is why the new options
  could be added beside them; a later change to a known kind's options moves those pins. Tests: `tests/test_link_question_rule.py::test_options_of_a_kind_any_suggestion`,
  `::test_options_of_the_other_kinds_are_todays`, `::test_options_of_the_four_other_kinds_on_one_card_staged_or_not`, `::test_an_item_with_no_suggestion_has_todays_options`.

- **A recommendation never stages anything; only `rec` does, and `rec` names what was shown** (2026-11-20, review of the second half):
  the page and the connector send `args.steps` (the recommendation's steps as drawn or said; on a group also `members`, the tasks
  shown undecided), and `review_pass.decide` stages only when the recommendation worked out at the press is that one, else `Stale`
  (409 with the pass): evidence that arrived after the View turned one `a`, or a spoken yes, into a Drop nobody saw. A `rec`
  without steps is refused. A new fixed text of a recommendation goes in `recommend.TEXTS` (the forbidden-words test reads it).
- **No close is suggested on a proposal, nor on a risky task** (2026-11-20): a done or drop proposal reaches Review only when nothing
  proved it (`planner.apply` applies the proven ones; a Slack mention never proves), so `recommend` gives none and says so
  (`rec_held`, "nothing Factotum read proves it"); `review_queue.risky_close`'s four reasons hold back every other close. A suggested
  link beside a reason the rule answers with nothing (fading, slipped, back, Later over, mail or Slack to read) is the link alone,
  and the item stays in front after it (`recRun` draws the next only when the link was all it was here for). The owner was not
  asked about the close rule yet: it reverses design rule 4.
- **`review.recommend` and `review.group_alike` are on when absent, free, and in neither `PAID_SWITCHES` nor `ON_WHEN_NEW`** (2026-11-20):
  they send nothing and run nothing paid, so `effective --as-before` does not change; each has its `SETTINGS_KEYS`, `DEFAULTS`,
  control, example, starter and fixture lines.
- **A group key never reaches the tray or the rule** (2026-11-20): `review_decide.parse_item_key` refuses `g:`; Keep all is one Keep row
  per undecided member, each deciding `t:<id>` and taken back alone; `review_pass._stage_many` is the one place several options are
  planned against a tray that accumulates (Keep all, `rec`), in one `tray.write`. A note on a group is refused (it belongs to one task).
- **A pass groups only when it begins and when items arrive** (2026-11-20; since 2026-11-23 `walk.plan`'s `form`, REVIEW's `groups`, and
  a kind without `groups` never groups): `review.group_alike` off stops new groups and leaves a live
  pass's groups as they are; a member that is no longer groupable leaves by itself, right after the group; a group left with one
  member is that task in its place (the cursor follows); `members_json` holds task ids, so a member's "decided after an Apply" is the
  group's `done_batch_id`. An arrival from a recording already grouped makes a `…:2` group or comes alone; it never joins the first.
- **Anything `spoken` returns passes `tests/test_spoken.py`'s checks, and a new fixed sentence goes in `spoken.TEMPLATES`** (2026-11-20):
  `spoken` is pure and built from the View's entry only; the names it needs are read once by `review_pass._speak` (`spoken.wants`
  lists them, task names included); `more.number` is the only place a task number is said. Text others wrote goes through `flat`,
  `subject`, `person` (an address-only sender is "someone"), is said inside “…” with its own quote marks taken out, and is named in
  `from_others` (`say` too when it holds some) for stage 3 to mark as data. The forbidden-word rule drops only others' sentences; the
  owner's names and the templates are said as written (review 2026-11-20: a task named "… blocked" was said as nothing).
- **The settle guard holds every control inside a Review card** (2026-11-20, `rvSettles`): for 400 ms after a new item comes in front a
  press there is dropped, except the moves, the list and "Show how it would be read"; a new control in the card is held by it unless
  its option joins `RV_FREE` (a double click on Keep landed on a group member's Drop drawn at the first click).
- **A review tool is a thin wrapper, and every word it returns for speaking is the server's** (2026-11-20, stage 3): a new fixed
  sentence goes in `review_mcp.SAID` (or `GUIDE`, `DATA`, `DESC`; the forbidden-words test reads them all), every string passes
  `review_mcp.speakable`, an answer stays under `REVIEW_BUDGET` (4000) through `_fit`, and an answer that carries a stranger's words
  (an item's `from_others`, a card's name, `elsewhere`, a list) carries `data`. The review tools are `skill_only`: no chat turn has them.
- **A review tool writes in one transaction on a writer of its own** (2026-11-20): `_tx` (`db.begin_write` first, rollback and close on
  any error, an open BEGIN IMMEDIATE would lock the scheduler out); never the API's shared connection, never under `commit_lock`; the
  tools' `ctx.conn` stays `query_only`. `review_apply` manages its writer by hand because `tray.apply` commits inside.
- **A spoken decision names its item and the server decides what was read** (2026-11-20): `ref` is required, `from` on a relative move;
  `review_pass.seen` keeps per driver (`drivers_json`) the tray revision, the decided items, the cursor and `said`, every item read out
  with the suggested answer it carried (newest `SAID_KEPT`, 40). `rec` stages those steps, never the ones worked out at the press (read
  again when they differ), and a decision on an item this driver never read out is read back and asked first, even when the screen
  brought it in front (review 2026-11-20). Every connector session shares the driver `connector`.
- **A risky spoken step asks first through one single-use token** (2026-11-20, `review_mcp._ask`, `_confirm_ask`, `_confirm_take`):
  `state.review.confirm`, bound to the pass, the ref, the decision, the resolved Later day, the exceptions, the extras and the tray's
  revision; ten minutes; a new question replaces the old; anything else asks again. A token cannot stop a model that calls twice
  without asking; it guarantees the question reached it.
- **`review_apply` is two calls bound to the tray's revision** (2026-11-20): the first writes nothing and reads back; the second runs
  `tray.apply(seen_rev=…)` with source `review` and cause `{kind: review, pass, applied_by}` (`staged_by` added by the tray). It never
  applies `stage_changes` proposals (the owner's banner), and for the connector and the skill exists only in apply mode, on both
  servers; the owner's own word in Review aloud (source `said`, a hand) applies in either mode (SPEC §13). The page knows a spoken Apply from
  `/api/review/pass/now`'s `last_apply`.
- **A spoken Apply is a direct write for the two bounds on direct writes** (security review 2026-11-20, the owner agreed; the design
  had it outside both): nobody taps Apply on it either. Its rows count toward `server.mcp_apply_hourly_cap` with `apply_changes`'
  (`mcp_server.direct_used`, one count for both, in `changes` rows; `review_mcp._under_cap` refuses before the question what is
  certain already, and the yes is held to the rows the batch really writes: `tray.apply(max_rows=…)` → `batches.apply` counts them
  before its commit and raises `batches.TooMany` with nothing written, since a staged row may write several, a Done four; over the
  cap the answer is "apply these on the screen" and the tray is kept). And an address it put on a task is not in
  `known_recipients` when the tray held a row a skill or connector staged (`mcp_server._spoken_applies`: a card from a stranger's
  mail carries the stranger's address, and "create it" then "apply" are two tool calls). A tray the owner applied on the screen, or
  staged wholly by hand and applied by speech, is the owner's. Both read `cause.applied_by` / `staged_by`: a new way to apply
  without a tap must set them. (This bullet is about an Apply by the review tools of a Claude conversation. The owner's OWN spoken
  Apply, matched in Python in Review aloud or Talk, is a hand like a tap: `applied_by` `said` is in `mcp_server.HAND_APPLIED`, outside the
  cap, and its addresses are his even when a Claude conversation staged a row of the tray. The owner kept it so on 2026-12-10; see the
  bullet of 2026-11-21 below.)
- **A spoken undo takes back the whole answer** (review 2026-11-20, `review_mcp._beside_with`): without a ref, every item the newest tray
  write decided (one write is one answer: Keep all); with it, the rows staged beside in the same write (a yes's link, the planner's
  change, its judge `applied`) go too, and so on a changed mind. What the owner staged in a write of its own stays. The page's Take back
  is unchanged: its tray shows those rows.
- **A spoken day is `dates.resolve_spoken`, never `resolve_when`** (2026-11-20): it reads what the add line reads and more; "next
  <weekday>" is that weekday of next week (review 2026-11-20; `resolve_when` keeps its own reading for the add line), "this <weekday>" on
  that day is today. A reminder by speech is `YYYY-MM-DDTHH:MM`, no offset, after the owner's now, within a year (`_remind_at`).
- **`elsewhere` says only what the screen did** (2026-11-20): rows of origin `page` or `carry` newer than the driver's stored revision
  (one this client decided and the screen changed too), decisions taken back, an Apply, the cursor moved there; another connector or
  skill session's work is not said. `review_status` reads only, so its `elsewhere` repeats until a turn that writes calls `seen`.
- **A `review` batch names who applied it; one that does not counts toward the hourly cap** (2026-11-21): `create_suggestion` and the tray's Apply write
  `cause={"applied_by": "page"}`; `mcp_server.HAND_APPLIED` is `page`, `said`; anything else, or no `applied_by`, counts in `direct_used`, and
  `_spoken_applies` distrusts it unless its tray was staged wholly by hand. A new path that writes a `review` batch names its `applied_by`.
- **`mcp_server.Context.driver` is who walks the pass, `source` is what is written on a row** (2026-11-21): for the connector and the skill they are the
  same; an aloud session is driver `aloud`. `review_mcp.SCREEN` is `page`, `carry`, `said`; `review_pass._speaking_look` does not count `aloud`.
- **Only a ripple's batch marks a task "updated by a linked task"** (2026-11-21): `relations.annotate` reads `b.source = 'ripple'`, not every batch with a
  cause (tray Applies have written a cause since 2026-11-19 and were setting the marker wrongly; three open tasks on the live system had it).
- **Review mode is `turns.take`, and `turns.py` is not edited** (2026-11-23, stage 2A of the assistant, `aloud/core.py`): `core.turn` calls
  `turns.take` exactly as the say route called it and passes its answer through untouched; the stage-2 rows are tried only AFTER it, only when
  it answered "not understood" with `what` None, and only for a session that may leave Review (`assist.review_row`, `core._left_over`).
  `turns.py` gains only the import that registers the kinds. That is what keeps Review aloud provably as it was: a change to what Review mode
  answers is made in `turns.py` on purpose, with a new said recording in that stage's plan, never by making `core` or `assist` answer for
  Review. Pinned side by side (`tests/test_assist_turn.py::test_review_mode_is_turns_take_unchanged_side_by_side`,
  `::test_review_mode_with_assist_ok_answers_the_said_scripts_words_as_today`) and by `tests/test_review_said.py`.
- **A session started with no mode is Review-only for life, and pays nothing but the session thread's record write** (2026-11-23, Planner's
  call 2, Ruling 26): `assist_ok` 0, so no stage-2 row, no walk read, no focus, and no new key on its say, speak or reply answers
  (`tests/test_aloud_say.py`'s KEYS, unedited; `tests/test_assist_api.py::test_a_review_only_session_says_exactly_todays_keys`). Today's page
  starts every session so. The one cost is `core._record_review`, 9 statements and one connection more per say than at 1926a2c,
  measured on his data (2026-11-24) as about 15 ms more per typed Review aloud turn (median 68–72 → 83–87 ms, +21 %: a second commit
  on a connection of its own, within the stage's bound, not audible on a voice turn of a second or more; the
  test pins 6 connections and `TYPED_STMTS` 255 statements for a typed say, `VOICE_STMTS` 149 for a voice one, on its own world),
  pinned by `tests/test_assist_api.py::test_a_review_only_say_pays_only_for_the_session_thread`, so a growth is seen. It counts only
  the threads that serve the request (2026-11-24, the whole-stage fix pass: a connection opened on an `aloud-keeper` or `aloud-job`
  thread is not the say's; a keeper looks on its own connection every `tick_s` while a session is live, and an earlier test's keeper
  kept ticking in the same process and tipped the count, 43 and 30 connections measured); the test runs two keepers at 5 ms through
  the counted says, and its file's `client` fixture stops its app's keeper. The say route learns `mode` / `assist_ok` from `session.open_turn`'s own read (`seen=`): add no read of its own.
- **No public `walk` function, and no read of `walks`, on Review's path** (2026-11-23, the plan's Global Constraints): a path that a
  Review-only session, a Review route, a review tool or `tray.apply` takes reaches a public `walk` function only after finding
  `aloud_sessions.walks_open = 1` or `mode = 'assist'` (`tray._after_apply_sessions`, `session._end` / `end_live`'s sweep, `state.state_of`,
  `assistant._list_out`); Review reads its walk only through `review_pass`. The parity harness's old world has no `walks` table and its
  tripwire trips on any public `walk` function (`tests/test_assist_focus.py::test_a_review_only_session_never_touches_the_walks`).
- **In Review mode with `assist_ok`, only session asks, mode asks and views are tried, after Review's table; never a bare "for
  <project>"** (2026-11-23, Rulings 13, 15; `match.match_in`, `assist.review_row`, `LEFT_OVER`): at a Review item a reference or a change is
  Review's own answer, and "for <project>" there most plausibly means "file it there", so it goes to the model as before; "<project> tasks"
  and "go through the <project> ones" are taken. With `assist_ok` False `match_in` IS `match`, on every input
  (`tests/test_assist_match.py::test_a_review_only_session_takes_nothing_new`, `::test_for_a_project_is_a_pick_in_assist_mode_and_left_to_the_item_in_review`).
- **`aloud_turns.said` holds only what was SPOKEN; unsaid sentences live in the session thread's `rejected_json` object** (2026-11-23,
  Ruling 23; `convo.record(not_said=)`, `chat.rejected_of`): "repeat" says `said` again, so it must never hold a sentence the server did not
  say (a model's words after a view, past the spoken limit). On a session thread's assistant message `rejected_json` is
  `{"seq", "not_said": […]}` where a chat turn's is a list of refused proposals: every route turns it into `rejected: []` and `not_said`
  (`tests/test_assist_api.py::test_rejected_is_always_a_list_and_not_said_has_its_own_key`), and a claim-like sentence of a turn that
  staged nothing is never kept even there (`tests/test_assist_assistant.py::test_an_unsaid_claim_of_a_turn_that_staged_nothing_is_not_kept`,
  `::test_repeat_after_a_view_says_only_what_was_said`).
- **The message's `mode` has three values: `review`, `review_only`, `assist`** (2026-11-23, Ruling 24; `assistant.message`): the prompt's
  "never call `assistant_view` or `assistant_focus`" in a Review-only session needs something the model can read. A Review-mode message
  is the old one plus exactly four keys, `mode`, `list`, `walk`, `card` (`tests/test_assist_assistant.py::test_the_message_in_review_mode_is_todays_plus_four_keys`;
  `tests/test_review_said.py::test_a_message_may_gain_only_the_stage_2_keys` allows those four only).
- **`GOLDEN_TREE`, and the two recordings are never edited** (2026-11-23, Ruling 4, Planner's calls 8 and 9; `tests/review_parity.py`,
  `tests/review_said.py`). `tests/golden/review_walk.json` was re-recorded ONCE, in the commit that renamed the aloud tools and added the
  session's columns (597a2c0): `BASE` stays 00c6c5a (the frozen pass's commit) and `GOLDEN_TREE` names the tree of `factotum/` the
  recording was made on (`git rev-parse HEAD:factotum`); `record_golden` refuses unless `review_parity.at_head` finds `factotum/` equal
  to HEAD's tree file for file, whatever the index holds. It was made by: the harness edits with `GOLDEN_TREE = "PENDING"`, a work-in-progress
  commit, `FACTOTUM_RECORD_GOLDEN=1 pytest tests/test_review_walk_parity.py -k answers_as_recorded`, `GOLDEN_TREE` set to the header's
  tree, the commit amended (only `tests/` changed, so the tree stayed); `tests/test_golden_rerecording.py` pins, with `tests/golden_diff.py`,
  that it differs from bb3ab54's recording by exactly the two renamed calls and the sixteen columns at their defaults.
  `tests/golden/review_said.json` (Review's sayings, `SAID_BASE` bb3ab54) is recorded only on that base (`record_said`, `said_at_base`,
  `FACTOTUM_RECORD_SAID=1`) and a later change edits only `review_said.TOOL`; `review_said._cards` reads only threads of origin `review`
  and `suggestion`, so the session thread never shows there. A deliberate re-recording of either is a step of the plan of the stage that
  changes Review's answers, made the same way, never to make a test pass.
- **`walk.py` still imports no Review module; `review_mcp` imports `kinds`** (2026-11-23): `walk.py` now also imports `views` (for
  `snapshot`'s `changed`, `views.changed_since`), still none of `review_queue`, `review_pass`, `suggestions`, `recommend`, `lifecycle`.
  `factotum/kinds.py` registers `review`, `list` and `one` and is imported only by entry points (`api`, `mcp_server`, `review_mcp`,
  `__main__`, the aloud modules); `import factotum.walk` alone registers nothing, and `walk.after_apply` passes a walk of an unregistered
  kind over with one `UnknownKind` stderr line (`tests/test_walk_engine.py::test_the_engine_imports_none_of_reviews_modules`,
  `tests/test_session_walks.py::test_loaded_names_only_this_modules_own_kinds`).
- **A session walk keeps a record of its own doing, and `changed` leaves out the whole session's** (2026-11-23, Rulings 5 and 6;
  `walks.own_json`, `Kind.own`, `walk.decide`, `walk.note_own`, `walk.after_apply`): a place that stages on a session walk outside
  `decide` calls `walk.note_own` inside its write (`assist._stage`, `review_mcp.edit`'s Assist branch, `assist._undo`'s removed rows), and
  every tray Apply tells the session walks (`tray._after_apply_sessions` → `focus.after_apply`, both kinds named, in a savepoint of its
  own after Review's), or the owner's own change reads "changed since". `note_own` raises neither `rev` nor `cursor_rev` (a record, never a
  move of the focus token); `own_json` is never copied into a new walk; drivers are read by name, never by iterating `drivers_json`. The
  tray keeps no history, so someone else's row that wrote the very value the walk's own would have counts as the walk's
  (`tests/test_session_walks.py::test_the_sessions_walks_leave_out_one_anothers_own_doing`,
  `::test_note_own_records_rows_staged_outside_decide_without_a_move`, `::test_writing_the_own_record_alone_never_moves_the_focus_token`,
  `tests/test_assist_turn.py::test_a_spoken_edit_is_the_walks_own_doing`).

**Stage 1t: the tag question** (`tests/test_review_followups_tag.py`)

- **A tag question is a third kind of follow-up item** (2026-11-27; `followups.answer_ids`, `tag_stage`, `review_decide._tag_answer`,
  `review_pass.options`; `::test_a_tag_question_is_an_item_with_its_answers`): it offers Right, Not right, Not sure and one named option per kind
  (`kind:<key>`, kind `kind_f`, `named: True`, the label his configured name, set by Python from the entry's `kinds`), None of them on a
  nothing-fits question (and no Right or Not right there), only Right, Not right and Not sure on a signal. A client's option id is taken only when
  `followups.tag_stage` finds it among the entry's own `answer_ids`. The label "A question about a tag" is `lifecycle.ORDER`'s last entry.
- **A correction is two tray rows that both decide one item** (2026-11-27; `tray._tag_answer`, `_tag_key`, `_with_partners`; `::test_a_kind_stages_the_record_and_the_tag`,
  `::test_both_rows_go_in_one_batch_from_the_opened_tasks_apply`): the record under `f:tag:<id>` and a `tag` row under `<id>:tags:<list>`, the same
  key the opened task's picker uses. An Apply of some keys takes the partner of either, so both are one batch and one History Undo. Take back
  deletes every row that decides the item; a row the picker rewrote decides nothing and is left. A new correction over a pick already in the tray
  replaces it: the newest word wins (the lead's ruling, 2026-11-27).
- **Every tag answer is checked by content at Apply** (2026-11-27; `tray._agrees`, `_holds`, `changes_for(..., whole=)`, `TAG_CHANGED`;
  `::test_a_correction_goes_only_with_the_tag_it_says`, `::test_right_or_none_beside_a_tag_that_says_otherwise_is_left_out`,
  `::test_right_on_a_signal_goes_only_beside_a_list_that_keeps_it`): a correction is written only beside the row under its tag key that holds what it
  says (the kind equal to `now`, the asked signal left out); Right or None of them only while no row under that key says otherwise (the kind equal
  to what the answer says was right, the asked signal still there); Not sure is unchecked. A left-out answer reads `tray.TAG_CHANGED`
  ("Not written: the tag was changed on the task after your answer.") and his pick applies as his own. A question that went (reopened, merged, list
  his, version changed, three weeks) is `NOT_ASKED` for the record and for the rule's tag row (a row the picker rewrote applies as his pick;
  `::test_a_question_gone_leaves_out_only_the_rules_rows`).
- **The tray's delete of an `f:tag:` row takes the rows it decides with it, on the server** (2026-11-27; `tray.write`; `::test_a_tag_row_whose_answer_was_taken_out_alone_is_not_written`):
  read from the `have` map the write already read, so a delete of any other key runs the statements it ran before. `tray.TAG_ALONE` ("Not
  written: the answer this tag went with was taken out of the tray.") is the last defence for a row gone some other way. A picker-rewritten row is kept
  (`::test_take_back_leaves_a_tag_the_picker_rewrote`).
- **"Not right" on a kind stages nothing** (2026-11-27; `review_decide.NO_KIND` "say or pick the kind it was", 400 from the route): the page's Not
  right on a kind is a toggle and no press (page.md), by voice it asks "Which kind was it?" (voice.md); on a signal question it is an answer. The
  record is written with `how` `review`, so a spoken Apply (connector, skill, said) is also his own and a tagging run can no longer overwrite the list
  (`definitions.owner_batch`). No outside path stages a tag answer: `POST /api/tray/ops` strips `decides`, `stage_changes` refuses both ops, chat
  cannot name them (`::test_no_outside_path_stages_a_tag_answer`).
- **A database with no tag question answers every Review route and tool as before** (2026-11-27; `::test_with_no_tag_question_review_answers_as_before`):
  `/api/review`, the pass, `/count`, `tray.summary` and every option are equal before and after the model tags every task; every new branch runs
  only for an `f:tag:` key or a tag answer's row. `followups.py`'s allowed names for the Review modules gained `answer_ids`, `tag_stage`, `TAG_LABELS`,
  `KIND` and `TAG_LISTS` (`tests/test_followups.py::test_only_the_job_and_the_toast_route_write_the_table`).
- **A planned task has no fade day, and Review reads its open rows through `plans.open_rows` in ONE statement** (2026-11-28, the planned day, stage 1; `lifecycle.fade_at` returns None for a row with `planned`,
  `review_queue.queue`, `items`, `task_item` and `count`, the nightly expire and snapshot read `plans.open_rows`): a planned open task neither fades nor is offered as fading while the plan stands, passed or not,
  and clearing the plan restores both; `last_call_at` and lapsing do not read it. The plan read is folded into the read Review already made, so `TYPED_STMTS` (265) and `VOICE_STMTS` (155) in
  `tests/test_assist_api.py` did not move. A database with no plans answers every Review route and tool as before (the row carries no `planned` key). Tests:
  `tests/test_plans_op.py::test_a_planned_task_neither_fades_nor_is_warned_and_clearing_restores_both`, `::test_with_no_plans_review_reads_as_before`, `::test_the_nightly_snapshot_reads_the_plan_as_review_does`.
- **`<id>:plan` in the tray decides nothing** (2026-11-28; `tray.decides_of` answers None for it, and a plan is no option of `review_pass.options`): it may ride beside any decision (keep, and plan it for
  Thursday) and only the server sets `decides`. Test: `tests/test_plans_op.py::test_a_plan_row_in_the_tray_decides_nothing_and_applies`.
- **Review's spoken card names a plan only for a task that has one, and a voice plan is `review_mcp.plan_entry`** (2026-11-28, the plan by voice, stage 3; `spoken.plan_fact`, `spoken._line`, `_task_sentences`): the card
  says ", planned for Thursday" (", it was planned for Tuesday" for a passed day, never "overdue", "slipped" or "late") after the task's date, and `plan_fact` says nothing for a row without a plan or whose status is not open,
  so the said recording stands word for word; a card at the 45-word cap can lose its last sentence to the plan's three words (pinned as said). A plan set by voice is written only through
  `review_mcp.plan_entry` under `<id>:plan`, never through `review_decide`. Tests: `tests/test_plan_voice_hear.py::test_a_task_with_no_plan_is_said_word_for_word_as_before`,
  `::test_reviews_card_names_a_plan_only_when_the_task_has_one`, `::test_the_longest_cards_with_a_plan_are_said_as_pinned_here`, `tests/test_plan_voice_edit.py::test_the_label_is_the_pages`.
- **Review mode never reads a screen word, never offers `assistant_edit`, and a turn that opened in Review mode is refused it** (2026-11-29, the calendar's Edit menu and Talk; `aloud/match.py` `_screen_words`, `core.turn(screen=)`,
  `mcp_server.aloud_names`, `assistant_edit`'s `edit_review`, `review_mcp.edit_many`; details in `voice.md` and `assistant.md`): the screen reaches only `assist.take`, so `turns.take` and the Review sentence path never see it, and a
  Review-only session answers a say the same with and without a `screen`; a session started for Review only is never offered the tool, and a turn that OPENED in Review mode and later became Assist mode (by calling `assistant_view`)
  is refused it too. `review_mcp.edit` (`focus_edit`) answers key for key and word for word as at `c9cae66` in both modes: its op-building moved into `_edit_ops` and its answers are proven against that commit (7 Review cases). A
  database without the new columns answers every Review route and tool key for key as before (`screen_of` never raises on a file without it). Tests: `tests/test_screen_voice.py::test_review_mode_never_reads_a_screen_word`,
  `::test_a_review_only_say_is_the_same_with_and_without_a_screen`, `tests/test_assistant_edit.py::test_it_is_refused_in_review_mode_and_with_the_switch_off`, `::test_review_modes_focus_edit_answers_as_at_the_base`,
  `::test_a_review_only_session_lists_as_before_and_an_assist_session_gets_the_tool`; the golden walk and the said recording pass unedited.
- **The Apply question says a new name Claude staged, and its answer is then marked as data** (2026-12-11, the owner's answer of 2026-12-10;
  `review_mcp._read_back`, `_claude_staged`, `apply`, `_with_data(…, force=named)`): "Two changes were staged by Claude: renamed to “…”, a note
  added." for a rename of origin `assistant`; the review tools' `review_apply` confirm answer then carries `data`, and Review aloud's
  `turns._answer` marks the reply `others`. With no new name in the question no key is added. Review mode's read-back right after the edit and
  every take-back keep "renamed" (`tests/golden/review_said.json` is not re-recorded). The rule, its caps and its tests are in `assistant.md`
  (the rename read-back); `tests/test_rename_read_back.py::test_the_review_tools_apply_answer_is_marked_too`.
