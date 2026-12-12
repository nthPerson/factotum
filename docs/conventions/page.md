# Conventions: The page (`factotum/web/app.js`: drafts, lists, addresses, the phone, the frozen voice controller's net)

Moved whole from `CLAUDE.md` on 2026-11-26 (nothing reworded). Read this file before touching this area; each bullet names the
code and, where one exists, the test that pins it. The always-loaded rules are in `CLAUDE.md`; the other areas are beside this file.

- **What is typed lives in `draft`, not in the DOM** (2026-11-05): `render()` rebuilds the panel
  (every second while a chat turn runs) and restores focus and caret for `#cmd`, `#rv-ask` and
  `#chat-pick`. A new text box needs an entry in `draft`, `typing()` wiring and its id in that list,
  or it loses its text mid-sentence.
- **A folded section renders no rows** (2026-11-04): `jumpTo` must unfold (`setFold`) before
  `render()`, and anything that looks rows up in the DOM only sees unfolded sections.
- **History arrives while things are typed** (2026-11-11): `loadDetail` swaps the two async containers in place (`swapDetail`) when `typingNow()`; a new async part of the opened task goes in `[data-dlinks]` / `[data-dhist]` or it is lost on arrival.
- **`.details` is built only for open rows** (2026-11-11): code that reads a row's details from the DOM sees only opened rows.
- **The phone trail is `history.state.from`** (2026-11-11): a page-to-page jump pushes `{page: true, from}`; nothing keeps a trail in memory.
- **Badges are `<a class="lb" href="/t/N">`** (2026-11-11): the row's click handler ignores `a`; a new control inside `.main` must be an `a`, `button` or `input`, or it opens / selects the row.
- **`pickers.<slot> = …` goes after `const pickers`** (2026-11-18): the page script is one function and a `const` used above its line throws at
  load, so nothing draws at all (the first browser run of the Search tab). `node --check` does not see it; a page load does.
- **Tab and task addresses are real paths** (2026-11-10), because a fragment may not survive the sign-in
  redirect: a new link into the app names `/t/<id>` or `/<tab>`, never `/#…`.
- **On a phone the task page is rendered into `#panel` (`ui.page`)** (2026-11-10): anything `wire()`
  installs on the panel works there too, and nothing may assume the panel holds a list.
- **A new text box in the page needs `isDraftBox`** (2026-11-11; `DRAFT_BOXES` or the `ed-…-<id>` /
  `step-line-<id>` forms), a `draft` entry and its `typingNow` count; a box that can close with its text kept
  counts only while drawn, or a closed one keeps every return from reloading the lists.
- **On a phone one thing at the bottom** (2026-11-11: tray, short bar, pinned bars, the round button;
  `body.fab-on`), and `body.kb-open` hides them all while a box has focus; a new bottom bar must join both rules.
  Two exceptions: the short bar while its own date box has focus, and Review's decisions while `#rv-note` has it
  (`body.kb-note`, set on focusin and cleared with kb-open 300 ms after the blur, so the tap that blurred the note lands on Done).
- **`/new` is replaced by `/` once New task is open** (2026-11-11); a sign-out keeps `/new` for the reload. A new
  page address that is not a tab goes in `api.SHORTCUT_PATHS` and `parseAddress`.
- **Today's and Timeline's groups are Python's** (2026-11-22, `definitions.GROUPS`, `views.screen_lists`): the page draws them
  (`listsGroups`) and groups nothing; a new group, a member rule or an order changes there, with `tests/test_screen_lists.py`. The old
  grouping lives only in `tests/js/screen_db5dfbc.js`, frozen and never edited: `tests/screen_helpers.cut` cut it from `git show db5dfbc`
  by counting brackets, and `tests/test_as_applied_parity.py::test_the_frozen_copy_is_db5dfbc` checks it against that commit. The cutter
  is fragile (a bracket in a string or a regular expression fools it), so a re-freeze from a new reference build is checked against git
  with a parser or by eye, not by the cutter alone. `tests/test_screen_parity.py` allows S1 and S2 and nothing else.
- **The page asks `GET /api/lists` after each tray answer with a new revision and keeps only the newest lists** (2026-11-22,
  `trayAnswer`, `listsAsk`, `listsTake`, `takeData`, `loadTasks`, `tests/test_screen_page.py`): a staged close leaves at once
  (`openNow`) and a staged date, Later, Long-term or link regroups one answer later (S3); a row nested under one that left is drawn flat
  until the answer (`listsGroups`). An answer older than the lists held (`rev`) is dropped; one asked before a load that began since
  (`listsGen`) is dropped and asked again; one that arrives while the page's own `GET /api/tasks` is out (`listsLoading`, counted around
  that one request in `loadTasks`, not around the rest of `load()`) is kept and not drawn (the load draws it); one for another
  day (`l.day`) loads the page once (`listsNewDay`); a tab that draws no lists asks nothing and marks them stale (`listsStale`, asked on
  entering Today or Timeline by `listsFresh`); a failed ask is retried once after `LISTS_RETRY_MS` (4 s) while the lists held stay
  drawn; an Apply asks nothing (`trayAnswer(…, {lists: false})`: its load brings tasks and lists together). One ask is in flight
  (`listsReq`, `listsAgain`). Each of these was a sequence that drew yesterday's or an older tray's groups before it was pinned.
- **Review aloud's controller of 8fb301c is frozen, and today's page is held to it by a differential; new page code is written for
  the net** (2026-11-24, plan 2B Task 5 and its fix rounds; `tests/js/aloud_8fb301c.js` and `tests/js/aloud_outside_8fb301c.js`,
  never edited, each checked against `git show 8fb301c`; `tests/aloud_frozen.py`, `tests/test_aloud_page_parity.py`): every Review
  aloud script runs on both pages, in two shapes (`switch_off`, and `token`: a session holding a page token in Review mode), and must
  be equal on the Review tab step by step (calls with bodies, plays, the bar, every field of `aloud`); off it only what a table
  declares may differ. The cut is `tests/test_aloud_page.py`'s rule: the one `const aloud = {…}` line (a new field goes on THAT line,
  in `NEW_FIELDS` and `REST`, and is cleared by `aloudEnd`, with an "aloudEnd forgets …" drift), one-line `const ALOUD_…` constants,
  and each top-level `function aloud…` from its line to the next top-level `function`, `async function`, `window.` or `// ` line, so
  a new top-level line placed after an `aloud…` function is cut INTO it: give each new function, and any line after one, its own
  `// ` comment line above. A function the unedited page tests run gains no call to a page function they do not stub (the node run
  throws): draw through a helper that returns early when its element is absent (`aloudStackDraw` with no `#assist`). Code outside the
  controller that calls it or reads `aloud.` is the glue, cut by whole statements with a real parse (node's acorn): a changed glue
  statement is a `GLUE_CHANGES` entry ("-" and "+" with a real reason; an empty reason is refused) or, for a long one, a
  `GLUE_EDITS` exact edit of 8fb301c's text; a new top-level function naming the controller an `OUTSIDE_SINCE` entry (only for a
  function 8fb301c lacks); a listener registered at load a `LISTENERS_SINCE` entry; a deliberate off-Review difference of the token
  shape a `TOKEN_OFF_REVIEW_CHANGES` entry naming exactly its fields, never a Review-tab step. Every table goes stale LOUDLY (an
  entry that no longer matches fails by name), and `DRIFTS` (planted changes, each of which the differential must see; 70 and more)
  and `EQUIVALENT` (rewrites it must not see) keep the net honest: a change that moves a drift's anchor renames or retargets that
  drift, never deletes it. Never edit a helper so that it changes `ui`, `rp` or `aloud` before a glue statement runs (the glue rule
  does not look inside called functions: N-8).
- **The page tests hand node their program on stdin, never as one `-e` argument** (2026-11-24, Ruling 13; `tests/test_aloud_page.py`'s
  two launch lines, its only edit since 8fb301c, and `tests/test_assist_page.py`): Linux caps one argument at 131072 bytes
  (MAX_ARG_STRLEN) and the controller plus its stubs had about 2 KB left; past it every node test fails with "Argument list too long".
  A new test that runs the controller in node uses `[NODE, "-"]` with `input=script`. Never move product code out of the controller
  to dodge a launcher limit.
- **Every word of others or of the model in the stack, the strip and a spoken session is drawn through `esc`, never `md()`**
  (2026-11-24; `stackListHtml`, `stackRowHtml`, `stackFact`, `stackStripHead`, `stackStripHtml`, `stackExchangeHtml`,
  `sessionsHtml`, `sessionMessageHtml`; `tests/test_assist_page.py::test_hostile_text_is_drawn_as_text_everywhere_in_the_stack`,
  `tests/test_assist_settings_chat.py::test_a_session_thread_draws_its_messages_as_plain_text`): a task name may be a stranger's
  words (`from_others`), the model's sentences too, and an id in an attribute is escaped like text.
- **The six `stack…` helpers are pure and live outside the controller** (2026-11-24, Task 7; `web/app.js`): each is handed its data
  and its words (`ALOUD_ROW`, `ALOUD_FACT`, `ALOUD_STRIP` from `aloudStack`) and names nothing of the controller, so it is no glue and
  needs no declaration. Keep markup that big out of the controller, and keep these helpers free of `aloud`, `ui`, `rp` and any fetch
  (a helper that names the controller becomes glue and must be declared).
- **The field checklists' items are numbered apart: `**N. ` for Review aloud, `**AN. ` for Talk** (2026-11-24, Planner's call 18; SETUP
  §23 "Assist mode on the phone" before "### On the phone", `factotum/web/assist-field.html`, `tests/test_assist_field.py`):
  `tests/test_aloud_field.py` reads every `**N. ` line from "### On the phone" to the END of SETUP and pins its 17 items, so Talk's
  list stands before that heading and its items are `A1.` to `A12.`. Each page is the same items in the same order as its section;
  change both together.
- **A tap on the tab row shows the tab's top** (2026-11-26; the listener on `#tabs`, `tests/test_tab_scroll.py`): `go()` never moved the
  window, so a long tab's scroll carried over and Today came back drawn at its bottom on a phone. The scroll is reset after `go()`
  pushed the address (Back restores the tab left) and never on Chat, which scrolls itself; `go()` itself is unchanged (a jump to a
  row and Chat's links rely on it).
- **A desktop row's chips are capped, its name has a floor** (2026-11-26, `app.css` `.row .main`:
  `22px minmax(min(16rem, 100%), 1fr) fit-content(55%) auto`; `tests/test_settings_nav.py::test_a_rows_chips_are_capped_and_its_name_keeps_a_floor`):
  with the chips' track `auto`, eight chips took their whole line and the name was left 80 px wide, broken inside its words
  (`overflow-wrap: anywhere`, kept for one long unbroken string); at 701 px it was 0 px wide. Never put the meta track back to
  `auto`. The phone's stacked rows (`max-width: 700px`) and `body.assist-on`'s narrow column are separate rules, unchanged.
- **Settings' sections are a wrapper, never an edit of `renderSettings`; the menu has one listener per surface and survives redraws**
  (2026-11-26, the navigation round; `tests/test_settings_nav.py`): `renderSettings` is glue the frozen-controller differential compares
  statement by statement, so render draws `settingsPage`, which hands its result to the pure `settingsSectioned` (an `<h3>` starts a
  section, an `h4.setsub` a sub-section, the Voice fields moved by their two keys, `SETTINGS_VOICE`); no `GLUE_EDITS` entry was needed. A
  new Settings block with its own `<h3>` gets a section (and a menu name) by itself; give it a `SETTINGS_SECS` line for a short name. A
  new field that belongs under Voice goes between `review.aloud.enabled` and `links.suggestions_per_review` in `renderSettings`, or it
  stays under Review. The marks are computed from the sections' boxes in one animation frame (`secNavSoon`) from ONE window scroll
  listener, one capture scroll listener on `#voice-guide` and one document click listener, all registered at load; nothing polls, no
  IntersectionObserver, and the only observer is the `ResizeObserver` on `#aloud` (`--aloud-h`, the menu's sticky top). A redraw draws
  the menu with the last marks (`setNav.on`, `vguide.on`) and `settingsNavLook(true)` after `ensureDetails()` in render (before
  `voiceGuideControl()`, whose line stays last) marks it afresh; marking only sets attributes and the menu's own `scrollLeft`.
- **The voice controller's one edit is `/^[tsgf]:/`, declared once** (2026-11-26; `aloudReadFront`, `tests/test_aloud_page_parity.py`
  `EQUIVALENT` "a follow-up key read as an item"): without it the page hushes when a follow-up is in front and Review aloud reads nothing for
  it. The entry reverses exactly that edit (no recorded script holds an `f:` key); all other follow-up page code is outside the controller,
  names nothing of it and reads no `aloud.`. A new edit to the controller is a new declared entry, never a silent one.
- **The Stats tab sits between Projects and Log with its own address `/stats`, and had no Talk until 1v (closed by 1v, below)** (2026-11-26, task stats 1s; `TABS`,
  `api.PAGE_TABS`, `index.html`, `renderStats`, `ALOUD_TALK_TABS` unchanged in 1s): a Review-mode session ended "left" on it as on every tab without Talk.
  A page that lists the tabs (`tests/test_settings_nav.py` `ORDER`, the two tab loops of `tests/test_assist_page.py`) names it
  (`tests/test_stats_page.py::test_the_tab_is_between_projects_and_log_and_has_an_address`, `::test_nothing_of_the_voice_is_named`). A panel's fold
  uses `data-stfold`, never `data-fold` (the generic handler folds with no default, so a phone's folded default would need two taps)
  (`::test_the_folds_on_a_phone`).
- **An Apply or an Undo marks the stats stale** (2026-11-26; `load()` sets `stv.at = 0` beside `srch.stale`; `stv` holds the tab's state): `load()` runs
  after every Apply and every Undo, the toast's, History's and the tray's, so the panels and the list are read again when next drawn and an
  answer undone from the list comes back (`tests/test_stats_page.py::test_an_apply_or_an_undo_marks_the_stats_stale`).
- **A panel's header says the number its words name, through one helper** (2026-11-26; `statsHeadCount`, `statsCount`): Flow `figures.came`,
  Multi-step `tasks`, Rhythm `closes.n`, People `owed.tasks`, What Claude proposed `offered`, Estimates `answers`; the others keep `base`. A count
  of one is singular ("1 task"). A header worded on the engine's base when its words name another number reads "130 came in" beside a figure of
  107 (`::test_each_heading_says_the_number_its_words_name_and_the_lesser_facts_fold`).
- **The one declared net entry** (2026-11-26; `tests/test_aloud_page_parity.py` `GLUE_EDITS[("typingNow", "const shown = [drawn('new-line')")]`): the
  box's draft counts as typed (`draft.askStats`) only while `#stats-ask` is drawn. Nothing else of the frozen controller was edited and no Stats
  code reads `aloud.`. A function another test file cuts by name (`statsSettingsHtml`, cut by `test_time_page.py` and `test_settings_nav.py`)
  that starts reading a new const breaks their node runs with a ReferenceError: add it to their harness lists. A select in Settings that is not
  a Settings key carries no `data-key` and keeps its value in a page variable through one document `change` listener (`statsSettingsChange`)
  (`::test_the_canvas_tap_and_its_states`).
- **Talk and the stack are drawn on the Stats tab, by two controller edits declared as two `EQUIVALENT` entries** (2026-11-27, task stats 1v;
  `ALOUD_TALK_TABS` gains `'stats'`, `aloudTalk`'s `task === null && w.tab !== 'stats' && ui.open && ui.open.size === 1`;
  `tests/test_aloud_page_parity.py` `EQUIVALENT` "Talk's tabs without stats" and "Talk's start takes a row left open on Stats"): no Review aloud script
  visits the Stats tab or presses Talk, so no drift there can be seen by the differential (run alone first: 188 passed before, 190 after) and the
  behaviour is held by node tests instead; a row left open on Today brings nothing into focus on the Stats tab, a task PAGE still does, and a
  Review-mode session draws neither Talk nor the stack there. The tab is read through `aloudWhere()`'s return, so `TAB_READERS` is untouched. The comment above
  `aloudTalk` ("the one row opened in place") still describes the old behaviour; it is inside the frozen controller and was left. New page
  code outside the controller names nothing of it. The pins that moved: Talk's set in `tests/test_settings_nav.py`, the two Talk and stack loops of
  `tests/test_assist_page.py`
  (`tests/test_stats_talk_page.py::test_talk_and_the_stack_are_drawn_on_stats`, `::test_talk_on_stats_brings_no_row_into_focus`,
  `::test_the_server_takes_a_start_on_stats`).
- **An opened task's tags are `tagsHtml` inside `detailAsyncHtml`'s async part, never drawn on a Review card** (2026-11-27, task stats 1b; `TAG_WORD`,
  `tagsHtml`, `detailAsyncHtml(id, noTags)`, `stageKey`, `changeWords`; the lead's two lines in `followTaskHtml` and `swapDetail`): the type is one
  chip, skills and signals small chips, each name through `esc`; a pick stages one `tag` row per list under `<id>:tags:<list>` (`stageExtra`), and the
  server's own set removes it (as `stageEdit`); the counted signals are muted chips "from the record", never a picker. Review's editor and the
  follow-up card's read-only details pass `noTags` (a first draw and a refresh), so a tag never reaches a Review item, whose key `<id>:tags:<list>`
  `tray.decides_of` answers None for. A function that reads a new const (`statsSettingsHtml` reads `TAG_WORD`) needs it in the harness lists of
  `tests/test_time_page.py`, `test_settings_nav.py` and `test_stats_page.py`. Tests: `tests/test_tags_page.py::test_the_block_draws_each_list_for_an_open_and_a_closed_task`,
  `::test_a_pick_stages_one_row_per_list_and_the_servers_set_removes_it`, `::test_a_follow_up_cards_task_details_hold_no_tags`,
  `::test_a_staged_tag_applies_through_the_tray_as_the_owners`, `tests/test_tags_settings_page.py::test_the_counted_signals_are_muted_and_not_editable`.
- **Settings → Stats' tags section is pure, reads the full view from `GET /api/stats/tags` and draws defensively** (2026-11-27, 1b Task 6 and its
  follow-up; `tagsSettingsHtml`, `tagsCheckHtml`, `tagsState`): `GET /api/settings` carries only the cheap part (`full: false`), so the section reads the
  full view when Settings → Stats opens and after every tap, and polls it every 30 s only while a request runs; a missing view or key draws nothing;
  each offer shows the server's estimate before its one tap (`tagsEst`, never worked out on the page); while a request runs no offer is drawn; the
  server's `stopped` and rest sentences are drawn as given; a refusal's `detail` stands under the control that met it; Check tags answers live in a
  page variable until ONE save posts the whole set; the accept box's text lives in `draft` (`DRAFT_BOXES` `tg-name`, `tg-desc`). Taps, typing and
  choices come through three document listeners registered at load. Tests: `tests/test_tags_settings_page.py::test_the_section_in_each_state`,
  `::test_settings_reads_the_full_view_and_draws_the_cheap_part_until_then`, `::test_a_suggestion_card_and_its_accept_box`,
  `::test_check_tags_posts_one_answer_set`.
- **A person's own figure is never written into the page's words: the switch's sentence takes a run's cents, the day's bounds and the month from the
  server** (2026-11-27, the lead's mistake caught by the fix pass's builder; `TAG_WORD.switchSub`, `switchRun`, `switchMonth`, `switchMonthOne`,
  `switchBounds`, `cents`, `nums`; `tagging.run_cents`, `tagging.month`, the view's `day_usd` and `day_failures`): the first draw takes them from
  `GET /api/settings`' cheap `stats_tags` (cents and bounds) and the month from the full view only once it has arrived and has origins above 0; a
  clause whose figure is missing is left out, never drawn as a literal or a `{placeholder}`; dollars are written as "$0.00". The page never draws an
  offer without the server's estimate (`tagsEst`). A kind with nothing finished draws no bar (the table keeps its row), and a share that rounds to
  nothing reads `STATS_WORD.effortUnder` "under 1% of the estimated effort". Tests: `tests/test_tags_settings_page.py::test_the_section_in_each_state`
  (the sentence verbatim from the real route's view, no month clause with 0 origins or before the full view, neither cents nor bounds with no view),
  `::test_a_kind_with_nothing_finished_has_no_bar_and_a_share_under_1_says_so`, `tests/test_tag_offers.py::test_the_month_at_the_last_30_days_rate`.
- **The one declared net entry of 1b is the Claude warning in `renderSettings`** (2026-11-27; `tests/test_aloud_page_parity.py` `GLUE_EDITS`' `renderSettings`
  entry, one more edit with its reason): "Ripples, filing and tagging wait:" fires for tagging alone. `typingNow` is glue and was not edited, so the
  accept box's text is not counted by it (an app return or a new build's reload does not see it as typed; OPEN_POINTS). `STATS_PANELS` is held equal
  to `stats.PANELS` and `STATS_WORD.splits` to `stats.SPLITS` (`::test_the_page_panels_are_the_engines`), `TAG_WORD.counted` to `SIGNAL_WORDS`.
  A page test whose answer can pass 64 KB writes it with `fs.writeSync` (`tests/test_stats_page.py::_run`).

**Stage 1t: the tag card** (`tests/test_followups_tag_page.py`)

- **The tag card is the follow-up card's frame; the kinds appear on Review only as chips** (2026-11-27; `followTagHtml`, called from `followItemHtml`
  for `it.followup === 'tag'`; `::test_the_tag_card_draws_each_question`): it says what Factotum filed the task as or marked it (the name through
  `esc`, put in with a replacement FUNCTION so a "$&" in a name is drawn as written), or "Factotum found no kind for it."; no tag markup of the
  opened task is drawn on it (`::test_a_tag_cards_task_details_hold_no_tags`). Took and dropped draw byte for byte as before.
- **Not right on a kind of work is a page toggle and no press** (2026-11-27; `data-fkinds`, `followKindsToggle`, `followKindsOpen`, `ui.fKinds` keyed by
  the item and `rp.drawnAt` like `data-ftask`; `::test_not_right_opens_the_kinds_and_a_chip_decides`, `::test_the_settle_guard_holds_the_chips_and_answers`):
  it sends nothing, is not counted as a press for Review aloud (`aloudCounts` looks only at `[data-opt]`) and is not held by the settle guard. The
  chips are the server's named options with the filed kind left out; on a nothing-fits question they show at once beside None of them (the server's own
  label) and the card draws no Right and no Not right; on a signal question Not right is the answer (`data-opt="not_right"`), with no chips. A bare
  `not_right` on a kind question is never sent (`followTagRun` returns).
- **What the page draws at a press is `followups.tag_stage`'s rows exactly** (2026-11-27; `followTagProv`; `::test_what_a_press_draws_is_what_the_rule_stages`,
  eleven pairs): a change to `tag_stage` changes `followTagProv` with it. Take back takes the answer's record and every staged row that decides it
  (`takeBack`); a row the picker rewrote is left. The Apply toast says the first skipped reason exactly as before 1t and adds at most one tag answer's reason (a reason starting "Not written: the ", which `tray.TAG_CHANGED` and `TAG_ALONE` do and no other skipped sentence does, `NOT_ASKED` included), joined with " · ", in the server's words (the fix pass, 2026-11-27, replaced the first build's "each reason once"), and the page
  keeps nothing of a left-out answer, because the Apply's tray is the mirror (`applyAll`, `::test_an_apply_that_leaves_a_tag_answer_out_says_why`).
- **History, the Log and the tray say a tag answer in words** (2026-11-27; `fieldSaid`, `changeWords`, `TAG_ANSWER_WORD`; `::test_history_says_a_tag_answer_in_words`):
  "the tag: right", "the tag: not right (was right)", "the tag: taken back", never "why it went"; Check tags' answers read the same. The words are
  `FOLLOW_WORD` entries equal to the server's (`lifecycle.MORE_LABELS`, `review_pass.WORDS`, `followups.TAG_LABELS`;
  `::test_the_words_pass_the_forbidden_lists_and_equal_the_servers`). History draws it capitalised ("The tag: right.") and a correction's new kind on its own
  line ("Tags: kind: Research."), both taken back by one Undo; "the tag: it was <kind>" is the label of the staged row in the tray and the banner only.
  The "Which kind was it?" hint takes a whole row at every width (`app.css` `.fcard .fkinds .hint { flex: 0 0 100%; max-width: none }`: a card's `p` is capped at 62ch, so the basis alone left the first chip beside it; seen in a browser, 2026-11-27).
- **A configured name put into a page sentence goes through `.replace('{x}', () => name)`**, never a string replacement (2026-11-27; `tagListSaid` fixed for
  1b's same fault): `$&` in a name is read as a pattern otherwise.

**Task stats stage 2: the public page** (2026-11-27; `web/app.js`, `app.css`; `tests/test_public_page.py`, the parity net `tests/test_aloud_page_parity.py` green with no new entry)

- **The preview is `/stats/publish`, the Stats tab drawn as the preview while `stv.publish`** (2026-11-27; `parseAddress`, `applyAddress`, `followPath`, `renderStats`):
  opened straight it puts `/stats` beneath it (`{pub: true}`), so Back lands on Stats; leaving is `publicLeave`; `renderStats` lets `stv.publish` go when the
  address is not `/stats/publish`. **`followPath`'s one widening** is `/^\/(t\/\d+|c\/\d+|stats\/publish|[a-z]+)?$/`, for both `/c/<id>` and
  `/stats/publish`. Test: `tests/test_public_page.py::test_the_reminders_path_opens_the_preview`.
- **The bundle is shown only in `<iframe sandbox>` with no allow token, from the server's preview address; nothing of it enters the page's DOM**
  (`publicFramesHtml`, `publicSha`: a frame's address takes only a 64-hex hash). The private lists of named, unnamed and uncounted projects are drawn
  only in the preview (`publicListsHtml`), through `esc`. Test: `::test_each_preview_state`.
- **The frames stand in `#pub-host`, outside `#panel`, whose markup is set once per build hash** (`publicHostHtml`, `publicHostSync`, called from `wireStats`):
  a frame drawn again loads again, and each load rebuilds the bundle on the server. Test: `::test_the_frames_load_once_per_build`.
- **The wide frame has a row of its own** (2026-11-27, fix pass item 9; `publicFramesHtml`, `app.css` `.pubframes`, `.pubwidefig`, `.pubsmall`, `.pubphonefig`,
  `.pubcardfig`): the page at full width fills a row so it is at least 700 px wide and draws the wide layout; the phone page (390 px) and the card (320 px) sit
  side by side below it, stacked under 700 px. Test: `tests/test_public_page.py::test_the_wide_frame_has_a_row_of_its_own`.
- **The refused preview draws his conflicts, and a hidden refusal is said in place** (2026-11-27, fix pass; `publicConflictsHtml(v.private, w)`,
  `publicHlApprove`): under the reasons, a fixed line and each conflicting name in `<b>` through `esc` with its slot in words; an approve answered 409 `why:
  "hidden"` says its sentence under the highlight and reads nothing again. Tests: `::test_the_refused_preview_draws_his_conflicts`, `::test_a_hidden_refusal_is_said_in_place`.
- **The switch's cost sentence takes the server's figures** (2026-11-27, fix pass item 7; `publicSwitchCost`, `PUBLIC_WORD.switchSub` ending in `{cost}`; the
  overview's `highlights.run_cents` and `day_usd`, from `highlights.EST_RUN`, `run_cents`, `day_bound`): "About 3 to 4 cents a draft at API prices; at most 60
  cents a day, taps included."; a clause whose numbers are missing is left out, and the page holds no figure. Tests: `tests/test_highlights.py::test_the_switch_figures_are_the_constants`,
  `tests/test_public_page.py::test_the_highlights_switch_says_the_servers_figures`.
- **A Publish's token lives in `pub.confirm.token` only** and is dropped at its one use, on a refusal and on Cancel; never in the address, `draft`, storage
  or an attribute (`publicState` hands the drawer only `ready`). A refusal is read by its `why` code (`publicRefusal`): `token`, `lapsed` and `stale` offer
  Confirm again (`stale` reads the preview again first), `busy` is said in place. Download goes through `fetch` and a blob, saved as `work-record.zip`.
  Test: `::test_confirm_then_publish_and_the_answers`.
- **A highlight's Approve waits for every flag of the current text; the sentence lives in `draft.hl`** (`publicHlReady`, `publicFlagsNow`, `publicHlApprove`;
  `isDraftBox` takes `/^hl-\d+$/` beside its pinned pattern): the server's 409 `flagged` stores and redraws the flags; the highlight rows come only from
  `GET /api/stats/highlights` (the preview's and the overview's `highlights` are counts). `typingNow` is frozen controller glue and was not edited, so the
  `hl-<id>` box does not hold back a lists reload (OPEN_POINTS). Test: `::test_highlights_flags_and_audiences`.
- **New calls added to a function other harnesses cut sit behind data those harnesses lack** (`statsSettingsHtml`, `detailAsyncHtml`, `applyAddress`,
  `wireStats`), so their node runs see no new name. Every fixed word is in `PUBLIC_WORD`, read by a forbidden-words test
  (`tests/test_public_page.py`); the server's own sentences are drawn as given, never copied into the table.
- **Settings → Stats' rows appear only when the server has the keys** (`publicSettingsHtml`: `effective` holding `claude.highlights.enabled`, or `stats_public`):
  the two switches, `num('stats.publish.stale_days', 7, 365)`, the visibility table read only (names through `esc`), the title, folder and last Publish
  lines, and the link `#pub-open`. Log → What left has words for `publish` and `handoff` (`LOOKUP_WORD`).

**Task stats stage 3: Resume context on the Stats tab** (2026-11-27; `web/app.js`, `app.css`; `tests/test_resume_page.py`)

- **"Resume context" is a section of the Stats tab opened by a bar button** (2026-11-27; `#st-resume`, `stv.resume`, `statsBarHtml`'s fifth parameter, `renderStats`,
  `resumeHtml`, `resumeToggle`, `resumeSync`, `resumeRead`, `resumeQuery`, `resumeFields`, `resumeTap`, `resumeCopy`, `resumeDownload`, `RESUME_WORD`): it reads
  `GET /api/stats/resume` for the tab's own period (the tab's `range.from` and `range.to`; none for All time) and again when the period changes, and draws the server's
  text as text in `pre.resumetext` in each of ok, nothing_visible, refused and failed. `resumeFields` is the one place that reads the server's keys. Copy and Download
  hand over exactly the server's words (Download reads `format=md`). A refusal draws the server's reasons and `private.conflicts` names through `esc`, for the owner only.
  New code is outside the frozen voice controller, each function under its own `// ` line, never reading `aloud.`; nothing typed (no new text box). Tests:
  `tests/test_resume_page.py::test_it_opens_for_the_tabs_period`, `::test_each_state_is_drawn`, `::test_copy_and_download`, `::test_every_fixed_word_passes_the_forbidden_list`.
- **Opening scrolls the section into view once, and Copy says "Copied." on its button in place** (2026-11-27, fix pass for the lead's looks; `resumeToggle`, `resumeSaid`, `.stresumebox`
  `scroll-margin-top`): after the draw that opens the section, `#st-resume-box` is scrolled into view once, never on a redraw, an answer arriving, a new period's read or closing (a phone
  opened it far below its button). After Copy the button `#rs-copy` itself reads "Copied." for 1.5 s with no redraw, so `#rs-text` keeps its scroll; `[data-rs-msg]` is now only the failed-copy
  sentence, drawn under the buttons with the text box's `scrollTop` put back. The section's heading names the span the server says it covers (`from` / `to` of the answer), while its read key stays the
  span asked (`resumeQuery`), so no read loops. `resumeSaid` is added to the page test's `RESUME_FUNCS`. Tests: `tests/test_resume_page.py::test_opening_scrolls_the_section_into_view_once`,
  `::test_copied_is_said_on_the_button_without_a_redraw`.
- **A page test that cuts functions out of `app.js` by name must list every new name `renderStats` calls** (2026-11-27): `tests/test_stats_page.py` and
  `tests/test_public_page.py` gained `RESUME_WORD` and `resumeQuery`, `resumeFields`, `resumeHtml`, `resumeSync`, `resumeRead` in their cut-out lists (ten tests failed with a
  ReferenceError otherwise; no assertion changed). `tests/test_aloud_page_parity.py` gained no entry.
- **The public preview draws its highlights section also when nothing is public** (2026-11-27; `publicPreviewHtml`'s `nothing_visible` state calls `publicHighlightsHtml`, which
  returns '' when the listing is null): a highlight for a project that is `detail` for the resume only could not be approved otherwise. Test:
  `tests/test_resume_page.py::test_the_preview_shows_highlights_with_nothing_public`.
- **A plan on the page** (2026-11-28, the planned day, stage 1; `app.js` `PLAN_WORD`, `view()`, `stageKey`, `planChipHtml`, `stagePlan`, `planPickHtml`, `wirePlan`, `edPlan`; `app.css` `.chip.plan`, `.planpick`): a staged
  plan is the tray key `<id>:plan` (op `plan`, `fields.day` an ISO day or null), never a `set` under the bare id; `view()` lays it over the row as `views.overlay` does, from an ISO day only, and the tray, History and the Log
  say it through `changeWords` and `fieldSaid` ("planned for Mon Nov 30", "its plan cleared"). The mark is drawn by `chipsHtml` after the due chip and is **not clickable** (the due chip's click stays the only chip that acts).
  Every path that stages a plan (the picker, the date box, the editor, the command) goes through `stagePlan`, which refuses a past or far day with the server's own sentence and a malformed day with none; a refusal after
  a count is said after it ("Staged 1 change · A plan is for today or a later day."). The picker's Set is a button beside its date box (the box's own change fires while a phone's wheel turns), and a day pressed within 400 ms of
  Plan for… opening it is ignored, because Today is drawn where the opener was. Emptying the editor's Planned box clears nothing: Clear plan is the one control. Tests: `tests/test_planned_page.py::test_view_lays_a_staged_plan_over_and_clears_it`,
  `::test_the_mark_is_drawn_after_the_due_chip_and_is_not_wired`, `::test_the_picker_stages_a_day_and_the_opener_only_opens`, `::test_a_past_or_far_day_is_refused_with_the_servers_sentence`,
  `::test_the_editors_planned_field_and_clear_plan`, `::test_every_plan_word_passes_the_forbidden_words`.
- **Soft / Hard sits beside every date the page sets, and a press never re-renders an open form** (2026-11-28; `softHardHtml`, `softHardShow`, `stageDue(id, due, quiet, hard)`, `dueForm`, `edDue`, `edHard`): the press sets
  `ui.dueHard` (or `ui.bulkHard`) and flips `aria-pressed` in place, so a date typed in the box survives. **The quick due form sends `hard` only when Soft or Hard was pressed in that open form** (pressing the one already
  shown counts); with neither pressed its Set stages `{due}` alone, so a page open since morning never writes a flag the server has changed since (the buttons show the task's value pressed, which is display only;
  fix pass, 2026-11-28). `stageDue` with `hard` left out (undefined) **carries the choice an `<id>:due` entry already holds** to the new date (the due chip's cycle, Tomorrow, the bulk bar with neither pressed), except when
  the new date is null (removing the date removes the choice); `null` sends the date alone whatever was staged (`edHard`, when the choice is the server's again). A Soft / Hard choice staged with a date survives the editor
  (`edDue` keeps it, and when the date goes back to the server's the choice stays staged as `<id>:edit-hard`), the editor's Hard deadline box rewrites an `<id>:due` entry that carries one, and whichever control was touched
  last is what Apply writes. `editRefresh` redraws Clear plan's slot only when the plan comes or goes, so a press is not lost. Tests: `tests/test_planned_page.py::test_the_due_form_has_soft_and_hard_with_the_tasks_value_pressed`,
  `::test_the_due_form_sends_soft_or_hard_only_when_pressed_in_it`, `::test_stage_due_without_hard_carries_a_staged_choice_and_removing_the_date_drops_it`,
  `::test_the_editor_keeps_a_soft_or_hard_staged_with_the_date`, `::test_the_last_choice_wins_between_the_editor_and_the_due_form`, `::test_a_refresh_with_the_plan_unchanged_keeps_clear_plans_button`.
- **A plan proposed in Chat is staged through `stagePlan` under `<id>:plan`** (2026-11-28, fix pass; `PLACE_OPS`, `stageProposalAs` → `stagePlanProposal`, `chatStagedSaid`, `stagePlace`, `proposalsHtml`): `plan` is in
  `PLACE_OPS`, so a conversation in place (the Today box, a task, a Review card) draws it with its checkbox, and on the Chat tab "Stage selected" stages it; a null day clears. Its line is the page's words through
  `changeWords` ("Task-N: planned for Thu Dec 3", "its plan cleared"), drawn through `esc` / `linkTasks`, never Claude's label. A day the page cannot take (not a real `YYYY-MM-DD` date: `PLAN_WORD.notDay`; past or far:
  the server's sentences) stages nothing and its sentence goes into the stage toast after the count ("1 proposal staged · press Apply in the tray · A plan is for today or a later day.", or "Nothing staged · …").
  A plan for a task the page does not hold is staged as a `set` for one is, and Apply says why. Tests: `tests/test_planned_page.py::test_a_plan_chat_proposes_is_drawn_in_place_with_its_checkbox_and_the_pages_words`,
  `::test_stage_selected_stages_a_plan_under_its_plan_key_a_clear_and_says_a_refused_day`, `::test_a_plan_for_a_task_the_page_does_not_hold_is_staged_as_a_set_for_one_is`,
  `::test_stage_place_says_a_refused_plan_after_its_count`.
- **A Review card's Plan for… is wired like the due form, outside `data-opt`** (2026-11-28; `taskItemHtml`'s extras row, `wirePlan(panel)` beside `wireDue(panel)`): it is a row beside the decision, not an option, and the
  frozen voice controller, its glue and `RV_FREE` are untouched (`tests/test_aloud_page.py`, `tests/test_aloud_page_parity.py` unedited and green; the new code names no controller name:
  `tests/test_planned_page.py::test_the_new_code_names_nothing_of_the_voice_controller`). The settle guard does not hold it, as it does not hold its neighbours (OPEN_POINTS). The two Today groups draw nothing when
  empty and the declared differences are PD1 and P1 (`tests/test_screen_parity.py`, `tests/test_screen_page.py`, `tests/test_as_applied_parity.py`).
- **The Calendar tab is the tenth, after Timeline; its state is `cal`, its words `CAL_WORD`** (2026-11-28, stage 2; `TABS`, `api.PAGE_TABS`, `index.html`, `renderCalendar`, `wireCalendar`): `CAL_WORD` and `cal` are
  two lines right after the `RESUME_WORD` line (then the `try` that reads `factotum.calendar` through `calClean`, then `CAL_HOUR_PX`, each used only inside functions), and the tab's functions sit in one block
  right after `wireStats`'s closing brace, each under its own `// ` line. `load()` moves a generation (`cal.gen++`), not a flag: an answer that was on its way across an Apply or an Undo is drawn and asked again
  (`calNeeds`: true when `cal.resGen !== cal.gen`, or the answer's `rev` is behind `tray.rev`, or the key is another). (Changed 2026-11-29, the calendar's Edit menu and Talk: the tab has Talk since then, `ALOUD_TALK_TABS` gained `'calendar'`, see "Talk on the Calendar tab" below; it is also the second tab, not the tenth.) The tab's three document listeners (`keydown`
  `calKey`, `click` `calDocClick`, and `dragend` / `drop` `calDragDone`) are registered once at load, name nothing of the controller and are no glue (each was checked against `tests/test_aloud_page.py` and
  `tests/test_aloud_page_parity.py` unedited before the next was built). Some page tests slice `app.js` at the FIRST occurrence of a line's text: new calendar code must not repeat such a line (`calKey` was reworded
  once for `tests/test_assist_page.py::test_opening_a_task_sets_the_focus_once_and_j_k_never_do`). Tests: `tests/test_calendar_page.py::test_the_tab_is_after_timeline_and_has_an_address`,
  `::test_the_calendar_code_names_nothing_of_the_voice_controller_and_sits_where_it_loads`, `::test_a_new_tray_revision_or_an_apply_asks_again`, `::test_the_keys`.
- **The page lays its own staged rows over the calendar's answer** (2026-11-28; `calLay`, `calRedraw`): a staged plan, a staged clear and a staged Done are drawn at once, marked staged (a Done struck through),
  from `staged` and the answer's `staged_fields`, and the answer `res` is never changed; while something is typed (or a box inside the tab has the focus: a Day card's date box) a new answer is held in `cal.res`
  and the tab is drawn when that box loses the focus, so nothing typed is lost. Tests: `::test_staged_rows_are_laid_over_at_once`, `::test_the_staged_plan_is_drawn_at_once`,
  `::test_an_answer_waits_while_a_box_in_the_tab_has_the_focus`.
- **The pop-up is `#cal-pop`, outside `#panel`, and looking sends nothing** (2026-11-28; `calPopSync`, `calPopHtml`, `calPopPlace`, `calHover`, `calTap`, `calOpen`): its markup is set only when `calPopHtml`'s answer
  changed, so a redraw never rebuilds it under the pointer; it is placed inside the window less the tray (below its chip, else above it). Hover, pin, More, Less, a count's list, an event, the panel's Show more and fold,
  Esc and a click elsewhere send nothing but `GET /api/calendar` (no `GET /api/tasks/{id}`, which stamps `neighbours_seen_at`, and no `taskOpened`); only Done (`act`), a plan picked or dropped (`stagePlan`) and
  Open (`jumpTo` on a desktop, `openTask` on a phone) act, through what the page already has. Everything someone else wrote in it goes through `esc`, an `aria-label` through `setAttribute`. Tests:
  `::test_a_look_sends_nothing_but_the_calendar_read`, `::test_the_popup_rows_in_order`, `::test_done_move_and_open`, `::test_hostile_text_in_the_popup`, `::test_the_popup_stays_above_the_tray`.
- **Only a planned chip and a panel line drag, never on a phone, a touch screen or in Year** (2026-11-28; `calDraggable`, `calChipWire`, `calDropWire`, `calDrop`, `calDragDone`): a drop on a day is
  `stagePlan(id, day)` (a past day: the page's `PLAN_WORD.past` as a toast, nothing staged), a planned chip dropped on the panel is `stagePlan(id, null)`, a drop where the task already is stages nothing, a drop
  back on the server's own plan day takes the staged plan out with `unstage`. A drag's flag is cleared by the document `dragend` and `drop` listeners and by the next pointer over a chip (a redraw can remove the source
  node, which then never bubbles its `dragend`). Tests: `::test_drop_stages_a_plan_and_refuses_a_past_day`, `::test_the_double_click_key_the_label_esc_in_the_picker_and_a_lost_dragend`.
- **The phone's bottom bar joins the one-thing rule with plain selectors** (2026-11-28; `calBottomHtml`, `.calbottom`, `.cal.hasbar`): `body.kb-open .calbottom, body.tray-on .calbottom, body.sheet-on .calbottom
  { display: none; }`, and the tab's padding stands only under a drawn bar. `tests/test_assist_page.py::test_nothing_of_the_voice_sits_at_the_bottom_of_a_phone` compares every bottom-rule line with 8fb301c;
  it gained ONE named, dated allowance for lines whose every selector ends in `.calbottom` (checked to still fail on any other added line). An attribute-selector form passed the pin but hid the bar from the grep
  this very convention relies on, so it was not kept. Test: `tests/test_calendar_page.py::test_the_phone_bar_joins_the_bottom_rules_with_plain_selectors`.
- **The keys on the tab** (2026-11-28; `calKey`): only with `ui.tab === 'calendar'`, no page, card or sheet open, no Ctrl, Meta or Alt, and the target not an input, select or textarea: ← → move, Home is Today
  (`t` is a row key), 1 to 5 choose the zoom, Esc closes the pop-up (also from its picker's date box, by a capture-phase listener on the host). Test: `::test_the_keys`.
- **Where a due date or a reminder is drawn depends on its hour** (2026-11-28, after the lead's look; `calHours`, `calStripHtml`, `calLineHtml`): a due date with a time, or a reminder, outside 07:00 to 21:00 is a line
  of the "all day" strip with its time; only an event outside those hours widens the hour grid. In Month a due chip never shows its time (it is in its `title`). On the Calendar tab the Top rail is not drawn (a CSS
  rule keyed on `#panel .cal` inside an `@supports selector(main:has(...))` block; the tab's side panel must stay inside `.cal`). Year keeps its own remembered pills (`cal.yearPills`). Tests:
  `::test_the_hour_grid_spans_seven_to_nine_and_widens`, `::test_a_timed_due_or_reminder_outside_the_hours_is_in_the_strip`, `::test_the_month_grid`, `::test_the_top_rail_is_not_drawn_on_the_calendar_tab`,
  `::test_the_year`.
- **A timed event is a block on its start day and a strip line on every later day it covers** (2026-11-28, the stage's fix pass; `calTimed`, `calHours`, `calStripHtml`, `calGridHtml`, `calLineHtml`, `calPopHtml`): only
  an event `calTimed` answers true for (not all-day, a start, `part` neither "middle" nor "end") is a block or widens the grid; a later day's item is a line of the "all day" strip, counted in its cap and following
  the Events pill like any line, its title alone on a middle day and with `CAL_WORD.untilAt` ("until HH:MM", from the item's `to`) at the right on the end day; Month and the phone's lists draw the same line; the
  pop-up says the event's true start and end (`CAL_WORD.eventSpan`, from `starts` / `ends`) whichever day's line opened it. Tests: `tests/test_calendar_page.py::test_a_timed_event_past_midnight_is_a_block_on_its_start_day_and_a_strip_line_after`,
  `::test_the_counts_count_an_event_on_each_day_it_covers`.
- **The panel says "Drag one onto a day." only where dragging is on** (2026-11-28, the stage's fix pass; `calSideHtml`): with `opts.drag` off (a touch screen wider than 700 px) its sub-line is
  `CAL_WORD.sideSubPhone`, the words of the phone's sheet. Test: `::test_a_touch_screen_wider_than_a_phone_says_tap_not_drag`.
- **A phone's day with nothing at a set hour draws no hour grid** (2026-11-28, the lead's ruling from the look; `calGridItems`, `calWeekHtml` with `opts.dayView` and `opts.phone`, `calSelHtml`): in the phone's Day and
  under its Week's selected day, when `calGridItems` (the blocks, timed due dates and reminders the grid would draw) is 0, one muted line `CAL_WORD.noHours` ("Nothing at a set hour.", `.calnohours`) stands in the
  grid's place; the strip and the cards are drawn as before; a desktop always draws the grid. `renderCalendar` passes `phone` in the views' options. Test:
  `::test_a_phone_day_with_nothing_at_a_set_hour_draws_no_grid`.
- **The Calendar tab is the second tab and the header shows no date** (2026-11-29, the calendar's Edit menu and Talk; `index.html`, `api.PAGE_TABS`, `TABS`): Today, Calendar, Review, Chat, Search, Timeline, Projects, Stats, Log,
  Settings; the `today-label` element and the line of `app.js` that filled it are gone. Tests: `tests/test_calendar_more_page.py::test_the_tabs_are_today_calendar_review`, `::test_the_header_has_no_date`; the tests that
  stated the old order moved on purpose (`tests/test_settings_nav.py`, `tests/test_calendar_page.py`).
- **A day's lines are named due dates, plans, events, finished, created, and the overflow is typed** (2026-11-29; `calLines`, `calCut`, `calOverflowHtml`, `calStripHtml`, `calCellHtml`): `calCut` answers `hidden`
  `{due, planned, events, rest}` (`rest`: finished, created and the strip's reminders) beside `more`, the total, and `hiddenHard` (true when a cut due date is hard). A cell or a strip draws one button per non-zero entry in that
  order: "+N due", "+N planned", "+N events" ("+1 event") carry `data-cal-count="<kind>:<day>"` and list EVERY item of that kind that day in the pop-up frame, as a count does, and "+N more" carries `data-cal-more` and opens the
  Day view. The strip keeps its reminders after the due dates. Tests: `tests/test_calendar_more_page.py::test_lines_name_due_and_plans_before_events`, `::test_the_cap_reports_what_it_hid_by_kind`,
  `::test_a_cell_draws_a_typed_overflow_each_with_its_click`, `::test_the_strip_orders_and_counts_the_same`, `::test_day_views_strip_is_as_before`.
- **The pop-up's buttons are Done, Edit, Move plan… / Plan for…, Open; Edit opens a menu** (2026-11-29; `calButtonsHtml`, `calMenuHtml`, `calMenuDo`, `calPopStagedHtml`, `calTaskNow`; `.calpmenu`, `.calpmi`, `.calpst`): the menu
  (Due date…, Reminder…, Pin to Top / Unpin, Snooze to tomorrow, Drop; `data-cal-m`) is a plain group of buttons under the buttons, `aria-expanded` on Edit, no `role="menu"` (the page has no arrow-key handling to promise). Drop goes as
  Done does; Pin and Snooze leave the pop-up open and show a line "Pin to Top · staged" or "Snoozed until {day} · staged"; a task staged done or dropped has no Done, no Edit and plain rows. `calTaskNow` lays the page's staged due
  date, reminder, pin and snooze over the pop-up and the cards at once (a value of any other shape lays nothing; a staged reminder's line is built from its fields, never from the entry's label). The Due and Reminder values are
  buttons (`.calvbtn`, not `calrowbtn`: an older pin forbids `calrow`); an open task with no due date has a row "Add a due date" and one with no waiting reminder "Add a reminder". Day view's cards share the buttons, their menu is
  `cal.cardMenu` (one at a time). Tests: `tests/test_calendar_edit_page.py::test_an_open_tasks_buttons_are_done_edit_plan_open`, `::test_edit_opens_the_five_item_menu_and_unpin_when_pinned`,
  `::test_due_and_reminder_rows_are_buttons_and_an_undated_task_offers_to_add`, `::test_drop_goes_like_done_pin_and_snooze_stay`, `::test_a_closed_or_gone_task_has_no_edit`, `::test_a_day_card_gains_edit`,
  `::test_every_task_string_is_escaped`; `tests/test_calendar_page.py::test_the_popup_rows_in_order` moved on purpose (the bare task now has due, created, planned, reminder rows).
- **A form is kept where it was opened, one at a time, and what is typed survives** (2026-11-29; `calFormOpen`, `calFormShut`, `calFormAt`, `cal.formIn`, `calDueFormHtml`, `calRemFormHtml`, `stageReminder(id, root)`,
  `calFormKeep`, `calFormPut`, `calPopSync`): the plan picker, the due form and the reminder form are one set; opening one closes the others and pins the pop-up. `cal.formIn` records `{kind, id, inPop}` for the form
  opened, and `calFormAt(kind, id)` answers `'pop'` or `'card'`, so a Day card's form stays the card's when a pop-up opens for the same task, and the pop-up's closing shuts only its own. `stageReminder` takes the root its Add was
  pressed in and reads that root's own `[data-rem-form]` (two drawn at once made it read the wrong one). The due form reuses `wireDue`, `softHardHtml` and `stageDue`, so only a pressed Soft or Hard is sent; the reminder form
  reuses `wireReminders`. While a form is open `ui.dueOpen` / `ui.remOpen` make `typingNow()` and `domHoldsTyping()` true, so an answer or a tray answer redraws the tab in place (`calRedraw` around `calFormKeep` /
  `calFormPut`, which keep the typed date, when, repeat, label, the focus and the caret) and the pop-up's markup is set only when `calPopHtml`'s answer changed. A card's form and menu are shut when the span, the zoom or a pill
  moves, when a KEY moves the view (the arrows, Home, 1 to 5: `calKey` calls `calCardShut()` beside `calPopDrop()`, as the click's `away` does; otherwise `ui.dueOpen` / `cal.formIn` stayed set with no form drawn and the page held its
  redraws until he left the tab; test `tests/test_calendar_edit_page.py::test_a_key_that_moves_the_view_shuts_a_cards_open_form`) and when its task is done or dropped; no form is drawn under a gone task; a keyed menu item takes the focus into its form and Escape closes the menu before the pop-up. A card's form left on another tab is closed by the
  first `calPopSync` after the tab is left, so it cannot hold Today's redraws. `render()` is not edited. Tests: `tests/test_calendar_edit_page.py::test_one_form_at_a_time_and_it_pins`,
  `::test_the_due_form_sends_only_a_pressed_soft_or_hard`, `::test_the_reminder_form_starts_on_the_pop_ups_day`, `::test_what_is_typed_survives_an_answer`,
  `::test_a_cards_form_stays_the_cards_when_its_pop_up_opens_and_add_reads_its_own_form`, `::test_a_hover_pop_ups_close_leaves_the_cards_form_and_its_hold`, `::test_moving_the_span_shuts_a_cards_form_and_menu`,
  `::test_a_gone_task_draws_no_form_under_its_card`, `::test_a_keyed_menu_item_takes_the_focus_into_its_form_and_escape_closes_the_menu_first`, `::test_the_new_words_and_code_pass_the_forbidden_words`.
- **A click on a day's own space selects it, on a desktop only** (2026-11-29; `cal.pick`, `calPickHtml`, `calPickDay`, `.calpick`, `.calwhd`, `.picked`): a Month cell, a Week or 3 days header (a `.calwhd` wrapper holding the select
  button and the unchanged `data-cal-goday` Day button) and a strip each hold a `.calpick` button laid under the day's lines, so a chip, a count, the number and an overflow keep their clicks (a full Month cell is then selected by the
  space beside its number or under its lines: OPEN_POINTS); it is ringed and `aria-pressed`, a second click lets it go, it is forgotten outside the span (`renderCalendar`), and it sends nothing. Which click wins: the day's number
  opens the Day view; a pinned pop-up's closing click (`calDocClick`, after `calPickDay`) closes the pop-up and selects nothing; a hover pop-up goes and the day is selected. Year draws no select button and sends no day. Tests:
  `tests/test_calendar_talk_page.py::test_a_click_selects_a_day_and_a_second_lets_it_go`, `::test_selecting_leaves_the_pop_up_the_hover_and_the_drag_as_they_were`, `::test_the_selected_day_is_forgotten_outside_the_span`.
- **The screen the calendar sends and the task Talk takes** (2026-11-29; `calScreen`, `calTalkTask`): `calScreen()` answers `undefined` unless the Calendar tab is in front with no task page (`ui.page`) and no card (`ui.card`) over it
  and the answer held is the one for the span the tab asks (`cal.key`), else `{from, to, day}` with `day` the first inside the span of the selected day (`cal.pick`, in Month, Week and 3 days only; on a phone's Month and Week the day
  drawn selected: `cal.sel`, else today, else the span's first day), a pinned pop-up's day, Day view's day, else null. `calTalkTask()` is the pinned pop-up's task while it is open and open (a finished task's pop-up brings none), else
  null. Tests: `tests/test_calendar_talk_page.py::test_a_turn_from_calendar_carries_the_screen`, `::test_talk_brings_the_pinned_pop_ups_task_into_focus_and_no_row_left_open_elsewhere`.
- **The controller's three edits for the Calendar tab are three `EQUIVALENT` entries** (2026-11-29; `tests/test_aloud_page_parity.py`, "Talk's tabs without calendar", "Talk's start on Calendar takes a row left open elsewhere",
  "a say sends no screen from Calendar"): `ALOUD_TALK_TABS` is `['today', 'calendar', 'timeline', 'projects', 'search', 'review', 'stats']`, with `'calendar'` SECOND and not last because the Stats entry's anchor is
  `'search', 'review', 'stats'];`; `aloudTalk` takes `task = calTalkTask()` on the Calendar tab and a row left open elsewhere is not taken (as on Stats); and `aloudSend` adds one line, after the `released` line,
  `if (aloudMode() === 'assist' && aloudWhere().tab === 'calendar') body = Object.assign({}, body, { screen: calScreen() });`, GUARDED by Assist mode and the Calendar tab because the harnesses of `tests/test_aloud_page.py`,
  `tests/test_assist_page.py` and the parity runs cut only the `aloud…` functions (an unguarded `calScreen()` is a ReferenceError there) and because it makes "every Review aloud turn is as before" true by construction; the line is NOT
  inside the `JSON.stringify(...)` text, which is a DRIFT anchor ("the page token sent on a say"). `JSON.stringify` drops an `undefined` screen, so a turn from any other tab is byte for byte as before. No Review aloud script visits
  the Calendar tab or presses Talk there, so the differential cannot see these lines; the tests that run them are `tests/test_calendar_talk_page.py::test_talk_and_the_stack_are_drawn_on_calendar`,
  `::test_talk_brings_the_pinned_pop_ups_task_into_focus_and_no_row_left_open_elsewhere`, `::test_a_turn_from_calendar_carries_the_screen`, `::test_a_turn_from_any_other_tab_is_byte_for_byte_as_before`,
  `::test_the_new_page_code_names_nothing_of_the_voice_controller`. Every other new function is outside the controller, each under its own `// ` line, none reading `aloud.`.
- **"Not on a day yet" folds while a session talks** (2026-11-29; `calTalking`, `calTalkSeen`, `cal.talkFold`, `cal.talkOn`, `calSideHtml`): `calTalking()` reads the body's class `assist-on`; a `MutationObserver` registered at load
  calls `calTalkSeen`, which draws the tab again when the talking began or ended. While talking the panel is folded unless he unfolded it during the session (`cal.talkFold`, never saved); when the session ends `talkFold` is forgotten
  and his own fold (`cal.fold`, saved) comes back. Test: `tests/test_calendar_talk_page.py::test_the_panel_folds_while_a_session_talks_and_comes_back`.
- **Talk's column on the Calendar tab is given in CSS and the tray's redraw asks the calendar** (2026-11-29; `app.css` inside the `@supports selector(main:has(#panel .cal))` block; `trayRedraw`, `calRedraw`): the tab's own
  one-column rule (specificity 1,1,1) outweighs `body.assist-on main`, so the block gives the stack its 340 px column beside the calendar from 1280 px and puts it above the calendar in one column from 861 to 1279 px (the count of
  the calendar's layout rules moved on purpose). `trayRedraw` draws only the tray while a box elsewhere holds the page (Talk's typed box), so a change the voice staged was not drawn on the Calendar tab; it now calls `calRedraw()`
  when the tray changed (guarded by `typeof calRedraw === 'function'`), which redraws in place and keeps what is typed. Tests: `tests/test_calendar_talk_page.py::test_a_change_staged_while_a_box_elsewhere_holds_the_page_is_drawn_on_the_calendar`,
  `tests/test_calendar_page.py::test_the_top_rail_is_not_drawn_on_the_calendar_tab`.
- **A suggested link's question stands above the note box and the decisions; Link… is a toggle, not a press** (2026-11-29; `app.js` `LINK_WORD`, `LINK_WAYS`, `linkSuggestionsHtml`, `linkWaiting`, `linkStagedHtml`,
  `linkUnstage`, `linkWaysOpen`, `linkWaysToggle`, `linkWaysReveal`, `linkAnswered`, `taskItemHtml`; `app.css` `.lq`, `.lqways`): one block per unanswered suggestion, drawn on the line with `recHtml`. Kind `any`: "Is this task
  linked to T?" with Link… (`data-lways`, `aria-expanded`, no `data-opt`, so nothing is sent and the settle guard does not hold it) and Not related; Link… opens the five ways, which are ordinary `[data-opt]` with the server's ids
  and words. `ui.lWays` holds one open slot, closed when another item is drawn (as `fKinds`); `reviewRun` returns without sending for `link:<E>` on kind `any`, and on a phone opening scrolls the ways above the fixed bar.
  A known kind keeps full sentences with Link (`link:<E>`) and Not related; the `same_as` block is as before. An answered suggestion draws "Staged: Task-N <row label>" with Remove (`data-lunstage`, through `discardStaged`)
  in the question's place, on either task's card. Tests: `tests/test_link_question_page.py::test_the_block_stands_above_the_decisions`, `::test_a_kind_any_block_offers_link_and_not_related_and_link_opens_the_ways`,
  `::test_a_way_sends_its_id_and_is_held_by_the_settle_guard`, `::test_two_blocks_toggle_alone`, `::test_the_other_tasks_card_shows_the_staged_link`, `::test_opening_the_ways_reveals_them_on_a_phone_and_closing_does_not`,
  `::test_a_same_as_block_is_todays`.
- **Keep on a card with an unanswered suggested link says so, and a card without one is drawn as before** (2026-11-29; for a link of no known kind the words changed 2026-12-11, below, and these became `keepHelpWaits`, `keptWaits`, `keepLineWaits`; `LINK_WORD.keepHelp`, `kept`, `settled`, `keepLine`, `decideOn`'s optional `o.said(r)`, `reviewRun`): the help
  line's Keep sentence and the Keep toast change only when the card holds an unanswered suggestion (`linkWaiting(item)`, since 2026-12-11 `linkKeepCase(item)`); a link answer that settles both cards toasts `LINK_WORD.settled`. A card with no suggestion differs from before by one run of whitespace
  between two elements only (the old template line moved), which the byte comparison ignores. New words are in `LINK_WORD` and equal `review_pass.WORDS`. Tests: `tests/test_link_question_page.py::test_the_help_line_changes_only_on_a_card_with_an_unanswered_suggestion`,
  `::test_keep_and_a_settling_link_toast_the_new_words`, `::test_a_card_without_a_suggestion_is_drawn_as_before`, `::test_the_words_are_the_servers_and_pass_the_forbidden_lists`, `::test_the_new_code_names_nothing_of_the_voice_controller`.
- **After a link answer or Remove reshapes the card in front, its options are held as the settle guard holds them** (2026-11-29; `app.js` `linkShift`, `linkShiftedAt`, `ui.lShift`, `reviewRun`, `linkUnstage`,
  `linkStagedHtml`, `LINK_WORD.staging`, `wire()`): a link answer (`link`, `step`, `has_step`, `waits`, `frees`, `same`, `merge`, `not_related` with its evidence id) or Remove collapses the question block to its staged line,
  or the staged line back to the question, on the SAME item, so `rp.drawnAt` does not move while Done / Keep / Later / Drop move up under the pointer on desktop (about 200 px with the ways open), and a quick second
  click staged a decision nobody chose. `linkShift(key)` stamps `ui.lShift = {key, at}`; `linkShiftedAt()` gives that time only while its key is the item in front. The settle guard's `[data-opt]` line in `wire()` is pinned
  word for word by `tests/test_review_page.py` and `tests/test_followups_tag_page.py`, so it is not edited: the line after it wraps each `.review .card [data-opt]` handler and drops a press for `RV_SETTLE_MS` (400 ms) after
  the stamp, with the settle guard's exceptions (`rvSettles`: the moves, the list, "Show how it would be read"). Link… (`data-lways`) and Remove (`data-lunstage`) are not `[data-opt]` and are never held. While the answer
  is on its way the staged line is "Staged · staging…" with no label and no Remove (the page's provisional row is not the server's). Tests: `tests/test_link_question_page.py::test_a_double_click_after_a_link_answer_never_lands_on_a_decision`,
  `::test_the_staged_line_says_nothing_of_a_row_still_on_its_way`.
- **Every suggested link block has Open: the other task's details drawn under the block, read with `peek`, read only** (2026-12-11, the owner's
  request; `LINK_WORD.open`, `hide`, `openName`, `hideName`, `loading`, `failed`, `linkTaskButton`, `linkTaskOpen`, `linkTaskToggle`, `linkTaskHtml`,
  `ui.lTask`, the `[data-ltask]` line in `wire()`; `app.css` `.lqopen`, `.lqtask`): kind `any`, `part_of`, `waits_on` and `same_as` alike. It reuses the
  follow-up card's "Show the task" (`followTaskToggle` / `followTaskHtml`): the task read through `loadDetail(id, undefined, true)`, i.e.
  `GET /api/tasks/<id>?peek=1`, so looking never stamps `neighbours_seen_at` and never takes a "linked task changed" item off Review; then the opened
  task's own functions draw it (`whereHtml`, `detailAsyncHtml(id, true)`, `factsHtml`, `historyHtml`) with every control that writes cut out (History's
  Undo and Earlier, Linked tasks' Remove), and without `data-dlinks` / `data-dhist` / `data-fdetail`, so `swapDetail` never redraws it with them. Not a
  navigation: the pass does not move, the tray is untouched and the note stays in `ui.rvNotes`; a Task-N inside still opens as anywhere. A `<button>`
  with `aria-expanded` and an accessible name by number only ("Open Task-34" / "Hide Task-34"; the name may be a stranger's words); no `data-opt`, so
  it is no Review option, Review aloud does not count it and the settle guard does not hold it (`RV_FREE` unchanged: looking does no harm, as Link…
  and "Show the task"); but it reshapes the card in front, so it stamps `linkShift` and the card's decisions are held 400 ms after it, as after a
  link answer. One open per item in front (`rp.drawnAt`), as `ui.lWays`. At a phone's width Open takes the answers' second line whole
  (`.lqtop .lqopen { grid-column: 1 / -1 }`); the task's text is never cut short there (`.lqtask p.ctx`). Tests:
  `tests/test_link_question_page.py::test_every_block_has_an_open_button_that_names_the_other_task`,
  `::test_open_reads_the_task_with_peek_and_draws_it_read_only_in_the_card`, `::test_open_is_wired_outside_the_review_options_and_the_guard_is_unchanged`,
  `::test_the_css_lays_out_open_and_the_task`; `::test_a_same_as_block_is_todays` moved on purpose (the block gains Open before its why).
- **Keep on a card with a suggested link of no known kind leaves the two unlinked, and the page says so; a known kind still waits** (2026-12-11;
  the server's rule now stages, beside the Keep, `e:<E>` judge_evidence dismissed "not linked to Task-N" for each suggestion of no known kind (`any`,
  `review_decide.KEEP_SETTLES`) shown that the tray does not answer; a `part_of`, `waits_on` or `same_as` one gets nothing and still waits, because
  Review's protected recording holds a Keep on a `part_of` suggestion; `LINK_WORD.keepLine`, `keepHelp`, `kept`, `keepLineWaits`, `keepHelpWaits`,
  `keptWaits`, `keptRow`, `linkKeepCase`, `keepLinkProv`, `reviewRun`, `taskItemHtml`): `linkKeepCase(item)` says which case the card's unanswered
  suggestions are in (`any`, `known`, or both). Of no known kind: "Keep leaves them unlinked and does not ask again; you can still link them by hand."
  under the blocks, "Keep = no change; this card has a suggested link, and Keep leaves the two tasks unlinked and does not ask again." in the help
  line, and the toast (when the server says nothing) "Kept · left unlinked, and the suggested link is not asked again". Of a known kind, the old words
  verbatim under names of their own: "Keep leaves this question open: the card comes back until it is answered.", "Keep = no change; this card has a
  suggested link, and Keep leaves it waiting: the card comes back until you answer it.", "Kept · the suggested link still waits, so this card comes
  back after Apply". Both on one card: both lines under the blocks (the no-known-kind one first), and the known kind's help line and toast, since
  that card does come back. Keep's press draws the rows of the no-known-kind suggestions at the click (`keepLinkProv`, provisional, "Staged ·
  staging…" on that block until the server's rows replace them), then the block reads "Staged: Task-12 not linked to Task-34" with Remove (Remove
  takes only that row: the Keep stays and the question comes back); nothing says "Not related". `keptRow` equals the server's `LABELS["not_linked"]`
  with the number. The suggested answer (`recRun`) and Keep all draw no such rows (the server's tray answer brings them if its rule stages them).
  Tests: `tests/test_link_question_page.py::test_keep_stages_the_leave_unlinked_rows_at_the_click_and_the_staged_line_reads_them` (only `any`, only a
  known kind, both), `::test_the_help_line_changes_only_on_a_card_with_an_unanswered_suggestion`, `::test_keep_and_a_settling_link_toast_the_new_words`,
  `::test_two_blocks_toggle_alone` (both lines, in order), `::test_the_new_words_pass_the_forbidden_lists`; `KEEP_LINE`, `HELP_NEW`, `KEPT` moved on
  purpose and `KEEP_LINE_WAITS`, `HELP_WAITS`, `KEPT_WAITS` hold the old words.
- **Settings → Notifications is this device's switch, the devices list and the icon's count; nothing names ntfy** (2026-12-11, ntfy removed;
  `renderSettings`, `pushDeviceHtml`, `pushDevicesHtml`, `reviewPushOn`): the section draws this device's subscription ("Notifications are on for this
  device." with Send a test and Turn off), "Devices with notifications on" and `notify.app.badge`; the "Send reminders to" select
  (`notify.provider`), the "ntfy push" switch with its topic and the hint "Reminders go to ntfy only at the moment …" are gone. The review time
  stays in its own row above. `reviewPushOn` (the header's "Review at" pill, `#remind`) depends only on a device existing (`pushInfo.devices`), and
  `pushInfo` no longer carries `provider`. The two removed lines of `renderSettings` are declared in `tests/test_aloud_page_parity.py` `GLUE_EDITS`'
  `renderSettings` entry, with their reason (they read only Settings keys and name no part of the controller). Tests:
  `tests/test_settings_nav.py::test_settings_comes_in_its_sections_with_every_control_kept` (its section check now names `notify.app.badge`),
  `tests/test_aloud_page_parity.py`.
