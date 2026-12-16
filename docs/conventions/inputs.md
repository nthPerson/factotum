# Conventions: Inputs and automations (mail, Canvas, Plaud, Slack, the planner, the summary, ripples, filing, links and suggestions, Notion)

Moved whole from `CLAUDE.md` on 2026-11-26 (nothing reworded). Read this file before touching this area; each bullet names the
code and, where one exists, the test that pins it. The always-loaded rules are in `CLAUDE.md`; the other areas are beside this file.

- **Notion property names come from config** (`sinks.notion_tasks_mirror.properties`). A renamed
  Notion column is a YAML edit. The importer and the mirror both read that map.
- **Filters in the Notion REST import**: `fetch_all` tries the 2025-09 data-source endpoint,
  then the older database endpoint. Keep both until the older one is gone.
- **Notion's Task ID is Notion's counter** (2026-11-02): the mirror cannot set a `unique_id`; it only
  matches Factotum's id because creates are pushed in id order and nothing else creates rows there.
- **A `plaud_note` link is not always a Notion page id** (2026-11-02): the import stored the note
  page's id under that kind, but sync-file stores the Plaud recording id (`of_<hex>`) there. The
  mirror put one in the Notes relation and Notion refused the whole row (404 "Could not find page"
  on Task-395..397). `notion_mirror.note_ids` only takes a bare 32-hex id; `mirror --task` re-pushes.
- **A `slack_mention` never proves a planner proposal** (2026-11-02): anyone in a workspace can
  write "Task-42 is done". `planner.NON_PROVING` stages such a proposal for Review; and its link is
  `slack_message`, never `mail_thread` (the mail sweep polls those through Mailbird).
- **The mail sweep keeps one watermark per folder** (2026-11-04): `state.mail_sweep.last_at.<address>.inbox|sent`
  (the bare key is the old shared one, still read as a starting point); with one shared mark a sent
  message that reached Mailbird after a newer Inbox conversation was swept was skipped for good.
- **Mailbird writes people as `{email, displayName}`** (2026-11-05), never `{address, name}`. The
  mail sweep read the second shape for a week and saw no sender on any real message: no waiting
  flip, no close on a sent mail, no sent-mail watch and no deny rule had ever fired, and nothing
  failed (the live `evidence` table simply had none of those kinds). `mail_sweep._person` takes both;
  `tests/test_phase4.py::_msg` builds the real one. Check a new integration's fake against one live
  response (keys only) before trusting a green suite.
- **A sent mail closes a task only as a reply in the thread the task follows** (2026-11-05):
  `mail_sweep.REPLY_RE` (reply / respond / answer / get back) AND `(task, conversation)` in the links
  that existed before the pass. Everything else to a counterpart is `sent_to_counterpart` evidence
  with the text, for the planner. Do not widen the verb list or link threads by address alone: that
  is what would have closed three tasks on one unrelated mail. A `watch_sent` is the explicit version.
- **A waiting task flips only on a NEW message from the address** (2026-11-05): `_waiting_match` gets
  the messages after the watermark that the owner did not write. A display-name match is whole words,
  and only a hint (no link, no `matched`).
- **The mail sweep commits before every Mailbird call** (`mb()` inside `sweep`): never call
  `client.call` there directly, or the write lock is held across the network again.
- **When the candidate cap leaves mail behind, the Inbox watermark stays** (2026-11-05): `candidate`
  returns False only for that; a new early `return` in it must return True, or the watermark freezes.
- **Mailbird: an attachment's name is `fileName`, a conversation row's `lastMessageId` is not always
  its last message** (checked live 2026-11-05). Fetch a message by its own `id`.
- **A mail suggestion is a card, never a task** (2026-11-05): `mail_triage.apply` only inserts
  `proposal` evidence and judges `mail_new` rows. The model supplies no address (`counterpart` is
  Mailbird's sender) and can name only evidence from the batch it was shown. The planner must keep
  excluding `mail_new` (two readers would judge the same mail twice).
- **Text written by strangers goes through bounded patterns** (2026-11-05): `mail_sweep.clean_body`
  caps what it reads and bounds every quantifier; an exception there is a note, never a failed sweep.
- **The API never sweeps or runs the planner itself** (2026-11-04): the Today tab's Refresh stores
  `state.refresh.requested` and wakes the scheduler (`app.state.scheduler.wake()`), which is the one
  thread that sweeps. `serve --no-scheduler` has no `app.state.scheduler`; the route answers 409.
- **"Stale" for the Today summary is Python's call** (`summary.stale`), on a fingerprint of the rows
  the summary is about plus the urgent set; a new field that should invalidate a summary goes in
  `summary.FP`. The automatic rewrite (`summary.run`) must never write anything but `state.summary`.
  `summary.store` is given the bundle's snapshot (`b["snap"]`), never the live rows: a run takes
  seconds to minutes, and a row closed meanwhile would otherwise be forgotten, not flagged.
- **`scoring.score` is called only by `relations.scored` / `relations.score_one`** (2026-11-10), and
  lifecycle callers pass `relations.annotate`d rows (`test_only_relations_calls_scoring_score`,
  `test_every_surface_reads_annotated_rows`). A new reader that skips it ranks and fades without links,
  silently.
- **`relations` direction** (2026-11-10): `src part_of dst` (dst is the goal), `src waits_on dst`,
  `src same_as dst` (src was merged into dst). Soft-deleted, never DELETE.
- **What lands on a merged duplicate goes to its survivor in three ways only** (2026-11-10): a
  sync-file mention, a sync-file instruction, a Canvas close or due move. Fields are never copied (the merge
  itself gives the survivor only a due date (copied) and a sent-mail watch (moved), each when it has none: review 2026-11-11), and a
  merge writes no mention.
- **A reopened duplicate is its own task again** (review 2026-11-11): `reopen` removes its outgoing
  `same_as` in the batch (`batches._unmerge`), and `relations.survivor` hops only from a closed row; with
  the row left active, a recording saying "Task-1 is done" closed Task-2. A re-synced merged create
  lends the survivor no `calendar_event`.
- **`link_suggestion` evidence is not the planner's** (2026-11-10): excluded like `mail_new`, and not a
  card's `evidence`. A judged pair is never suggested again.
- **The summary fingerprint grew a sixth field** (2026-11-10, `waits_on_open`); `stale` compares a
  stored fingerprint on its own length, so old summaries are not all stale at once.
- **A ripple writes only `context`, through `batches.apply` with source `ripple`** (2026-11-11); anything
  else it proposes is `proposal` evidence with `account = 'ripple'`. A new thing a ripple may do goes
  through `clean_proposal`, never into the batch.
- **`ripple_queue` rows are deleted only with their `last_batch_id`** (2026-11-11): a change made while a
  run is in flight must stay queued.
- **`batches.apply` returns `ripple_queued` and wakes the scheduler for an outcome** (2026-11-11) through
  `ripple.set_waker`; a second process (the stdio skill server) is picked up by the next tick.
- **The ripple reply is `{"ripples": [...]}` and a wrong shape applies nothing** (2026-11-11).
- **`claude.ripple.enabled` is not in `PAID_SWITCHES`** (2026-11-11): that tuple is also what
  `effective --as-before` flips. It is on when missing (`ON_WHEN_NEW`, 2026-11-11).
- **A ripple may drop words the owner wrote** (2026-11-11): the first real dry-run removed "in person" from
  a sibling's sentence while adding where things stand. The prompt says to keep the owner's sentences and
  never soften a requirement (`test_the_prompt_says_to_keep_what_the_owner_wrote`); the guard checks only
  links, `Task-N` and addresses, so History's Undo is the safety net. A text over `ripple.TEXT_CAP` (1500) is
  shown cut and is never rewritten (review 2026-11-11: the rewrite replaced the whole text with what was built
  from its first 1500 characters); its ripple is the dated note (`ripple.TOO_LONG`).
- **A ripple's note names the changed task the noted task is linked to** (2026-12-11; `ripple.apply`'s `heading`): "Ripple from Task-N" names
  the first task of the run's `from` that the noted task is one link away from by `_neighbour_links` (another step of the changed task's goal
  included), else the run's first. It named the run's first changed task for every note, so a task linked only to the second read "Ripple from
  Task-<first>" and the text detector suggested a link nobody made. The batch's `cause` (`from`, …), the run's log line and `since` are about the
  whole run and unchanged; what a card says of the run is the next bullet. Test: `tests/test_stage5_run.py::test_a_note_names_the_changed_task_it_is_linked_to`.
- **A card a ripple changed names the changed tasks its task is linked to** (2026-12-11, at the owner's order; `relations.annotate`'s
  `changed.by` through `_cause_from` and `relations.one_link_away`; `ripple.since`'s `by`): Review's "A linked task changed (Task-N)" names the
  first task of the cause's `from` the card's task is one link away from, and "Since you last looked" lists only those tasks, both by the
  links as they are when the card is read (so a card made before the fix is right too); when none is linked now, the run's first and the
  whole run, as before. Both named the run's first changed task for every card. The batch's `cause` is not changed and nothing is stored.
  `one_link_away` reads the links `annotate` already holds and must name the same tasks as `ripple._neighbour_links`. Tests:
  `tests/test_stage4_derived.py::test_changed_names_the_changed_task_this_one_is_linked_to`,
  `::test_one_link_away_is_the_ripples_own_neighbourhood`, `tests/test_stage5.py::test_review_names_only_the_changed_tasks_the_card_is_linked_to`.
- **The text detector never reads a ripple's own note** (2026-12-11; `suggestions.refs_in`, `_RIPPLE_NOTE`, bounded, matched at the start of
  the casefolded line): a dated "YYYY-MM-DD: Ripple from Task-N" line, with a reason, none, or `ripple.WITHHELD`, yields no reference, neither the
  heading's task nor any task the model's reason names (a model wrote them, not the owner). An undated "ripple from Task-N" the owner typed, and
  every other line, is read as before. Tests: `tests/test_stage7_detect.py::test_a_ripples_own_note_is_not_read_as_the_owners_reference`,
  `::test_a_task_whose_text_holds_only_a_ripple_note_gets_no_suggestion`.
- **The trigger's subject prefix is a list, and a Plaud mail it passes over is logged** (2026-12-10): Plaud renamed its
  mail from `[Plaud-AutoFlow] …` to `[Plaud] …`, and the trigger passed eight recordings over in silence while the
  watermark moved on (they are never looked at again). `plaud.subject_prefixes` reads a string or a list, longest first,
  for the trigger and `strip_subject`; a mail from the authenticated sender with none of them is a `trigger:` line.
  Tests: `tests/test_phase3.py::test_trigger_takes_every_configured_subject_prefix_and_says_what_it_passes_over`,
  `::test_strip_subject_takes_a_string_or_a_list`.
- **A recording is looked for from the day its title names** (2026-12-10; `plaud.title_day`, `TITLE_DAY_REACH` = 7): Plaud
  mailed three 12-08 recordings on 12-10, outside the ±1-day window around the mail, and the keyword fallback picked
  other recordings. The window now starts the day before the title's leading MM-DD when that lies at most a week before
  the mail. Test: `tests/test_phase3.py::test_plaud_locates_a_recording_whose_mail_came_days_late`.
- **On the trigger's path the keyword fallback never takes a recording that is spoken for** (2026-12-11; `plaud.locate(cfg, subject, received_date,
  run_=…, taken=None)`, `sync_file.spoken_for`, `SEEN_TITLES_CAP` 2000, `sync_file.run(refuse_spoken_for=False)`): when no title matches exactly, the
  newest hit of the title's longest words is taken (that finds a recording Plaud renamed after mailing), and three late mails of 2026-12-10 took
  recordings other mails named that way. Now a fallback hit is refused when `taken(rec)` is true, and a keyword whose hits are all refused counts as
  no hit; an exact title match is never refused, and without `taken` `locate` is as before. `spoken_for(conn, cfg, subject)` builds the check: the
  recording's id is a `recordings.ref` or a `plaud_note` link's ref, or its name is exactly the title of ANOTHER mail in `trigger_seen` (the newest
  2000 subjects, stripped by `plaud.strip_subject`, case and runs of spaces ignored). Only the trigger's handler (`__main__._start_plaud_trigger`)
  passes `refuse_spoken_for=True`; the hand-run `sync-file --subject` is as before. Two limits are left (OPEN_POINTS): a mail later in the same pass
  is not yet in `trigger_seen`, and `recordings` is written when a recording is located, also when its sync then fails, so a renamed recording whose
  first sync failed is refused by a later fallback on the trigger's path (by hand it works). Tests: `tests/test_plaud_spoken_for.py`
  (`::test_the_late_mail_whose_neighbours_are_spoken_for_finds_nothing`, `::test_a_renamed_recording_nothing_else_names_is_still_found`,
  `::test_an_exact_title_is_found_even_when_held_and_named`, `::test_sync_file_run_without_the_flag_is_as_before`).
- **A push is not the trigger's queue either** (2026-11-18): the search right after Gmail's push often did not
  show the mail it announced, so most recordings were synced at the next unrelated mailbox event (4 to 22
  minutes late; one five hours late, by which time the recording was gone from Plaud). `PlaudTrigger.watch_once`
  looks after every idle, pushed or not, at most `LOOK_EVERY_S` apart, and `look` repeats until a pass starts
  nothing. Never make a look conditional on `idle_check`'s responses again.
- **`chat_threads.card_id` is a suggestion card's evidence id, `task_id` a task's** (2026-11-18): a `suggestion` thread has no `task_id`, and
  `place_thread` finds it only by `card_id`. A `search` or `suggestion` thread continued from the Chat tab gets no place text.
- **One card per unordered pair, ever** (2026-11-11): every stage 7 writer goes through `suggestions.suggest_pair`
  (`why_not`); `relations.suggest` is kind-level and is for the import only. A pair the owner dismissed, linked or
  unlinked is never suggested again.
- **Two Canvas rows are twins only when their names are one item's** (2026-11-11), and a row with several twin
  candidates keeps the one it shares a title word with, or none; a course week (Quiz 5, Discussion 5) is three items.
- **The daily cap lives in `relations.annotate`** (`shown_ids`, 2026-11-11): Review, badges, the brief and `task_get`
  read the same day's set; only `suggestions.session` writes it; a `filing` suggestion is exempt. A new reader of
  suggestions goes through `annotate`, never `pending_suggestions`, unless it judges them.
- **A suggestion's `why` never quotes task text** (2026-11-11): the owner's text may say "blocked".
- **A recording's stated link rides in its batch; a re-synced recording never re-adds a link for a pair with any
  `relations` row** (2026-11-11), and its inferred links are cards.
- **`filing` evidence is not the planner's and not a Review decision's** (2026-11-11), like `mail_new` and `link_suggestion`.
- **`claude.filing.enabled` is not in `PAID_SWITCHES`** (2026-11-11): that tuple builds `OLD_DEFAULTS`; a new paid
  switch that did not exist before 2026-11-10 stays out of it and gets its own default test.
- **Where Claude cannot run, ripples and filing wait quietly** (2026-11-11; on by default, so a new person's machine
  may have no `claude` program or no login): `runner.unavailable` tells those two causes from a run's own failure;
  `runner.note_unavailable` keeps `state.claude.unavailable` for Settings → Claude's sentence and lets one failed
  row a day per kind into the Log; the ripple group is set aside (the scheduler backs off an hour, no second row)
  and the filing queue is emptied. The next run that succeeds clears the note.
- **A tagging run stores only keys, for its own refs, from one origin** (2026-11-27, task stats 1b; `tagging.build_prompt`, `accept_reply`, `groups`):
  every task value is ONE JSON string on its line (`ripple._q`), the prompt is filled in one pass, refs are fresh four-hex tokens (never `Task-N`),
  counterpart, waiting-on, why-now, mail bodies, transcripts and other origins' tasks are never shown, and a reply's value is kept only as a key of an
  effective list (a name in another case is mapped to its key); a run holds one origin (a mixed run, by project, only on a request that says so). A
  failing group is split in halves with no attempt, one task alone counts an attempt and two set it aside, a run that answers none of several is
  split, never put back whole, and a task a successful run left out runs again alone and then counts `omitted`. Tests:
  `tests/test_tagging_run.py::test_a_planted_text_stores_only_keys` (adversarial), `::test_each_value_is_one_json_string_and_people_are_never_shown`,
  `::test_one_poisoned_task_among_twenty_ends_set_aside_alone`, `::test_an_unanswered_task_runs_again_alone_then_counts`,
  `::test_a_run_answering_nothing_of_several_is_split_not_put_back_whole`.
- **Arrival and its horizon are measured from when a task REACHED Factotum** (2026-11-27, the whole-stage review's F3; `tagging.wants`, `LINKED_AT`,
  `REACHED_SINCE`, `_reached`): a recording's task is inserted by `sync_file` through `upsert_task`, outside any batch, with the recording's own time as
  `created_at`, so for a task of source `Plaud` the time is its first `plaud_note` link when that is later; every other creator stamps `created_at`
  with the moment it arrived. One statement, no read of `changes`; the backfill and `older` are its complement. Test:
  `tests/test_tagging_queue.py::test_a_recordings_task_arrives_when_it_reached_factotum`.
- **The job tags only what arrived after its stamp, at most seven days ago, and commits every branch** (2026-11-27; `tagging.SINCE_KEY`, `_stamp`,
  `wants`, `due`, `scheduler._tags`): the first job with the switch on writes `MAX(id)` once and never again; an older untagged task above the stamp
  is returned as `older`, for a backfill by request, never run by the job; the scheduler asks `due` (reads only) first so an idle tick writes
  nothing, and the job leaves no transaction open. Tests: `tests/test_tagging_queue.py::test_nothing_older_than_the_stamp_is_tagged_without_a_request`,
  `::test_an_older_task_above_the_stamp_is_not_arrival`, `::test_the_job_commits_and_never_holds_the_write_lock`.
- **A paid run that is on by itself has a day's breaker and a day's ceiling** (2026-11-27, the lead's rulings at the Task 2 and Task 3 reviews;
  `tagging._rested`, `_gate`, `_row_cost`, `_stop_why`, `_finish`, `claude.tagging.day_failures` 3 and `day_usd` 0.50): the review found that with
  only an hourly cap a model returning a wrong shape cost two to seven dollars an ordinary day and up to about $21 at the cap, every day, with
  every arriving task set aside, and that a failing request could restart each day without end. Now three failed `tagging` runs in his day rest both
  queues until tomorrow; $0.50 of the day's arrival runs (a timeout or budget stop with no cost counted at the run's budget, and since 2026-12-11 a run
  a restart cut short, whose row's error starts `restart`, `claude/marks.py`, core.md; a request's rows,
  which start "By request: ", not counted) rests arrival alone; one `tags` Log row a day says the rest; a tapped request ends by itself on the
  day the breaker trips, past twice the estimate stored at the tap, or when a re-tag's list version moves. The worst unattended day is $0.50 plus one
  run ($0.65). A reply that answers no task is a failed run (`omitted`), and a failure where the model never answered (no cost, no usage, not a
  timeout or budget stop) counts no attempt on any task and puts the group back, so a usage limit costs nothing. A new scheduled paid run that
  starts without a tap needs the same two bounds. Tests: `tests/test_tagging_queue.py::test_three_failed_runs_rest_the_day_and_the_next_day_runs_again`,
  `::test_arrival_runs_rest_at_the_days_cost_while_a_request_still_runs`, `::test_a_timeout_row_with_no_cost_counts_at_the_budget`,
  `::test_a_run_that_never_answered_counts_nothing_and_three_rest_the_day`, `tests/test_tag_offers.py::test_a_failing_request_ends_on_the_day_its_runs_fail`,
  `::test_a_request_ends_past_twice_its_estimate`, `::test_a_retag_ends_when_its_list_changes`, `tests/test_tagging_run.py::test_a_reply_answering_nothing_is_a_failed_run`.
- **A suggested list entry passes `tagging.name_problem`, and only his accept adds one** (2026-11-27; `name_problem`, `note_suggestions`, `accept`,
  `PEOPLE_COMMON`): format, link, project, area, exists and person, one row per list and case-folded name, offered at three tasks from two origins;
  the accepted key is Python's slug of HIS words and his own wording passes the format rules and "exists" only. Tests:
  `tests/test_tagging_names.py::test_each_name_rule`, `::test_an_office_counterpart_lets_its_common_words_pass_and_not_a_surname`,
  `tests/test_tag_offers.py::test_accept_makes_the_key_from_his_words_and_tags_the_calling_tasks_with_no_run`.
- **A tap stores a request and wakes the scheduler; the API never runs Claude, and the estimate is the server's** (2026-11-27; `api._tag_request`,
  `tagging.request`, `tap_plan`, `estimate`, `EST_ONE`, `EST_TWENTY`, `EST_SEED` (now T1's measured figures, (0.03, 0.04), (0.05, 0.065), (0.05, 0.06)),
  `tagging.month`, `run_cents`, `rest_refusal`): a tap on a day the failure breaker tripped is 409 with the rest's own line and stores nothing
  (`tests/test_tag_offers.py::test_a_tap_on_a_day_the_breaker_tripped_is_refused_and_stores_nothing`); the three stop sentences are "Stopped: its runs
  failed today. Tap again to go on.", "Stopped: its runs came to more than twice the estimate. Tap again to go on." (the estimate's upper bound
  stored at the tap) and "Stopped: the list changed. Tap again for a new estimate." (a re-tag whose list's version moved); a reply that answers no
  task is a failed run, code `omitted`, which the breaker counts. `tag_checks` carries `type_asked` and `batch_id` and its reader skips a sitting whose
  batch was undone; an accept turns a retired key into its replacement; the command's `--backfill` and `--retag` stop at the failure breaker; the paid
  checks' refusal ends "If FACTOTUM_DB names your copy, unset it and name the copy with --db." (`tests/test_tag_check.py`,
  `tests/test_tag_offers.py::test_accept_maps_a_retired_key_to_its_replacement`, `::test_the_backfill_command_stops_at_the_days_failures`). One request at a time, 409 without a scheduler, a request's groups
  carry a label in `REQUEST_QUEUES`, a request runs whatever `claude.tagging.enabled` says, and a re-tag keeps its list in `GROUPS_KEY` entries so it
  never loops. Tests: `tests/test_tag_offers.py::test_the_routes_ask_the_scheduler_and_never_run`, `::test_a_request_runs_whatever_the_switch_says`,
  `::test_retag_takes_only_earlier_versions_of_model_lists`, `::test_the_estimates_and_counts`.

**Task stats stage 2: highlights** (2026-11-27; `factotum/highlights.py`, `prompts/highlight.md`, the run kind `highlight`; plan
`docs/superpowers/plans/2026-11-27-task-stats-stage-2.md`). One small run, no tools, drafts one sentence about a finished multi-step goal for the
public page; nothing is shown until the owner approves it.

- **What the prompt holds, and nothing else** (2026-11-27; `highlights.prompt_input`, `build_prompt`, the one placeholder `{{work}}` filled once by
  `prompts.fill` with `json.dumps` through `prompts.json_breaks`): the anchor project's PUBLIC name and description (never its internal name), the
  anchor's name, its month, its kinds and skills by public name, the names of its live counted steps whose own project is detail for EVERY
  audience of the draft, and the anchor's outcome only when the owner wrote it (the newest `outcome` change of a batch not undone, source not `chat`,
  `definitions.owner_batch == (True, False)`, equal to the task's current outcome). Never context, counterpart, waiting-on, why-now, links, evidence,
  mail, a recording, a mention or a card. Tests: `tests/test_highlights.py::test_the_input_holds_only_detail_steps`, `::test_outcome_only_when_the_owner_wrote_it`.
- **`text` is written by `highlights.approve` alone, and `approve` has one caller, its route** (2026-11-27; `api.stats_highlights_approve`): the model's words
  are `draft` and no bundle reads them. Approve is a compare-and-set on `rev`, per audience (`public`, `resume`), and needs every flagged word ticked or
  edited away. `request`, `request_reached`, `discard`, `withdraw` have their routes as their only callers and `draft` the command. Tests:
  `tests/test_highlights_surfaces.py::test_approve_has_one_caller_and_no_surface_names_it`, `::test_only_highlights_writes_its_table`.
- **The flags read normalised text, and `shape_ok` refuses any format character** (2026-11-27; `highlights._plain`, `flags`, `shape_ok`, `FLAGS`): NFKC,
  every Cf character dropped, white space collapsed (the same three steps as the bundle's walk, without the casefold, since a flag reads capitals), for
  the text and for every value it is compared with. Flags (each a code and the word as written, never mended): `address`, `digits`, `task_number`,
  `person`, `project` (a hidden project's name, alias, public name, public slug, resume name), `name_like`, `codename`, `repeats`. A draft one sentence
  of at most 30 words, 400 characters, with no Cf character; any other reply is discarded with its error code. A draft seen for the resume and
  approved for the public page flags each four-letter word of a step whose project is not detail for that audience. `codename` and `name_like` flag much
  ordinary vocabulary by design (a wrong flag costs a tick). Tests: `tests/test_highlights_flags.py::test_a_model_that_writes_a_hidden_name_is_flagged_after_the_run`,
  `::test_format_characters_and_wide_letters_hide_nothing`, `::test_a_draft_seen_for_the_resume_flags_its_steps_words_for_the_public_page`.
- **Highlights' spend is bounded by code constants, taps included** (2026-11-27, ruling 6; `highlights.DELAY_MINUTES` 15, `HOURLY_CAP` 6, `DAY_FAILURES` 3,
  `DAY_USD` 0.50, `_gate`, `_day`, `_row_cost`): a reached goal is drafted 15 minutes after its close, one run a call, at most six runs started an hour,
  three failed rows rest the day, and a run starts only while the day's rows count under $0.50. **Any failed run with no reported cost counts its
  whole budget ($0.10) toward the day** (except the once-a-day unavailable row), so with each run held to its $0.10 by the runner the worst day ends just
  under $0.60. A run killed by a service restart left no `runs` row until 2026-12-11; since then the next start writes its failed row with no cost
  (`claude/marks.py`, core.md), which `_day` counts at the whole budget like any other, while its queued row still runs again.
  The command `highlight` is not held by that gate (each run its own $0.10 budget) but its rows count toward the day. The queue and the taps together stay under
  60 cents a day (`highlights.day_bound`); a draft is estimated at 3 to 4 cents (`EST_RUN`, `run_cents`) and measured $0.034 once (2026-11-27). A test that
  compares run times stamps its rows with its own clock, never a module-level `NOW` (`test_the_day_is_bounded` monkeypatches `highlights.log_run`). A failed anchor is discarded with its error and drafted again only by a tap, so it cannot
  loop. A queued row whose task is gone, reopened or no longer detail is discarded without a run. The stamp `state.highlights.since` is written once
  the switch is on and a project is detail (a fresh install writes nothing). Test: `tests/test_highlights.py::test_the_day_is_bounded`.
- **`python -m factotum highlight TASK_ID [--dry-run] [--ceiling USD]` migrates** (it runs `init_db`, like `file-task`) and is a paid run: one run whatever
  the switch says, at most `min(0.10, ceiling)`; `--dry-run` prints the input's shape and never a name and stores only its `runs` row. Test:
  `tests/test_highlights.py::test_the_command_dry_run_writes_only_its_run_row_and_keeps_its_ceiling`.
- **The task view's `highlight`** (2026-11-27; `api.get_one`, `highlights.of_task`): `GET /api/tasks/{id}` carries `highlight` except under `peek`, so Review's
  editor reads key for key as before.
- **The add line reads `@day` and the grammar has `plan`** (2026-11-28, the planned day, stage 1; `commands._plan_at`, `VERBS["plan"]`, `by_hand.add`): an `@` followed by a day word, an ISO day, `@next fri` /
  `@next week` or `@dec 10` is a plan, anywhere `#project` is read; a bare `@`, an address (`dana@example.org`) and any other word stay in the name; the day word of an `@day` is its own and never also a due date
  (`@next fri` is no due Friday), and `plan fri` at the end of a name still means due. A second plan and a past day are refused in the add line's usual way (`plans.problem`). The add with a plan is ONE batch: the
  `create` takes `ref: "new"` and the `plan` op names it, one undo. The command is `plan 212 fri` and `plan 212 none`; an ISO day after the ids is read as ids, so `plan 212 2026-12-03` is not a command
  (`push` has the same limit). Tests: `tests/test_planned_add.py::test_the_add_line_reads_an_at_day_anywhere`, `::test_an_address_a_bare_at_and_another_word_stay_in_the_name`,
  `::test_plan_fri_at_the_end_still_means_due`, `::test_a_past_day_and_a_second_plan_are_refused_and_kept`, `::test_an_add_with_a_plan_is_one_batch_and_one_undo`, `::test_plan_command_sets_and_clears`.
- **The brief names the plans** (2026-11-28; `brief.PLAN_WORDS`, `earlier_line`): a section "Planned today" after Top and one line "{n} planned earlier and still open." counted and never listed; with no plans the
  brief is byte for byte as before and its Review count reads `plans.open_rows`. Tests: `tests/test_planned_brief.py::test_with_no_plans_the_brief_is_byte_for_byte_as_before`,
  `::test_planned_today_follows_top_with_the_earlier_line`, `::test_every_plan_word_passes_the_forbidden_words` (the file loads the base brief from commit 866f23c on `main`, where `factotum/brief.py` is the stage's base, and skips with a reason where that commit is missing:
  `::test_the_old_brief_is_skipped_not_an_error_where_its_commit_is_missing`).
- **`calendar_events` is written only by `gcal.store` and `gcal.prune`** (2026-11-28, the Calendar tab, stage 2; `gcal.stored_row`, `store`, `prune`, `keep_job`, `KEPT_KEY`; a scan of `factotum/` for any other writer, and
  no Review module names the table; `aloud/assistant.py` names the MCP tool `calendar_events`, which is another thing). The API never calls Google. The columns are `start_at` and `end_at` (END is an SQL keyword); a
  timed event's are the owner's wall clock to the minute, an **all-day event's `end_at` is the last day it covers** (Google's `end.date` is the day after: checked on one live response, keys and types only). The title is
  someone else's text: never in a log line or a Log row (counts and days only). Tests: `tests/test_calendar_events.py::test_only_gcal_writes_calendar_events`, `::test_no_review_module_names_calendar_events`,
  `::test_an_all_day_end_is_the_last_day_it_covers`.
- **The sweep stores what it fetched; the wide fetch is `calendar_keep`, once a day** (2026-11-28; `sweep_job`, `keep_job`, scheduler `_daily("calendar_keep", "00:00", …)`): `store` replaces what one fetch returned
  inside its window (rounded inward to whole minutes before deleting, since a stored time is cut to the minute), deletes a stored event inside it that Google no longer returns and leaves the rest; a failed fetch raises
  before any write and deletes nothing; the job commits on every path (the scheduler's `_run` rolls back and retries after an hour on a failure). `keep_job` fetches `keep_days_back` (90) back to `keep_days_ahead`
  (370) ahead (file-only keys, each with a literal default in code equal to the example, the starter and the fixture), prunes what ended over 400 days ago, writes `state.calendar.kept` and answers counts and days only.
  Tests: `::test_store_replaces_inside_the_window_and_keeps_outside`, `::test_a_failed_fetch_deletes_nothing`, `::test_the_prune_deletes_only_what_ended_400_days_ago`,
  `::test_keep_job_fetches_the_wide_window_and_records_it`, `::test_the_sweep_stores_what_it_fetched_and_still_closes`, `::test_the_scheduler_keeps_once_a_day_when_the_calendar_is_on`,
  `::test_the_keep_keys_are_the_codes_in_the_three_files`.
- **A naive window is the owner's wall clock** (2026-11-28; `gcal._instant`, `_local`, `fetch_events`): a naive time is sent with the owner's offset (to the second), an aware time as it is; before, a naive time was
  sent as UTC. The fix is in `fetch_events` alone, so it also corrects the window the brief, the planner, the recording sync and `calendar-check` ask for (their output's shape and words do not change). A naive window
  from a machine whose zone is not the owner's is read as the owner's wall clock. Test: `tests/test_calendar_events.py::test_a_naive_window_is_the_owners_local_time`
  (`tests/test_core.py::test_calendar_fetch_parses_google_events` is unedited).
- **A stored timed event sits on every owner day it covers** (2026-11-28, the stage's fix pass; `calendar_view.event_days`, `_times`, `_last_day`, `_event`, `events_in`): from its start's day to its end's day, both
  included, parsed whole with `datetime.fromisoformat` (an aware or a naive stamp alike, never cut), an end exactly at 00:00 not counting the day that begins then; one item a day, whose `part` ("whole", "start",
  "middle", "end"), `from` / `to` (that day's own wall clocks) and `starts` / `ends` (the true span) let the page draw it without arithmetic; `start` / `end` stay what the grid draws (null on a later day), and a
  one-day event's item keeps every field it had. Counts count it once a day, so `counts[d]` still equals the day's list. Tests: `tests/test_calendar_route.py::test_a_timed_event_sits_on_every_day_it_covers`,
  `::test_counts_agree_with_the_days` (a three-day timed event), `::test_days_around_midnight_and_the_zone_offset`.
- **The calendar reads every Google sign-in the file names, and with `every_calendar` every calendar ticked in each** (2026-12-15; `gcal.accounts`,
  `account`, `unsigned`, `every_calendar`, `calendars`, `events`, `describe`, `whoami`, `READ_SCOPES`, `WHY`, `fetch_events(…, cal=)`): the owner's
  events on a second Google account never reached the Calendar tab, the brief or the planner, because `events` read ONE calendar (`calendar_id`)
  with ONE token, and nothing said so. Two file-only keys, each with its literal default in code equal to the example, the starter and the fixture:
  `sources.calendar.more_accounts` (`[]`; each `{name, token_file}`, a token file of its own, read-only consent with
  `python -m factotum google-auth --account NAME`) and `sources.calendar.every_calendar` (`false`; only the boolean true is on). A file with
  neither asks Google exactly what it asked before: one request, one calendar, Google's own order, the main token asked for with the config alone.
  Otherwise the answers are one list in order of start, and an event two calendars hold is kept once, since `calendar_events.id` is the
  event's own id: every sign-in's OWN calendar is read before anyone's other calendars (two passes), so of one invitation to two of the
  owner's addresses the earlier sign-in's copy is kept, and of an event also seen through a calendar shared with another sign-in the copy its
  own account reads (a share shows a private event with its times alone). With `every_calendar` a sign-in's own calendar is always
  read and another one when it is ticked in Google Calendar's list (`selected`) and shows more than free or busy; a calendar's id goes into the
  URL percent-encoded whole and once, however the file writes it (`gcal._cal`, used by `fetch_events` and `create_event`; a holiday
  calendar's holds a `#`: checked on one live response, keys and types only). Events are created only with
  the main sign-in, on `calendar_id`. Tests: `tests/test_calendar_accounts.py::test_a_file_without_the_keys_asks_google_what_it_asked_before`,
  `::test_every_calendar_reads_the_own_calendar_and_each_ticked_one`, `::test_each_sign_in_is_read_with_its_own_token_and_the_answers_are_one_list`,
  `::test_the_two_keys_are_the_codes_in_the_three_files`, `::test_a_wrong_more_accounts_entry_is_refused_in_words`,
  `::test_an_accounts_own_copy_wins_over_the_copy_shared_with_another_sign_in`, `::test_a_calendar_id_is_encoded_once_however_the_file_writes_it`.
- **A sign-in that fails stops the whole fetch; one that has not consented is passed over and named** (2026-12-15; `gcal.events`, `_why`, `unsigned`,
  `keep_job`'s line): `store` deletes every stored event inside the window that the fetch did not return, so a fetch that answered for some
  accounts and not for another would delete the other's events. Any failure of any account therefore raises before a write, as
  `RuntimeError("Google account NAME: …")`: a refused request is its status alone (httpx's own text carries the URL, and the URL a calendar's
  id, which may be an address), and no calendar's id, name or title is in an error or a log line. The brief then says the calendar is
  unavailable and why, and the sweep's failed row is in the Log. A further sign-in whose token file does not exist yet is not a failure: it
  is passed over, and `keep_job`'s daily line ends "; not signed in: NAME" and `calendar-check --calendars` gives the command. Never make a
  failing account partial without changing `store` first. **A token file that goes away after it was read is a failure too** (`gcal.READ_KEY`
  `state.calendar.signed_in`, `_gone`, `_note_read`; the review's finding): the two jobs that store record the further sign-ins they read,
  and raise before the fetch when one of those has no token file, since "passed over" plus `store` would empty that account's events in
  silence at the next sweep. The setting is written only when it changes, never for a file with no further account; the readers that do
  not store (the brief, the planner, the connector) still pass such an account over. `calendar-check --calendars` reads one day of every
  calendar and says which one cannot be read (`describe`'s per-calendar `error`), because the error of a fetch names only the account. Tests: `tests/test_calendar_accounts.py::test_a_sign_in_that_fails_stops_the_whole_fetch_and_nothing_is_deleted`,
  `::test_a_sign_in_that_has_not_consented_is_passed_over_and_named`, `::test_a_token_that_no_longer_works_names_its_account_and_the_command`,
  `::test_a_token_file_that_goes_away_after_it_was_read_is_an_error_not_a_quiet_deletion`, `::test_a_calendar_list_that_fails_stops_the_whole_fetch_too`,
  `::test_a_file_without_further_accounts_writes_no_setting`, `::test_describe_says_what_each_sign_in_reads`.
- **`google-auth` ends with the wide fetch, and a second sign-in's token is ignored by git** (2026-12-15; `__main__` `google-auth`, `.gitignore`
  `config/google-token*.json`): after a consent the command prints the address signed in (so a consent given with the wrong Google account is
  seen at once, and says so when it is the account of another sign-in) and, when the calendar is on, runs `gcal.keep_job`, since the daily
  wide fetch would otherwise bring an account's events past `days_ahead` only after midnight. It is a hand-run command that writes
  `calendar_events` through `gcal.store` like `sweep calendar`. Tests: `tests/test_calendar_accounts.py::test_the_commands_take_an_account_and_list_the_calendars`,
  `::test_the_token_of_another_sign_in_is_not_committed`.
