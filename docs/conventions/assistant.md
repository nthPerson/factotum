# Conventions: The assistant (Assist mode, the focus, cards, web lookups, your sources, stepping, the voice guide)

Moved whole from `CLAUDE.md` on 2026-11-26 (nothing reworded). Read this file before touching this area; each bullet names the
code and, where one exists, the test that pins it. The always-loaded rules are in `CLAUDE.md`; the other areas are beside this file.

- **The focus token is `"<walk id>.<cursor_rev>"`, taken when the turn OPENS, never re-read inside the write, and the guard fails closed in
  Assist mode** (2026-11-23, Ruling 8; `focus.token`, `session.guard(token=, need_heard=)`, `assistant_guard`, `open_claude(focus=)`): a
  write that re-reads `focus.current()` makes the guard a no-op. `guard(token=None)`, and `assistant_guard` with `claude_focus` NULL, on a
  session whose `mode` is `assist` raise `Dropped("moved")`, so a caller that forgot the token stages nothing (a fresh Assist session with
  nothing in focus included). In Assist mode always `open_claude(…, focus=token)`, and `claude_viewed` is set after it (`close_claude`
  clears both). A token can come back (ABA: a walk whose cursor did not move gives its old token), so every route that moves the focus
  also counts a press. Tests: `tests/test_assist_focus.py::test_a_fresh_assist_session_with_nothing_in_focus_fails_closed`,
  `tests/test_assist_turn.py::test_the_token_is_taken_when_the_turn_opens`, `tests/test_assist_api.py::test_a_claude_turn_holds_the_token_the_line_was_said_under`.
- **A spoken change needs the focus HEARD, and only the page holding the page token, or a typed turn, makes it heard** (2026-11-23, W2;
  `need_heard`, `focus.heard`, `POST /api/assistant/heard`, `api._holds`, `_said_under`): a voice turn never marks anything heard; the heard
  route marks only keys the server said to that page under that token (kept in memory, the newest 64 tokens of the live session) and
  compares the token's SHA-256 with `hmac.compare_digest`; a typed turn marks the focus heard inside its change's own write (a typed view,
  its first page). A new list is pending until heard, and a place means the working list meanwhile (W8). Tests:
  `tests/test_assist_focus.py::test_a_spoken_change_waits_until_the_focus_was_heard`,
  `::test_a_new_list_is_pending_until_heard_and_places_resolve_against_the_list_before`,
  `tests/test_assist_api.py::test_heard_from_a_page_that_does_not_hold_the_session_is_409`.
- **A compound always asks** (2026-11-23, Ruling 12, `confirm.needs_ask(…, compound=True)` → `unheard` for EVERY change): "pin the second
  one" moves the focus there, reads its line and asks, as "drop the second one" does (design §5.5's Change row, decision 6); a close on a
  focus that came by a name, the model or a choice always asks (`ASKED_HOWS`). A change `needs_ask` does not know raises, never stages
  (`tests/test_assist_match.py::test_a_compound_always_asks_whatever_the_change`, `tests/test_assist_turn.py::test_a_close_on_a_named_focus_or_a_compound_always_asks`).
- **A note's text is `Ask.said`, never `rest`** (2026-11-23, Ruling 14, `match._said_after`): `rest` is what the row matched, normalised
  (a dictated note would lose its capitals, apostrophes and punctuation); `said` is the words after the lead exactly as given, outer
  whitespace trimmed. A note whose `said` is None is asked again, never written from `rest`; one over `mcp_server.NOTE_MAX` is refused, never cut; a
  typed colon after the lead ("note: …") is read in Assist mode only (`tests/test_assist_match.py::test_a_note_keeps_the_words_as_said`,
  `tests/test_assist_turn.py::test_a_note_is_written_as_said_and_never_cut`).
- **The model's rows have origin `assistant` and never go through `assist._stage`** (2026-11-23, Task 8): `_stage` writes origin `said`
  and the owner's undo record (`last_act_json`), so a row a stranger's text steered would count as the owner's word (the hourly cap,
  `known_recipients`, his "undo"). The model decides through `walk.decide` with origin `assistant` and edits through `review_mcp.edit`,
  whose Assist branch ends with `walk.note_own`. Never build the model's context with `assist.context` either: its source `said` and its
  `apply_as` make an Apply the owner's (`tests/test_mcp_assist.py::test_the_models_edit_is_the_walks_own_doing`).
- **The wrapper records from the RESULT, never the arguments, and hands the model nothing when its record fails** (2026-11-23, W4;
  `mcp_server._aloud_call`, `_record`, `_held`, `ALOUD_RECORDS`): every tool of `ASSISTANT_TOOLS` has a `Record` (an assert at import), so a
  new tool needs one (its ids finder, whether it carries others' text, kind, label, ref) or it is refused before it runs. A result over
  `RESULT_CAP` records only the ids the model can read, as task references (`_held`: never bare digits, a date or an amount). A failed
  record answers `not_recorded`, or `done_unrecorded` after a write that landed, and the answer itself is never handed over
  (`tests/test_mcp_aloud.py::test_every_aloud_tool_records_what_it_returned`, `::test_a_tool_whose_record_fails_hands_the_model_nothing`,
  `tests/test_mcp_assist.py::test_the_long_result_filter_reads_task_references_only`).
- **"Seen" means returned by a tool in this session, an id the model asked for by its number included (Ruling 18), and every ref the model
  acts on must be seen** (2026-11-23, F2; `focus.seen_of`): `assistant_focus`, `walk_move` `to` and `focus_more` refuse an unseen ref (the
  open turn's own focus key excepted), and the refs the message hands the model are recorded seen (how `message`) before its line is
  written. Do not "fix" Ruling 18 by leaving out asked-for ids: a model that may read any task reaches one by title through search anyway;
  what protects the owner is that the server says the line, nothing changes in that turn, a change needs the line heard, and a close on a
  model's focus is asked (`tests/test_mcp_assist.py::test_focus_takes_only_refs_the_server_gave`, `::test_a_task_looked_up_by_number_is_seen_by_design`).
- **`waiting_on` by name, in Assist mode only** (2026-11-23, Ruling 19; `review_mcp.ASSIST_EDIT_FIELDS`, `_who`, `WHO_MAX` 120): never an
  address or a link (any "@", an email or web address), refused over 120 characters and never cut; a name set on a task that waits on
  nobody empties `counterpart` (`review_mcp.edit`: the page's edWho, where the box read "is for"), a name set on a task that already
  waits on someone keeps it; a clear on a task that waits on nobody stages nothing. The row's key is `<id>:edit-who`, and a turn says
  one taken back "its waiting on left as it was" (`review_mcp.FIELD_SAID["who"]`, 2026-11-24), never "waiting on someone named". Review mode's `focus_edit` is the old tool key for key
  (`tests/test_mcp_assist.py::test_waiting_on_is_a_name_never_an_address`, `::test_waiting_on_follows_the_pages_who_box`,
  `::test_review_mode_edit_answers_as_at_1c72b59`). `known_recipients` reads `waiting_on`, which is why the address rule matters.
- **`names_task`: a one-word name counts only written capitalised mid-sentence, and never as a common word** (2026-11-23, Rulings 21, 25;
  `assistant.names_task`, `common_words`, `CALENDAR_WORDS`): in Assist mode a model sentence naming a task of the turn's refs is dropped
  (Factotum says names). A name of two words or more counts as whole words in order; a one-word name only capitalised and not first, never
  a weekday or month, a configured project or alias, a person's name the open tasks know, nor in a sentence in capitals only; a script with
  no spaces, the name's whole run or its first six characters. Without the exemptions 17 of 36 ordinary sentences were silenced; do not
  remove them, nor widen the no-space rule to any two characters (`tests/test_assist_assistant.py::test_names_task_ruling_21`,
  `::test_ruling_25_exemptions`). Known and deferred: a stranger's display name that became a counterpart exempts that word.
- **`to_review` clears a standing Assist question, the switch route counts a press, and the routes that move the focus or switch the mode
  drop the open Claude turn** (2026-11-23, Task 10 item 5a and M9; `focus.to_review`, `/api/assistant/review`, `/api/assistant/focus`,
  `api._drop_claude`): a Review "yes" must never answer an Assist question, nor apply the tray with Review's cause and mark the day
  reviewed. Other press routes leave the turn to the next say (its writes are refused already)
  (`tests/test_assist_api.py::test_a_switch_to_review_clears_a_standing_assist_apply_question`, `::test_a_tap_or_a_switch_drops_the_open_claude_turn`).
- **A session row leaves the server only through `session.public`** (2026-11-23, Ruling 7; `session.PUBLIC`: id, device, started_at,
  ended_at, pass_id, mode): an allowlist, so a column added later stays on the server unless named there; never a nonce, a question with
  its token, the open Claude turn, the page token's hash, the focus or a record. Python callers still get the whole row. Before it the
  start route sent the whole row (`tests/test_aloud_public.py`).
- **The MODE decides what a voice session may do off Review, never the page token** (2026-11-24, Ruling 11 of stage 2B;
  `web/app.js` `render`'s end and pause statement, `aloudSurface`, `aloudElsewhere`, `aloudFocusOpen`, `aloudFollowWant`, the second
  capture keydown, `body.aloud-aok`): a Review-mode session, token or not, is ended by leaving the Review tab ("left"), paused under a
  task page ("page"), has the media keys on Review only, posts no focus and is not followed, exactly as at 8fb301c; only a session in
  Assist mode lives across tabs. Every new behaviour off Review is gated on `aloudMode() === 'assist'` (or a remote session in Assist
  mode), never on `aloudAssistOk()` or a held token: a token session in Review mode is the shape every real page is in with the
  switch on, and the differential holds it to the frozen page (`tests/test_aloud_page_parity.py`, shape `token`;
  `tests/test_assist_page.py::test_a_review_mode_session_ends_off_review_and_pauses_under_a_task_page_as_deployed`). An answer with
  no `mode` keeps the mode the page has (`aloudModeFrom`; drift A01). Carrying Review aloud across tabs would be the owner's call.
- **In Assist mode a cut line is heard only after a press the server CERTAINLY counts** (2026-11-24, Planner's call 27 and review
  6-B's I1; `aloudCountsSure`, `aloudTagCut`, `aloudHeard`): the page reports a focus line or a list page heard (`POST
  /api/assistant/heard`) when the tag's LAST clip ended, or when such a press cut a tag whose clip had begun: a Review key on the
  Review tab, a stack row (`[data-press]`, not while the settle guard holds it), a row's own action button (`#panel [data-act]`), a
  Review option or the tray's Apply. Never `aloudCountsElsewhere` (the generous guess, kept only for dropping the page's own question
  and reply), never a key off Review, never Listen, Yes / No or a typed send. A new control that should make a half-said line heard
  posts to a press route the server certainly counts AND joins `aloudCountsSure`
  (`tests/test_assist_page.py::test_a_half_said_line_is_heard_only_after_a_press_the_server_certainly_counts`). Known and left: a
  tray op that changed nothing and a focus tap the server refuses as `moved` count no press, yet are "certain" here.
- **The page token lives only in `aloud.pageToken`, in memory** (2026-11-24; `tests/test_aloud_page_parity.py::test_the_page_token_lives_only_in_memory`,
  `TOKEN_USERS`, `test_the_token_scan_sees_every_plant`): written by `aloudOpen` (the only reader of the start's `page_token`) and
  `aloudEnd`, compared with null by `aloudAssistOk`, sent as `page_token` only by `aloudHeard` (to `/api/assistant/heard`) and
  `aloudFocusPost` (to `/api/assistant/focus`); never in storage, the DOM, history, a toast, another request or a log, never through
  an alias of `aloud` or a computed member (`COMPUTED_ALOUD_OK` is empty). A new user is a `TOKEN_USERS` entry made on purpose. Only
  `aloudSurface` and `aloudWhere` read `ui.tab` / `ui.page` (`TAB_READERS`).
- **Pruning never touches a live session, Review's walks or a thread of another origin** (2026-11-24, Ruling 4; `report.prune_assistant`,
  `walk.prune_ended`, `Scheduler._prune_assistant`, `tests/test_assist_prune.py`): only what a session that ended before the cut left
  (its thread of origin `assistant` and that thread's messages, `assistant_seen`, `assistant_read`, its ended `list` / `one` walks with
  their items, and since 1v its `assistant_stats` rows), by the same `review.aloud.turns_keep_days` as `aloud_turns`; the session row stays with `thread_id` NULL (its walk ids
  dangle: every reader reads live walks only). A new table a session writes joins `ASSISTANT_PRUNED` and the test, or it grows for
  ever. The prune is committed before `lifecycle.expire` reads.
- **Stepping is a per-row hook Review's kind never has** (2026-11-24, stage 3; `walk.Kind.steps_when`, `walk.decide`'s advance rule,
  `walk.step`, `session_walks.LIST`): a `list` steps only once its row says `stepping` (`steps_when` reads the row taken inside the
  write); Review's kind has `steps=True` and `steps_when` None, so `decide`'s `or` short-circuits before the hook is read, and
  `walk.step` refuses Review's walk and a `one` with a ValueError BEFORE any `BEGIN` (no transaction left open). A list's `next`,
  `back`, `first` and `continue` exist only while it steps, its checkpoint is `review_pass._cap` looked up when called, and a
  decision (done, drop, later) on the undecided item in front moves on while pin and an edit stay. Never give Review's kind a
  `steps_when`, never let a stepping move write outside `_Write.save` (`cursor_rev`)
  (`tests/test_walk_step.py::test_reviews_kind_never_reads_the_stepping_hook`, `test_step_refuses_reviews_walk`,
  `tests/test_session_walks.py`'s registration test pins the list's cap).
- **The Walk rows move the STEPPING working list from its own cursor, and "keep" outside Review stamps nothing** (2026-11-24;
  `match.WALKS`, `assist._walk`, `focus.walk_move`): tried in Assist mode only, after references and changes, never in Review mode
  whatever Review's table answered; each move reads the list's cursor inside the guarded write under the focus token the turn
  opened with (a stale place or a press drops it; a task tapped between leaves the stepping), and a token-less turn passes only while
  nothing is in front (`_T.write(idle_ok=True)`: the checkpoint, the end). "keep" there is next: no tray row, no
  `last_reviewed_at`, no offered stamp (`tests/test_assist_step.py::test_keep_outside_review_stamps_nothing`,
  `test_next_from_a_stale_place_moves_nothing`, `test_a_tapped_task_between_keeps_the_stepping`,
  `test_review_mode_never_tries_a_walk_row_whatever_reviews_table_answers`; `tests/test_walk_step.py::test_stepping_stamps_no_task`).
- **A task is made at once only from the owner's own heard words; everything else is a card** (2026-11-24, Planner's calls 10 to 13;
  `capture.dictated`, `assist.model_add`, `cards.make`): the fast path's capture reads his dictation (`Ask.said`); the model's
  `add_task` makes a task only when EVERY word argument is a run of what he said in that turn, and the name is the SLICE of his
  heard text `capture.dictated` returns (his capitals), never the model's string; homoglyphs, reordered words, a list's task name, an
  unsaid day, time or project all become a card. A card is never an `evidence` row and never on Review. A new path that creates a
  task for the voice goes through one of these two, never `batches.apply` with the model's words. A run of his words that follows a
  negation word of his (`capture.negated_before`, `NEGATIONS`: "don't" before "pay the invoice") is a card too (the fix pass,
  2026-11-24: the model's sub-run made a task named "pay the invoice" at once), while a run that itself begins with the negation
  is his own name and is made; and what is SAID of a new task is its whole stored name (`assist._whole_name`), never
  `spoken.short`, which cuts at the first comma after three words
  (`tests/test_assist_add.py::test_the_model_cannot_make_a_task_from_words_he_did_not_say`,
  `test_a_composed_add_is_a_card_and_writes_no_evidence`, `tests/test_capture.py::test_dictated_returns_his_own_run`,
  `tests/test_mcp_assist.py`'s no-create test, which allows `by_hand.add` and `batches.apply` for `add_task` only).
- **A task card's body is an ALLOWLIST, enforced by `cards.make` and checked again at accept** (2026-11-24, the review's HOLD on
  Task 2; `cards.allowed`, `BODY_KEYS`): name = the title always, a real `YYYY-MM-DD` day, a configured project, at most one bare
  `fire_at` strictly after the owner's now and within a year; whatever else a caller passes is dropped, and `accept` re-reads the
  stored body through the same check at its own `now` (a row other code wrote, a reminder now past: `reminder_not_set`). Never widen
  it for a convenience: "accept" makes a task he only heard the title of
  (`tests/test_holding_cards.py::test_a_hostile_card_makes_only_what_it_said`, `test_a_body_with_unknown_keys_keeps_the_allowlist_only`,
  `test_an_accept_after_historys_undo_reopens_with_the_allowlisted_fields_only`).
- **A card is heard only through the holding page's report for a card this session's clips said** (2026-11-24, the tag fix
  a51d590; `api._tag_reply`, `_note_card`, `POST /api/cards/{id}/heard`, `assist.said_card`): every clip of a card's sentence carries
  `{card: id}` and no other tag; the server remembers which cards it sent the holder's page; the heard route answers 409
  `not_said` for any other card and `not_holder` for another page; a typed turn marks the card heard in its own write. A spoken
  "accept" or "discard" before heard says the card again and changes nothing. A new place that says a card says it through
  `said_card` (fast path) or with `tag={"card": id}` (model path) and `card_words`
  (`tests/test_cards_api.py::test_a_card_not_said_to_this_session_cannot_be_heard`,
  `test_whats_waiting_tags_the_cards_clips_and_heard_lets_accept_act`, `test_a_card_sentence_not_said_is_not_tagged_and_cannot_be_heard`;
  `tests/test_assist_add.py::test_accept_before_the_card_was_heard_reads_it_again`).
- **"Undo" takes back ONE act, the newest, by its kind, and never a task changed since** (2026-11-24, Planner's call 20;
  `aloud_sessions.last_act_json` kinds: absent = a fast-path tray write, `batch` = an add, `card` = a card decision; `assist._undo`,
  `_undo_act`, `changed_since`, `card_changed`): each act stores the session's `presses`, so a tap since makes "undo" the tap's
  ("Nothing to undo here …"); `batches.undo` of a create drops the task whatever it holds, so the voice and `POST
  /api/cards/{id}/undo` check `changed_since` first (a later batch, not undone, wrote a field of the task) and keep it, said "Undo
  it on the screen" / 409 `changed` (`tests/test_assist_add.py::test_undo_takes_back_only_the_sessions_newest_act`,
  `test_undo_after_an_undone_rename_takes_the_add_back`, `tests/test_cards_api.py::test_the_undo_route_keeps_a_task_changed_since_the_accept`).
- **A voice add is two transactions, under `by_hand._ADD_LOCK` taken BEFORE the write** (2026-11-24, Planner's call 18;
  `by_hand.add`, `assist.after_add`): `_ADD_LOCK` is an `RLock` since stage 3 because the guarded write inside it may take it again;
  the add commits its `ui` batch (cause `{by: "said", session}`, key `voice-<session>-<seq>`), then a second short write on a
  connection of its own records the act and brings the task into focus only if the turn is still the newest and no press came since
  (a press between leaves the task made and the focus where the tap put it). The lock order stays `turn_lock`, `chat._CREATE_LOCK`,
  `by_hand._ADD_LOCK`, `commit_lock` (`tests/test_by_hand_voice.py::test_the_add_lock_is_reentrant`,
  `tests/test_assist_add.py::test_a_press_between_the_add_and_its_focus_leaves_the_focus`).
- **An accepted card whose batch was undone READS waiting; the column is not rewritten** (2026-11-24; `cards.get` joins `batches`
  for `undone_at`): History's Undo of an accept puts the card back without touching `cards`, a second accept reopens the dropped task,
  and the old build (which never reads `cards`) can undo the batch on its own. Read a card's state through `cards.get` /
  `cards.waiting`, never the raw column (`tests/test_holding_cards.py::test_accept_is_one_batch_and_undo_puts_the_card_back`,
  `test_an_accepted_card_is_never_pruned_while_it_waits_again`).
- **An accept's card write and its `batch_id` commit with the batch, or nothing is kept** (2026-12-11; `cards.accept`, `_link_batch`, `_NotMade`,
  `batches.apply(before_commit=)`, core.md): the card's accepted write rides in the batch's transaction, and `_link_batch`, called before the
  batch's commit, names the batch on the card; so a crash or an error anywhere leaves the card waiting with no task, or accepted with its batch
  named (stage 3's window, an accepted card with `batch_id` NULL that no undo could find, is closed). When every change is skipped, `_NotMade`
  rolls the card's write back with the batch: the card is as it was, its `rev` unchanged (it was put back with `rev` + 2 before), and accept
  raises `ValueError` with the skip's reason. The read-side derivation `cards._BATCH` stays for rows an older build left; `cards.prune` and the
  expiry still read the raw column (OPEN_POINTS). **A reopen after History's undo sets the card's reminder again:** the reopen batch adds, as
  `add_reminder` ops, the card's reminders still ahead that the task does not already hold pending or snoozed; `reminder_not_set` is true only
  when a reminder was dropped because its time passed, or the answer is "already". Tests: `tests/test_card_accept_crash.py`
  (`::test_a_crash_at_any_commit_of_an_accept_leaves_nothing_or_the_whole_accept`, `::test_every_change_skipped_raises_and_changes_nothing`,
  `::test_an_accept_its_history_undo_and_the_reopen_as_before`).
- **The capture and card sentences carry no colon, and a card's title is said inside “…” as others' words** (2026-11-24;
  `assist.SAID`, `cards.WORDS`, `card_words`, `_card_name`): a listener hears only full stops and commas; the title is the model's or a
  stranger's, so it is quoted, its own quote marks taken out, and marked `others`; a new sentence joins the tables the forbidden-word
  tests read (`tests/test_assist_add.py::test_a_cards_name_is_quoted_and_marked_others`,
  `tests/test_holding_cards.py::test_the_card_words_pass_the_checks`, `tests/test_assist_step.py::test_the_walk_words_pass_the_checks`,
  `tests/test_stage4_agent.py`'s central check, which now reads `cards.WORDS` and `assist.SAID`).
- **The holding place reads only where it says so, and keeps its own clock** (2026-11-24): `GET /api/cards` and `GET
  /api/cards/next` read on a `query_only` connection and mark nothing (`next` is for stage 4's gap; no stage-3 page plays it);
  `assistant.cards.keep_days` is file-only (90 in the three YAML files, no `SETTINGS_KEYS` / `DEFAULTS` entry), and the nightly
  `Scheduler._prune_cards` runs in a savepoint whose failure costs only itself
  (`tests/test_cards_api.py::test_next_reads_only`, `tests/test_holding_cards.py::test_keep_days_in_the_three_files`,
  `test_a_locked_database_costs_the_cards_prune_only`).
- **Nothing leaves the machine but a question the owner said or said yes to** (2026-11-24, stage 4; design §6.1 B4, §6.4 L3;
  `outside.request`, `own_words`, `check_question`): a lookup goes at once (`confirmed_by` `own_words`) only when `own_words` finds
  EVERY word of the cleaned question in `aloud_turns.heard` of the turn that asked, read inside the write, never the model's account
  of what he said; the whole question is compared by its own tokeniser, and any character that is not an ASCII letter, digit, space
  or one of `OWN_MARKS`, a length over 200 or a domain-like word makes it not his own, so it is asked first. Never read it through
  `match.normalise` (the review's hold H1: that deletes non-Latin characters, so a phone number in Arabic-Indic digits counted as his).
  `check_question` refuses a question with an address, a handle, five digits in a run, a long token, a secret's prefix, a control or
  format character or a non-ASCII digit, before anything is stored (`tests/test_outside_pure.py::test_own_words_reads_only_the_heard_text`,
  `test_own_words_refuses_words_the_comparison_cannot_see`, `test_own_words_compares_the_whole_question_property`,
  `test_check_question_refuses_every_listed_form`; `tests/test_lookups.py::test_his_own_words_go_at_once_said_and_logged`,
  `test_a_question_with_a_word_he_did_not_say_asks_and_sends_nothing`).
- **No tool reaches `outside.confirm`, `edit_token` or `decline`; a model can never confirm a lookup** (2026-11-24; `outside.confirm`'s two
  callers, `aloud.assist._answer` and `POST /api/lookups/{id}/confirm`): the yes is the session question's single-use token (under
  `session.CONFIRM_KEY`, bound to the lookup and the SHA-256 of the STORED question, ten minutes, taken once) or, for a question he
  edited on the card, the row's own token minted by `/edit` only for the page holding the session and compared in constant time. A
  new caller is a hole: `tests/lookup_helpers.callers` follows every way a module can name the three (attribute, alias, `from …
  import`, `getattr`, `vars`, `__dict__`) and the any-surface test puts the stolen question back before every tool call of every
  surface (`tests/test_lookups.py::test_no_tool_on_any_surface_can_confirm_a_lookup`, `test_the_caller_scan_follows_every_way_of_naming_the_yes`,
  `test_the_token_is_the_question_asked_and_no_other`; `tests/test_lookup_routes.py::test_edit_and_confirm_only_from_the_holding_page`).
- **The web switches are OFF when absent and read at the moment something would leave** (2026-11-24, Ruling 1 of stage 4 and the
  fix round's H1; `outside.switches`, `_off`, `Lookups._take`): `assistant.web.enabled` and `assistant.web.fetch` default False (the
  design said on; one line each in `DEFAULTS` / `ON_WHEN_NEW` turns it, told at the deploy), in neither `PAID_SWITCHES` nor
  `ON_WHEN_NEW`. `switches` reads the config with the Settings rows fresh on the WRITING connection at the ask, at every yes (voice,
  tap, the edited confirm route) and at the worker's take, where `fetch` is the row's AND today's switch: an untick after the ask or
  the queue fails the lookup `off` with no reader and no egress row, and takes WebFetch away from a queued one. Never decide from
  what was stored at the ask (`tests/test_lookups.py::test_web_switched_off_after_the_ask_a_yes_sends_nothing`,
  `test_an_own_words_lookup_queued_then_switched_off_never_starts`, `test_read_whole_pages_switched_off_after_the_queue_takes_webfetch_away`,
  `test_request_reads_the_switch_fresh`; `tests/test_lookup_routes.py::test_the_edited_yes_after_web_lookups_were_switched_off_sends_nothing`;
  `tests/test_outside_schema.py::test_the_new_keys_and_their_defaults`).
- **The `egress` row is written before anything leaves, and a failed write sends nothing** (2026-11-24; `egress.write`, `Lookups._take`,
  `sources.call`): a lookup's row goes in the same write that marks it running, committed BEFORE `reader.run` (a failed write fails the
  lookup `refused`, no reader); a source call's session count and row are one `BEGIN IMMEDIATE`, committed before the request
  (`not_recorded` otherwise); `ok` stays NULL until known, and a start marks a lookup's row with no outcome `ok` 0
  (`outside.lost_at_start`). `what` is the question or the call's stripped arguments on one line, at most 300 characters; never a
  token, never a result (`tests/test_lookups.py::test_the_egress_row_is_written_before_the_reader_and_a_failed_write_starts_nothing`,
  `tests/test_sources.py::test_a_call_writes_its_egress_row_before_the_request`, `test_egress_write_records_what_left_on_one_line_and_never_commits`,
  `tests/test_lookups.py::test_a_start_marks_unfinished_lookups_lost`).
- **The reader is its own loop with one command line, an allowlisted environment and a start check that fails closed** (2026-11-24;
  `reader.command`, `env`, `run`, `outside.reader_check`): never `runner.run` (unchanged for every other kind), never `--bare` or
  `--resume`; `--tools` and `--allowedTools` exactly WebSearch (and WebFetch when whole pages are on), `--strict-mcp-config` with an
  empty server list, `--setting-sources ""`, `--disable-slash-commands`, `--max-turns 8`, `--max-budget-usd`, `--permission-prompts
  none`, `--settings` naming the one PreToolUse hook; the environment built FROM NOTHING out of `ENV_KEYS` (never os.environ less some
  names), the prompt on stdin, the working folder `<run_dir>/work` empty in a temporary folder outside the repository, removed after.
  An init whose tools are not exactly those, with any MCP server, any skill or an Agent tool, any call to another tool, a WebFetch
  of an address `public_url` refuses, a ninth model call, 2,000 events, a line over 2,000,000 characters or a result before the init
  kills the whole group and throws the answer away whole; the exact error stays in `runs.error` and `lookup-check` prints it, so a
  CLI change that ends every lookup is seen (`tests/test_reader.py::test_the_reader_command_is_exactly_the_design_line`,
  `test_the_reader_holds_the_question_and_the_date_and_nothing_else`, `test_an_init_with_another_tool_a_server_or_a_skill_ends_the_run`,
  `test_a_fetch_of_a_private_address_ends_the_run_and_its_answer_is_thrown_away`, `test_more_than_eight_turns_ends_the_run`,
  `test_a_line_over_the_cap_ends_the_run_at_the_cap`; `tests/test_lookups.py::test_a_failed_reader_leaves_a_failed_row_and_no_card`).
- **`public_url`'s resolver, the reader's Popen and the sources' transport are seams the suite stands in for** (2026-11-24;
  `urlcheck.RESOLVE`, `reader.POPEN`, `mcp_http.TRANSPORT`, `tests/conftest.py` `_no_real_resolve`, `_no_real_reader`, `_no_real_source`):
  each is read at call time; the suite resolves no real name, starts no real `claude` and reaches only 127.0.0.1; a test passes
  `resolve=`, `popen_=` or a transport. `factotum/urlcheck.py` imports the standard library only and runs by its path under
  `python -I` as the hook. DNS rebinding between `public_url`'s answer and WebFetch's own lookup is NOT closed (carried to stage 5)
  (`tests/test_reader.py::test_the_suite_can_start_no_real_claude_and_resolve_no_real_name`, `test_urlcheck_imports_the_standard_library_only`,
  `tests/test_mcp_http.py::test_the_suite_opens_no_real_connection_through_the_default_transport`).
- **A fetched finding needs its host in the run's record of what it fetched; `None` drops every one** (2026-11-24, the security
  review's fail-open fix; `outside.clean_findings(…, fetched_hosts=)`, `ReaderResult.fetched_hosts`): the record is the union of the
  hook's log and the stream's WebFetch hosts (so a hook that never runs, P1, still leaves the stream's); a search finding's address
  must be exactly a link this run's WebSearch results gave, its confidence at most medium. Always pass `res.fetched_hosts`
  (`tests/test_outside_pure.py::test_a_fetched_finding_is_kept_only_when_its_host_is_in_the_record_of_what_was_fetched`,
  `tests/test_reader.py::test_the_record_of_fetched_hosts_is_the_union_of_the_hook_and_the_stream`).
- **A finding stores its allowlist and is said from it, never as Factotum's or his** (2026-11-24; `cards.finding_body` at `make` AND
  on every read, `outside.HOST_RE`, `_claim`, `finding_sentences`, `say_card`, `card_for_model`): a claim over 45 words or 360
  characters (`CLAIM_KEPT_WORDS`, `CLAIM_CHARS`; the prompt asks for 30, `CLAIM_WORDS`: the fix pass kept the band after a real
  36-word answer was lost), with markup, an address, a phone number, a first-person word, `IMPERATIVE_RE` or `COMMAND_RE` (Factotum, a task
  number, "say apply", "accept it" …) is DROPPED, never mended or cut; at most three kept, two said; a host only in a plain host's
  shape (a non-ASCII one dropped at write and at read), said outside the quotes as words ("example org", since `speakable` says a
  dotted host as "a link"), the claim inside “…” with its own quote marks out, the lookup's task named from the database. A finding
  is never an `evidence` row, and the model gets it only as `card_for_model` (never its path) under `data`
  (`tests/test_outside_pure.py::test_clean_findings_drops_what_a_planted_page_writes`, `tests/test_findings.py::test_a_planted_finding_never_reaches_his_ear_as_factotums_or_his_tasks`,
  `test_a_stored_findings_host_is_a_plain_host_on_every_read`, `test_the_model_gets_the_finding_as_marked_data`,
  `tests/test_lookups.py::test_the_finding_cards_body_is_its_allowlist`, `test_a_lookup_writes_no_evidence_row`).
- **A finding is heard only through its tagged clips, and `cut` rides only with a finding's heard report** (2026-11-24, the merge
  c9ca953 and Task 5; `api._card_clips`, `_tag_reply`, `_card_said_here`, `cards.heard(cut=)`, `web/app.js` `aloudHeard(tag, cut)`): every
  clip of a finding's sentence carries `{card: id}`, whether said at a gap (`GET /api/cards/next`, noted for this page) or by "what's
  waiting" (`outside.say_card`, with or without the hint); the heard route asks `_card_said_here` FIRST (409 `not_said`), then marks a
  finding by `cards.heard` and a task card by `cards.mark_heard` (stage 3's body, byte for byte, no `cut`). The page reports heard at
  the finding's last clip's end and `cut: true` (said, not heard) when a press, a pause or a new reading cut one said at a gap. A finding
  is said only at a gap of an Assist-mode session on the page holding it, one a gap, at most two a session, never on the Review tab
  (`tests/test_finding_tag_routes.py::test_a_findings_clips_are_tagged_and_its_heard_report_lets_the_voice_act`,
  `tests/test_outside_page.py::test_a_finding_is_said_only_in_a_gap`, `test_heard_only_at_the_last_clips_end_and_cut_on_a_press`,
  `test_findings_never_on_review_and_review_aloud_unchanged`, `tests/test_findings.py::test_heard_whole_sets_the_card_just_said_and_cut_only_said_at`).
- **From a finding only an `add_note` Python builds is staged; nothing found on the web changes a task by itself** (2026-11-24;
  `outside.note_text`, `stage_note`, `note_yes`, `note_key`, `mcp_server.finding_note`): "Looked up {day}: {claim} ({host})." per
  finding, findings left off the end to fit 600 characters, a claim never cut; staged under `<task>:note-f<card>` (origin `said`,
  `assistant` or `page`), never a `set`, a close or a link. "Add that to the task" means the LOOKUP's task, "add it to this one" the
  focus; it stages at once only on the card just said and heard and a task read out, else the task's line and a `note` question; the
  model's `finding_note` takes only the card just said, and asks unless the task was read out; a task closed meanwhile is `note_closed`
  (`tests/test_outside_pure.py::test_note_text_is_pythons_and_never_cuts_a_claim`, `tests/test_finding_note.py::test_the_note_is_pythons_text_and_undo_takes_it_back`,
  `test_finding_note_takes_only_the_card_just_said`, `test_the_models_note_asks_unless_the_task_was_read_out`,
  `test_add_that_to_the_task_asks_when_the_announcement_was_not_heard`, `test_a_note_writes_no_evidence_row`).
- **A process's tools are decided once, at its start, and a Review-only session never gets the gate or a source** (2026-11-24, Planner's
  call 9; `mcp_server.aloud_names`, `Assistant._start`, `aloud_context`): 31 for a session with `assist_ok` 0 whatever is ticked; with
  `assist_ok` 1, `lookup_request` and `finding_note` while web lookups are on, and each ticked source's `src_*` read tools from the
  listing `source-check` stored (never fetched at the start), only names matching `SRC_NAME_RE` (letters, digits, underscore: a hyphen
  is refused) and never a Factotum tool's name. A tick takes effect at the NEXT session; an untick stops calls at once. The gate and
  source tools are assistant-only (no chat turn, connector or skill), and in Review mode answer `outside_review`
  (`tests/test_lookups.py::test_review_mode_and_review_only_sessions_have_no_lookups`, `test_a_review_only_session_is_stage_3s_with_web_on_and_a_source_ticked`,
  `test_the_kept_process_with_a_source_ticked_lists_only_factotums_tools`, `tests/test_sources_session.py::test_a_source_name_that_is_not_safe_or_is_factotums_is_not_offered`,
  `test_a_settings_change_takes_effect_at_the_next_session`).
- **A `src_` tool is called only through `sources.call`, as others' text that names no task** (2026-11-24; `mcp_server._src_call`,
  `sources.call`, `mcp_http.Client`): Assist mode with a Claude turn open (`moved_on` otherwise), at most `SESSION_CALLS` (40) a session,
  arguments at most 2,000 bytes stripped to the tool's schema, the result cut to the source's cap (1,000 to 20,000 characters, 8,000
  when none) with the token's value scrubbed, marked `data`, recorded (`assistant_read` kind `source`, the strip's "Reading {label}…")
  before it is handed over. The client speaks Streamable HTTP, follows no redirect, verifies TLS with no switch to turn it off, reaches
  https or loopback http only, reads at most 1 MB under a monotonic deadline and ignores proxies from the environment
  (`tests/test_sources.py::test_forty_calls_a_session_then_refused`, `test_a_result_is_cut_to_its_cap_and_marked_as_data`,
  `test_a_result_that_echoes_the_token_never_hands_it_on`, `test_unknown_arguments_are_stripped`,
  `tests/test_sources_session.py::test_a_source_tool_in_review_mode_refuses_and_sends_nothing`, `test_a_source_tool_with_no_claude_turn_open_sends_nothing`,
  `tests/test_mcp_http.py::test_no_redirect_is_followed`, `test_tls_is_verified_and_http_only_to_loopback`).
- **A source's token lives only in `.env`; Settings can only tick what the file declares** (2026-11-24; `sources._token`, `declared`,
  `allowed_problem`, `PUT /api/settings`): `token_env` names the variable and `_token` is the one place it is read; never in the YAML,
  a command line, a Settings value, an answer, an error text or an egress row. `assistant.sources` is file-only; `assistant.allowed`
  takes only a declared source's declared read tools, `enabled` and a cap, and a refusal is a 400 with a `sources.WORDS` sentence that
  writes nothing, not even the body's other keys; `auth: oauth`, a skill and a third party's source are refused. A bearer source
  whose token is not set CAN be ticked (rehearsed 2026-11-24): Settings says "The source's token is not set in .env." and it is not on
  (`sources.on`) until the token is there and the service restarted (`tests/test_sources.py::test_the_token_is_never_on_a_command_line_in_an_answer_or_a_row`,
  `test_settings_can_never_add_a_url_a_secret_or_a_write_tool`, `test_allowed_problem_refuses_every_listed_case`,
  `tests/test_mcp_http.py::test_the_token_goes_only_in_the_authorization_header`, `tests/test_source_check.py::test_source_check_never_prints_the_result_or_the_token`,
  `tests/test_sources_session.py::test_settings_route_refuses_a_bad_allowed_value_before_writing`).
- **The page draws others' words of stage 4 as text and never a link; the net's tables grow on purpose** (2026-11-24, Task 5;
  `findingCardHtml`, `lookupCardHtml`, `whatLeftHtml`, `sourcesSettingsHtml`): a claim, a host and path (no scheme is stored, so no
  `href`), a lookup's question and an egress row's `what` go through `esc`; findings and lookups are never drawn on the Review tab; an
  edited question is sent only by the page holding the session with the row's token (`TOKEN_USERS` `aloudLookupSend`); a lookup's
  older answer never overwrites a newer; the sources' controls save `assistant.allowed` whole and alone (a `GLUE_EDITS` exact edit of
  `renderSettings`); the four new `aloud` fields are on its one line, cleared by `aloudEnd`, each with an "aloudEnd forgets …" drift
  (`tests/test_outside_page.py::test_hostile_claims_titles_and_egress_rows_are_drawn_as_text`, `test_an_edited_question_is_sent_only_from_the_holding_page`,
  `test_a_lookups_older_answer_never_overwrites_a_newer`, `test_the_opened_tasks_findings_are_read_once_and_never_on_review`,
  `test_settings_sources_and_log_what_left`; `tests/test_aloud_page_parity.py`).
- **The prompt's "cannot search the web" holds in Review, review_only, and where the process has no `lookup_request`** (2026-11-24;
  `prompts/assistant.md`): one scope line after the pin pair, and the `finding_note` and `src_` lines say "in assist mode only"; every
  pinned line (`REQUIRED`, `NEW_RULES`) unchanged (`tests/test_findings.py::test_the_finding_note_and_src_lines_hold_in_assist_mode_only`,
  `tests/test_assist_assistant.py::test_the_prompt_ends_a_turn_with_no_text_after_a_view`, `tests/test_review_said.py`). Whether the
  model calls the tool instead of refusing is paid check P2's.
- **A lookup is its own `runs` row and not the session's dollar** (2026-11-24; `Lookups._run`, `usage.FEATURES["lookup"]`,
  `SEARCH_FEE_UNKNOWN`): kind `lookup`, its usage and the reader's exact error; not counted in the `aloud_turn` session budget (design
  §12.1 row 22), counted by the terminal's `--ceiling`; Log → Usage's "Web lookups" carries searches and pages read and says a search's
  own fee may not be in the figure (at API prices, on a subscription not a bill)
  (`tests/test_lookup_routes.py::test_the_usage_line_counts_lookups_searches_and_fetches`, `tests/test_lookup_tool.py::test_the_cli_runs_a_lookup_under_its_ceiling`).
- **A new voice command needs its guide entry or its `NOT_LISTED` line** (2026-11-24, Task 7; `aloud/guide.py`;
  `tests/test_voice_guide.py::test_every_command_the_matcher_knows_is_listed_or_left_out_on_purpose`,
  `::test_every_listed_phrase_is_taken_by_the_real_matcher`, `::test_a_phrase_from_a_table_is_the_tables_own_text`): every key of
  `COMMANDS`, `SESSION_ASKS`, `MODE_ASKS`, `WALKS`, `CARDS` and `CAPTURES` (and the pattern tables' forms) is in `ENTRIES` or in
  `NOT_LISTED` (keyed `"<TABLE>:<key>"`, with the reason); every listed phrase is run through the real `match.match_in` in its named
  state (`state_for`) and must be taken as its entry says; a phrase that comes from a matcher table is read from the table BY KEY
  (`build_entries`, `_take`, `_PREFER`), never retyped, so a renamed command cannot leave a stale line on the screen.
- **`assistant_stats` lives in `STATS_TOOLS`, never in `ASSISTANT_TOOLS`** (2026-11-27, task stats 1v; `mcp_server.STATS_TOOLS`, `aloud_names`, `_offered`,
  `dispatch`'s aloud `tools/list`): the Review-only 31 do not move; every `assist_ok` 1 session, in either mode, lists it right after them (38 with
  lookups and hand-offs on), a Review-only session is refused `review_only`, and the connector's and the skill's `tools/list` stay byte for byte. A
  test that pins a tool list reads its session first: a Review-only pin of 31 never moves, an Assist or Review-mode one gains the name
  (`tests/test_stats_voice_model.py::test_who_has_the_tool`, `tests/test_assist_schema.py` unedited).
- **The model is handed ids and configured names only, and one list or one statistics answer a turn** (2026-11-27; `assistant_stats`,
  `stats_voice.understood`): the answer is `{status, understood: {figure, period, compare, split, project}, say}` or a refusal with its `problem`
  and at most two configured project names as `candidates`; no count, date, rate or person. It shares the turn's one view with `assistant_view`
  (`claude_viewed == seq` → `one_view`), reads the engine never, and writes `claude_viewed` and one `by model` row
  (`tests/test_stats_voice_model.py::test_the_tool_hands_the_model_no_number`). A configured project name may hold a digit and `understood.period`
  may be `last_12_months`: both are ids and names, not counts.
- **The numbers hold** (2026-11-27; `assistant.STATS_NUMBER_RE`, `holds_number`, `_model_sentence`, `_sentence`, `_release`, `_release_numbers`,
  `_say`): in an `assist_ok` session a model sentence holding a digit or a number word switches the hold on and what would be SAID waits in
  `t.num_held` (it is judged when it comes, as today; only its saying waits), released in order before the next server sentence, after a statistics
  answer or at the turn's end, so a turn that never calls the tool says the same words in the same order, later; once the turn called the tool
  (any call, `t.stats_called`) a matching sentence is dropped, never said, never on the card, never in the thread's `not_said`. The pattern was
  wrong in the plan (`\b(?:\d|…)\b` matched one-digit numbers only; "That was 14 tasks." was said, caught by the required adversarial test): it
  takes any digit and the number words with plural and ordinal endings and "third", "quarter", "twice", "double", "couple", "majority". `holds_number`
  takes out every configured project name and alias (whole words, longest first, read once a turn with no SQL) and a year 19xx or 20xx before the test,
  so a refusal's question naming "CS 576 or CS 596" is said while a number beside a name is still held
  (`tests/test_stats_voice_model.py::test_a_number_before_the_call_or_after_a_refusal_is_never_said`, `::test_factotum_says_the_numbers_and_the_model_nothing_after`,
  `::test_a_project_name_or_a_year_is_no_number_and_a_stats_turn_never_ends_silent`).
- **A statistics turn never ends in silence** (2026-11-27; `SAID["stats_none"]`, `_server_sentences`): when the turn called the tool, nothing was said
  since the call (`_Turn.stats_mark`, `len(t.spoken)` at the first `assistant_stats` call event, else set in `_after_stats`) and the turn ended ok and not
  passed, the server says "I could not answer that one. The Stats tab has the numbers." once, before the mode split (the fix pass dropped the old
  test `not t.stats_ok and t.last_model is None`, so a model sentence said BEFORE the call no longer prevents it); a failed turn says its own failure
  sentence instead. **In Review mode the item's question follows the numbers** even when a model sentence ended in a question mark (that rule is skipped
  when `t.stats_ok`), and a said answer whose sentences never came gives `stats_none` then the question
  (`tests/test_stats_voice_model.py::test_a_stats_turn_says_something_after_the_call_and_the_items_question_follows_the_numbers`; the guard
  `::test_review_mode_without_the_tool_says_the_models_sentences_in_order` keeps a turn that never calls the tool as it was).
- **A Review-mode stats turn is recorded in the session's thread only, on any call** (2026-11-27, ruling 2; `Assistant._record`:
  `thread = self._thread(w, t) if ran and t.mode != "assist" and not t.stats_called else None`): the card's conversation gets nothing, the server's
  sentences are the statistics' and then `_server_sentences`' existing tail, the item's question, and the mode stays review
  (`tests/test_stats_voice_model.py::test_in_review_mode_the_items_question_follows_and_the_card_gets_nothing`).
- **The prompt's four lines sit right after the pinned pair, and `assistant_stats` is not in `ASSISTANT_TOOLS`** (2026-11-27; `prompts/assistant.md`):
  the helper that checks the new lines names `assistant_stats`, `mode`, `figure` and `candidates` as allowed keys; `REQUIRED` and `NEW_RULES`
  are unchanged and the list's count moved by thirteen
  (`tests/test_assist_assistant.py::test_the_prompt_ends_a_turn_with_no_text_after_a_view`, `tests/test_stats_voice_model.py::test_the_prompt_has_the_four_lines_after_the_pinned_pair`).
- **Known open gap**: a number sentence written before ANOTHER tool's server sentence (a view, an add, a lookup) in a turn that later calls the
  stats tool is said at that sentence, before the call drops anything; a turn that adds and also asks for statistics is outside the prompt's
  rules (OPEN_POINTS "after task stats 1v").
- **`assistant_stats` is pruned with its session** (2026-11-27; `report.ASSISTANT_PRUNED` gains `"stats"`): the pruning bullet above lists it
  (`tests/test_assist_prune.py`).
- **A plan by a fixed phrase is a change in `match.CHANGES`, never loose, never in Review mode** (2026-11-28, the plan by voice, stage 3; `match.CHANGES` "plan it for <day>", "plan that for <day>", "plan the <nth> one for <day>",
  "plan the <nth> for <day>" (all `plan`), "clear the plan", "clear its plan" (`clear_plan`); `confirm.OTHERS` asks them like any change that is no close; `assist._payload`, `_stage`): the day is `dates.resolve_spoken`'s,
  checked on the owner's day with `plans.problem` ("A plan is for today or a later day.", "A plan is at most a year ahead."); the row is `review_mcp.plan_entry` under `<id>:plan`, origin `said`, never a `set`, never
  through `review_decide`; read back "Staged for <name>: planned for Friday, December fourth." or "…its plan cleared."; a staged plan taken back is "Taken back for <name>: its plan left as it was.". A task the tray bars
  (a staged done or drop, or a staged merge of it: `assist._plan_barred`) is "That plan can't be staged." in place of the question, and again inside the write as the last word. Plan words inside other phrases are never a
  plan ("plan it", "plan for friday", "what's the plan", "and plan it for friday"). Tests: `tests/test_plan_voice_fast.py::test_the_plan_rows_and_what_they_take`,
  `::test_plan_words_inside_other_phrases_are_never_a_plan`, `::test_a_barred_task_is_refused_in_place_of_the_question`, `::test_a_staged_plan_taken_back_is_said_so_and_undo_has_nothing_left`; the one pin moved on purpose:
  `tests/test_assist_match.py` `CHANGES_63` gained `plan` and `clear_plan` (the lead's ruling: the confirm table must hold them, and the guide's coverage check reads it).
- **`_fit` reads two slots for the two plan compounds only** (2026-11-28; `match._PATTERN2`, `_fit2`): a pattern holds no slot, one slot (as before, byte for byte) or two; three raise `ValueError`. The compounds need the
  working list and are always asked first. `guide._fill` fills every slot. Tests: `tests/test_plan_voice_fast.py::test_two_slots_only_for_the_plan_compounds`, `::test_an_unheard_focus_or_a_compound_asks_first`,
  `::test_the_guide_lists_the_plan_phrases`, `::test_the_guides_other_entries_are_as_at_the_base`.
- **"I meant <day>" corrects a plan, never the due date, only while the plan is the newest thing on the tray** (2026-11-28; `assist._plan_act`, `_plan_newest`, in `_change`'s `meant` branch): the session's newest act is a plan
  or a clear on that task and its recorded revision is still the tray's (`_undo`'s own rule), or the task's own `<id>:plan` row is the newest write and one of this session's walks recorded it as its own doing at that revision
  (a plan Claude staged from a sentence). The correction goes through the fixed phrase's own staging, day checks and read-back. In every other case (a session that never planned, a plan the page or an earlier session staged,
  anything written after the plan, a due Claude staged after it) "I meant" moves the due date, as before. Tests: `tests/test_plan_voice_fast.py::test_i_meant_after_a_plan_corrects_the_plan_and_never_the_due`,
  `::test_i_meant_after_another_origins_tray_write_moves_the_due_as_before`, `::test_i_meant_after_a_plan_the_models_edit_tool_staged_corrects_the_plan`, `::test_i_meant_after_a_plan_the_page_staged_moves_the_due`,
  `::test_i_meant_in_a_session_that_never_planned_is_the_due_as_at_the_base`.
- **The view `planned` is Assist mode's only and says each day when the window is longer than one day** (2026-11-28; `views.VIEWS["planned"]`, `_select`, `match.VIEW_ASKS` "whats planned", "whats planned <window>",
  "whats planned for <window>" in `_NOT_IN_REVIEW`; `spoken.view_words`' `planned` branch, `v_d_planned`): open tasks only (as applied, so a staged plan counts and a task staged done or dropped does not), Later ones left out and
  counted, today when no window is said; "One planned in the next seven days. <name>, on Friday." A passed plan falls inside no forward window. Tests: `tests/test_plan_voice_hear.py::test_whats_planned_lists_a_window`,
  `::test_whats_planned_by_voice_in_assist_mode_only`, `::test_a_list_over_several_days_says_each_plans_day`, `::test_a_task_staged_closed_is_not_said_or_listed_as_planned`.
- **The edit tool takes `plan` in both modes and stages only `<id>:plan` for the task in focus** (2026-11-28; `review_mcp.edit`, `plan_entry`, `_plan_value`, `_plan_words`, `EDIT_FIELDS` ten keys; `prompts/assistant.md` one
  line): a day in the owner's words or none; an empty or blank string is the unclear-day refusal, never a clear (null and the schema's word clear); a closed task, a task staged done or dropped and a task named by a staged
  merge are "That plan can't be staged." (the merge's survivor may take one); a plan row whose day is not a real date is read back as "staged". Tests: `tests/test_plan_voice_edit.py::test_the_plan_value`,
  `::test_a_task_about_to_be_merged_away_takes_no_plan`, `::test_a_plan_row_with_no_real_day_is_read_back_in_the_generic_word`, `::test_a_voice_staged_plan_is_applied_by_the_voices_apply_in_assist_mode`.
- **The view `day` says a day's stored events first, each title as a stranger's words** (2026-11-29, the calendar's Edit menu and Talk; `views.VIEWS["day"]`, `_select`, `_day_events`, `EVENT_TITLE_CAP`, `spoken._events`, `_event_items`,
  `_event_title`, `EVENTS_SAID`, `EVENT_CHARS`, `EVENTS_CHARS`, `EVENT_STEPS`, `view_words`, `TEMPLATES` `v_h_day`, `v_h_day_1`, `v_none_day`, `v_ev_1`, `v_ev`, `v_ev_more`, `v_ev_at`, `v_ev_all_day`, `v_ev_bare_1`, `v_ev_bare`;
  `assist._view_ask`, `_WHATS_ON`; the nineteenth view, Assist mode only): one window of one day (a span, or none, is `no_window`); the open tasks due that day (`definitions.due_day`, whatever the class, no overdue part) then those
  planned that day and not already listed, through `not_later`; the events come from `calendar_view.events_in` (the stored table, `[]` with `sources.calendar.enabled` off; views.py never names `calendar_events`, which
  `tests/test_calendar_events.py::test_no_review_module_names_calendar_events` holds). A title is cleaned as a mail's subject is (`_event_title`: Re:, brackets, a spaced dash, bar or @, a numeric date, a shouted word's capitals,
  an HTML tag, an address, a link, a `Task-N`, its own quote marks out; a stop, colon or semicolon becomes a space so no sentence of it is dropped), then quoted, cut at twelve words (`QUOTE_WORDS`) and `EVENT_CHARS` (60)
  characters, with every comma taken out because the events are a comma list; stored it is cut at 200. An event whose title cannot be said (empty after cleaning, or a forbidden word) is never named but is counted in the total and
  in "and N more", and when none can be named the sentence is "One event." or "{n} events." (`v_ev_bare_1`, `v_ev_bare`, marked as holding others' words). The events sentence is on the first page only, comes before the head, and
  never passes `EVENTS_CHARS` (600, equal to `clips.MAX_CHARS`): `view_words` names five, then three, then one event (`EVENT_STEPS`) before any task name, the Later clause or a pick's why is shed, in the list, the pick and the
  nothing-found forms alike. The answer is marked `words` so the turn says it held others' words. "What's on <window>" and "what's on for <window>" with a screen-day word answer `day`; any other window answers `due` as before
  (`tests/test_screen_day_view.py::test_whats_on_friday_still_answers_due` proves it word for word against `c9cae66`'s modules). Tests: `::test_whats_on_this_day_reads_events_then_tasks`, `::test_six_events_name_five_and_one_more`,
  `::test_no_events_or_the_calendar_off_says_nothing_of_events`, `::test_an_events_title_is_quoted_cut_and_marked`, `::test_hostile_event_titles_stay_inside_their_quotes`, `::test_an_event_that_cannot_be_named_is_still_counted`,
  `::test_long_event_titles_name_fewer_events_before_any_task`, `::test_the_view_day_needs_one_day`, `tests/test_spoken_views.py::test_the_day_view_with_events_stays_under_the_caps`.
- **Claude is told the screen in the turn's message and four prompt lines, and the model's own view reads it** (2026-11-29; `assistant._assist_message`, `_say_view`, `mcp_server.assistant_view`, `ASSIST_VIEWS`, `_VIEW_DESC`,
  `prompts/assistant.md`): the message gains `screen` ({from, to, day}) after `today` and before `data` only when the turn has one, so the key set of a turn without it is unmoved; the four lines come right after the plan line;
  `assistant_view` (and the server's own second read of the model's view in `_say_view`) passes `assist.screen_of(...)` to `views.resolve`, so "this day" reaches the view as the screen day. The model never sees the events; the
  server says them. Tests: `tests/test_screen_day_view.py::test_the_model_may_ask_the_view_with_a_screen_word`, `::test_the_message_carries_the_screen_only_when_the_turn_has_one`, `::test_the_four_prompt_lines`,
  `tests/test_assist_assistant.py::test_the_prompt_ends_a_turn_with_no_text_after_a_view` (the line-count pin moved on purpose).
- **`assistant_edit` stages changes on up to ten named tasks, all or nothing, read back by Factotum** (2026-11-29; `mcp_server.assistant_edit`, `EDIT_TOOLS`, `edit_named_on`, `_EDIT_DESC`, `ASSIST_ONLY`, `ALOUD_RECORDS`,
  `aloud_names`; `review_mcp.edit_many`, `_edit_ops`, `_task_ops`, `_rule_ops`, `EDIT_MANY_MAX`, `MANY_NAMED`, `many_said`, `many_lines`, `many_refusals`, the `SAID` entries `many_*`; `aloud/session.named_guard`; `aloud/assist.note_named`,
  `undo_named`, `_undo_named`; `aloud/assistant._named_act`, `_edit_refusal`, `_server_sentences`; `prompts/assistant.md` four lines; the guide's `d_m_edit_many`). Listed after the 31 and the stats tool for an `assist_ok` session while
  the switch is on, in `assistant_only` and `skill_only`, so the connector's and the skill's lists do not move; a Review-only session is never offered it. `edits` (each `{task, changes}`) and `planned_on` with `changes`, at most ten
  tasks in all, each named once and open as it will be after Apply (no staged Done or Drop, not merged away), the day's tasks read as applied (`views.as_applied`, so a staged plan counts). Values are checked by `focus_edit`'s own
  functions: `review_mcp.edit`'s op-building moved out, line for line, into `_edit_ops`, which both call (answers proven byte for byte against `c9cae66`); a due date or a reminder goes through `review_decide.load_item` and
  `plan(reviews=False)`, returned as ops (`_rule_ops`). **What stays `focus_edit`'s alone:** the focus rule (the task must be the heard focus, never in the turn that brought it into focus), `_assist_decide`, `_assist_move`,
  `_assist_step`, `focus_undo`'s front rules, and its guard; none of those source texts moved (`::test_the_guards_and_the_focus_tools_are_as_at_the_base`). **The guard** (`named_guard`, inside the one write): the nonce is the
  row's, a Claude turn is open, the session is live, the row's `turn_seq` is the open turn's, no tap since it opened (`presses`), `mode` is `assist` with `assist_ok`, and the turn has not asked the owner; it never reads the focus,
  so the tasks need not be heard and the focus may have moved. **`not_seen`:** every task named in `edits` by `task` must be one Factotum gave the model in this session (`focus.seen_of`), as `assistant_focus` refuses an unseen ref, or (2026-12-02) one whose number this turn's own sentence names (`_said_numbers`, below); the
  `planned_on` tasks and a task found by `name` are the server's own pick and need not be seen. **A task named by `name` is found by the SERVER** (`review_mcp._name_words`, `_find_named`, inside the same guarded write, after every gate check
  and `not_seen`): each entry of `edits` has exactly one of `name` (the words he used, at most 200 characters) or `task` (a number Factotum gave), else `many_bad`. The words are cut as a heard project or person is read (`views._norm`: lower case,
  a possessive 's dropped, everything that is not a letter or a digit a space, one space between words), the leading words of `views._LEADING` (the, a, an, my, our, your, for, about) are taken off the front and the generic words of `views._GENERIC`
  (project, projects, task, tasks, stuff, work, one, ones) off the end; what is left must be at least 3 characters and not only such words (else `many_bad`). The candidates are the open tasks as they will be after Apply (`_open_here`: a staged
  Done, Drop or merge is not open; closed tasks never). A task fits when its normalised name holds the words as one run of WHOLE words (a plural or a mis-heard word does not match); only when none fits that way, when it holds every one of the words in
  any order. One fit is the task; none is `SAID["many_noname"]` "No open task has that name, so nothing was staged."; more than one is `SAID["many_which"]` "More than one open task has that name, so nothing was staged. Say more of its name."; two
  entries resolving to one task are `many_twice`; the ten-task cap counts resolved tasks. A refusal never repeats the words and never names a candidate, so the model is handed no candidate; resolving reads no tool result, so it records no read and
  marks no turn, and `assistant_edit`'s own record no longer writes a read row for the tasks it changed (`by_source` off: its answer names tasks only in Factotum's read-back words). **Why:** under the strict gate below the model's own lookup closed
  the gate for every task not the owner's own by hand (the sixth paid turn: two `tasks_search` hits on tasks made from recordings each carried a snippet and were recorded as strangers), so the lookup moved to the server and the gate is unchanged.
  Tests: `::test_two_tasks_by_name_in_a_fresh_talk_are_staged_with_no_read`, `::test_one_by_name_and_one_by_number`, `::test_names_that_do_not_find_one_open_task`, `::test_a_task_with_a_staged_done_is_not_open_to_a_name`,
  `::test_task_and_name_together_or_neither_is_bad`, `::test_the_run_of_words_wins_over_any_order`, `::test_two_names_for_one_task_and_an_eleventh_by_name`, `::test_the_gate_refuses_a_marked_talk_before_any_name_is_resolved`,
  `::test_a_model_turn_that_passes_a_name_is_read_back_after_its_words`. **One call a turn:** a turn row whose `named_json` is set for this turn gives `one_edit` (`mcp_server._named_this_turn`); a REFUSED call stages nothing, records nothing and does not use
  the call up. **One turn either adds a task or changes named tasks, never both** (`aloud_turns.named_json`, `assist.named_of`, `review_mcp.SAID["many_added"]`, `mcp_server.ASSISTANT_SAID["add_after_edit"]`, `assist.model_add`):
  `assistant_edit` after an add (a made task or a card) is refused and the server says "A task was added in this turn, so nothing was staged. Say the change again."; `add_task` after a staged call is a tool error told to the model only.
  Within one turn nothing else replaces the call's record, so its read-back and its "undo" stay whole. **Refused outright:** Review mode, or a turn that OPENED in Review mode (`edit_review`: `assist.hand_off` writes the session's mode
  on the turn's row as `aloud_turns.claude_mode`, and the tool accepts only `claude_mode` `assist` or a focus token at the open, checked before the write and again inside it, so a Review-opened turn that calls `assistant_view`
  and so becomes Assist mode is still refused); the file-only switch off (`many_off`); others' words anywhere earlier in the talk (`many_read`, below), unless every task the call names is one whose number the owner says in the same sentence (2026-12-02, below) or one `assistant_target` fixed in this turn (2026-12-11, the last bullet). **The others'-words gate** (`mcp_server._strangers_in_talk`, inside `assistant_edit`'s `check(w)`, inside its write; `READ_KINDS_OK`
  = `("task", "view")`): its scope is the WHOLE TALK, not the turn, because one Claude process serves one session and ends with it (`Assistant._process` reuses it only for the same session; `end`, `drop`, a failed turn and the watchdog end
  it; a new session starts a new process with a fresh nonce), so what a turn read is still in its context in the next turn. It FAILS CLOSED: an exception reading the record refuses, a mark that cannot be written fails the turn before the model
  is asked, and a seq that is not a whole number raises; an unreadable record refuses outright, whatever the owner named. The sentence is "Once a task, a list or someone else's words have come up in a talk, I change only a task whose number you say in the same sentence. Say its number with the change, or stop, tap Talk again, and say it." (`SAID["many_read"]`, 2026-12-02; before it "I can change tasks by name only at the start of a talk, before a task, a list or someone else's words come up. Close what is open, stop, tap Talk again, and say the change.", and the whole-stage review found
  the first wording, "I read someone else's words earlier in this talk…", untrue for most refusals, since a focus or a list alone marks the turn, and its remedy failing when Talk opens with a task open; pins `NEW_SAID` and `MANY_READ` moved on
  purpose, twice). A talk STARTED with a task open (a pinned pop-up on the Calendar tab, one row open on Today: `focus.open_one` as the start route does with `task_id`) is refused in its first turn, so the pop-up or row is closed first
  (`::test_the_rule_as_it_is_a_talk_started_with_a_task_open_is_refused_at_once`); a talk started with nothing open stages. Stop ends the session
  and its process, Talk starts a new session, a new process and a message built from its own rows (`::test_a_fresh_talk_is_a_fresh_process_and_a_fresh_message`). **What closes the gate for the rest of a talk:** (1) an
  `assistant_read` row for the session, up to this turn, of any kind but `task` and `view`: mail, Slack, Discord, a recording, the calendar, a source, a web finding, a hand-off's report; (2) an `assistant_read` row of any kind with
  `strangers = 1`: a task or view read whose result held a stranger's text, sorted by `mcp_server._strangers(name, result)` from the RESULT, not the tool's name (`task_get`: the evidence kept for the task, any link or nearby entry with a
  label, `from_others`; `twin_candidates`: a pair's `why`; the focus tools: a `from_others` naming `say`, `why`, `evidence` or `links`, a card's `text`, `elsewhere`; a `task_get` on a task made from a mail, a recording or a calendar
  event always does, because it returns that link's label); `tasks_search` marks a row with a `snippet`, and `tasks_query` a row with a `why_now` (its source read on the record's connection; with none it counts), of a task whose source is not in `OWN_SOURCES`, because that text was written from a
  stranger's words (names stay exempt; the model no longer looks a named task up, the server does, see `not_seen` above: `::test_a_search_snippet_of_a_mail_made_task_closes_the_gate`, `::test_a_query_whose_row_holds_the_why_now_of_a_mail_made_task_closes_the_gate`);
  `task_neighbours`, `waiting_tasks`, `goal_tree`, `reminders_list` and `assistant_view` hand back the task's own fields only and do not mark; (3) a
  finding card of the session (`cards.kind = 'finding'`), or an answered lookup (`lookups.state = 'done'`); (4) any turn of the session up to this one whose message to Claude carried `data` (`aloud_turns.fed_strangers`, written by
  `Assistant._fed` before the line is written (only for a session that can be in Assist mode, `t.assist_ok`: a Review-only session's turn writes and risks nothing more, `::test_a_review_only_sessions_turn_writes_no_mark_and_cannot_fail_on_it`), from `_fed_strangers(msg)` = `bool(msg.get("data"))` in both modes): in Assist mode any message with a task in focus or a list, a pending question, others' words said earlier or a finding
  card. **A task whose number the owner says in the same sentence still works after others' words** (2026-12-02; design `docs/superpowers/specs/2026-12-02-named-task-after-reading-design.md`; changed the same day after three automatic security
  findings on matching a name inside his sentence; `mcp_server.OWNER_NAMED_MAX`, `_owner_words`, `_said_numbers`, `_SAID_NUMBER`, `_number_name`, `_numbers_as_tasks`, `_owner_numbered`, inside `check(w)`, inside the write; `review_mcp` as at
  8add867 but for `SAID["many_read"]`): with the gate closed, the call is taken when, and only when, it has no `planned_on`, has one to `OWNER_NAMED_MAX` = 3 entries, and EVERY entry is a `task` whose number his sentence of THIS turn says (since 2026-12-11, only when that sentence is clear of the app's own voice, or a task `assistant_target` fixed in this turn: the last bullet); ANY
  entry by `name` (words) refuses it, even the task's exact whole name standing in his sentence; otherwise it is refused whole with `many_read`, nothing staged, and no name is looked up. His sentence is the `heard` of the Claude turn's own row (this session, this seq), and only when that row's `aloud_turns.how` is `claude` (what he said or typed and was handed to the model;
  never a tool's result, what was read out, an echo or noise row, another session's turn, a later turn, and NO EARLIER TURN; `_owner_words` answers his words as written, a list of one string or none). A task is named
  **by number** when his RAW words, lower-cased, hold "task", then only spaces or ONE hyphen, an optional "number", an optional "#", then 1 to 9 ASCII digits standing alone (`_said_numbers`, `_SAID_NUMBER`: "Task 12", "task-12", "Task #12",
  "task number 12", "Task 12.", "(task 12)" name 12; "the task. 12 more", "task, 12", "task 12.5", "task 120" for 12, "subtask 12", "task 0", ten digits or more, digits of another script name nothing; never number words; fix round 4: a sentence holding any Unicode format character, category `Cf`, names no number at all, and in a sentence as long as `session.HEARD_CAP` (300, where `heard` is cut) or longer a number whose digits end at the very end is not counted; `::test_a_number_that_ends_where_the_kept_words_were_cut_is_not_counted`, `::test_a_format_character_anywhere_names_nothing`, `::test_a_format_character_refuses_the_call_after_others_words`, `::test_the_owners_real_phrasing_names_its_number`). WHY BY NUMBER
  ONLY: the first builds also took a task named by its name inside his sentence, and three findings followed in one place (a part of a name in his instruction, "check my email" for "Check my email filters"; a trailing generic word trimmed off the
  task's name, "update the" for "Update the project"; a name read across a full stop, "Read my mail. Update the budget." for "Mail update"): matching a name inside his sentence is a parser that keeps having edges, so that path was removed.
  A `name` by words, a number said in an earlier turn, a `task` Factotum gave but he never said, `planned_on`, or a fourth task: refused. It FAILS CLOSED:
  `_strangers_in_talk` raising refuses outright; `_owner_words` raising names nothing. Without others' words a `name` is found exactly as before (a part of a name, the any-order fallback). **A number he said in this sentence counts as given**
  (with or without others' words): `not_seen` passes a `task` Factotum gave OR whose number this turn's sentence names; an entry whose `name` is only a number reference ("task 12", "task-12", "task number 12", "12": `_number_name`) is turned into that `task` before `edit_many`
  (`_numbers_as_tasks`), so it is found by number, not among names (before: "No open task has that name" or "Each task is named by its number…"). What a stranger's text can still do is shape WHAT is staged on a task he named (that is what
  "update it from my mail" asks); it cannot choose the task, and nothing is applied: the read-back names the task, the tray shows it, "undo" takes it back. A task he names by its name needs the number after others' words; the model is
  told to ask for it. Tests: `tests/test_assistant_edit_named.py` (`::test_the_owners_sentence_that_names_the_task_by_number_is_changed_after_a_mail_read`, the owner's case through a model turn,
  `::test_after_others_words_a_tasks_exact_whole_name_in_his_sentence_is_refused`, `::test_the_earlier_findings_cases_are_refused_whole`, `::test_the_name_path_is_gone_and_review_mcp_is_as_at_the_base`, `::test_after_others_words_no_name_is_looked_up_at_all`,
  `::test_these_name_task_12`, `::test_these_name_no_task_12`, `::test_punctuation_between_task_and_a_number_names_nothing_end_to_end`, `::test_a_number_passed_as_a_name_is_that_task`, `::test_after_others_words_a_number_name_he_said_is_changed`, `::test_after_others_words_a_task_he_did_not_name_is_refused_whole`, `::test_after_others_words_a_one_word_name_is_refused`,
  `::test_after_others_words_the_any_order_find_is_refused`, `::test_after_others_words_a_name_that_fits_two_tasks_is_refused`, `::test_after_others_words_planned_on_is_refused`, `::test_after_others_words_four_tasks_are_refused`, `::test_only_his_own_sentences_count`,
  `::test_a_number_inside_another_word_or_without_task_is_not_a_naming`, `::test_the_gate_still_fails_closed`, `::test_without_others_words_every_answer_is_as_before`, literals captured at `8add867`,
  `::test_the_new_sentence_passes_the_spoken_checks`). The prompt's two `assistant_edit` lines and `_EDIT_DESC` say it (`tests/test_assistant_edit.py::test_the_four_prompt_lines`, `PROMPT_LINES` moved on purpose).
  **What still works with no task named by him, and only as the opening of a fresh talk with nothing in focus and no list:** a day's plans moved with `planned_on` (`::test_a_fresh_talk_with_nothing_in_focus_moves_a_days_plans`), a task named by `name` (found by the server), and a task the model found with
  `tasks_search` or `tasks_query` by its own fields only (`::test_a_task_found_by_search_or_query_with_its_own_fields_only_is_changed`); `focus_edit` and `assistant_edit` can no longer share a turn, and the model's take-back still works (the call is staged first,
  then a list and a focus come, then `focus_undo` takes it back whole). `assistant_edit` is wider than `focus_edit`, which is unchanged and not refused for such a read, because ten tasks from one sentence is the wider door. **Why it is
  this strict:** it is the safe default after two automatic security reviews (the first found a per-turn gate and a name-based exemption, the second a mark narrower than the message's own `data`); the owner settled it on 2026-12-02 only so
  far as a task whose number he says in the same sentence (above); whether a focus or a list with no stranger's parts (or bounded, cleaned labels such as a reviewed task's name or an event's title) should stop closing it for OTHER tasks is still his open decision (OPEN_POINTS). Tests: `::test_a_strangers_words_earlier_in_the_talk_refuse_a_later_turn_until_a_fresh_talk`,
  `::test_a_task_get_whose_result_held_a_strangers_text_closes_the_gate`, `::test_reads_that_held_only_the_tasks_own_fields_leave_the_gate_open`, `::test_what_the_strangers_detector_reads`, `::test_an_unreadable_record_refuses`,
  `::test_a_message_that_carries_data_closes_the_talk`, `::test_the_mark_is_the_messages_data_and_nothing_narrower`, `::test_a_task_read_by_number_that_came_from_a_mail_stays_changeable`. **The read-back** is built by Factotum at the turn's end
  from the call's record on the turn's own row (`aloud_turns.named_json`, read by `assistant._named_act`; `last_act_json` kind `named` is still written, for "undo") and the tray's rows of origin `assistant`; those rows are kept out of the
  generic "Staged: …" so a task is never staged without its name being said. One task is the fast path's "Staged for
  {name}: {what}."; several are `many_staged`, `many_one` for the first four in the order given (`edits` first, then the day's tasks by due date then id), `many_more`, `many_end`; a line is held to 140 characters and a name to 60 so
  the closing sentence is never dropped (one task's changes are held to `MANY_ONE_CAP`, 480). The name is `spoken._task_name` of the STORED row, never a staged rename, and every task whose source is not by hand has it quoted (`spoken._quoted`)
  and marks the reply as others' words (`::test_a_manual_tasks_name_is_said_plain_and_holds_no_others_words`). A refusal is said by the server after the model's words, only in a sentence `edit_many` itself can answer (otherwise "That can't
  be staged here."); refusals name no task and repeat no value. When a row the call put replaced one of origin page or carry, `many_replaced` ("This replaces a change you made on the page.") is said once, after the tasks and before `many_end`
  (after the one sentence for one task); `_tray_diff`'s "That replaces what you had staged" leaves out the call's keys, so the focus is not said twice. **Undo is one act:** "undo" (`assist._undo` → `_undo_named`, needing no focus, as an add's
  undo) and the model's `focus_undo` (its front rules unchanged, so it needs a heard focus; it takes the named act back only when the focus has nothing of its own in the tray, that is no row that `decides` the focus's key and no row of the focus's task the model staged (origin `assistant`) after the act's revision; otherwise it is
  today's code, the focus's decision is taken back, or "Nothing is decided on it to take back.", and the named act stands for the fixed "undo" or a later `focus_undo`, which always can; its answer carries the flag `whole`, not `named`:
  `::test_focus_undo_takes_back_the_focus_own_decision_before_an_older_named_act`, `::test_focus_undo_leaves_the_named_act_when_the_focus_has_a_later_row_of_the_models`) both call
  `assist.undo_named`: every row of the call that still carries its revision (origin `assistant`) is deleted in one write, as long as no hand pressed since (a tap on the page is a press; the tray need no longer be at the call's revision, so
  `focus_edit` later in the turn does not make the call impossible to undo); a row of the call written again since is no longer the call's, it stays, and the sentence names only what was taken back ("Taken back for {name}: {what}."
  or "Taken back the changes to {n} tasks."), once, and the server's `_tray_diff` does not say it again. **What undo does not restore:** a row of his own the call replaced or took out (it is deleted, as the fast path's undo does). Each task's rows are noted on the session's walk (`walk.note_own`) only when the walk holds that task. The switch is file-only `assistant.edit_named`
  (`core.md`; `python -m factotum effective` does not list file-only keys, so it is not shown there). The prompt's two lines on naming a task read, in `prompts/assistant.md` (reworded in place on 2026-12-02, no line added): "To change a task that is not the focus, or several tasks at once, call `assistant_edit` once: `edits` names each task by `name`, the words he used for it, or by `task`, a number Factotum gave you or he said in this sentence, with its changes, and `planned_on` with `changes` takes every task planned for that day; a task he names by its number goes in `task` with that number." and (reworded in place again on 2026-12-11, for `assistant_target`, see the last bullet) "Do not look a task up before `assistant_edit`: pass his words in `name` and Factotum finds it; when it says more than one fits, ask him for more of the name in one sentence. When he names a task, by its name or its number, and the change needs something read first (his mail, messages, a recording, the web, the task itself), call `assistant_target` first, before any other tool, with his words for the task; then read; then call `assistant_edit` with the numbers it answered, in `task`. After anything was read, `assistant_edit` takes only a task `assistant_target` fixed in this turn or whose number he said in the same sentence; when `assistant_target` is refused because something was read already, ask him in one sentence to say the task's number with the change." The two older prompt lines, as they are in `prompts/assistant.md`: "With `focus_edit` and `focus_decide` you can change only the focus, and never in the
  turn you brought it into focus." and "You cannot send or draft mail, link or merge tasks, change another task except with `assistant_edit` in assist mode, pin, or search the web: say so in one sentence. You can look in the owner's mail,
  calendar, messages, recordings and tasks." (`::test_the_two_older_lines_no_longer_contradict_the_four`; `tests/test_assist_assistant.py` `NEW_RULES`, `PIN_REFUSAL` and `REWORDED`, `tests/test_aloud_assistant.py` `REQUIRED` moved on purpose). Tests: `tests/test_assistant_edit.py::test_two_named_tasks_are_staged_in_one_write_and_read_back`, `::test_a_model_turn_reads_the_call_back_after_its_words`, `::test_planned_on_moves_every_open_task_planned_that_day`,
  `::test_six_tasks_name_four_and_two_more`, `::test_ten_long_names_keep_the_closing_sentence`, `::test_one_task_reads_as_focus_edit_does`, `::test_all_or_nothing`, `::test_a_task_factotum_did_not_give_is_refused`,
  `::test_a_refusal_is_said_by_the_server_after_the_models_words`, `::test_undo_takes_the_whole_call_back`, `::test_undo_after_a_later_write_takes_nothing_back`, `::test_undo_takes_back_what_still_stands_and_says_exactly_that`, `::test_the_models_take_back_is_named_once`,
  `::test_it_is_refused_in_review_mode_and_with_the_switch_off`, `::test_it_does_not_need_the_focus_heard_and_leaves_the_focus_where_it_was`, `::test_the_guard_needs_the_turn_live_and_the_newest`, `::test_one_call_a_turn`,
  `::test_an_apply_through_the_session_writes_the_batch_and_undo_takes_it_back`, `::test_focus_edit_and_review_mode_answer_as_at_the_base`, `::test_review_modes_focus_edit_answers_as_at_the_base`,
  `::test_focus_edit_on_a_tray_that_holds_rows_answers_as_at_the_base`, `::test_the_guards_and_the_focus_tools_are_as_at_the_base`, `::test_a_review_only_session_lists_as_before_and_an_assist_session_gets_the_tool`,
  `::test_the_four_prompt_lines`, `::test_the_new_words_pass_the_checks`; the fix round's: `::test_a_turn_that_read_others_words_is_refused_and_focus_edit_is_as_before` (over `mail_search`, `slack_search`, `calendar_events`,
  `plaud_search`), `::test_a_turn_that_opened_in_review_mode_stages_nothing_after_a_view`, `::test_an_add_and_named_changes_in_one_turn` (both orders), `::test_in_one_model_turn_the_call_keeps_its_read_back_its_one_call_and_its_undo`,
  `::test_a_row_the_owner_staged_on_the_page_is_said_replaced_once`, `::test_a_replaced_row_is_said_once_in_a_model_turn`. The pins moved on purpose: the Assist-only extra tools (`STATS_TOOLS + EDIT_TOOLS`
  after the 31, 38 to 39 where counted) in `tests/test_mcp_aloud.py` (`ASSISTANT_SAID`'s keys also gained `edit_review`, `one_edit`, `add_after_edit`), `tests/test_aloud_session.py` (`aloud_turns` columns), `tests/test_assist_schema.py` (`assistant_read.strangers`), `tests/test_holding_cards.py` (the five columns in the old-file comparison and `__main__._not_migrated`, which names up to thirty-two missing things), `tests/test_stats_voice_model.py`, `tests/test_handoff_draft.py`, `tests/test_sources_session.py`, `tests/test_handoff_surfaces.py`,
  `tests/test_lookups.py`, and the prompt's line count; no pin of the 31, the focus tools' schema or the connector's and the skill's listings moved.
- **A rename the MODEL staged is read back with its new name, quoted as its words, and the answer is marked** (2026-12-11, the owner's answer of 2026-12-10;
  `review_mcp.EDIT_WORDS["name_to"]` "renamed to “{name}”", `_rename_words`, `RENAME_CAP` 60, `RENAMED_TO`, `_claude_words(name_said=)`, `_fit_parts`,
  `many_lines(name_said=)`, `aloud/assistant.py` `_read_back(name_said=)`): it is said so in the Apply question (`review_mcp._claude_staged`; Review
  aloud, Assist mode and the claude.ai review tools' `review_apply` read the same tray), in Assist mode's read-back after the model's `focus_edit`
  (`name_said=end_mode == "assist"`) and in `assistant_edit`'s read-back (`many_said`, `many_lines(name_said=True)`). The name goes through
  `spoken.flat`, `speakable` and `spoken._quoted`, is cut on a word at 60 characters and never ends on a small word once cut; a name that cannot
  be said gives "renamed" alone, and in a several-task line a name that does not fit `MANY_LINE_CAP` falls back to "renamed", never to "and
  more". **Marked as others' words wherever it is said:** apply's confirm answer goes through `_with_data(…, force=named)` (so `turns._answer`
  sets `out.others`, and the review tools' answer gains `data`); the Assist read-back sets `t.others` and the reply's `others`; `many_said`'s
  flag rises when a name is said. With no new name said no key is added and every answer is as before. **Unchanged, word for word, because
  Review's recording pins them** (`tests/golden/review_said.json`): Review mode's read-back right after the edit ("Staged: renamed.") and every
  take-back ("Taken back what Claude staged here: renamed."); `turns.py`, `focus_edit`'s own `said` and `review_edit` are unchanged. The
  owner's own rename is staged only on the page (no fixed phrase renames), so his Apply question names nothing. Tests:
  `tests/test_rename_read_back.py` (`::test_the_apply_read_back_says_the_new_name`, `::test_review_modes_read_back_right_after_the_edit_stays_renamed`,
  `::test_a_hostile_or_long_name_is_said_as_data_and_bounded`, `::test_the_apply_answer_carries_data_only_when_it_says_a_new_name`,
  `::test_many_said_marks_a_new_name_as_others_words`), `tests/test_rename_read_back_assist.py`. Moved on purpose:
  `tests/test_review_edit.py::test_the_apply_read_back_names_claudes_changes`, `::test_the_read_back_of_a_tray_with_only_claudes_rows`,
  `tests/test_assist_speech_overlay.py::test_no_staged_free_text_of_another_origin_is_said` and its model-rename test, renamed
  `::test_a_name_the_model_staged_is_read_back_quoted_and_said_as_stored`.
- **The target fixed before reading, and the app's own voice** (2026-12-11; design `docs/superpowers/specs/2026-12-02-named-task-after-reading-design.md`
  §7; `mcp_server.assistant_target`, `_TARGET_DESC`, `_target_props`, `_fixed_of`, `_targeted_this_turn`, `_owner_clear`, `EDIT_TOOLS = ("assistant_target",
  "assistant_edit")`, also in `ASSIST_ONLY` and `ALOUD_RECORDS`; `aloud/session.py` `clear_of_app`, `NAMED_CLEAR_MS` 3000, `open_turn(…, after_ms=)`):
  **`assistant_target`** is an Assist-only tool under the same file-only switch as `assistant_edit` (`target_off`), refused in Review mode, in a
  Review-only session and in a turn that opened in Review mode (`edit_review`). The model calls it FIRST in a turn, before any other tool, when
  the owner names a task by its name or number and the change needs something read first. One to three entries (`OWNER_NAMED_MAX`), each
  exactly one of `{name}` or `{task}` (`target_bad`); one call a turn (`one_target`). Inside one write behind the aloud guard it is taken only
  while nothing others wrote is in the talk (`_strangers_in_talk` false; an unreadable record refuses: `target_read`), and only when this turn's
  sentence is clear of the app's own voice (`_owner_clear`, below), for an entry by name and by number alike; otherwise it is refused and nothing
  is fixed. An entry by number counts only when this turn's sentence says that number (a number the session was merely given does not suffice
  here; it still does for `assistant_edit` while nothing has been read). The server finds each name among the open tasks as applied, as
  `edit_many` does (`review_mcp._name_words`, `_find_named`: none `target_noname`, more than one `target_which`); a task named twice is
  `target_twice`, one not open `target_closed`; all or nothing. It changes nothing and stages nothing: it writes `aloud_turns.target_json =
  {"session", "seq", "tasks"}` on THIS turn's own row (only while NULL) and answers `{"status": "fixed", "tasks": [ids]}`, numbers only, which
  `ALOUD_RECORDS` notes as seen and records as no read. Its refusals are tool errors told to the model (`ASSISTANT_SAID`: `target_read`,
  `one_target`, `target_bad`, `target_noname`, `target_which`, `target_closed`, `target_twice`, `target_off`, and from the fix round after the
  security review `target_unclear`, the sentence may have been the app's own voice, and `target_unsaid`, a number his sentence does not say),
  never spoken. **After others'
  words**, `assistant_edit` takes the call only when every entry is a `task` that is either in this turn's fixed record (`_fixed_of`: exactly
  that shape, this session and this seq, one to three distinct whole numbers; anything else is nothing fixed) or whose number this turn's
  sentence says when that sentence is clear of the app's voice; still no `planned_on`, at most three, never by `name`. A fixed task counts only
  in its own turn. When only the voice rule kept the call out it says `SAID["many_unclear"]` "I could not be sure that sentence was yours and not
  my own voice, so nothing was staged. Say it again in a moment, or type it."; otherwise `many_read` as before. A task the target fixed also
  passes `not_seen`. **The app's own voice:** the additive column `aloud_turns.clear_of_app` is written when a turn opens, for a session that may
  leave Review (`assist_ok`), from `session.clear_of_app(by, after_ms, fresh)`: typed 1; spoken with a whole-number `after_ms` (the page's time
  from the end of its last clip to the start of the speech) of at least `NAMED_CLEAR_MS` 1; spoken with no `after_ms` in a fresh session (Assist
  mode, no walk, list or pending walk, nothing read, no earlier turn) 1; everything else 0, a tap included. A Review-only session keeps the old
  INSERT and a NULL, which reads as not clear (`_owner_clear` takes exactly 1, on the turn's own row whose `how` is `claude`). No page change: the
  page already sends `after_ms` once a clip has ended, and it is half duplex. **The accepted exposure:** with nothing read yet the model may
  fix up to three tasks by name that the owner did not literally name; a later read can then only choose among those and shape what is staged
  on them, which is staged only, read back with each task's name and undoable. Before this tool the same model could already change those
  tasks by name while nothing had been read. No name is matched against his sentence, on purpose (removed on 2026-12-02 after three findings).
  The prompt's line on naming a task (`prompts/assistant.md`, line 24) and `_EDIT_DESC` say to call `assistant_target` first; the tool count of
  an Assist session went from 39 to 40. Tests: `tests/test_assistant_target.py`
  (`::test_the_owners_sentence_by_name_is_fixed_then_changed_after_reading`, `::test_a_target_after_any_read_of_the_talk_is_refused`,
  `::test_a_target_in_one_turn_does_not_open_the_next`, `::test_a_malformed_or_hand_edited_record_fails_closed`,
  `::test_the_rule_for_a_sentence_clear_of_the_app`, `::test_a_spoken_number_under_the_window_or_with_unknown_timing_does_not_count`,
  `::test_a_fresh_sessions_first_spoken_sentence_counts`, `::test_typed_counts_whatever_came_before`,
  `::test_a_target_from_a_sentence_not_clear_of_the_app_fixes_nothing`, `::test_a_number_entry_counts_only_when_his_sentence_says_it`,
  `::test_an_unreadable_mark_refuses_the_target`); pins moved on purpose in
  `tests/test_assistant_edit.py`, `test_holding_cards.py`, `test_aloud_session.py`, `test_handoff_draft.py`, `test_handoff_surfaces.py`,
  `test_stats_voice_model.py`, `test_lookups.py` and `test_mcp_aloud.py`.
