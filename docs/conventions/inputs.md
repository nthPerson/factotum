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
