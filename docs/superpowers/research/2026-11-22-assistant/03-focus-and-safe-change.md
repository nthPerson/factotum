# Track 3: focus, reference and safe change by voice outside Review

Investigation, 2026-11-22. Read-only; no Claude run, no paid probe. Terms used throughout:

- **In front**: the one task the server has just read out and drawn, and the only one a change by voice may touch.
- **Walk**: a list held on the server with a cursor (Next, Back, come round again), as Review's pass is today.
- **Reference**: words that point at a task: "the second one", "that one", a name, a number.
- **Guard**: the server check, made at the moment of every write, that a turn may still act.

## 1. What I looked at

Code (all VERIFIED by reading): `factotum/aloud/match.py`, `aloud/session.py` (`guard`, `pressed`, `assistant_guard`, `front_of`), `aloud/turns.py` (`_risky`), `scoring.py`, `lifecycle.py`, `summary.py` (`focus`, `store`), `search.py`, `by_hand.py`, `commands.py`, `review_decide.py` (`load_item`, `plan`), `review_pass.py` (`entry`), `review_queue.task_item`, `mcp_server.py` (`tasks_query`, `ASSISTANT_TOOLS`), `chat.py` (`_clean_proposals`), `api.py` (`/api/tasks`, `/api/tray/ops`, `/api/tray/apply`, `/api/review/decide`), `db.py` (tasks, `review_passes`), `web/app.js` (`todayGroups`, `arrangeToday`, `timelineGroups`, `aloudPress`), `config/factotum.example.yaml`.
Documents: `docs/superpowers/specs/2026-11-20-review-aloud-design.md` §5–6; `2026-11-19-spoken-review-design.md` §6–7 headings; research `2026-11-20-review-aloud/one-word.md` and `speech.md`; CLAUDE.md conventions.
Web (general practice only, nothing about the owner): explicit versus implicit confirmation by stakes, https://thedan.design/insights/voice-ui-design-in-2026-best-practices-prototyping-and-the-future-of-conversational-ux/ and https://wisc-hci-curriculum.github.io/cs639-f20/lectures/11-Design-VUI-Design.pdf.

## 2. Findings, most important first

**F1. The lead's observation holds, and the fix is to keep "one item in front" rather than replace it.** VERIFIED. Every safe property of Review aloud hangs on a server-held front: `session.guard` drops a turn when the stored front moved, a press landed, or a newer turn opened (`aloud/session.py:262-280`); `assistant_guard` binds Claude's writes to the turn's front and a per-process nonce (`:453-467`); `FRONT_BOUND` limits decide, edit and take-back to that front (`mcp_server.py:1565`). But the front is read from the one live Review pass (`front_of` reads `review_pass.now`, `session.py:244-259`), and there can be only one live pass (`db.py:183`, a unique index). Outside Review there is no front at all. So the central new piece is a server-held front that does not belong to Review.

**F2. Much of the machinery already works on any open task.** VERIFIED. `review_decide.load_item` says a task "is an item even with no reason to be on Review today" (`review_decide.py:258-266`), and `review_queue.task_item` builds one for any open task (`review_queue.py:110-118`). So keep, done, drop, later, due date, reminder and note can be planned and staged by the existing rule outside Review. What is tied to Review: the spoken card (`review_pass.entry` returns None unless the live pass holds the key, `review_pass.py:1013-1031`), the cursor, and the press hooks.

**F3. "The list just read" must be held by the server, not the model.** INFERRED from four VERIFIED facts. (a) A chat model has invented task ids when its tools failed (CLAUDE.md, 2026-11-02). (b) Chat only lets a proposed link name tasks a tool returned this turn (`chat.py:309`, `tasks_seen`), but a `done` or `set` only needs the id to exist (`chat.py:356`): that was safe because a person looks and taps Stage; by ear nobody looks. (c) The matcher already resolves ordinals against server-built lists: "link the second", "the third is the same task", group members "the first, <name>" (`spoken.py:98-103, 865`). (d) The guard can only check what the server holds. So when a list is read out, the server builds it from a Python query, speaks the names from the database, draws it numbered, and keeps it; "the second one" is resolved by Python against that list.

**F4. Names and numbers by ear are the weakest references.** Partly VERIFIED. The ear misheard "linked" as "link" in a clean synthetic clip (`speech.md` §4); hint words make silence come back as a task's name, so the card's names cannot be given to the ear (`speech.md` §4, CLAUDE.md). Whisper wrote "9" for "nine" (`speech.md` §4), so a spoken task number probably arrives as digits, but how "four twelve" comes back (412, 4:12, 4.12) is UNKNOWN, and `match.clock` would read "4:12" as a time (`match.py:167-205`). Canvas makes near-twins ("Quiz 5", "Discussion 5"; CLAUDE.md). And the spoken card says a task's number only on "more" (`spoken.more.number`), so the owner rarely hears numbers. Conclusion: a name or number may only *propose* a task; the server reads the task back from the database before anything changes.

**F5. "Most important" has no single Python answer today, and the two orders that exist disagree.** VERIFIED. `scoring.score` gives a 0–100 score and P0–P3 from due date, hardness, project weight, mentions, owed, effort bonuses, links and manual priority (`scoring.py:13-121`). `tasks_query` orders Top-pinned first, then score (`mcp_server.py:338`), but it takes the newest 400 rows by id *before* scoring (`:326`), so an old high-score task can drop out if many match (whether 400 is reached is UNKNOWN), and it does not leave out tasks set for Later (`snoozed_until`). The Today tab orders by date buckets in the page, with rows by due date then id (`api.py:558`, `app.js:2212-2223`), not by score. Search has no score order (`search.py:38`). "Overdue" means hard dates only on Today, any date on Timeline, and slipped soft dates live in Review (`app.js:2216, 2233`; `renderToday`'s note). The asks need one named Python query each.

**F6. "Ten minutes" cannot be answered from the data.** VERIFIED. `effort` is a free label from config, `[XS, S, M, L]` in the example (`config/factotum.example.yaml:60`), with no time attached; scoring uses it only for "quick win" and "start now" bonuses (`:104-105`). How many open tasks carry an effort is UNKNOWN (it comes from Canvas by type, recordings, and the filing run).

**F7. A tap on Today does not stop a spoken turn today.** VERIFIED. Presses are counted by `/api/review/decide`, the pass's move and group routes, and `/api/tray/apply` (`api.py:918, 959, 1031, 1045`); `/api/tray/ops`, where Today's stages land, does not call `_pressed` (`api.py:868-882`). The page's `aloudPress` listens only to Review's controls (`app.js:2962-2969`). Outside Review every staging route, and opening another task, needs the same hook.

**F8. Keep is not neutral.** VERIFIED. Keep and Later stamp `last_reviewed_at` (`batches.py:192`), and arrival in a pass stamps `last_offered_at`, which is what lets the nightly pass fade or lapse a task (`lifecycle.py:191-213`). A cleanup walk that reuses Review's Keep changes what Review shows next and what can expire.

## 3. Three designs for bringing a task in front

**A. Focus: the server reads it out before anything can change it (Review's rule, generalised).** The assistant may ask the server to put one task in front, naming only an id from a list the server gave it this session. The server reads the task out (its name, due date, project, who it waits on: built from the row, not from the model), draws it, records it as the session's front, and only then accepts changes bound to it. Serves "read me the top overdue item", "most important now", "ten minutes", and "move the dentist one to Friday" (the name proposes, the readout confirms). Fails on several tasks at once, and adds a spoken readout before every change.

**B. A walk over any list (Review's pass, generalised).** A Python query (named, with its parameters, re-run on every read as the pass rebuilds from the queue) gives an ordered list; a cursor walks it with Next, Back, come round again, decide, a checkpoint, an end with the tray's read-back. Review becomes the walk whose query is the review queue. Serves "step through my tasks", "what's due next week", "what should I do for <project>". Fails for a one-off question (too much ceremony), and the list can change under the walk (a recording closes an item; Review already copes: `review_pass` rebuilds states and lets a gone item fall away).

**C. A change named by voice, read back, then yes.** The model proposes "Task-412: due Friday"; the server reads back the task's own name and the change and asks yes or no through a single-use token (as `review_mcp._ask` does). Serves quick one-offs on the go. Fails as the only design: one yes per change wears thin, and the model still chooses the id.

**Pick: B as the structure, A as a walk of one, C as the confirmation step inside both.** One server concept ("the list in front, and its cursor") gives one guard, one way to draw it, one ordinal resolver; Review is one kind.

## 4. What may act at once, sorted by the cost of a wrong guess

| Step | Wrong guess costs | Rule |
|---|---|---|
| Read out, list, move the cursor | a few seconds; the readout shows the mistake | at once |
| Stage on the item in front that was read out (keep, later, due, note, reminder, pin) | nothing until Apply; taken back by "undo" | at once, said back ("Due Friday.") |
| Close (done, drop, dismiss, merge) on the item in front | a task closed; History can undo after Apply | ask first when the ear's match was loose or unclear (as today, `turns._risky`), and **always** when the item came in front by a spoken name or number |
| Any change to a task not in front | the wrong task | never: bring it in front (read out) first |
| One change to several tasks ("push all three") | several wrong tasks | read back every name, then yes |
| New task by voice | a junk task | read back the name as heard and the date as heard (owner decides: exists now with undo, or staged) |
| Apply | everything staged | read-back and yes (exists) |

## 5. Ranking answers: what Python has and lacks

| Ask | Python that answers it | Missing | Where Claude adds |
|---|---|---|---|
| most important now | `relations.scored` + Top first (`tasks_query` order) | one function; Later and "waits on an open task" left out (`ready` exists in `tasks_query`); the 400-row cut | which of the top few fits now, from the text (needs the lab, a laptop, a call) |
| top overdue item | `summary.focus` "overdue" (hard), Timeline (any) | a decision on what overdue means | none needed |
| for a project | `tasks_query project=`, score order | matching a spoken project name to the config's list (closed list: fuzzy match is feasible; whether the named project is a config project is UNKNOWN) | nothing beyond "fits now" |
| ten minutes | `quick_win` efforts, `ready` | minutes per effort size (config) or a new field | judging from the text whether it is small enough |
| due within a week | `search.run` date range on `due` | a score or due order for the result; overdue included or not | grouping the answer |
| clean up | any of the above as a walk's query | the walk | discussing one item at a time (stage 4's turn, unchanged) |

Keeping the model from inventing tasks: the server runs the query and gives the model a candidate set; the model may choose and order ids only from that set (checked, as `chat._clean_proposals` checks links and `summary.store` checks codes); the server speaks the chosen names from the database; any `Task-N` or name in the model's own sentence that is not in the set is dropped. If Claude fails, the server still says Python's first answer.

## 6. Cleanup walk versus Review

Review's list is chosen by Python (reasons such as New, Fading, Last call), a decision answers that reason, and it ends when the queue is empty or at a checkpoint. A cleanup walk's list is chosen by the owner ("my backlog", "everything for <project>"), a decision is any change he likes (often an edit after a short discussion with Claude on the item in front), and it ends when the list is done or he says so, with the same read-back and Apply. Whether its Keep should count as a Review decision (F8) is his call.

## 7. Spoken capture

`by_hand.add` makes the task at once in one undoable `ui` batch (`by_hand.py:111-147`), from a typed grammar (`#project ~effort !`) nobody can say. A spoken version needs its own reading: the name as heard (never rewritten by the model unless he asks), a date through `dates.resolve_spoken`, a project matched to the config's list, a read-back ("Added: <name>, due Friday. Say undo to take it back."), and the existing filing run to fill the rest.

## 8. Features this track says are required

| Name | What it is | Asks / situations | Status | Size | Risk |
|---|---|---|---|---|---|
| Front outside Review | a server-held "item in front" per assistant session, read out before any change | every change by voice | tied to Review | L | the base of every guard; getting it wrong lands changes on the wrong task |
| Walk over any list | a server-held ordered list from a named Python query, with cursor, Next, Back, come round, end | clean up, next week, project, top items | tied to Review | L | list changing under the walk; one live pass today |
| Server-resolved references | "the second one", "the last one", "that one" resolved in Python against the list in front | all list answers | new (ordinal templates exist) | M | low if whole utterances only |
| Name and number lookup with read-back | a spoken name or number proposes a task; the server reads it back from the database | on the go, "the dentist one" | new | M | high: ear mishearing, near-twins, number formatting unmeasured |
| Confirmation by cost of a wrong guess | the table in §4, in Python, not in the prompt | all changes | tied to Review (`_risky`, `_ask`) | M | asking too often makes it tiring |
| Named ranking queries | one Python function per ask, with defined meanings (most important, overdue, project, due within N days, quick) | asks 1, 2, 3, 4, 6 | partly exists | M | definitions the owner has not made |
| Effort in minutes | a config map from effort size to minutes, or a field | "ten minutes" | new | S | how many tasks have an effort |
| Choice inside a Python candidate set | the model picks only ids the server gave it; names spoken by the server | most important, ten minutes | pieces exist | M | a model sentence naming other tasks |
| Cleanup walk | an owner-chosen walk with discussion per item | "let's step through them" | new on the walk | M | Keep's side effects (F8) |
| Spoken capture | add by voice with read-back and undo | new ideas on the go | exists by hand | M | wrong name kept |
| Changes to several tasks | one change to a read-back list, then yes | "push all three" | new | M | wrong set |
| Presses from every tab | every staging route and every task opened counts as a press while a session is live | tapping on Today mid-answer | tied to Review | M | missed hook = a stale write |
| The screen as a reference | the task opened on the screen can be "this one" (per device) | desk, counter | new | S | two devices disagreeing |
| The list drawn numbered | the list in front drawn with positions and the front marked | glance to catch up | new | M | shared with the visual track |

## 9. Open questions only the owner can answer

1. Does "overdue" mean hard dates only (Today) or every missed date (Timeline)?
2. Is "most important" Top-pinned first, then score? Are tasks set for Later and tasks that wait on another task left out?
3. How many minutes is each effort size, or should tasks carry minutes?
4. Does Keep in a cleanup walk count as reviewing the task (it changes Review and what can fade)?
5. A task added by voice: exists at once with undo, or staged until Apply? Name exactly as heard?
6. Does a task opened on the screen become "this one" for the voice?
7. Does any tap stop the assistant mid-answer, or only a tap on the task it is talking about?
8. Close by voice on a task found by name: always ask first?
9. Should Review become one kind of walk, or stay separate?

## 10. What I could not verify

- How the ear writes a spoken task number, and how it hears his task, project and people names (no recording of his voice exists).
- How many open tasks there are (the 400-row cut), and how many carry an effort.
- Whether the project in his example is a configured project or only words in task text (his config and database were not read).
- How long a readout before each change feels in use; nothing measured.
