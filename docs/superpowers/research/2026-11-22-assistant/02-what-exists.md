# Track 2: what Factotum has today, and what is tied to Review

Date: 2026-11-22. Read-only investigation of `/home/robert/factotum/.worktrees/spoken-review` at `db5dfbc`. No code run against
any database, no `claude` run, no paid probe ($0).

Marks: **VERIFIED** = I read the code or document cited. **INFERRED** = follows from code I read, not run. **UNKNOWN** = not
findable without the live database or a run.

Terms used below. *Pass*: one walk through the Review queue, held on the server (`review_passes`), with a cursor. *Item in
front*: the pass's cursor item. *Tray*: the server-side list of staged changes, applied only by the owner. *Kept-open process*:
the one `claude` process a Review aloud session keeps for its sentences. *Matcher*: the Python code that turns a short whole
utterance into an answer.

## 1. What I looked at

`factotum/aloud/` (session, turns, match, assistant, clips, keep), `factotum/claude/runner.py`, `factotum/mcp_server.py` (every
tool, the aloud mode), `factotum/review_mcp.py`, `review_pass.py`, `review_queue.py`, `review_decide.py`, `spoken.py`, `tray.py`,
`chat.py`, `search.py`, `scoring.py`, `lifecycle.py`, `relations.py` (`scored`), `by_hand.py`, `commands.py`, `planner.py`,
`summary.py`, `brief.py`, `filing.py`, `sync_file.py`, `usage.py`, `db.py` (schema), the `/api/aloud*`, `/api/review*`,
`/api/tasks` routes in `api.py`, the aloud controller in `web/app.js`, `prompts/aloud.md`, `prompts/sync-file.md`, the example
config, the Review aloud design §2 and §8, and the test files that pin today's behaviour (counted, and the key ones read).

## 2. Findings, most important first

**F1. "The item in front" is the Review pass's cursor, and nothing else in the code can be in front.** VERIFIED. The session's
front is read from the pass (`aloud/session.py:244-259` `front_of` → `review_pass.now`; `aloud/turns.py:77-91` `front_seen` →
`review_pass._read`). An item's sentences, options and suggested answer come from `review_pass.entry`, which returns None for any
key the live pass does not hold (`review_pass.py:1013-1031`). The pass holds only what `review_queue.items` puts on Review today
(tasks with a Review reason, suggestion cards). So a task that is merely "the most important" or "overdue" cannot be brought in
front by any existing path. The lead's observation holds: focus outside Review is the central missing concept.

**F2. Underneath the pass, the decision rule already works on any open task.** VERIFIED. `review_decide.load_item` builds an item
for any open task "even with no reason to be on Review today" (`review_decide.py:258-271`, `review_queue.py:110-125`), and
`POST /api/review/decide` without a live pass stages through `review_decide.stage` (`api.py:953-957`). What is pass-bound is
the layer above: `review_mcp.edit` refuses unless the pass's cursor is the ref (`review_mcp.py:1571-1577`) and stages a due
date or reminder through `review_pass.decide` (`:1642`, `:1645`); `review_more` and `review_status` read the pass
(`:653-655`, `:684-688`); the aloud front check reads the open Claude turn's front (`mcp_server.py:1677-1688`).

**F3. The safety machinery is generic in idea but keyed to the pass in code.** VERIFIED. The guard drops a turn when the session
ended, a newer turn opened, a press was counted, or the front moved (`aloud/session.py:262-280`); the Claude turn's guard adds a
per-process nonce and "asked this turn" (`:453-467`). Presses are counted only in four Review routes: tray Apply, Review decide,
pass move, pass regroup (`api.py:918, 959, 1031, 1045`). Staging from the Today editor (`/api/tray/ops`), the command line
(`/api/commands`), the add line (`/api/add`) and direct Apply (`/api/batches/apply`) count nothing, so today a tap on Today would
not stop a spoken turn in flight. INFERRED from the call sites.

**F4. The page hard-wires Review aloud to the Review tab.** VERIFIED. Leaving Review ends the session (`web/app.js:1897`); the
bar is drawn only on Review with no task page open (`:4103`); "a new item came in front" fires only from Review's draw
(`:6557`) and reads only when the pass View's cursor is that key (`:2951`); media keys act only on Review (`:3564`); the start
button sits in the Review card's header (`:4218`). Pinned by `tests/test_aloud_page.py` (151 tests run in node), for example
`test_a_tab_or_a_page_hide_hush_without_a_word` (`:274`) and `test_the_hooks_sit_in_the_one_path` (`:286`).

**F5. The speech layer is reusable as it is.** VERIFIED. Voice and ear workers, clips, the keeper, the detector and the
microphone handling (`speech/`, `aloud/clips.py`, `aloud/keep.py`) know nothing of Review. Two constraints carry over: the page
never sends words to speak, only item keys or fixed sentence names (`api.py:1256-1259`, `1271-1277`), so every new thing said
needs a server-side sentence builder; and only one aloud session is live across all devices (unique index, `db.py:203`; a start
takes over the other device, `aloud/session.py:113-132`).

**F6. A session can already start with no pass, and Claude then answers read-only questions.** INFERRED. `session.start` stores
`pass_id` NULL when there is no live pass (`aloud/session.py:128-131`; pinned by `test_start_with_no_pass_records_none`); the
front is then "none"; the message to Claude says state "empty" and item null (`aloud/assistant.py:271-276, 284-289`); every
front-bound write is refused, the reading tools are not. Nothing on the page can start such a session off Review (F4), and the
exchange is stored in no conversation, because `_thread` needs an item key (`aloud/assistant.py:1319-1330`). This is the
smallest seed of a general assistant that exists. Not run.

**F7. Ranking exists in Python, but nothing answers "what next" from it directly.** VERIFIED. `scoring.score` is deterministic
(`scoring.py`), called only through `relations.scored` (`relations.py:430-436`), and gives `score`, `priority` and
`score_reasons`. Three surfaces apply it differently: the brief's buckets in Python (`brief.py:58-66`: Top, hard overdue, due
today, tomorrow, hard due in the week); Today's groups in JavaScript (`web/app.js:2212-2222`, with "starting soon" by
reminders); and the `tasks_query` tool, which sorts by Top then score. Four defects for spoken ranking answers:
(a) `tasks_query` takes the 400 newest rows by id before scoring (`mcp_server.py:326`), so an old high-score task can be missed
when more than 400 match (UNKNOWN whether the live list is that large); (b) it returns no `score_reasons`, so "why" would be the
model's guess; (c) `tasks_search` has date ranges and an effort filter but no score sort (`search.py:38`); (d) a task waiting on a
person gets the same +10 as one owed to a person (`scoring.py:76-78`), and the "ready" filter excludes only tasks waiting on
another task, not on a person, so "what can I do now" would offer tasks that are someone else's move.

**F8. Effort is the weakest field for "I've got 10 minutes".** VERIFIED for how it is filled; UNKNOWN how many open tasks carry
it. Sizes are XS, S, M, L (`config/factotum.example.yaml:60`); their meaning in time ("XS ≤ 15 min, S ≤ 1 h, M half a day, L
multi-day") lives only in the recording prompt (`prompts/sync-file.md:35`). Filled by: a recording's model judgment (dropped if
not a size, `sync_file.py:167`); Canvas by item type, default M (`canvas.py:97`); the one-time Notion import
(`importers/notion_tasks.py:131`); the owner's add line (`~S`); the editor. Filing only suggests it as a chip and writes no task
field (`filing.py:71-80`). Tasks from mail cards, the planner and chat may or may not carry it.

**F9. The assistant he talks to already reads strangers' raw text and can stage.** VERIFIED. `ASSISTANT_TOOLS`
(`mcp_server.py:1561-1564`) includes `mail_message` (bodies up to 20,000 characters), Slack, Discord and Plaud summaries,
beside `review_edit` and `review_decide`. Today's defences: writes only on the item in front, staged, never an address,
the owner applies, text marked as data, a prompt rule (`prompts/aloud.md:29`). The brainstorm's rule for the web ("whatever reads
the open web holds no tools that change anything; the assistant never sees raw web pages") is stricter than what mail gets now.
Whether mail should follow the new rule is the owner's call (section 5).

**F10. The kept-open process cannot take outside tools as built.** VERIFIED. Its init check ends the process if any tool in the
list is not `mcp__factotum__…` (`claude/runner.py:336-350`, comment at `:339` names WebFetch), with `--tools ""` and one
`--strict-mcp-config` server (`:320-334`). Pinned by `tests/test_runner_kept.py` (`:208`, `:218`). Web search or the Claude
Context server therefore means a second process or a changed check, by design (track 3's question). The prompt says the
assistant cannot search the web (`prompts/aloud.md:28`).

**F11. There is no holding place for anything but task changes, and nothing about machines.** VERIFIED. The holding places are
the tray (task ops, `tray.py:22`), skill proposals (`proposals` table, task batches) and suggestion cards (evidence of kind
`proposal` or `slack_mention`, task-shaped: `task_id`, `label`, `excerpt`, `db.py:105-111`). A grep found no machine registry, no
remote-start route and no web search anywhere in `factotum/`. Prompt hand-off is wholly new.

**F12. Capture by voice is missing; capture by typing creates at once.** VERIFIED. `by_hand.add` makes the task on Enter in one
undoable batch (`by_hand.py:111`, CLAUDE.md "A task added by hand exists on Enter"), from the add grammar (`commands.parse_add`).
The matcher has no "add" command (`aloud/match.py:27-46`); the aloud assistant cannot create (`stage_changes` is refused,
`claude/runner.py:312`).

**F13. Chat already answers typed questions on Today, slowly.** VERIFIED. The Today box runs a chat turn with "today" place text
(`chat.py:68`): a fresh `claude -p` per message, resumed by session id (`chat.py:482-566`), about 11.6 s median (design §3). It can
read every tool above, propose creates and changes, and write Mailbird drafts. It is the typed precedent, not a spoken one.

## 3. Features this track says are required

| name | what it is | which asks or situations need it | status | size | risk |
|---|---|---|---|---|---|
| Session not tied to a pass | An aloud session that lives on any tab, with or without a Review pass | all asks; "anywhere we interact with tasks" | exists but tied to Review (page `app.js:1897,4103`; server F1) | L | reworks guard, front and page hooks; about 900 tests in the aloud, review and stage-3 tool files pin today's shape |
| Focus: one task in front | "The task in front" as a session field any task can fill, shown on screen, named in every write | "read me the top overdue item" then "done"; "move it to Friday" | new (pass cursor only, F1) | L | a write landing on the wrong task; the core safety problem |
| Bring a task in front by voice | By rank ("the top one"), by number, by words with a spoken choice when several match | every follow-up after a ranking answer | new; parts exist (`search.run`, `by_hand.search`, `commands` ids) | M | ambiguous names; ear mishears numbers |
| Ranking answers in Python | Named queries: most important now, top overdue, due in N days, by project, fits in N minutes, ready now, with reasons | asks 1, 2, 3, 4, 6 | exists in pieces (`scoring`, `brief.build`, JS `todayGroups`, `tasks_query`) | M | F7 defects; definitions only the owner can set |
| Speakable task and list sentences | Server-built words for one plain task and for a short list, with a catch-up line on screen | "read me…", "what do I need this week" | exists but tied to Review (`spoken.entry` needs a View entry) | M | a second copy of the spoken card (an anti-goal of the design) |
| Walk an arbitrary list | Step through any list (a project, a search, "all tasks") with next / back / decide, like a pass | ask 5 (cleanup walk) | exists but tied to Review (`review_pass` over the queue only) | L | reusing the pass vs a second walker |
| Decide and edit outside Review | `review_decide` / `review_edit` equivalents on the focused task | "done", "move it to Friday", "note …" | rule exists (`review_decide.plan` on any task); tools tied to the pass (F2) | M | due and remind route through `review_pass.decide` |
| Presses counted everywhere | Every route a hand uses (tray ops, commands, add, batch apply, editor) drops a turn in flight | desk use; glances on a counter | exists for four Review routes only (F3) | S | a missed route lets a stale turn write |
| Capture a task by voice | Spoken "add …" through the add grammar or Claude, confirmed aloud | new tasks while cooking or walking | typed exists (`by_hand.add`); voice missing (F12) | M | creates at once today; mishearing a name |
| Bar and listening on every tab | The aloud bar, microphone, media keys and start control off Review | all three settings of use | exists but tied to Review (F4) | M | page complexity; phone bottom-bar rules |
| Visual transcript | What was said and heard, kept on screen per session so a glance catches up | "distracted listener" requirement | partial: one bar line; card conversation only with an item (`assistant._thread`) | M | where it is stored and drawn off Review |
| Reading tools with the right filters | Due window, effort, score sort and reasons on the tools the model reads | every ranking follow-up the model handles | exists; gaps F7 | S | the 400-row cut |
| Prompt framed for a general assistant | A prompt and message not about "a spoken Review" | all non-Review asks | exists but tied to Review (`prompts/aloud.md:1`, `assistant.message`) | S | test strings pin wording |
| Outside reading (web, whitelisted servers) | A separate reader with no write tools, findings back as data | "fetch outside information", Claude Context | new (F10) | L | prompt injection; init check |
| Settings whitelist for sources | Owner-chosen servers and skills per assistant | tuning what it can do | new | M | config, not code (rule 3) |
| Holding place for made things | Cards for things the assistant makes (a prompt, a finding) with accept / discard | prompt hand-off; findings | new (F11) | M | task-shaped tables today |
| Prompt hand-off and machines | A drafted prompt shown with Copy, a chosen machine, one confirmation | delegated work | new | L | anything leaving the machine needs his yes |
| Usage per new run kind | New `runs.kind` values in `usage.FEATURES`, per-session cost | his "measure every cost" | exists (`usage.py:10-11`); new kinds need lines | S | unknown-cost rows |
| Session budget | A dollar cap per session summed in Python | cost control | exists for `aloud_turn` ($1.00, `runner.py:38-39`) | S | whether one cap fits a long session |

## 4. Options where there is a real choice

**O1. Generalise the aloud session, or build a second session beside it.** Generalising keeps one guard, one tray, one Claude
process and one bar; it touches the most-tested code (test_aloud_* hold about 650 tests). A second session duplicates the guard
and the press counting, which the design calls an anti-goal ("a second copy of the decision rule…"). I would generalise: make
"front" a session column any task key can fill, with the pass as one source of it.

**O2. How a task comes into focus.** (a) A one-item focus set by a Python answer ("the top overdue is X") and shown on screen; (b)
a short ad-hoc list walked like a pass ("the three most important"), so "next" and "done" have one meaning everywhere. (b) reuses
`review_pass`'s moves, guard and checkpoint but needs a pass whose items are not Review's queue. I would pick (b), with (a) as a list
of one; it also answers ask 5.

**O3. Who answers ranking questions.** Python named queries (deterministic, cheap, testable, sayable with reasons) or the model
reading `tasks_query`. I would put every ranking ask the owner listed into Python, and leave the model the open questions.

**O4. Voice capture: create at once or stage.** Typed adds create at once; everything else spoken stages. Staging is safer against
mishearing; creating matches the add line. I lean to staging with the name read back, but it is the owner's call.

## 5. Open questions only the owner can answer

1. "Overdue": only past hard dates (Today and the brief) or any past date (soft ones go to Review as "slipped")?
2. Should "what should I work on" offer a task that waits on another person? Scoring today raises it (+10).
3. "I've got 10 minutes": is XS (up to 15 minutes) the meaning? What should happen to tasks with no effort set?
4. Should the assistant you talk to keep reading mail, Slack and recordings itself (as in Review aloud today), or should those go
   through the same no-write reader as the web?
5. A task you add by voice: made at once, as typing does, or staged until you apply?
6. One live session across devices (today's rule): still right when the assistant is on every tab?
7. Where should an exchange off Review be kept for catching up: the Chat tab, a new place, or only the bar?

## 6. What I could not verify

- How many open tasks there are (whether the 400-row cut bites) and how many carry an effort: needs the live database. UNKNOWN.
- That an aloud session with no pass behaves as F6 says: read, not run.
- How the kept-open process behaves with a second MCP server or a built-in web tool: never measured (the init check refuses it).
- What a general assistant turn costs: Review aloud's measured turns were $0.014 to $0.054 (CLAUDE.md), with a different prompt
  and item.
