# Open points, by stage

Moved whole from `CLAUDE.md` on 2026-11-26. A backlog, not conventions: what each stage's reviews left, what was never seen on a real device,
the owner's open questions and the paid checks still to run. Newest stage last.

- **Left as they are on purpose in stage 2A; do not "fix" them in passing** (2026-11-23): "I meant Friday week" goes to the model,
  because `dates.resolve_spoken`, Review's reader of a spoken Later, does not read "<weekday> week" and teaching it changes Review aloud
  (Ruling 10); "Mm" is answered as not understood, because adding it to `match.BACKCHANNEL` changes what Review aloud answers (Ruling 11);
  "seen" includes an id the model asked for by number (Ruling 18, above); the model's `assistant_view` switching a Review-mode session
  that may leave Review to Assist mode is intended, as the fast path's views do (Ruling 20); Assist mode's `walk_move` takes only `to`
  (next and back are stage 3's, built 2026-11-24: only while the working list steps) and `assistant_focus` marks every focus `model` (Planner's calls 20, 21); a strip row's `staged` is the
  fast path's change only, so a page's Take back keys off the tray (rows of origin `assistant` above the turn's revision), never off it.
- **Two open defaults of stage 3, built and told at the deploy, not ruled by the owner** (2026-11-24, the plan's "Open with the
  owner"): "add a task …" said during Review aloud LEAVES Review for Assist mode, as a view does (Planner's call 11;
  `tests/test_assist_add.py::test_capture_in_review_mode_leaves_review`); the earbuds' Previous while a list steps goes back one
  task (Planner's call 8; `tests/test_assist_cards_page.py::test_earbuds_step_while_stepping`). Either is one line to turn the other way
  if he asks.
- **Known open points after stage 2B** (2026-11-24; the ledger `.superpowers/sdd/2026-11-23-assistant-stage-2b/progress.md`, to be
  kept under `.superpowers/kept/assistant/stage2b/` after the deploy). Of stage 2A's list "For plan 2B": DONE: the keepers stopped
  from `tests/conftest.py` (`_stop_keepers`) and the ear-touch test counting the request's own touches (Ruling 29); a `mode` on every
  start the page makes; the `page_token` on `POST /api/assistant/focus`; the strip's and the walk's text as plain text; Settings'
  control for `assistant.enabled`; the model's rows taken back from the TRAY (the strip has no Take back: Planner's call 9); the
  prompt's two lines (the paid check of them is the lead's, Task 11 Step 7); the eager drop; pruning; `/r/{token}` counting a press;
  the command's `os.path.samefile`, "closed" only after the stop, a signalled turn's `runs` row, the read-only probe before an older
  file is refused (no WAL switch); the tests for F1, F5, F15, F16; the soak tool's three faults; the class test of Ruling 27 driving
  the four speaking paths; the statement-count test's `aloud-job` blind spot; "It was needed by …" for a past goal date
  (`v_w_needed_past`). RULED OUT: marking a tray replay (Planner's call 13) and counting no press for `/api/add` / `/api/chat/create`
  on a 400 or a proposal's Apply on a 409 (call 14). CARRIED TO STAGE 3 (its plan's "Carried" list): a row the owner re-stages with
  exactly the model's value keeps origin `assistant`; the matcher's tuning list ("note that one is wrong", "remind me at nine" with no
  day, "I've got an hour", "for the the grant", "Mm", "I meant Friday week"); Review aloud's two faults as deployed (a long "tell me
  more" losing "And more on the screen.", the ending's reply against its clip); F9 and a stranger's display name exempting a one-word
  name from `names_task`; a tool comparing two builds on a version-3 copy; walks of kind `review` not pruned. Ruling 12: the Review
  tab draws no remote bar, and Review aloud started there takes a session held elsewhere over as it always has (an Assist session on
  the phone included, with no line; told at the deploy). Left by the stage's reviews, minor: the first follow look comes 15 to 22 s
  after a load; a session's lost line is drawn up to 15 s late on another device; `aloudWhere` is outside the tab scan;
  `taskOpened`, the `.infocus` marks and Talk are outside the differential (held by node tests only); `aloudMicOpen` closed during the
  detector's load leaves the worklet port open; a heard-but-not-promoted list is drawn as pending until the next walk read; a tap the
  server refuses as `moved`, and a replayed row button, count as "certain" for heard; the fixture's "a keeper still alive fails the
  test" branch is untested; a listener re-added to a panel node between two renders is uncounted by the soak while that node lives;
  a Claude tool's own move landing during a fast-path say still drops that turn (one `core.turn` wide) and `not_understood` in
  `NOT_A_MOVE` is unpinned; an Assist say costs 121 statements on 7 connections (109 on 6 before 2B); `report.keep_days` reads a value
  under the floor as the default 90, not 31; the command's join of a killed turn's thread is not under `suppress`, a WAL-mode older
  file it refuses keeps empty `-wal` / `-shm`, a SIGINT during its cleanup can still cut the stop, a signal between turns leaves a
  committed `hearing` turn row; the page keeps a replaced Review panel's nodes alive for a while (bounded); not looked at: 701 to
  1279 px with the stack, dark mode, a real iPhone. Found by the whole-stage review (`final-review.md`, DEPLOY GO, no hold), for stage 3:
  a session thread missing from the newest ten `sessions` would be drawn with a composer and Delete (the server refuses both with
  409; its mutant M8 survives, the smallest test opens such a thread); "pin it" on a task already pinned says "Staged for …: pinned to
  Top." though nothing was staged (`pin:nothing`). Fixed in its fix pass (`6130086`): Talk's invisible tap edge reached 4 px into the
  phone's tab row; its tap area is now about 33 px tall (the screen's top to the tabs), not the 39 px a phone target wants. In the
  minute between a merge and the restart Talk on the old server reads lists but draws no focus line and "back to review" stays on
  the tab (no `mode` in the old answers): SETUP §18 says to tap no Talk then. The sentences' own hint in Settings still says "five cents for a session's first"
  (`tests/test_aloud_page.py` pins it word for word); the measured figures are on Talk's switch. Three questions are the OWNER's,
  unchanged by this stage, each with the words to put to him (closed: all three answered by the owner on 2026-12-10, see the last section): (1) an Apply said aloud is trusted like a tap (`applied_by` `said` is in
  `mcp_server.HAND_APPLIED`), even when the tray holds a row a connector or skill staged with a stranger's address, so
  `_spoken_applies` then counts that address as known (the 2026-11-20 convention above reads stricter than the code: it distrusts
  only an Apply made without a hand). "When you say "apply" aloud, Factotum treats it like your tap on Apply, even if a Claude
  conversation staged one of the rows; you hear the summary first, but it does not name a new email address. Do you want a spoken
  Apply to stay limited for rows a Claude conversation staged, as an Apply nobody tapped is?" (2) The model's edit of a field
  replaces, or deletes, a row the owner staged under the same editor key (origin page, said or carry), said as "That replaces what
  you had staged …" or "Taken back …". "If you staged a new name on the screen and then ask Claude aloud to change it, Claude's
  version replaces yours and you are told so. Should Claude instead be refused when you have already staged that field?" (3) The
  Apply read-back says "renamed" but not the new name, and since the fix of Ruling 27 the voice keeps saying the OLD name until the
  Apply. "When Claude renames a task by voice, you hear only "renamed", and until you apply it the voice keeps the old name. Should
  the read-back say the new name, quoted as Claude's words ("renamed to …")?" The paid checks of 2026-11-24 for stage 2A ($0.167 in
  all, SETUP §18 "The paid checks"): never write that the paid soak passed; it reported FAIL on a listener check since shown to be
  the tool's fault and fixed (the check compares the figure outside `#panel`). Stage 2B's rehearsal: SETUP §18 "This release: the
  assistant's page".
- **Known open points after stage 3** (2026-11-24; the ledger `.superpowers/sdd/2026-11-24-assistant-stage-3/progress.md`, to be
  kept under `.superpowers/kept/assistant/stage3/` after the deploy; the whole-stage review and the lead's paid check are SETUP §18
  "This release: stepping and adding by voice"). CARRIED TO STAGE 4, unchanged from 2B's list: a row the owner re-stages with
  exactly the model's value keeps origin `assistant`; the matcher's tuning list ("note that one is wrong", "remind me at nine" with
  no day in a change, "I've got an hour", "5 mins", "for the the grant", "Mm", "I meant Friday week"); Review aloud's two faults as
  deployed (a long "tell me more" losing "And more on the screen.", the ending's reply against its clip); F9 and a stranger's display
  name exempting a one-word name from `names_task`; a parity tool for version-3 copies; walks of kind `review` not pruned; and from
  2B's review, a session thread missing from the newest ten drawn with a composer (the server refuses), "pin it" on a pinned task
  saying "Staged …" (`pin:nothing`). Of this stage, still open: `cards.accept` leaves `batch_id` NULL between its two commits (a
  crash there leaves an accepted card no undo can find) (closed 2026-12-11: see the last section); a reopen after History's undo does
  not bring the card's reminder back (it answers `reminder_not_set`) (closed 2026-12-11: see the last section); a quiet spoken "accept" is not asked first (it needs a question kind of its own, bound to the card's
  id and rev; `turns.py` is never edited); a card title's own colon and dash are said as written (a voice add's "Added. …" says them as a
  comma since the fix pass, `assist._whole_name`); after a tap, "undo" says "Nothing to undo here. An Apply is
  undone with Undo on the screen." even when no Apply is meant, and "accept" with nothing just read says "No card was just read.";
  "No time was said" is not said for an unread time on the fast path; "add a task … you word it" is read by the fast path as his
  dictation (the paid check, SETUP §18; the prompt's lines 15 and 44 did not stop `add_task` there); the stage's field items A13 to A17 are in SETUP §23 only, in a subsection of their own, because
  `tests/test_assist_field.py` pins the page and the section to A1 to A12 (adding them to `factotum/web/assist-field.html` needs that
  test's `ORDER` widened, on purpose). Page (Task 5): Edit opens `/c/<id>` on every device (no editor inside the stack); not looked
  at: the checkpoint's Keep going pressed on a phone, 861 to 1279 px, dark mode, a real iPhone; 2B's page items (a) Chat keeping a
  thread's origin beyond ten, (b) the first follow look at load and (d) a line on Review naming a session held elsewhere, not taken.
  For stage 4 (the plan's "Carried to stage 4"): cards of kind `finding` and `prompt`, `GET /api/cards/next` played at a gap, a card
  on the opened task by its `task_id`, walking cards one at a time; a fast-path row for `quick`; capture that files a goal by a
  staged `part_of` link; `card_words`, `_waiting` and `_card` read kind `task` only. The three questions that are the OWNER's are
  2B's, above, unchanged by this stage.
- **Known open points after stage 4** (2026-11-24; the ledger `.superpowers/sdd/2026-11-24-assistant-stage-4/progress.md`, to be kept
  under `.superpowers/kept/assistant/stage4/` after the deploy; the rehearsal, the paid checks and the fix pass are SETUP §18 "This
  release: web lookups, findings and your own sources"). CARRIED TO STAGE 5, unchanged: stage 3's carried list (2B's list: the
  identical re-stage keeping origin `assistant`; the matcher's tuning list; Review aloud's two faults; F9 and the display name
  exempting a one-word `names_task`; a parity tool for version-3 copies; `walks` of kind `review` not pruned), a fast-path row for
  `quick`, capture that files a goal by a staged `part_of` link, walking cards one at a time; the owner's three questions of 2A
  (above, under 2B). New for stage 5 (the plan's "Carried to stage 5"): DNS rebinding between `public_url`'s lookup and WebFetch's
  own (a name public at the check and private at the fetch is not caught by the watchdog; the hook, which P1 showed runs under the isolation flags, narrows the
  window; a pinned resolver needs WebFetch to offer one); a third party's source and a skill as a source, each behind the gate as a
  reader run with its own start check (refused by the validator today); source tools in Chat and the connector; a lookup about a task
  offered on the opened task when no session is live; `outside.finding_for_prompt` (stage 5's hand-off) reading `card_for_model`'s
  fields. Left by the reviews, minor: a homoglyph claim ("Sаy аpply now" with Cyrillic letters) passes `COMMAND_RE` and is said inside
  quotes after its host (it cannot act: half duplex, quoted, marked data, no tool takes a text; fold confusables before `COMMAND_RE`
  and add done, drop and yes); `COMMAND_RE` drops a true claim that names a task number or says "accept it"; a finding heard once and
  read again by "what's waiting" is noted at once by "add that to the task" (`stage_note` reads `heard_at` ever, as stage 3's accept
  does); `GET /api/cards/next` serves findings only, so a task card is never said at a gap; `MatchState.finding` adds up to three reads
  to every Assist-mode match; a source tool with a hyphen in its name is not offered (`SRC_NAME_RE`; his server's names are P3's);
  the reader's budget is the CLI's `--max-budget-usd` alone (Python does not sum one reader's cost; what a budget stop looks like is
  unmeasured); `auth: none` is accepted for any https host in the file (meant for a source on this machine or your own network). Page
  (Task 5): a finding read in a turn and cut by a press the server does not count reports nothing (it may be said again at a gap);
  `aloudCountsSure` does not name the lookup and finding buttons beyond their `data-press`; an opened task's findings are read once
  per task per load; What left shows the last 7 days only; a failed or lost lookup stays in the Waiting block until a newer one
  pushes it out or the session ends; the source's cap control has no `MINIMA` entry (the server refuses outside 1,000 to 20,000). The
  rehearsal (Task 6): Usage's web line says "1 searches, 1 pages read" for one of each; in the window the new Settings section is
  drawn on the old server and a tick there answers 400 "… is not a Settings key …"; after a rollback the old build's Usage names the
  lookup runs by the raw kind `lookup`; the field items A18 to A21 are in SETUP §23 only (`tests/test_assist_field.py` pins A1 to A12).
  Measured by the lead's paid checks (SETUP §18, P1 to P3, $0.52): the hook runs under `--setting-sources ""` when a page is
  fetched; the real init passes the start check (tools exactly WebFetch and WebSearch, `skills` and `mcp_servers` present and
  empty); the login works with the allowlisted environment; the model calls `lookup_request` in his words and Factotum asks
  first when it added a task's words; his Claude Context server's twelve read tool names pass `SRC_NAME_RE`. Found there and
  fixed in the fix pass (`22bffd6`): a claim over the limit lost the whole answer (kept up to 45 words now, `DROP_REASONS` in the
  run's summary); a reader reply with prose around it failed `no_answer` (`reader.find_reply`); and, the whole-stage review's
  one hold, a reader that ended with no reported cost counted nothing against the money bounds (`outside.counted_usd`, used by
  `Lookups.bounds` and `__main__._lookups_spent`: a new sum of lookup spend goes through it, never `SUM(cost_usd)`). Still
  unmeasured: whether WebSearch appears as a `server_tool_use` block; one `message.id` per model call; a failed WebFetch's text;
  `finding_note` called by the model with the card. Known and left: `assistant --lookups` sets the web switch only in its own
  process, so for a paid check web lookups are switched on in the COPY's own config or Settings (the model's tool process reads
  those); the budget a reader was really given is not stored, so a costless run counts the configured budget; the voice says
  nothing for a failed lookup (its card shows it); a finding is not said while he is speaking (`aloudGap`).
  Open defaults for the OWNER, told at the deploy: the web switches off until he ticks them (Ruling 1; the design said on); "Read
  whole pages" a second tick; a source's tick reaching only the next session.
- **Known open points after stage 5** (2026-11-24; the ledger `.superpowers/sdd/2026-11-24-assistant-stage-5/progress.md` and its
  reports, to be kept under `.superpowers/kept/assistant/stage5/` after the deploy; the rehearsal, the soak and the places for the paid
  checks are SETUP §18 "This release: hand-off to Claude Code, and the voice guide"). STILL TO RUN, the lead's paid and live checks on
  the owner's real machines once he has set them up, in the review's order: (1) P0 (free): `loginctl show-user <user> -p Linger` says
  yes on the Factotum host (else a local run dies at the service's restart); (2) P1 (free, every machine): `handoff-check` through the
  real key; a raw `ssh -i <key> <host>` with no command, with `supervise 1`, with a quote, a slash or a newline, with `-t` and with
  `-L`, each refused with exit 2 and nothing started; `/proc/sys/kernel/random/boot_id` and `/proc/<pid>/stat` readable;
  `/usr/bin/python3` 3.8 or later; the sheet's sentence names the config's machine and folder; `claude auth status` gives
  `loggedIn`, `authMethod` and `loginExpiresAt` in a form the wrapper reads; (3) P2 (at most $0.60): Copy on the phone; a plan-mode Send
  to an SSH machine's scratch repository (`start` returns at once, the run outlives the SSH session, `claude --resume <uuid>` equal to
  the init's session id, the egress row `ok` 1, what a plan run's result holds and the state Factotum gives it); on the phone a
  double tap on Send to… does NOT send and the compact card has no Send; a send to the host's scratch repository (the worktree from
  the local default branch holding the unpushed commit, `git push` denied and `remote_main_moved` 0, the end, Review's "A hand-off
  finished" with the report and no suggested answer, no batch, the Usage row); a run cut by a two-minute limit (SIGINT then a result,
  the worktree keeps its commits; or the cap's overshoot and subtype if the cap fires first); Stop on a live run, and `systemctl --user
  stop` after the supervisor is killed -9 (no orphan; `RuntimeMaxSec` on the unit); a start cut by the network ends lost /
  unreachable, never "Nothing ran", and Stop reaches it; `acceptEdits` on branch / main cannot write `.claude/settings*.json` or
  `.git/config`; whether `last_event_at` really advances during a long quiet tool call; (4) P3 (free): Claude Context finds the session
  by its id for a machine marked `context_indexed`; (5) P4 (at most $0.10, after the deploy): a live local hand-off survives the
  service's restart and is followed to its end, its card reached from a second device. From the voice guide's review, carried: the
  header control's tap target is about 25 px high on a phone (Close is 44 px); the control shows on a fresh install with Review aloud
  off, since `assistant.enabled` is on when absent (the guide then says where to turn things on). Carried from the reviews: W1, a
  `systemd-run` that times out but whose unit starts anyway is reported as a refusal ("It did not start. Nothing ran.") while its
  supervisor may run on (exit 1 and keep the folder would fix it) (closed 2026-12-11: see the last section); a lost row is not polled again (Ruling 5; poll slowly); the poll's
  one bounded wait per silent machine blocks the tick (a thread of its own); in `act` mode the session IS the owner on that machine,
  and only a separate operating-system user for hand-offs would be a real boundary (only branch protection stops a push; an act
  session can commit on the local default branch); submodules are empty in a hand-off's worktree; the prompt's folder line against
  the server's `which_folder`, and the prompt's line 54 not naming a hand-off's report; a $0.00-rounding budget refused only by the
  wrapper; the AST surface test's variable-verb gap; a hand-off read kept after the switch is saved; "assumed" with no sentence when
  done-when is empty; a hand-off whose card was pruned; `handoff-check` reads a folder ready whose wrapper allows less than the
  card's default (the confirm refuses it: "Those settings cannot be sent.", rehearsed); in the minute between the merge and the restart
  a tap on Settings → Hand-off's switch is refused by the old server and `/help/voice` loaded straight answers 404 there. Later (the
  plan's list): a spoken send through the fast path as his own word (the token's `by` and binding are in place); a mail or Slack
  message quoted by re-reading it live; a cloud routine as a pool member; Remote Control on a `copy` machine; machines added from
  Settings; a per-folder "no time limit"; stage 4's carried list unchanged (2B's list: the identical re-stage keeping origin
  `assistant`, the matcher's tuning list, Review aloud's two faults, F9 and the display name exempting a one-word `names_task`, a parity
  tool for version-3 copies, `walks` of kind `review` not pruned; a fast-path row for `quick`; capture that files a goal by a staged
  `part_of`; walking cards one at a time; DNS rebinding between `public_url`'s lookup and WebFetch's own; a third party's source and a
  skill as a source; source tools in Chat and the connector; a lookup offered on the opened task with no session live). The owner's
  three questions of stage 2A stay his, unchanged (above, under 2B). Open defaults for the OWNER, told at the deploy: hand-offs off
  until he ticks them (call 1); Drop stays on a finished hand-off's Review item, never suggested (call 13).
- **Known open points after hand-off approval** (2026-11-25; the ledger `.superpowers/sdd/2026-11-25-handoff-approval/progress.md` and its
  reports, `final-review.md`'s CARRY list, to be kept under `.superpowers/kept/handoff-approval/` after the deploy; the rehearsal and
  the deploy are SETUP §18 "This release: hand-off approval"). STILL TO RUN, the lead's paid and live checks on the owner's real
  machines once he has set them up for version 2, in this order (SETUP §18, ceiling $0.70): P0 linger; P1 (free) `handoff-check`
  through the real key and the raw ssh refusals (no command, `supervise`, `start`, a quote, `-t`, `-L`), a `request` with no approval
  starting nothing; P2 (at most $0.60) a plan-mode run approved on the phone FROM THE NOTIFICATION, a Refuse, a lapse, a run on the
  Factotum host; P3 Claude Context; P4 (after the deploy) a live run across the service's restart. NEVER SEEN: a real iPhone on the
  real flow (enrolment and approval inside the installed app against a real machine; the design's phone check signed a throwaway page's
  value only), a notification's tap opening the card, the remote-changed line ("Its remote changed. It was …") in a browser, dark mode;
  the phone width after the fix pass was seen only in Chromium at 390×844 (the rehearsal). CARRIED from the review: an `egress` row
  stays unknown when a Refuse lands while its request is in flight (`requested` finds the row a draft and records nothing); `PUT
  /api/settings` can store a folder with a typed path or repository (Ruling 10's spirit; the machine signs what it reads, so harmless to
  the boundary); a machine's clock ahead of or behind Factotum's (the expiry is the machine's, the lapse Factotum's, plus 60 s); the
  page says the time has passed from five seconds after the expiry while the server lapses at 60 s (Refuse works meanwhile).
  Request numbers start at 1 in each database (`handoff_requests` AUTOINCREMENT): a database restored from an older backup, or a
  second database pointed at the same machine, re-issues numbers that machine has seen, and those sends come back drafts ("…has seen
  that request number before") until the numbers pass; it fails closed (a later fix: `describe` reports the highest number used and
  Factotum starts above it). `held()` serialises approve, refuse and lapse inside the service's process only (nothing else writes those
  states today). Found by the rehearsal: a card's page left open past the expiry keeps offering Approve until something redraws it
  (`handoffApprovalWhy` is decided only when the card is drawn, and the 15 s re-read redraws only when the data changed); a tap then
  is answered by the machine (`lapsed`, a draft, nothing ran). The back-out (SETUP §18): the deployed build reads an `awaiting` row's
  card with a 500 and follows a version-2 run by the hand-off number, losing it after five polls, so Refuse and Stop come first (or the
  tested SQL statement for awaiting rows); a machine goes back to the version-1 wrapper and file, whose runs are numbered by hand-off
  number, so a number a version-2 request used there is refused (`seen` / `path`, from the code, not rehearsed). The three questions
  that are the OWNER's (stage 2A's, under 2B above) are unchanged. NEXT: the app's own Face ID lock, a design of its own reusing
  `passkeys` and the page's helpers.
- **Known open points after task stats 1a** (2026-11-26; the ledger `.superpowers/sdd/2026-11-26-task-stats-1a/progress.md`, `rehearsal.md` and
  the task reports, to be kept under `.superpowers/kept/task-stats/stage1a/` after the deploy; the rehearsal and the deploy are SETUP §18
  "This release: task stats, the record"). No paid check belongs to 1a. PARKED by the reviews: a scope with no `stats_day_counts` row means
  zero (the engine in 1s must read it so); `stats_days.config_json` holds the whole `stats` block (allowlist it for stage 2); the snapshot's
  `stats_days` insert holds the write lock while it computes (under a second today); the first night counts up to 30 days of activity at
  once; the tray and `POST /api/batches/apply` accept the three record ops by name (Planner's call 6; 1f decides); after a rollback the old
  build's Undo of a NEWER record batch leaves the row it replaced marked removed (that task has no live answer; a new answer replaces it);
  a close applied in the ten minutes before the follow-up job's first run gets no question (1f's catch-up covers it); the toast's per-day
  cap counts every offer made that day, also one for a batch undone afterwards; `followups.waiting_all` reads every `followups` row and
  filters in Python, and `toast_offer` counts the day's offers from every row with `toast_at` (the table gains a row per closed large or
  medium task and per drawn small one, so it grows slowly); an ordinary Canvas fetch re-reads each graded, not-handed-in item inside its
  `days_back` (7) every sweep, up to 20 reads. Page, from Task 6: on a phone the question can break inside "Task-N" at the hyphen (keep the
  token on one line); an unknown bucket key reads "not sure" (misleading only for a key added later); the line in a toast of its own has an
  empty message part; a "Working on it" press before the opened task's detail has loaded draws the plain button until it arrives (a second
  press then answers `already` and says since when); `tests/test_settings_nav.py` was edited (its node run of `renderSettings` needs
  `statsSettingsHtml`, `TIME_WORD` and the `stats` section; nothing loosened). NOT SEEN: dark mode beyond one phone screenshot, a real
  iPhone, a real Canvas submission read of every form (live keys were read once, 2026-11-26: `late_policy_status` and a dict
  `planner_override` were never seen, so no rule rests on either), a real Plaud length of every form (`9h99m`, `99m99s`, `99s` seen). The
  design's `stats.time.buckets` table, `min_answers`, `pool_k`, `week_starts`, `outside_sources`, `tag_share` and `tag_per_week` are NOT
  built (Planner's calls 3 and 4). LATER STAGES and what each waits on: 1f (Review's follow-up questions: the `f:` item, its order,
  options and decisions, the counts, the catch-up seed, Review aloud's words, one pattern in the aloud controller; waits on
  `followups.waiting`, the three ops and `task_records.answered`; may be built beside 1a; paid check T6); 1s (the Stats tab: the engine
  `factotum/stats.py`, the panels, the question box, `tasks_stats`, "How long did these take?" posting `how: later` to the time route,
  Settings' tap for the wider Canvas read; waits on 1a deployed; paid check T4; its tab goes between Projects and Log); 1v (stats by voice;
  waits on 1s; paid check T5); 1b (tags; waits on 1s for the panels; paid checks T1 and T2; the backfill is the owner's tap); 1t (the tag
  question on Review; waits on 1f and 1b); 2 (the public page; waits on 1s and 1b, the owner's settings per project, a title and a folder,
  paid check T3, a look on the phone); 3 (the resume export; waits on 2). The owner's three questions of stage 2A stay his, unchanged.
- **Known open points after task stats 1f** (2026-11-26; the ledger `.superpowers/sdd/2026-11-26-task-stats-1f/progress.md`, `rehearsal.md` and
  the task reports under `.superpowers/sdd/2026-11-26-task-stats-stage-1f/`, to be kept under `.superpowers/kept/task-stats/stage1f/` after the
  deploy; SETUP §18 "This release: follow-up questions on Review"). The stage's whole-stage review and ONE fix pass are still to come, so
  every item here is OPEN until its fix pass says otherwise. PARKED by the reviews: `followups.waiting_all` makes one `task_records.answered`
  read per waiting row on every count (about fifty during the catch-up, several counts per poll; fold it into the SELECT); `followups.item`
  builds all ten entries to return one; `tray.RECORD_ELSEWHERE` is not among the strings the central forbidden-words test reads; a staged
  answer whose task was reopened meanwhile reads "Its decision was applied." while only staged, and `takeBack` on it answers 404 so the row
  stays and the toast says "Not staged: …", a misleading word with nothing lost; `passAhead` on an item reached with Back flashes the next
  item for a frame, as cards and tasks do; the staged answer's label can be listed beside an open card of the same task once the task is
  reopened; a catch-up row not reached within 21 days lapses unseen (the design's three weeks; about fifty questions at ten a sitting need about
  five sittings, so a skipped day matters); `views.run("review")` and so Assist mode's review view leave follow-ups out by design; the first
  Log line of the seeding run reads "0 questions made; 51 catch-up questions made" (leave the zero part out); "Why did it go?" has no switch
  of its own (`stats.time.ask` governs the time question only); the echo guard may drop "a week or more" said within 1.5 s of the question's
  end (an existing mechanism: a field item); `_claude_words` has no words of its own for a follow-up's row. The ledger's Task 3 fix round
  changes five sentences (after a model turn "Staged: a few hours.", the Apply read-back "One change was staged by Claude: one answer to a
  question.", "Changed from about a day to a few days.", "Taken back your answer, for <name>.", the skill's line on Next); check them against
  the commit before relying on them. NOT SEEN: a real iPhone on the cards and the bar, Review aloud by a real voice on a follow-up (only typed
  turns and ONE model turn, T6, were run), the dark phone at every state. Paid checks so far: T6 only, $0.0785 of the $1.25 the owner approved for
  all stages of task stats. Open defaults for the OWNER, told at the deploy: the catch-up's number and pace, and that the drop question has no
  switch. The three questions of stage 2A stay his, unchanged.
- **Known open points after task stats 1s** (2026-11-26; the ledger `.superpowers/sdd/2026-11-26-task-stats-1s/progress.md` and the task reports
  under `.superpowers/sdd/2026-11-26-task-stats-stage-1s/`; SETUP §18 "This release: the Stats tab"). The whole-stage review and its ONE fix pass
  (4fc491d and its follow-up) are done; what they closed is said at the end of this item, and everything else here is OPEN. PARKED by Task 4's review (all Minor): (F1) the box's figure
  check is loose by design (every digit run of the tool's JSON is allowed, so a model's own number passes when it equals an id or a small count;
  "3 of 4" and percents built from returned runs pass; superscript digits pass; an NFKC fold before matching would close the last); (F2) no
  cooldown on the Canvas tap after a failed read (refuse a tap when the newest read is under about a minute old); (F3) a withheld reply still
  stores the turn's drafts and rejected list; (F4) the `stats` command prints "older than this code" to stdout, where `view` uses stderr.
  WORDS: at a count of one a sentence keeps a plural pronoun ("1 recording made 1 task, half of them 1 or fewer."); the Flow marks line says
  "Each is counted once" in periods where those closes are counted nowhere; Days' "For the N tasks you learned of" leaves dropped tasks out
  and counts Canvas and mail tasks whose learned-on day is unknown; "Fastest firm turnaround" picks across both classes (one task, not a
  sum); the busiest-hour line says no base; "Five answers a size are needed, you have given N" gives one N over all sizes. PAGE: Days' split rows (`days.split_rows`) are
  not drawn; Estimates are over all time, so a past month shows its sentences instead of "Not enough records". ENGINE: Flow's overdue reads the stored due while Follow-through's open overdue reads the due that counts (never side by side in
  words); a recording's link suggestions count under `recording` in What Claude proposed; `due_that_counts` reads the starting firm flag from the
  first `hard` change's old value, else the row's, so a removed date with no `hard` change row would read as soft (`batches` writes none such);
  "after the changeover" means after the day after the history start. The box's reply is the model's `reply_md` in digits: its prose led with
  Factotum's `said`, but the stored reply leaves the `said` sentences out (T4), so the box's reply is not led by `said` (closed by 1v: the stored reply is led by the last call's `said`). After a back-out a
  browser left on `/stats` answers 404 `{"detail":"Not Found"}` from the build before (no code can change that): open the root address. NOT SEEN:
  a voice session crossing to the Stats tab (the node tests of the two tab loops cover it), a real iPhone, dark mode at every panel. Paid
  checks so far in task stats: T6 $0.0785 and T4 $0.1337, $0.2122 of the $1.25 the owner approved for all stages. ANSWERED by the owner at the deploy (2026-11-26): Canvas deadlines closed in Notion before the changeover COUNT toward on time by the day a
  tool recorded there, with the note under the figure, as built (`definitions.imported_close_known` stays the place if that ever changes). Also told at the deploy and changeable in a line: the
  mockup's six defaults and the box's figure check. NEXT: 1v (stats by voice: `assistant_stats`, `dates.resolve_period`, Talk on the tab, the
  voice's one prompt change and the assistant's scope line; paid check T5: BUILT, see "after task stats 1v"), 1b (tags), 1t, 2, 3. The three questions of stage 2A stay his. UNTIL 1v, Talk has no
  stats tool: asked "how was my week" by voice, the assistant's model may answer from `tasks_query` with its own counting (the whole-stage
  reviewer's note on leaving the voice's scope line to 1v) (closed by 1v: `assistant_stats` and the prompt's four lines). CLOSED by the fix pass (2026-11-26): the hours sentences' origin and "0 to 0
  hours", the "checked" label at one answer, "below large" once large tasks are counted, not-judged named in Follow-through, "heard in a
  recording" said of every source, "nothing came due" before the history, the far-back custom range (an error, and slow), a custom range
  with no start, the two zero-hours sentences, "asked / let pass" of follow-ups never shown, and `reviews` with no sitting.
- **Known open points after task stats 1v** (2026-11-27; the ledger `.superpowers/sdd/2026-11-27-task-stats-1v/progress.md` and the task reports
  `.superpowers/sdd/2026-11-27-task-stats-stage-1v/`). WORDS: a twelve-month follow-through comparison with three-digit counts in both classes is 65
  words (the two class sentences alone are 52 to 61; the lead's ruling R5 lets a comparison's required sentences pass sixty and sheds nothing; a
  shorter noun than "the twelve months before" would bring it to sixty); "compared with October" right after "and last month" says "October,
  against October" (the last ask was October by then; left open). THE KNOWN GAP: a number sentence the
  model writes before ANOTHER tool's server sentence (a view, an add, a lookup, a hand-off draft) in a turn that later calls `assistant_stats` is
  said at that sentence, before the call drops anything; a turn that adds or looks up AND asks for statistics is outside the prompt's rules, and a
  view and a stats call cannot share a turn. BUILT BUT UNREACHABLE: `assist.STATS_REFUSED["split"]` (`st_v_no_split`) is no longer reachable from the
  fast rows after R6 (the effort split is now answered); only `compare` is. A `failed` turn ends a follow-up (`stats_voice.UNANSWERED` leaves it
  out): "and last month" after a failed turn builds on nothing. NOT BUILT: a person named in a question (`words.person`), and splits by person,
  size or kind of proposal (the engine keeps per-person rows for the top four only; who he owes most stays on the tab); kinds, skills and signals
  answered "once your tasks are tagged" (closed by 1b: counts, once a list is set on a counted task); a comparison of any figure but flow, finished and follow-through. TO KNOW: an ask stored late one
  evening and followed after midnight reads the new day's "this week" (its comparison days do not move); `understood.period` may be
  `last_12_months` and a configured project name may hold a digit (ids and names, not counts); a stored ask is pruned with its session, so a
  follow-up never builds on an ended one. PENDING THE REHEARSAL: the engine's time on the sentence thread inside a turn against the 10 s wait
  (`SPEAKER_JOIN_S`; ruling 4 says read once per turn if it passes half a second); whether a key typed into the Stats box while the voice speaks
  keeps its text (ruling 5; a lost text is a fix-pass item outside the controller). NOT REHEARSED, and why: listening and the phone's microphone
  (no phone; typed lines in the bar's box stand in) and the reading voice wherever the speech workers do not start under `PATH=/usr/bin:/bin`; the
  node tests of Task 5 and `tests/test_aloud_page_parity.py` cover the controller's behaviour the looks cannot. CLOSED by 1v: Talk and the stack on
  the Stats tab; the assistant's model counting from `tasks_query`; the box's reply led by Factotum's own sentences; the number pattern's one-digit
  hole (caught by the adversarial test); a refusal naming a project with a digit in it, said once the name is taken out. AFTER the rehearsal, T5 and the
  whole-stage review (2026-11-27), CLOSED by the one fix pass: a comparison's class saying "no outcome yet" of finished work; the history note
  after a span wholly inside the history and "All of it imported" after a comparison of which one span was; split rows of what went past
  in name order; "split that by project" on follow-through saying no project; a span compared with itself ("October, against October");
  a custom span before the earliest record said as one day; an engine error failing a fast-path turn; a model's stats turn ending with
  nothing about the answer; a model question before the call swallowing the item's question; two counts of the people he waits on.
  STILL OPEN from them: the engine's time inside a turn was some tens of milliseconds on the real data, so no per-turn cache was built;
  a press or a newer turn during a model turn now also stops number sentences held before it (ruling 1's accepted cost); a rehearsal
  server must be started with `--no-claude` (one unplanned paid turn, $0.0939, on a copy: `docs/conventions/ops.md`). Paid in task stats
  so far: $0.4575 of the $1.25 approved. ALSO OPEN: "There are no records that far back." (`st_v_before_records`, `coverage.earliest`) is said
  only through `stats_voice.answer`; the Stats box's `said`, `tasks_stats` and `stats --figure` still say a span before the data as its
  clamped day. NEXT (then): 1b (tags, built, below), 1t, 2, 3.
- **Known open points after the follow-up card change** (2026-11-27, the owner's request; `docs/conventions/stats.md`, SPEC "What Review aloud
  says"): "what are the options" is answered only in a session that may leave Review (in a Review-only session it is not understood, as
  before, and the choices are said by Review's own reply); the DROPPED question still reads its five reasons (one template to change if
  he wants it free too); the reader of lengths clamps a length below the first bound to "under half an hour" and above the last to "a week
  or more", and reads "N days" with the geometric middle of the working day; inside the card History's Undo and Earlier buttons are cut out
  by matching `historyHtml`'s own markup (a test pins the cut), and after an Apply the details stay as loaded until the card is opened again;
  a real microphone and a real iPhone were not rehearsed (typed lines on a copy were).
- **Known open points after task stats 1b** (2026-11-27; the ledger `.superpowers/sdd/2026-11-27-task-stats-1b/progress.md` and the task reports
  `.superpowers/sdd/2026-11-27-task-stats-stage-1b/`; SETUP §18 "This release: tags"). PARKED by the reviews, left on purpose: an undo can bring back
  rows whose own batch was since undone (they are not live on arrival: the list reads as set with no keys, nothing is lost); a retired key is dropped
  by a later owner edit of that list; a three-letter surname passes the name rule's person check and a name that appears only in a task's text (not in
  a counterpart or waiting-on) is not checked, both gated by his accept; a run can pass its $0.15 budget by one turn (the CLI checks the budget between
  turns; not measured), so the stated worst day ($0.65) and a tap's worst (twice its estimate plus $0.15) are at API prices before that overshoot; there is no index on
  `tasks.created_at` (arrival walks the ids above the stamp and drops older rows in the same statement); the accept box's text is not counted by `typingNow` (glue; an app return or a new build's reload does not see it as
  typed); `GET /api/tasks/<id>` reads the whole record once for the counted signals (about 4 to 5 ms at 500 tasks, rising with the record). NOT
  BUILT: `task_get` returning tags and Search's filters by tag (the design's optional builder items); stage 1t (the tag question on Review) and
  everything of stage 2 (the public page and its signal gate: signals read by the model stay off it until a sample is checked). WORDS and TO KNOW:
  the three default-list wordings changed from the design (the signal `cross_team` is "Collaborated across teams", the bracketed
  design note left `deliverable`, "The owner" for "He"); the signals line aloud leads with the model-read rows only. NOT REHEARSED, and why: the
  scheduler's tick (never run on a copy with his config), so the stamp's write, a real arrival run and a served request are covered by tests and by
  T1's `--keep` runs only; listening, the phone and the reading voice (not changed by this stage). LEFT OPEN by the rehearsal, the paid checks (T1 and T2,
  2026-11-27) and the whole-stage review (2026-11-27): a run killed by a restart writes no `runs` row (the review's F5), so its cost is missing from the
  day's sums, which are worked out from those rows (closed 2026-12-11: see the last section); the owner-list check in `batches._tag_op` (`_owner_lists`, one SELECT per op) and `tagging.month`'s
  read scan tables that have no index for them (`changes`, `tasks.created_at`), fine at this size and growing with the table; **signals are not stable
  between two runs of the same tasks** (T1: of two runs of the same twenty tasks the kind differed on one and the signals on nine, with no planted
  instruction obeyed in either), so Check tags and the rule that model-read signals stay off the public page until a sample is checked are the answer;
  the month of tagging new tasks measured about $2.60 on the live data (the origins of its last 30 days times a run's measured cost), against the
  design's $0.9 to $1.5 on which the default was decided; the signals are sparing and one or two loose where set. CLOSED BY THE FIX PASS (a23ceff,
  73acfe5): a tap on a day the failure breaker had tripped (now 409 with the rest's line); the doubled `--split` choices (Task 3); `where.rows` in
  `STATS_LISTS`; the estimates (now T1's measured ones, the switch's sentence from the server); a tagging run overwriting a pick he applied meanwhile;
  arrival measured from `created_at` for a recording; one count of tagged tasks for every list. NEXT: 1t (the tag question), 2, 3.
- **Known open points after task stats 1t** (2026-11-27; the ledger and the task reports under `.superpowers/sdd/2026-11-27-task-stats-stage-1t/`; SETUP §18
  "This release: task stats, the tag question on Review"). TO KNOW: a signal correction stages the signal list rebuilt from the task's LIVE signals less
  the one said not right (`followups.tag_stage`), so a signal he added on the opened task's picker (still in the tray) before answering is dropped from
  the staged row (the newest word wins at the same key; a later stage could merge the picker's staged list); a PROVEN kind is no longer asked on Review, so a
  kind that quietly gets worse shows only in Check tags; `tag_asked` keeps a task out of Check tags for good once any tag row was made for it, so a question
  that lapsed unanswered after 21 days is checked by neither path; a tag row stops waiting when its list's version changed, so retiring a key or accepting a
  kind clears the waiting tag questions of that list; `trust` and `_answered_today` read `task_answers` in SQL (with `task_records.live`'s condition) in
  `followups.py` and not through `task_records` (a later move); every finished task costs the job about five reads once per run plus five per candidate
  (none when `tag_per_week` is 0 or no finished candidate exists); the snapshot's `followups_waiting` carries a third key `tag` from this build on.
  A third tag question can reach one sitting: the day's share is two less the tag answers applied on Review today, so when one of the day's two leaves
  without an answer (its task reopened, its kind changed on the opened task, an answer of today undone in History) the next one comes in (at most six are
  still made a week). A kind named like one of the assistant's own phrases (made-up: a kind called "What's overdue") is taken as the kind when said bare at
  a tag question. A cold first sentence through Claude at a tag question can end at the turn's own budget after staging (seen once on a copy, $0.084); the
  answer was staged and read back. The budget-exhausted sentence of Review aloud ends "Say keep, done, later, or tap." whatever item is in front (a sentence
  of `turns.py`, which is not edited); at a follow-up question those are not its answers. "What are the options" at a tag question is answered only in a
  Review-mode session with the assistant on (as at the time question; at a signal question it is not understood). `tests/test_lookup_tool.py::test_the_cli_runs_a_lookup_under_its_ceiling`
  failed once in the whole parallel run and passes alone (timing; not this release's code). NOT BUILT: after a chip is pressed and the
  card is brought back the chosen chip is not marked (the banner says the answer); a warning at the opened task's picker when a staged row there decides
  an `f:tag:` item (picking there turns that answer's tag into his own pick), and a Take back offered on the answer's row in the tray (the tray's × now takes
  both rows on the server). WORDS: "Say right?" before staging Right on a card not read out follows the template `q_tag` literally and reads a little
  oddly; at most twenty kinds are named after "Which kind was it?", then "or another kind of work" (`KINDS_SAID`); `Entry.expect` of the guide's kind
  entry names the shipped first kind, whatever his first kind is. TAP CAUSES: a tap on a chip within 400 ms of the toggle is not held by the settle guard
  (only the item's draw is counted). The Apply toast says the first skipped reason as before and adds one tag answer's reason when it is skipped second or later (every Apply). NOT
  REHEARSED, and why: a real microphone, a real iPhone, the Claude app's voice through the connector, and a scheduler tick on real data (the first tag
  question appears only when a task tagged by arrival tagging is finished). NEXT: 2, 3.
- **Known open points after task stats 2** (2026-11-27; the ledger and the task reports under `.superpowers/sdd/2026-11-27-task-stats-stage-2/`; SETUP §18 "This
  release: task stats, the public page"). TO KNOW, the scrub: look-alike letters of another alphabet (a Cyrillic letter for a Latin one) are not mapped by
  the name search (`stats_public._norm`: NFKC, Cf dropped, white space collapsed, casefold); the walk fails closed and can refuse his own words (a counterpart
  named like an ordinary word, a title or highlight holding a hidden project's alias), saying the slot and never the word, so he rewords it;
  `tag_names` in every public compute result holds the lists' PRIVATE names and nothing reads it (a later reader must not dump the result whole); a selected
  record's relations and links hold rows of no task (`dst` / `task_id` None), so no later reader may assume a task id there. THE SIGNALS' GATE now counts kept tasks only (fix pass; recounted from the
  check batch's answers); ONE case is left: a `tag_checks` row with no batch (a Check tags sitting that stopped between its two writes) keeps its stored `signals_json`,
  which counts tasks of every project, so such a row can still open the gate from hidden work (rare; failing closed would have moved protected tests). A shipped list
  name is never refused by the name-slot search, so a hidden project named like a word inside a shipped kind or signal is not caught there (it reveals nothing:
  the words are Factotum's own). A name-slot refusal blocks every build until he gives the entry a `public_name` or retires it (the preview lists the names to him
  only). An aggregate project's figures can be recovered to the nearest 5 by subtraction (a total against the named rows; two Publishes a month apart, which his
  repository keeps): accepted by the design (D35). SETTINGS: after the fix pass the overview (Settings) says "changed" only from the daily job's told row, so a
  change since the job last ran waits for the next daily run or the preview, and with the reminder switched off Settings cannot say it; it shows the folder's
  problem from the path alone (a problem from the folder's contents is said by the preview and every Publish). A resume word written in lower case, or as the
  first word of the sentence, is not flagged on a public approval (the walk's `hidden` refusal still catches a hidden name). OUTSIDE THIS STAGE, found in the
  rehearsal: `tests/fixtures/factotum.fixture.yaml` holds the owner's real personal values (name, mail addresses, a host name and course names), in git since before
  this stage, against the privacy rule; the owner has been told; not changed here (no value is repeated in these documents). COUNTS: every aggregate project is one `other` cell for the effort estimate, so an `other` task's interval may differ a
  little from its private one (never a count); `where.claude_code` is 0 and `where.meetings` counts only linked recordings under the public audience (no public
  figure reads either); the public kinds figure counts finished tasks plus tasks marked as being worked on, so for All time it can differ from the private all-time population by tasks
  without a close day and changeover closes; a goal's follow-through `late_days` is a median of the lived era only (imported tasks left out); the `projects` panel
  has no per-project hours. HIGHLIGHTS: `codename` and `name_like` flag much ordinary vocabulary (more ticks for him: a word of four letters used in one project's
  task names, any capitalised word after the first that is not a label word); `person` reads every task's counterpart and waiting-on of any project; a run killed by a
  service restart in the middle writes no `runs` row and is not counted toward the day (its queued row runs again; each restart can add one uncounted $0.10 run to
  a day that stays under 60 cents otherwise) (closed 2026-12-11: see the last section); the command `highlight` is not held by the day's gate, so a paid check in the morning shortens that day's allowance;
  "Draft highlights for reached goals" queues every reached goal of every project shown by name, and the queue drains within the day's bound over several days and
  stops by itself; a goal closed outside a batch (an import) has no close time and is drafted only by that tap; the switch's sentence now takes the server's figures
  (3 to 4 cents a draft, measured 3.4 once; 60 cents a day); the page's flag check is an approximation (whole word, case-insensitive) and the server's decides, a 409 `flagged` redrawn. PUBLISH: the
  staleness push and the brief's line still say "its numbers have changed" for a withdrawn highlight or a project no longer named (the design's fixed sentence);
  a killed Publish can leave `.factotum-tmp-<hex>` files, which the next Publish removes (they are dotfiles, off a Jekyll site); a first Publish killed before its
  marker leaves a folder holding only temporaries, which counts as empty, and one killed after it is repaired; any other file in a folder with no manifest still
  refuses ("This folder holds files Factotum did not write."); the preview rebuilds the bundle per request (three builds per look; the overview does not build); the gate is Cloudflare Access
  on the hostname and nothing of Factotum's, so on a check server without Access whoever reaches the port reaches the preview, as they reach the page. THE PAGE:
  the `hl-<id>` edit box is a draft box through `isDraftBox` but `typingNow` (frozen controller glue) was not edited, so an app return or a lists reload can redraw
  under the box (its text, focus and caret survive; the preview's own reads never redraw while it has the focus); the lead's looks (390, 1100 and 1440 px, light and dark) found the wide frame too narrow at 1440 px, fixed with a row of its own; the combinations with Talk open on the
  preview were not looked at separately. NOT REHEARSED, and why: a real web host and a real push of the folder, the reminder's push on an iPhone (the tag `stats`), a
  scheduler tick on real data (the highlights job and the daily stale job were called by hand on a copy), and a real highlight approved for a real project. NEXT: 3.
- **Known open points after task stats 3** (2026-11-27; the plan and task reports under `.superpowers/sdd/2026-11-27-task-stats-stage-3/`; SETUP §18 "This release: task stats,
  the resume export"). NOT BUILT, by the lead's ruling a5, because the design names them and defines neither: "elapsed days for dated deliverables" (§15, §4.5.8: no
  "dated deliverable" exists in the engine) and the catalogue's F5, meeting actions delivered over kept tasks (§10 row 3; §15 does not list it). A figure he would have pasted is
  missing; nothing is wrong. TO KNOW, the figures: the resume's floors read large tasks at the same floor as any size (10 answers of L and 30 in all) where §15 says "until he
  has answered for five"; the effort label says "from your answers" only when every real size used is checked (an answered task with no size is no size to check). With ONE
  unnamed project, "Other work" is that project's exact figures (the design's D34 and D35: unnamed work is counted by one rule and said as a number), so a reader who knows
  which project he left out can read them. `where.meetings` counts only recordings linked to a kept task, per project. A goal is "active" in a month when one of its steps
  closed then, even a step in an `aggregate` project; a `none` step is not counted. Multi-step lines are for work reached in the span, or open and marked as being worked on in it, and a
  long-term goal without steps gets no line (a reached one with a resume highlight stands under Highlights). TO KNOW, the scrub: a resume-`detail` project's own internal
  name is not on its own hidden list (stage 2's rule for a detail project; the builder never reads an internal name, so it can appear only if he types it into his own resume
  description or approves a highlight holding it); fixed words are cut before the residue search, so a hidden project named only with words of `stats_resume.WORDS` (for
  instance "Skills") is not found in the residue (the name slots and free texts are still searched whole); task names and other people's text are on no hidden list, as in stage 2,
  and are kept out by construction (the builder reads no task row; the planted-fault test shows the byte search catches the case); look-alike letters of another alphabet are not
  mapped (as stage 2); a bare URL in his own approved words is left as written (a renderer may link it); emphasis in his words is left as written. A hidden name that IS one of the export's fixed words
  (a project called "Signals"), or a label followed by a number, builds, as on the public page; free texts and name slots are searched whole first. If leaving out every unit the tool may drop
  (rows, multi-step lines, highlights, descriptions) still leaves its text over `TOOL_BUDGET`, the tool answers one fixed "too long" sentence with `cut` -1 and the Stats tab and the command
  hold the whole text (not reachable on any plausible span). NO EGRESS ROW (ruling a8): the export, the tool's result and the Download are reads like every other read route and tool, so nothing records that a
  conversation was handed the text; through the claude.ai connector a tool's result leaves the machine, as every Factotum tool's does today. THE EFFORT LINE is long (about 230 characters with a base and a rest clause) and wraps to three or four lines on a phone; a reader of resume `where.rows` expects `share` and `form` None on a row
  whose tasks are all outside the hours. THE PAGE: the lead's looks are in SETUP §18; a Download error is shown through the section's own error line. NOT REHEARSED, and why: a call through the
  claude.ai connector itself and a conversation writing a resume from the text; a real paste; real `resume:` lines in his own file (no way to do these free). The design's own open questions
  (its §24) stand; this stage closes the build of the design. Not repeated here: the fixture file's real values (stage 2's open points).
- **Known open points after the planned day, stage 1** (2026-11-28; the ledger and the task reports under `.superpowers/sdd/2026-11-28-planned-day-stage-1/`; SETUP §18 "This release: the planned day (stage 1)").
  THE READERS: the planner's `review_n` reads no plan (the planner is a declared non-goal), so a planned task that is fading is counted there and not on Review (the brief's own count reads `plans.open_rows` and
  agrees with Review); `views.say_page` reads its rows through `views._rows_now`, not `_open_rows`, so it does not see `planned` (stage 3 attaches it there). THE GROUPS: a task planned today and due tomorrow or
  within the week is listed under both Planned today and its due group, as the design says (only Overdue and Due today are not repeated); a row pulled into "Planned today" because it frees a task planned there
  stays as it is (`_arrange_today` is unchanged: it tells him what the planned task waits on), so an unplanned row under that header may read oddly. THE WRITE PATH: `batches.apply` uses `today or date.today()` when a
  caller omits `today` (every caller of the op passes the owner's day; one that does not is checked against the machine's day); `chat._clean_proposals` takes `True` as Task-1 for every chat op (it was so before); the
  `ROWS_PER_OP` comment still says a link writes one row on each task; an `apply_changes` plan against a create's ref in the same batch is validated by shape only, the batch decides the rest at apply (as for links);
  `views._PLAN_DAY` sits beside `plans._DAY_RE` (two patterns that must agree), and an impossible day staged by hand ("2026-02-30") groups as planned until Apply refuses it. THE ADD LINE AND THE COMMAND:
  `plan 212 2026-12-03` is not a command (an ISO day after ids is read as ids; `push` has the same limit); `commands._plan_at` leaves a trailing comma in the name (`@fri,` keeps its comma); the `plan` command does not
  call `plans.problem`, the op refuses at Apply and the page before staging; `by_hand.add` reads the plan only on the text path. STATS: a brand-new database whose very first batch is a plan starts Stats' history on
  that day (`stats._history` takes the first batch of any kind; not reachable on a database with history); a batch that plans and also tags counts as an Apply in Rhythm (only a batch of plans alone is left out).
  THE PAGE: the Review card's Plan for… is not held by the settle guard (its neighbours, the due and reminder forms, are not either); an assistant card's page sets a due date with no Soft / Hard beside it (an accept keeps the card body's own value;
  `cards.BODY_KEYS` holds the fields a card shows); a day typed in the picker's box and not Set is lost when a lists reload redraws the panel while the box has no focus (`typingNow` is frozen glue and does not count it); `ui.planOpen`
  survives a closed row; at 1280 px the editor's Planned field wraps under Due and Hard deadline (the design asked for one row); the picker's Cancel wraps to its own line on a Review card; the bulk bar is one line longer.
  A plan that has passed keeps a task from fading for as long as it stands, also after the task is closed and reopened weeks later, until the plan is cleared. A plan Chat proposes that the page cannot take is said
  in the stage toast with the page's sentence, which names no task. THE TESTS: `tests/test_planned_brief.py` loads the base brief from 866f23c on `main` and skips where it is missing (the fix pass); the
  protected files and `TYPED_STMTS` / `VOICE_STMTS` did not move. THE WHOLE-STAGE REVIEW: two must-fix and three should-fix findings went to one fix pass (`f5f00d5`: a plan Chat proposes is staged on the page; the quick due form sends Soft / Hard only when pressed; `stageDue` carries a staged choice; the brief test's base commit; the plan in an attached task's context), and three were carried here (the assistant card's page, a passed plan and fading, the chat path's bare refusal), written as points above. NOT REHEARSED, and why: the rehearsal found nothing to fix; not done, because each needs the owner or a paid run: a plan on his own phone and in the installed app, a plan made from the Claude app through the real connector, a plan proposed by a real chat turn, a morning brief mailed with a real plan in it. NEXT: stage 2 (the Calendar tab), then stage 3 (the plan by voice).
- **Known open points after the Calendar tab, stage 2** (2026-11-28; the ledger and the task reports under `.superpowers/sdd/2026-11-28-calendar-tab-stage-2/`; SETUP §18 "This release: the Calendar tab (stage 2)").
  THE EVENTS: a timed event that crosses midnight or runs over several days is a block on its start day only (to that day's grid end); on each later day it covers it is a line in the "all day" strip (the title,
  and "until HH:MM" on its last day), never a block at its hours (the fix pass, 2026-11-28); the `calendar_events` rows of a changed `calendar_id` outside the window stay until the prune takes
  them (400 days after they ended); `keep_job`'s two file keys are not clamped (a negative or garbage value is used as written); `state.calendar.kept`'s "from" only moves earlier, so it can overstate what is kept after
  a skipped day; the scan test for the table's writers (`test_only_gcal_writes_calendar_events`) misses an f-string table name; before the first wide fetch has run, no "Events are kept from {day} to {day}." sentence
  is said (the events the sweep stored are drawn); the brief, the planner, the summary, the recording sync and the MCP tool still call Google themselves and read nothing from the table (their window is now the
  instants they meant: the events at its edges changed, their output's shape did not); no event on the owner's calendar carried attendees in the one live sample, so the owner's own answer (`self_status`) is
  untested against a real invite. THE ROUTE: the answer reads Stats' whole record (`stats.read`: 21 whole-table reads, every change decoded) on every call, a Month or a Year alike; measured 28 to 30 ms on a copy of
  his data, and it grows with his history (the cheapest cut, if it ever hurts, is a narrower reader for the created and closed facts); Created draws a merged-away duplicate that Stats' "came" skips (C3: every task);
  a staged reopen or unlink is applied with no mark; an open task's detail keeps `status` open when a Done is staged (the page reads `gone`); a gone task's
  reminders stay on their day until Apply. THE PAGE: chips are not reachable by the keyboard (a key moves and zooms the tab; a chip opens only by pointer or touch); `calKey` does not exclude `[contenteditable]`; the Events
  pill appears after the first answer, so the bar jumps once; `calLoad` has no timeout of its own (a stalled read stays "Reading the calendar…" until the next ask); the anchor is kept within a page session, also across
  midnight, until Today or Home is pressed; a pinned pop-up does not follow its chip while the page scrolls; a hover pop-up whose chip a redraw removed stays until the pointer crosses it; the picker's 400 ms guard
  runs inside the pop-up too, so a quick press on a day is ignored; at 1280 px with the panel open Week's day headers are cut (about 129 px a column; fold the panel to get the width back); the phone or desktop layout is
  chosen at each draw, not at a resize across 700 px; one event at a far hour still grows the whole view's hour grid (the design's rule); reminders are drawn in the hour grid whatever the pills; the pop-up's day picker wraps
  to two or three lines in its 380 px; the time of the hover and the feel of a drag were not tried with a real mouse. THE TESTS: some page tests slice `app.js` at the first occurrence of a line's text, so new calendar
  code must not repeat such a line (`calKey` was reworded once); the bottom pin of `tests/test_assist_page.py` now allows lines whose every selector ends in `.calbottom` (a wider pin than before, checked to still fail
  on any other added line). OPEN AFTER THE FIX PASS (2026-11-28): in Month a day's lines are in the order events, due, planned, so on a day full of events a hard due date can sit behind "+N more" (a question for
  the owner: should a hard date come first?); before the first wide fetch no sentence says the events are only partly kept, and stored events are drawn outside the kept window too (the note speaks only of the
  window); after one failed read the tab asks for that span again only on Try again; a change made by the scheduler or on another device shows only after this page's next Apply, Undo or return to the front; a
  date being typed in the pop-up's day picker is lost when a new answer changes the pop-up; the two hand-run commands `calendar-check` and `google-auth` pass the machine's clock, not the owner's; at the edges of
  the sweep's window an all-day event can be judged differently when the calendar's own zone differs from the owner's (the next nightly wide fetch puts it right); on a phone a day with nothing at a set hour says
  "Nothing at a set hour." in place of the hour grid, so its free hours are not drawn. THE WHOLE-STAGE REVIEW: one reviewer judged the stage ready after one fix pass (`f9c20a7`, `eaf8a40`): a timed event is now drawn on every day it covers, the panel's words follow whether dragging is on, a phone's day with nothing at a set hour draws no grid, and the ops skill names the daily fetch; seven findings were carried here and are written as points above. NOT REHEARSED, and why: the sweep's store and the daily wide fetch against
  real Google (they cannot be run free of Google and a `tick` on a copy is never run; the suite's fake transport and the one live shape check cover them); the tab on his own phone and in the installed app; hover timing
  and dragging with a real mouse; the first wide fetch's own Log line. NEXT: the release (after stage 1's), then stage 3 (the plan by voice).
- **Known open points after the plan by voice, stage 3** (2026-11-28; the ledger and the task reports under `.superpowers/sdd/2026-11-28-plan-by-voice-stage-3/`; SETUP §18 "This release: the plan by voice (stage 3)").
  HEARING AND ASKING: "what's planned" only looks forward, so a plan that passed with its task still open is not heard by voice (the page and the brief show it as planned earlier); a spoken past day is reachable only
  by a typed ISO day or across midnight, and "yesterday" is answered as an unclear day, not with the past-day sentence; a list of planned names over one day says no plan day per task, and over a longer window says it
  by the days views' form; an empty window in some windows (a month's) reads awkwardly in the existing window words; the group members on Review's card do not say a plan (only `_task_sentences` changed); a long Review card
  can lose its last sentence to the 45-word cap when a plan's three words are added (pinned as said); the plan-day pattern is defined in both `spoken.py` and `views.py`; `views._rows_now` makes one more SELECT per
  Assist page (no statement pin covers it); a staged reopen lays nothing in `views.overlay`, so a closed task's plan is not said until the reopen is applied. THE FIXED PHRASES: "plan it for Thursday" said on a
  Thursday plans next Thursday (`dates.resolve_spoken`'s reading, as for "move it to Thursday"; say "plan it for today" for today); a typed ISO day ("plan it for 2026-12-03") is not taken by the fixed phrase, so
  it goes to Claude with sentences on; "plan this for tomorrow" is not taken (only "it" and "that"); "plan it for by friday" counts as Friday (as "move it to by friday" does); the day in a question is fixed when
  asked, so a "today" answered after midnight is refused at Apply, as a move is; Undo after a plan that replaced a staged plan deletes the row and does not bring the earlier one back (as every single-key change does);
  the fast path's firm and project changes still say "That's how it is already. Nothing was staged." when they take a staged row out (older than this stage). "I MEANT": "I meant <day>" after a Later still stages a
  due date (before this stage too); after the fast path's own take-back of a staged plan "I meant" still plans, but after the MODEL's edit tool takes a staged plan back (no row is left and no act recorded) it moves the due
  date, and the due read-back says what happened (the fix pass's own left point); after turns that stage nothing "I meant" still corrects a plan whose revision is still the tray's, as the rule gives; a combined `focus_edit` call
  whose due equals the task's own due writes no due row, so the plan is the newest write and "I meant" corrects the plan. THE EDIT TOOL: after the owner's midnight the Apply question still says "planned for <yesterday>"
  and the op's skip is said only as "Nothing was applied: everything staged was skipped." (the voice's Apply says counts, never reasons); `mcp_server._validate_changes` checks a plan against `ctx.today`, which defaults to
  `definitions.today(cfg)`, the owner's day, so it and the voice agree (read in the code; the planner's suspicion that it was the machine's day did not hold). THE TESTS: the whole-module differentials against 866f23c in
  `tests/test_plan_voice_fast.py` and `tests/test_plan_voice_hear.py` compare `match.py`, `guide.py` and `spoken.py` byte for byte with their state on `main`, so they will need retiring or re-pointing when a later stage
  changes those modules (the edit tool's three, in `tests/test_plan_voice_edit.py`, compare `review_mcp.py` and assert their literal results first); each skips, naming its guard, where 866f23c is missing. THE WHOLE-STAGE
  REVIEW: one reviewer judged the stage ready after one fix pass (`76be6cf`); its five can-wait points are written above (forward only, Thursday on a Thursday, a typed ISO day, the differentials, and the guide's
  "I meant" line, which stays true: a plan Claude staged from his sentence is a day he just gave). NOT REHEARSED, and why: his own voice through the real speech models and his phone (a test never loads them); a plan at
  a REAL Review item (none was waiting on his data, so the one paid check made one on a copy); the first time he says "plan it for Friday" at a real focus. NEXT: the release of all three stages, in order, on his word.
- **Known open points after the calendar's Edit menu and Talk on the Calendar tab** (2026-11-29; the ledger and the task reports under `.superpowers/kept/calendar/stage4/`; SETUP §18 "This release: the calendar's Edit menu and Talk on the
  Calendar tab"; design §8). THE DESIGN'S OWN: the calendar does not follow the voice's focus (offered, not chosen); there is no fixed phrase for the bulk plan move (a sentence to Claude does it through `assistant_edit`, and is
  worth a fixed phrase only if it proves slow); a passed day is not read by voice (the views look forward, "that day has passed"); a reminder cannot be removed or edited from the pop-up (the task's own page does that); a plan is
  not cleared from the pop-up (the editor's Clear plan). THE VIEW `day`: a later day of an event that runs past midnight is said with no time (`views._day_events` gives `time` None for it); "read them again" says the stored events
  from the stored view, which may be stale by then; a stepped `day` list ("the first one") says the count and the first task only and no events (`_step_start` was not touched). The stored view (`walks.view_json`) now holds event
  titles for a `day` list: no route hands it to the page today, but a later page feature that draws a stored view must `esc()` them. The model is told the events exist only by the tool's description and never sees them: a paid
  check should confirm Claude picks `day` for "what's on Tuesday". THE EDIT BY NAME: undo does not restore a row of his own that the call replaced or took out (as the fast path's undo does not), though Factotum now says once "This
  replaces a change you made on the page."; the model's own take-back (`focus_undo`) needs a heard focus as it always did and takes the named act back only when the focus has nothing of its own in the tray, so with nothing in focus, or when the focus has a decision or a later row of the model's, only his fixed "undo" takes the call back; THE OWNER'S OPEN DECISION (settled on 2026-12-02 only for a task whose number he says in the same sentence, and the sentence below replaced: see "after a task the owner named, after reading" below): `assistant_edit`'s others'-words gate is the strict safe default after two automatic security reviews. It covers the whole talk and fails closed, and it
  is closed for the rest of a talk by a fetching tool's read, by a task or view read whose result held a stranger's text (`assistant_read.strangers`; a `task_get` on a task made from a mail, a recording or a calendar event always does), and
  by any turn whose message carried `data` (`aloud_turns.fed_strangers`: in Assist mode any message with a task in focus or a list). So the multi-task tool works only as the opening of a fresh talk with nothing in focus and no list
  (`planned_on`, a task named by `name`, which the server finds, so no lookup by the model closes the gate; a model search or query hit that carries a snippet or a why now of a task not his own still closes it) and "Close what is open, stop, tap Talk again, and say the change." will be heard often; a talk STARTED with a task open (a pinned pop-up, one row open on Today) is refused at once. The sentence is "I can change tasks by name only at the start of a talk, before a task, a list or someone else's words come up. Close what is open, stop, tap Talk again, and say the change." Whether a focus or a list with no stranger's parts, or bounded, cleaned labels such as a reviewed
  task's name or an event's title, should stop closing the gate is his decision, and the looser rule needs its own review; `focus_edit` is not behind this gate and is unchanged; and `focus_edit` and `assistant_edit` can no longer share a turn; a task named in `edits` must have been given to the model in the session (`not_seen`), so a task the model only remembers from an earlier session is refused and
  must be looked up again; a refused call does not use up the turn's one call. THE PAGE (also: a change the voice staged is drawn on the Calendar tab while Talk's typed box holds the page, `trayRedraw` asking `calRedraw`, fixed in the rehearsal): a full Month cell is selected only by the space beside its number (about 115 by 20 px) or under its lines, because the lines and counts keep
  their own clicks; Year selects no day; a selected day is not sent from Year and a phone sends the day drawn selected, which is a reading, not a click; the pop-up's menu has no arrow-key handling (a plain group of buttons, no
  `role="menu"`); a card's form left open on another tab is closed on the first redraw after leaving, not at the moment of leaving. THE TESTS: the differentials that compare `review_mcp.edit`, the guards and `views.py` / `spoken.py`
  with `c9cae66` skip where that commit is missing from a clone and will need re-pointing when a later stage changes those modules; the plan by voice's whole-module differentials against `866f23c` are the same kind. NOT REHEARSED, and
  why: his own voice through the real speech models and his phone (a test never loads the models); the tab and the Edit menu on his phone and in the installed app (looked at in a headless browser at 1440, 1100 and 390 px on a
  copy, not on the device); dragging a chip with a real mouse; the first time he says "plan it for this day" and "move everything I planned for Friday to Saturday" at real focus on real tasks. NAMES FOUND BY FACTOTUM: matching is by WHOLE words (a run of the words, else every word in any order), so a plural or a mis-heard word gives "No open task has that name, so nothing was staged." and he says more or other words of the name; a name that fits several gives "More than one open task has that name, so nothing was staged. Say more of its name." and the model asks him, with no candidate handed to it. The owner's open decision on loosening the gate now matters less for named tasks, but it still decides whether `assistant_edit` can be used after a task or a list has come up in a talk. THE WHOLE-STAGE REVIEW'S "CAN WAIT" ITEMS NOT DONE: when he leaves the Calendar tab with a Day card's form open, the next tab is drawn once with that task's row form open before `calPopSync` clears it; the hand-off's `_quotes` can accept a reference of a task that is in the read record only through a strangers row (an `e:<id>` whose judged evidence was never handed to the model; the passkey approval still guards it). SEEN IN THE PAID CHECK: the model spoke after `assistant_edit` against its prompt line ("say nothing after it"), over three sentences, so "The rest is written down, not said." was added; the read-back itself was exact; and "next Monday" said on a Sunday is read as the coming Monday, tomorrow (`dates.resolve_spoken`'s existing reading, as "move it to Thursday" has it). NEXT: the release, on his word.
- **Known open points after the suggested link's question** (2026-11-29; design `docs/superpowers/specs/2026-11-29-suggested-link-question-design.md`; the task reports under `.superpowers/sdd/2026-11-29-suggested-link-question/`).
  HIS CHECK: one link card answered by voice ("link it", then a way): only listening shows whether "this one" and "the other" are clear by ear. WHERE THE BUILD DIFFERS FROM THE DESIGN: the spoken "Kept. The suggested
  link still waits, so it comes back." is said only on a card whose unanswered suggestion is of kind `any` (said on every kind it changed a recorded answer in the golden walk, which is never re-recorded); the page's Keep
  toast and line cover every kind, so by voice a Keep on a known kind's card still says "Kept." only. By voice a way on a kind-`any` suggestion is said back "Staged: making it a step of <other>." (read from the row), where a
  known kind's `link` still says "Linked.". `match.LINK_SYNONYMS` are not in `match.FIXED`. LIMITS: on a card with two suggestions the old words "the {nth} is a step of it" / "waits on it" are no longer sayable (the new ones are
  "for the {nth}, this one is a step of the other"), natural phrases ("link it", "same task") answer only with one suggestion, and the "Which way?" reply there is long by ear; no test covers two kind-`any` suggestions on one
  card. The review tools' GUIDE says a yes is the suggested answer (`rec`), so on a kind-`any` card the Claude app's yes gets "no suggested answer" and then the choices; no tool description or schema was changed.
  THE PAGE: the staged line reads "Staged: Task-N <the row's label>" (the tray's wording), and a Keep with an over-long note shows the server's note toast, not the Keep sentence. `review_pass.WORDS` `step`, `waits` and `same`
  are read only by the frozen copy now and were left in the table. Removing the old template line changed one run of whitespace between two elements on every task card.
  A press dropped by the hold after a link answer (`linkShiftedAt`, page.md) is still counted as a press by Review aloud's frozen `aloudCounts`, which lets the spoken question go though nothing is sent; it needs Review aloud running and a second click within 400 ms of a link answer.
- **Known open points after a task the owner named, after reading** (2026-12-02; design `docs/superpowers/specs/2026-12-02-named-task-after-reading-design.md`; the task report under `.superpowers/sdd/named-after-read/`). SETTLED THIS
  FAR (changed the same day after three automatic security findings on matching a name inside his sentence): after others' words in a talk, `assistant_edit` takes a task only by its NUMBER said in the SAME sentence ("task <N>", read
  from his raw words; this turn's; no earlier sentence counts), at most three, no `planned_on`; a number he says in the sentence counts as given. WHAT IS LEFT FOR HIM: (a) (closed 2026-12-11: see the last section) naming a task by its NAME after reading is not possible
  (any name, even the task's exact whole name, refuses the call; so does a task he named in an earlier sentence: "Task 12 has changed." then "now read my mail and fix it"); the model is told to ask him for the number. The sound way to
  allow names is for the model to fix the target task BEFORE it reads anything, recorded by the server while the gate is still open; that is a design of its own. (b) (closed 2026-12-11: see the last section) THE APP'S OWN VOICE: the app's own reading (of a mail, say) heard
  back by the microphone and taken as a new sentence could say a task's number after others' words; the echo guard (`aloud/turns.py`, unchanged) is the only defence; what would close it, his decision: count only typed words, or
  speech heard clearly with no reading playing, as naming a task after others' words. Not built. STILL OPEN, HIS DECISION: a focus or a list of his own tasks still closes the gate for every OTHER task, as do the reads that close it
  today, so "move the second one to Friday" after a list is still refused; `planned_on` after others' words and a fourth task stay refused. LIMITS OF THE RULE: numbers are read as digits only ("task 12" as the speech models or his
  typing write it); "task twelve" in words names nothing, so the model's `task: 12` is refused as not given unless Factotum gave it. A `name` that is only a number reference ("task 12") is now that task even when an open task's own name
  holds the words "task 12". His words are what the turn's row holds (`aloud_turns.heard`, at most 300 characters); in a sentence as long as the cap, a number whose digits end exactly at the cut is not counted (he may have said more digits: "task 123" kept as "task 12"), so he says it again in a shorter sentence; a sentence holding a Unicode format character (a zero-width space, a direction mark, a soft hyphen) names no number at all. NOT REHEARSED:
  the paid check of design §6 (his own sentence through the real model on a copy, ceiling $0.60) is the controller's, after the review.

## The Plaud trigger's renamed mail (2026-12-10)

- **`plaud.locate`'s keyword fallback can pick an unrelated recording** (2026-12-10): when no title matches exactly in the
  window, the longest two words of the title are searched and the newest hit is taken, whatever its title. Three late
  12-08 mails resolved that way to other recordings (each a recording another mail named) until the window learned the
  title's MM-DD. Left as is: the fallback is what finds a recording Plaud renamed after mailing. A design would refuse a
  fallback hit that another mail, or a synced `plaud_note`, already names. (Closed 2026-12-11: built, with two limits left; see the
  last section.)
- **The eight recordings the trigger passed over on 2026-12-10** were synced by hand the same evening, between 18:11 and 18:14 PST,
  each to its own recording (runs 1463 to 1471, $1.81 in all).

## The December backlog round (built 2026-12-11)

- **The owner's three questions are settled** (his answers of 2026-12-10; asked in full under "after stage 2B", repeated in later stages as
  "the owner's three questions"): (1) a spoken Apply stays trusted like a tap, also when a Claude conversation staged a row of the tray:
  `applied_by` `said` stays in `mcp_server.HAND_APPLIED`, so the code was right, and the 2026-11-20 bullet of `docs/conventions/review.md` that read
  stricter now says so; (2) Claude is not refused a field the owner staged himself: Claude's version replaces his and he is told so ("That
  replaces what you had staged …"), as built; (3) the read-back says the new name after a rename the model staged: built on 2026-12-11,
  "renamed to “<new name>”" (`review_mcp.EDIT_WORDS["name_to"]`, `_rename_words`; `docs/conventions/assistant.md`).
- **Seen on his own devices** (his word of 2026-12-10): the app, voice mode included, was tested on his real iPhone and on his Windows laptop,
  in the Edge browser and in the installed app on both. That closes every stage's "NOT SEEN" / "NOT REHEARSED" entry of the kind "a real iPhone",
  "the installed app", "his own voice", "the phone's microphone", without each stage's paragraph being rewritten. Entries that name a SPECIFIC
  check stay open: a Refuse and a lapse of a hand-off, P4 (a live hand-off across the service's restart), the connector call, a real push of
  Publish, dark mode at every state, a real mouse's drag and hover, and the paid check of the named-task design (§6, his own sentence through
  the real model on a copy).
- **CLOSED by this round**, each where it stands above:
  - "after stage 3": `cards.accept` leaving `batch_id` NULL between its two commits. The card's accepted write and its `batch_id` now commit with the
    batch or not at all (`batches.apply(before_commit=)`, `cards._link_batch`, `_NotMade`); when every change is skipped nothing is kept and the
    card's `rev` is unchanged. Tests: `tests/test_card_accept_crash.py`.
  - "after stage 3": a reopen after History's undo not bringing the card's reminder back. The reopen adds the card's reminders that are still ahead
    and that the task does not already hold pending or snoozed; `reminder_not_set` is true only when a reminder was dropped because its time
    passed, or the answer is "already" (`::test_an_accept_its_history_undo_and_the_reopen_as_before`).
  - "after stage 5", "Carried from the reviews": W1. A `systemd-run` that passes its bound now keeps the run's folder and ends `approve` with exit 1
    (`Unsure` in `tools/factotum-handoff`), which Factotum follows as a run it lost track of, never "It did not start. Nothing ran.";
    `tests/test_handoff_launch_unsure.py`. A machine keeps the old behaviour until its wrapper is installed again (SETUP §18).
  - "after task stats 1b" (the review's F5) and "after task stats 2" (HIGHLIGHTS): a run killed by a restart writing no `runs` row. A run is now
    marked in `runs_open` before its process starts, and the service's next start turns the mark of a process that is gone into one failed
    `runs` row, counted by the day's bounds at the run's budget (`claude/marks.py`; `tests/test_run_marks.py`).
  - "after a task the owner named, after reading": (a) naming a task by its NAME after reading, now possible when he names it in the sentence that
    asks for the reading, in a talk where nothing was read yet (`assistant_target`), and (b) the app's own voice (`aloud_turns.clear_of_app`);
    the design is §7 of `docs/superpowers/specs/2026-12-02-named-task-after-reading-design.md`.
  - "The Plaud trigger's renamed mail": the keyword fallback no longer takes a recording that is spoken for (`plaud.locate(taken=)`,
    `sync_file.spoken_for`, only on the trigger's path); `tests/test_plaud_spoken_for.py`.
  - The three Review group-route tests that failed from about 2026-12-09 (fixed dates against the real today): fixed in the tests
    (`docs/conventions/ops.md`).
  - ntfy is removed: the app's own notifications are the one sender (`docs/conventions/notifications.md`).
- **Still open, carried unchanged:** after others' words, a focus or a list of his own tasks still closes the gate for every other task ("move the
  second one to Friday" after a list is refused); a task named by its name after something was read in an EARLIER turn still needs its number;
  `planned_on` and a fourth task stay refused after others' words; "task twelve" in words names nothing.
- **New open points:**
  - The target fixed before reading: with nothing read yet, the model may fix up to three tasks by name that the owner did not literally name; a
    later read can then only choose among those and shape what is staged on them (staged only, read back with each task's name, undoable). That
    exposure is accepted: before `assistant_target` the same model could already change those tasks by name while nothing had been read, and no
    name is matched against his sentence, on purpose (that path was removed on 2026-12-02 after three findings). Whether the real model calls
    `assistant_target` FIRST is not known until the paid check.
  - The app's own voice: a spoken turn with no timing after a clip that was cut short, or after a noise turn, counts as not clear, so he hears
    the refusal once and says the sentence again (or types it).
  - `cards.prune` and the card expiry read the raw `cards.batch_id` column, not the derived one (`cards._BATCH`); this matters only for a row an
    older build left in the old window.
  - The Plaud fallback's two limits: a mail later in the same pass is not yet in `trigger_seen`, so an earlier late mail could still take its
    recording unless Factotum already holds it; `recordings` is written when a recording is located, also when its sync then fails, so a renamed
    recording whose first sync failed is refused by a later fallback on the trigger's path (by hand, `sync-file`, it works).
  - Runs that are not marked: the hand-run commands (`highlight`, `tag`, `file-task`, `chat`, `claude-check`, `tick`, `lookup-check`) mark nothing,
    because only `serve` names its database to `marks.mark_into`. A lookup whose record rolls back becomes a restart row at the next start
    (counted, with words that do not quite fit). A future caller that runs Claude and never logs that usage would leave a false restart row.
  - The wrapper: a unit that never started shows as running for up to 120 s, then ends failed or gone.
  - From the whole-round review (verdict: deploy; its one finding to fix, a restart row counted as a failed run of the day by tagging and
    highlights, is fixed), left as they are: writing a run's mark waits up to 5 s (`marks.BUSY_S`) when another connection holds the write
    lock, and on a voice turn that wait falls inside the first answer's start timer (the run then goes ahead unmarked); the wrapper's
    `run_bounded` answers the same for a `systemd-run` that passed its bound and one that could not be started at all, so the second, which
    ran nothing, is now also kept as unsure (reachable only when the machine cannot start a process); a page still open from before the
    release shows the old "Send reminders to" control until it is loaded again, and changing it there is answered 400.
  - The rename read-back: in Review mode the sentence right after a rename still says "Staged: renamed." (a new recording would be needed: the
    owner's decision); an Apply question asked AGAIN after a faint yes or a repeat is said again from the stored question without the mark (the
    same gap a decision question naming a card has); `assistant_edit`'s own tool answer carries no `data` (as for quoted task names).
  - The fixture and the documents (the owner's decision): `tests/fixtures/factotum.fixture.yaml` now holds made-up values for the owner's name,
    every mail address and domain, the Canvas host, the public host, Notion ids, other people's names and the school's name, but its project,
    lab, course and program names are still his real ones (the golden walk pins the course names about 92 times, so renaming them needs a
    decision about the recording). `docs/SETUP.md`, `SPEC.md`, `README.md`, `deploy/*.service`, `legacy/` and the repository-retirement note still
    hold his name, addresses, host and ids; some tests hold his first name and local place names; git history keeps the old fixture values and
    the repository is public (a history rewrite is his decision).
  - Possible later date bombs, not confirmed: `tests/test_review_order.py` (the back tests),
    `tests/test_aloud_session.py::test_a_failing_hook_never_fails_the_route`, the `GET /api/review` tests of `tests/test_review_followups_tag.py`.
  - The ops skill changed (`skills/factotum-ops/SKILL.md`, ntfy): its zip must be uploaded again (SETUP §18).

## The suggested link that kept coming back (fixed 2026-12-11, branch `link-loop`; deployed 2026-12-11)

- **A known kind's Keep still leaves its link waiting**: Keep leaves only a kind-`any` suggested link unlinked (`review_decide.KEEP_SETTLES`),
  because a Keep on the goal end of a `part_of` suggestion is step 67 of the golden walk (`tests/golden/review_walk.json`), and Keep settling
  it would change that step (the answer's keys gain `e:5`, the pass's staged count 18 to 19, the two link options marked staged, the tray). A
  kept `part_of`, `waits_on` or `same_as` card still comes back after the Apply until Link or Not related; extending the rule needs a
  deliberate re-recording, the owner's decision.
- **Settled 2026-12-11, at the owner's order: Review's "A linked task changed (Task-N)" named the ripple run's first changed task.** The
  card's line and its "Since you last looked" now name the changed tasks the card's task is linked to (`docs/conventions/inputs.md`).
- **Notes written before the fix** keep their old heading; the detector no longer reads any ripple note, so they make no new suggestion, but
  a suggestion one already made stays pending until answered.
- **A clock test failed once in the whole run before this release** (a finding, not fixed):
  `tests/test_aloud_session.py::test_a_question_reads_across_a_clock_that_steps_ahead[-599-True]` failed in the parallel run on the reviewed
  commit and passed alone. It reads the real clock twice, 599 s against a limit of 600 s, so a step of the machine's clock between the two
  reads fails it; neither the test nor `factotum/aloud/` was touched by the release. The fix is to hold the clock still in the test.

## Every calendar of every Google account (built 2026-12-15, branch `calendar-accounts`)

- **Each further account needs the owner's own consent**, once, in a browser (`python -m factotum google-auth --account NAME --manual`); until
  then it is passed over and the daily `calendar_keep` line names it. An organisation may refuse the app; SETUP §6 step 9 gives the other way
  (share the calendar with the main account). Neither was rehearsed against a real second account before the deploy: the fake Google of
  `tests/test_calendar_accounts.py` was checked against one live response of the main account only (the calendar list's keys and types, and a
  calendar id holding a `#`).
- **The recording run still looks for an event already there on the main calendar alone** (`sync_file._calendar_writer` calls
  `gcal.fetch_events` with the main token): a meeting a recording names that is already on another account's calendar is created again on the
  main one, and the Calendar tab then draws both. Reading every account there would make a failing further sign-in stop event creation; not decided.
- **An event does not say which calendar or account it is from** (no column, nothing on the page), and holidays and other subscribed
  calendars are ordinary events to the brief, the planner and the summary once `every_calendar` is on. A per-calendar switch, a color or a
  label would need a column and page work.
- **The two keys are file only**: no control on Settings, and `python -m factotum effective` does not list them (as `keep_days_back`).
- **A failing further sign-in stops the whole calendar** (on purpose, conventions/inputs.md). If that proves too strict in use, the change is
  in `gcal.store` first (delete only what the answering accounts could have returned), which needs the account kept with each stored event.
- **The same event on two calendars keeps the earlier sign-in's answer** (`self_status`): an invitation accepted with one address and not
  answered with the other reads as the first sign-in's.
- **The commands are pinned by their source text only** (`tests/test_calendar_accounts.py::test_the_commands_take_an_account_and_list_the_calendars`):
  no test runs `google-auth --account` or `calendar-check --calendars`; `calendar-check --calendars` was run by hand against the owner's
  main account at the deploy. `authorize` with a further account (the consent itself, its one scope) has no test and no rehearsal.
- **A file with neither key still raises httpx's own error**, whose text holds the URL and so the configured `calendar_id` (as it always
  did; `gcal._why` shortens it only on the path with more than one calendar).
