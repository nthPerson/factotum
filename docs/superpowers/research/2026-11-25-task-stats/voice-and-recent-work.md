# Task stats and the voice assistant, and what hand-off approval changes (research, 2026-11-26)

Question: the stats design (`docs/superpowers/specs/2026-11-25-task-stats-design.md`) was written against `6cd94ac`. Since
then hand-off approval landed (`6cd94ac..1e397d0`, ten commits), and the voice assistant (stages 0 to 5 and the voice guide)
was already on `main` when the design was written but is barely used by it. What should the design use, respect or
correct, and how should stats and the voice meet?

Method: read the spec (all of §0 to §24), the ten commits' messages, the hand-off approval design, and the code at
`1e397d0`: `factotum/aloud/match.py`, `assist.py`, `guide.py`, `state.py`, `report.py`; `factotum/views.py`,
`spoken.py`, `mcp_server.py` (`ASSISTANT_TOOLS`, `aloud_names`, `ALOUD_RECORDS`), `cards.py`, `egress.py`,
`handoff.py`, `passkeys.py`, `app_push.py`, `webpush.py`, `scheduler.py` (`_expire`, `_review_push`), `api.py`
(`PRESS_ROUTES`, `NOT_PRESS`, `PAGE_TABS`, `_push_approval`), `__main__._not_migrated`, `web/app.js` (`ALOUD_TALK_TABS`,
`aloudSurface`, `aloudStack`, `followPath`), `web/sw.js`, and the tests that pin each. Counts come from the live database
read once through a `mode=ro` URI. Nothing was changed, no command of the app was run, no test was run.

Labels: **[Verified]** read in the code or counted; **[Inferred]** follows from what was read but was not run;
**[Not checked]** said where it matters.

---

## 1. Stale or false statements in the stats spec

| Spec line | What it says | What is true at `1e397d0` | Corrected wording |
|---|---|---|---|
| 8 | "Read against the code at `6cd94ac`" | Hand-off approval (`492cf03..1e397d0`) is on `main` since. | "Read against `6cd94ac`, then checked against `1e397d0` (hand-off approval) on 2026-11-26." |
| 102, 130 | "150 batches, 1,155 change rows"; "497 tasks" | 152 batches, 500 tasks (highest id 501) on 2026-11-26. Orientation only, as the spec says. | Leave, or add "(152 and 500 on 2026-11-26)". |
| 151 (Owner batch) | "A voice add is a `ui` batch." | True [Verified: `by_hand.add` writes one `ui` batch; a voice add passes `cause={"by": "said", "session": …}`, `aloud/assist.py::_capture`]. Not said: (1) a spoken Apply is a `review` batch whose cause has `applied_by: "said"` (Review aloud: `{"kind": "review", "pass", "applied_by"}`; Assist mode: `{"kind": "assistant", "session", "applied_by"}`, `review_mcp.apply` / `assist.APPLY_AS`); (2) every tray Apply since 2026-11-19 carries `cause.staged_by`, a count of rows per origin (`page`, `carry`, `said`, `assistant` (the voice model), `connector`, `skill`) (`tray.apply`); (3) a card the voice model composed and he accepted is a `ui` batch with `cause={"card", "applied_by", "session"}` (`cards.accept`). | Add: "A spoken Apply is a `review` batch with `cause.applied_by = said`; a tray Apply's `cause.staged_by` counts the rows by who staged them, so the VIA_CLAUDE flag is also set for a `review` or `ui` batch whose `staged_by` names `assistant`, `connector` or `skill`." |
| 155 (Source group) | Plaud, Canvas, Email/Mail, Manual, Chat, Claude, Calendar, Planner, "anything else → itself" | A sixth owner-made source exists: `Assistant`, the Source of a task made by accepting a voice card (`cards.CREATED_SOURCE`). 0 such tasks today. A voice dictation ("add a task …") and a model add made wholly from his words are Source `Manual` (`assist._capture`, `assist.model_add` → `by_hand.add`), and their date is a SOFT due (`capture.fields_of`), so they never make a dated commitment by themselves. | Add `Assistant → a Claude conversation` (or its own group "the assistant") to `SOURCE_GROUPS`, and say "Manual includes what he dictated by voice". |
| 232 | Closers by automation: "`canvas`, `planner`, `voice`, `mail-evidence`, `calendar`" | `closed_by = 'voice'` is a **recording** that said a task was done (`sync_file.apply_result`: `batches.apply(…, closed_by="voice")`), 3 rows. A close made through the voice assistant is `closed_by = 'review'` (the Apply's source) [Verified]. | "`voice` (a recording said it was done; not the voice assistant, whose closes are `review` batches with `applied_by = said`)". |
| 63 (non-goals) | "Stats in the voice assistant … Not in this design." | The assistant can already be asked "how was my week". In Assist mode a sentence goes to the model, whose only grounded reader is `tasks_query`: its rows carry no close date (`mcp_server.tasks_query`, row fields id, name, project, status, due, hard, effort, counterpart, waiting_on, why_now, score), it reads only the 400 newest closed rows, and nothing stops it from counting them its own way. So today the voice can give a stats answer the engine would contradict, which §2's first goal ("every surface reads one set of definitions") forbids [Inferred: not tried with a real model]. | See §3 below: a staged proposal, and in the meantime one prompt line. |
| 805-807 (§9) | "Talk stays off it (`ALOUD_TALK_TABS` is inside the frozen controller's cut); leaving Review for it ends a Review-mode voice session as any tab does." | All true [Verified: `app.js` line 119; `aloudSurface`]. Missing: an **Assist-mode** session lives across tabs (stage 2B, Ruling 11), so one started on Today stays live on the Stats tab: the bar is shown, the stack and Talk are not (`aloudStack` and `aloudTalkHtml` both test `ALOUD_TALK_TABS`). `tests/test_assist_page.py` lines 134-143 and 934-937 loop over the eight tabs by name; a ninth tab is in neither loop. | Add: "An Assist-mode session started elsewhere stays live on the Stats tab (the bar, no stack), as on Chat, Log and Settings. Add `stats` to the off-lists of `tests/test_assist_page.py`'s two tab loops." |
| 1084 | "(the hand-off's one-caller rule, with the same kind of test)" | The tests are `tests/test_handoff_surfaces.py::test_the_source_has_one_send_and_no_surface_names_it`, `::test_every_way_of_naming_the_send_reaches_only_its_route` and `::test_the_send_scan_follows_every_way_of_naming_a_function`, over `tests/lookup_helpers.callers` (follows attribute, alias, `from … import … as`, `getattr`, `vars`, `__dict__`). Since 2026-11-25 they hold five functions: `request`, `approve`, `take`, `confirm`, `refuse`. | Name the tests and the helper; see §4. |
| 1188 | "Two taps, as a hand-off's send is." | The hand-off is now three acts: Confirm (mints the token), Send (makes a **request** that starts nothing; `start` is gone, `90bc4d5`), then **Approve** on the card's page, a passkey signature the target machine verifies. | "Two taps, as a hand-off's confirm and send are. (A hand-off also needs a passkey approval since 2026-11-25; Publish does not, §4 of this report.)" |
| 1201 | "`confirmed_by` is `page_tap`" | Correct, and already a value of `egress.CONFIRMED` (the hand-off's send writes it, `handoff.py:945`). Not said: `egress` rows are **pruned after 365 days** (`egress.KEEP_DAYS`, never off, `Scheduler._prune_outside`), and Log → What left shows 7 days. So `stats_publishes.egress_id` will dangle after a year. | Add: "`stats_publishes` holds everything needed by itself; `egress_id` may name a pruned row." |
| 1251-1252 (§14) | "through `notify.providers` and `notify.send_each`, exactly as the review push is (ntfy and the app's own push …) its own tag" | Mechanism right [Verified: `Scheduler._review_push`]. Two facts to add: an app push's `tag` is also sent as the Web Push `Topic` header when it matches `webpush.TOPIC_RE` (`[A-Za-z0-9_-]{1,32}`, `app_push.send_all` → `topic=notice["tag"]`), so a newer push with the same tag replaces an undelivered older one at the push service; and the owner "no longer uses ntfy and wants it gone" (hand-off approval design §3, approach 3), which is why the approval notice goes to the app only. | Give the tag a fixed short value, e.g. `stats` (§4). |
| 1164 (§13.3) | `followPath`'s pattern widened to `/stats/publish` | Right, and the same gap already exists for the hand-off approval notice: its path is `/c/<card id>` (`handoff.approval_notice`) and `followPath` accepts only `^\/(t\/\d+|[a-z]+)?$`, so a tap on that notification with the app already open focuses the window and does not open the card [Verified by reading; "a notification's tap opening the card" is listed as NEVER SEEN in CLAUDE.md]. | Widen the pattern once for both (`/c/\d+` and `/stats/publish`), with one page test each. |
| 1402-1407 (§18) | `_not_migrated` "prints the first nine"; the message pinned "in four places in three test files … `test_holding_cards.py`, `test_outside_schema.py`, `test_handoff_schema.py` (twice)" | It prints the first **eleven** since `9c9bf70` (`missing[:11]`; comment: "a bb3ab54 file's nine tables, then chat_messages.about and aloud_sessions.mode"). Which pins break is decided by how each test makes its file: a test that makes a fresh file with today's `init_db` and drops named tables is NOT changed by new tables (`test_outside_schema.py:120`, `test_handoff_schema.py:140, 146, 155`); a test that uses a file an OLD build made is. The ones that change: message pins `tests/test_holding_cards.py:541` (an `a8b024a` file; exact; today 8 names, so 4 new tables would make 12 and cut `assistant_read.runs_json` unless the slice rises) and `tests/test_assist_schema.py:357` (a `bb3ab54` file; needs `aloud_sessions.mode` still reached); table-set pins `tests/test_holding_cards.py:498-504` and `:507`, `tests/test_assist_schema.py:294-295`, `tests/test_handoff_schema.py:113` and `:190`. | "`_not_migrated` prints the first eleven; raise it by the tables each stage adds (15 after 1a, 19 after 1b, 21 after 2), keeping the comment's reason. The message pins that change are `test_holding_cards.py:541` and `test_assist_schema.py:357`; the table-set pins `test_holding_cards.py:498-507`, `test_assist_schema.py:294`, `test_handoff_schema.py:113, 190`. `test_outside_schema.py:120` and `test_handoff_schema.py:140-155` build their files with today's `init_db` and do not change." |
| 1441 (§19 Tools) | `tasks_stats` "read-only, not `skill_only`, not in `ASSISTANT_TOOLS`" | Right about `ASSISTANT_TOOLS`. Not said: a new shared tool changes the connector's and the skill's `tools/list`, which `tests/test_assist_schema.py::test_the_connectors_and_the_skills_tools_list_is_bb3ab54s_byte_for_byte` holds **byte for byte** equal to `bb3ab54`'s in both write modes. It fails the moment `tasks_stats` (1a) or `stats_resume` (3) is registered [Verified by reading the test; not run]. The connector serves it by default (`server.mcp_http_tools` absent = every tool but two). | Add to §19 and §20: "`tasks_stats` and `stats_resume` change the connector's and the skill's `tools/list`: the bb3ab54 byte-for-byte test is changed on purpose to allow exactly these names added (compare after removing them), never loosened further." |
| 1589 | "an AST test of its callers, as the hand-off's send has" | See row 1084. | Name `tests/lookup_helpers.callers` and the surfaces test. |
| 1660 (§22 Each deploy) | "with no Claude run in flight" | Kinds of `claude` process now: a recording's run (wait for it); Review aloud's and Assist mode's kept-open process (`FACTOTUM_ALOUD=1`; a restart loses only that turn, no wait); a lookup's reader (`claude -p` with WebSearch; a start marks it lost, `outside.lost_at_start`); a **local hand-off** on the Factotum host, which survives the restart only if linger is on, and P0 (`loginctl show-user … -p Linger`) has not been run. Hand-offs are off today and 0 rows exist. | Add: "and no local hand-off live (`GET /api/handoff/live`) unless P0 has shown linger." |
| 1676 (§23) | "`_not_migrated`'s count and the four pinned messages" | See row 1402. | "`_not_migrated`'s count; the two message pins and four table-set pins of §18." |
| 1727 (§23) | "a short tag" | Add the Topic rule. | "a short tag of `[A-Za-z0-9_-]`, at most 32 characters (it is the push's `Topic`)". |

Statements checked and still true: `egress.KINDS` is `("lookup", "source_call", "handoff")` and gains `publish`;
`PAGE_TABS` is the eight tabs with `review, search, chat` in that order; `api.SHORTCUT_PATHS` holds one-segment paths and
`/help/voice` has its own route; `GET /api/stats` exists with `{by_status, cost_7d_usd}`; `_read_conn` exists; the
`assistant` command refuses a file `_not_migrated` names; `python -m factotum mcp` runs `init_db`.

---

## 2. The assistant and the hand-off as data for stats

### 2.1 What exists, what it could show, how many rows, and what is pruned

Counts on the live database, 2026-11-26 [Verified]. "Pruned" is from `Scheduler._expire`, which runs at
`lifecycle.expire_time` and prunes **before** `lifecycle.expire`.

| Table / field | What it could show (private) | Rows today | Pruned? |
|---|---|---|---|
| `aloud_sessions` (`mode`, `assist_ok`, `started_at`, `ended_at`, `end_why`, `items_read`, `presses`, `turn_seq`) | Voice sessions a week, minutes spoken, Review aloud against Assist mode, items read aloud, taps during a session | 3 (2 Review-only, 1 Assist) | Never deleted; `thread_id` set NULL when its thread is pruned |
| `aloud_turns` (`by` voice / typed, `how` matched / answered / claude / noise / dropped …, `what`, timings, `cost_usd`, `heard`, `said`) | What was answered by the fast path against handed to Claude, typed against spoken, ear and reply times | 11 | **Yes**: rows of ENDED sessions older than `review.aloud.turns_keep_days` (file-only, default 90, at least 31, 0 = never; `report.prune`) |
| `aloud_read` | Items read to the end | 5 | No |
| `walks` / `walk_items` kind `review` | Review sittings, items decided per sitting (the spec's Rhythm panel already reads these) | 5 walks / 69 items | No (carried open point: "walks of kind review not pruned"; if a later change prunes them, Rhythm loses its history unless the snapshot counted it) |
| `walks` / `walk_items` kinds `list`, `one` (a session's own lists and focus) | Lists asked for by voice, stepped through | 0 | **Yes**, with the session (`walk.prune_ended`, same keep as turns) |
| `assistant_seen`, `assistant_read` (kind mail, slack, discord, recording, calendar, task, view, lookup, finding, source, handoff) | What the model read on his behalf, by kind | 0, 0 | **Yes**, same keep |
| `chat_threads` origin `assistant` and their messages; `chat_messages.via = 'aloud'` | Spoken conversations; "Said aloud" on a card's thread | 0 threads of that origin; 14 messages `via aloud` (on Review card threads) | Session threads **yes** (same keep); other origins no |
| `cards` (`kind` task / finding / prompt, `state`, `made_by`, `decided_by`, `decided_how`) | What the assistant proposed and what he accepted, discarded or let expire | 0 | **Yes**: waiting cards discarded as `expired` after 30 days (`cards.EXPIRE_DAYS`, not prompts); decided cards deleted after `assistant.cards.keep_days` (file-only, 90, 1 to 3650) |
| `lookups` (`own_words`, `confirmed_by`, `state`, `searches`, `fetches`, `cost_usd`) | Web lookups asked, asked first or sent on his own words, found or failed | 0 | **Yes**, after 365 days unless live (`egress.prune_lookups`) |
| `egress` (`kind`, `confirmed_by`, `ok`) | Everything that left the machine, by kind and on whose say | 1 (`source_call`) | **Yes**, after 365 days, never off (`egress.prune`) |
| `handoffs` (`state` of `handoff.STATES`, `created_at`, `sent_at`, `copied_at`, `result_subtype`, `cost_usd`, `remote_main_moved`, `machine`, `repo`, `where_`, `may`) | Prompts drafted, copied, sent; how runs ended; cost | 0 (hand-offs off) | No (a draft whose build failed is deleted at once, `handoff.draft`) |
| `handoff_requests` (`made_at`, `outcome`: approved, refused, lapsed, unreachable, machine_off, folder_changed, not_approved, unknown …) | Requests approved, refused by him, lapsed, refused by the machine | 0 | No |
| `passkeys` | Nothing for stats (a credential list) | 1 | Only by his Remove |
| `runs` by kind (`aloud-turn` 9 rows, $0.18 at API prices; `lookup`; `handoff`; `chat-turn` 27) | Cost of the voice, lookups, hand-offs; already Log → Usage's | 687 in all | No |
| `batches.cause_json`: `applied_by` (`page`, `said`), `staged_by` (per origin), `by: "said"` on a voice add, `card` on an accept, `kind: "assistant"` on an Assist Apply | **How much he does by voice against by hand**: closes and edits applied by speaking; rows staged by the voice model, a connector, a skill or his hand; tasks added by dictation | `staged_by` totals: page 46, connector 7, assistant 6, carry 1; one batch `applied_by: said` | No |

### 2.2 What the snapshot must count from the first release

The spec's snapshot (§7) records **state at night** and says a missed night stays a gap. The tables above that are
pruned hold **events with their own timestamps**. Counting the events of day D from rows that still exist is exact, not a
reconstruction, until the rows are pruned (at least 31 days for turns, 30 days for an undecided card's state, 90 for
decided cards, 365 for egress and lookups). So the recommendation is a second kind of snapshot row, filled for every day
whose rows still exist:

- `stats_day_counts` with `scope_kind = 'activity'`, one row a day, `counts_json` holding only counts:
  - voice: sessions started by mode; turns by `by` and by `how`; turns handed to Claude; items read;
  - the assistant's cards by `kind` and by what became of them (made, accepted, discarded, expired);
  - lookups asked, asked first (`own_words` 0), sent, by end state;
  - egress rows by `kind` and `confirmed_by`.
- Filled by the same `stats_snapshot` job for yesterday and for any earlier day not yet counted whose rows are still
  inside every keep window (so an outage of a few days is filled exactly, and a day whose rows are gone stays a gap).
  Mark a filled day with when it was counted. This differs from the state rows, which must never be filled later.
- It must run before `_expire`'s prune in the same tick: the spec already calls `stats_snapshot` on the line before
  `expire` [Verified that `_expire` prunes first, then expires].
- Never a text column: not `heard`, `said`, a question, a card title, an egress `what`.

Not needed in the snapshot (never pruned, the engine reads them on demand): `aloud_sessions`, `runs`, `batches`
(and so `applied_by`, `staged_by`, `by: said`), `handoffs`, `handoff_requests`, Review's walks. The one exception worth
counting anyway: Review sittings a day, in case Review's walks are ever pruned (a carried open point).

### 2.3 Where these figures belong on the private tab (stage 1a)

- **What Claude proposed** (§9): add the voice model's cards (made, accepted, discarded, expired, by kind), the rows the
  voice model staged that he applied (`staged_by.assistant` of applied batches, era since 2026-11-19 when the tray moved
  to the server), lookups (asked, asked first, found), and hand-offs (drafted, sent, approved, refused, lapsed; finished,
  failed, stopped, lost). Each with its own `since` (the first session, the first lookup, the first request).
- **Rhythm** (§9): voice sessions a week beside Review sittings, and "by voice" against "on the screen" for Applies
  (`applied_by`). Never a streak.
- **Never public, never resume**: none of these. A hand-off row names a machine and a repository (config), a lookup holds
  his question, a card the model's words; the public allowlist (§11.2) already excludes them, and the class test of §20
  item 1 should plant markers in `handoffs.prompt`, `handoffs.repo`, `handoffs.machine`, `lookups.question`,
  `cards.title`, `aloud_turns.heard` / `said` and `egress.what` as well as the tables it names.

---

## 3. Stats by voice

### 3.1 What the voice is, in the parts that matter here [Verified]

- Two modes. **Review mode** (Review aloud) is `turns.take` and must stay exactly as deployed: `tests/test_review_said.py`,
  the golden walk and the frozen page differential pin it. **Assist mode** (Talk) lives on every tab once started and
  answers a whole utterance first by a fixed table (`match.match_in`: answers, cards, session asks, mode asks,
  references, changes, walks, views, captures), else hands a sentence of two words or more to a kept-open Claude process.
- A view is a list of OPEN tasks (`views.VIEWS`, `_select`); it becomes a walk, its first page is said by
  `spoken.view_words`. There is no view of finished tasks, and a stats answer is not a list.
- Sentences said by the server are `spoken.TEMPLATES` / `assist.SAID` entries: full stops and commas only, no colon,
  semicolon, dash or quote marks as structure, at most 60 words for a view (`MAX_LIST_SAY`), numbers through
  `spoken.view_count` ("four hundred five"), days through `dates.say_day`. Every fixed word is read by the forbidden-words
  test.
- The model's words reach him only through `assistant.clean_sentence` (at most 3 sentences; claim checks). It may not
  name a task (`names_task`); after `assistant_view` it says nothing and **Factotum says the list**.
- The voice guide: every key of the tables in `tests/test_voice_guide.py::TABLES` (COMMANDS, SESSION_ASKS, MODE_ASKS,
  WALKS, CARDS, CAPTURES, VIEW_ASKS, CHANGES, REFERENCES) must have an entry or a `NOT_LISTED` line. **A new table is
  not checked unless it is added to that `TABLES` dict**, so a new table must join it in the same change. What only
  Claude answers goes in `guide.MODEL_ENTRIES`, which the matcher must take none of.
- Aloud tools: `ASSISTANT_TOOLS` is 31 and pinned in about ten places (`test_mcp_aloud.py:117, 660, 664, 794`,
  `test_assist_schema.py:395`, `test_handoff_draft.py:278-289, 356`, `test_lookups.py:348`, `test_mcp_assist.py:661`,
  `test_handoff_surfaces.py:69, 249`, `test_sources_session.py:68, 133`). A Review-only session always gets exactly the
  31. Extra tools are added per process in `aloud_names` (web lookups' two, hand-offs' four), only for `assist_ok`
  sessions, and every one needs a `Record` in `ALOUD_RECORDS` (an `assert` at import).
- `ALOUD_TALK_TABS` (`today, timeline, projects, search, review`) gates both Talk and the stack, and is a one-line
  `const ALOUD_…` inside the frozen controller's cut.

### 3.2 Four ways, each as it would really be built

**(a) Fast-path rows for a few fixed asks, answered in the server's own sentences.**

- Matcher: a new table, e.g. `match.STATS_ASKS`, whole utterances (pattern → (what, period)): "how was my week", "how was
  last week", "how was my month", "how was last month", "how is my follow through", "how am i doing on deadlines". A new
  `Ask` kind `stats` in `ASSIST_KINDS`, tried in `_assist_rows` **only in the `not review` branch** (Assist mode), so
  `match_in` with `assist_ok` False stays `match` (`tests/test_assist_match.py::test_a_review_only_session_takes_nothing_new`)
  and Review mode with `assist_ok` takes nothing new (`review_row`'s `LEFT_OVER` unchanged). Allowed loose like a view
  (it reads only).
- Turn: `assist._stats(T, m)`: calls the engine (`stats.compute` with `panels=` the one or two it needs) on `T.reader`,
  which is already `query_only` (the turn's `mcp_server.Context`). No walk, no focus, no tray, no guarded write: the turn
  records itself as every turn does (`close_turn`, `said`, `convo.record`). `aloud_turns.what` gets the ask's key.
- Words: new `spoken.TEMPLATES` keys (`s_…`), a pure `spoken.stats_words(result, today)` built from the engine's numbers
  only. Rules: counts, never a bare percentage ("fifteen of twenty-two", which also satisfies anti-goal 3 at any base);
  the two follow-through classes always in two sentences, never one figure; "within a day" beside on-time; the span said
  in words ("Since Monday", `dates.say_day`), because the voice's other "this week" means two different things already
  (forward for `due` in `dates.resolve_window`, the seven days ending today for `added` and `freed` in
  `views._back_window`); no task name, no project name unless the owner's own config name, no person; at most about 40
  words, then "More on the Stats tab."
- Guide: a group (e.g. "How it went") with entries read from `STATS_ASKS` by key; `STATS_ASKS` added to the test's
  `TABLES`; `can_say` examples may gain one.
- Page: nothing. The reply's clips come through the say answer that exists. The frozen controller, `ALOUD_TALK_TABS` and
  the Review differentials are untouched.
- Pins touched: none of the 31-tool pins, none of Review's recordings; `tests/test_catalogue.py`'s 62 utterances must
  still route as pinned (none is a whole stats ask; checked by reading the list).
- Cost: free (no Claude run). Latency: one engine read per ask on the turn's connection (the spec estimates tens of
  milliseconds for a year of change rows) [Not measured].
- Risk: low. What could go wrong is wording, and every sentence is a template the tests read.

What he would hear (shape only; figures invented):

> "How was my week?"
> "Since Monday. You finished eleven and dropped two. Fourteen came in. Twenty-nine are open, three of them overdue.
> More on the Stats tab."

> "How is my follow through?"
> "This month. Outside deadlines, nine of eleven on time and one within a day. Your own commitments, four of five on time."

> (below every floor, or nothing due) "This month nothing you had taken on came due."

**(b) A read tool for the assistant's model over the engine.**

- Two forms. (b1) The model gets `tasks_stats` and speaks the numbers itself. (b2) A tool shaped like `assistant_view`:
  the model picks a period and a panel from closed values (period words only as he said them, through the
  `assistant.owners_span` rule), and **Factotum says the sentence of (a)**; the model says nothing more that turn.
- Needs: a conditional tuple in `aloud_names` for `assist_ok` sessions only (never the Review-only 31); a `Record`
  (`ids` the goal ids it returns, or none; `others` True when goal names or people are in it); an `ALOUD_DESC`; an
  `ASSIST_ONLY` entry so Review mode refuses; an `ASSISTANT_SAID` answer; a prompt line in `prompts/assistant.md`;
  `guide.MODEL_ENTRIES` lines ("how did this month compare with last month"). Every exact pin of the extended tool lists
  (`test_handoff_surfaces.py:69` "37", `test_handoff_draft.py:278-289`, `test_sources_session.py:68, 133`,
  `test_mcp_aloud.py:794`) changes on purpose, unless the tool sits behind a switch that is off when absent, as hand-offs
  do. The result must fit `TOOL_BUDGET`.
- Cost: an `aloud-turn` each (9 measured turns cost $0.18 at API prices, about two cents a turn).
- Risk: (b1) is high. Nothing holds a model's own sentence to the anti-goals: it can merge the two follow-through
  classes, give a rate without its count, or call a recording's date his commitment; the claim checks look for staging
  claims, not arithmetic. (b2) is low and is (a) reached in other words.

**(c) Talk on the Stats tab.** Add `stats` to `ALOUD_TALK_TABS`. Needs: an edit inside the frozen controller's cut, the
two pinned tab loops in `tests/test_assist_page.py` changed, the stack's third column (`body.assist-on` grid, 340 px)
fitted beside the charts and checked at the widths CLAUDE.md lists as never looked at. It gives nothing (a) does not: a
session started anywhere already lives on Stats, and Talk there would start a session whose focus and lists are about
tasks, not panels. Not recommended.

**(d) Nothing.** Leaves today's gap: the model, asked how his week went, answers from `tasks_query` rows with no close
dates. If chosen, at least one prompt line: "You cannot give statistics: say that the Stats tab has them."

### 3.3 Recommendation, as a proposal to put to the owner

- **Now, in stage 1a:** one line in `prompts/assistant.md` saying the model cannot give statistics and should say "Ask
  how was my week, or look at the Stats tab" (the second half only once (a) exists). This keeps the voice from
  contradicting the tab from the day the tab exists. It is a prompt change, so the said recording's pinned lines must
  stay as they are.
- **Stage 1v, its own small deploy after 1a has been used for a while** (so that Open 1 to 4, which change follow-through,
  are answered first): way (a), Assist mode only, about six fixed asks, free. In words for him: "When Talk is on, you
  could ask 'how was my week' or 'how is my follow-through' and hear a few numbers, the same ones the Stats tab shows,
  in two or three short sentences. It costs nothing and does not change Review aloud."
- **Later, optional:** (b2), so a question in his own words ("how did November compare with October") reaches the same
  sentences through the model. Never (b1). Not (c).

---

## 4. Patterns from hand-off approval

| Pattern | Reuse in stats? | How |
|---|---|---|
| A passkey (Face ID) in front of an outward act | **No for Publish.** | The approval exists because a takeover of the Factotum server must not be able to run anything on another machine, so the proof is checked by the target machine (design §3, approach 4 was declined because Factotum checking its own tap protects nothing against a takeover). Publish writes a folder on the same machine; the boundary is his own commit and push. A passkey Factotum checks itself would only stop someone holding his signed-in session but not his phone, who could still not publish anything. Instead: name Publish and Download in the spec as candidates for the app's own Face ID lock (the next planned design, reusing `passkeys`), so that design can decide whether outward acts ask again. |
| Structured values in Settings, validated on both write paths (`handoff.folders`: dedicated routes and `PUT /api/settings` refuse a bad value whole; the file's old `folders` are **ignored and said so**, `WORDS["file_folders"]`) | **Keep visibility in the file**, as the owner decided. | The precedent is "one home, the other ignored with a sentence", never both, which agrees with CLAUDE.md's "a Settings-tab override hides a YAML edit". If visibility ever moves to Settings, it moves whole, the file's values are ignored and the page says so, and both write paths validate. Settings → Stats showing the effective values read-only (as the spec says) is the same shape as Settings → Hand-off's machine list. |
| The approval notice: short tag `ho-<n>`, no buttons, `ttl` the seconds the request has left (60 to 3600), urgency high, app push only | **Yes, adapted.** | The staleness reminder: tag `stats` (fixed; as the Web Push `Topic` it replaces an undelivered older reminder at the push service, which suits "one push per episode"), no buttons, urgency `normal` like the review push, a TTL of about a day (the review push uses 14400 s). Through `notify.providers` as the spec says; ntfy only if he still has it configured. |
| The `egress` row written and committed before anything leaves | Already in the spec. | Add that the row is pruned after a year (row 1201 above) and that `confirmed_by` `page_tap` exists. |
| One caller, checked through `tests/lookup_helpers.callers` | **Yes, for three functions.** | (1) The highlight approval writer: one caller, its route. (2) The Publish write (`take` the token, write the bundle): one caller, the publish route (and download's). (3) The confirm that mints the token: one caller. Plus the any-surface test: no tool on any surface (chat, connector, skill, aloud), no spoken word, reaches them; a scan of `factotum/aloud/`, `chat*`, `mcp_server.py`, `review_mcp.py` for their names, as `test_the_source_has_one_send_and_no_surface_names_it` does. |
| The claim before the outside call, and one at a time in the process (`handoff.held(hid)`) | **Yes.** | Two confirms from two devices can each be followed by a Publish before the first has finished writing the folder (the token is single use, but the file writes run with no lock). Hold Publish and Download in an in-process `held("publish")` (409 `busy`), as approve and refuse are held. |
| A summary kept exact or refused whole, drawn through `esc()` | Already the spirit of the preview ("exactly the bytes Publish would write"). | No change. |
| Reading by card id (`GET /api/cards/{id}/handoff`, the page asking the server, the session cache only a shortcut) | Little. | The reminder's path is a page (`/stats/publish`), not a card. A one-line Today group while the page is stale, as Today lists live hand-offs ("Sent to Claude Code · N"), is an option beside the brief's line. |
| `NOT_PRESS` sentences for Settings routes ("Settings: … no task or item changes.") | **Yes.** | Every stats POST that is not a tag edit: `NOT_PRESS` with such a sentence. The tag check's corrections apply a task batch through a helper that commits: `PRESS_ROUTES` and `_press_first`. |
| Refusals as keys from a fixed table, words from `WORDS` | Already the spec's shape (folder refusals in fixed words). | No change. |

The next design, the app's Face ID lock, reuses `passkeys` (its docstring: "a lock on the app itself will use the same
keys"). The private Stats tab (people, follow-through) is exactly the kind of page such a lock protects; nothing in the
stats design needs to wait for it.

---

## 5. What else in the recent work changes the stats design

**Stage plan.**
- Add the prompt line of §3.3 to 1a, and stage 1v (fast-path stats by voice) as a proposal after 1a.
- 1a's snapshot gains the activity rows of §2.2 from its first night; their figures appear on the private tab in What
  Claude proposed and Rhythm (§2.3).
- 1a also registers `tasks_stats` as a shared tool, so the bb3ab54 `tools/list` byte-for-byte test changes in 1a, and
  again in 3 for `stats_resume`.

**Deploy steps (§22).** Since hand-off approval: the merge-and-restart line of SETUP §18 is unchanged; add "no local
hand-off live unless P0 (linger) has been seen"; a lookup reader in flight is marked lost by the start (no wait); a
kept-open voice process loses only its turn. A wait for a server or a suite is one look, never a loop that greps its own
command line (CLAUDE.md, 2026-11-24 and 2026-11-25). The owner's hand-off checks P0 to P4 are still to run on his
machines; a stats deploy does not touch them, but should not share a session with them.

**Schema (§18).** Additive as planned; `_not_migrated` and the pins as in §1. If the activity rows of §2.2 go in
`stats_day_counts`, no new table is needed for them.

**Conventions checklist (§23) additions.**
- Registering a shared MCP tool changes the connector's and the skill's `tools/list` (the bb3ab54 byte-for-byte test).
- A new matcher table joins `tests/test_voice_guide.py::TABLES`, or the guide's completeness rule silently skips it.
- Stats by voice in Assist mode only; Review mode's answers and `turns.py` untouched.
- A new aloud tool changes about ten exact pins of the tool lists and needs a `Record`; a Review-only session keeps 31.
- `closed_by = 'voice'` is a recording, not the voice assistant.
- A push tag is a `Topic`: `[A-Za-z0-9_-]{1,32}`, short.
- `followPath` widened once for `/stats/publish` and `/c/<id>`.
- Publish and Download held one at a time in the process.
- An `egress` row lives a year; nothing reads `stats_publishes.egress_id` as if it must exist.
- The two Talk tab loops in `tests/test_assist_page.py` list the new tab among the off tabs.

**Not checked.** Whether the engine's read is fast enough for a voice turn (not built); how the real model answers a
stats question today (no paid run); whether an iPhone delivers a push tagged `stats` (Apple refused `passkey-check` once,
unexplained; `review` and `test` are delivered); the hand-off approval notice's open-window tap (inferred from
`followPath`, never seen).
