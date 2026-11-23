# The assistant, stage 2A (the server: the session, the focus and the conversational core, with Review aloud as today): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task by task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build everything stage 2 needs on the server: the engine's changes, the walk kinds `list` and `one`, the session's focus and its heard rule, the matcher's stage-2 rows, the model's new tools with the wrapper that records what each returned, the new prompt, `core.turn`, the `/api/assistant/*` routes and `python -m factotum assistant`. A whole Assist-mode session can then be driven and checked without the page. This plan deploys first, with the page byte for byte unchanged. Review aloud on the owner's phone behaves exactly as today. Plan 2B (after the separator) is the page, and it is the deploy the owner notices.

**What this deploy changes for the owner (the whole list):**
1. Review aloud's model sees six renamed tools, one new prompt that keeps every rule of the old one, and a message with four more keys. Its sentences are checked by the paid soak (Task 11).
2. More taps count as a press. A tap on the tray, the add line, Apply or Undo in History, a chat Create, a suggestion's Create or Open, or a proposal's Apply or Dismiss now drops a Review aloud turn still in flight and clears its question. Today only Review's own controls do. This is design §5.4's rule.
3. `factotum effective` shows the new key `assistant.enabled` on. It has no control until plan 2B, and nothing on the page uses it.

Nothing else is visible.

**Architecture:** `factotum/walk.py` gains a moves hook, per-walk savepoints after an Apply and the session readers. Two new kinds live in `factotum/session_walks.py`, registered through `factotum/kinds.py`. `aloud_sessions` gains columns through `db.MIGRATIONS`, and two tables join `db.SCHEMA`. The migration is additive and has no `VERSIONED` step.
- **Review mode** keeps every code path of today: `turns.take`, `review_mcp`'s functions and the facade `review_pass`. A session started by a page that names no mode (today's page) is Review-only for its whole life.
- **Assist mode** is new code: `aloud/focus.py`, `aloud/state.py`, `aloud/confirm.py`, `aloud/assist.py`, `aloud/convo.py`, and `aloud/core.py`, which dispatches between the two modes.
- **The model.** The kept-open process keeps its command line, its start check and `DISALLOWED_KEPT`. It gets 30 tools, each wrapped so that what it returned is recorded first.
- **The golden file is re-recorded once (Task 4).** A mechanical diff shows exactly two kinds of change: two calls renamed, and one recorded row with new columns. A second recording, made in Task 1 on the untouched base, pins every sentence Review aloud says.

**Tech Stack:** Python 3.12, FastAPI, SQLite 3.45, pytest, the stand-in Claude (`tests/aloud_fakes.py`, `tests/fake_claude.py`), node 20 for the unchanged page tests, Chromium through playwright for the look.

**Spec:** `docs/superpowers/specs/2026-11-22-assistant-design.md`:
- §9.3; §5.2 to §5.9; §5.15 to §5.18; §6; §7; §12.1 rows 4 to 8, 20, 25 to 35, 38, 40, 45; §14.1 and §14.2.
- The notes `design/02-session-and-focus.md` (N2), `03-views-and-words.md` (N3) and `01-walk.md` (N1).
- The owner's decisions in `10-decisions.md`, which win over all of these.
- The carried list `/home/robert/factotum/.superpowers/kept/assistant/stage1/carried-to-stage-2.md`, items 1 to 19.

Where this plan departs from the design, "Planner's calls" says so.

## Design item → task

| Design §9.3 item | Task |
|---|---|
| Kinds `one`, `list` (not stepping); `reviews=False` | 3 |
| `walk.after_apply` for every live walk, from `tray._after_apply` | 2 (per-walk savepoints), 5 (the tray's session block) |
| Session columns; `assistant_seen`, `assistant_read` tables | 4 |
| Focus token, page token, heard rule in two modes, the guard | 5 (page token issued in 10) |
| Press coverage (`api.PRESS_ROUTES`) | 10 |
| `match_in` with the rows marked stage 2 | 6 |
| Spoken Apply in Assist mode with its cause | 7 |
| New tool list, recording wrapper, one view per turn | 4 (renames), 8 |
| The message and `prompts/assistant.md` | 9 |
| What is said when the model cannot run | 7 (sentences off), 9 |
| Session thread | 7 |
| `views.say_task`, `say_page` | 7 |
| `core.turn` | 7 |
| `/api/assistant/*` routes, the CLI | 10 |
| `card` field and `card_said_json` made empty for stage 3 | 4, 9 |
| After it: asks 1, 2, 3, 4, 6; changes on the focus; "back to review"; the tray applied by voice | 6, 7, 8, 9, 11 (by ear: plan 2B) |
| Proven: unedited start check, `DISALLOWED_KEPT`, the matcher's Review tests, the plain yes, the nonce, the claim tiers | Global Constraints |
| Proven: tool-list pin rewritten | 4, grown in 8 |
| Proven: the two read-out tests with only the name changed | 4 |
| Proven: route classification; heard from another page → 409 | 10 |
| Proven: W1, W2, W11 | 5, 8 |
| Proven: W8 | 7 |
| Proven: W10; `test_review_mode_heard_is_todays_rule`; `test_every_aloud_tool_records_what_it_returned` | 8 |
| Proven: an empty view makes no walk | 7 |
| Proven: a second view in a turn is refused | 8 |
| Proven: a `list` item set for Later stays decided after an Apply | 5 |
| Proven: a spoken Apply in Assist mode | 7 |
| Proven: the 62 utterances | 6 |
| Proven: a session through `core.turn` alone | 7, 10 |
| Paid checks: a general session ($0.30); the soak with `--sentences 3` ($0.30) | 11 |
| Carried items 1, 3, 4, 5, 8, 9 | 2 |
| Carried items 2, 6, 7, 14 (part) | 3, 5 |
| Carried items 10, 11 | 4 |
| Carried item 17 (part) | 7 |
| Carried items 18, 19 | 12 |
| Carried items 12, 13, 15, 16; the rest of 14 and 17 | Planner's calls |

## Global Constraints

- **Where.**
  - Work in `/home/robert/factotum/.worktrees/spoken-review`, branch `assistant`, from `bb3ab54` (equal to `main`; stages 0 and 1 are deployed from it).
  - `/home/robert/factotum` outside `.worktrees` is the owner's LIVE system. A builder never writes there, never reads its `.env` or `config/factotum.yaml`, and never touches port 8750.
  - The one exception is Task 13. There a server is pointed at that config by `FACTOTUM_CONFIG`: the process reads it, and the builder never opens it.
  - The lead merges and deploys.
- **A database to try things on** is a backup-API copy, never `cp`, each copy in a folder of its own:
  `/home/robert/factotum/.venv/bin/python -c "import sqlite3,sys; s=sqlite3.connect('file:/home/robert/factotum/data/factotum.db?mode=ro', uri=True); d=sqlite3.connect(sys.argv[1]); s.backup(d); d.close(); s.close()" "$DIR/copy.db"`
- **A dev server.**
  - Start it on its own line, from its tree as the working directory. Never after `cd … &&`, never under `env`, never piped through `tail` or `head`.
  - Its WHOLE `PATH` is `/usr/bin:/bin`, so no `claude` can be found. It always runs with `--no-scheduler`, on port 8751 or above:
    `PATH=/usr/bin:/bin FACTOTUM_DB="$DIR/copy.db" FACTOTUM_CONFIG=/home/robert/factotum/.worktrees/spoken-review/tests/fixtures/factotum.fixture.yaml /home/robert/factotum/.venv/bin/python -m factotum serve --port 8751 --no-scheduler > "$DIR/server.log" 2>&1 &`
  - Read its PID from `ss -ltnp 'sport = :8751'` and stop it with `kill <PID>`, never `pkill -f`.
  - Before any aloud session on a dev copy that is not Task 11's paid check, switch sentences off on that copy with `PUT /api/settings` and the body `{"values": {"review.aloud.sentences": false}}`. Confirm it through `GET /api/aloud`, which must say `"sentences": false`. Assist mode has no switch of its own for the model: its sentences follow the same `review.aloud.sentences`.
  - A browser script types only lines that `factotum.commands.parse` reads (checked first), never into Chat or a conversation box.
- **Tests:**
  - The command is `/home/robert/factotum/.venv/bin/pytest -q -p no:cacheprovider`, run from the worktree, offline. At `bb3ab54` it gives 3878 passed and 2 skipped, in about twelve and a half minutes.
  - The suite is green before every commit, and its count only grows. Nothing is removed, skipped or marked xfail.
  - The suite never needs a network, a GPU, a speech package or `claude`.
  - Each task runs its own files and every file named in its Step 4 before the suite.
- **`claude` runs only in Task 11's two named steps.** Each runs through the code under test, on a database copy, logging to the copy's `runs` table, under a ceiling enforced in code before each model call.
  - Everything else uses the stand-in Claude.
  - The bare `python -m factotum assistant` never starts a process.
  - No builder runs `chat`, `planner`, `sync-file`, `ripple`, `file-task`, `--real-claude` or `--sentences` outside Task 11.
- **Review mode exactly as today.**
  - **The page:** at every commit of this plan, `git diff bb3ab54 -- factotum/web skills tools/aloud_soak.py tools/aloud_soak.mjs tools/aloud_restart.py tools/aloud_restart.mjs` is empty.
  - **Tests that stay unedited and green** (a builder who believes one must change stops and reports to the lead):
    - `tests/test_aloud_page.py` (151 tests; its 85 `aloudBarHtml` outputs), `test_review_page.py`, `test_tray_page.py`, `test_aloud_field.py`;
    - `tests/test_aloud_match.py` (the matcher's Review tests);
    - `tests/test_runner_kept.py`: the start check at `:206` and `:217`, and `DISALLOWED_KEPT` at `:115`;
    - the plain-yes, nonce and guard tests in `tests/test_aloud_turns.py` and `tests/test_aloud_session.py`;
    - the claim-tier tests in `tests/test_aloud_assistant.py`.
  - **The only edits allowed to existing tests:**
    - Task 4's renames. Only an occurrence that names a tool of the aloud mode is renamed, each a pure rename. This covers the two read-out tests, `tests/test_mcp_aloud.py::test_a_risky_close_asks_through_the_session` and `::test_an_unheard_later_is_asked_with_its_day_as_said`.
    - Task 4's rewrite of `tests/test_mcp_aloud.py::test_the_allowlist`.
    - Task 8's growth of that test and of `::test_serve_stdio_in_the_aloud_mode`'s count (28 to 30).
    - Task 9's one REQUIRED line, the role line, in `tests/test_aloud_assistant.py`.
  - **Every sentence Review aloud says** is pinned by Task 1's recording. It is never re-recorded. Task 4 edits only its `TOOL` table.
  - **The frozen files and the golden file:** `tests/frozen/*`, `tests/golden/review_walk.json`, `tests/review_parity.py` and `tests/test_review_walk_parity.py` are never edited, except in Task 4's named steps. The differential, its forced lost compare-and-set and the frozen-pass golden run stay green through Tasks 2 and 3 as they stand.
  - **No public `walk` function on Review's path.** The harness's old world has no `walks` table, and its tripwire trips on any public `walk` function. So no code path that a Review-only session, a Review route, a review tool or `tray.apply` takes calls a public `walk` function, or reads `walks` directly, unless it first finds `aloud_sessions.walks_open = 1` or `mode = 'assist'`. Review's path reads its walk only through the facade `review_pass`.
- **Writes.**
  - Every write on the API's shared connection takes `commit_lock`: from its first write to its commit or rollback, never across a run, the ear or a network call.
  - Every tray, walk and session write starts with `db.begin_write` and reads after it.
  - A read never writes; a read route works on `PRAGMA query_only = ON`.
  - A write's first read of `walks` is the row it later compares (carried item 9, `LoseRace`).
  - No `async def` route writes.
  - A route checks its input before it calls the engine, since a caller's `ValueError` would surface as a 400 `detail`.
  - Writes in the aloud and assist modules use connections of their own (`db.connect`), never the shared one.
- **Words.**
  - Every fixed sentence is in a table: `assist.SAID`, `session_walks.WORDS`, `mcp_server.ASSISTANT_SAID`, `assistant.SAID`.
  - A forbidden-words check (`spoken.FORBIDDEN`) in the owning task's new test file reads each table, and each spoken one comes back unchanged from `review_mcp.speakable`.
  - `tests/test_stage4_agent.py` is not edited. It already reads `prompts/*.md` and every tool description.
  - "blocked" and "dependency" appear in nothing a person or an agent reads.
  - Text written by others is data. It reaches the model only marked as data, and never becomes a command or a ranked answer.
- **No person-specific fact in code or in a committed file.** Reports holding task text say so on their first line and stay in a scratchpad.
- **Mutation sweep.** Before committing, each implementer mutates its own new code (a flipped comparison, a dropped `WHERE`, a removed `begin_write`, a guard check skipped, a record not written) and names any mutant that survives in its report. A reviewer mutates in a `git archive` scratch copy, never in the worktree.
- **Commits:** one per task. The message is one long plain sentence, a blank line, then exactly `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>`.
- **Process** (stage 1's lessons):
  - A proof harness (Task 1) is reviewed by attack before anything leans on it.
  - A fixer works in a `git clone` under the scratchpad while another agent holds the worktree. The lead copies files in and commits them by name, checking that the tree hash equals the clone's.
  - An agent that dies of an overload is resumed with a message saying exactly what is on disk.
  - The deploy is one guarded line: the MainPID read and checked, the reviewed commit pinned, merge then kill (SETUP §18). `python -m factotum mcp` runs `init_db`, and so adds the new columns under the old service. That is harmless here, because the migration only adds.

## Review Focus

These are the five ways this plan could hurt the owner that no single task's tests would catch. Each is pinned by a named test in the task that owns the code.

1. **A change lands on a task he did not just hear** (W1, W2, W5, W11). A tap on the desk moves the focus while the phone listens. A spoken "done" that arrives before the new task's line was heard must stage nothing, read the line and ask. A model that focuses a task and decides on it in the same turn must stage nothing. Pinned by:
   - Task 5: `test_a_spoken_change_waits_until_the_focus_was_heard`, `test_the_model_cannot_change_what_it_brought_into_focus_this_turn`;
   - Task 8: `test_focus_decide_in_assist_mode_acts_on_the_heard_focus_only`.
2. **The model reaches past its tools** (W4, W10, B1, §5.6).
   - It names an id it was never given. Every tool must record what it handed the model before handing it over, or hand nothing.
   - A view call carries ids.
   - A second view arrives in one turn.
   - A tool applies, sends or creates outside the tray.
   
   Pinned by Task 8: `test_every_aloud_tool_records_what_it_returned`, `test_a_tool_whose_record_fails_hands_the_model_nothing`, `test_focus_takes_only_refs_the_server_gave`, `test_a_view_call_with_ids_changes_nothing`, `test_no_aloud_tool_applies_sends_or_creates`.
3. **A number he heard comes to mean another task** (W3, W8). A new list is pending until heard. "The second one" must resolve against the list he heard, by its stored order, closed and merged tasks kept in place. Pinned by Task 5's `test_a_new_list_is_pending_until_heard_and_places_resolve_against_the_list_before` and Task 7's `test_the_second_one_is_the_task_read_second_even_after_the_first_closed`.
4. **A spoken Apply in Assist mode** (§5.7, §6.3).
   - It must apply only the tray that was read back, bound to its revision, on a plain yes heard clearly.
   - It writes a `review` batch with `cause.kind` `assistant` and `applied_by` `said`.
   - It counts as the owner's for the hourly cap and for `known_recipients`, exactly as Review mode's.
   - It never marks the day reviewed.
   
   Pinned by Task 7: `test_a_spoken_apply_in_assist_mode_is_the_owners_and_reviews_nothing`.
5. **Review aloud drifts.** Pinned by:
   - Task 1: `test_review_mode_says_what_it_said_at_bb3ab54`, green from Task 1 to the last commit;
   - Task 4: `test_the_rerecorded_golden_differs_from_bb3ab54s_only_by_the_renames_and_the_new_columns`;
   - Task 5: `test_a_review_only_session_never_touches_the_walks`;
   - Task 6: `test_a_review_only_session_takes_nothing_new`.

---

## Pre-flight map (line numbers read at bb3ab54)

| File | Responsibility | Task |
|---|---|---|
| `tests/review_said.py`, `tests/golden/review_said.json`, `tests/test_review_said.py`, `tests/golden_diff.py`, `tests/test_golden_diff.py` (new) | Review aloud's sayings recorded on the base; the golden diff | 1 |
| `factotum/walk.py` | `Kind.moves`, `Kind.undecide`, `_close` (`:505-507`) raising `cursor_rev`, `after_apply` (`:808-837`) per-walk savepoints, decide's "takes no decisions" (`:703-704`) | 2 |
| | `end_session`, `of_session`, `front`, `front_seen`, `snapshot`, `mark_read` | 3 |
| `factotum/review_pass.py` | `REVIEW` gains `undecide`; `WORDS` gains `no_move`, `no_decisions` | 2 |
| `factotum/session_walks.py`, `factotum/kinds.py` (new); `review_decide.py` (`plan` `:372`, `stage` `:607`); `batches._next_top_rank` | the kinds, registration, `reviews=False`, an integer-only Top rank | 3 |
| `factotum/db.py` (`MIGRATIONS` `:255-272`, `SCHEMA`) | columns, `assistant_seen`, `assistant_read` | 4 |
| `factotum/mcp_server.py` (`ASSISTANT_TOOLS` `:1625`, `FRONT_BOUND` `:1629`, `ALOUD_DESC` `:1644`, `_aloud_listings` `:1673`) | renames | 4 |
| | `assistant_view`, `assistant_focus`, `ALOUD_RECORDS`, the wrapper | 8 |
| `prompts/aloud.md` (lines 9, 19, 27) | names | 4 |
| `prompts/assistant.md` (new; `aloud.md` removed) | the prompt | 9 |
| `tests/review_parity.py` (`:51`, `:1076-1079`, `record_golden` `:1197`), `tests/test_review_walk_parity.py` (`:155`), `tests/golden/review_walk.json` | the one re-recording | 4 |
| `factotum/aloud/session.py` (`start` `:113`, `guard` `:262`, `assistant_guard` `:453`, `_end` `:107`, `end_live` `:210`, `open_claude` `:404`) | mode, page token, guard by token, the ends of a session's walks | 4, 5 |
| `factotum/aloud/focus.py` (new) | the focus | 5, 8 |
| `factotum/tray.py` (`_after_apply` `:362-377`) | the session walks told | 5 |
| `factotum/aloud/state.py`, `factotum/aloud/confirm.py` (new); `factotum/aloud/match.py` (`match` `:297` unchanged) | `MatchState`, `match_in`, `needs_ask` | 6 |
| `factotum/aloud/assist.py`, `core.py`, `convo.py` (new); `views.py` (`say_task`, `say_page`); `spoken.py` (view words only); `review_mcp.apply` (`:1405-1469`); `chat.py` (`ORIGINS` `:54`, `threads` `:70`) | the Assist-mode turn | 7 |
| `factotum/aloud/assistant.py` (`message` `:279-310`, `head` `:318`, `_tool_result` `:971`, `_server_sentences` `:1206`, `_record` `:1254`) | the model in Assist mode | 9 |
| `factotum/api.py` (`aloud_start` `:1226`, `aloud_speak` `:1283`, `aloud_say` `:1502`, `_pressed` `:932`, write routes `:672-2139`); `config.py`; three YAMLs; `__main__.py` | routes, presses, the switch, the CLI | 10 |
| Task 11's scratchpad folder (never committed) | paid checks | 11 |
| `SPEC.md`, `docs/SETUP.md`, `CLAUDE.md`, `tools/walk_parity.py` | documents, carried items 18 and 19 | 12 |
| the lead's scratchpad `stage2a-look/` (never committed) | look and rehearsal | 13 |

---

### Task 1: Review aloud's sayings, recorded on the untouched base

**What it proves:** every word Review aloud says, and every question it asks, through the routes and a stand-in Claude session, is what `bb3ab54` says. Every later task must keep this test green with its file unedited. Task 4 may change only `TOOL`.

**Files:**
- Create: `tests/review_said.py`, `tests/golden/review_said.json`, `tests/test_review_said.py`, `tests/golden_diff.py`, `tests/test_golden_diff.py`.
- `factotum/` is not touched.

**Interfaces:**
- Consumes:
  - `api.create_app`; `tests/aloud_fakes.py` (`FakeClaude`, `FakeClips`, `ev_init`);
  - the `silent` engine's scripted ear (`b"SCRIPT:"` + JSON in the PCM);
  - `aloud.assistant.Assistant` (placed as `app.state.assistant` with `popen_=FakeClaude`);
  - `mcp_server.dispatch` and `aloud_context` (the fake's tool steps call real tools);
  - `review_parity`'s `parity_world`, `parity_cfg`, `freeze`, `norm` and `D`, imported, never edited.
- Produces:
```python
# tests/review_said.py
SAID_BASE = "bb3ab54"
TOOL = {"decide": "review_decide", "edit": "review_edit", "undo": "review_undo", "next": "review_next",
        "more": "review_more", "status": "review_status"}        # the one table Task 4 edits; every fake tool step names TOOL[...]
MESSAGE_NEW = frozenset({"mode", "focus", "list", "walk", "card"})   # keys a Review-mode message may gain (design §14.2)
REQUIRED: frozenset[str]
def said_script(tmp_path, cfg, monkeypatch, *, start: dict | None = None) -> tuple[list[dict], set[str]]   # (steps, labels)
def record_said(tmp_path, cfg, monkeypatch) -> int    # only with FACTOTUM_RECORD_SAID=1; refuses unless `git diff --quiet bb3ab54 -- factotum` and nothing untracked there; two runs must agree
def load_said() -> dict                               # {"recorded_at": "bb3ab54", "steps", "lines"}
def same_said(got: list[dict], want: list[dict]) -> list[str]   # differences by step, [] when none
# tests/golden_diff.py
def lines_of(text: str) -> list[dict]                 # a golden file's steps, SAME tables put back as review_parity.load_golden does
def diff(old: list[dict], new: list[dict]) -> list[tuple[int, str, str, object, object]]   # (n, call, json path, old, new); "<missing>" for an absent key; a step only in one: path "<step>"
def outside(diffs: list, allowed) -> list             # the diffs `allowed(n, call, path, old, new)` does not accept
```
- **The script.** It runs over `TestClient(create_app(parity_cfg(cfg)))` on `parity_world`. Its fakes are `app.state.voice`, `clips` and `ear` (the silent engine) and `app.state.assistant` with a `FakeClaude`. `start` is the body of `POST /api/aloud/start`, default `{"device": "Desk"}`.
  - The steps cover the labels in `REQUIRED`:
    `speak_item`, `speak_end`, `said`;
    `typed_keep`, `typed_next`, `typed_back`, `typed_later_day`, `typed_later_which_day`, `day_answer`;
    `typed_risky_asked`, `tapped_yes`, `tapped_no`, `lapsed_tap`;
    `apply_readback`, `apply_yes`, `undo`, `stop`;
    `voice_keep`, `voice_loose_close_asked`, `voice_faint_yes_again`, `voice_backchannel`, `voice_echo`, `not_understood`;
    `claude_edit_then_keep` (the read-back), `claude_false_claim` ("Nothing new was staged."), `claude_asks` (asking, then the question said), `claude_status`, `claude_not_front` (refused), `claude_replay` ("repeat" after a reply), `claude_released` (let go), `claude_spent` (said once), `claude_no_claude`.
  - Its utterances are only ones today's Review table takes, plus sentences no stage-2 row could take (for example "the weather is nice today", "what did her mail say about the room").
- **One recorded step:** `{"n", "call", "status", "turn": {how, what} | None, "said": [every reply or clip text, in order], "question": {ask, kind} | None, "flags": {reread, pause, stop, applied: bool}, "message": the JSON value written to the stand-in for a Claude turn, its "today" removed | None, "claude": {"sentences": [...], "question": {ask, kind} | None, "done", "passed"} | None}`, through `norm`.
- **`same_said`** compares everything exactly, except `message`. A message must hold every recorded key with the recorded value, and its extra keys must be a subset of `MESSAGE_NEW`.

- [ ] **Step 1: Write the tests** (`tests/test_review_said.py`, `tests/test_golden_diff.py`):
```python
def test_review_mode_says_what_it_said_at_bb3ab54(tmp_path, cfg, monkeypatch):
    steps, _ = said_script(tmp_path, cfg, monkeypatch)
    want = load_said()
    assert want["recorded_at"] == SAID_BASE and len(steps) == want["steps"]
    assert same_said(steps, want["lines"]) == []
def test_the_said_script_covers_every_kind_of_turn(tmp_path, cfg, monkeypatch):
    assert REQUIRED <= said_script(tmp_path, cfg, monkeypatch)[1]
def test_a_said_recording_is_made_only_on_its_base(tmp_path, cfg, monkeypatch):
    # with factotum/ changed in a temp clone (git stash is never used): record_said raises RuntimeError naming bb3ab54
def test_a_message_may_gain_only_the_stage_2_keys():
    # same_said on synthetic steps: an added "mode" passes; an added "x", a changed "item" or a removed "since" is a difference
def test_diff_names_every_path_and_outside_keeps_what_no_rule_allows():
    # synthetic old/new: a renamed call, a key added under answer.row, a changed reply text: diff lists all three with
    # their paths; outside(diffs, allow_rename_and_row) == [the reply text]
```
- [ ] **Step 2: Record** on the untouched base: `FACTOTUM_RECORD_SAID=1 /home/robert/factotum/.venv/bin/pytest tests/test_review_said.py -k says_what -q -p no:cacheprovider`. Report the number of steps and the file's size.
- [ ] **Step 3: Run** both files, then the suite. Expected: PASS, within 60 s for the file.
- [ ] **Step 4: Mutation check**, in a scratch copy:
  - change one word of `turns.SAID["moved"]`;
  - drop `assistant.SAID["nothing_staged"]` from `_server_sentences`;
  - make `review_mcp._ask` drop the item's name.
  
  Each must fail the recording test. Report which step each fails at.
- [ ] **Step 5: Commit** with a message like: "Record on bb3ab54 every sentence Review aloud says through the routes, the typed, tapped and spoken turns and a stand-in Claude session, with each question, flag and Claude message, so stage 2 can prove Review mode says exactly what it says today, and add a mechanical diff of two golden recordings for the one re-recording to come".

### Task 2: The engine changes stage 2 needs (carried items 1, 3, 4, 5, 8, 9)

**Files:**
- Modify: `factotum/walk.py`, `factotum/review_pass.py` (`REVIEW`, `WORDS` only).
- Append to: `tests/test_walk_engine.py`.

**Interfaces:**
- Consumes: stage 1's engine.
- Produces:
```python
# factotum/walk.py
WORDS_NEEDED = ("not_found", "ended", "no_item", "moved_meanwhile", "no_move", "no_decisions")
class Kind:                                   # two new fields, defaults keep REVIEW's behaviour
    moves: Callable[[dict], tuple[str, ...]] = lambda row: MOVES     # the moves the walk takes now (row: the walks row)
    undecide: str | None = None              # the option that puts its item back in front (Review: "undecide")
def move(...)      # a `to` not in kind.moves(row) raises Refused(kind.words["no_move"]) before anything is written
def decide(...)    # a kind with no `stage`: Refused(kind.words["no_decisions"]); `option == kind.undecide` replaces the literal "undecide"
def _close(...)    # also cursor_rev = cursor_rev + 1 (an ended walk is a state change)
def after_apply(...)   # SAVEPOINT per walk: one walk whose source, plan or kind raises is rolled back to its own savepoint and
                       # passed over (one stderr line: "factotum: walk <id> not told of batch <b>: <ExceptionType>"); the others go on
# factotum/review_pass.py
REVIEW = walk.Kind(..., undecide="undecide")   # moves keep the default
WORDS["no_move"] = "That move is not offered here."; WORDS["no_decisions"] = "Nothing can be decided here."
```
- Rules a body must follow:
  - `review_pass`'s answers, error texts and View are unchanged.
  - The harness files are not edited and stay green.
  - Item 5's other Review-shaped details stay: the members' `t:<int>`, the due sort, `place`, and the `ev` read are reached only by a kind with groups or `place`, which the new test pins. `from_chat` stays a pass-through that only Review's `stage` reads.

- [ ] **Step 1: Write the failing tests** (appended):
```python
def test_after_apply_tells_every_walk_even_when_one_fails(conn, cfg, test_kind):
    # a live review walk and a test_list walk whose source raises; walk.after_apply(kinds=None) after an Apply deciding keys
    # in both: the review walk has done_batch_id and ends `applied` when emptied; the failing walk is untouched; one stderr line
def test_a_move_the_kind_does_not_take_is_refused_before_any_write(conn, cfg, test_kind):
    # test_list with moves=lambda r: ("goto", "end"): move "next" → Refused(words["no_move"]); rev, cursor_rev, passes unchanged
def test_a_closed_walk_raises_its_cursor_revision(conn, cfg, test_kind):
    # begin → c; end "finished" → cursor_rev c + 1; review walk ended `applied` by after_apply → +1 too
def test_undecide_is_the_kinds_option(conn, cfg, test_kind):
    # a kind with undecide=None: option "undecide" goes to its stage like any option and moves nothing; REVIEW unchanged
def test_a_kind_without_stage_says_its_own_words(conn, cfg, test_kind):
    # decide → Refused(words["no_decisions"]) (was an engine sentence: carried item 8)
def test_a_kind_without_groups_or_place_never_reaches_reviews_shapes(conn, cfg, test_kind, monkeypatch):
    # spies on walk._member_ids, _by_due, and a place hook: begin, decide, move, after_apply on test_list call none
def test_every_write_reads_its_row_first_after_the_lock(conn, cfg):
    # trace callback: for move, decide, regroup, persist, end the first statement after BEGIN IMMEDIATE that names `walks` is
    # the row read by id (carried item 9: LoseRace bumps rev after it)
```
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the file, `tests/test_review_walk_parity.py` (also once by hand with `FACTOTUM_PARITY_SEEDS=200`; report the time), every file matching `review|pass|tray|aloud|walk`, `tests/test_review_said.py`, then the suite. Expected: PASS, with no existing test edited.
- [ ] **Step 5: Commit** with a message like: "Give the walk engine what stage 2 needs: a savepoint per walk when an Apply is told, so one session walk that fails never undoes Review's, the moves each kind takes, the option that puts an item back as the kind's, its own words for a refused move or decision, and an ended walk that raises its cursor revision, with Review's answers and the parity harness unchanged".

### Task 3: The kinds `list` and `one`, `reviews=False`, registration and the session readers (carried items 2 (readers), 6, 7, 14 (part))

**Files:**
- Create: `factotum/session_walks.py`, `factotum/kinds.py`, `tests/test_session_walks.py`.
- Modify:
  - `factotum/walk.py`: new readers and `end_session`;
  - `factotum/review_decide.py`;
  - `factotum/batches.py` (`_next_top_rank`);
  - `factotum/api.py`, `mcp_server.py`, `aloud/session.py`, `aloud/turns.py`, `aloud/assistant.py`, `__main__.py`: one `from . import kinds` line each (`from .. import kinds` in `aloud/`).

**Interfaces:**
- Consumes: Task 2's `Kind`; `views.still`; `tray.read`; `review_decide.plan` and `load_item`.
- Produces:
```python
# factotum/walk.py
def end_session(conn, session_id: int, why: str = "session_ended") -> int   # every live walk of that session ends `why`; the count. No commit.
def of_session(conn, session_id: int) -> list[dict]                        # oldest first
def front(conn, walk_id: int) -> str                                       # the stored cursor in session.front_of's format
def front_seen(conn, cfg, today, walk_id: int) -> str                      # the cursor as the plan draws it, same format
def snapshot(conn, cfg, today, walk_id: int) -> dict   # {id, kind, rev, cursor_rev, state, cursor_key, stepping, view, counts,
                                                       #  items: [{key, n, task_id, state, changed, read}]}; n the stored place, never
                                                       #  renumbered; works on an ended walk; reads only
def mark_read(conn, walk_id: int, keys) -> None        # read_at where empty; keys it does not hold passed over. No commit.
# factotum/session_walks.py
KINDS = ("list", "one")
OFFERS = ("done", "drop", "later", "reopen", "pin", "unpin", "longterm", "not_longterm", "undecide")
WORDS: dict[str, str]                                  # every key of walk.WORDS_NEEDED, in plain words
LIST: walk.Kind  # not shared, not day-bound, no arrivals, ends ("replaced", "finished", "session_ended"), drivers ("aloud", "page");
                 # source: the stored keys' tasks in one read, open or not; state: decided (the tray decides it, or this walk's
                 # done_batch_id is a batch not undone), closed (the task is not open and this walk did not close it), passed, waiting;
                 # moves: lambda row: ("goto", "end") (stepping, stage 3, adds next / back / first / continue); stage: review_decide
                 # with reviews=False; moves_on never; ends_after_apply never; steps False; undecide "undecide"
ONE: walk.Kind   # as LIST; moves: lambda row: ("end",)
def stage(conn, cfg, today, P, key, option, args, *, from_chat=None, origin, device=None) -> tuple[dict, str]
# factotum/kinds.py: importing it registers review, list and one
def loaded() -> tuple[str, ...]
# factotum/review_decide.py
def plan(conn, cfg, item, option, args, tray, today, *, reviews: bool = True) -> Plan
    # reviews=False: a Later sets only snoozed_until (no last_reviewed_at), no evidence is judged, keep is Refused
def stage(conn, cfg, key, option, args, today, *, origin, device=None, from_chat=None, reviews: bool = True) -> dict
```
- `batches._next_top_rank` reads only integer ranks (`MAX(CASE WHEN typeof(top_rank) = 'integer' THEN top_rank END)`). A Pin staged by voice can then never fail on a hand-edited text rank. Review's raw readers stay as they are (Planner's call 19).

- [ ] **Step 1: Write the failing tests** (`tests/test_session_walks.py`):
```python
def test_kinds_registers_all_three_in_a_fresh_interpreter():
    # subprocess: `import factotum.kinds, factotum.walk as w; print(sorted(w.KINDS))` → ['list', 'one', 'review'];
    # and for each of api, mcp_server, aloud.session, aloud.turns, aloud.assistant, __main__ imported alone: all three
def test_a_list_keeps_its_order_and_a_closed_task_its_place_and_number(conn, cfg):
    # begin list over t:3, t:1, t:2 for session 7; t:1 done by a batch: snapshot n == 1, 2, 3; states waiting, closed, waiting
def test_one_tray_for_every_walk(conn, cfg):
    # a Keep staged on Review's t:2 reads `decided` in a list holding t:2, and a Done staged in the list reads decided on Review (item 7)
def test_a_list_and_a_one_take_only_their_moves(conn, cfg):
    # list: next → Refused(WORDS["no_move"]); goto t:2 moves; one: goto → Refused; end ends `finished`
def test_a_later_in_a_list_stamps_no_review_and_keep_is_refused(conn, cfg):
    # stage later friday on a list item: the tray row sets snoozed_until only; a task's pending evidence is not judged; keep → Refused
def test_end_session_ends_only_that_sessions_walks(conn, cfg):
    # session 7 list + one, session 8 list, review live: end_session(7) == 2; the others live; why session_ended
def test_snapshot_marks_read_and_changed(conn, cfg):
    # mark_read t:1; t:2 renamed by a batch after the walk began: items read/changed as such; an ended walk's snapshot too
def test_front_and_front_seen_agree_on_a_session_walk(conn, cfg)
def test_the_readers_run_on_a_query_only_connection(conn, cfg, tmp_path)
def test_a_text_top_rank_never_fails_a_pin(conn, cfg):
    # task A top_rank "x" (by SQL), pin_top on task B applies with rank max(int ranks) + 1
```
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the file, `tests/test_walk_engine.py tests/test_review_walk_parity.py tests/test_review_decide.py tests/test_review_said.py tests/test_stage4_store.py`, then the suite.
- [ ] **Step 5: Commit** with a message like: "Add the walk kinds list and one owned by a session, whose order and numbers never move, whose closed tasks keep their place, which read the one tray like Review and take only the moves stage 2 offers, with a Later that stamps no review and no Keep, register every kind through factotum/kinds.py, add the session readers end_session, of_session, front, front_seen, snapshot and mark_read, and read only integer Top ranks when a Pin takes the next one".

### Task 4: The one re-recording: the session's columns, the aloud mode's tool names and the golden file (carried items 10, 11)

**Why one task:** the golden file records the `aloud_sessions` row a start returns and the aloud mode's tool calls. Both change here, so both change in one commit, with the recording made on exactly that code.

**Files:**
- Modify:
  - `factotum/db.py`, `factotum/aloud/session.py` (`start`, `CLAUDE_COLS`);
  - `factotum/mcp_server.py`, `factotum/aloud/assistant.py` (the names in `_tool_result`);
  - `prompts/aloud.md` (names only);
  - `tests/review_parity.py` (`GOLDEN_TREE`, `record_golden`, script lines `:1077`, `:1079`), `tests/test_review_walk_parity.py` (`:155` only), `tests/golden/review_walk.json`;
  - `tests/review_said.py` (`TOOL` only);
  - the renames in `tests/test_mcp_aloud.py`, `tests/test_aloud_assistant.py`, `tests/test_review_edit.py` and any other file whose occurrence names an aloud-mode tool. Each occurrence is listed in the report.
- Create: `tests/test_assist_schema.py`, `tests/test_golden_rerecording.py`.

**Interfaces:**
- Produces:
```python
# factotum/db.py MIGRATIONS (columns; every init_db adds what is missing; no VERSIONED step, user_version stays 3)
"aloud_sessions": {..., "mode": "TEXT NOT NULL DEFAULT 'review'",   # review | assist (the current walk's kind, kept here: Planner's call 3)
    "assist_ok": "INTEGER NOT NULL DEFAULT 0",   # 1 when the start named a mode (a stage-2 page, the CLI); 0: Review-only for life
    "walk_id": "INTEGER", "list_walk_id": "INTEGER", "list_prev_walk_id": "INTEGER", "pending_walk_id": "INTEGER",
    "focus_heard": "TEXT", "focus_how": "TEXT", "misses": "INTEGER NOT NULL DEFAULT 0", "thread_id": "INTEGER",
    "last_act_json": "TEXT", "card_said_json": "TEXT",    # card_said_json stays NULL until stage 3
    "page_token_hash": "TEXT", "walks_open": "INTEGER NOT NULL DEFAULT 0",
    "claude_focus": "TEXT",       # the open Claude turn's focus token (Assist mode); claude_front keeps the key
    "claude_viewed": "INTEGER"},  # the Claude turn seq that called assistant_view
"chat_messages": {..., "about": "TEXT"}
# factotum/db.py SCHEMA
CREATE TABLE IF NOT EXISTS assistant_seen (session_id INTEGER NOT NULL, task_id INTEGER NOT NULL, how TEXT NOT NULL, at TEXT NOT NULL,
  PRIMARY KEY (session_id, task_id));
CREATE TABLE IF NOT EXISTS assistant_read (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id INTEGER NOT NULL, seq INTEGER,
  kind TEXT NOT NULL, label TEXT NOT NULL, ref TEXT, at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_assistant_read_session ON assistant_read(session_id);
# factotum/aloud/session.py
MODES = ("review", "assist")
CLAUDE_COLS  # gains "claude_focus = NULL, claude_viewed = NULL"
def start(conn, device, *, mode: str | None = None, page_token_hash: str | None = None) -> tuple[dict, dict | None]
    # mode None: today's start exactly (mode 'review', assist_ok 0); "review" / "assist": assist_ok 1. ValueError for another mode.
# factotum/mcp_server.py: the aloud mode's names (the connector and skill keep review_*; review_edit was never theirs)
ALOUD_NAMES = {"focus_more": "review_more", "assistant_status": "review_status", "walk_move": "review_next",
               "focus_decide": "review_decide", "focus_undo": "review_undo"}   # aloud name → the shared tool whose fn and schema it takes
ASSISTANT_TOOLS = (<the 22 read tools as today>, "focus_more", "assistant_status", "walk_move", "focus_decide", "focus_undo", "focus_edit")
FRONT_BOUND = ("focus_decide", "focus_edit", "focus_undo")
# `review_edit` is registered as `focus_edit` (assistant_only); ALOUD_DESC, FRONT_SAID, ASSISTANT_SAID["no_extras"] and ORDER_LINE
# name the new names; every function, schema and answer is today's
# tests/review_parity.py
GOLDEN_TREE = "<the tree id of factotum/ the golden file was recorded on>"   # BASE stays "00c6c5a": the frozen pass's commit
```
- **Rules a body must follow:**
  - `turns.take`, `review_mcp`'s functions and every Review answer are unchanged.
  - A Review-only start writes only today's columns plus their defaults.
  - Tool names change in the aloud mode only. `tools/list` for a connector or skill context is byte-equal to `bb3ab54`'s.

- [ ] **Step 1: Write the failing tests** (`tests/test_assist_schema.py`):
```python
def test_a_fresh_database_has_the_columns_and_tables(conn)
def test_a_database_made_by_bb3ab54_gains_the_columns_and_keeps_its_rows(tmp_path):
    # `git archive bb3ab54` into tmp, subprocess with PYTHONPATH there: init_db, a session started, a pass begun, a tray row;
    # then today's init_db: every row equal on the old columns, the new ones at their defaults, user_version 3, no file in backups/
def test_bb3ab54s_code_runs_on_the_new_schema(tmp_path):
    # the migrated file, the old code in a subprocess: session.start, review_pass.begin_or_resume, a typed "keep" turn, tray.apply
    # all answer; this is the rollback (skip without git)
def test_the_read_only_commands_say_a_bb3ab54_file_is_older(tmp_path):
    # aloud-report and view on the unmigrated file: "older than this code", nothing written (user_version, table_info unchanged)
def test_a_start_that_names_no_mode_is_todays(conn):
    # session.start(conn, "Desk"): mode 'review', assist_ok 0, walks_open 0, every pointer NULL
def test_the_aloud_mode_names_and_the_connector_keeps_its_own(a, tmp_path):
    # aloud tools/list names == ASSISTANT_TOOLS (28); the connector and the skill list review_decide … review_status, never focus_*
```
- `tests/test_mcp_aloud.py::test_the_allowlist` is rewritten to the 28 names above. Every other aloud-mode name in the listed test files is renamed, and nothing else in them changes.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** the columns, the tables, `start`, the names, `prompts/aloud.md`'s four names (`:9`, `:19`, `:27`) and `TOOL` in `tests/review_said.py`. Run `tests/test_review_said.py`: it must PASS with `TOOL` its only edit. Every sentence is unchanged.
- [ ] **Step 4: Re-record the golden file, exactly so:**
  1. In `tests/review_parity.py`, add `GOLDEN_TREE`.
     - Make `record_golden` refuse unless `git diff --quiet HEAD -- factotum` holds and nothing is untracked there.
     - It writes `{"recorded_at": <git rev-parse HEAD:factotum>, "steps": n}`.
     - In the script, `r.tool("assistant", "review_decide", …)` becomes `"focus_decide"` on both lines.
     - In `tests/test_review_walk_parity.py:155`, the assert reads `golden["recorded_at"] == R.GOLDEN_TREE`.
     - Nothing else in the four harness files changes.
  2. `git commit` everything as a work-in-progress commit. Its golden tests fail; it is never reviewed or pushed alone.
  3. Run `FACTOTUM_RECORD_GOLDEN=1 /home/robert/factotum/.venv/bin/pytest tests/test_review_walk_parity.py -k answers_as_recorded -q -p no:cacheprovider`. Set `GOLDEN_TREE` to the tree it printed. Check that `git rev-parse HEAD:factotum` equals it.
  4. Write `tests/test_golden_rerecording.py`:
```python
def test_the_rerecorded_golden_differs_from_bb3ab54s_only_by_the_renames_and_the_new_columns():
    # old = golden_diff.lines_of(git show bb3ab54:tests/golden/review_walk.json); new = the file; outside(diff(old, new), allowed) == []
    # where allowed takes exactly: path ".call" with old "assistant review_decide" and new "assistant focus_decide"; and, at the
    # step whose call is "aloud start", a path ".answer.row.<c>" with old "<missing>" for c in the new aloud_sessions columns and
    # new that column's default (mode "review", the integers 0, else None). And len(diff) == 2 + len(new columns)
```
  5. `git commit --amend` with the final message. Run the parity file, including `test_the_golden_script_on_the_frozen_pass…` (the frozen pass under `as_old` answers as the new recording), and the whole suite.
- [ ] **Step 5: The artefact.** `golden_diff.diff`'s full output on the two recordings goes in the report, one line per difference. The reviewer reruns it.
- [ ] **Commit** (the amended one) with a message like: "Add the session's stage-2 columns and the tables assistant_seen and assistant_read as additions the old code runs beside, give the aloud mode's six Review tools their stage-2 names while the connector and the skill keep review_*, and re-record the golden file once on this commit's code, its only differences from bb3ab54's being the two renamed calls and the start row's new columns at their defaults, with every sentence Review aloud says unchanged".

### Task 5: The session, the focus, the guard, and the end of a session's walks (carried items 2, 4, 7; W1, W2, W11)

**Files:**
- Create: `factotum/aloud/focus.py`, `tests/test_assist_focus.py`.
- Modify: `factotum/aloud/session.py` (`guard`, `assistant_guard`, `open_claude`, `_end` and its callers, `end_live`), `factotum/tray.py` (`_after_apply`).

**Interfaces:**
- Consumes: Tasks 2 to 4.
- Produces:
```python
# factotum/aloud/focus.py — Assist mode's focus. Reads take a connection; writes run inside a write the caller began.
HOWS = ("view", "opened", "tap", "named", "model", "added", "choice")
def token(walk_row: dict) -> str                                  # f"{id}.{cursor_rev}"
def current(conn, cfg, today, session_id) -> dict | None          # {walk_id, kind, key, task_id, token, how, heard: bool, n, pending}; None in
                                                                  # Review mode, with nothing in focus, or when the walk ended. Reads only.
def task_id(conn, cfg, today, session_id) -> int | None
def read_out(conn, cfg, today, session_id, task_id) -> bool       # the focus is that task and focus_heard is its token
def open_one(w, cfg, today, session_id, task_id, *, how, by) -> dict    # ONE begun (the session's live ONE ends `replaced`), walk_id, focus_how,
                                                                       # mode 'assist', walks_open 1; refuses a Review-only session (ValueError)
def begin_list(w, cfg, today, session_id, result: dict, *, by) -> dict | None   # None and nothing written for an empty view; else LIST over
                                                                       # result["keys"] (view_json: what say_page needs), walk_id and pending_walk_id,
                                                                       # the ONE ended `replaced`, focus_how 'view', mode 'assist', walks_open 1
def goto(w, cfg, today, session_id, n: int, *, by) -> dict        # the n-th of the working list's stored order, or, while one is pending, of the
                                                                  # list before (its task then a ONE, how 'view'): {status: ok | closed | merged | none, key, name, into}
def heard(w, session_id, token: str, *, keys=()) -> bool          # focus_heard = token when it is the current token; a pending list whose first
                                                                  # page held `keys` becomes the working list (list_prev ← the old one); mark_read(keys)
def to_review(w, session_id) -> None                              # mode 'review', the ONE ended `replaced`, walk_id NULL, the working list kept
def end_walks(w, session_id, why: str = "session_ended") -> int   # walk.end_session when walks_open; walks_open 0
# factotum/aloud/session.py
def guard(w, session_id, seq, presses, front, *, seen_front=None, token=None, need_heard=False) -> None
    # token None: today's guard, word for word. token given (Assist mode): ended, newer, pressed as today; `moved` when the
    # session's current walk is not live, its token is not `token`, or (front given) walk.front_seen is not `front`;
    # `unheard` when need_heard and focus_heard != token. Raises Dropped(why). Reads only.
def assistant_guard(w, session_id, *, front_bound, seen_front=None, nonce=None, need_heard=False) -> None   # passes the row's claude_focus as token
def open_claude(w, session_id, seq, presses, front, *, focus: str | None = None) -> None   # also claude_focus = focus
```
- **The ends of a session's walks.**
  - `_end` is used by `start` (`taken_over`, `idle`), `stop` and `end_live`. It calls `focus.end_walks` when the row's `walks_open` is 1.
  - `end_live` also ends the walks of every ended session that still has `walks_open = 1`: the start-up orphans.
  - A row with `walks_open = 0` calls no `walk` function.
- **`tray._after_apply`.**
  - After Review's block, which is unchanged, it reads `SELECT 1 FROM aloud_sessions WHERE walks_open = 1 LIMIT 1`.
  - Only when that finds a row, it calls `walk.after_apply(conn, decided, batch_id, cfg=cfg, today=today, kinds=session_walks.KINDS)` in a savepoint of its own.
  - It never fails the Apply.

- [ ] **Step 1: Write the failing tests** (`tests/test_assist_focus.py`):
```python
def test_the_focus_token_is_the_walk_and_its_cursor_revision(...)
def test_a_spoken_change_waits_until_the_focus_was_heard(...)
    # Assist session, ONE on t:5, focus_heard NULL: guard(..., token=t, need_heard=True) → Dropped("unheard"); heard(w, sid, t) → passes
def test_a_tap_elsewhere_moves_the_focus_and_drops_a_turn_in_flight(...)
    # a turn opened with token T on t:5; open_one(t:9) by another device + session.pressed: the turn's guard → pressed; without the
    # press → moved; nothing staged
def test_an_ended_walk_never_passes_the_guard_even_with_its_revision(...)   # carried 4: the walk ended by end_session, token unchanged → moved
def test_the_model_cannot_change_what_it_brought_into_focus_this_turn(...)  # W11: open_claude(focus=T); open_one(t:9, how model);
                                                                            # assistant_guard(front_bound, need_heard) → moved
def test_review_mode_guard_is_todays(...)          # token None: tests/test_aloud_session.py's cases give the same answers; no walk function called
def test_a_new_list_is_pending_until_heard_and_places_resolve_against_the_list_before(...)
    # list A read and heard (working); begin_list B (pending): goto 2 → A's second task as a ONE; heard(B's token, keys) → goto 2 is B's
def test_every_end_of_a_session_ends_its_walks(...)
    # stop, a start taking over, a start after idle, create_app (restart), an ended session left with walks_open 1: walks end `session_ended`
def test_a_review_only_session_never_touches_the_walks(cfg, tmp_path, monkeypatch):
    # every public walk function and session_walks function replaced by a tripwire: start (no mode), typed turns, stop, end_live and
    # tray.apply → nothing tripped (the harness's old world needs this)
def test_a_list_item_set_for_later_stays_decided_after_an_apply(...)   # design §9.3
def test_an_apply_tells_reviews_walk_even_when_a_session_walk_fails(...)   # carried 1 end to end through tray.apply
def test_back_to_review_keeps_the_working_list_and_ends_the_walk_of_one(...)
def test_focus_reads_never_write(...)              # current, task_id, read_out on query_only
```
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the file, `tests/test_aloud_session.py tests/test_aloud_turns.py tests/test_mcp_aloud.py tests/test_review_walk_parity.py tests/test_review_said.py tests/test_tray.py tests/test_tray_api.py`, then the suite.
- [ ] **Step 5: Commit** with a message like: "Add Assist mode's focus as the cursor of the session's current walk named by its walk and cursor revision, a guard that drops a spoken or model change whose focus moved, ended or was not yet heard while Review mode keeps today's guard word for word, a new list pending until its first page is heard so a place he heard keeps its meaning, the session's walks ended at every end and at start-up, and an Apply that tells a session's walks without ever touching them for a Review-only session".

### Task 6: The fast path: `MatchState`, `match_in`, the confirmation table, the 62 utterances

**Files:**
- Create: `factotum/aloud/state.py`, `factotum/aloud/confirm.py`, `tests/test_assist_match.py`, `tests/test_catalogue.py`.
- Modify: `factotum/aloud/match.py`. New names only: `match` and its tables are unchanged.

**Interfaces:**
- Produces:
```python
# factotum/aloud/state.py
@dataclass(frozen=True)
class MatchState:
    mode: str                  # review | assist
    assist_ok: bool
    question: str | None       # decide | apply | heard | day | choice
    review: dict | None        # {state, options} as turns.take builds them, in Review mode
    focus: dict | None         # {kind: "task", open: bool, heard: bool}
    list: dict | None          # {n, read, page_left: bool, view, takes_window: bool}
    stepping: bool             # always False in stage 2
    card: dict | None          # always None in stage 2
    projects: dict[str, str]   # normalised exact names and heard_as aliases → the configured name
def state_of(conn, cfg, today, session_id, *, front=None) -> MatchState   # reads only
# factotum/aloud/match.py
@dataclass(frozen=True)
class Ask:                     # a stage-2 row's match (Review's rows keep answering `Match`)
    kind: str                  # answer | session | mode | ref | change | view
    what: str                  # e.g. "yes", "choice", "where", "staged", "review", "nth", "more", "again", "what_about", "done", "later", "view"
    nth: int | None = None; day: str | None = None; at: str | None = None; window: str | None = None
    minutes: int | None = None; project: str | None = None; view: str | None = None; shape: str | None = None
    rest: str | None = None; words: str = ""; loose: bool = False
ASSIST_LEAD = ("actually",)    # taken off by match_in only; match.LEAD is unchanged
SESSION_ASKS, MODE_ASKS, REFERENCES, CHANGES, VIEW_ASKS: dict    # whole utterances, closed slots (design §5.5 and Planner's call 12)
def match_in(text: str, st: MatchState, *, today: date, now: datetime) -> Match | Ask | None
    # Review mode: match(...) first, exactly as turns.take calls it; then, only when st.assist_ok, the stage-2 rows. Assist mode:
    # the open question, session asks, mode, references, changes, views; a row of a later stage is never taken
# factotum/aloud/confirm.py
def needs_ask(change: str, focus_how: str | None, heard: bool, loose_or_quiet: bool, *, compound: bool = False) -> str | None
    # "unheard" (not heard: read the line, ask); "close" (done, drop, dismiss, merge: when loose or quiet, always for named, model,
    # choice, and always for a compound); None: stage at once
```
- **The stage-2 rows, in full.**
  - These are design §5.5's rows marked stage 2.
  - Added from the catalogue's own wording: "what's on for `<window>`", "what's next" (a reference when a working list exists), "no the other one" (to a choice), "what's its number", "pin that", "pin that to the top", "put that under `<project>`", "what have I staged", "how many open tasks do I have".
  - Slots: `<nth>` is first to tenth and last; `<day>` is what `dates.resolve_spoken` reads; `<window>` is what `dates.resolve_window` reads; `<minutes>` is 1 to 480 (half an hour too); `<time>` is what `match.clock` reads; `<project>` is an exact configured name or `heard_as`.
  - Shapes follow design §5.8: "anything overdue", "what's overdue", "`<project>` tasks" and "go through the `<project>` ones" are lists; the rest take the view's own shape.

- [ ] **Step 1: Write the failing tests:**
```python
def test_review_mode_takes_todays_table_first(...)
    # parametrized over every word set of COMMANDS, SYNONYMS, PHRASES, CONTINUE and Later forms, for state item / checkpoint / question:
    # match_in(text, review state) == match(text, ...) exactly
def test_a_review_only_session_takes_nothing_new(...)   # assist_ok False: "what's overdue", "where were we", "the second one" → None
def test_every_entry_is_a_whole_utterance(...)          # "tell me what's overdue for the lab" → None; "what's overdue please" → view
def test_slots_are_closed(...)                          # "I've got 481 minutes", "the eleventh one", "for the moon lab" (not configured) → None
def test_actually_is_taken_off_for_the_assistant_only(...)
def test_rows_of_later_stages_are_not_understood(...)   # "step through them", "go through them", "add a task to call", "send it", and
                                                        # "skip" / "keep" / "next" outside Review → None
def test_the_order_first_that_takes_the_whole_utterance_wins(...)   # a pending choice question takes "the second" before the reference row
def test_needs_ask_is_the_table_of_6_3(...)             # parametrized over change × focus_how × heard × loose
def test_state_of_reads_only(...)
def test_the_words_pass_the_forbidden_words_check(...)  # every fixed word table here
# tests/test_catalogue.py, from 01-asks-and-conversation.md appendix A (copied into the test as data, numbers kept)
FAST = {2, 6, 7, 8, 10, 12, 13, 17, 18, 20, 23, 24, 26, 27, 28, 30, 32, 33, 34, 35, 37, 39, 44, 45, 46, 47, 48, 49, 50}
IN_STATE = {9: "a list whose view takes a window", 11: "a working list", 16: "a choice question", 29: "a focus and a Later"}
LATER_STAGE = {"40 skip": 3, "40 keep": 3, 41: 3, 42: 3, 56: 5}     # "40 later friday" is FAST; "60" is noise, never a sentence
def test_the_62_utterances_take_the_path_of_their_stage(...)
    # each in an Assist state with a working list of three, a heard focus, and the state of IN_STATE where named: FAST and IN_STATE
    # match; LATER_STAGE and every other number return None (the model path when it qualifies as a sentence, else the ladder);
    # 60's three words are noise by voice (match.BACKCHANNEL, SOFT)
```
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the two files, `tests/test_aloud_match.py` (unedited), `tests/test_review_said.py`, then the suite.
- [ ] **Step 5: Commit** with a message like: "Add the assistant's fast path, match_in over a state read from the session, which keeps Review's table first and unchanged and takes the stage-2 rows of whole utterances with closed slots only in a session that may leave Review, the confirmation table of what is asked first, and the 62 catalogued utterances pinned to the path of the stage that carries them".

### Task 7: The Assist-mode turn: `core.turn`, lists, references, changes, Apply, words and the session thread (W3, W8; carried item 17 in part)

**Files:**
- Create: `factotum/aloud/assist.py`, `factotum/aloud/core.py`, `factotum/aloud/convo.py`, `tests/test_assist_turn.py`, `tests/test_assist_words.py`.
- Modify: `factotum/views.py` (`say_task`, `say_page`), `factotum/spoken.py` (`_pauses`, `_join` and counts, in view words only), `factotum/review_mcp.py` (`apply` reads `ctx.apply_as`), `factotum/chat.py`, `factotum/api.py` (`/api/chat/turn` refuses an `assistant` thread).

**Interfaces:**
- Consumes: Tasks 3, 5, 6; `views.resolve` and `run`; `spoken.task_line` and `view_words`; `review_decide`; `tray`; `review_mcp._confirm_ask` and `_confirm_take`; `turns.take`, called unchanged in Review mode.
- Produces:
```python
# factotum/views.py
def say_task(conn, cfg, task_id: int, *, today=None) -> dict                       # {say, from_others}: spoken.task_line, as applied
def say_page(conn, cfg, snapshot: dict, *, start=0, n=3, today=None) -> dict        # {say, keys_said, next_start, from_others}: view_words
    # over the walk's stored view (view_json) and its rows read now; a closed or merged place said as assist.SAID["closed_since"] / ["merged_into"]
# factotum/aloud/assist.py
SAID: dict[str, str]   # design §5.9's session sentences (Which one, Left as it is, The {nth} one … closed since / merged into) and the
                       # builder-worded ones (§10): no_focus, missed_a, missed_b, can_say, cannot_yet, where_were_we, review_back, apply words
EXAMPLES: dict[str, tuple[str, ...]]          # what can be said, by state, for the ladder's second step
def context(db, cfg, *, session_id, guard, today=None) -> mcp_server.Context   # source "said", driver "aloud", apply_as set (below)
def take(db, cfg, today, *, session_id, seq, presses, token, by, heard=None, text=None, answer=None, question_seq=None, showing=None,
         after_ms=None, tail=None, t0=None, sentences=False) -> dict
    # turns.take's answer keys plus walk (the current walk's snapshot summary), focus (focus.current), list; every write guarded
    # (session.guard with token, need_heard for a change)
# factotum/aloud/core.py
@dataclass
class TurnOut:
    turn: dict; reply: list[str]; question: dict | None; focus: dict | None; list: dict | None; strip: list | None
    claude: dict | None; reread: bool; pause: bool; stop: bool; applied: dict | None; tray: dict | None; pass_: dict | None
def turn(db, cfg, today, *, session_id, seq, presses, front, by, heard=None, text=None, answer=None, question_seq=None, showing=None,
         after_ms=None, tail=None, t0=None, wake=None, sentences=False, assistant=None) -> TurnOut
    # Review mode: turns.take exactly as the say route calls it today, then (sentences, `sentence`) the route's hand-off and begin;
    # Assist mode: assist.take, the same hand-off with the focus token. Every turn is recorded in the session thread (convo.record).
# factotum/aloud/convo.py
def thread_of(w, session_id) -> int           # the session's chat_threads row, origin "assistant", made at its first turn
def record(w, session_id, seq, *, heard, said, by, about, via) -> None      # two chat_messages; via voice | typed | tap | aloud (a Claude turn)
def strip(conn, session_id, n: int = 4) -> list[dict]   # [{seq, by, heard, said, how, about, chips: [{id, name}], staged}], newest last
# factotum/review_mcp.py
# apply(ctx, args): with ctx.apply_as == {"finish": False, "cause": {"kind": "assistant", "session": sid}} the yes applies with that
# finish and cause (applied_by ctx.source "said" added as today); apply_as None: today's, word for word
# factotum/chat.py
ORIGINS += ("assistant",)
def threads(conn, limit=30, *, sessions: bool = False) -> list[dict]   # origin "assistant" left out unless sessions=True (plan 2B shows them)
```
- **Rules a body must follow:**
  - A view that finds nothing makes no walk and leaves the list and the focus alone. Only its "Nothing …" sentence and its left-out clauses are said.
  - A change on a heard focus is staged through `walk.decide` on the session walk and read back with the task's name from the database.
  - A change on a focus that was not heard is not staged: the line is said and the change asked, bound to the token.
  - A close is asked by `confirm.needs_ask`. A compound "drop the second one" moves the focus, reads the line and asks.
  - Outside Review, "keep it" takes back a staged close on the focus, or else says "Left as it is.".
  - "Undo" takes back only the rows this session's newest write put that still carry that write's revision (`last_act_json`).
  - "Back to review" calls `focus.to_review`, and the item in front is read again, as Review's speak does.
  - In Assist mode, with sentences off, a sentence the fast path does not take gets `turns.SAID["not_understood_plain"]` once, then the ladder.
  - The ladder: a miss is +1 and any match clears it. One miss says `missed_a` and `missed_b` alternately; two say `can_say` from `EXAMPLES`; three or more say nothing.
  - A typed turn counts the focus on the screen as heard (`focus.heard`) before its change.
- **Carried item 17, the view-words faults taken here** (view words only; Review's card, `short` and `flat` untouched):
  - names that hold a comma are joined by full stops;
  - a colon in a name that is not a time's is said as a comma ("Review:2" → "Review, 2");
  - a spaced dash between two times is "to";
  - a count is said in words ("Nine hundred ninety-nine more…", not "999").

- [ ] **Step 1: Write the failing tests** (`tests/test_assist_turn.py`, `tests/test_assist_words.py`):
```python
def test_read_me_the_top_overdue_item_is_a_pick(...)        # ask 2 typed: the pick's words from views.run + spoken; a list walk, cursor 1
def test_whats_overdue_is_a_list_of_three_names(...)
def test_an_empty_view_makes_no_walk(...)                    # list and focus unchanged; "Nothing firm is overdue." said
def test_the_second_one_is_the_task_read_second_even_after_the_first_closed(...)   # W8; "the first one" → "The first one, X, was closed since."
def test_a_merged_place_says_whom_it_was_merged_into_and_does_not_move_there(...)
def test_a_change_on_a_heard_focus_is_staged_and_read_back(...)
def test_a_spoken_change_on_an_unheard_focus_reads_the_line_and_asks(...)          # W2 at the turn; nothing in the tray
def test_a_close_on_a_named_focus_or_a_compound_always_asks(...)
def test_keep_it_outside_review_takes_back_a_staged_close_or_leaves_it(...)
def test_undo_takes_back_only_this_sessions_newest_write(...)
def test_back_to_review_reads_the_item_in_front_again(...)
def test_a_spoken_apply_in_assist_mode_is_the_owners_and_reviews_nothing(...)
    # "apply" read back, plain yes: one batch, source review, cause {kind: assistant, session: sid, applied_by: said, staged_by}; the
    # day not marked reviewed; direct_used and known_recipients answer as for the same tray applied by a spoken yes in Review mode; a
    # tray written after the read-back refuses ("tray_changed") and nothing applies; a faint spoken yes asks again
def test_with_sentences_off_a_sentence_is_said_why_once_then_the_ladder(...)
def test_a_session_through_core_turn_alone(...)     # typed words only, no page, no route: asks 2 and 6, "the second one", "done", "yes",
                                                     # "apply", "yes", "undo", "back to review", "keep"; each TurnOut as expected; Review's
                                                     # turn answered by turns.take (spy), Assist's by assist.take
def test_every_turn_is_in_the_sessions_thread_and_chat_hides_it(...)   # two messages per turn with `about`; chat.threads() leaves it out;
                                                                        # POST /api/chat/turn on it → 409
def test_say_task_and_say_page_read_the_walk_as_said(...)
def test_the_view_words_faults_of_stage_0_are_fixed(...)   # the four of carried item 17 above
def test_assist_words_pass_the_forbidden_words_check_and_speakable(...)
```
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the files, `tests/test_spoken_views.py tests/test_views.py tests/test_aloud_turns.py tests/test_aloud_hand.py tests/test_aloud_origins.py tests/test_review_said.py tests/test_review_walk_parity.py`, then the suite.
- [ ] **Step 5: Commit** with a message like: "Add Assist mode's turn on the fast path behind one core.turn that leaves Review mode to turns.take unchanged: views said as the server's lists and picks with an empty view making no walk, places resolved by the stored order so a closed or merged task is named as such, changes staged only on a heard focus with closes asked first, keep, undo and back to review, a spoken Apply that is the owner's and reviews nothing, the recovery ladder, every turn in one session thread kept off Chat for now, and four of stage 0's view-word faults fixed".

### Task 8: The model's tools in Assist mode and the wrapper that records what each returned (W4, W10, W11; B1)

**Files:**
- Modify:
  - `factotum/mcp_server.py`;
  - `factotum/review_mcp.py`: `edit` reads `ctx.focus` in Assist mode; `more` and `status` take the focus task;
  - `factotum/aloud/focus.py`: `seen`, `read`;
  - `factotum/aloud/session.py`: `read_record`.
- Create: `tests/test_mcp_assist.py`.
- Modify tests: `tests/test_mcp_aloud.py`. `test_the_allowlist` and `test_serve_stdio_in_the_aloud_mode`'s count grow to 30, and `test_review_mode_heard_is_todays_rule` and `test_every_aloud_tool_records_what_it_returned` are added (design names).

**Interfaces:**
- Produces:
```python
# factotum/mcp_server.py
ASSISTANT_TOOLS = (<the 28 of Task 4>, "assistant_view", "assistant_focus")      # 30
@dataclass(frozen=True)
class Record:
    ids: Callable[[object], list[int]]          # the task ids in the tool's result
    others: bool | Callable[[object], bool]     # the result is text others wrote
    kind: str                                   # assistant_read.kind: mail, slack, discord, recording, calendar, task, view
ALOUD_RECORDS: dict[str, Record]                # one entry per tool in ASSISTANT_TOOLS
def assistant_view(ctx, args) -> dict   # {view, words, step?}: view in views.NAMES but review and quick; words only project, window,
                                        # minutes, person, q (strings ≤ 80 or minutes 1..480); a value naming an id (t:N, Task-N) or any
                                        # other key: refused, nothing changed (W10). One per Claude turn (claude_viewed); `step`: refused
                                        # until stage 3. Resolves, runs, focus.begin_list; answers {status: listed | none | refused | asking,
                                        # count, left_out, refs: [{ref, name}] ≤ 20, understood}; two candidates: a `choice` question
def assistant_focus(ctx, args) -> dict  # {refs: [one or two]} only ids in assistant_seen for this session; one: focus.open_one(how model);
                                        # two: the `choice` question "Which one, {a} or {b}?"
ASSISTANT_SAID  # gains: one_view, no_step, not_a_view, not_seen, review_only, not_yet (walk_move next/back in Assist mode, stage 3)
# The wrapper, in dispatch for source "assistant": the tool runs; then, before anything is returned, in one short write of its own
# (ctx.writer, begin_write): focus.seen(w, sid, ids, how=f"tool:{name}") and, for others' text, focus.read(w, sid, seq, kind, label,
# ref); a failure of that write answers ToolError and hands the model nothing. What a tool returns is not changed.
# focus_decide, focus_edit, focus_undo: Review mode as today (front-bound, today's read-out check); Assist mode bound to the open turn's
# token with need_heard (assistant_guard), staging through walk.decide on the focus, a close asked by confirm.needs_ask; walk_move in
# Assist mode takes "to" a ref of the working list only; focus_more and assistant_status answer on the focus task and the working list
# factotum/aloud/focus.py
def seen(w, session_id, ids, *, how: str) -> None
def read(w, session_id, seq, *, kind: str, label: str, ref: str | None) -> None
# factotum/aloud/session.py
def read_record(conn, session_id, upto: int | None = None) -> list[dict]
```

- [ ] **Step 1: Write the failing tests** (`tests/test_mcp_assist.py`, plus the two named in `tests/test_mcp_aloud.py`):
```python
def test_every_aloud_tool_records_what_it_returned(...)   # lists the aloud tools/list; fails for one with no ALOUD_RECORDS entry; calls
                                                          # each on a world (mail, Slack, Plaud faked as the suite does) and checks
                                                          # assistant_seen holds its ids and assistant_read a row when it is others' text
def test_a_tool_whose_record_fails_hands_the_model_nothing(...)   # the record's write raises: isError, no ids or text in the answer
def test_focus_takes_only_refs_the_server_gave(...)       # W4: a ref never handed → not_seen, the focus unchanged
def test_two_refs_ask_which_one(...)
def test_a_view_call_with_ids_changes_nothing(...)        # W10: words {"q": "t:12"} or {"ids": [1]} → refused; no walk, no focus change
def test_a_second_view_in_a_turn_is_refused(...)          # design §9.3: one_view, nothing changed
def test_step_is_refused_until_stage_3(...)
def test_focus_decide_in_assist_mode_acts_on_the_heard_focus_only(...)   # W1, W2: another ref → front refusal; an unheard focus → moved_on
def test_the_model_cannot_decide_in_the_turn_it_focused(...)             # W11 through dispatch
def test_a_close_on_a_model_focus_always_asks(...)
def test_review_mode_heard_is_todays_rule(...)            # test_mcp_aloud.py: Review mode, focus_heard set to a wrong token, then the
                                                          # right one: focus_decide answers identically both times (said_by decides)
def test_a_review_only_session_refuses_lists_and_focus(...)
def test_no_aloud_tool_applies_sends_or_creates(...)      # every ASSISTANT_TOOLS fn: no call path to tray.apply, batches.apply,
                                                          # mail draft or by_hand.add (an AST walk of the module graph from each fn);
                                                          # DISALLOWED_KEPT unchanged
def test_the_aloud_said_sentences_pass_the_checks(...)
```
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the files, `tests/test_runner_kept.py` (unedited), `tests/test_review_edit.py tests/test_aloud_assistant.py tests/test_stage3_review_tools.py tests/test_review_said.py tests/test_review_walk_parity.py`, then the suite.
- [ ] **Step 5: Commit** with a message like: "Give the session's model a view tool that names a view and words, never ids, and makes the list the server then says, one per turn, a focus tool limited to tasks the server handed it, and the focus tools bound to a heard focus in Assist mode while Review mode keeps today's read-out rule, with every tool wrapped so the ids and the others' text it returned are recorded before the model sees them, or it sees nothing".

### Task 9: The assistant in Assist mode: the message, `prompts/assistant.md`, the checks, and the list said at once

**Files:**
- Modify: `factotum/aloud/assistant.py`.
- Create: `prompts/assistant.md`, `tests/test_assist_assistant.py`.
- Delete: `prompts/aloud.md`.
- Modify tests: in `tests/test_aloud_assistant.py`, only the REQUIRED role line.

**Interfaces:**
- Produces:
```python
PROMPT = C.ROOT / "prompts" / "assistant.md"
SAID  # gains "no_claude_assist", "spent_assist": no_claude's and spent's words without "Say keep, done, later, or tap."
def message(conn, cfg, today, *, session_id, seq, front, words, by) -> str
    # adds "mode"; Review mode: today's keys and values plus mode, list (the working list or null), walk (null), card (null);
    # Assist mode: focus {ref, kind, line, heard, how}, list {view, understood, refs ≤ 20, read, position}, walk {kind, position, of,
    # stepping}, card null; `data` when a list's names include others' text (design §14.2)
def names_task(sentence: str, refs: list[dict]) -> bool
    # after spoken.flat and case folding, the sentence holds, as whole words in order, a ref's spoken.short name or its first five words
class Assistant:
    def begin(self, *, session_id, seq, front, presses, words, by, today, token: str | None = None) -> Reply
```
- **The prompt.**
  - It keeps every line of `bb3ab54`'s `prompts/aloud.md`, with Task 4's names. Its role line becomes: "You are Factotum's spoken assistant for the owner's tasks, on every tab; Review is one of its modes."
  - It adds design §5.6's rules:
    - for any ranked or listed question, call `assistant_view`, with at most one sentence before it and nothing after;
    - never name a task Factotum did not give you;
    - you can change only the focus, never in the turn you brought it into focus;
    - a person is `waiting_on` by name only;
    - each thing you cannot do is one sentence;
    - a sentence plainly not meant for you gets no answer.
- **The checks.**
  - `clean_sentence`, `claim_tier`, "Nothing new was staged.", `MAX_SPOKEN`, and tool results matched by id are unchanged.
  - New: once `assistant_view` answers, the server says the view's first page at once (`views.say_page`, its focus clip tagged with the token). Every later model sentence of that turn goes to the strip and the thread only, never spoken.
  - New: a model sentence that `names_task` of that turn's refs is dropped.
  - After `assistant_focus` with one ref, the server says the task's line at the turn's end.
- **Records.**
  - In Assist mode the "front" a turn's tray checks use is the focus key.
  - There is no item question.
  - A Claude turn's exchange goes to the session thread only.
  - In Review mode a Claude turn writes the card's own thread exactly as today, and the session thread too (Planner's call 15).
  - The budget is `_spent` per session as today, in both modes.

- [ ] **Step 1: Write the failing tests:**
```python
def test_the_prompt_keeps_every_rule_of_aloud_md(...)     # each line of `git show bb3ab54:prompts/aloud.md` but the role line, names mapped
                                                           # by Task 4's table, is a line of assistant.md (skip without git)
def test_the_message_in_review_mode_is_todays_plus_four_keys(...)
def test_the_message_in_assist_mode_carries_focus_list_and_walk(...)
def test_the_server_says_the_list_the_moment_the_view_is_in(...)          # FakeClaude: assistant_view then text: the page's words come first
def test_nothing_the_model_writes_after_a_view_is_spoken(...)
def test_a_model_sentence_naming_a_listed_task_is_dropped(...)            # names_task: short name and first five words; a paraphrase passes
def test_a_focus_the_model_set_is_said_at_the_turn_end(...)
def test_when_the_model_cannot_run_assist_mode_says_why_once_then_the_ladder(...)   # spent, no program; the twins' words
def test_the_budget_is_summed_per_session_in_both_modes(...)
def test_review_mode_claude_turns_still_write_the_cards_conversation(...)
def test_a_review_mode_claude_turn_still_reads_back_and_corrects(...)     # the four claim cases of test_aloud_assistant with the new names
```
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the files, `tests/test_aloud_assistant.py tests/test_aloud_sentences.py tests/test_review_said.py tests/test_stage4_agent.py`, then the suite.
- [ ] **Step 5: Commit** with a message like: "Make the session's Claude process the assistant on every tab with one prompt that keeps every rule of Review aloud's, a message that adds the mode, the focus, the list and the walk, the server saying a view's list the moment it is in and nothing the model writes after it, a sentence that names a listed task dropped, and the reasons it cannot answer said without Review's options in Assist mode".

### Task 10: Routes, presses, the switch, and `python -m factotum assistant`

**Files:**
- Modify: `factotum/api.py`, `factotum/config.py`, `config/factotum.example.yaml`, `config/factotum.starter.yaml`, `tests/fixtures/factotum.fixture.yaml`, `factotum/__main__.py`.
- Create: `tests/test_press_routes.py`, `tests/test_assist_api.py`, `tests/test_assist_cli.py`.

**Interfaces:**
- Produces:
```python
# factotum/api.py
PRESS_ROUTES: tuple[tuple[str, str], ...]     # (method, path) a hand uses: POST /api/tray/ops, /api/tray/apply, /api/review/decide,
    # /api/review/pass/{pass_id}/move, /group, /api/add, /api/batches/apply, /api/batches/{batch_id}/undo, /api/chat/create,
    # /api/review/suggestions/{evidence_id}/create, /open, /api/proposals/{pid}/apply, /dismiss, /api/assistant/focus
NOT_PRESS: dict[tuple[str, str], str]         # every other POST / PUT / DELETE under /api, with its reason (Planner's call 25)
# A press route whose own write is inside a helper that commits (by_hand.add, chat create, batches) counts its press FIRST, in a short
# write of its own under commit_lock; the others inside their own write, as today.
# POST /api/aloud/start  body {device, mode?: review | assist, task_id?, tab?}; answers {session, took_over, voice, page_token} (the
#   page token once, its hash on the row; mode absent: today's start and no page token); with task_id: focus.open_one(how opened),
#   its line in `clips`
# POST /api/aloud/say    core.turn; the answer gains walk, focus, revs; a clip that says the focus carries {focus: token}, a list row {row: n}
# POST /api/aloud/speak  also {say: "focus"} and {say: "page", start}
# GET  /api/aloud        gains assist (bool) and assist_why (assistant.enabled off, or Review aloud's own `why`)
# POST /api/assistant/focus   {session_id, task_id, by: row | open | list, n?}: a counted press; focus.open_one or goto; {focus, clips} or
#                             {remote: true} when this page does not hold the session (the focus set, the listening device says it)
# POST /api/assistant/heard   {session_id, page_token, token, keys?}: focus.heard; 409 for a session that is not live, 409 for another page
# GET  /api/assistant/now     {live: {id, device}, revs: {strip, walk, focus, cards: 0}, claude, focus: {id, name, n, said_here}}; reads only,
#                             on a connection of its own; never a page token
# GET  /api/assistant/strip   convo.strip(n=4);  GET /api/assistant/walk  {id, rev, kind, title, cursor_n, working, pending, front_options}
# POST /api/assistant/review  focus.to_review; the item in front's clips
# factotum/config.py
SETTINGS_KEYS += "assistant.enabled"; DEFAULTS["assistant.enabled"] = True; ON_WHEN_NEW += ("assistant.enabled",)
# __main__: python -m factotum assistant WORDS [WORDS …] [--db PATH] [--task ID] [--sentences] [--ceiling USD] [--json]
```
- **The command.**
  1. It opens the file without `init_db`, and refuses an older file in one line (`_not_migrated`).
  2. Without `--db` it refuses beside a live session.
  3. It starts a session with `mode="assist"` and device "terminal", and `--task` focuses that task.
  4. It sends each WORDS as a typed turn through `session.open_turn` and `core.turn`, and prints the words said, one line each.
  5. Without `--sentences` it switches sentences off for its run and never makes an `Assistant`.
  6. With `--sentences` it waits for each reply, at most 95 s. Before each Claude turn it refuses when the session's counted spend plus `assistant.TURN_WORST_USD` (0.06) would pass `--ceiling`. The default ceiling is 0.30, at most 1.00. The process budget is set to the ceiling less what has been spent.
  7. It stops the session `closed` on every exit, so its walks end.

- [ ] **Step 1: Write the failing tests:**
```python
def test_every_write_route_is_classified(...)          # every POST/PUT/DELETE route under /api in exactly one of the two; NOT_PRESS reasons non-empty
def test_every_press_route_drops_a_turn_in_flight(...) # parametrized over PRESS_ROUTES with a minimal valid body: a live session's presses +1,
                                                       # its question cleared; a typed turn opened before it answers dropped / pressed
def test_a_start_with_no_mode_is_review_only_and_gets_no_page_token(...)
def test_a_start_hands_its_page_a_token_and_keeps_only_its_hash(...)
def test_heard_from_a_page_that_does_not_hold_the_session_is_409(...)   # design-named; a second start's old token too; nothing marked heard
def test_a_tap_on_the_desk_sets_the_focus_the_phone_must_say(...)       # focus route from page B: remote true; now.focus.said_here false
def test_now_reads_only_and_carries_no_token(...)
def test_the_say_route_answers_walk_focus_and_revs_and_tags_the_focus_clip(...)
def test_get_aloud_says_whether_assist_mode_is_on(...)                  # assistant.enabled false → assist false with its why
def test_assistant_enabled_is_a_settings_key_on_when_absent(...)        # DEFAULTS, the three YAML files, effective --as-before shows it turning on
def test_the_command_drives_a_session_without_the_page(tmp_path):       # subprocess, PATH=/usr/bin:/bin: two utterances; words printed; session ended
def test_the_command_refuses_beside_a_live_session_without_db(...)
def test_the_command_never_migrates(...)
def test_the_bare_command_starts_no_process(...)    # a fake `claude` on PATH that writes a marker file: no marker
def test_the_ceiling_is_checked_before_every_model_turn(...)   # in-process with FakeClaude and runs rows already at 0.25: the next turn not sent
```
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the files, `tests/test_review_fixes.py` (commit_lock scan), `tests/test_aloud_api.py tests/test_aloud_say.py tests/test_stage3.py tests/test_review_said.py`, then the suite.
- [ ] **Step 5: Commit** with a message like: "Serve the assistant through today's aloud routes with new fields and five assistant routes, count a press on every route a hand uses with each route classified by a test, hand the page that starts a session a token only it can report heard with, keep a start that names no mode Review-only as today, add assistant.enabled on when absent, and add python -m factotum assistant to drive a whole session from a terminal on a copy, free unless asked and capped before every model turn".

### Task 11: The two paid checks (for the lead; nothing committed)

Run both on a fresh backup-API copy in a scratchpad folder of the lead's (`stage2a-paid/`). Each is the copy's `runs` table that measures it. `claude` must be on the `PATH` of these two commands only.

- [ ] **Step 1: The general session.** The ceiling is $0.30, enforced by the command before every model turn:
  `FACTOTUM_CONFIG=<fixture or the owner's config by FACTOTUM_CONFIG, never opened> python -m factotum assistant --db "$DIR/copy.db" --sentences --ceiling 0.30 "what's the most important thing I could be working on right now" "read me the top overdue item" "what should I be working on for <a project name the copy holds, typed by the lead>" "I've got ten minutes, find me the most important task that I could finish right now" "what tasks do I need to have done in the next week" --json > "$DIR/session.json"`
  Report, per turn:
  - the path (fast or model) and the tool calls;
  - `claude_ms`, `first_ms`, the turn's cost from `runs`, and the counted sum;
  - whether the server said the list and nothing the model wrote after it.
  
  These are design §7's unmeasured "a general turn's cost and wait".
- [ ] **Step 2: The soak with sentences:** `tools/aloud_soak.py --copy-of <a second copy> --sentences 5` (the lead's amendment: the tool's most, since this soak is the only check of Review mode's model on the new prompt and the renamed tools), under its own $0.30 gate. It runs on the unchanged page in Review mode, with the renamed tools and the new prompt. It must pass with no finding. Report its spend.
- [ ] **Step 3: Report** both spends, the measured wait and cost per model turn, and any finding.

### Task 12: The documents (carried items 18, 19)

**Files:** Modify `SPEC.md`, `docs/SETUP.md`, `CLAUDE.md`, `tools/walk_parity.py`. Append to `tests/test_walk_parity_tool.py`.

- [ ] **Step 1: SPEC.md:**
  - §4: the new columns and tables with each one's meaning;
  - §5: the focus, the heard rule in two modes, the fast path's rows, the confirmation table;
  - §8.8: the model in Assist mode;
  - §9: the routes and presses;
  - §15: the aloud mode's 30 tools and the wrapper.
- [ ] **Step 2: SETUP:**
  - §18, this release: no version change; a rollback is the previous commit and a restart. The old code runs beside the new columns, and its Chat tab then lists the session threads.
  - §23: the CLI.
  - Item 19: `ps -eo pid,args | grep '[c]laude -p'` in place of `pgrep`, `NRestarts` recorded before the kill, the clean-status check repeated before a back-out.
  - Item 18: SETUP's paragraph on `tools/walk_parity.py` brought up to date. Its opener uses `urllib.request.build_opener(urllib.request.ProxyHandler({}))`, pinned by a test that reads the source.
- [ ] **Step 3: CLAUDE.md:**
  - one phase sentence;
  - where-things-live rows for `aloud/focus.py`, `state.py`, `confirm.py`, `assist.py`, `core.py`, `convo.py`, `session_walks.py` and `kinds.py`;
  - dated conventions: no public walk function on Review's path; Review-only sessions; the focus token; the recording wrapper; `PRESS_ROUTES`; `GOLDEN_TREE` and how a re-recording is made; Review's sayings recording.
- [ ] **Step 4: Run** the suite. **Step 5: Commit.**

### Task 13: The look and the rehearsal (for the lead before the deploy; nothing committed)

- [ ] **Step 1: Copies and trees.**
  - One backup-API copy of the live database, then copies from it, each in its own folder.
  - The BEFORE tree is `git archive bb3ab54`; the AFTER tree is `git archive <this plan's head>`.
  - Each server runs `--no-scheduler` with `PATH=/usr/bin:/bin` and `FACTOTUM_CONFIG=/home/robert/factotum/config/factotum.yaml`, never opened.
  - Sentences are off on each copy, confirmed through `GET /api/aloud`.
- [ ] **Step 2: Rehearse the start.**
  - Record `PRAGMA user_version` (3 before and after), `aloud_sessions`' columns, the two new tables, no backup made, and the start's time.
  - Start AFTER's tree a second time: nothing changes.
  - Start BEFORE's tree on the migrated copy: it serves Review, and `GET /api/aloud` answers.
- [ ] **Step 3: Parity on his data.** Run `tools/walk_parity.py --copy-of <copy> --old bb3ab54 --new HEAD`. Expected: exit 0. Review's routes answer the same.
- [ ] **Step 4: The page unchanged.**
  - Screenshots at 1280×900 and 390×844 of five Review aloud states on each build: Reading, Listening, a question, Paused, ended.
  - Run `tools/aloud_soak.py --copy-of <copy>` free on each build and `tools/aloud_restart.py` on AFTER.
  - Say plainly what cannot be shown without the owner.
- [ ] **Step 5: A session by terminal, free.** Run `python -m factotum assistant --db <copy>` with asks 2 and 6, "what's pinned", "the second one", "done", "yes", "apply", "yes", "undo". Report the words said, the batch it wrote (source `review`, `cause.kind` `assistant`), and its undo.
- [ ] **Step 6: Timing.**
  - Medians of 20 `GET /api/review/pass/now` and 10 typed Review turns through `POST /api/aloud/say`, on each build: AFTER within BEFORE × 1.25 + 5 ms.
  - The median of 20 `GET /api/assistant/now`.
- [ ] **Step 7: Report** to the lead: paths, tables, results, timings, and anything that looked wrong.

---

## What plan 2B needs from this plan

- **Routes, as built:** `/api/aloud/start` (with `mode`, `task_id`, `tab`; `page_token` in the answer), `/api/aloud/say` (answers `walk`, `focus`, `revs`; clips tagged `focus` and `row`), `/api/aloud/speak` (`say: focus | page`), `GET /api/aloud` (`assist`, `assist_why`), and `/api/assistant/focus | heard | now | strip | walk | review`. Every press route is in `api.PRESS_ROUTES`.
- **What the page must send:**
  - a start with `mode` always, so that Assist mode is possible;
  - in Assist mode, `front` = the focus token it draws;
  - a "heard" report with the session id and page token after a clip tagged `focus` or `row` ended or was cut short by a press.
- **Shapes:** `focus.current`; `walk.snapshot`; `convo.strip`'s rows; the `remote` answer.
- **Server work left for 2B:** `chat.threads(sessions=True)` on the Chat tab, read-only; the Settings control for `assistant.enabled`.

## Planner's calls

1. **Two plans.** The design's parts cut cleanly at the page: no route is shared with today's page except the aloud routes, which gain fields only. Review mode's tool names change on the server, and only the model sees them, so the rename, the re-recording and the paid soak all land in 2A, where the page cannot move. 2A changes for the owner only what "What this deploy changes" lists. 2B is the visible deploy. Trade: two deploys and two looks; `assistant.enabled` exists one deploy before its control.
2. **Review-only sessions.** A start that names no `mode` (today's page) stays in Review mode for its life (`assist_ok` 0), and the stage-2 rows never match in it. Without this, "what's overdue" said to today's page would switch the server to Assist mode under a page that cannot draw it. Trade: one column; the CLI and 2B's page always name a mode.
3. **`mode` on the session row** (the design: "there is no flag"). Review's walk is shared and replaced by day, by Apply and by a fresh begin, so a session cannot point at it by id. And Review's path must read through the facade alone, so the harness's old world, which has no `walks` table, stays runnable. Trade: the current walk's kind is kept in two places, and `focus.to_review` and `open_one` keep them together.
4. **`claude_front` keeps the key, and the token goes in `claude_focus`** (the design puts the token in `claude_front`). Review mode's front check (`on_front`) and the golden's Claude step stay as they are. Trade: one more column.
5. **`walks_open`** (not in the design). It is a cheap session-row read that decides whether a session's walks must be ended or told of an Apply. It also ends orphans at start-up (carried item 2) and keeps a Review-only session from ever reaching a public `walk` function. Trade: one more column to keep true. `focus.end_walks` is the one place that clears it.
6. **The migration is additive, through `db.MIGRATIONS` and `SCHEMA`, with no `VERSIONED` step** (the lead asked for `VERSIONED`; design §5.15 rules columns into `MIGRATIONS`). No data changes, so no backup. `user_version` stays 3, `bb3ab54`'s code runs on the new schema, and a rollback is the previous commit and a restart (tested in Task 4). Trade: `_not_migrated` names the missing columns rather than a version.
7. **`aloud_turns` gains no column** (the design adds `focus` and `path`). In Assist mode `front` holds the focus key, and the path is read from `how`. `test_the_new_columns_and_the_turns_table_on_a_fresh_database` pins that table's exact columns and stays unedited. Trade: the token a turn named is not stored.
8. **The re-recording.** `BASE` stays 00c6c5a, the frozen pass's commit. A new `GOLDEN_TREE` names the tree of `factotum/` the recording was made on. It is made on a work-in-progress commit, then amended, so one green commit holds code, harness and recording, and a test pins what may differ. Trade: four harness files edited once, by rules written here.
9. **A second recording on the base (Task 1).** The golden records the turns' replies but not the say route's clips, the stand-in Claude's turns or the server's sentences after them. "Every sentence unchanged" needed its own proof, made before any code moves. Trade: one more fixture of about the golden's size.
10. **Tool registrations.** The aloud mode gets assistant-only names over today's functions (`ALOUD_NAMES`). The connector and the skill keep `review_*`. `review_edit` is renamed `focus_edit` because it was only ever the assistant's.
11. **"actually" is taken off only by `match_in`.** Today's `match.LEAD` and table are unchanged, so Review mode answers exactly as today. Trade: "actually, keep it" in a Review-only session still goes to the model.
12. **The table takes the catalogue's own wording.** Design §5.5's rows plus nine phrasings it counts as fast but does not list: 8, 11, 16, 18, 24, 35, 44 and 45 of appendix A.
13. **Review mode tries today's table first**, then the stage-2 rows, where the design orders session asks first. Today's session words are the same words, so nothing today's table takes changes. Task 6 pins this by property.
14. **A walk of one lives only while it is current.** Leaving it ends it `replaced`. So every live session walk is named by `walk_id`, `list_walk_id` or `pending_walk_id`.
15. **The session thread.** Every turn of both modes goes into the session thread (D18). A Review-mode Claude turn still writes its card's own thread too, with no join, so Review cards and their tests are unchanged. The thread is hidden from Chat until 2B draws it read-only. Trade: Review-mode Claude exchanges are stored twice; the design said nothing written twice.
16. **Assist-mode decisions** go through `walk.decide` in `aloud/assist.py` and the focus tools, not through `review_mcp.decide`, whose answers are built from Review's View. Trade: a second read-back path, built on the same `review_decide` and the same server sentences.
17. **Press order.** A route whose write is inside a helper that commits itself counts its press first, in a short write of its own. A turn in flight is dropped before the tap's effect lands. Trade: a press counted for a route that then fails, which only drops a turn.
18. **`assistant.enabled` is on when absent and in `ON_WHEN_NEW`** (the owner's stated preference and design call 20). It sends nothing and is not itself paid. Assist mode's model turns spend under `review.aloud.sentences` and the $1.00 session budget, measured in Task 11. Its control lands in 2B.
19. **Carried items ruled out:**
    - **12:** the page sends an `option` beside `from_chat` on every conversation decision, so refusing one breaks the page. Leave it for a stage that changes Review's routes.
    - **13 and 16:** Review's behaviour, ruled in stage 1.
    - **14 (Review's raw readers):** they move with a stage that changes Review. Only `_next_top_rank` is taken, because a Pin by voice reaches it.
    - **15:** the connector's validator is not on stage 2's path. A Later by voice is written by `review_decide` in ISO.
    - **17's other parts:** `short`'s dash and "Task-12. done" are Review's card and `speakable` (Review-shared); the page's, the brief's and `tasks_query`'s faults belong to their own surfaces.
20. **Task 8: `assistant_focus` marks every focus `model`.** Both `named` and `model` always ask before a close, so the difference changes nothing said.
21. **Task 8: in stage 2, Assist mode's `walk_move` takes only `to`.** Next and back are the Walk rows of stage 3.
22. **`guard` keeps its positional names** (`front`, `seen_front`) and adds `token` and `need_heard` (the design renames them). Today's callers and tests stay untouched.
23. **One prompt for both modes from this deploy.** The design replaces `aloud.md`. Review mode then gets the new prompt in 2A, and the paid soak is its check.
24. **Paid checks run in 2A.** The soak checks Review mode's renamed tools on the unchanged page, and the general session runs through the CLI. 2B runs only the free soak.
25. **Press classification.** `POST /api/review/pass` (a begin) and `POST /api/review/finish` stay uncounted, as today: neither stages nor moves an item.

## Where the design and the code disagree

- **Line numbers moved since `db5dfbc`:**
  - `render`'s end or pause is at `app.js:1857-1858` (design `:1896-1898`);
  - `aloudBarHtml` is at `:4109` and the bar's gate at `:4150` (design `:4062-4087`, `:4103`);
  - the `keydown` hook is at `:6305` (design `:6257-6258`); the media-key gate at `:3611`;
  - the bottom rule is at `:1884` (design `:1923-1925`);
  - the press calls are at `api.py:952`, `:993`, `:1065`, `:1079` (design `:918`, `:959`, `:1031`, `:1045`); `/api/tray/ops` at `:902-916`; `/api/add`, `/api/batches/apply` and undo at `:697`, `:708`, `:730`;
  - `review_mcp.apply`'s call at `:1429-1430`; `edit`'s front check at `:1573`.
  
  Planned on the code's numbers.
- **Confirmed as cited:**
  - `session.start` `:113-132`, `guard` `:262-280`;
  - `runner.DISALLOWED_KEPT` `:312`, `kept_command` `:320`;
  - `tests/test_runner_kept.py:115`, `:206`, `:217`;
  - `tests/test_mcp_aloud.py:108` (28 tools);
  - `tests/test_aloud_page.py` with 151 tests and 85 `aloudBarHtml` references; `test_the_hooks_sit_in_the_one_path` at `:286`;
  - `app.css:1283`;
  - `assistant.message` `:279-310`, `_thread` `:1319-1330`.
- **The golden harness ties the recording to `BASE`,** which is also the frozen pass's commit. A re-recording at stage 2 is impossible without splitting the two (call 8). The design and the carried file assume `FACTOTUM_RECORD_GOLDEN=1` suffices.
- **The golden records the whole session row a start returns** (step 122), so any new `aloud_sessions` column changes it (call 8 handles this).
- **Columns:** design §5.15 rules them into `MIGRATIONS`, and the lead's brief asked for `VERSIONED` (call 6). `aloud_turns`' new columns are left out (call 7).
- **The catalogue:** N2 counts 18 "what's its number", 8, 11, 16, 24, 35, 44 and 45 as fast, but design §5.5's table, "in full", lacks their wording (call 12).
- **The prompt test:** `tests/test_aloud_assistant.py`'s REQUIRED pins aloud.md's role line ("in a spoken Review"), which the design's new role contradicts. Its edit is named in Global Constraints.
- **`review_edit` is `assistant_only`, not the connector's;** design §5.6 groups it with the `review_*` the connector keeps (call 10).
- **`walk.begin` returns `(row, source)`** (stage 1 call 5), and `walk.end` takes `kind=`.
- **Test counts:** the suite is 3878 passed and 2 skipped at `bb3ab54`. `test_aloud_page.py` has 151; `test_mcp_aloud.py` 31; `test_aloud_assistant.py` 112; `test_walk_engine.py` 67.
- **`test_aloud_field.py` pins its checklist at 17 items,** so 2B's owner list is a page of its own.
- **The design's `core.turn` signature** lacks the say route's `presses`, `after_ms`, `tail`, `t0` and `wake`. Task 7's has them.

## For the lead

1. **Deploy 2A with Review aloud's model on the renamed tools and the new prompt?** Recommended: yes, if Task 11's soak passes with no finding. Name item 2 of "What this deploy changes" (more taps count as a press) to the owner at the deploy.
2. **`assistant.enabled` on when absent** means Talk appears at 2B's deploy wherever Review aloud is already on (design call 20). Recommended: keep it on; say so with Task 11's measured cost per model turn.
3. **The session thread is written from 2A** but shown only in 2B, read-only. Recommended: as planned. A rollback of 2A shows those threads in the old Chat tab as ordinary threads.

**The lead's rulings on these (2026-11-23):** 1: yes, with Task 11's soak at `--sentences 5` and its five replies read by the builder and quoted in the report; the owner is told at the deploy that Review aloud's model has a new prompt and renamed tools, and that more taps count as a press. 2: yes, on when absent, with the measured cost stated. 3: yes.
