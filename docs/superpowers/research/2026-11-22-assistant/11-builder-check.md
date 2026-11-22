# The builder check of the design's first draft (2026-11-22)

An Opus reader who had seen none of the earlier conversations read `docs/superpowers/specs/2026-11-22-assistant-design.md` as first drafted and reported every place it would have had to stop and ask. Its findings were folded into the design afterwards; this file is the record.

## Verdict

Plannable with a short list of fixes. Stages 0 and 1 could be planned almost as written. Stages 2 to 5 need about a dozen clarifications, nearly all of which a builder could settle. Only two things need the owner: D22 (does a finished hand-off suggest a close?) and Q3 (how Claude Context lets a program sign in), which the design already flags as blocking stage 4. Of 17 claims about today's code checked against db5dfbc, 16 hold: the press calls at api.py:918/959/1031/1045, date.today() at api.py:548, LIMIT 400 at mcp_server.py:326, Later kept in the brief's urgent groups at brief.py:63-65, last_reviewed_at at review_decide.py:447, the 28-tool pin at test_mcp_aloud.py:108, runner._env copying the whole environment, KillMode=control-group, Timeline's Overdue taking soft dates at app.js:2246, render() ending the session when leaving Review, the capture keydown listener working only on Review, STALE_S=1800, 1,858 tests in all with about 993 in the Review, aloud and tray files, 34 SQL lines naming the pass tables in five test files, the four schema-version pins equal to 2 in test_usage.py:182-207, and the line ranges in review_pass.py and db.py. The one that does not hold: by_hand.add already takes fields=. One recorded decision, D22, is arguably contradicted. Every other decision in 10-decisions §3 and §4 is met, though the always-on time limit is written as settled while Q4 still asks it.

## Contradictions inside the draft

- 5.3 says that in Review mode 'the existing rule stays the only rule' (said_by and /api/aloud/said), but 5.6 runs focus_decide, focus_edit and focus_undo with need_heard on, which checks aloud_sessions.focus_heard. Nothing makes the Review path set focus_heard.
- 5.14 states 'Always a wall-clock limit in hours, enforced by the wrapper' as settled, while 12.2 Q4 still asks the owner whether some runs may have no bound at all.
- 5.14 (and N6 §2.6) says a finished hand-off is offered on Review and 'suggests no close', but D22 as recorded (00-feature-set §7.2 row 22, adopted in 10-decisions §3) says 'Suggest closing or updating the task on Review; never close it'.
- 5.6 lists 'The 22 read tools of today: Unchanged', but 5.7 and 5.15 require every tool call that returned others' text to write assistant_read, and assistant_seen to hold every task id the server handed the model. Both require changing those tools.
- 5.7 says by_hand.add 'gains fields= and cause='. by_hand.add already has fields= (by_hand.py:111), and that path cannot carry the reminders the same sentence relies on.
- 5.10 draws the bar and the stack on 'an opened task', but today on a phone body.page-on hides .aloud and render() pauses a session under a task page. Only the second is said to change ('render no longer ends or pauses one').

## Decisions not met

- D22 (10-decisions §3 rows 19-26, i.e. 00-feature-set §7.2 row 22: 'Suggest closing or updating the task on Review; never close it'): the design offers the task on Review with 'A hand-off finished' but explicitly suggests no close. The 'never closes' half is met; the 'suggest closing or updating' half is reversed without being recorded as a My call in 12.1.
- §4 (hand-off budgets: 'the flexibility to cap the run or leave it uncapped'): met for the dollar cap, but 5.14 adds an unconditional wall-clock limit as settled. 12.2 Q4 asks it as an open question, so the document is internally inconsistent rather than in conflict with him.

## Questions for the owner

1. D22: should a finished hand-off suggest a close on Review? 00-feature-set §7.2 row 22, which 10-decisions §3 adopts as D22, says 'Suggest closing or updating the task on Review; never close it.' Design 5.14 (following N6 §2.6) offers the task with 'A hand-off finished' and 'suggests no close'.

   Where: 5.14 Tracking; 10-decisions §3 row 19-26; 00-feature-set §7.2 row 22

   Suggested: Either record 'no suggested close' as a My call in 12.1 (it follows the planner.NON_PROVING precedent), or have recommend() offer done or update for handoff_finished. CLAUDE.md notes he has not yet been asked about the close rule.

2. Q3: how does his Claude Context server let a program sign in (a read-only bearer token, or OAuth)? Stage 4's sources.py, mcp_http.py auth and source-check cannot be planned without it. The design already says stage 4's plan waits on this.

   Where: 12.2 Q3; 5.13; 9.5

   Suggested: Plan stage 4 with bearer only and keep 'oauth' refused by the validator until he answers.


## Questions a builder could settle (each with the checker's suggestion)

1. Q1, Q2 and Q4 are open, and each changes what gets built. Q1 changes resolve_window. Q2 changes the overdue view's order and whether S2 ships in stage 0. Q4 changes the wrapper. Meanwhile 5.14 states 'Always a wall-clock limit' as settled.

   Where: 12.2; 5.8 S2; 5.14; 9.1 'Leaves ready'

   Suggested: Build each recommended (a). Ship S2 in stage 0 and show it at stage 0's review. Reword 5.14 to say 'Q4 (a), recommended'.

2. In Review mode, what decides whether the model's focus_decide, focus_edit and focus_undo pass 'heard'? 5.3 says the existing rule (review_pass.said_by, /api/aloud/said) stays the only rule in Review mode. 5.6 says these tools run with need_heard on, which checks aloud_sessions.focus_heard. Nothing says /api/aloud/said sets focus_heard.

   Where: 5.3 read-out rule; 5.4 guard; 5.6 tool table

   Suggested: In Review mode, need_heard reads said_by for driver aloud, or /api/aloud/said also writes focus_heard with the Review walk's token. Pin today's Review aloud behaviour with a test.

3. Stage 2 makes list walks, and the tray can be applied by voice or tap in Assist mode. But walk.after_apply for every live walk is listed as stage 3. Without it, an item Later'd in a list turns back to 'waiting' after an Apply. And which batch source and cause does an Apply from Assist mode write, given the cap rules key on review batches and applied_by?

   Where: 9.3 vs 9.4; 6.3 'Apply'; CLAUDE.md 'A review batch names who applied it'

   Suggested: Move walk.after_apply for list and one walks into stage 2. Apply from Assist mode through the same tray.apply with source 'review' and cause {kind: 'assistant', applied_by: 'said'}, so HAND_APPLIED still matches.

4. Which rows of the fast-path table does stage 2's match_in carry, and which wait for stage 3? The table includes 'what's waiting' (cards, stage 3), 'step through them' and 'go through them' (walk.step, stage 3), the Walk rows, Capture and Card.

   Where: 5.5 table; 9.3; 9.4

   Suggested: Stage 2 carries Answer, Session (minus 'what's waiting'), Mode, Reference (minus step/go through), Change and View. Stage 3 adds Walk, Capture, Card, 'what's waiting' and stepping. Until then an entry not yet built is 'not understood'.

5. Do the '22 read tools, unchanged' write assistant_seen and assistant_read? W4 lets the model name only ids the server gave it, and 5.7 says every tool call that returned others' text writes an assistant_read row. As written, only assistant_view records ids.

   Where: 5.6 tool table; 5.7 'What the session has read'; 5.15 assistant_seen; W4

   Suggested: Wrap every tool in aloud mode so it records the task ids it returned and an assistant_read row, through the aloud server's writer. A test lists the tools and checks each one records.

6. What happens when a view finds nothing? Is a list walk with zero keys made, which by 'a new list ends the old one replaced' would destroy the working list, or is nothing made?

   Where: 5.2 'Which walks live at once'; 5.9 'Nothing found'

   Suggested: Make no walk for an empty result. Keep the working list and focus, and say the 'Nothing …' sentence.

7. In Assist mode, when the model cannot run (review.aloud.sentences off, the session's $1.00 spent, no claude login), what do the long-form asks get?

   Where: 5.5 'Not understood'; 5.6; 5.17 assistant.enabled

   Suggested: Use today's Assistant.why_not sentence as one fixed reply, then the miss ladder that names the short forms. Assist mode stays on, fast path only.

8. What is n in '{n} more after it' for a pick? Ask 1's trace says 'Two more after it', but most_important covers every open, offered task, which could be dozens. And what does 'more' read on a pick?

   Where: 5.8 shapes; 5.9; section 7 Ask 1, Ask 2

   Suggested: n is the view's total minus one (ViewResult.total). 'More' reads the next page of three from place 2. Fix the trace's numbers.

9. The 'heard' report and the device that holds the session: POST /api/assistant/heard takes only {token}. What stops a page that is showing the remote bar, or one tab of two, from marking the focus heard? W2 depends on only the listening device counting.

   Where: 5.3; 5.16 /api/assistant/heard; W2

   Suggested: The body carries the session id. The route refuses (409) a session that is not the live one, and refuses a page that did not start or take over the session (a page token handed out at /api/aloud/start).

10. The yes to a lookup: does the bar's Yes tap go through /api/aloud/say (answer), or through POST /api/lookups/{id}/confirm with a token? If the latter, the token must reach the page, which breaks the existing rule that a question's token never leaves the server.

   Where: 5.11 step 5; 5.16 lookups confirm

   Suggested: The bar's Yes and No go through the say route as today, which is page-only. The /confirm route is only for the card's edited question, and its token is that lookup row's own.

11. 'A model sentence that names a task of that turn's list is dropped': what counts as naming a task, so a test can check it?

   Where: 5.6 'The reply checks stay'

   Suggested: A case-folded whole-word match of the task's short name (or of its first five words) inside the sentence, after spoken.flat.

12. What happens when assistant_view is called twice in one turn, or with step in stage 2?

   Where: 5.6 assistant_view

   Suggested: One view per turn: a second call is refused with a fixed result. step is refused until stage 3.

13. 'At once, when the card lands within 8 s and the session is in a pause': does 'pause' mean the session's Paused state or a gap with nothing said or asked? The same paragraph also lists Resume as a pause.

   Where: 5.11 'When it is said'

   Suggested: Define a 'gap': nothing playing, no question pending, no reply in flight, page shown. Never in the Paused state, except right after Resume.

14. Capture with a time ('remind me to … at 5') needs a reminder in the same create. by_hand.add already takes fields= (the design says it 'gains' it), but its fields path drops anything outside FIELD_KEYS and has no way to pass the change's 'reminders'.

   Where: 5.7 'A task added by voice'

   Suggested: by_hand.add gains reminders= and cause=, putting the reminders on the create change; only cause= is truly new.

15. On a phone, today's CSS hides the aloud bar on the task page (body.page-on .aloud { display: none }), and render() pauses a Review session under a task page. The design draws the bar and the stack on an opened task.

   Where: 5.10 table 'an opened task'

   Suggested: Stage 2(d) removes the page-on rule for the bar and stops pausing on ui.page, and says so. Check at 390 px.

16. Is there one 'owner's day' function or two? definitions.today(cfg) is new, and review_queue.today(cfg) already exists and is required by every Review route.

   Where: 5.8 definitions table

   Suggested: definitions.today is the one, and review_queue.today calls it, so Review's answers are unchanged.

17. Where does handoff_finished go on Review? It needs a reason code in lifecycle.review_reasons or review_queue.flags, a place in order_key, and the options it offers. Every evidence reader that lists kinds to leave out needs it added too (planner, review_cards, mail triage).

   Where: 5.14 Tracking; 5.15 evidence row

   Suggested: Add a flag 'handoff' among the New reasons. Its options are Keep, Done and Later. The planner excludes the kind, and so does every reader that excludes mail_new.

18. python -m factotum assistant "words": does it take over the live session, run paid model turns, and migrate (init_db) against the live database?

   Where: 5.7 'The core without the page'

   Suggested: Fast path only unless --sentences is given; requires --db or refuses while the service holds a live session; never migrates (like aloud-report).

19. Migration 3 and init_db order: SCHEMA will create walks and no longer create review_passes. How does migration 3 behave on a fresh database where the old tables never existed, and on one where walks already exists but is empty? It also must set sqlite_sequence so new ids follow the copied ones.

   Where: 5.15 'Changed'; 9.2 step 3

   Suggested: The migration copies only when review_passes exists, sets sqlite_sequence for walks to the maximum copied id, drops the old tables and the index, and is a no-op on a fresh database. Test all three cases.

20. assistant.allowed is a dict-valued Settings key. Today's Settings keys are scalar controls with MINIMA and CHOICES, and PUT /api/settings has no shape validation for a dict.

   Where: 5.13 'Tuned in Settings → Sources'; 5.17

   Suggested: Add a dedicated validator in config, called by PUT /api/settings for that key, that refuses undeclared ids or tools and caps over a maximum. Add the key to SETTINGS_KEYS and DEFAULTS as {}.


## Answered in the notes, missing from the draft

1. The hand-off scheduler's poll interval and stall threshold are not in the config table.

   Where: 5.14 'Tracking'; 5.17

   Suggested: N6 §2.6 names handoff.poll_seconds and stall_minutes. Add both to 5.17 as file-only keys with their defaults.

2. Several details the plans need live only in the notes: walk.py's exact signatures (N1 §2.5), which of the 62 catalogue utterances take the fast path (N2 §2.5), the message's new fields mode/focus/list/walk/card (N2 §2.6), every template key and singular form (N3 §2.7a), the fields of screen_lists' groups (N3 §2.5), and the paid checks C1 to C10 with their ceilings (N6 §5).

   Where: 5.2, 5.5, 5.6, 5.9, 5.8, 9.6

   Suggested: Copy the N1 §2.5 signatures and the N2 §2.6 field list into the design, or add an appendix that points to them. The plans can cite the rest.


## The drafter's own record: conflicts between the six notes and how each was resolved

- A1 Walk and focus function names: N2 assumed walk.make/cursor/items, N6 walk.focus, N5 focus.current. Resolved to N1's interface, with focus readers in one module, aloud/focus.py (current, task_id, read_out).
- A2 Focus token: N2 needs a revision raised on every cursor change, but N1's rev is raised by every walk write and would drop good turns. Resolved with a new column walks.cursor_rev (this document's addition).
- A3 When a new list becomes the working list: N2 at once, N1 only once read out, N4 a pending list drawn while its clips play. Resolved to N1 and N4 with pending_walk_id on the session row; until read out, a place resolves against the old list's stored order and the task becomes a walk of one (this document's mechanism).
- A4 Which list rows were read: N2 and N4 assumed a field, N1 stored nothing. Resolved with walk_items.read_at and walk.mark_read (this document's addition).
- A5 Views call shapes: N1 assumed ids, N2/N5/N6 assumed sayers that take a connection, N3's functions are pure and return keys. Resolved to N3's shapes plus two wrappers, views.say_task and views.say_page; the walk stores parts and left-out counts beside the keys.
- A6 'Read them again': the feature set called it a new ask that re-runs the view, N2 a reference. Resolved to N2: it reads the stored list from the top, so numbers keep their meaning.
- A7 Strip length: N2 six, N4 four. Resolved to four.
- A8 Routes: N2 wanted everything under /api/assistant/* with /api/aloud/* aliases, N4 kept /api/aloud/start with new fields. Resolved: today's /api/aloud/* paths stay and gain fields; only new things get /api/assistant/*; no aliases.
- A9 Session budget: N2 counted readers and drafters against the $1.00 session cap, N5 gave lookups their own bounds, D23 lists the budgets apart. Resolved: apart; Usage shows both under the session.
- A10 A composed task in stage 3: N2 used today's suggestion card in evidence, N5 the cards table and never evidence. Resolved to N5: cards, kind task, from stage 3.
- A11 Card names and kinds: N2 cards.put/restore, N6 card.create and kind handoff, N4/N5 kind prompt; the mark was stored twice. Resolved to N5's names and kind prompt; the mark lives only in handoffs.read_json.
- A12 The card just said: N2 on the session row, N5 cards.last_named, N4 cards.said_id. Resolved: one store on the session row, read by cards.last_named.
- A13 Question kinds: N2 choice and gate, N5 lookup and note. Resolved: choice, lookup, note beside today's four.
- A14 Tool-list pin: N5 keep 28, N6 grow to 32, N2 rewrite. Resolved: N2 owns it; rewritten in stage 2 and grown on purpose in stages 3 to 5, including N6's fourth tool handoff_folders.
- A15 Entering the Review tab during a session: N2 switches to Review mode, N4 does not. Resolved to N4; only 'Review aloud' or 'back to review' switches.
- A16 Today/Timeline arrangement: N4 kept it in the page, N3 moved it to Python. Resolved to N3; the page only draws.
- A17 N5 used assistant.sources for both the file's declaration and the Settings dictionary, so a Settings value would hide the file's. Resolved: the Settings key is assistant.allowed.
- A18 Record of what a session read: N6 assumed session.read_record from N2, which named no store. Resolved with a new table assistant_read, written from stage 2 (this document's addition).
- A19 Routes the page needs that no note listed (a session walk's move and decide, strip and walk reads, a hand-off's edit, copy and stop, machine readiness) were added to the routes table.
- A20 The feature set, written before the decisions, routed Claude Context through a reader, asked a yes before every lookup, left out whole pages and left Review's pass alone. Resolved by D2, D3, D13 and approach C; section 6 is written for the decisions.
- A21 Media keys off Review: left out by the feature set, acting wherever the bar shows in N4. Resolved to N4; unproven on his phone.
- What a session walk offers: N1 listed done, drop, later, pin, long-term, due, remind, note; N2 listed done, drop, later, reopen plus edits. Resolved as one merged list in the kinds table (never keep, rec or keep_all).

## The drafter's own record: calls made

- Added walks.cursor_rev, walk_items.read_at, aloud_sessions.pending_walk_id and the assistant_read table to make the notes' interfaces meet (this document).
- New Settings key assistant.enabled, on when absent: the Talk button appears at stage 2's deploy wherever Review aloud is already on (this document).
- Ask 5 gets no 'everything, or one project?' question: assistant_view gains step in stage 3, the count is said and the walk begins, bounded by the checkpoint (this document).
- Lookups are not counted against the session's $1.00; they keep their own per-lookup, hourly and daily bounds (this document, against N2).
- Paid checks and ceilings for stage 3 ($0.30) and stage 4 ($0.50), plus one soak with sentences in stage 2 because Review mode's tool names change (this document).
- To hold the length, the spec points to N3 §2.7a for the full template list and N1 §2.5 for walk signatures, and says a builder reads the stage's note beside it, with the spec winning (this document).
- New tables walks and walk_items with a copy migration that keeps ids, and the old tables dropped; review_pass.py stays as Review's kind and facade (N1).
- No stack of walks; a list does not step until asked; a walk of one never moves on (N1).
- 'Only Review reviews' is read wide: a Later outside Review stamps no last_reviewed_at and no decision there judges evidence (N1).
- The names aloud_sessions, aloud_turn and the page's aloud prefix are kept (N2, N4).
- The server says a view's list the moment the result is in; nothing the model writes afterwards is spoken that turn (N2).
- A compound '<change> the <nth> one' always asks; fast-path capture takes the whole rest as the task's name; the session thread is read-only on the Chat tab (N2).
- Rolling seven-day 'this week' and 'next week', and Top-then-score order inside the urgent groups (S2), both held as owner questions (N3).
- D8 applied literally: a firm-dated task that waits on someone is left out and counted; tasks_query keeps Later tasks by default, marked (N3).
- The numbered list is its own block above the tab's list with only the focus marked in place; j and k never set the voice's focus; the bar stays at the top on a phone; waiting cards never show on Review (N4).
- Entering the Review tab does not switch the session; leaving it keeps Review mode (N4).
- The own-words check is strict with a small suffix table; two findings are said and the rest are on screen; the lookup worker runs in the API process (N5).
- A source's tools go to the session's Claude process only; third-party sources and skills are refused by the validator until a reader route exists (N5).
- A hook plus a watchdog guard a reader against local addresses, with no host list (N5).
- Machines live in the config file and the real limits live in each machine's wrapper file (N6).
- A hand-off loads his own Claude Code settings, starts a worktree from local HEAD, is always claude -p, and a stalled run is reported but never killed (N6).
