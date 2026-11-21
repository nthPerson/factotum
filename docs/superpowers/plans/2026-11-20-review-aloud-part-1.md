# Review aloud, part 1 (measure, then usage monitoring): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Take the measurements the design's later stages depend on, and make every Claude run in Factotum auditable (model, tokens, cost at API prices) with a Usage view in the Log.

**Architecture:** Stage 0 is throwaway probes whose only lasting output is a measurements document, one fixture and one sound sample. Stage 1 keeps what the runner already receives and drops (`usage`, the model, turns), stores it on `runs`, fixes four ways today's totals are wrong, and adds one read-only summary module, one route and one Log view.

**Tech Stack:** Python 3.12, FastAPI, SQLite, plain JS (one script, no build step), pytest, node for page tests. Stage 0 also: the `claude` CLI, `faster-whisper`, `kokoro-onnx` in a venv of their own, `npm pack`.

**Spec:** `docs/superpowers/specs/2026-11-20-review-aloud-design.md` (sections 7.5 and 10; read all of it). This plan covers the design's stages 0 and 1. **Stages 2 to 5 each get their own plan after stage 0**, because three of their decisions are measurements: which speech engines, what a kept-open Claude process does with a message written mid-turn, and whether its cost is reported per turn or cumulatively.

## Global Constraints

- All work happens in a git worktree under `/home/robert/factotum/.worktrees/` on a feature branch. `/home/robert/factotum` is the owner's live system: never edit, commit or run a git command that changes anything there. The lead merges and deploys.
- Run tests from the worktree: `cd <worktree> && /home/robert/factotum/.venv/bin/pytest -q` (about 2.5 minutes; 1,760 pass at `9b47c20`). Green before every commit. Never weaken or delete a test to get green; a test that pins behaviour this plan changes is changed in the same commit and named in the report.
- A commit message is one long plain sentence saying what changed and why, in the manner of `git log`, ending with a blank line and `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>`. `git add` files by name; never `-A`, never stash, never push.
- Never touch the running service or `/home/robert/factotum/data/factotum.db`. A database for trying things is a copy made with Python's `sqlite3` backup API from `file:/home/robert/factotum/data/factotum.db?mode=ro` (never `cp`).
- Never read `.env`. No paid `claude` run except where Task 0.1 says so.
- End a server you started by its recorded PID; never `pkill -f` or `pgrep -f` with a pattern.
- The words "blocked" and "dependency" appear in nothing a user reads (a test enforces it).
- The dollar figure is always labelled "at API prices". On a subscription it is not a bill, and Claude does not report how much of the plan's limit a run used. The view says both.
- The usage fixes apply to rows logged from then on. Existing rows get only the `claude` flag, by one rule: a row with a cost above zero was a Claude run.
- After editing `factotum/web/app.js`: `node --check` it and load the page (a `const` used above its line throws only at load). Render at 1280×900 and 390×844 on a database copy and look, before reporting done.

## Review Focus

1. **An envelope with no `usage`** (an error exit, an older `claude`): the row is logged with zero tokens and the run is not lost. Pinned in Task 1.1.
2. **A run from before this change inside the window** (no tokens stored): the view shows a dash for its tokens, the totals are numbers, and it says from which day figures are complete. Pinned in Tasks 1.4 and 1.5.
3. **A run at 23:30 where the owner is** (the next day in UTC): counted on his day. Pinned in Task 1.4.
4. **A scheduler wrapper row that shares a name with a Claude run** (`filing`, `mail_triage`, cost 0): never counted as a Claude run. Pinned in Tasks 1.2 and 1.4.
5. **A run that timed out or was killed**: counted as a failed Claude run with unknown cost, never as a free success. Pinned in Tasks 1.1 and 1.3.

---

## Stage 0: measure (throwaway)

Stage 0 has no test cycle. Each task ends with numbers written into `docs/superpowers/research/2026-11-20-review-aloud-measurements.md` under its own heading, with the script that produced them beside it in `docs/superpowers/research/2026-11-20-review-aloud/probe/`. Say for every number how it was taken. Where something cannot be measured, say so; do not estimate in its place.

### Task 0.1: The kept-open Claude process with Factotum's tools

**Files:**
- Create: `docs/superpowers/research/2026-11-20-review-aloud/probe/kept_open.py`
- Create: `tests/fixtures/claude-result-event.json`
- Read first: `docs/superpowers/research/2026-11-19-voice-review/probe/stream.py` (yesterday's probe without tools), `factotum/claude/runner.py` (`command`), `factotum/chat.py` (`mcp_servers`, `allowed_tools`).

**Produces:** the measurements section "The kept-open Claude process"; the fixture Task 1.1 reads.

- [ ] **Step 1: Make a database copy** with the backup API into the session scratch directory.

- [ ] **Step 2: Write `kept_open.py`.** It starts one process and keeps stdin open:

```
claude -p --model sonnet --input-format stream-json --output-format stream-json --verbose
  --max-budget-usd 1.00 --permission-mode default --setting-sources "" --disable-slash-commands
  --strict-mcp-config --mcp-config '<json>' --tools "" --allowedTools <list>
```

The MCP config names one server, `factotum`: command `/home/robert/factotum/.venv/bin/python`, args `["-m", "factotum", "mcp"]`, env `FACTOTUM_DB=<the copy>`, `FACTOTUM_CONFIG=/home/robert/factotum/config/factotum.yaml`, `PYTHONPATH=<worktree>`, and **no** `FACTOTUM_RUN_DIR` (with it the server has no writer). Allowed tools: `mcp__factotum__review_start`, `review_next`, `review_more`, `review_status`, `review_decide`, `review_undo`, `tasks_query`, `tasks_search`, `task_get`. Never `review_apply`, `apply_changes`, `stage_changes`.
Each user turn is one line: `{"type":"user","message":{"role":"user","content":[{"type":"text","text":"…"}]}}`. A turn ends at the event with `type == "result"`. For each turn record: milliseconds from the write to the first assistant text, to the `result`; `total_cost_usd`; `usage`; `num_turns`; whether a `system` init event came again.

- [ ] **Step 3: Run this script of turns once** (a real run; expected cost well under $0.50; stop if the budget error appears and record at which turn):
  1. "Call review_start, then tell me in one short sentence what is in front."
  2. Three times: "Reply with only the word ok." (the no-tool latency)
  3. "What else can you tell me about this one?" (expects `review_more`)
  4. "Keep it." (expects `review_decide`; record the tool's answer status)
  5. Write "Count slowly from one to thirty, one number per line." and, 300 ms later without waiting, "Stop. Reply with only the word stopped." Record exactly what happens: queued, interleaved, an error, or ignored.
  6. Twenty times "Reply with only the word ok.", recording `total_cost_usd` after each: is it cumulative for the process or per turn? Does `--max-budget-usd` end the process?
  7. Wait ten minutes with stdin open, then "Reply with only the word ok." (the latency after idle)
  Then close stdin and record how the process ends and its exit code.

- [ ] **Step 4: Save the fixture.** Take the first `result` event, replace the value of `result` with `"{\"ok\": true}"` and any other free text with `""`, keep every key and every number, and write it to `tests/fixtures/claude-result-event.json`.

- [ ] **Step 5: Write the section.** A table of the turns, then one line each: the median no-tool turn; a turn with one tool call; first turn; after idle; cumulative or per turn; what a mid-turn message does; what the budget does; how the process ends. **State the gate plainly: is the median no-tool turn at or under 4 seconds?**

- [ ] **Step 6: Commit** the script, the fixture and the section.

### Task 0.2: Speech on this machine, and a sample to hear

**Files:**
- Create: `docs/superpowers/research/2026-11-20-review-aloud/probe/speech_measure.py`
- Read first: `docs/superpowers/research/2026-11-19-voice-review/05-speech-engines.md`.

**Produces:** the section "Speech"; sound files for the owner under the session scratch directory (not in git).

- [ ] **Step 1: Make the venv** at `/home/robert/.local/share/factotum-speech/venv` with `python3 -m venv` (outside the repository, so it outlives this worktree and stage 2 can reuse it through `speech.python`), and install with pip only (no `sudo`, no `apt`): `faster-whisper`, `kokoro-onnx`, `soundfile`, `numpy`, `nvidia-cublas-cu12`, `nvidia-cudnn-cu12==9.*`. Record the installed size and anything that failed.

- [ ] **Step 2: Fetch the models** once, recording each size: faster-whisper `large-v3-turbo` and `small.en`; the Kokoro model and voices files its README names. Record where each lands on disk.

- [ ] **Step 3: Measure the voice.** Take three real sentences from the copy: the `spoken.say` of the first Review item, a twelve-word sentence, and the longest `say` in the queue (get them with `review_pass.view` on the copy). For Kokoro on the CPU and, if onnxruntime sees it, the GPU: milliseconds to the finished WAV for each sentence, and the WAV's size at 24 kHz PCM16. Try writing MP3 through `soundfile` and record whether it works and how long it takes.

- [ ] **Step 4: Write the sample.** The first Review item's `say`, basis and question as one WAV in three different voices, named by voice. Report the three absolute paths.

- [ ] **Step 5: Measure the ear.** Use the voice to make clips, since no recording of the owner exists: "keep", "done", "drop", "later Friday", "can you repeat that", and one sixteen-word sentence, each at 16 kHz mono; plus three seconds of silence and three seconds of generated broadband noise. For `large-v3-turbo` on the GPU (`int8_float16` and `float16`) and `small.en` on the CPU (`int8`): load time, memory held (VRAM or RSS), time per clip, the text, `no_speech_prob` and `avg_logprob`; then again with the hot words `keep done drop later` and with a task name from the copy as hot words, to see whether noise comes back as those words. With the one-word clips, also try padding with 0.4 s of silence.

- [ ] **Step 6: Measure the worker shape.** Start the recogniser in a child process whose environment carries the cuDNN wheel's library path, confirm it sees the GPU, record VRAM while loaded and after the child exits.

- [ ] **Step 7: Write the section**, ending with a recommendation in three lines (engine and settings for the ear, for the voice, and the fallback), and the list of what still needs the owner's real voice. Commit the script and the section.

### Task 0.3: The detector's files

**Files:** none in the repo but the section.

- [ ] **Step 1:** In the scratch directory run `npm pack @ricky0123/vad-web@0.0.31 onnxruntime-web@1.22.0` and unpack both.
- [ ] **Step 2:** Read vad-web's source to list exactly which files the page fetches at run time when `baseAssetPath` and `onnxWASMBasePath` point at one folder (the worklet, the model, the wasm, any `.mjs`), each with its size and licence, and which constructor options set the minimum speech length, the pause that ends speech, and the padding before speech.
- [ ] **Step 3:** Write the section "The detector" with that list and the total size. Vendor nothing. Commit the section.

**After stage 0 the lead reads the measurements, sends the owner the sample, and reports the gate. Stage 4 does not start if the gate failed.**

---

## Stage 1: usage monitoring

### File structure

| File | Responsibility |
|---|---|
| `factotum/claude/runner.py` | `Usage`, `usage_of(env, model)`, `RunResult.usage` |
| `factotum/db.py` | the new `runs` columns, migration 2, `log_run`'s new arguments |
| `factotum/usage.py` (new) | `FEATURES`, `summary(conn, cfg, days, now=None)`: reads only |
| `factotum/chat.py`, `mail_triage.py`, `planner.py`, `summary.py`, `sync_file.py`, `filing.py`, `ripple.py`, `__main__.py` | pass `usage=` at every paid `log_run` |
| `factotum/api.py` | `GET /api/usage`; `/api/log` runs carry the new columns |
| `factotum/web/app.js`, `app.css` | the Usage view in the Log; Tokens in the Runs table |
| `tests/test_usage.py` (new), `tests/test_usage_page.py` (new) | everything below |

**Decision recorded:** the design lists a `feature` column. The feature is derived from the run's kind through `usage.FEATURES` instead, so no row can disagree with the table. `session` is stored (stage 4 fills it).

### Task 1.1: The runner keeps what Claude reports

**Files:**
- Modify: `factotum/claude/runner.py` (`RunResult`, `_finish`, the two timeout returns, `run`)
- Test: `tests/test_usage.py`

**Interfaces:**
- Produces:
  ```python
  @dataclass(frozen=True)
  class Usage:
      model: str | None = None
      input_tokens: int = 0
      output_tokens: int = 0
      cache_read_tokens: int = 0
      cache_write_tokens: int = 0
      turns: int = 0
      api_ms: int = 0

  def usage_of(env: dict | None, model: str | None = None) -> Usage
  ```
  `RunResult.usage: Usage | None`: set on every result that came from a started process (also a timeout and an error exit); `None` only when no process ran.

- [ ] **Step 1: Write the failing tests**

```python
import json
from pathlib import Path
from factotum.claude import runner
from factotum.claude.runner import Usage, usage_of

ENV = {"result": '{"ok": true}', "total_cost_usd": 0.0123, "duration_ms": 2100, "duration_api_ms": 1900, "num_turns": 3, "session_id": "s1",
       "usage": {"input_tokens": 12, "output_tokens": 345, "cache_creation_input_tokens": 600, "cache_read_input_tokens": 4000},
       "modelUsage": {"claude-sonnet-5-5": {"inputTokens": 12, "outputTokens": 345}}}

def test_usage_of_reads_tokens_turns_and_the_model_that_answered():
    assert usage_of(ENV, "sonnet") == Usage("claude-sonnet-5-5", 12, 345, 4000, 600, 3, 1900)

def test_usage_of_an_envelope_without_usage_is_zeros_with_the_model_asked_for():
    assert usage_of({"result": "x", "is_error": True}, "sonnet") == Usage(model="sonnet")
    assert usage_of(None, "haiku") == Usage(model="haiku")
    assert usage_of({"usage": {"input_tokens": "many"}}, None) == Usage()

def test_usage_of_reads_a_real_result_event():
    env = json.loads(Path("tests/fixtures/claude-result-event.json").read_text())
    u = usage_of(env, "sonnet")
    assert u.output_tokens > 0 and u.input_tokens + u.cache_read_tokens + u.cache_write_tokens > 0 and u.model

def test_every_finished_run_carries_usage_also_a_failed_one():
    ok = runner._finish(ENV, 0, "")
    bad = runner._finish(dict(ENV, is_error=True, result="Not logged in"), 1, "")
    assert ok.usage.output_tokens == 345 and bad.usage.output_tokens == 345 and not bad.ok
```

Add one more test in the style of the existing stream tests in `tests/test_phase5.py` (find how they fake `Popen`): a stream run that times out returns `usage` that is not `None` and `ok` False.

- [ ] **Step 2: Run** `pytest tests/test_usage.py -q`. Expected: FAIL, `cannot import name 'Usage'`.

- [ ] **Step 3: Implement.** `usage_of` never raises: anything missing or not a number is 0. The model is the key of `modelUsage` with the most output tokens, else the `model` argument. `_finish` takes the requested model (thread it from `run`) and sets `usage` on all three returns; both timeout returns and the "no result event" return set `usage_of(final, model)`. If the real fixture's keys differ from `ENV`, follow the fixture and correct `ENV`.

- [ ] **Step 4: Run** `pytest tests/test_usage.py -q` then the whole suite. Expected: PASS.

- [ ] **Step 5: Commit.**

### Task 1.2: `runs` stores it

**Files:**
- Modify: `factotum/db.py` (`MIGRATIONS`, `VERSIONED`, `log_run`)
- Test: `tests/test_usage.py`

**Interfaces:**
- Consumes: `runner.Usage`.
- Produces:
  ```python
  def log_run(conn, kind: str, duration_ms: int, *, ok: bool, summary: str | None = None, error: str | None = None,
              cost_usd: float = 0.0, started_at: str | None = None, usage: "Usage | None" = None,
              session: str | None = None, claude: bool | None = None) -> int
  ```
  New `runs` columns: `model TEXT`, `input_tokens INTEGER`, `output_tokens INTEGER`, `cache_read_tokens INTEGER`, `cache_write_tokens INTEGER`, `turns INTEGER`, `api_ms INTEGER`, `session TEXT`, `claude INTEGER`. `claude` is 1 when `claude` is True, or when it is None and (`usage` is not None or `cost_usd > 0`); else 0. Token columns are NULL when `usage` is None. The setting `state.usage.complete_since` holds the date (ISO, the machine's zone: a migration has no config) on which migration 2 ran.

- [ ] **Step 1: Write the failing tests**

```python
from factotum.db import log_run, get_settings, init_db, connect, schema_version

def _row(conn, rid):
    conn.row_factory = None
    cols = [c[1] for c in conn.execute("PRAGMA table_info(runs)")]
    return dict(zip(cols, conn.execute("SELECT * FROM runs WHERE id = ?", (rid,)).fetchone()))

def test_a_paid_run_stores_model_tokens_and_the_claude_flag(conn):
    rid = log_run(conn, "mail-triage", 2100, ok=True, cost_usd=0.0123, usage=Usage("claude-sonnet-5-5", 12, 345, 4000, 600, 3, 1900), session="a1")
    r = _row(conn, rid)
    assert (r["model"], r["input_tokens"], r["output_tokens"], r["cache_read_tokens"], r["cache_write_tokens"], r["turns"], r["api_ms"], r["session"], r["claude"]) == \
           ("claude-sonnet-5-5", 12, 345, 4000, 600, 3, 1900, "a1", 1)

def test_a_wrapper_row_that_shares_a_name_is_not_a_claude_run(conn):
    r = _row(conn, log_run(conn, "filing", 40, ok=True, summary="2 filed"))
    assert r["claude"] == 0 and r["output_tokens"] is None

def test_a_timed_out_run_is_a_claude_run_with_no_cost(conn):
    r = _row(conn, log_run(conn, "sync-file", 600000, ok=False, error="timeout after 600s", usage=Usage(model="sonnet")))
    assert r["claude"] == 1 and r["cost_usd"] == 0 and r["output_tokens"] == 0

def test_migration_2_flags_old_paid_rows_backs_up_first_and_records_the_day(tmp_path):
    p = tmp_path / "old.db"
    c = connect(p); init_db(c)
    c.execute("UPDATE runs SET claude = NULL"); c.execute("PRAGMA user_version = 1")
    c.execute("INSERT INTO runs (kind, started_at, duration_ms, cost_usd, ok) VALUES ('chat-turn', '2026-11-10T10:00:00+00:00', 9000, 0.06, 1), ('filing', '2026-11-10T10:00:00+00:00', 30, 0, 1)")
    c.execute("DELETE FROM settings WHERE key = 'state.usage.complete_since'"); c.commit()
    init_db(c)
    assert [r[0] for r in c.execute("SELECT claude FROM runs ORDER BY id")] == [1, 0]
    assert schema_version(c) == 2 and get_settings(c)["state.usage.complete_since"]
    assert list((tmp_path / "backups").glob("*before-v2.db"))
```

- [ ] **Step 2: Run.** Expected: FAIL, `log_run() got an unexpected keyword argument 'usage'`.

- [ ] **Step 3: Implement.** Columns in `MIGRATIONS["runs"]`. `Migration(2, "runs know which rows were Claude runs", fn, needs_backup)`: `fn` sets `claude = 1` where `cost_usd > 0` and `claude IS NULL`, `claude = 0` for the other NULLs, and sets `state.usage.complete_since` to today's date in the machine's zone when not set; `needs_backup` is true when a row has `cost_usd > 0 AND claude IS NULL`. `log_run` imports nothing from the runner (duck-typed: read the seven attributes).

- [ ] **Step 4: Run** the file, then the suite (`tests/test_stage4a_*` or wherever migration 1's tests live may pin `schema_version == 1`: change those pins in this commit and say so). Expected: PASS.

- [ ] **Step 5: Commit.**

### Task 1.3: Every paid call site reports it, and the four errors go

**Files:**
- Modify: `factotum/chat.py:518-556`, `factotum/mail_triage.py:216,224`, `factotum/planner.py:311-327`, `factotum/summary.py:177,183`, `factotum/sync_file.py:528-574`, `factotum/filing.py:133-151`, `factotum/ripple.py:838-960`, `factotum/__main__.py:355-375`
- Test: `tests/test_usage.py`

**Interfaces:**
- Consumes: `RunResult.usage`, `log_run(..., usage=, claude=)`.
- Produces: every `runs` row written after a Claude process ran has `claude = 1` and its tokens; new kind `check` for the two check commands.

- [ ] **Step 1: Write the failing tests.** One test per behaviour, each driving the module with the fake runner its own tests already use (find it in the module's test file and reuse it; each fake must now return a `RunResult` with `usage=Usage("claude-sonnet-5-5", 10, 20, 30, 40, 2, 900)`):
  - `test_each_claude_feature_logs_its_tokens`: parametrised over mail triage, the planner, the Today summary, filing, a ripple and a chat turn; after one successful run the newest row of that kind has `output_tokens == 20`, `claude == 1`, `model == "claude-sonnet-5-5"`.
  - `test_a_recording_that_succeeds_on_its_second_attempt_is_counted_once`: attempt 1 fails with cost 0.10, attempt 2 succeeds with cost 0.15; `SELECT SUM(cost_usd) FROM runs WHERE kind = 'sync-file'` is `0.25` (today it is 0.35); the function's returned `cost_usd` is still 0.25.
  - `test_a_chat_turn_whose_saved_session_was_lost_logs_both_attempts`: the first run fails (not auth) with cost 0.02, the retry succeeds with 0.05; two `chat-turn` rows, the first `ok == 0` with summary containing "session", costs 0.02 and 0.05.
  - `test_a_run_that_timed_out_is_logged_as_a_claude_run`: for mail triage, a fake result `RunResult(False, None, "", 0.0, 120000, error="timeout after 120s", usage=Usage(model="sonnet"))`; the row has `claude == 1`, `ok == 0`.
  - `test_the_check_commands_log_a_check_run`: call the `claude-check` branch of `__main__` with `runner.run` monkeypatched; one row of kind `check` with `claude == 1`.

- [ ] **Step 2: Run.** Expected: FAIL on each (no tokens stored; 0.35; one row; and so on).

- [ ] **Step 3: Implement.** Pass `usage=res.usage` at each paid `log_run`. In `sync_file`, the final row's `cost_usd` and `usage` are the last attempt's only; the returned total is unchanged. In `chat.turn`, log the failed first attempt (inside its `_writing` lock helper) before the retry. The check commands call `log_run(conn, "check", …)` and commit. Add `"check": "check"`, `"ripple": "ripple"`, `"filing": "filing"` to the page's `RUN_NAMES` in Task 1.5, not here.

- [ ] **Step 4: Run** the file, then the suite. Expected: PASS.

- [ ] **Step 5: Commit.**

### Task 1.4: The summary and its route

**Files:**
- Create: `factotum/usage.py`
- Modify: `factotum/api.py` (a route beside `/api/log`; the `/api/log` runs query)
- Test: `tests/test_usage.py`

**Interfaces:**
- Consumes: the `runs` columns of Task 1.2; `review_queue.today(cfg)` for how this code base finds the owner's zone.
- Produces:
  ```python
  FEATURES = {"sync-file": "Recordings", "mail-triage": "Mail triage", "planner-morning": "Planner", "today-summary": "Today summary",
              "chat-turn": "Chat and card conversations", "ripple": "Ripples", "filing": "Filing", "check": "Checks", "aloud-turn": "Review aloud"}

  def summary(conn, cfg: dict, days: int, now: datetime | None = None) -> dict
  ```
  returning `{"days", "complete_since", "features": [{"feature", "runs", "failed", "cost_usd", "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "seconds", "untracked"}], "by_day": [{"day", "runs", "cost_usd", "tokens"}], "total": {…the same sums…}, "today": {"runs", "cost_usd"}}`. Only rows with `claude = 1`. `features` is sorted by `cost_usd` descending and lists only features with a run in the window; a kind not in `FEATURES` is its own feature under its kind's name. `by_day` has one entry per day of the window, oldest first, zeros included, days being the owner's. `untracked` counts rows whose tokens are NULL. `tokens` is input + output + cache read + cache write. `days` is 7 or 30; anything else is 7.
  `GET /api/usage?days=7` answers that dict; it reads only and takes no lock. `/api/log` runs also carry `model`, `input_tokens`, `output_tokens`, `claude`.

- [ ] **Step 1: Write the failing tests**

```python
from datetime import datetime, timezone
from factotum import usage

NOW = datetime(2026, 11, 20, 20, 0, tzinfo=timezone.utc)          # noon on Nov 20 in Los Angeles

def _run(conn, kind, at, cost, tokens=(1, 2, 3, 4), ok=True, claude=None):
    u = None if tokens is None else Usage("m", *tokens, 1, 100)
    rid = log_run(conn, kind, 2000, ok=ok, cost_usd=cost, started_at=at, usage=u, claude=claude)
    conn.commit(); return rid

def test_summary_groups_by_feature_counts_only_claude_runs_and_sorts_by_cost(conn, cfg):
    _run(conn, "mail-triage", "2026-11-20T18:00:00+00:00", 0.05)
    _run(conn, "mail-triage", "2026-11-19T18:00:00+00:00", 0.04, ok=False)
    _run(conn, "sync-file", "2026-11-18T18:00:00+00:00", 0.25)
    _run(conn, "mail_triage", "2026-11-20T18:00:00+00:00", 0, tokens=None)       # the scheduler's wrapper row
    s = usage.summary(conn, cfg, 7, NOW)
    assert [(f["feature"], f["runs"], f["failed"], round(f["cost_usd"], 2)) for f in s["features"]] == [("Recordings", 1, 0, 0.25), ("Mail triage", 2, 1, 0.09)]
    assert s["total"]["runs"] == 3 and s["total"]["input_tokens"] == 3 and s["today"] == {"runs": 1, "cost_usd": 0.05}
    assert len(s["by_day"]) == 7 and s["by_day"][-1]["day"] == "2026-11-20" and s["by_day"][-1]["tokens"] == 10

def test_a_run_late_in_the_owners_evening_counts_on_his_day(conn, cfg):
    _run(conn, "chat-turn", "2026-11-20T07:30:00+00:00", 0.06)                   # 23:30 on Nov 19 in Los Angeles
    s = usage.summary(conn, cfg, 7, NOW)
    assert {d["day"]: d["runs"] for d in s["by_day"]}["2026-11-19"] == 1 and s["today"]["runs"] == 0

def test_old_rows_without_tokens_are_counted_and_named_untracked(conn, cfg):
    _run(conn, "chat-turn", "2026-11-18T18:00:00+00:00", 0.06, tokens=None, claude=True)
    f = usage.summary(conn, cfg, 7, NOW)["features"][0]
    assert f["runs"] == 1 and f["untracked"] == 1 and f["output_tokens"] == 0 and f["cost_usd"] == 0.06

def test_the_window_and_the_days_argument(conn, cfg):
    _run(conn, "ripple", "2026-11-01T18:00:00+00:00", 0.03)
    assert usage.summary(conn, cfg, 7, NOW)["total"]["runs"] == 0 and usage.summary(conn, cfg, 30, NOW)["total"]["runs"] == 1
    assert usage.summary(conn, cfg, 99, NOW)["days"] == 7

def test_the_route_answers_the_summary_and_the_log_carries_tokens(client):
    r = client.get("/api/usage", params={"days": 30})
    assert r.status_code == 200 and set(r.json()) >= {"days", "features", "by_day", "total", "today", "complete_since"}
    assert all(k in (client.get("/api/log").json()["runs"] or [{"model": 0, "input_tokens": 0, "output_tokens": 0, "claude": 0}])[0] for k in ("model", "input_tokens", "output_tokens", "claude"))
```

(`cfg` in the fixture names the owner's zone; confirm it is `America/Los_Angeles` in `tests/fixtures/factotum.fixture.yaml` and adjust `NOW`'s comment if not.)

- [ ] **Step 2: Run.** Expected: FAIL, `No module named 'factotum.usage'`.

- [ ] **Step 3: Implement.** Read the window's rows once and group in Python (the table is small; no SQL date arithmetic across zones). `complete_since` comes from the setting.

- [ ] **Step 4: Run** the file, then the suite (the test that scans `api.py` for unlocked writes must still pass: the route writes nothing). Expected: PASS.

- [ ] **Step 5: Commit.**

### Task 1.5: The Usage view

**Files:**
- Modify: `factotum/web/app.js` (near `renderLog`, lines about 3535-3682 and the `data-logview` wiring near 4931; line 49-50 for the remembered view), `factotum/web/app.css`
- Test: `tests/test_usage_page.py`

**Interfaces:**
- Consumes: `GET /api/usage?days=N` as Task 1.4 defines it.
- Produces: a fifth Log view, key `usage`, label "Usage"; `usageHtml(u)` (a pure function of the route's answer); `usageDays` (7 or 30) with a two-button switch `[data-usagedays]`; `loadUsage()`.

What the view shows, in this order:
1. One line: `Today $0.84 · last 7 days $7.10 · 189 runs`.
2. A strip of one bar per day (plain elements whose height is the day's share of the largest day; the day and its figure in the `title`).
3. A table: Feature · Runs · Failed · Tokens in · Tokens out · At API prices · Time. A feature with `untracked` rows shows `—` for tokens when every row is untracked, else the sum followed by `+`.
4. Exactly this note: `What these runs would cost at API prices. On a subscription it is not a bill, and Claude does not report how much of the plan's limit a run used.` and, when `complete_since` falls inside the window, `Tokens are recorded from <day>; earlier runs show their cost only.`
5. Empty state: `No Claude runs in this window.`

Also: `RUN_NAMES` gains `ripple`, `filing`, `check`, `'aloud-turn': 'review aloud'`; the Runs table gains a Tokens column (input + output, blank when null).

- [ ] **Step 1: Write the failing tests.** Follow `tests/test_review_page.py` for cutting a function out of `app.js` and running it in node with stubs (`esc`, `logWhen`):
  - `test_usage_html_draws_the_features_the_total_and_the_note`: given a summary with two features and `complete_since` inside the window, the HTML contains both feature names in cost order, `$0.25`, the exact note sentence, and "Tokens are recorded from".
  - `test_usage_html_shows_a_dash_for_tokens_nobody_recorded`: a feature whose rows are all untracked shows `—` and no `NaN` anywhere.
  - `test_usage_html_with_nothing_says_so`: `No Claude runs in this window.`
  - `test_the_log_offers_usage_and_remembers_it`: source pins: the views list contains `['usage', 'Usage'`, the remembered-view whitelist includes `'usage'`, `'/api/usage?days='` appears exactly once.
  - Extend the forbidden-words test's page strings only if it reads `app.js` strings by list (check `tests/test_stage4_agent.py`).

- [ ] **Step 2: Run** `pytest tests/test_usage_page.py -q`. Expected: FAIL, the function is not found.

- [ ] **Step 3: Implement.** `usageHtml` builds a string from its argument only. Money is `$` with two decimals (four below one cent). Token counts use `k` and `M` above 9,999. The view loads on first show and when the days switch changes; the "Hide routine runs" tick box is not drawn on it. Nothing on this view is a control inside `#panel` that must survive `render()` (no text box).

- [ ] **Step 4: Run** the page tests, `node --check factotum/web/app.js`, then the suite. Expected: PASS.

- [ ] **Step 5: Look at it.** On a database copy, serve the worktree on port 8751 with `--no-scheduler` (start it on its own line, record the PID), open `/log`, choose Usage, and take screenshots at 1280×900 and 390×844, light and dark, for 7 and 30 days. The table must not make the phone scroll sideways. Stop the server by PID. Report what you saw.

- [ ] **Step 6: Commit.**

### Task 1.6: The documents

**Files:**
- Modify: `SPEC.md` (§13, and §9 where the Log is described), `CLAUDE.md` (the phase paragraph, one "Where things live" row, conventions), `docs/SETUP.md` only if a step changed.

- [ ] **Step 1: SPEC §13** says what a run records now, what the Usage view shows, that the figure is at API prices and not a bill, and that Settings does not show a 7-day cost (it never did; `/api/stats` stays).
- [ ] **Step 2: CLAUDE.md**: the phase paragraph gains one sentence; a row for `factotum/usage.py`, `runner.Usage`, `db.log_run`, `usageHtml`; and these conventions, dated 2026-11-21:
  - A new Claude run kind passes `usage=res.usage` to `log_run` and gets its line in `usage.FEATURES`; Usage counts only rows with `claude = 1`, so a wrapper row may share a name.
  - A recording's retry logs each attempt's own cost; never a running total.
  - `total_cost_usd` is what a run would cost at API prices; say so wherever it is shown.
- [ ] **Step 3:** Run the suite (documentation tests read these files). Commit.

**After stage 1 the lead checks the view in a browser on a copy, backs up the live database, merges, restarts when no Claude run is in flight, and tells the owner what the first week's figures say.**

---

## What follows this plan

Stages 2 to 5 of the design (read aloud; listening; sentences; the phone), each as its own plan written once stage 0's measurements are in. Their names and seams are fixed by the design (sections 5 and 7): the driver `aloud`, the origins `said` and `assistant`, `factotum/aloud/session.py` and `match.py`, `factotum/speech/` with `Ear.hear` and `Voice.speak` behind a worker process, the routes under `/api/aloud/`, `review_edit`, the run kind `aloud-turn`, the tables `aloud_sessions` and `aloud_turns`.
