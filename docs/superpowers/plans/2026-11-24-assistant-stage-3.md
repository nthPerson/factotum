# The assistant, stage 3 (walks over any list, and adding by voice): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax.

**Goal:** The owner can step through any list by voice ("let's step through them", next, skip, keep, back, keep going) and add a task by voice, dictated at once or, when the model composed it, as a card he accepts or discards; every add and every card decision can be undone by "undo".

**Architecture:** The walk engine learns stepping for a session's `list` (one per-row hook Review never reaches) and a `quick` view; a new holding place (`cards`, kind `task`) and a pure capture module sit beside `by_hand.add`, which gains `reminders=` and `cause=`. Assist mode's fast path gains the Walk, Capture and Card rows and "what's waiting", the model gains `assistant_view`'s `step`, the view `quick` and `add_task`, and "undo" learns a batch and a card decision. The page draws the bar while stepping, the stack's Waiting block, "From the assistant" on Today and the card page `/c/<id>`.

**Spec:** `docs/superpowers/specs/2026-11-22-assistant-design.md` §9.4, leaning on §5.2, §5.3, §5.5 to §5.7, §5.9, §5.10, §5.12, §5.15 to §5.17, §6, §12.1 rows 2, 6, 7, 14, 21, 23, 27, 37; research notes `docs/superpowers/research/2026-11-22-assistant/design/02-session-and-focus.md` §2.5, §2.7, §2.8 and `05-outside-information.md` §2.2, §2.8. Stage 2B's plan (`docs/superpowers/plans/2026-11-23-assistant-stage-2b.md`) "What stage 3 needs" and "Carried to stage 3".

**Tracks and order** (six tasks; at most two run at once, on disjoint files):

| Task | Name | Track | Tier | Model | Starts |
|---|---|---|---|---|---|
| 1 | Stepping in the engine, and the `quick` view | S | 1 | Opus | NOW, worktree S1, on the `assistant` head (a8b024a or later) |
| 2 | The holding place, the capture reader and `by_hand.add`'s two arguments | S | 1 | Opus | NOW, worktree S2, same base, beside Task 1 |
| 3 | Stepping by voice and by the model (fast path, tools, routes) | S | 1 | Opus | after Task 1 lands (may run beside Task 2) |
| 4 | Adding by voice, cards, "what's waiting", undo of an add and a card | S | 1 | Opus | after Tasks 2 and 3 land |
| 5 | The page: stepping on the bar, the Waiting block, cards, `/c/<id>` | P | 1 | Opus | after Task 4 lands AND 2B Tasks 7 to 9 are merged |
| 6 | The documents, the rehearsal, the soak, the paid check | S+P | 2 | Sonnet (paid step: the lead) | last |

Track S touches no file under `factotum/web/` and none of the page's test files; 2B's remaining tasks touch only those and the documents, so S runs beside them. Each S task lands on the `assistant` branch by fast-forward or rebase; if a 2B fix round touches a server file, the next S task rebases onto it first.

## Global Constraints

- **Where.** Worktrees under `/home/robert/factotum/.worktrees/`, branch `assistant` or a branch off it. `/home/robert/factotum` outside `.worktrees` is the LIVE system: never written, its `.env` and `config/factotum.yaml` never opened, port 8750 never touched. A database to try things on is a backup-API copy, never `cp` (2B plan, Global Constraints). A dev server: `--no-scheduler`, port 8751+, its whole `PATH` `/usr/bin:/bin`, sentences off on the copy (`PUT /api/settings {"values": {"review.aloud.sentences": false}}`, confirmed by `GET /api/aloud`).
- **Never edited** (`git diff a8b024a -- <path>` empty at every commit): `tests/frozen/*`, `tests/golden/*`, `tests/review_parity.py`, `tests/review_said.py`, `tests/test_review_walk_parity.py`, `tests/test_review_said.py`, `tests/js/*`, `tests/test_aloud_page.py`, `tests/test_review_page.py`, `tests/test_tray_page.py`, `tests/test_screen_page.py`, `tests/test_aloud_field.py`, `factotum/aloud/turns.py`. `tests/test_aloud_page_parity.py` keeps its frozen sides; Task 5 may add an entry to its declared-change tables only for a change OFF the Review tab, each with its reason, never one on Review. A builder who believes one of these must change stops and reports.
- **Review stays as it is.** Review's kind (`review_pass.REVIEW`) calls the engine's `plan`, `read`, `begin`, `persist`, `move`, `decide`, `regroup`, `end`, `after_apply`, `seen`; it has `steps=True` and `steps_when=None`, so the new per-row hook is never read for it, and `walk.step` refuses it. No public `walk` function and no read of `walks` is added to Review's path (a Review-only session, a Review route, a review tool, `tray.apply`). `match.match_in` with `assist_ok` False IS `match.match`; Review mode's table is tried first, as today. The said recording, the golden file and the page parity stay green UNEDITED.
- **Writes.** Every task change is a batch through `batches.apply` (a voice add is ONE undoable batch, by `by_hand.add`; a card's accept is ONE batch). A composed add is a `cards` row and writes NO `evidence` row. Every write on the API's shared connection takes `commit_lock`, never across a run or a network call; a voice turn writes on connections of its own, never under `commit_lock`. Every new POST / PUT / DELETE route is in `api.PRESS_ROUTES` or `api.NOT_PRESS` with its reason; a press route whose helper commits counts its press first (`_press_first`).
- **Schema.** ADDITIVE only: the table `cards` and its index in `db.SCHEMA` (`CREATE … IF NOT EXISTS`); `user_version` stays 3; no backup; the deployed code (2B's head) runs beside it (it never reads `cards`). Nothing in stage 3 changes data.
- **Words.** Every fixed sentence lives in a table the forbidden-words test reads (`assist.SAID`, `mcp_server.ASSISTANT_SAID`, `session_walks.WORDS`, `spoken.TEMPLATES`, `cards.WORDS`, the page's `ALOUD_*`), each spoken one passes `review_mcp.speakable`. "blocked" and "dependency" appear in nothing a user or the agent reads. Nothing a MODEL or a stranger supplied is said in the server's voice: a card's name is the model's words, said inside “…” and marked `from_others`; a name written into a task from the model path is the owner's own heard run, never the model's string. No sentence relies on a colon, a semicolon, a dash or a quotation mark (§5.9).
- **Config.** One new key, file-only: `assistant.cards.keep_days`, default 90 (decided cards kept), literal in `cards.KEEP_DAYS` and in the example, the starter and the fixture. No Settings key, nothing paid or mailing, nothing in `PAID_SWITCHES`. Person-specific facts never in code.
- **The design's values for stage 3:**
  - `cards` columns: `id` INTEGER PRIMARY KEY AUTOINCREMENT, `kind` (task; finding and prompt are stages 4 and 5), `state` (waiting, accepted, discarded), `made_at`, `made_by` (assistant), `session_id`, `turn_seq`, `task_id`, `lookup_id`, `title` (at most 80), `body_json`, `others` (1), `said_at`, `heard_at`, `decided_at`, `decided_by`, `decided_how` (tap, said, expired), `batch_id`, `rev` (1). Index `idx_cards_state ON cards(state, kind)`.
  - A waiting card expires after 30 days (`decided_how` expired); decided cards are pruned after `assistant.cards.keep_days`.
  - Accept: one batch, a `create` with `source_key` `card:<id>`, `created_source` "Assistant", cause `{"card": id, "applied_by": "tap" | "said", "session": sid}`; History's undo drops the task and the card waits again; accepting again reopens the dropped task (as `review_cards.card_changes:170-176`). Discard, then "undo" or Undo on the screen: back to waiting, compare-and-set on `rev`.
  - A voice add: `by_hand.add(conn, cfg, fields=…, key="voice-<session>-<seq>", today, reminders=[…], cause={"by": "said", "session": sid})`: one `ui` batch, Source Manual, its reminder in the create (`batches.py:165`). The new task becomes the focus, `focus_how` `added`.
  - Routes: `POST /api/assistant/walk/{walk_id}/move`, `/decide` (press); `GET /api/cards`, `GET /api/cards/next` (read only); `POST /api/cards/{card_id}/accept`, `/discard`, `/undo` (press; `{rev}`, a task card's accept also `draft`; 409 when stale); `POST /api/cards/{card_id}/heard` (not a press; `{session_id, page_token}`; 409 as `/api/assistant/heard`); `GET /c/{card_id}` the page. `GET /api/assistant/now`'s `revs.cards` stops being 0.
  - Fast-path rows of stage 3 (§5.5): Walk "next", "skip", "back", "keep going", "keep" (outside Review "keep" is "next": stages nothing, stamps nothing); Reference "step through them", "go through them"; Card "accept", "discard" (the card just said, and no other); Session "what's waiting"; Capture "add a task <rest>", "add a task to <rest>", "new task <rest>", "remind me to <rest>". Order: the open question, the card just said, session, mode, references, changes, walk, views, capture.
  - Model tools: `assistant_view(view, words, step?)` with `step` true and the view `quick`; `add_task(name_words, day_words?, time_words?, project_words?)`. The aloud list grows from 30 to 31.
  - Sentences, design words with the colon made a full stop (Planner's call 14): `added` "Added. {name}{fact}. Say undo to take it back."; `carded` "I've put that on a card. “{name}”. Say accept to add it."
- **Tests and process.** The whole suite: `/home/robert/factotum/.venv/bin/pytest -q -p no:cacheprovider -rf -n 8`, from the worktree, ONCE per landed task, never two at once (`ps -eo args | grep "[p]ytest"`), its output kept in a file; the count only grows. An implementer runs the files covering its change, plain. A test failing only in parallel is run alone and both results reported by name. The suite never needs a network, a GPU, a speech package or `claude`. Tests first. Mutation sweeps for tier-1 code only, in a `git archive` scratch copy, survivors named. Screenshots once per page task, 1280×900 and 390×844. ONE soak and ONE paid check for the stage, both in Task 6.
- **Edits allowed to existing tests** (each named in its commit): Task 2: `tests/test_assist_schema.py:294`'s table set gains `cards`. Task 3: `tests/test_catalogue.py` (40 skip / keep move to FAST with their Asks), `tests/test_assist_turn.py:996-1090` and `tests/test_assist_words.py:91` (the stepping and walk refusals become acts), `tests/test_mcp_assist.py:263`, `:395`, `:645` and `tests/test_mcp_aloud.py:150` (`no_step`, `not_yet` become acts or the new `not_stepping`). Task 4: `tests/test_catalogue.py` (41, 42, 43 to FAST; LATER_STAGE keeps 56 only), `tests/test_assist_turn.py`/`tests/test_assist_words.py` (`cannot_add`, `cannot_waiting`, `cannot_card`), `tests/test_mcp_aloud.py:117`, `:649`, `:653` and `tests/test_mcp_assist.py:652` (30 → 31 tools). Task 6: `tests/test_assist_field.py`'s item count, only if it pins twelve. Nothing removed, skipped or marked xfail.
- **Commits:** one per task (Task 6: two, documents then the rehearsal's record). The message is one long plain sentence, a blank line, then exactly `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>`.

## Pre-flight map (line numbers at a8b024a; re-read before each task)

| Task | Existing code called or changed |
|---|---|
| 1 | `walk.py`: `Kind` :70 (`steps` :95, `moves` :97, `cap` :88), `plan` :226, `after` :345, `_Write.forward` :491 / `arrive` :479 / `save` :500, `begin` :545, `_first` :529, `move` :651, `decide` :718 (the advance :750), `snapshot` :1211, `prune_ended` :1091 (built by 2B Task 3: not planned again). `session_walks.py`: `OFFERS` :36, `WORDS` :45, `state` :94, `stage` :145, `_kind` :182, `LIST` :192, `ONE` :194. `review_pass._cap` :209. `views.py`: `NAMES` :460, `PROBLEMS` :462, `VIEWS` :470, `resolve` :679, `_select` :777, `run` :927 (`within_ids` :951). `spoken.py`: `TEMPLATES` :37, `problem_words` :1301, `view_words` :1448. Tests: `tests/test_walk_engine.py`, `tests/test_session_walks.py`, `tests/test_views.py`. |
| 2 | `db.py`: `SCHEMA` (assistant tables :213-222), `MIGRATIONS` :266, `init_db`. `by_hand.py`: `_ADD_LOCK` :47, `add` :111. `batches.py`: `created_source` :28, `_create` :105 (reminders :165), `apply` :222, `undo` :625. `review_cards.card_changes` :122 (reopen after undo :170-176). `chat.clean_draft` :244. `scheduler._expire` :184, `_prune_assistant` :204. `match.normalise`, `clock` :167, `_to24` :155; `dates.resolve_spoken`; `assistant.owners_span` (the model of `capture.dictated`). |
| 3 | `aloud/match.py`: `SESSION_ASKS` :440, `REFERENCES` :453, `CHANGES` :465, `VIEW_ASKS` :485, `_ref_ask` :630, `_assist_rows` :690, `match_in` :804. `aloud/state.py`: `MatchState` :24 (`stepping` :31), `_working_list` :80, `state_of` :105. `aloud/assist.py`: `SAID` :53, `EXAMPLES` :~110, `_turn` :454, `LATER_ASKS` :546, `_missed` :565, `_session` :702, `_place` :812, `_page` :838, `_ref` :853, `_view` :915, `_stage` :1108 (`walk.decide` :1143), `_record` :1222. `aloud/focus.py`: `open_one` :145, `begin_list` :185, `goto` :216, `heard` :252. `aloud/assistant.py`: `_walk_out` :601, `_after_tool` :1499, `_say_view` :1531, `_focus_line` :1594. `mcp_server.py`: `ASSISTANT_SAID` :1675 (`no_step`, `not_yet`), `ASSIST_VIEWS` :1945, `assistant_view` :1979 (the refusal :1985), `_assist_decide` :2120, `_assist_move` :2196. `api.py`: `PRESS_ROUTES` :108, `_revs` :1395, `_walk_head` :1409, `assistant_focus` :2062 (the answer shape to copy), `_walk_rows` :2246, `assistant_walk` :2269, `_front_options` :~2305. `prompts/assistant.md`. |
| 4 | As Task 3, and: `assist._undo` :770 / `_last_act` :761, `LEFT_OVER` :1272, `review_row` :1275; `aloud/session.py` `pressed` :385; `aloud/assistant.py` `_assist_message` :615 (`"card": None` :621); `mcp_server.py` `ASSISTANT_TOOLS` :1669, `Record` :2321, `ALOUD_RECORDS` :2391, `_aloud_call` :2502; `api.py` `SHORTCUT_PATHS` :72, `/api/add` :789 (the press-first pattern), `create_suggestion` :900, `assistant_heard` :2115 (the 409 rules to copy), `assistant_now` :2197, the `/t/{task_id:int}` route :3016. |
| 5 | `app.js` (2B Task 6, built): `const aloud` :78, `ALOUD_ASSIST` :116, `parseAddress` :263, `renderToday` :2295, `aloudAssistOk` :2914, `aloudModeFrom` :3453, `aloudTalk` :3517, `aloudFocusHtml` :3541, `aloudTagBegan` :3591, `aloudTagEnded` :3598, `aloudTagCut` :3607, `aloudHeard` :3616, `aloudFocusOpen` :3631, `aloudFocusPost` :3648, `aloudFollow` :3741, `aloudMediaAction` :4037, `aloudBarHtml` :4550, `afterPress` :6746. From 2B Tasks 7 to 9 (NOT built at a8b024a; their plan's "Produces"): `aloudStack()` (its slot for the Waiting block), `aloudStackDraw()`, `aloudWalkGet()`, `aloudListHtml(w)`, `ALOUD_ROW`, `aloudRowTap`, `aloudMarkFocus`, the `#assist` section and its delegated click listener, `aloudTalkHtml()`, the phone block of `app.css`, `tests/test_assist_page.py`'s `ASSIST_STUBS`. Re-read their real names and lines at the merge before writing. |

## Planner's calls

1. **Stepping is a per-row hook, `Kind.steps_when`**, not a change to `Kind.steps`: `walk.decide` advances when `k.steps or (k.steps_when is not None and k.steps_when(row))`. Review keeps `steps=True`, `steps_when=None` and short-circuits before the new read, so its path is unchanged and provably so (Task 1's tests and the unedited parity).
2. **`walk.step(conn, cfg, today, walk_id, *, by, kind=None)`**, the design's signature plus `cfg` and `today`, which every engine writer needs to read the plan. It sets `stepping = 1`, `looked = 0`, `lap = 0` and brings the first undecided item in front (as `move first`), in one compare-and-set write; ValueError for a kind with `steps_when` None (Review, `one`): a caller's bug.
3. **A stepped list's checkpoint is Review's "Items per sitting"** (`lifecycle.review_cap`, through `review_pass._cap` looked up when called). The engine only reaches `cap` on a forward move, and a list moves forward only while stepping. No new key.
4. **"Step through them" starts at the list's first undecided item**, from the top, not at the focus (ask 5: "the count, then the first task's line"). Items decided or closed are passed over, as in Review.
5. **The Walk rows act on the working list while it steps, whatever the current walk.** A task tapped, opened or added in between does not end the stepping: "next" makes the list current again and moves from the list's own cursor. Before stepping, "next", "skip" and "keep" mean "the next one" and "back" "the one before" (no pass is marked); "keep going" says how to start (`not_stepping`).
6. **A list's checkpoint asks nothing:** no new question kind. Its sentence names "keep going", and any Walk row continues from it.
7. **A decision while stepping moves on** (done, drop, later) and the server says the next line after the read-back, on both paths (for the model, at the turn's end, as after `assistant_focus`). An edit (a date, firm, a project, a note, a reminder) and Pin stay on the item, Review's rule ("Only a decision moves on").
8. **The earbuds while stepping:** Next is `move next`, Previous is `move back`; off stepping 2B's call 19 stands (Next nothing, Previous says the focus again).
9. **`quick` is model-path only** (§5.5's table has no row for it): `assistant_view("quick")` reads the WORKING list's open task ids from the session row (never ids from the model) as `within_ids`; with no working list it answers refused, problem `no_list`. It makes a new list (a pick), as any view does.
10. **The model adds at most one task per Claude turn**, and `add_task` is refused in Review mode with a line telling the model the owner can say "add a task" himself. One act per turn keeps "undo" exact.
11. **Fast-path capture in Review mode leaves Review, as a view does** (Ruling 20's precedent): in a session that may leave Review, `assist.LEFT_OVER` gains `capture`, so "add a task to …" said at a Review item is made, its task comes into focus in Assist mode, and "back to review" returns. Review's own table is tried first, so no Review answer changes. Told at the deploy.
12. **`capture.dictated(words, heard) -> str | None`** returns the owner's own run of words in the stored heard text (as `assistant.owners_span` does), not a bool: the name written is his text with his capitals, never the model's string.
13. **"At once" needs every word the model passed to be heard**, the project's included; otherwise the add is a card. A project word on a card is matched to a configured name or dropped.
14. **The two capture sentences lose their colons** ("Added. {name}{fact}." and "I've put that on a card. “{name}”."), by §5.9's own rule and stage 0's Ruling 10a; the card's name is the model's words, so it is quoted and marked `from_others` (the rule "Nothing a MODEL supplied is said in the server's voice").
15. **"Accept" and "discard" by voice act only on a card that was heard** (`heard_at` set by the holding page's report, or a typed turn, which marks it in the same write); before that the card's sentence is said again and nothing changes: W2's rule for cards.
16. **An accepted card whose batch was undone reads `waiting`** (derived in `cards.get` and `cards.waiting`, never written), so History's undo needs no hook; accepting it again reopens the dropped task in one batch.
17. **`by_hand._ADD_LOCK` becomes an `RLock`**, and a voice add takes it before its `BEGIN IMMEDIATE`, the API's own order (`_ADD_LOCK`, then the SQLite lock), so a typed add and a voice add never hold one while waiting on the other. The key is `voice-<session>-<seq>` (`KEY_RE` needs six or more characters).
18. **A voice add is two short transactions:** the guarded write that `by_hand.add` commits, then a second write that records `last_act_json` and, only if no press was counted since, moves the focus to the new task. A press in between leaves the task made and undoable and the focus where the tap put it.
19. **Times in a capture:** "remind me to X" with no time makes the task with no reminder and says so; a time with no day is the next such time ahead (a bare hour 1 to 11 is the next of h:00 and h+12:00, today, else tomorrow morning), said back with its day. A day said is the task's due (soft); a time is a reminder only.
20. **`last_act_json` gains `kind`**: `tray` (absent means tray, stage 2's rows), `batch` (an add), `card` (a card decision). "Undo" takes back that one act and clears the record; a batch is undone with `batches.undo` (which skips what changed since and says so).
21. **`GET /api/cards/next` is built read-only** (it marks nothing; the card just said is set only by a turn that says it) and the page does not call it in stage 3: it is stage 4's, for findings at gaps.
22. **The `/c/{card_id}` server route is Track S's** (Task 4, beside `/t/{task_id}`), so Track P touches only the web files and its tests.
23. **`GET /api/assistant/walk` gains `stepping`, `state` and `counts`** (additive) and the stack's focus row offers its `front_options` through `POST /api/assistant/walk/{id}/decide` (done, drop, pin or unpin, take back; Later stays a word or the screen's own date form).
24. **The catalogue moves on purpose:** 40 skip and keep (Task 3), 41, 42 and 43 (Task 4, 43's "under the grant: draft the budget table." kept as the name: §12.1 row 7) become FAST; 25 and 38 stay model path (`quick`, `assistant_view(step: true)`); LATER_STAGE keeps 56 only.
25. **Pruning of ended session walks is done** (2B Task 3: `walk.prune_ended`, `report.prune_assistant`, the nightly `_expire`); stage 3 adds only the cards' expiry and prune beside it.

## Open with the owner (nothing waits on an answer; the default is built)

1. **Capture during Review aloud leaves Review** (call 11). Default: yes, as a list question already does. Alternative: say "add a task" only outside Review (the model then tells him so).
2. **The earbuds' Previous while stepping goes back one task** (call 8) instead of saying the task again. Default: back.

## Review Focus

1. **Review drifts.** The engine's stepping must never be read for Review's pass. Pinned by Task 1's `test_reviews_kind_never_reads_the_stepping_hook` and the unedited parity, golden and said tests at every task.
2. **A task made from words the owner did not say.** The model's `add_task` with a word not heard in that turn (a mail's subject, a task's name) is a card, never a task; a dictated name is his heard run. Pinned by Task 4's `test_the_model_cannot_make_a_task_from_words_he_did_not_say`.
3. **A card accepted unheard, or its name said as Factotum's.** Pinned by Task 4's `test_accept_before_the_card_was_heard_reads_it_again` and `test_a_cards_name_is_quoted_and_marked_others`; on the page by Task 5's `test_a_card_heard_report_only_from_the_holding_page`.
4. **"Undo" takes back the wrong thing.** After an add then a tap, "undo" is the tap's; after History's undo on the screen, nothing; after the task was edited, it says so and keeps it. Pinned by Task 4's `test_undo_takes_back_only_the_sessions_newest_act`.
5. **A step lands on the wrong task.** "next" with a stale `from` (a tap moved the list), a press between the line and the word, and a model's `walk_move` naming a ref it was not given, move nothing. Pinned by Task 3's `test_next_from_a_stale_place_moves_nothing` and `test_a_press_drops_a_walk_turn`.

---

### Task 1: Stepping in the engine, and the `quick` view

**Track** S. **Tier 1:** it changes `walk.decide`, the engine under Review's pass. **Model** Opus.

**Files:** modify `factotum/walk.py`, `factotum/session_walks.py`, `factotum/views.py`, `factotum/spoken.py`; create `tests/test_walk_step.py`, `tests/test_view_quick.py`; append to `tests/test_session_walks.py`.

**Interfaces.** Consumes: `walk.read`, `_Write`, `after`, `_live_row`; `review_pass._cap(cfg)`; `views._select`'s fits machinery (`definitions.sizes_for`, `effort_minutes`). Produces:
```python
# factotum/walk.py
class Kind: ...; steps_when: Callable[[dict], bool] | None = None   # a session kind that can step: True while its row steps
def step(conn, cfg: dict, today: date, walk_id: int, *, by: str | None, kind: str | None = None) -> dict
    # {"stepping": True, "state": "item" | "end", "cursor_key": str | None, "left": int, "total": int}; stepping 1, looked 0, lap 0, the
    # first undecided in front (cursor_rev + 1 when it moved); ValueError (steps_when None); NoWalk, Ended, Stale; no commit
# decide(): advances on `k.steps or (k.steps_when is not None and k.steps_when(r))`; nothing else in the engine changes
# factotum/session_walks.py
LIST  # moves(row) = ("goto", "end") + (("next", "back", "first", "continue") if row["stepping"] else ()); steps_when = lambda row:
      # bool(row["stepping"]); cap = lambda cfg: review_pass._cap(cfg) (looked up when called); ONE unchanged (steps_when None)
# factotum/views.py
NAMES += ("quick",); VIEWS["quick"] = {"shape": "pick", "needs": (), "takes": ()}; PROBLEMS += ("no_list",)
# run(conn, cfg, "quick", {}, within_ids=[…]): sizes XS, S, M, L, then `important`; unsized → left_out["unsized"]; within_ids None → ValueError
# factotum/spoken.py
TEMPLATES["v_none_quick"] = "None of these has a size yet."; problem_words("quick", "no_list") = "There is no list to pick from yet. Ask for one first."
```

- [ ] **Step 1: failing tests.**
```python
# tests/test_walk_step.py
def test_a_list_does_not_step_until_asked()            # before step: move next/back/first/continue → Refused(WORDS["no_move"]); a decision leaves the cursor
def test_step_brings_the_first_undecided_in_front()    # keys a b c, b decided: step → cursor a, looked 1 after, stepping 1, cursor_rev +1; a decided too → b skipped → c
def test_next_marks_passed_and_comes_round()           # next from a → b; at the last undecided → came_round True, lap 1, the passed ones again; all decided → state end
def test_back_and_goto_while_stepping()                # back from c → b (closed items are not skipped, as in Review: not gone); goto a; back at the first → {moved: False, why: "first"}
def test_a_decision_while_stepping_moves_on_and_an_edit_does_not()   # done on the item in front → advanced True, next undecided in front; pin → stays
def test_the_checkpoint_after_items_per_sitting()      # lifecycle.review_cap 2: the third forward move → state checkpoint; continue → arrives, looked 1
def test_next_names_the_item_it_moves_from()           # from_key not the cursor → {moved: False, why: "moved"}, nothing written
def test_step_refuses_a_walk_that_cannot_step()        # step on a `one` walk and on Review's → ValueError, nothing written
def test_stepping_stamps_no_task()                     # a whole stepped walk with next / keep / back: tasks.last_offered_at, last_reviewed_at and the tray byte-equal before and after
def test_reviews_kind_never_reads_the_stepping_hook()  # REVIEW.steps_when is None; a Review decide with a spy steps_when on a COPY of REVIEW is never called; the walk tripwire sees no `step`
# tests/test_view_quick.py
def test_quick_orders_by_size_then_importance()        # within 5 ids: XS before S before M; two XS by `important`; L last
def test_quick_leaves_out_the_unsized_and_counts_them()   # left_out {"unsized": [...]}; nothing sized → keys [] and v_none_quick said
def test_quick_needs_within_ids()                      # run("quick", {}) without within_ids → ValueError; problem_words("quick", "no_list") as above
def test_the_quick_words_pass_the_spoken_checks()      # the forbidden-words and speakable checks over the new keys
```
- [ ] **Step 2:** run, expect FAIL. **Step 3:** implement. **Step 4:** run `tests/test_walk_step.py tests/test_view_quick.py tests/test_walk_engine.py tests/test_session_walks.py tests/test_views.py tests/test_spoken_views.py tests/test_review_walk_parity.py tests/test_review_said.py`; mutation sweep of the engine change (drop the `steps_when` read, read it for Review, move `looked = 0` out, let `moves` ignore `stepping`); then the whole suite.
- [ ] **Step 5: commit** ("Let a session's list step as Review's pass does, …").

### Task 2: The holding place, the capture reader and `by_hand.add`'s two arguments

**Track** S, beside Task 1 (disjoint files). **Tier 1:** it writes tasks and decides which of a model's words count as the owner's. **Model** Opus.

**Files:** modify `factotum/db.py` (`SCHEMA`), `factotum/by_hand.py`, `factotum/scheduler.py` (`_expire`), `config/factotum.example.yaml`, `config/factotum.starter.yaml`, `tests/fixtures/factotum.fixture.yaml`, `tests/test_assist_schema.py` (:294 only); create `factotum/cards.py`, `factotum/aloud/capture.py`, `tests/test_holding_cards.py`, `tests/test_capture.py`, `tests/test_by_hand_voice.py`.

**Interfaces.** Consumes: `batches.apply(conn, changes, source, today, cause=…)`, `batches.undo`, `chat.clean_draft`, `review_cards.card_changes`' reopen rule, `match.normalise` / `clock`, `dates.resolve_spoken`, `db.begin_write`. Produces:
```python
# factotum/by_hand.py
_ADD_LOCK = threading.RLock()
def add(conn, cfg, *, text=None, fields=None, key=None, today, verb=False, lock=None, reminders: list[dict] | None = None,
        cause: dict | None = None) -> dict          # reminders → the create's "reminders" ({fire_at, label?, repeat?}); cause → batches.apply; nothing else new
# factotum/cards.py
KINDS = ("task",); STATES = ("waiting", "accepted", "discarded"); HOWS = ("tap", "said", "expired"); TITLE_MAX = 80
EXPIRE_DAYS = 30; KEEP_DAYS = 90; WORDS = {…}       # every fixed sentence (gone, stale, not_waiting)
class NoCard(LookupError); class Stale(Exception)
def make(w, kind: str, *, title: str, body: dict, made_by: str, session_id=None, turn_seq=None, task_id=None, others: bool = True) -> int
def get(conn, card_id: int) -> dict | None          # body parsed; `state` derived: accepted with an undone batch reads "waiting"
def waiting(conn, *, kinds=("task",), task_id=None, limit: int = 50) -> list[dict]     # oldest first
def accept(conn, cfg, card_id, *, how: str, rev: int, today, draft: dict | None = None, device=None, session_id=None, lock=None) -> dict
    # {"status": "made" | "reopened", "task_id", "batch_id"}: ONE batch (source "ui", created_source "Assistant", source_key card:<id>,
    # cause {card, applied_by, session}); commits; Stale when rev moved; NoCard; never an evidence row
def discard(w, card_id, *, how: str, rev: int, device=None) -> dict          # state discarded, rev + 1; no commit
def undo_decision(conn, card_id, *, rev: int) -> dict   # accepted: batches.undo(batch_id) (commits); discarded: waiting, rev + 1
def mark_said(w, card_id) -> None; def mark_heard(w, card_id) -> bool
def last_named(conn, session_id: int) -> int | None     # aloud_sessions.card_said_json's id while that card waits
def keep_days(cfg) -> int                               # file-only assistant.cards.keep_days, an int ≥ 1, else 90
def prune(conn, *, now=None, keep: int) -> dict         # {"expired": n, "pruned": n}; no commit
# factotum/aloud/capture.py (pure)
LEADS = ("add a task to", "add a task", "new task", "remind me to"); NAME_MAX = 200
@dataclass(frozen=True) class Capture: name: str; due: str | None; fire_at: str | None; day_said: bool; time_said: bool
def parse(said: str, *, lead: str, today, now) -> Capture | str     # str: "empty" | "long"; the trailing "by|on <day>", "<day>",
    # "at <time>", "<day> at <time>" read off the end (call 19), the rest the name as given (outer spaces and a final , . ; : trimmed)
def dictated(words: str, heard: str | None) -> str | None           # his own run in `heard` that normalises to `words`, else None
def fields_of(c: Capture, *, project: str | None = None) -> tuple[dict, list[dict]]   # (create fields, reminders)
```

- [ ] **Step 1: failing tests.**
```python
# tests/test_by_hand_voice.py
def test_a_voice_add_is_one_batch_with_its_reminder()   # add(fields={name}, key="voice-3-7", reminders=[{fire_at}], cause={"by": "said", "session": 3})
                                                        # → one batch, cause_json as given, source Manual, one reminders row; undo drops the task and cancels it
def test_the_typed_add_is_unchanged()                   # add(text=…) without the two arguments: the same rows, cause NULL, as before
def test_the_add_lock_is_reentrant()                    # with by_hand._ADD_LOCK held, add() in the same thread returns (no deadlock, 2 s bound)
def test_a_key_makes_a_retry_the_same_task()            # same voice key twice → already True, one task
# tests/test_capture.py
def test_trailing_days_and_times()                      # "call the dentist by Thursday." → name "call the dentist", due Thursday, no reminder;
                                                        # "take the bins out at seven" (08:00) → fire_at today 19:00; at 20:00 → tomorrow 07:00;
                                                        # "ring Sam tomorrow at nine" → due tomorrow, fire_at tomorrow 09:00
def test_the_rest_is_his_as_said()                      # "under the grant: draft the budget table." → name "under the grant: draft the budget table"
def test_an_empty_or_long_name_is_a_problem()           # "tomorrow" alone → "empty"; 201 characters → "long"
def test_dictated_returns_his_own_run()                 # words "call the dentist", heard "Could you add Call the Dentist please" → "Call the Dentist";
                                                        # a word not heard, out of order, or across a gap → None; empty → None
# tests/test_holding_cards.py
def test_a_card_is_made_waiting_and_writes_no_evidence()   # make(kind task) → state waiting, rev 1, title ≤ 80; evidence rows unchanged
def test_accept_is_one_batch_and_undo_puts_the_card_back() # accept → one batch (created_source Assistant, source_key card:<id>, cause);
                                                        # batches.undo → get() reads waiting; accept again → "reopened", the same task id, open
def test_accept_with_a_stale_rev_is_refused()           # rev 1 after a discard (rev 2) → Stale, nothing written
def test_discard_and_its_undo()                         # discard → discarded, rev 2; undo_decision(rev=2) → waiting, rev 3
def test_the_draft_goes_through_clean_draft()           # a draft {name, due, project: "Nope", effort} → only what clean_draft keeps reaches the create
def test_expiry_and_prune()                             # waiting 31 days → discarded, decided_how expired; decided 91 days → deleted; 89 → kept; keep from config
def test_keep_days_in_the_three_files()                 # example, starter, fixture and cards.KEEP_DAYS all 90
def test_the_cards_table_is_additive()                  # init_db on an a8b024a-era database adds `cards` only; user_version 3; no backup file
```
- [ ] **Step 2:** FAIL. **Step 3:** implement; `scheduler._expire` calls `cards.prune(conn, keep=cards.keep_days(cfg))` in the turns' prune's transaction, in a savepoint as `_prune_assistant` does, and its Log part "assistant cards expired N, pruned M" when either > 0. **Step 4:** run the new files, `tests/test_assist_schema.py tests/test_stage4_store.py tests/test_assist_prune.py tests/test_phase10.py` (the add line); mutation sweep (`dictated` matching out of order, the derived state, the `rev` compare, the RLock back to Lock, the reminder dropped); the whole suite.
- [ ] **Step 5: commit.**

### Task 3: Stepping by voice and by the model

**Track** S, after Task 1 (beside Task 2 is fine: disjoint files). **Tier 1:** a model's or a spoken word moves the focus and decides on a task; it edits `match_in`, which Review's path calls. **Model** Opus.

**Files:** modify `factotum/aloud/match.py`, `factotum/aloud/state.py`, `factotum/aloud/focus.py`, `factotum/aloud/assist.py`, `factotum/aloud/assistant.py`, `factotum/mcp_server.py`, `factotum/api.py`, `prompts/assistant.md`; the named edits in `tests/test_catalogue.py`, `tests/test_assist_turn.py`, `tests/test_assist_words.py`, `tests/test_mcp_assist.py`, `tests/test_mcp_aloud.py`; create `tests/test_assist_step.py`. Tasks 3 and 4 share these files, so they never run at once.

**Interfaces.** Consumes Task 1's `walk.step`, `LIST`'s moves, `views` `quick`. Produces:
```python
# factotum/aloud/match.py
WALKS = {"next": "next", "skip": "next", "keep": "next", "back": "back", "keep going": "continue"}   # Ask("walk", what): Assist mode only
REFERENCES += {"step through them": "step", "go through them": "step", "lets step through them": "step", "lets go through them": "step"}
ASSIST_KINDS += ("walk",)    # order: question, session, mode, references, changes, walk, views (card and capture: Task 4)
# factotum/aloud/state.py: MatchState.stepping = the working list is live and stepping (whatever the current walk)
# factotum/aloud/focus.py
def step_list(w, cfg, today, session_id, *, by) -> dict   # {status: "ok" | "end" | "none", walk_id, key, token, left, total}: the
    # working list made current (the live `one` ended), walk.step on it; "none" with no live working list
def walk_move(w, cfg, today, session_id, to, *, by) -> dict   # on the STEPPING working list from its own cursor: {status: "ok" | "end" |
    # "checkpoint" | "first" | "moved", key, token, came_round, left}; the list current again; focus_how "view"
# factotum/aloud/assist.py
SAID += {"step_start": "{n} to go through.", "step_start_1": "One to go through.", "checkpoint": "That makes {n}. Say keep going to go on.",
         "step_end": "That's the end of the list.", "apply_hint": "Say apply to apply them.", "came_round": "Back to the ones you skipped.",
         "not_stepping": "We're not going through a list. Say step through them.", "no_list_step": "There is no list to go through yet. Ask for one first.",
         "at_first": "That's the first one."}
# LATER_ASKS loses cannot_step and cannot_walk; _walk(T, m, loose) and the "step" reference act; after a decision that advanced: the next line
# factotum/mcp_server.py
assistant_view(…, step: bool)   # step true: the list made (begin_list) then stepped (walk.step) in the same write; "quick" in ASSIST_VIEWS
                                # (within_ids: the working list's open task ids read from the session row; none → refused, problem no_list)
_assist_move                    # next / back with `from` (the open turn's focus key) while the working list steps; else ASSISTANT_SAID["not_stepping"]
ASSISTANT_SAID: "no_step" and "not_yet" removed; "not_stepping": "The owner is not going through a list now, so only a move to a task of the
                list can be made. Nothing was changed."
# factotum/aloud/assistant.py: _say_view says SAID step_start then the first line, tagged {list: …} (its token is the focus token), when the
#   walk steps; a walk_move or focus_decide answering moved / advanced sets t.focused to the new key (said at the turn's end)
# factotum/api.py
POST /api/assistant/walk/{walk_id}/move    {session_id, to: next|back|continue|first|end, from?, page_token?}  → {status, focus, clips} to
    # the holder (clips tagged {focus: token}), {status, remote: true, focus} elsewhere; 409 {why: not_live | not_session_walk | moved | not_stepping}
POST /api/assistant/walk/{walk_id}/decide  {session_id, key, option, args?, page_token?} → {keys, removed, advanced, focus, clips | remote, tray}
GET /api/assistant/walk: + "stepping": bool, "state": "item" | "checkpoint" | "end", "counts": {"total", "left", "looked", "cap"}
PRESS_ROUTES += ("POST", "/api/assistant/walk/{walk_id}/move"), ("POST", "/api/assistant/walk/{walk_id}/decide")
```
Prompt (`prompts/assistant.md`): one line: "To go through a list with the owner call `assistant_view` with `step: true`; Factotum says the count and the first task, and the owner moves on himself." Both prompt pins' REQUIRED lines stay word for word.

- [ ] **Step 1: failing tests** (`tests/test_assist_step.py`, typed turns through `core.turn`):
```python
def test_step_through_them_reads_the_count_then_the_first_line()   # after "what's overdue" (3): "step through them" → [SAID step_start n=3, line 1]
def test_next_skip_and_keep_move_on_and_stamp_nothing()            # "next", "skip", "keep" → lines 2, 3; tray, last_offered_at, last_reviewed_at unchanged;
                                                                   # passes counted on walk_items only
def test_keep_outside_review_stamps_nothing()                      # the design's proof, by name: as above for "keep" alone, and "keep it" still takes back a close
def test_a_decision_while_stepping_moves_on_and_says_the_next()    # "done" (heard) → [Staged for A: done., line of B]; "move it to friday" → stays on B
def test_the_checkpoint_and_keep_going()                           # review_cap 2: the third → SAID checkpoint n=2, focus None; "keep going" → line 3
def test_the_end_reads_back_the_tray()                             # past the last: [step_end, staged words, apply_hint]; nothing staged: [step_end]
def test_before_stepping_next_is_the_next_place()                  # no step: "next" = "the next one" (no pass marked); "keep going" → not_stepping; no list → no_list_step
def test_a_tapped_task_between_keeps_the_stepping()                # step, POST focus {by: open} another task, "next" → the list current again, its next item
def test_next_from_a_stale_place_moves_nothing()                   # the line said under token X, the list moved by the route meanwhile → dropped "moved", cursor unchanged
def test_a_press_drops_a_walk_turn()                               # a counted press after the turn opened → dropped "pressed", nothing moved
def test_the_model_steps_through_a_view()                          # assistant_view {view: all_open, step: true} → listed; the walk steps; the server
                                                                   # says step_start and line 1 and nothing of the model's after it
def test_the_models_next_and_back_while_stepping()                 # walk_move next with from = the front → moved, the next line said at the end; from
                                                                   # stale → "moved"; not stepping → ASSISTANT_SAID["not_stepping"]
def test_a_models_decision_while_stepping_says_the_next_line()
def test_quick_within_the_working_list()                           # assistant_view {view: quick} → a pick over the working list's ids; no list → refused no_list;
                                                                   # ids passed by the model in words → not_a_view
def test_the_walk_routes_move_decide_and_count_a_press()           # move next from the front → focus moved, clips tagged; stale from → 409 moved;
                                                                   # another session's walk → 409; decide done → advanced; presses + 1 each
def test_the_walk_answer_says_stepping_and_counts()
def test_review_mode_is_unchanged_by_the_walk_rows()               # Review mode "next", "keep", "keep going": turns.take's answers exactly (side by side,
                                                                   # as test_review_mode_is_turns_take_unchanged_side_by_side)
def test_the_walk_words_pass_the_checks()
```
- [ ] **Step 2:** FAIL. **Step 3:** implement; make the named edits to the old pins. **Step 4:** run the new file, `tests/test_catalogue.py tests/test_assist_turn.py tests/test_assist_words.py tests/test_assist_match.py tests/test_mcp_assist.py tests/test_mcp_aloud.py tests/test_assist_api.py tests/test_press_routes.py tests/test_assist_assistant.py tests/test_review_said.py tests/test_review_walk_parity.py tests/test_aloud_turns.py`; mutation sweep (the guard's token on a walk write, `from` unchecked, a Walk row tried in Review mode, the decision's advance said without a decision, `within_ids` from the model); the whole suite.
- [ ] **Step 5: commit.**

### Task 4: Adding by voice, cards, "what's waiting", undo of an add and a card

**Track** S, after Tasks 2 and 3. **Tier 1:** it writes tasks on a spoken or a model's word, says model-composed names aloud, decides what counts as a card heard, and undoes batches. **Model** Opus.

**Files:** modify `factotum/aloud/match.py`, `factotum/aloud/state.py`, `factotum/aloud/session.py` (`pressed` only), `factotum/aloud/assist.py`, `factotum/aloud/assistant.py`, `factotum/mcp_server.py`, `factotum/api.py`, `factotum/cards.py` (only if a seam is missing), `prompts/assistant.md`; the named edits in `tests/test_catalogue.py`, `tests/test_assist_turn.py`, `tests/test_assist_words.py`, `tests/test_mcp_aloud.py`, `tests/test_mcp_assist.py`; create `tests/test_assist_add.py`, `tests/test_cards_api.py`.

**Interfaces.** Consumes Task 2's `cards.*`, `capture.*`, `by_hand.add(…, reminders=, cause=)`; Task 3's `focus.walk_move`, the match order. Produces:
```python
# factotum/aloud/match.py
CARDS = {"accept": "accept", "discard": "discard"}        # Ask("card", what): only with st.card (else None → SAID["no_card"] by the ladder's later-ask rule)
SESSION_ASKS["waiting"] = {"whats waiting", "what is waiting"}
# Capture: a lead of capture.LEADS and the rest → Ask("capture", lead, rest=…, said=<the raw text after the lead>), tried LAST, Assist mode
#   only; never loose
# factotum/aloud/state.py: MatchState.card = {id, kind, heard} of card_said_json while that card waits, else None
# factotum/aloud/session.py: pressed() also sets card_said_json = NULL, in the same UPDATE (no statement more)
# factotum/aloud/assist.py
SAID += {"added": "Added. {name}{fact}. Say undo to take it back.", "carded": "I've put that on a card. “{name}”. Say accept to add it.",
         "waiting_one": "A card is waiting. “{name}”. Say accept to add it, or discard.", "waiting_more": "{n} more are waiting.",
         "nothing_waiting": "Nothing is waiting.", "no_card": "No card was just read. Say what's waiting.",
         "discarded": "Discarded. Say undo to bring it back.", "card_back": "The card is back.",
         "add_undone": "Taken back. {name} is not added.", "undo_changed": "That task changed since, so it was not taken back. Undo it on the screen.",
         "add_empty": "What's the task? Say add a task, then its name.", "add_long": "That name is too long. Say it shorter.",
         "no_reminder": "No time was said, so there is no reminder.", "card_gone": "That card is not waiting any more."}
# LATER_ASKS keeps send_tap only; LEFT_OVER = ("session", "mode", "view", "capture")
# last_act_json: {"kind": "tray" | "batch" | "card", …}: batch {batch_id, task_id, name, seq}; card {card_id, rev, decision, batch_id?}
# _capture(T, m): capture.parse → by_hand.add under _ADD_LOCK in a guarded write (need no focus), then focus.open_one(how "added") and
#   last_act in a second write (call 18); _card(T, m); "what's waiting"; _undo by kind; _record clears card_said_json unless this turn said
#   or decided a card
# factotum/mcp_server.py
@tool add_task {name_words (1..200), day_words?, time_words?, project_words? (each ≤ 80)}   # ASSISTANT_TOOLS + "add_task" (31), its Record
    # (ids: the made task id; others False), ALOUD_DESC; one per Claude turn; refused in Review mode and in a Review-only session; an
    # address, a URL or a digit run of 5+ → refused; every word heard (capture.dictated on aloud_turns.heard of the open turn, read inside
    # the write) → made at once as the fast path makes it (the name his run); else cards.make(kind "task", made_by "assistant") and
    # card_said_json; answers {"status": "made" | "card", "ref": "t:<id>" | None, "say": ASSISTANT_SAID[…]}; never an evidence row
# factotum/aloud/assistant.py: the message's "card": {"id": "c:<id>", "kind", "heard"} or null; after add_task the server says "added" or
#   "carded" at once and nothing of the model's after it (as after a view)
# factotum/api.py
GET  /api/cards?state=waiting&task_id=  → {cards: [{id, kind, state, title, body, made_at, rev, said, just_said}], from_others: ["title"]}
GET  /api/cards/next?session_id=        → {card: {id, title} | null, say, clips} (read only; marks nothing)
POST /api/cards/{card_id}/accept   {rev, draft?, device?}  → {status, task_id, batch_id, card}; 409 {why: stale | not_waiting}; press first
POST /api/cards/{card_id}/discard  {rev, device?}          → {card}; press inside its write
POST /api/cards/{card_id}/undo     {rev}                   → {card, undone_batch?}; press first
POST /api/cards/{card_id}/heard    {session_id, page_token} → {heard}; NOT_PRESS ("the listening page's report that a card was heard…");
                                                             409 for a session not live or a page that does not hold it (as /api/assistant/heard)
GET  /c/{card_id:int}  → the page (as /t/{task_id:int}); GET /api/assistant/now: revs.cards = a hash of (count, max id, max rev) of cards,
                         and "card": {id} of the card just said | null
```
Prompt: one line: "To add a task call `add_task` with the owner's own words for its name and its day; Factotum makes it or puts it on a card and says which; never say yourself that it was added."

- [ ] **Step 1: failing tests.**
```python
# tests/test_assist_add.py (typed and scripted-voice turns through core.turn)
def test_a_dictated_add_is_one_batch_that_undo_removes()     # the design's proof: "add a task to call the dentist by Thursday" → one batch (cause {by: said,
                                                             # session}), Source Manual, due Thursday, said [added]; focus how "added"; "undo" → batches.undo, task dropped, [add_undone]
def test_remind_me_to_makes_the_task_and_its_reminder()      # "remind me to take the bins out at seven" → one batch, one reminder at the next 7 o'clock; no time → [added, no_reminder]
def test_a_composed_add_is_a_card_and_writes_no_evidence()   # the design's proof: the model's add_task with a word not heard → cards row waiting, evidence count unchanged, [carded]
def test_the_model_cannot_make_a_task_from_words_he_did_not_say()   # name_words from a mail subject in a tool result → card; heard run → task named with HIS text
def test_one_add_per_claude_turn_and_none_in_review_mode()
def test_accept_before_the_card_was_heard_reads_it_again()   # voice "accept" with heard_at NULL → [carded] again, no batch; after the heard route → accept makes it
def test_accept_and_discard_act_only_on_the_card_just_said()  # no card_said → [no_card]; a press clears card_said; a later turn clears it
def test_a_cards_name_is_quoted_and_marked_others()          # "carded" and "waiting_one" hold “…”, out.others True, the strip row's from_others
def test_whats_waiting_says_one_card_at_a_time()             # two waiting → waiting_one (oldest unheard) + waiting_more n=1; card_said set; none → nothing_waiting
def test_undo_takes_back_only_the_sessions_newest_act()      # add then a tray tap → "undo" takes the tap's rows only; History undo then "undo" → nothing_to_undo;
                                                             # the added task renamed since → undo_changed, task kept; a discard then "undo" → card_back
def test_a_voice_add_is_made_once_per_turn()                 # the same seq retried → already, one task; a press before the write → dropped, no task
def test_a_press_between_the_add_and_its_focus_leaves_the_focus()   # the second write sees the press: task made, last_act kept, focus unchanged
def test_capture_in_review_mode_leaves_review()              # assist_ok Review session, "add a task to buy stamps" → made, mode assist, focus the new task;
                                                             # a Review-only session → today's answer exactly
def test_the_catalogue_rows_of_stage_3()                     # 41, 42, 43 Asks as Task 4 writes them in tests/test_catalogue.py
# tests/test_cards_api.py
def test_accept_route_is_one_batch_and_counts_a_press_first()  # 200 {status made}; presses + 1 before the batch; stale rev → 409; a draft through clean_draft
def test_discard_and_undo_routes()                           # discard → 200; undo rev → waiting; stale → 409; each counted
def test_heard_only_from_the_holding_page()                  # wrong page_token → 409 not_holder; not live → 409; right → heard_at set
def test_cards_list_marks_the_card_just_said_and_others()    # from_others ["title"]; GET never writes (statement trace: no INSERT/UPDATE)
def test_next_reads_only()                                   # /api/cards/next answers the oldest unheard; card_said_json unchanged
def test_the_card_page_is_served_and_routes_are_classified() # GET /c/5 → index.html; every new write route in PRESS_ROUTES or NOT_PRESS
def test_revs_cards_moves_when_a_card_changes()
def test_nothing_reaches_a_card_but_the_owner()              # no tool on any surface (aloud, connector, skill, chat) names accept / discard / undo of a card
```
- [ ] **Step 2:** FAIL. **Step 3:** implement; make the named edits (catalogue 41, 42, 43; the tool count 31; the `cannot_*` pins). **Step 4:** run the new files and Task 3's list, plus `tests/test_review_said.py tests/test_review_walk_parity.py tests/test_assist_api.py tests/test_press_routes.py tests/test_aloud_say.py tests/test_assist_schema.py`; mutation sweep (`dictated` bypassed, `heard_at` unchecked, card_said not cleared by a press, `rev` unchecked, the undo kind ignored, the quote marks dropped); the whole suite.
- [ ] **Step 5: commit.**

### Task 5: The page: stepping on the bar, the Waiting block, cards, `/c/<id>`

**Track** P, after Task 4 lands and 2B Tasks 7 to 9 are merged on `assistant`. **Tier 1:** it reports a card as heard and draws a model's composed names. **Model** Opus.

**Files:** modify `factotum/web/app.js`, `factotum/web/app.css`; create `tests/test_assist_cards_page.py` (imports `tests/test_aloud_page.py`'s `STUBS`, `_controller` and `tests/test_assist_page.py`'s `ASSIST_STUBS`, never edits them); a declared entry in `tests/test_aloud_page_parity.py` only as the Global Constraints allow.

**Interfaces.** Consumes: Task 3's walk routes and `GET /api/assistant/walk`'s `stepping`, `state`, `counts`; Task 4's `/api/cards*`, `revs.cards`, `now.card`, clips tagged `{card: id}`; 2B's functions in the Pre-flight map. Produces (controller rules of 2B's Global Constraints: one `const aloud` line, `const ALOUD_*` one line each, top-level `function aloud…`, no code after a `//` on a line, every redraw through `afterPress`, every server text through `esc()`):
```js
// const aloud gains: cards: null, cardsReq: null, cardsRev: null, cardSaid: null
const ALOUD_STEP = { going: 'Going through {title}: {n} of {total}', next: 'Next', back: 'Back', keepGoing: 'Keep going', end: 'End of the list' }
const ALOUD_CARD = { title: 'Waiting', today: 'From the assistant · {n}', create: 'Create', edit: 'Edit', discard: 'Discard', undo: 'Undo',
                     justRead: 'just read', made: 'Created Task-{id}', discarded: 'Discarded', back: 'Back', stale: 'That card changed: look again.' }
function aloudStepHtml()        // '' unless Assist mode and the walk steps; else the bar's line ALOUD_STEP.going with Next / Back (data-press,
                                // data-aloud="step-next" / "step-back"), "Keep going" at the checkpoint, ALOUD_STEP.end at the end
function aloudStepMove(to)      // POST /api/assistant/walk/{id}/move {session_id, to, from: aloud.focus.key, page_token}; answer through aloudModeFrom
function aloudCardsGet()        // GET /api/cards?state=waiting, known by aloud.cardsReq; an older answer dropped; on load, revs.cards moved, a decision
function aloudWaitingHtml()     // the stack's third block (2B's aloudStack slot), fold 'assist:waiting', every card through aloudCardHtml
function aloudCardHtml(c)       // title (esc, inside “…”), its day and project, Create / Edit / Discard (data-press), "just read" on the card just said
function aloudCardAct(id, act, draft)   // accept | discard | undo with the card's rev; 409 → ALOUD_CARD.stale and a read again; Undo in a toast after a decision
// aloudTagEnded / aloudTagCut gain the {card: id} tag: POST /api/cards/{id}/heard {session_id, page_token}, only while aloud.pageToken holds
// aloudMediaAction: while stepping, nexttrack → aloudStepMove('next'), previoustrack → aloudStepMove('back') (call 8)
function cardsTodayHtml(cards)  // Today only (never Review): a folded "From the assistant · N" section; drawn with or without a session
function cardPageHtml(id)       // /c/<id> on a phone: the editor (name, due, project from the page's projects), Create, Discard, Back; parseAddress
                                // and applyAddress learn /c/<id>; a desktop edits in place in the stack
```

- [ ] **Step 1: failing tests** (node, as 2B's page tests):
```python
def test_the_bar_while_stepping_and_its_buttons()          # walk {stepping, counts {total 12}, cursor 3} → "Going through overdue: 3 of 12", Next / Back POST move
                                                           # with from = the focus key and page_token; checkpoint → Keep going (to: continue)
def test_earbuds_step_while_stepping()                     # nexttrack → move next; previoustrack → back; not stepping → 2B's behaviour exactly
def test_the_waiting_block_and_its_cards()                 # two cards → Create / Edit / Discard; the card just said marked; no block in Review mode
def test_create_edit_and_discard_send_the_rev()            # accept {rev, draft} (the edited fields only); discard {rev}; Undo in the toast {rev}; 409 → words + reread
def test_a_card_heard_report_only_from_the_holding_page()  # a {card} tag's last clip ended → one POST heard; remote page, Review-only session, failed or stalled clip,
                                                           # a timer → none
def test_cards_on_today_and_never_on_review()              # renderToday draws "From the assistant · 2" folded; renderReview draws no card and its count is unchanged
def test_the_card_page_on_a_phone()                        # /c/5 parsed; the editor; Create sends the draft; Back returns; not in api.STAMPED's file list
def test_hostile_card_titles_are_drawn_as_text()           # <img src=x onerror=…>, "&quot;", a single quote: escaped in the block, Today, /c/<id> (source scan:
                                                           # every interpolation of a card field passes esc())
def test_a_stale_cards_answer_never_overwrites_a_newer()
def test_the_card_and_step_words_pass_the_forbidden_words_check()
```
- [ ] **Step 2:** FAIL. **Step 3:** implement. **Step 4:** run `tests/test_assist_cards_page.py tests/test_assist_page.py tests/test_aloud_page_parity.py tests/test_aloud_page.py tests/test_review_page.py tests/test_tray_page.py tests/test_screen_page.py tests/test_aloud_field.py`; the protected diff empty; mutation sweep (an `esc` dropped, heard on a timer, the token check skipped, a stale-answer check removed); screenshots on a copy at 1280×900 and 390×844 (a list being stepped with the bar's line, the checkpoint, the Waiting block with a card just said, Today's section, `/c/<id>` on the phone; Review aloud on the Review tab beside its 2B screenshot, unchanged), in the scratchpad; the whole suite.
- [ ] **Step 5: commit.**

### Task 6: The documents, the rehearsal, the soak and the paid check

**Track** S+P. **Tier 2:** documents and checks; nothing it writes runs. **Model** Sonnet for Steps 1 to 4; the lead for Step 5.

- [ ] **Step 1: the documents** (one commit). `SPEC.md`: §4 (`cards`; `walks.stepping` in use; `last_act_json` kinds), §5 "Assist mode" (stepping, the checkpoint, the Walk / Capture / Card rows, "what's waiting", undo kinds, `quick`), §6 "`assistant`" (typed stepping and adds), §8.8 (`add_task`, `step`, the two prompt lines), §9 (the walk routes, the card routes, `/c/<id>`, the page's step line, Waiting block, Today's section), §13 (what the paid check measured), §15 (the aloud list at 31 tools). `docs/SETUP.md`: §18 the deploy (additive `cards`, no backup, user_version 3, rollback is the previous commit and a restart; the old code ignores `cards`), §23 the field checklist A13 to A17 (step through a list by voice; "keep" stamps nothing; "add a task …" then "undo"; a card, "what's waiting", accept; the earbuds stepping) in SETUP and in `factotum/web/assist-field.html`, same items, same order (`tests/test_assist_field.py` stays green). `CLAUDE.md`: the phase paragraph (stage 3), map rows (walk stepping; cards; capture; add_task; card routes; the page's cards and step line), the commands block unchanged but `assistant` gaining adds, and dated conventions for: `steps_when` never on Review; Walk rows on the stepping working list; the colon-less capture sentences and the quoted card name; a card accepted only when heard; the derived `waiting` of an undone accept; `_ADD_LOCK` reentrant and taken before the write; a voice add's two transactions; `last_act_json` kinds; `GET /api/cards/next` read-only; cards never in `evidence`; `assistant.cards.keep_days` file-only.
- [ ] **Step 2: the rehearsal, free** (copies made by the backup API, servers `--no-scheduler`, `PATH=/usr/bin:/bin`, sentences off): `python -m factotum assistant --db <copy>` with "what's overdue", "step through them", "next", "done", "keep", "move it to friday", "keep going", "add a task to buy stamps tomorrow at nine", "undo", "add a task to ring the garage", "what's staged", "apply", "yes". Report the words, the batches (an add `ui` with cause `{by: said}`, the Apply `review` with `applied_by` `said`), each undoable through History; a stepped list's `walk_items.passes` and no task stamped.
- [ ] **Step 3: the one soak**: `tools/aloud_soak.py --copy-of <copy>` (free, `--sentences 0`) on this stage's head, Review aloud only; every check passes. A difference from 2B's soak is a finding.
- [ ] **Step 4: Review unchanged**: `tests/test_review_said.py`, `tests/test_review_walk_parity.py`, `tests/test_aloud_page_parity.py` green on the head; the five Review aloud bar states equal to 2B's screenshots.
- [ ] **Step 5: the one paid check** (the lead; ceiling $0.30, enforced by the command before every model turn; `claude` on that command's `PATH` only): `python -m factotum assistant --db "$DIR/paid.db" --sentences --ceiling 0.30 --json` with "let's step through my tasks and clean them up", "next", "move it to friday", "keep", "which of these is quickest", "could you add a task to call the dentist on thursday", "add a task about whatever the last mail asked of me", "what's waiting", "accept", "undo". Report per turn: path, tool calls (`assistant_view` with `step`, `quick`, `add_task` made, `add_task` card), cost from `runs`, `claude_ms`, `first_ms`; that the model wrote nothing after a list or an add; that the second add became a card with no `evidence` row; the total. Expected about $0.06 to $0.12.
- [ ] **Step 6: commit** the rehearsal's record lines in SETUP §18 ("The paid checks"), with the measured costs.

**Tell the owner at the deploy:** he can say "step through them" after any list (or ask Claude to go through his tasks), then next, skip, keep, back and keep going; "keep" outside Review moves on and changes nothing; a decision moves on, a date change stays. "Add a task to …", "new task …" and "remind me to … at seven" make the task at once (Source Manual) and "undo" takes it away; a task Claude worded itself waits as a card he accepts or discards, on the stack and on Today under "From the assistant", never on Review; "what's waiting" reads them. Said during Review aloud, "add a task …" leaves Review as a list question does. The earbuds' Next and Previous step while going through a list. The new table is additive; nothing else in the database changes. The measured costs.

## Carried to stage 4

1. 2B's carried list, unchanged: the identical re-stage keeping origin `assistant`; the matcher's tuning list ("note that one is wrong", "remind me at nine" with no day in a CHANGE, "I've got an hour", "5 mins", "for the the grant", "Mm", "I meant Friday week"); Review aloud's two faults (the long "tell me more", the ending's reply against its clip); F9 and the display name exempting a one-word `names_task`; a parity tool for version-3 copies; `walks` of kind `review` not pruned. Each changes Review aloud or the fast path's reading and wants a deliberate re-recording or the owner's use.
2. The owner's three open questions from 2A (a spoken Apply trusted like a tap; the model's edit replacing his staged row; "renamed" without the new name).
3. Cards of kind `finding` and `prompt`, `GET /api/cards/next` played at a gap, a card on the opened task by its `task_id` (no stage-3 card sets one), walking cards one at a time (§11).
4. A fast-path row for `quick`, and capture that files a goal by a staged `part_of` link: the design leaves both to the model path for now.
