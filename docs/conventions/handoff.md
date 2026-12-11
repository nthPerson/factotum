# Conventions: Hand-off to Claude Code (drafting, the wrapper, machines, approval, passkeys)

Moved whole from `CLAUDE.md` on 2026-11-26 (nothing reworded). Read this file before touching this area; each bullet names the
code and, where one exists, the test that pins it. The always-loaded rules are in `CLAUDE.md`; the other areas are beside this file.

- **The wrapper is six verbs and its own file; Factotum decides nothing on the machine** (2026-11-24, stage 5; version 2 since hand-off
  approval, 2026-11-25; `tools/factotum-handoff`,
  `tests/test_handoff_wrapper.py::test_the_wrapper_refuses_everything_outside_its_six_verbs_and_its_file`, `::test_a_file_with_folders_is_refused`,
  `::test_a_malformed_request_assertion_or_check_is_exit_2_and_writes_nothing`): `describe`, `check` (its path on stdin), `request <hid>`,
  `approve <hid>`, `status <hid>`, `stop <hid>` (`start` gone), every token whole against its pattern (`handoff_machines.PATTERNS`
  and `VERBS` / `ARGS` are the wrapper's own, read by `test_the_patterns_are_the_wrappers`), from `SSH_ORIGINAL_COMMAND` over SSH and
  argv locally; `check`, `request` and `approve` take ONE JSON object on stdin (at most 450,000 bytes, checked key by key); anything
  else is one line on stderr and exit 2, nothing written. `supervise` is not a verb (refused under SSH). Every limit (`limits.most`,
  `where`, `max_budget_usd`, `uncapped`, `max_hours`, `max_running`) and the passkeys it trusts (`approve`) are THAT machine's
  `~/.config/factotum-handoff/config.json` (0600 in a 0700 folder, the wrapper, its folder and the programs it names writable by the
  owner alone, or it refuses, never tightens); a file that still lists `folders` is refused (`config`); the wrapper never writes its
  file, and no code of Factotum's does (`tests/test_handoff_surfaces.py::test_no_code_of_factotums_writes_a_machines_file_and_its_verbs_are_the_wrappers_six`).
  Every run starts from the folder's LOCAL DEFAULT BRANCH
  (Ruling 1; `test_every_run_starts_from_the_local_default_branch`), never HEAD, and a `branch` run is refused `wrong_branch` off it.
  `detach: setsid` is the suite's route only (`test_route: true` AND `FACTOTUM_HANDOFF_TEST_ROUTE=1`, which Factotum's environment
  never carries: `env_for` drops it); a real machine runs each session in a `systemd-run --user` unit with `RuntimeMaxSec` and
  `KillMode=control-group`. A run is known by identity (boot id and start ticks), never a bare pid; one whose identity cannot be read
  holds its slot and Stop kills nothing. Its own git runs through `git_cmd` only, with the repository's dangerous config refused
  (`config_danger`, again before each state-changing command): a new git verb in the wrapper re-runs the planted-config table.
- **The prompt travels on stdin only** (2026-11-24; since 2026-11-25 inside `request`'s JSON object; `handoff_machines.call`,
  `stdin_of`, the wrapper's `read_object` / `request_of`;
  `tests/test_handoff_machines.py::test_call_builds_only_validated_tokens_and_puts_the_prompt_on_stdin`, `::test_call_puts_json_on_stdin_for_three_verbs_only`,
  `tests/test_handoff_wrapper.py::test_the_prompt_comes_from_stdin_only_and_is_bounded`, `::test_a_prompt_of_the_largest_escaped_form_fits`):
  `call` REQUIRES stdin for `check`, `request` and `approve` (a dict serialised there with `ensure_ascii=False`, `allow_nan=False`, or
  bytes that are one JSON object; UTF-8, non-empty, at most `REQUEST_MAX` 450,000 bytes, no NUL, else `MachineError("refused")` before
  `RUN`) and refuses any stdin for the other three; the prompt inside is at most 65,536 bytes of UTF-8 with no NUL; never in argv, a
  file name or an environment variable; the wrapper writes it 0600 and hands it to `claude -p` on stdin.
- **`handoff_machines.call` is the ONE function that reaches a machine, and `RUN` is the suite's guard** (2026-11-24; `argv`, `env_for`,
  `tests/conftest.py::_no_real_machine`, `tests/test_handoff_schema.py::test_the_suite_cannot_reach_a_machine`): both routes (ssh and
  the local wrapper) go through `handoff_machines.RUN`, which the suite replaces with one that raises; a test that needs a machine uses
  the `fake_machine` fixture (`answer(verb, value)`, `calls`). The SSH argv and the environment are fixed (`ssh -T -i <key> -o
  IdentitiesOnly=yes -o IdentityAgent=none -o BatchMode=yes -o StrictHostKeyChecking=yes …  -o ControlPath=none [-l user] -- <host>
  <verb> <args>`; `PATH`, `HOME`, `LANG`, `LC_ALL`, `USER`, locally also `XDG_RUNTIME_DIR`, `DBUS_SESSION_BUS_ADDRESS`): nothing of
  `.env` reaches a machine. A mutation sweep must never disable the guard in a way that lets the real seam run (Task 3's sweep once ran
  `ssh` against the fixture's `.invalid` host). No machine name, host, user, wrapper path, folder key or repository appears in
  `factotum/`, `tools/` or `tests/` but the fixture YAML (`test_no_machine_or_host_name_in_code`).
- **`handoff.request` has ONE caller, the send route, and `handoff.approve` ONE, the approve route; only the page's taps get there**
  (2026-11-24 for stage 5's `start`; 2026-11-25 for the two that replace it; plan's Global Constraints;
  `tests/test_handoff_surfaces.py::test_the_source_has_one_send_and_no_surface_names_it`, `::test_every_way_of_naming_the_send_reaches_only_its_route`,
  `::test_the_send_scan_follows_every_way_of_naming_a_function`, `::test_no_tool_on_any_surface_and_no_word_can_send_a_handoff`):
  `POST /api/handoffs/{id}/confirm` mints the token after the row's state and hash and a FRESH readiness check, `POST …/send` takes it
  (`handoff.take`) inside one write that also makes the request row and writes the `egress` row, then calls `handoff.request` with
  nothing held; `POST …/approve` claims the row, then calls `handoff.approve` with nothing held; `POST …/refuse` calls `handoff.refuse`.
  No tool on any surface, no chat turn and no spoken word reaches `confirm`, `take`, `request`, `approve` or `refuse`, however they are
  named (`from … import … as`, a module alias, `getattr`, a bare reference, `vars`, `__dict__`: `tests/lookup_helpers.callers`, generic
  over the module); "send it" is answered "Sending needs a tap on the screen." and changes nothing.
- **The token is bound to everything the sheet named, and its `by` is `tap`** (2026-11-24; since 2026-11-25 also the path, the default
  branch, the allow list and the model; `handoff_brief.binding`, `handoff.confirm`, `take`, `_row_binding`;
  `tests/test_handoff_send.py::test_the_send_starts_exactly_what_the_sheet_named`, `::test_a_card_changed_after_confirm_is_not_sent`,
  `::test_a_token_is_single_use_tap_only_and_lapses`, `::test_a_token_dated_in_the_future_is_lapsed_at_the_send`,
  `::test_a_folder_moved_in_the_config_after_confirm_is_refused_at_the_send`, `tests/test_handoff_brief.py` (the four new bound fields),
  `tests/test_handoff_approval.py::test_the_request_carries_exactly_the_card`): the prompt (as
  stored: the stored prompt and its SHA-256 are the truth, never rebuilt at the send), the machine, the folder, where, may, budget,
  hours, the mark, the path, the default branch, the allow list and the model (the last four copied from `handoff.folders` at the
  confirm; `take` refuses `stale` when the folder no longer says the same); `secrets.token_urlsafe(32)`, only its SHA-256 stored, compared with `hmac.compare_digest`, single use, five
  minutes (60 s of slack the other way); a newer confirm, a PUT, a revise or a discard drops the others. Settings change only through
  the PUT: a confirm whose settings are not the card's is `stale`. A spoken send (Later) would come with `by` `said`, refused today.
- **The `egress` row is written before the wrapper is called; no lock is held across a machine or a push** (2026-11-24; since
  2026-11-25 `request`, `approve`, `refuse` and the notification too; `handoff.take`, `request`, `approve`, `refuse`, `stop`, `poll`,
  `api.handoff_send`, `handoff_approve`, `_push_approval`; `tests/test_handoff_send.py::test_no_lock_is_held_across_the_machine`,
  `tests/test_handoff_approval.py::test_no_lock_is_held_across_the_request_the_approve_or_the_push`,
  `tests/test_handoff_tracking.py::test_poll_holds_no_lock_across_the_machine`): the send writes and commits, lets go of `commit_lock`,
  calls the wrapper, then writes what it answered, then pushes on a connection of its own; the approve claims and commits, calls the
  machine, then writes; confirm's readiness check, Refuse, Stop, Check now, the folder check and the poll's `status` the same. A
  write to a LIVE row must change `updated_at`, or the poll's compare-and-set does not see it.
- **Others' words only inside the fence** (2026-11-24, Ruling 3; `handoff_brief.data_section`, `boundary`, `handoff._quotes`;
  `tests/test_handoff_brief.py::test_others_words_appear_only_inside_the_fenced_data_section`,
  `::test_his_own_tasks_notes_are_fenced_and_cannot_close_the_fence`): a quoted finding, an evidence row, another's task and a Manual
  task's own notes go only inside `---- QUOTED h<id> <8 hex> ----`, every line behind "| ", every copy of the fence's name removed
  first; the fence name is random per draft. The model's goal, steps and done_when are REFUSED when over a limit or shaped like a
  heading, a rule, a quote or the fence (`check_fields`, `_SHAPED`), never cut or mended; `quote` takes only refs the session read.
- **The mark counts kinds; the copied-line flag compares hashes** (2026-11-24, Planner's calls 6 and 7; `handoff_brief.mark`, `copied`,
  `mcp_server._record`'s `runs_json`; `tests/test_handoff_brief.py::test_the_mark_counts_kinds_and_names_nobody`,
  `::test_copied_flags_an_eight_word_run_and_nothing_shorter`): "Drafted after reading two mails and one web finding", never a sender's
  name (a display name is a stranger's text said in the server's voice); a step that repeats an 8-word run of what the session read is
  marked "repeats words it read", never refused; no stranger's text is stored twice (16-hex hashes, at most 4,000 a row).
- **What Factotum says after a draft is its own, from the row** (2026-11-24; `handoff.drafted_words`, `goal_span`,
  `assistant._after_handoff`; `tests/test_handoff_draft.py::test_the_drafted_sentence_never_says_a_models_or_a_strangers_words`): the
  machine's or the repository's name from the config, the goal inside “…” only as HIS run of words of that turn, the mark; the model's
  words after `handoff_draft`, `handoff_revise`, `which_folder` or `off` are released unsaid.
- **`REVIEW_LABELS` and `REVIEW_ORDER` are unchanged; the new reasons live in `MORE_LABELS` and `ORDER`** (2026-11-24, the plan's Global
  Constraints; `lifecycle.MORE_LABELS`, `ORDER`, `label`, `labels_shipped`;
  `tests/test_handoff_review.py::test_the_shipped_labels_gain_handoff_only_when_an_item_has_it`,
  `::test_review_answers_are_unchanged_with_the_new_reason`, `tests/test_handoff_fixpass.py::test_a_lost_handoff_has_its_own_label_on_review`):
  the golden file records the View's WHOLE labels dict and `tests/test_review_said.py:200` pins `REVIEW_ORDER`, so a new reason is a
  `MORE_LABELS` key shipped only when an item carries it (the pass's View and `GET /api/review` both ship `labels_shipped(entries)`,
  which is `REVIEW_LABELS` itself otherwise) and a rank in `ORDER` (`handoff_lost` then `handoff`, just before `new`); every ranker reads
  `ORDER`. A new reason of a later stage goes the same way, or it is a deliberate re-recording.
- **A finished hand-off writes no batch and closes nothing; nothing is suggested on it** (2026-11-24, Q5; `handoff.end`,
  `recommend._rule`, `planner.py`'s two kind lists; `tests/test_handoff_review.py::test_a_finished_handoff_brings_its_task_to_review_and_writes_no_batch`,
  `::test_no_answer_is_suggested_for_a_handoff_item`, `::test_a_report_saying_all_done_changes_nothing_and_suggests_nothing`,
  `::test_the_planner_never_sees_a_handoff_row`): one `runs` row, one `handoff_finished` evidence row (with a task), no batch, tray or
  `changes` row; `recommend` none and `held` "Nothing is suggested. A session's own report is not proof."; the planner leaves the kind
  out of both its evidence reads (an older build's planner does NOT: SETUP §18's back-out judges those rows first). The report is
  others' words everywhere: `esc()` inside “…” on the page, `flat` / `_quoted` and `from_others` in speech, `{text, data}` to the model
  (`task_get` marks it too), terminal escapes taken out before control characters (`handoff_machines.clean_text`).
- **`handoff.enabled` is OFF when absent, in neither `PAID_SWITCHES` nor `ON_WHEN_NEW`, and the text "true" is off** (2026-11-24, call 1;
  `config.DEFAULTS`, `handoff_machines.enabled` (`is True`); `tests/test_handoff_schema.py::test_the_new_keys_and_their_defaults`,
  `tests/test_handoff_machines.py::test_off_reaches_nothing`): off, the four tools are not offered, every hand-off write but Stop
  (and since 2026-11-25 Refuse, the passkey routes, a machine's switch and a folder's edit and removal; adding or checking a folder
  needs the switch on) answers 409 `off` and no readiness check
  runs; a hand-off already running is still polled (`handoff._reaching` forces the switch on
  for `status` and `stop` only) and Stop still works. The file-only keys (`ssh_key`, `known_hosts`, `check_timeout_s`, `poll_seconds`,
  `stall_minutes`, `machines`) keep their literals in code and the three YAML files; a machine's `route` is required (no default).
- **A card is used up only once a run is known; a request that starts nothing leaves a draft; a lost answer is not "Nothing ran"**
  (2026-11-24, stage 5's Ruling 4 and the 3+4 review's HOLD 1; rewritten 2026-11-25 by hand-off approval and the fix pass's follow-up;
  `handoff.requested`, `approved`, `_use_card`, `_back_to_draft`, `_back_to_waiting`, `apply_status`;
  `tests/test_handoff_send.py::test_a_refused_request_is_a_draft_and_its_egress_row_says_so`,
  `tests/test_handoff_approval.py::test_an_untouched_refusal_returns_the_draft_with_its_reason`, `::test_a_launch_that_had_begun_uses_the_card_up`,
  `::test_a_lost_approve_answer_is_starting_for_the_poll`, `::test_a_refused_or_lost_request_returns_the_draft_and_stops_the_number`,
  `::test_a_starting_row_the_machine_still_holds_pending_waits_again`,
  `tests/test_handoff_tracking.py::test_an_unread_start_that_stays_unknown_is_lost_track_of_never_nothing_ran`): a request the machine
  refused, his Refuse, a lapse and an approval refused before the first change ("nothing was touched": `touched: false`) leave the card
  WAITING and the hand-off a draft with its reason, to send again as a new request; only an approval answered `started`, one refused
  after the launch had begun (`touched: true`: `failed` / `not_started`, the card offering Copy and "Ask for a new draft"), and a
  claimed row the poll finds running, ended or `lost` use the card up (`_use_card` has no other caller, and none of those rows comes
  back to awaiting or a draft). An approval whose answer was lost stays `starting` (it may have run), the card NOT used up; the poll
  believes the machine's `pending` for it only once the claim is two minutes old (then back to `awaiting`, or a draft `lapsed` with a
  stop, `approved_by` cleared); still unknown after two minutes it is `lost` / `unreachable`, and Stop reaches it (`stoppable`).
- **A `systemd-run` that passes its bound is no refusal: the wrapper keeps the run's folder and exits 1** (2026-12-11, W1; `tools/factotum-handoff`
  `Unsure`, `launch`, `_approve`, `do_approve`): in `launch` a `systemd-run` whose bounded wait ended with no answer (`rc is None`, which also
  covers a `systemd-run` that could not be executed) raises `Unsure`, because its unit may have started; `_approve` keeps the run's folder for
  its supervisor, `do_approve` raises it again and the wrapper exits 1. Every Factotum already reads exit 1 as an ambiguous answer, so the
  hand-off becomes `starting` / `unreachable` as above, the poll follows it and Stop reaches it; it never says "It did not start. Nothing ran.".
  A `systemd-run` that answers non-zero is still `refuse("detach")` with the folder dropped. The wrapper's version stays "2" and the protocol is
  unchanged, so an older wrapper keeps working and keeps W1 until it is installed again on that machine (SETUP §18). A unit that never started
  shows as running for up to 120 s, then ends failed or gone (OPEN_POINTS). Tests: `tests/test_handoff_launch_unsure.py`
  (`::test_a_timed_out_systemd_run_whose_unit_started_keeps_its_folder_and_stop_reaches_it`,
  `::test_a_systemd_run_that_answers_a_failure_is_still_the_refusal_it_was`,
  `::test_factotum_keeps_a_lost_launch_starting_and_follows_it_to_running_and_stop`).
- **Five failed polls end a run `lost`, and a lost row is not polled again** (2026-11-24, Ruling 5; `handoff.LOST_AFTER_FAILURES`;
  `tests/test_handoff_tracking.py::test_a_bad_answer_or_another_machine_never_ends_a_run_as_finished`): Stop still reaches it; its report
  is not collected (slow re-polling is carried). Removing the `handoff` block or a machine from the file loses track of its live runs.
- **A hand-off is read by its card's id, and a prompt needs no task** (2026-11-24, Ruling 8 and the review's S3; `handoff.of_card`,
  `GET /api/cards/{card_id}/handoff`, `GET /api/handoff/live`, `openCard`'s `handoffCardRead`;
  `tests/test_handoff_fixpass.py::test_a_prompt_cards_handoff_is_read_by_the_card_id`,
  `tests/test_handoff_page.py::test_a_sent_card_is_reached_from_any_tab_and_the_live_ones_are_listed`): every card's page asks the
  server; `ui.cardHo` (this tab's sessionStorage) is only a shortcut until the answer, and a 404 removes it. Today lists the awaiting
  (since 2026-11-25), live and lost-track hand-offs; the stack's Waiting block does not (it is the frozen controller's).
- **Only a pointer's click on the sheet's Send sends, 600 ms after the sheet was drawn; Send to… is only on the full card** (2026-11-24,
  the review's S1 and S4; `HOFF_SETTLE_MS`, `hoffMore.sheetAt` / `sheetDown`, `handoffClick`, `handoffDismiss`, `handoffBusyDraw`,
  `promptCardHtml`'s `canSend && o.full`; `tests/test_handoff_page.py::test_a_second_tap_on_send_to_never_sends_through_the_sheet`,
  `::test_the_compact_card_offers_no_send`, `::test_send_needs_confirm_then_a_tap_on_the_sheet`): the click counts only when its
  pointerdown landed on the sheet's Send since the draw and at least 600 ms after it, with `isTrusted` and a click count; any other
  press or any key shuts the sheet (a keyboard can never send); a timer or a poll only reads; Send to… is disabled and reads "Checking
  the machine…" while its confirm runs. The hash sent is the one DRAWN (`data-sha`); an edit is PUT first and its answer must be the
  text he read. A prompt card is never drawn on Review (`aloudWaitingHtml`'s filter, the one controller edit), and the hand-off's
  page code names nothing else of the controller. The compact card's own "Send to…" (2026-11-26, the owner did not find Send) is
  only an opener: `data-card-act="edit"` with `data-ho-opener`, which `aloudCardTap` turns into `openCard` and nothing else (no
  route, no machine, no token); the page it opens asks the machine's readiness as Edit's does. Never give it `data-ho-act`.
- **A machine's readiness is kept for display with its time; only a fresh check allows a send** (2026-11-26; `handoff_machines._LAST`,
  `last_ready`, `handoff._cached_ready`, `_ready_public`, `folders_ready`, the page's `handoffReadyWords`, `handoffAutoCheck`;
  `tests/test_handoff_readiness.py`): the newest answer per (machine, folder) lives as long as the process, whatever the config's
  fingerprint (a folder changed in Settings used to drop every cached answer at once, so a plan draft could not be raised to act),
  and is shown "ready · checked 3 min ago"; "not checked yet" only when never asked. It feeds the card's pickers and Settings only:
  the confirm makes its own fresh check, and `_confirmed_ready` (the approval's ids) reads the fingerprinted `_READY` within
  READY_CACHE_S. A machine switched off is a card's `problem` whatever it answered before. Background checks (Settings opened, a
  draft's own page opened) go through Check now's route at most once a minute per machine from one page; a draw never posts
  itself (Settings' first draw after an opening schedules them for after it, `hoffMore.setOpen`, cleared by `render` off Settings).
- **Nothing Factotum holds can approve a run** (2026-11-25, hand-off approval's anti-goals; `tools/factotum-handoff` `assertion_ok`,
  `challenge_of`, `_approve`; `tests/test_handoff_p256.py` (the published P-256 vectors, an independent signer, `assertion_ok` part by
  part), `tests/test_handoff_wrapper.py::test_request_starts_nothing`, `::test_approve_starts_exactly_what_was_requested`,
  `::test_an_approval_is_single_use`, `::test_a_bad_signature_changes_nothing_and_the_fifth_drops_the_request`,
  `::test_what_changed_since_the_request_is_refused_untouched`, `::test_a_store_edited_on_disk_after_the_request_is_never_launched`,
  `tests/test_handoff_surfaces.py::test_no_code_of_factotums_writes_a_machines_file_and_its_verbs_are_the_wrappers_six`): a run starts
  ONLY at the wrapper's `approve`, after an ES256 signature by a key in THAT machine's file over a challenge covering everything the
  run uses (a fresh nonce, the real path, the origin URL the wrapper read, the default branch, where, may, budget, hours, the uuid, the
  allow list, the model, the prompt's hash), the challenge worked out again from the stored request at the approval, used once. No
  trusted folder, no remembered approval, no fallback, no switch; Factotum has no code path that writes a machine's file or makes an
  assertion (the page passes the browser's answer on, the routes only clean it). A new verb, a new key in the file or a new field of a
  run joins the challenge or is refused; never "trust" something because Factotum sent it.
- **The approve route CLAIMS the row before it reaches the machine** (2026-11-25, the fix pass's Ruling 12; `handoff.claim`, `held`,
  `api.handoff_approve`; `tests/test_handoff_approval.py::test_approve_claims_the_row_before_the_machine`,
  `::test_a_refuse_that_wins_the_race_means_the_approve_calls_no_machine`, `::test_a_failed_write_after_a_launch_leaves_starting_and_the_poll_finds_the_run`,
  `::test_a_second_approve_answers_the_state_the_first_left`): inside `held(hid)` (one approve, refuse or lapse of a hand-off at a time in
  the process) the press is counted first, Settings read again (`changed_since`: a switched-off machine or a changed folder drops the
  request with a stop and returns the draft, never approved), then ONE committed compare-and-set from `awaiting` THAT request (the
  page sends `request_id`) to `starting`, and only then the machine; a Refuse or a lapse that won the race leaves `{already: state}`
  and NO machine call, a `starting` row answers Refuse `busy`, and a write that fails after a launch leaves `starting` for the poll
  (never an `awaiting` row that later lapses as "Nothing ran" while a session runs). Never reorder these steps or approve from a read
  taken before `held`.
- **The approval block never fails open and shows what is signed as it is** (2026-11-25, the fix pass's FIX 4; `handoff.clean_summary`,
  `_exact`, `approval_public`, `web/app.js` `handoffSummaryWhole`, `handoffApprovalWhy`, `handoffApprove`;
  `tests/test_handoff_approval.py::test_the_summary_is_kept_as_the_machine_read_it_or_refused_whole`,
  `tests/test_handoff_page.py::test_an_incomplete_summary_offers_refuse_only`, `::test_the_path_is_drawn_as_it_is_and_the_read_mark_is_in_the_block`,
  `::test_no_passkey_on_this_device_offers_refuse_only`, `::test_approve_asks_the_passkey_first_then_posts`, `::test_approve_keeps_the_sheets_settle_rule`,
  `::test_the_approval_draws_the_machines_summary_as_text`, `::test_approve_is_only_on_the_cards_own_page_and_never_on_review`): the
  path, the remote, the earlier remote and each allow entry are kept CHARACTER FOR CHARACTER (two spaces stay two) and a summary with a
  control character, a line or paragraph separator, or one not text in them is refused whole (a draft `unreachable` and a stop);
  Approve is offered only on a WHOLE summary (path, remote, default branch, where and may of their sets, hours a number, a prompt hash
  equal to the card's), on this page's host as `rp_id`, with an id both sides know, before the expiry; else a line and Refuse only. It
  is drawn from the MACHINE's summary through `esc()`, never a link, never Factotum's idea of the folder. `navigator.credentials.get` is
  the FIRST call in the tap (no await, fetch or timer before it: iOS loses the gesture), and a pointer's click counts only 600 ms after
  the block was first drawn for that challenge.
- **At exit 2 a machine's refusal is a KEY from a fixed table, never its words** (2026-11-25, the fix pass's Ruling 13;
  `handoff_machines.REFUSE_KEYS`, `refusal_key`, `MachineError.key`, `WORDS["file_refused"]`;
  `tests/test_handoff_machines.py::test_the_refusal_keys_are_the_wrappers`, `::test_an_old_machine_file_says_so_and_garbage_says_nothing_more`,
  `::test_every_refusal_key_has_a_sentence`): `call` reads at most 64 bytes of stderr and takes only the exact line `factotum-handoff:
  refused: <key>` with a key of the wrapper's own (`REFUSE_KEYS` is read from the wrapper's source by the test); anything else is None
  and never repeated. A `config` refusal of `describe` is "That machine's own file was refused. …" (a file that still lists folders, or
  one others can write); its words name the place without a tilde because `speakable` would mangle one. A new refusal in the wrapper
  joins `REFUSE_KEYS` (and `REQUEST_WHY` with a sentence) or the test fails.
- **`handoff.folders` and `handoff.machines_off` are checked on BOTH write paths, and an orphan is kept** (2026-11-25; Ruling 10, Ruling
  14; `handoff_machines.folder_entry`, `folders_problem`, `entry_problem`, `machines_off_problem`, `orphans`, `api._save_folders`,
  `PUT /api/settings`; `tests/test_handoff_folders.py`, `tests/test_handoff_approval.py::test_the_folder_routes`,
  `::test_an_orphaned_folder_entry_never_jams_settings`, `tests/test_handoff_page.py::test_orphaned_folders_are_listed_with_remove`):
  the dedicated routes and the generic PUT refuse a bad value whole (400, nothing written); the folder routes validate only the entry
  they touch, so an entry of a machine the file no longer names stays as stored, unoffered, listed with Remove (matched case-blind,
  and by alias too). A folder's `path`, `repo` and `default_branch` come from the machine's `check` at the add and are never typed; the
  edit takes no path, machine, key or repository. A machine's `folders` in `config/factotum.yaml` are not read (`file_folders`). The
  generic PUT can still store a typed path or repository (carried: harmless to the boundary, the machine signs what it reads).
- **The stored passkey decides nothing** (2026-11-25; `factotum/passkeys.py`, `handoff._approval_of`, `_label_of`;
  `tests/test_passkeys.py`, `tests/test_handoff_approval.py::test_the_passkey_routes`, `tests/test_passkey_page.py`): the `passkeys`
  table lets the page name the credentials to ask for and show the block to paste, and labels who approved; a machine trusts only its
  own file's keys. Removing one in Settings changes nothing a machine checks (a lost phone is removed from every machine's file). The
  enrolment's public key is a P-256 point checked on the curve; it is the app's future Face ID lock's store too, so keep it named for no
  one feature.
- **A notification's tag is short, like `ho-12`** (2026-11-25, the design's section 10; `handoff.approval_notice`;
  `tests/test_handoff_approval.py::test_the_notice_lives_as_long_as_the_request`): Apple's push service once answered 400 to a
  notification tagged `passkey-check` and accepted the same one tagged `test` (unexplained, one failure and one success); the approval's
  is `ho-<request number>`, with no buttons, urgency high and a TTL of the request's seconds left (60 to 3600). Keep new tags as short.
- **Publish's token sits beside the hand-off's approval and is a different thing** (2026-11-27, task stats 2; `stats_publish.confirm`, `take`, `TOKEN_KEY`
  `state.stats.publish_token`): a hand-off is approved with a passkey; Publish and Download are his tap on the page, behind the page's own gate
  (Cloudflare Access on the hostname; Factotum makes no sign-in check of its own). The token is single use, bound to the bundle's hash, the how and the folder,
  lives five minutes, is kept only as its SHA-256 and is deleted in the commit that writes the egress row. **What leaves is committed before the first
  byte** (egress kind `publish`, dest the folder's label or `download`, never a path), inside `stats_publish.held()` (one Publish or Download at a time,
  a second answers 409 `busy`). Publish never writes a program and never runs `git` or a subprocess. Details: stats.md, ops.md.
  Tests: `tests/test_publish_routes.py::test_the_token_is_bound_single_use_and_lapses`, `::test_the_egress_row_comes_before_the_first_file`,
  `::test_a_second_publish_while_one_writes_answers_409_busy`.
