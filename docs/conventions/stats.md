# Conventions: Task stats (the record, follow-up questions, the Stats tab)

Moved whole from `CLAUDE.md` on 2026-11-26 (nothing reworded). Read this file before touching this area; each bullet names the
code and, where one exists, the test that pins it. The always-loaded rules are in `CLAUDE.md`; the other areas are beside this file.

- **No Canvas grade or score is ever stored, logged or raised** (2026-11-26, task stats 1a, the owner's boundary; `canvas.zero_reading`,
  `record_states`, `canvas_states`): the score is read inside `zero_reading` and leaves it as one of yes, no or not-known
  (`zero_unsubmitted`); the table has no column for a number; a failed or unreadable read is "not known" and never overwrites a known
  flag. Any new Canvas reader keeps the flag and drops the number (`tests/test_canvas_states.py::test_only_the_flag_is_kept`,
  `::test_zero_reading_trusts_only_what_it_can_read`, `::test_the_flag_follows_canvas_and_a_failed_read_keeps_it`).
- **A wider Canvas read never stamps a first-seen day** (2026-11-26, the Task 3 review's one important finding; `canvas.record_states(wide=True)`):
  `submitted_seen` and `graded_seen` say the day a sweep first SAW the flag set, and a read that goes back N days did not see the moment, so
  neither a row it makes nor an existing row gets a day from it, and the ordinary sweep after it finds the flag already 1. The days also
  stay empty when the first ordinary read already found the flag set
  (`tests/test_canvas_states.py::test_a_wider_read_stamps_no_first_seen_day_and_a_skipped_course_spends_no_read`). A NEW row stamps a day only while its task is still open (that sweep is about to close it and watched the change): at the first sweep after a deploy a
  week of items closed earlier would otherwise all carry the deploy day for good (`::test_a_new_row_stamps_a_day_only_while_its_task_is_open_and_the_zero_flag_clears_on_a_hand_in`,
  which also pins that `zero_unsubmitted` is cleared once the item was ever handed in). `record_states` runs in a savepoint inside `canvas.sweep`, so it never costs
  the sweep (`::test_the_sweep_still_closes_when_the_state_keeping_fails`), and a recording's `recordings` row is kept before its files are fetched
  (`tests/test_recordings.py::test_the_recording_is_kept_even_when_the_files_cannot_be_fetched`). A failed extra read
  never fails the sweep: catch `(httpx.HTTPError, ValueError, …)`, because a non-JSON body raises `ValueError` from `r.json()`
  (`::test_a_failed_extra_read_never_fails_the_sweep`).
- **`time_answer` needs `time_bounds` from its CALLER, and the page cannot choose them** (2026-11-26, Planner's call 5;
  `batches.apply(time_bounds=)`, `NO_BOUNDS`, `task_records.answer`): `batches.apply` takes no config, so a batch applied without the
  bounds skips a `time_answer` that is not `unsure`; the time route passes `definitions.time_bounds(cfg)` and ignores any `lo_min` /
  `hi_min` in the body; `/api/batches/apply` passes none. An answer's bounds are stored on its row at the moment it is written and never
  recomputed, which is why the owner's two config lines go in before the restart
  (`tests/test_task_time.py::test_a_time_answer_without_the_callers_bounds_is_skipped`, `::test_the_page_cannot_choose_the_bounds`,
  `::test_the_bounds_are_stored_and_survive_a_change_of_the_working_day`).
- **A record is LIVE only when it is not marked removed AND its batch is not undone** (2026-11-26, Planner's call 7;
  `task_records.live`, `answered`, `of_task`, the snapshot's `finished_time` SQL): an older build's Undo does not know the entry, marks the
  batch undone and leaves the row, so "marked removed" alone would read a taken-back answer as live. Every reader joins `batches`; a new
  reader of `task_time` or `task_answers` goes through `task_records`. Undo of a record batch marks ITS row removed, puts back the row it
  replaced only while its own row is still live, and never deletes
  (`tests/test_task_time.py::test_live_means_not_removed_and_its_batch_not_undone`, `::test_the_snapshot_and_live_agree_on_an_undone_batch`,
  `::test_undo_marks_the_row_removed_and_never_deletes`).
- **The record ops are closed to a connector, a skill and a chat turn, but the tray takes them by name** (2026-11-26, Planner's call 6;
  `batches.RECORD_OPS`, `tray.OPS = batches.OPS | …`, `tray.py` unedited): the ops are in no allowlist of `stage_changes`, `apply_changes`
  or the chat proposals, and the two task routes are the only way the page writes one. A tray row holding one decides nothing and lays
  nothing over a task, and a staged `time_answer` is skipped at Apply for want of bounds, showing only in `skipped`: nothing stages one in
  1a. Stage 1f, whose answers ride the tray, must pass `time_bounds` in `tray.apply` or refuse the ops in `tray.clean_entry`
  (`tests/test_task_time.py::test_no_outside_path_can_send_a_record_op`, `::test_a_tray_row_holding_a_record_op_decides_nothing`).
- **The record fields are left out of both `changed_since` readers** (2026-11-26; `views.changed_since`, `aloud/assist.py::changed_since`, the
  one edit under `aloud/`): a `changes` row with field `time` or `answer` is no change to the task, so a spoken "undo" of an add still works
  after an answer and a list is not "changed since" for one. A new `changes.field` that is a record joins the condition in both
  (`tests/test_task_time.py::test_neither_reader_calls_it_changed_since`,
  `::test_the_voices_undo_of_an_add_still_drops_the_task_after_a_record`).
- **`followups.py` is the one maker of `followups` rows, and nothing on Review's path reads the table in 1a** (2026-11-26;
  `followups.make_rows`, `toast_offer`, `waiting_all`): no other module inserts, updates or deletes a row, and the untouched Review,
  voice and walk modules do not name it, so Review's golden recordings stay as they were
  (`tests/test_followups.py::test_only_the_job_and_the_toast_route_write_the_table`). Stage 1f reads it through `waiting`.
- **The follow-up job returns None when it made nothing, and its mark never passes a batch younger than the delay** (2026-11-26;
  `followups.make_rows`, `FOLLOWUPS_EVERY_MIN`): it runs every five minutes, and `Scheduler._run` logs a `runs` row for any line returned, so
  a first run (which only writes `state.followups.since_batch`) and an empty one return None; the walk stops at the first batch applied less
  than `review.followups.delay_minutes` ago, so a close is never judged before its Undo window is over, and an undone batch is passed over
  (`tests/test_followups.py::test_the_first_run_marks_and_makes_nothing`, `::test_the_mark_never_passes_a_batch_that_is_too_young`,
  `::test_a_close_undone_before_the_delay_makes_no_row`). A close applied in the ten minutes before the very first run gets no question.
- **The snapshot never copies a text column, and its `followups_waiting` count can never fail it** (2026-11-26, Task 6's fix round;
  `stats_snapshot.take`, `_state`): it reads category columns, numbers and codes (`stats_day_tasks.why` is the code `definitions.reason`
  gives), never a name, a context, a heard text or a title; the `all` row's `followups_waiting` is computed inside a `try`, and a failure
  leaves `{took: 0, dropped: 0}`; `take` never commits (the scheduler's `_run` does), writes with `INSERT OR IGNORE`, and returns None when it
  wrote nothing (`tests/test_stats_snapshot.py::test_it_writes_no_task_and_no_text`, `::test_a_failed_followup_count_never_fails_the_snapshot`,
  `::test_it_never_commits`). It runs on the line BEFORE `expire`, and a retry after `expire` is written and marked `after_expire`
  (`::test_the_job_runs_on_the_line_before_expire`, `::test_a_failure_costs_only_itself_and_the_retry_is_marked`).
- **The time line is offered from one place at three named moments, and never with the outcome question** (2026-11-26, Planner's calls 11
  and the spec's found items 2 and 3; `applyAll` off the Review tab, `toast.time`, `timeDue`, `timeShow`, `toastEnd`, `closeAsk`): a slot of
  its own, not `toast.next` (which `saveOutcome` overwrites); drawn inside the Apply's own toast, or after the outcome question closes, or
  after its "Saved" toast ends, or in a toast of its own; an Apply on Review and an Undo of the Apply clear it; an answer's toast carries the
  ANSWER's batch, so `lastBatch` is untouched. A new place that wants the line goes through `applyAll`
  (`tests/test_time_page.py::test_the_line_comes_after_the_outcome_question_never_with_it`,
  `::test_no_line_after_an_apply_on_review_or_an_undo_of_the_apply`, `::test_an_apply_on_review_asks_nothing`).
- **"Marked as being worked on" is the one allowed use of "worked" in the stats wording** (2026-11-26, the lead's ruling; `TIME_WORD.marked`,
  `api.py` and `batches.py`' start-route sentences): the stats wording otherwise says nothing of time worked, logged or spent (a start mark
  records the instant and nothing else, spec §4.5), and `tests/test_time_page.py::test_the_words_are_the_servers` checks every `TIME_WORD`
  value for the forbidden list with that one phrase taken out first. If it is wrong, one word in the three places.
- **The eight stats tables are additive, never pruned, and hold no task text** (2026-11-26; `db.SCHEMA`, `__main__._not_migrated` names
  nineteen, above; twenty since 1v's `assistant_stats`, which alone is pruned, with its session; twenty-four since 1b's four tags tables): `user_version` stays 3, no backup, the build before runs beside them; `tasks` gained no column
  (`tests/test_stats_schema.py::test_the_eight_tables_and_their_columns`, `::test_the_tables_are_additive_beside_an_older_build`,
  `::test_nothing_was_added_to_tasks`). `stats_days.config_json` is `stats_snapshot.config_view`'s allowlist: stage 2 must keep any path
  or URL key out of it.
- **The owner's two config lines go in his file BEFORE the restart** (2026-11-26; `stats.time.day_minutes: [480, 720]`,
  `stats.time.week_days: 7`, decision D22): the code's default day is neutral (`[360, 480]`, 5 days) and an answer keeps the bounds it was
  given for good; the rehearsal saw "about a day" stored as 270 to 720 minutes without them (SETUP §18 "This release: task stats, the
  record").
- **An `f:` key is asked of `followups.parse_key` BEFORE `parse_item_key`, and its entry has no `task` key** (2026-11-26, task stats 1f;
  `review_decide.load_item`, `plan`, `review_pass.options`, `_settled`, `_line`, `walk.item_kind`): `parse_item_key` still refuses `f:`,
  and the entry carries the task under `about`, so every path that asks "is this a task item" answers no and `turns.of_item` reads the key as
  no task and matches only the tray row that `decides` it, which fails safe. A new place that handles Review items gets its own `f:` branch
  placed first (`tests/test_review_followups.py::test_a_followup_offers_its_answers_and_nothing_else`, `::test_a_followup_is_never_grouped_and_never_suggested`).
- **ONE function counts follow-ups everywhere: `followups.waiting`, and a staged answer is subtracted once** (2026-11-26; `waiting_keys`,
  `review_queue.followup_count`, `count`, `undecided_count`, `scheduler._review_push`): Review's source, the number beside Review, the pass's
  "N left", `GET /api/review/count`, the icon's badge and the reminder's number all add `len(waiting_keys(...))`; `undecided_count` reads the
  keys once and subtracts only the tray's `decides` values among them, so an answer whose question left the ten is not subtracted twice. A
  new reader that counts questions another way makes the screen, the icon and the reminder disagree
  (`tests/test_review_followups.py::test_every_count_adds_the_waiting_followups_and_drops_a_staged_answer`, `::test_the_nudge_is_sent_with_only_followups_waiting`).
  The ten are stable inside a day because a row made today waits from tomorrow (`::test_the_ten_are_stable_inside_a_day`), and an applied
  answer lets the next row in at the END of the live pass (`::test_the_row_after_an_applied_answer_arrives_at_the_end`).
- **No recording of Review was re-made for 1f, and none may be** (2026-11-26; `tests/golden/review_walk.json`, `review_said.json`,
  `tests/frozen/*`, `tests/js/*`): a world with no `followups` row answers key for key as before, because only the scheduler's job and the
  toast's route write the table and no recorded script runs either, and every new key ships only when an item carries it (`GET /api/review`'s
  `followups`, `lifecycle.labels_shipped`, the tray summary's `answer`). If a recording test fails, that is a fault in the code; it is never
  re-recorded to pass (`tests/test_review_followups_guards.py::test_the_recorded_worlds_hold_no_followup`,
  `::test_only_the_scheduler_and_the_toast_write_followups`). `REVIEW_LABELS` and `REVIEW_ORDER` stay untouched; the two new labels are
  `MORE_LABELS` keys at the end of `ORDER`.
- **`tray.apply` passes `time_bounds`, and `tray.changes_for` writes a record op only from a follow-up's own deciding row** (2026-11-26;
  `tray.apply`, `changes_for`, `RECORD_ELSEWHERE`, `definitions.time_bounds(cfg)`): the bounds come from the config in force, never from a page
  or a tool, and are stored on the answer's row (an `unsure` has none); `/api/batches/apply` still passes none. The deciding row's `decides`
  is set only by `review_decide.plan` (`POST /api/tray/ops` strips the page's), so a `time_answer` put through the tray ops is left out of the
  batch with `RECORD_ELSEWHERE` instead of being written with the bounds. A new way to stage a record op must come through the rule
  (`tests/test_review_followups.py::test_apply_writes_the_answer_with_the_configs_bounds`, `::test_an_unsure_answer_has_no_bounds`,
  `::test_no_outside_path_stages_an_answer`). Nothing a connector, a skill or a chat turn sends may name the three ops.
- **A new follow-up word is checked by the collision sweep, and is taken only on its own kind** (2026-11-26; `aloud/match.py` `SYNONYMS`,
  `tests/test_review_followups_voice.py::test_no_new_word_changes_an_item_of_before`, `::test_the_follow_up_words_are_taken_only_on_their_own_kind`):
  the sweep runs every word set against every option set, state and question, with the new `SYNONYMS` keys and `o_` words removed, and finds
  zero differences; a phrase is a synonym of ONE answer, taken as a whole utterance, and only on an item that offers that answer ("a day" is a
  follow-up's answer and nothing on a task, where it might have been a Later). The first small rule (a yes or a no that exactly one offered
  option names) ships INERT: no synonym is a yes or a no word; 1t's named rule and registry entry build on it. `turns.py` stayed unedited, and
  every Review aloud sentence of a follow-up is a `spoken.TEMPLATES` entry the forbidden-words tests read.
- **A spoken length of time is read only at a time follow-up, last, and from bounds the item carries** (2026-11-27, the owner's request that
  the card no longer read its six answers; `aloud/match.py` `length_answer`, `took_followup`, `FOLLOWUP_ASKS`; `definitions.time_option_facts`;
  `review_pass._time_bounds_on`; `tests/test_followup_lengths.py`, whose guard reads every line of the said recording's and the golden
  walk's scripts exactly as before with a time follow-up and with a task in front): `match` runs Review's own table first (`_table`, the
  function as it was) and tries the reader only when that answered nothing and the item offers all six time answers; the matcher reads no
  config and no database, so the working day and week ride on the item's spoken options; a length with other words around it, a decimal
  ("1.5 hours": `normalise` would read 15) and anything unreadable are refused, never guessed. The lead's sentences with a project are the
  `f_took` / `f_dropped` templates and without one the `_plain` ones: every case a fixed sentence the forbidden-words tests read.
- **The statement-count pins moved on purpose** (2026-11-26; `tests/test_assist_api.py::test_a_review_only_say_pays_only_for_the_session_thread`):
  `TYPED_STMTS` 255 to 265 and `VOICE_STMTS` 149 to 155, connections still 6, because every `followups.waiting` read is one SELECT even on an
  empty table, and `review_queue.items` and `undecided_count` each make one on a Review aloud say's path. The reason is written beside each
  figure; a later change that adds a read on that path moves them again with its own line.
- **The catch-up seeds once from `make_rows`, and its rows wait from the next day** (2026-11-26; `followups.seed`, `SEEDED_KEY`,
  `tests/test_followups.py::test_the_catch_up_is_seeded_once_large_first`, `::test_a_catch_up_row_waits_from_the_next_day_for_twenty_one_days`): finished
  large tasks first, then medium ones of the last 30 days, `why` `catchup`, `batch_id` NULL, `INSERT OR IGNORE`, gated on `stats.time.ask`
  (off: no seed and the key stays unset); the rows are "made today", so the number beside Review rises from the day after the deploy, not at
  once. The catch-up does NOT cover a small task the draw would have asked about, nor a drop, in the ten minutes before 1a's first job run.
- **A rollback of 1f must end a live Review pass that holds a follow-up FIRST** (2026-11-26, rehearsed; SETUP §18 "This release: follow-up
  questions on Review"): the build before reads a stored `f:` key in front through `parse_item_key`, which refuses it, so `GET` and `POST
  /api/review/pass` answer 500 while one is in front of a live pass (the other GET routes answer 200). End the pass (`POST
  /api/review/pass/<id>/move {"to": "end"}` or "Finish for now"), apply or take back the staged answers, THEN the previous commit and a restart.
  Nothing is restored: the answers written, the catch-up rows and `state.followups.seeded` stay.
- **A label is said in the server's voice only when it equals the server's own** (2026-11-26; `review_mcp._answer_of`, `_decided_words`,
  `followups.stage_entry`): the read-back finds which answer a staged row holds by matching its label against `stage_entry`'s, and any other
  label is not repeated as the server's words; a task's name and its text are others' words (`spoken.short`, `flat`, `esc`).
- **The engine reads applied state in one pass on a connection of its own, and writes nothing** (2026-11-26, task stats 1s; `stats.read`, `run`,
  `time_waiting`): 19 SELECTs and three PRAGMAs whatever the size of the record, the connection held `query_only` for the read and put back; the
  API gives it `_read_conn()` (closed in `finally`, never under `commit_lock`, never the shared connection, because the engine toggles
  `query_only`); `changes` rows of an undone batch are void and never read; `_select` swallows only "no such table", so a renamed column raises
  instead of reading as an empty table (`tests/test_stats_engine.py::test_the_engine_writes_nothing`, `::test_the_live_records_are_task_records_own`,
  `tests/test_stats_surfaces.py::test_get_api_stats_keeps_its_shape_and_the_new_routes_answer`). No cache until a request measures over 300 ms
  (20 to 24 ms measured).
- **Every figure and every total comes from the engine; the words never add** (2026-11-26, ruling R8; `stats_words`, `stats.compute`):
  a sentence that says a total says a key the engine gave (`flow.figures.overdue`, `rhythm.closes.busiest`, `rhythm.applies.all`,
  `claude.offered`, `sources.not_real`); two small computations stay in the words (the length in days of the period before; one decimal of an
  hours figure). The page words no figure: `STATS_WORD` holds fixed labels and a panel's header says the number its words name
  (`tests/test_stats_words.py::test_fix_round_lines_and_no_arithmetic`, `tests/test_stats_page.py::test_each_heading_says_the_number_its_words_name_and_the_lesser_facts_fold`).
- **The two follow-through classes are never added** (2026-11-26; `stats._follow`, `definitions.commitment`): not in a number, a sentence, a split
  row, a bar or the tool's result; each class has its own `came`, `since`, `notes`, `open` and `imported`, and Follow-through's `base` is null. A
  new figure that wants "all firm dates" does not exist (`tests/test_stats_words.py::test_no_sentence_adds_the_two_classes`,
  `tests/test_stats_engine.py::test_follow_through_is_two_figures`, `tests/test_stats_page.py::test_each_panel_draws_its_numbers_and_pythons_lines`).
  A rate is given only over `FLOOR` (10) or more resolved in a class; below it the page says the count and "not enough to give a rate".
- **`taking_on` reads the whole batch, so a Later is not taking a task on** (2026-11-26, the Task 1 review's one critical finding;
  `definitions.taking_on(field, new, *, beside, source)`): a real Later writes `snoozed_until` and `last_reviewed_at` in one batch, so the engine
  passes every other field of that batch as `beside` and its source as `source`; a Keep alone counts, long-term only to 1, a reminder not from
  `ntfy` (the batch source a notification's Snooze writes, `reminders.SOURCE`, kept under that name when ntfy was removed on 2026-12-11, so old
  rows and new read the same; `definitions.NOT_TAKING_ON_REMINDER`). A caller that passes neither reads a Later as taking the task on
  (`tests/test_stats_rules.py::test_commitment_table`, `::test_owner_dated_table`).
- **Acts count before the close that is JUDGED, not the first** (2026-11-26, ruling R5; `stats.facts`, `definitions.owner_dated`): the final non-void
  close by change id; a reopen and a Keep after it are his acts; the close's own rows are never acts. A date he only heard and then moved after it
  passed is `heard` (R1), and a soft date moved after it passed replaces the due (R2)
  (`tests/test_stats_engine.py::test_an_act_after_a_reopen_counts_before_the_judged_close`, `tests/test_stats_rules.py::test_due_that_counts_table`).
- **Imported tasks are judged by their recorded close day and counted with a note** (2026-11-26, ruling R6 and the lead's ruling "Open for the
  lead 1"; `definitions.changeover`, `close_day`, `outcome`, `imported_close_known`, the note `imported_days`): the close day an import recorded
  is the day a tool wrote it, so it is judged privately (no public on-time figure may rest on it, design D17) and counted apart per class as
  `imported`; for an imported task an owner act counts only AFTER the changeover; a changeover close has no close day. If the owner rules
  otherwise it is one branch in `outcome` and three table rows (`tests/test_stats_engine.py::test_an_imported_tasks_acts_count_after_the_changeover`,
  `tests/test_stats_rules.py::test_counted_and_changeover_table`).
- **`STATS_VERSION` is bumped when a definition the stats read changes meaning** (2026-11-26; `definitions.STATS_VERSION` 2 since 1s, 3 since its fix pass; the snapshot
  records it): a change to `taking_on`, `due_that_counts`, `outcome` or `finished` that moves a past figure bumps it, so a figure read later
  can be told from one the snapshot recorded under the old rule (`tests/test_stats_rules.py` pins the tables).
- **The question box is a chat turn of origin `stats`, and its reply's digit runs are checked** (2026-11-26, ruling 2; `chat.stats_place`,
  `figures_unbacked`, `_figure`, `STATS_WITHHELD`, `STATS_WITHHELD_BARE`, `mcp_server.stats_numbers`, `stats_calls`): every digit run of a stats
  turn's reply must be backed by a digit run of that turn's own `tasks_stats` results (recorded by the tool's child in `stats.jsonl`, never by the
  model) or of the place note; a reply with one that is not is withheld and Factotum's own `said` is stored and shown. **What the check does not
  catch**: numbers written as words, and a number of the model's own that equals a run the tool returned (an id, a small count). The server's
  prompt line to the model holds "worked" and "spent" as words it is told never to use: no forbidden-words test reads `chat.PLACE_TEXT["stats"]` (the model's instructions are not words a person
  reads), so a test that comes to read it needs an exemption for that sentence. A new
  place that shows a model's figures does the same check (`tests/test_stats_surfaces.py::test_a_box_reply_with_an_unbacked_figure_is_withheld`,
  `::test_figures_unbacked_reads_days_years_and_ids_as_figures`, `::test_the_tool_fits_its_budget_and_marks_names_as_data`).
- **The Canvas tap stores a request and wakes the scheduler; the API never reads Canvas** (2026-11-26; `api.stats_canvas_states`,
  `scheduler._canvas_read`, the settings row `state.stats.canvas_read`): a 400 outside 1 to 730 days, a 409 with no scheduler, no token or a read
  already asked; the scheduler clears the request and commits before it reads, so a crash cannot loop, and skips `_run`'s one-hour wait after a
  failed read so a tap still runs. The state line never carries an error text (`tests/test_stats_surfaces.py::test_the_canvas_tap_only_asks_the_scheduler`,
  `tests/test_stats_page.py::test_the_canvas_tap_and_its_states`).
- **`stats` the command never migrates** (2026-11-26; `__main__._stats_cmd`, dispatched before `C.load()` and `init_db`): it opens the database
  read-only, never makes a file and is safe from a new checkout against the live database; it is among the commands `docs/COMMANDS.md` lists as
  read-only (`tests/test_stats_surfaces.py::test_the_command_reads_only_and_never_migrates`).
- **`tests/test_followups.py`'s reader scan lets `stats.py` SELECT from `followups`, and nothing else** (2026-11-26, the lead's ruling; the scan
  `test_only_the_job_and_the_toast_route_write_the_table`): the Rhythm panel needs the rows' history, which `followups.waiting` does not give,
  so the named files are `db.py`, `followups.py` and `stats.py`; the writer half of the scan is untouched. A second reader outside
  `followups.py` is a new decision and a new line in that scan.
- **A tool's `figure` is set once and a split goes only to four panels** (2026-11-26; `stats.FIGURES`, `SPLIT_PANELS`, `stats_words.SPLIT_FIGURES`,
  `FIGURE_PANELS`): the tool, the command and the voice's later questions share one list; a split on any other panel is ignored and the page
  says nothing of it; the tag splits were accepted and answered with the note `tags_missing` until 1b, which built them (closed by 1b, below: the
  note stays only while no counted task has that list set).
- **`stats_voice` is the ONE ask its three callers share, and a stored ask holds no number and no person** (2026-11-27, task stats 1v;
  `stats_voice.resolve`, `follow`, `answer`, `store`, `to_json`, `db.SCHEMA` `assistant_stats`): the matcher's fast path, the tool `assistant_stats` and
  nothing else turn words into an ask, in Python, and refuse up front with the code `stats_words.answer` would refuse with; `answer` opens a
  `query_only` connection of its own, reads once, computes the span and the comparison and writes nothing; `stats_words` stays pure and the module
  imports no server code (its id-like pattern is a copy of `mcp_server._ID_IN_WORDS`, held equal by a test). `ask_json` holds ids, period ids,
  ISO days, a configured project's name and `top`, never a count or a person
  (`tests/test_stats_voice.py::test_resolve_refuses_and_names_the_problem`, `::test_the_stored_ask_holds_no_number_and_no_name`,
  `::test_answer_writes_nothing_and_equals_the_words`).
- **A comparison is said for three figures only, and names are said only in `people`, at most two** (2026-11-27, rulings 3 and D26;
  `stats_words.COMPARE_FIGURES` (flow, finished, follow-through), `PROJECT_FIGURES`, `stats._people`'s `wait_rows`, `spoken.person`): the engine
  compares only with the period before, so a comparison of two named spans is two computes on one read, and the words never add (R8): each total
  beside the other with "against", never a difference, a "more" or a "better"; the other figures answer `st_v_no_compare`. A class with no counts says
  why, in the order record not kept (`st_v_out_vs_kept` / `st_v_own_vs_kept`, "… not enough records yet in one of the two. Kept since {day}."), nothing
  came due (`…_vs_none`, "… nothing came due in one of the two."), no outcome known (`…_vs_open`, "… in one of the two no outcome is known for what came
  due."), else the counts (`…_vs`). `wait_rows` groups by the name part, counts added, and `wait_on` is counted by the same name key (fix pass
  2026-11-27, `tests/test_stats_voice_words.py::test_people_says_at_most_two_names_marked_as_others`), so one person written two
  ways is one name; an address alone is "someone"; names are marked `others` and appear in no other figure
  (`tests/test_stats_voice_words.py::test_a_comparison_says_both_with_against`, `::test_people_says_at_most_two_names_marked_as_others`,
  `::test_a_follow_through_comparison_says_why_a_class_has_no_counts`). A comparison whose required sentences hold three-digit counts may pass sixty
  words (ruling R5, OPEN_POINTS); nothing is shed to fit.
- **The spoken span lead is from the resolved dates; the page, `request` and the panel output keep 1s's span words** (2026-11-27;
  `stats_words.said_span`, `span_name`, `SPAN_WORDS`, `_span`): "So far this month.", "In October.", "Since Monday." from the same dates 1s said as
  "November first to November twenty-sixth."; `answer`'s aloud lead is `said_span` (so `stats --figure` and `tasks_stats`' `said` lead with it), `page`
  and `request` are unchanged. `span_name` takes the period and the week start so a custom last week is still "last week"
  (`tests/test_stats_voice_words.py::test_the_spoken_lead_says_the_resolved_dates`, `tests/test_stats_words.py::test_digits_on_the_page_words_aloud`).
  A project's row is built by `_split_row`, the function the split rows use, so the two never differ
  (`::test_a_projects_row_equals_its_split_row`).
- **Effort asked by project says the projects first** (2026-11-27, ruling R6; `assist.FAST_SPLIT`, `stats_words.answer`): asked aloud with split
  project, the answer's core is the span, the order of the projects and the label, the hours optional (sixty words; since the fix pass this month, inside the history, carries no history note, so the order sentence fits); with split none it is word for word what
  the box and the command say, pinned. "What did I work on" resolves effort with split project, so the voice says what the guide promises, and
  "split that by project" after an effort answer gives the by-project answer
  (`tests/test_stats_voice_words.py::test_effort_by_project_says_the_projects_first_and_split_none_is_as_it_was`).
- **`stats.spans` is a file-only list of named spans** (2026-11-27; `definitions.SPANS`, `named_spans(cfg)`, the three YAML files, literal default
  `[]`): `{name, heard_as, start, end}`; a bad entry is skipped and a key two entries share is dropped, so a mistake in his file costs the span, not
  the reader; a span still running is counted to today
  (`tests/test_period_reader.py::test_named_spans_skip_bad_entries`, `tests/test_stats_definitions.py` `FILE_ONLY`).
- **The split rows' engine keys `past` and `due` order rows and are never said** (2026-11-27, the fix pass; `stats._follow_row`, `stats_words._split_rows`):
  `past` is late plus missed plus dropped after the day over both classes, `due` is came over both classes; `went_past` rows come most past first and a row
  with `past` 0 is left out ("which project slipped most" had named a project with nothing when rows were alphabetical), `follow_through` rows most due first
  and a row with `due` 0 is left out, `turnaround` by name. They show in `stats --json` and `tasks_stats`' result, in no sentence
  (`tests/test_stats_voice_words.py::test_a_projects_row_equals_its_split_row`).
- **A follow-through or went-past split answer keeps the span and the first row, and sheds from the end** (2026-11-27; `stats_words.answer`'s split
  branch, `_fit`, `_split_row(floor_note=False)`, `st_v_in_all`, `st_v_past_none`): core is the span and the first row, never shed; further rows up
  to `top` are `extra`; the two totals follow, the first as one sentence "In all. <outside total>" (so shedding it takes the "In all." too) and shed
  first, then the note; a row says counts only, no "Under ten resolved" clause, and the one-project answer is the same row; with no row left the
  span and the totals, and for went past `st_v_past_none` "Nothing went past its day in any of them."; flow and finished with a split and an
  answer with no split are as they were (`tests/test_stats_words.py::test_aloud_holds_no_digit_but_a_year_and_no_task_name`,
  `tests/test_stats_voice_words.py::test_a_projects_row_equals_its_split_row`).
- **The history note aloud depends on the span** (2026-11-27; `stats_words._era_said`, `_begins_before`, `_era_vs`): `answer` says it only for a span that
  begins before `coverage.history_since` (or all time); `page` and `request` keep `_era` for every span. In a comparison "All of it imported …" is said
  only when BOTH spans end before the history, "History since …" when either begins before it, and nothing when neither does
  (`tests/test_stats_voice_words.py::test_a_comparison_says_both_with_against`).
- **A comparison with itself is refused `same`, and a span before the records is one sentence** (2026-11-27; `stats_voice._same`, `PROBLEMS`,
  `assist.STATS_REFUSED`, `st_v_same_span` "That is the same span."; `stats._earliest`, `coverage.earliest`, `stats_voice._before_records`,
  `stats_words.before_records`, `st_v_before_records` "There are no records that far back."): `same` is checked before `_check`, in `resolve` and `follow`,
  so "effort in October against October" says the same-span sentence, not `st_v_no_compare`; a span or comparison span whose last day lies before
  `coverage.earliest` (compared with the engine's `range.to`, since the clamped params cannot tell "ends before" from "ends on the first day") is the one
  sentence. That check is in `stats_voice.answer` only: the Stats box, `tasks_stats` and `stats --figure` still say such a span as its clamped day
  (OPEN_POINTS)
  (`tests/test_stats_voice.py::test_resolve_refuses_and_names_the_problem`, `::test_answer_writes_nothing_and_equals_the_words`,
  `tests/test_stats_voice_fast.py::test_follow_ups_build_on_the_last_ask`).
- **Template counts** (counted 2026-11-27 from `spoken.TEMPLATES`): 30 `st_v_` keys, 129 `st_` keys (`tests/test_stats_words.py` pins 99 + 30); 144
  `st_` keys since 1b's 15 (99 + 30 + 15, pinned beside the figure; counted 2026-11-27 with one read of `spoken.TEMPLATES`: 144 `st_`, 30 of them `st_v_`).
  The count of tagged tasks is said by list: `st_tagged_kind` "{n} of {of} tasks closed in this period have a kind.", `st_tagged_skills` "… have their
  skills set.", `st_tagged_signals` "… have their signals set." (2026-11-27, the whole-stage review's F4; `stats_words._tagged`, `TAGGED_KEYS`; the
  one `st_tagged` it replaced counted the type for every figure). Test: `tests/test_stats_tags_words.py::test_kinds_skills_and_signals_are_said_with_counts`.
- **A tag is no stored mark: what is set, whose and how old are read from the `tags` changes, the keys from the live rows** (2026-11-27, task stats 1b;
  `tags.state`, `stats._task_tags`; the same rule as `task_records.live`): a `task_tags` row is live only while its batch is not undone, because an older build's undo
  marks the batch and leaves the rows. **An untagged task is under no key anywhere**: "(untagged)" ("Not tagged yet") is a list never set, "(none)" ("No
  kind", "No skill", "No signal") a list set empty and counted as tagged, a retired key counts under its replacement and a key in no effective list is
  left out. Tests: `tests/test_stats_tags.py::test_an_untagged_task_is_never_counted_as_tagged` (adversarial: an undone older-build batch, a set-empty
  type, a removed key), `::test_a_retired_key_counts_under_its_replacement`.
- **The panels `kinds` and `signals`, and the splits `type`, `skill`, `signal`** (2026-11-27; `stats.PANELS`, `SPLITS`, `TAG_SPLITS`, `_keys`,
  `_effort_items`, `NOTES` `several_each`, `tags_missing`): the population is Flow's finished plus dropped in the period; effort shares reuse "Where it
  went"'s intervals and a share is None under `FLOOR` tasks; **a count by skill or signal counts a task once under each key** and says `several_each`
  (the page says it under a split panel itself, `STATS_WORD.severalEach`); a tag split or panel carries `tags_missing`, and the figure `st_tags_later`,
  only while no counted task has that list set, and then every 1s and 1v figure is exactly as before (held against the engine of 90459b8 loaded from git).
  Tests: `::test_the_kinds_panel`, `::test_the_signals_panel`, `::test_the_three_splits_on_the_four_panels`,
  `::test_with_no_tags_the_new_panels_say_tags_missing`, `::test_with_no_tags_every_figure_is_as_before`.
- **The counted signals are worked out from the record, and "On short notice" needs a commitment** (2026-11-27; `stats.facts` `counted_signals`,
  `definitions.commitment`): outside deadline, your own commitment, someone was waiting, a step toward a goal, captured by hand, delivered and on short
  notice; a date he only heard and never took on is not short notice (the Task 4 review's finding). `deliverable` is a model-read signal not shown under
  its own name: "Delivered" is `deliverable` and finished. The signals line ranks the model-read rows and says the counted ones only when none has a
  finished task, because the counted ones lead nearly every hand-made task (`stats_words._signals_line`). Tests: `::test_short_notice_is_only_a_commitment`,
  `tests/test_stats_tags_words.py::test_kinds_skills_and_signals_are_said_with_counts`.
- **The kind cell moves "Where it went" only at its floor, and `STATS_VERSION` is 4** (2026-11-27; `stats._estimator`, `definitions.STATS_VERSION`): own
  answer, else the (size, kind) cell when the task has exactly one kind and the cell holds the private floor of answers, pooled toward the size, else
  the (size, project) cell as before, else the size; used only where the size is "checked" so the label stays true. Test:
  `::test_the_kind_cell_moves_only_its_kind`.
- **A `tags` change is no touch and no proposal** (2026-11-27; `stats._people`, `_claude`, `batches.TAG_FIELD`, which is not in `NOT_CHANGES` for the
  engine): People's "touched" and What Claude proposed's count by source leave the one field out, so a backfill moves neither panel (the Task 1
  review's finding). Test: `::test_tags_move_no_live_figure_but_the_estimate`.
- **`STATS_LISTS` cuts the tag lists and the split rows** (2026-11-27; `mcp_server.STATS_LISTS`, `_stats_list`): `kinds.skills`, `kinds.grid.rows` and
  the `split_rows` of flow, follow and days, so a `tasks_stats` result split by skill stays under `TOOL_BUDGET` (about 62 KB at 25 skills, uncut);
  `where.rows` (which also grows with a skill split, about 60 bytes a skill) joined the list in the fix pass. Test:
  `::test_the_tool_cuts_skills_and_split_rows_to_its_budget`.
- **A tag key is named by the owner's configured name, and the words say counts, never a percentage** (2026-11-27; `stats_words._tag_name`,
  `SIGNAL_WORDS`, `TAG_NONE`, `UNTAGGED`, `_signals_line`; the 15 `st_` keys): "Of the eleven finished tasks with a kind, most were …"; every figure a
  sentence says is a key the engine gave (R8). Tests: `tests/test_stats_tags_words.py::test_the_tag_splits_are_said_by_name`,
  `::test_nothing_tagged_still_says_tags_later`, `::test_the_new_words_pass_the_checks`.

**Stage 1t: the tag question on Review**

- **The rule reads only his answers and the derived state, never a model's words** (2026-11-27; `followups.doubt`, `trust`, `_tag_rows`; `tests/test_followups_tag.py::test_the_rule_reads_no_model_words`):
  `asks_json` holds the list, the key and a code (`nothing_fits`, `unproven`, `weak`), never a name; a name comes from the effective lists
  (`tags.lists`) when the entry is read. A list is asked about only while it is the model's (not his) and tagged against today's version of the
  list; his live tag answers (`task_answers`, kind `tag`, the same live condition as `task_records.live`, Check tags' and Review's alike) count
  per (list, key) only under today's version of the list, so a list that changed proves nothing. A kind is asked while it has under
  `definitions.TAG_PROVEN` (5) counted answers (unproven), or once proven while under `TAG_RIGHT` (80 %) were right among the newest `TAG_NEWEST`
  (20) (weak); a task whose kind is set empty is asked "nothing fits"; else the first signal in live order that is unproven or weak. Skills are never asked.
  A proven kind is no longer asked, so a kind that quietly gets worse shows only in Check tags (OPEN_POINTS).
- **Caps and eligibility** (2026-11-27; `followups._tag_rows`, `definitions.FOLLOWUPS_TAG_SHARE` 2 and `FOLLOWUPS_TAG_PER_WEEK` 6, the file-only keys
  `review.followups.tag_share` and `.tag_per_week`; `::test_six_a_week_at_most`, `::test_two_a_day_on_review`): at most `tag_per_week` rows made in
  the last seven owner days (today and the six before; a candidate the cap passed over is never asked), and on Review at most `tag_share` a day
  counting today's live Review answers (`_answered_today`), so an Apply in the middle of a sitting cannot let a third in. A candidate is a task the
  walk saw closed to `done` (reason `close`) or set by a `tagging` batch (reason `tagged`; the last event of a task wins), still done, not closed by
  a merge or an undo, not a Canvas zero, closed within the keep days, with no live tag answer and no tag row ever. `tag_per_week` 0 gathers no
  candidate and runs no tag read at all. The tag step's first read drops every candidate that is not done (arrival tagging touches open tasks)
  before any other read (`::test_arrival_tagging_of_open_tasks_costs_the_job_no_tag_read`).
- **With no tag row in the window every follow-up read makes exactly the statements it made before 1t** (2026-11-27; `followups._tag_ctx`, `waiting`,
  `still_asked`; `::test_no_tag_row_costs_nothing_more`, which loads the module of the stage's base from git and compares the traced SQL): the
  tag reads (`tags.lists`, `tags.state`, today's answers) happen only when a tag row is waiting. A tag row waits only while `_tag_now` holds: the list
  is still the model's, tagged against today's version, and the asked key is still there and in the effective list.
- **The record is the one Check tags writes, and Check tags leaves out a task Review asked** (2026-11-27; `followups.tag_stage`, `tag_asked`,
  `tagging._check_pool`): Right, None of them (stored as `right`, `was = now = []`) and Not sure stage one `followup_answer` of kind `tag` with how
  `review` and a detail `{list: {was, now}, versions}`; a kind named, or a signal said not right, adds a `tag` op under `<id>:tags:<list>` (a signal
  list rebuilt from the live signals less the one, only keys still in the effective list). `tagging` reaches the followups table only through
  `followups.tag_asked` (once any tag row was made for a task, answered or not, it is never in Check tags; a question that lapsed unanswered is then
  checked by neither path). `followups.py` is the one Review-side importer of `tags` (reads only) and still names no tag table in SQL
  (`tests/test_tags_review_guards.py::test_no_review_module_names_a_tag_table`). `trust` and `_answered_today` read `task_answers` in SQL with
  `task_records.live`'s exact condition rather than through `task_records`; a later stage may move both.
- **The Stats tab's follow-up figure counts tag answers, and `stats_days` gains a third key** (2026-11-27; `stats.py`, `stats_snapshot` from
  `followups.KINDS`): the snapshot's `followups_waiting` carries `tag` for a row written by this build.

**Stage 2: the public page** (2026-11-27; design `docs/superpowers/specs/2026-11-25-task-stats-design.md` §11 to §14, §16, §20, §23 "Publishing"; plan
`docs/superpowers/plans/2026-11-27-task-stats-stage-2.md`). This stage is about what leaves the machine. The owner has projects that are confidential: a
failing marker, scrub, folder or one-caller test is a fault in the code, never a test to loosen, skip or rewrite.

- **Visibility is read from the config file only, by `factotum/visibility.py`, and every bad value reads `none`** (2026-11-27; `visibility.of`,
  `setting`, `public_key`, `problems`, `WORDS`): per project `public` and `resume` are `detail` (named, with a public name), `aggregate` (counted,
  never named) or `none`; absent is `none`. `problems` is the one place that says what is wrong, verbatim, and a build refuses on any. A detail
  project whose slug cannot be used is counted as `other`, never named. Tests: `tests/test_public_config.py::test_visibility_reads_both_audiences_and_absent_is_none`,
  `::test_each_problem_refuses`.
- **`stats.select` is the only way into a public compute, and it drops hidden projects and blanks every text BEFORE anything is computed** (2026-11-27;
  `stats.select`, `Record.audience`, `compute(audience="public")` raising "select the record first"; the column table is in
  `tests/test_public_select.py`'s docstring). It builds a new Record field by field, so a new `Record` field or a new column in `stats.read` that
  has no line in `select` is not copied at all (the safe default): give it one (kept shape-checked, mapped, blanked or emptied). Refs become
  ordinals, a batch's cause is cut to `CAUSE_KEYS`, a project is its slug or `other`. `select` raises `ValueError` with the first sentence of any
  `visibility.problems`. **One exception keeps a figure honest:** a kept task merged into a hidden one keeps its active `same_as` with the hidden end
  `None` (so it stays uncounted publicly as it is privately), and one `notion_page` link of no task carries "the install has an imported era" when every
  such link sat on a hidden task. **A later reader of a selected record must not assume a relation's `dst` or a link's `task_id` is a task id.**
  Tests: `::test_select_blanks_every_text_and_maps_projects`, `::test_select_keeps_no_trace_of_a_none_project`, `::test_select_refuses_a_config_with_a_problem`,
  `::test_the_imported_era_is_carried_when_every_notion_link_is_hidden`, `::test_public_numbers_equal_private_with_every_project_shown` (class test 4).
- **The public additions run only under `_Ctx.public`, and every private answer equals the base engine's** (2026-11-27, ruling 8; `stats._months`,
  `_finished_or_worked`, `_public_tags`, `type_grid`, the multi rows' `project` / `types` / `skills`, `months.projects`, `multi.longterm_goals`,
  `follow.lived`). `months` is in `PANEL_FNS` but not in `PANELS`, so no private caller can ask for it; `STATS_VERSION` is still 4. Unnamed work is
  counted like named work (D35). Tests: `::test_the_private_answer_is_unchanged` (loads the base commit's `stats.py` from git),
  `::test_unnamed_work_is_counted_everywhere`.
- **The bundle is safe BY CONSTRUCTION first and by the WALK second** (2026-11-27; `stats_public.build`, `_Allow`, `Label`, `walk`, `FIELDS`, `NUMERIC`,
  `CODES`, `TAGS`, `CLASSES`): no function of `stats_public.py` reads a task row, an engine `name`, an internal project name, a draft, a list key or a
  task id. The tree holds numbers, ISO days, months, codes, public keys (a detail slug or `other`; a kind, skill or model signal as `k1`, `s1`, `g1`
  by its public name; a counted signal by its code; a multi-step task as `m1` within its project) and allowlisted labels only. `walk` then checks the
  finished bytes fail-closed. A new tree field needs its name in `FIELDS` and, when numeric, its normalised path in `NUMERIC`; a new tag or class in
  the template needs `TAGS` / `CLASSES`; a new sentence goes in `WORDS`. Tests: `tests/test_public_scrub.py::test_every_byte_of_the_bundle_is_free_of_every_hidden_string`,
  `::test_each_planted_fault_is_caught`, `::test_the_walk_fails_closed`.
- **The name search: free text is searched whole, after normalising both sides** (2026-11-27; `stats_public._norm`, `_patterns`, `_found`, `forbidden`,
  `walk(…, free=)`): the free texts (the title, the intro, a detail project's DESCRIPTION, an approved highlight) are searched whole for every hidden
  project's internal name, alias (`heard_as`), `public_name`, `public_slug` and `resume_name`, and every counterpart, waiting-on and owner address,
  after NFKC, dropping format characters (category Cf), collapsing white space and casefolding, as whole words in any alphabet. The fixed words and the
  name slots are cut out of the OTHER text before it is searched (the name slots are searched on their own, next bullet). A refusal names its SLOT in
  public keys ("a hidden name in the description of garden-lab") and never the word. Look-alike letters of another alphabet are not mapped (OPEN_POINTS).
  Tests: `::test_the_name_search_is_normalised`, `::test_a_description_is_searched_whole`, `::test_a_hidden_projects_own_public_words_are_hidden`,
  `::test_a_project_named_like_a_kind_still_builds` (a project named like a SHIPPED kind builds).
- **Every NAME SLOT the bundle emits is searched by the walk like free text, and a shipped list name is never refused** (2026-11-27, the whole-stage review's one
  Important finding and its fix pass, then the lead's change in `7913eb7`; `stats_public.name_slots`, `name_conflicts`, `shipped_names`, `walk(…, names=)`,
  `Bundle.conflicts`, `WORDS["name_hidden"]` and `["project_hidden"]`): the walk used to cut every allowlisted label out before searching, so a kind, skill or
  signal public name, or a shown project's public name, that itself held a hidden project's name was never searched (made-up case: an unnamed project
  "Falcon" and an accepted skill "Falcon pipeline"). Now each such name is searched whole, normalised, for every hidden string, and any whole-word hit
  refuses the build. **The one exception: a SHIPPED list name** (Factotum's own default kind or signal: its key and its name, not accepted from a suggestion,
  shown by no other entry of the list; `shipped_names`) is never refused, whether it equals a hidden name or holds one (made-up case: a hidden project "Planning"
  beside the shipped kind "Planning and strategy"); a configured or accepted kind, every skill, a renamed default and a project's public name are refused on any
  whole-word hit. **The labels that failed go to the owner only**, as `Bundle.conflicts` and the refused preview's `private.conflicts` (`[{slot, name}]`, slot
  `kind`, `skill`, `signal` or `project`; nothing of them in a reason, a file, the egress row, a push, the brief, a log line or the command); the reason names
  the slot, never the word, and the page tells him to give the entry a `public_name` or retire it. Tests: `tests/test_public_scrub.py::test_a_name_slot_holding_a_hidden_name_refuses`
  (adversarial), `::test_only_factotums_own_list_names_are_shipped`, `tests/test_publish_markers.py::test_a_refused_previews_conflicts_are_his_only`,
  `tests/test_public_page.py::test_the_refused_preview_draws_his_conflicts`.
- **A public approval answers to the walk, and its flags are per audience** (2026-11-27, fix pass; `highlights.approve`, `stats_public.hidden_in`,
  `highlights.Refused.why`, `highlights.flags(…, aud=)`, `_anchor_auds`): Approve for the public page answers 409 `{detail, why: "hidden"}` when the walk would
  refuse the text, however every flag is ticked (public plus resume too; a resume-only approval answers to the resume's list since stage 3); for a public approval only the anchor's PUBLIC label and
  description count as its own words, so a resume-only word is flagged (`name_like` for a capitalised word, `project` for the whole resume name). Tests:
  `tests/test_highlights_flags.py::test_a_ticked_hidden_name_is_refused_for_every_audience` (renamed in stage 3, which also refuses a resume-only approval), `::test_the_resume_words_are_a_name_on_the_public_page`,
  `tests/test_public_page.py::test_a_hidden_refusal_is_said_in_place`.
- **The signals' gate counts kept tasks only** (2026-11-27, fix pass; `stats_public._kept_signals`, `CHECKED_SQL` reading `detail_json`): the newest Check tags
  sitting's per-signal figures are recounted from its answers on kept tasks, as `tagging.check_answers` counts them; a kept check with no signal answer gives
  `{}` and the gate stays closed. Left as it was: a `tag_checks` row with no batch keeps its stored figures (OPEN_POINTS). Test:
  `tests/test_public_scrub.py::test_a_check_on_hidden_tasks_opens_no_gate`.
- **The overview builds nothing and reads no file of the folder** (2026-11-27, fix pass; `stats_publish.overview`, `_stale(build=False)`, `_path_problem`): Settings
  and `GET /api/stats/public` say "withdrawn" and "unnamed" at once and "changed" only from the daily job's told row (`state.stats.stale_told` holding the
  published hash and another fingerprint), and give the folder's problem from the path alone; the preview, the daily job and every Publish still build and read
  the folder. With the reminder off, Settings cannot say "changed". Test: `tests/test_publish_stale.py::test_the_overview_builds_nothing_and_reads_no_folder_file`.
- **A glance class under its floor says its label first** ("Outside deadlines (coursework): Not enough records yet.", `WORDS["not_enough_of"]`,
  `cap_…`; fix pass item 8; `tests/test_public_scrub.py::test_at_a_glance_says_the_label_first`).
- **Ordinals are numbered only from keys an emitted slot holds, and a switched-off panel is absent from the page AND the data** (2026-11-27;
  `stats_public._Key`, `_number`, `_ordinals`, `_goal_key`): a list key never leaves `build`; the names of a switched-off panel are in no byte and not in
  `new_names`. Test: `tests/test_public_bundle.py::test_a_switched_off_panels_names_are_nowhere`.
- **The floors, the rounding and the gates are constants** (2026-11-27; `stats_public.FLOORS`, `ROUND_TO`, `SIGNAL_GATE`, `definitions.MIN_ANSWERS["private"]`
  and never the file key): counts are a multiple of 5 or "under 5", a follow-through class needs 30 resolved in the lived era, kinds need 50 tagged
  tasks, a type, skill or signal 5 tasks, a model-read signal passes only the newest Check tags gate (five given, 80 % right, counted on kept tasks only). Tests: `::test_floors_rounding_and_gates`,
  `tests/test_public_bundle.py::test_the_bundle_is_deterministic` (sorted keys, the built day the only date, no path in any file).
- **A reopened goal's highlight leaves the bundle while it is open** (2026-11-27, review fix; `stats_public.inputs` keeps a highlight only while the
  engine's facts call its anchor finished). The row stays `approved`; finished again, the sentence returns. Test: `tests/test_public_bundle.py::test_a_reopened_goals_highlight_leaves_the_bundle_and_returns`.
- **`stats --bundle DIR` reads only and writes only into an empty folder outside every git work tree, the checkout and the database's directory**
  (2026-11-27; `__main__._stats_bundle`, `stats_public.folder_problem`; never runs git): a check build, marked, never public. Tests: `tests/test_public_check_build.py`.
- **`config_view` keeps `stats.publish` and the page's title and intro out of `stats_days.config_json`** (2026-11-27; `stats_snapshot._stats_view`). Test:
  `tests/test_public_config.py::test_the_nightly_config_view_holds_no_path`.
- **The page's file-only keys** (2026-11-27; `visibility.LANG`, `INDEXABLE`, `PANEL_SWITCHES`, `THEME`): equal in the three YAML files; title, intro and the
  publish paths are absent there (the example holds commented placeholders). Test: `tests/test_public_config.py::test_the_file_only_keys_are_equal_in_code_and_the_three_files`.
- **`tests/public_world.py` is the stage's marker world** (2026-11-27): later tests build on it and never edit `stats_world` or `tags_world`. A tag key and a
  task id survive `select` by design (`PW.B_SKILL`, `str(PW.GOAL_ID)` are named apart from `PW.MARKERS`); the bundle maps them to ordinals.
- **Highlights: only the owner's approved words are public** (2026-11-27; `highlights.approve`, one caller, `api.stats_highlights_approve`; see inputs.md
  for the run): `text` is written by `approve` alone, the model's `draft` is read by no bundle. Tests: `tests/test_highlights_surfaces.py::test_approve_has_one_caller_and_no_surface_names_it`,
  `tests/test_highlights_flags.py::test_an_approved_text_with_a_hidden_name_never_reaches_a_bundle`.
- **Nothing of stage 2 is reachable by a model** (2026-11-27, ruling 11): no MCP tool, review tool, assistant turn, chat proposal or connector write can
  confirm, publish, download, approve a highlight or change visibility, and visibility is read from the file only. The surface scans are tests:
  `tests/test_highlights_surfaces.py`, `tests/test_publish_routes.py::test_confirm_take_write_and_zip_have_their_callers_and_no_surface_names_them`,
  `tests/test_publish_markers.py`. A new surface that could touch these needs a scan beside them.
- **The preview's route is no public door** (2026-11-27, ruling 10; `api.stats_preview_file`, `GET /stats/publish`): Factotum makes NO sign-in check of its own on
  any page; the gate is Cloudflare Access on the hostname, and stage 2 adds no exposure beyond what `/api/tasks` already has. See ops.md and SETUP §18.

**Stage 3: the resume export** (2026-11-27; design `docs/superpowers/specs/2026-11-25-task-stats-design.md` §15, §11.1, §11.5, §12, §19; plan
`docs/superpowers/plans/2026-11-27-task-stats-stage-3.md`). The export is read by other people and by a model, and the owner has confidential projects: a failing
marker, scrub, walk or tool-refusal test is a fault in the code, never a test to loosen, skip or rewrite. The rule for what is hidden is stage 2's, reused.

- **The resume is a third audience of the engine, on a record selected for it** (2026-11-27; `stats.compute(…, audience="resume")`, `RESUME_PANELS`, `_Ctx.resume`):
  accepted only when `rec.audience == "resume"` (a public-selected record is refused for it and the reverse), panels forced to the public ones, split forced to
  `project`, any span. `_Ctx.public` holds for both selected audiences, so stage 2's additions are computed under the resume too. **The resume-only
  additions run only under `x.resume`**, so every private and public answer is byte for byte the base engine's: `where.rows[].lo`, `hi`, `form`, `at_least`,
  `where.needed_total`, `months.active`, `follow.lived_rows`, and `tagged_by_project` on `kinds.finished_or_worked` and `signals.finished_or_worked`. Tests:
  `tests/test_resume_engine.py::test_the_private_and_public_answers_are_unchanged` (loads the base commit's `stats.py` from git),
  `::test_compute_takes_resume_only_on_a_record_selected_for_it`, `::test_the_resume_additions`, `::test_unnamed_work_is_counted_by_the_one_rule`.
- **The resume's floors** (2026-11-27; `stats._floor`, `_size_checked`, `_where`): a size is checked only with `min_answers["resume"]` (10) answers of its own AND
  `["resume_total"]` (30) in all, else its starting value; kind and project cells need 10; large tasks join the hours at the same test (10 of L and 30 in all;
  the design's §15 says five, §4.5.2 the floor, the stricter reading was built, OPEN_POINTS); an answered task with no size is no size to check; the label is
  `checked` ("estimated from your answers") only when EVERY real size used is checked, else `start`. The private and public label rule is the old `any`. Tests:
  `::test_the_resume_floors`, `::test_an_answered_task_with_no_size_leaves_the_resume_label_checked`.
- **Each audience has its own hidden list, from stage 2's one rule** (2026-11-27; `stats_public.forbidden(conn, cfg, audience="public")`, `visibility.of(cfg, audience)`): a
  project can be named on the public page and unnamed (or absent) in the resume, and the reverse. For the resume the list also holds a hidden project's PUBLIC
  name and its public slug, set or made from the public name (found by Task 1's review, fixed in `6480e20`); for the public audience that extra value is
  None, so the public list is byte for byte as before. A resume-`detail` project's own internal name is not on its own list (stage 2's rule for a detail
  project; the builder never reads an internal name). Tests: `tests/test_resume_visibility.py::test_forbidden_for_the_resume` (adversarial),
  `tests/test_resume_scrub.py::test_a_project_public_by_name_and_aggregate_for_the_resume_is_never_named`.
- **A resume key is a lookup, never text** (2026-11-27; `visibility.public_key(cfg, "resume", name)`: its `public_slug`, else the slug of its resume name, else of its
  public name; the label to print is `visibility.of(cfg, "resume")[name].label`): the export prints the label and never the key. `tag_names` holds the lists'
  PRIVATE names and is read by no resume surface; shown names are `public_name` else `name` of the list entry, by key.
- **`visibility.problems(cfg, "resume")` says the resume's own words** (2026-11-27; `WORDS["no_name_resume"]`, `["same_slug_resume"]`, `["no_slug_resume"]`,
  `["bad_slug_resume"]`, `WHAT_RESUME`); the public sentences are unchanged. One line of `tests/test_public_config.py::test_each_problem_refuses` moved to the new
  resume sentence on purpose. Test: `tests/test_resume_visibility.py::test_the_resume_problems_say_resume_words`.
- **An approval answers to the hidden list of every audience it names** (2026-11-27, ruling a2; `highlights.approve`, 409 `{detail, why: "hidden"}`): a
  resume-only approval of a text holding a name hidden from the resume is refused, as a public one is for the public page. Tests:
  `tests/test_resume_visibility.py::test_a_resume_approval_answers_to_the_resume_walk`,
  `tests/test_highlights_flags.py::test_a_ticked_hidden_name_is_refused_for_every_audience` (renamed from `…_for_the_public_page_only`). **The refusal names the audience whose
  list refused** (fix pass; `highlights.WORDS["hidden_resume"]`, "That sentence holds a name that cannot go in the resume: edit it out."; `approve` checks the public list first, so
  when both refuse the public sentence is said; `why` is `hidden` always). Test: `tests/test_resume_visibility.py::test_the_refusal_names_the_audience_whose_list_refused`.
- **The export is built by Python in one module and read by three thin callers** (2026-11-27; `stats_resume.export`; `api.stats_resume_read`,
  `mcp_server.stats_resume_tool`, `__main__._stats_resume`): one text, byte for byte. It reads through ONE reader (`stats_resume.inputs`: `stats.select(…, "resume")`,
  one `stats.compute`, the engine's own `_worked_days`), and `stats_public` never imports it. Test: `tests/test_resume_surfaces.py::test_the_route_the_tool_and_the_command_give_one_text`.
- **The export stands behind stage 2's search and adds no rule of its own** (2026-11-27, ruling 14; `stats_resume.build`, `Label`, `walk`, `name_slots`): safe by
  construction first, then walked. The builder reads only the fields Task 1's list names; it never reads `tag_names`, an engine `name`, a task row, an internal
  project name, a draft, a list key, a task id or a project KEY as text. `walk` reuses `stats_public.name_conflicts` (with `shipped_names`: a name Factotum ships
  is never refused), `hidden_in` on every free text raw and as written, `_cut` and `_found` over `_patterns(forbidden(…, "resume"))`, and checks that what is
  left after cutting every label, free text and fixed word is only digits, white space and `.,:;%()-/+'`. A new line kind needs its words in `stats_resume.WORDS`
  (the walk cuts only those). The walk's reasons are fixed words; a failed name goes only to the route's `private.conflicts` for the owner's page. Tests:
  `tests/test_resume_scrub.py::test_every_byte_of_every_surface_is_free_of_every_hidden_string`, `::test_each_planted_fault_is_caught`,
  `::test_a_name_slot_holding_a_hidden_name_refuses`, `::test_a_free_text_holding_a_hidden_name_refuses` (all adversarial).
- **His words are one escaped Markdown line** (2026-11-27; `stats_resume.md`): a description, a highlight or a label cannot open a heading, link, tag, fence, list or
  rule; emphasis is left as he wrote it and a bare URL stays text (OPEN_POINTS). Test: `tests/test_resume_export.py::test_his_words_cannot_change_the_documents_structure`.
- **What a model reads from the tool is exactly the text the walk passed** (2026-11-27, rulings 14 and 15; `mcp_server.stats_resume_tool`, `resume_answer`,
  `stats_resume.WORDS["refused_tool"]`): `{text, from, to, cut}`, where `from` and `to` are the span the text covers once built (fix pass; `stats_resume.export` sets `Export.frm` / `to` from the tree's "Covers" days, and the
  route's `from` / `to` / `file` and the download's header follow; nothing set and a refusal keep the days asked; test
  `tests/test_resume_surfaces.py::test_the_span_said_is_the_span_covered`); with nothing set the one fixed sentence (`WORDS["nothing"]`); **a refusal is ONE fixed sentence and
  never a reason, a label, a conflict or a `visibility.problems` sentence** (they name internal projects); a bad span is the dispatcher's `isError` with `WORDS["bad_span"]`.
  The text may leave the machine through the claude.ai connector, as every Factotum tool's result does; the export writes no egress row (it is a read, ruling 8;
  OPEN_POINTS). Tests: `tests/test_resume_scrub.py::test_a_detail_project_with_no_resume_or_public_name_refuses`,
  `tests/test_resume_surfaces.py::test_the_tool_writes_nothing`.
- **`stats_resume` is the second read tool of the stats family, beside `tasks_stats`** (2026-11-27; `mcp_server.TOOLS` right after `tasks_stats`; `chat.FRIENDLY["stats_resume"]`):
  read-only (`query_only`, no `runs`, `settings`, `egress` or `batches` row), listed for the connector, the skill and a chat turn, and NOT in `ASSISTANT_TOOLS` (still
  31), `STATS_TOOLS` (still `("assistant_stats",)`), the Review-only set or an aloud session's list (`_offered` refuses it in both modes). It is always whole JSON under `TOOL_BUDGET` (see the next bullet) and records its digit runs to `stats.jsonl` like `tasks_stats` (ruling a9), so a Stats-box turn that used it is
  not withheld. The pins moved on purpose: `tests/test_assist_schema.py::test_the_connectors_and_the_skills_tools_list_is_bb3ab54s_byte_for_byte` (the names added are
  exactly `["tasks_stats", "stats_resume"]`, both cut out before the byte compare) and `tests/test_stage4_agent.py::test_the_planner_skill_names_the_new_tools_and_phrases`
  (`skill-version: 2026-11-27`). Tests: `tests/test_resume_surfaces.py::test_the_tool_is_listed_where_the_design_says`, `::test_the_tool_fits_its_budget`,
  `::test_the_tool_records_its_figures_for_the_box`.
- **The tool's result is always whole JSON under `TOOL_BUDGET`, and an unexpected error is the one refusal sentence** (2026-11-27, fix pass for the whole-stage and Task 2 reviews;
  `stats_resume._units`, `_longest_first`, `_drop`, `_fit`, `WORDS["too_long"]`, `["cut_one"]`; `mcp_server.stats_resume_tool`): the review measured a long history making the
  uncut text exceed the limit, so the dispatcher cut the JSON itself. Now whole units are left out in order (kinds, skills and signals rows, then multi-step lines without a highlight,
  then highlights, then descriptions; never a heading, total, effort line, commitment line, Other work or method note), the fewest found by halving (about 10 renders, 0.02 s CPU at 500
  units), `cut` counts them; if all of them still leave it over, the text is `WORDS["too_long"]` and `cut` is -1. The span is checked FIRST with `stats_resume.span` (its own sentence,
  `ToolError`); any other exception inside `export` returns `{"refused": WORDS["refused_tool"]}` and prints only the exception's type to stderr (an error's text may hold a
  project's name). Tests: `tests/test_resume_surfaces.py::test_the_tool_always_answers_whole_json_under_its_budget`, `::test_an_unexpected_error_says_the_one_sentence`.
- **The resume's effort line always says its base** (2026-11-27, the whole-stage review's one Important finding; `stats._hours_base` under `x.resume` only: each `where.rows[]`
  row and the panel gain `finished`, `in_hours`, `not_in_hours`, and a key whose finished tasks are all outside the hours gets a row of its own with `share`, `lo`, `hi` and `form`
  None; `stats_resume._effort`, `_effort_line`, `_base`): the review found hours printed beside "Tasks finished: N" that covered only the tasks with a size (or an answer), leaving
  the rest out without a word. Now "up to 10 hours for 7 of the 30 tasks finished, estimated from task sizes, not yet checked against your answers; the other 23 are not in the hours
  (no size, no close day of their own, or counted through their steps)", "for all 2 tasks" when equal, "not estimated; the 2 tasks finished are not in the hours" when none is; the
  export sums nothing (it reads the three fields). A later reader of resume `where.rows` expects `share` and `form` None on such a row. Test:
  `tests/test_resume_export.py::test_the_effort_line_says_its_base`.
- **The number of answers behind checked hours is said once, in the method notes** (2026-11-27, fix pass; `WORDS["from_answers"]` "estimated from your answers" without a number,
  `WORDS["m_answers"]`, `tree["answers"]`): a project's line no longer carries it. Test: `tests/test_resume_export.py::test_the_answers_are_counted_once_in_the_method_notes`.
- **A counted noun reads right at one, with no number words** (2026-11-27, fix pass; `stats_resume._count` over paired `WORDS` entries such as `n_step` / `n_steps`). Test:
  `::test_a_count_of_one_reads_right` (also: no `WORDS` value holds "1" before a plural noun).
- **A multi-step line's tails** (2026-11-27, fix pass; `stats_resume._multi_line`, `_multi_text`): a reached goal with a highlight keeps his words as written, then its month and steps
  (`WORDS["hl_done"]`, `["hl_goal"]` and their `_new` forms after a sentence end); an OPEN line has no span tail (`weeks` only when reached). Tests:
  `::test_a_highlighted_goal_keeps_its_month_and_steps`, the open line in `::test_the_text_reads_as_the_design_says`.
- **`stats --resume` reads only and takes no other stats flag** (2026-11-27; `__main__._stats_resume`, `RESUME_ONLY`; `_open_reading`, never `init_db`). Test:
  `tests/test_resume_surfaces.py::test_the_command_reads_only_and_never_migrates`.
- **The route is a GET on the read connection** (2026-11-27; `api.stats_resume_read`, `GET /api/stats/resume`): never the shared connection or `commit_lock`, no
  `PRESS_ROUTES` / `NOT_PRESS` entry, never 401 or 403; a refusal is a 200 `refused` state for the page, a bad span 400, the download of no text 409. Test:
  `tests/test_resume_surfaces.py::test_the_route_answers_400_and_409_and_never_401`.
- **`tests/resume_world.py` is the stage's marker world** (2026-11-27), built on `public_world` and never editing it: Project D is public by name and aggregate for
  the resume, and `RMARKERS` is every string that must never reach the export.
