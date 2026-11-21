# Review aloud, part 2 (stage 2: read aloud): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** With Review aloud switched on and started by a tap, the Review page reads each item that comes in front from the server's own sentences, in a voice the owner picks in Settings; he answers by tapping, and any tap on a control stops the voice at once.

**Architecture:** A speech worker (one file, run by path under the speech environment's own Python, JSON lines over stdio) makes WAV audio with Kokoro; the API starts it through a client class, keeps made clips in memory by a content hash, and records one live Review aloud session in `aloud_sessions`. The page keeps a small controller outside `#panel` (a bar and one `<audio>` element) fed by two hooks in Review's existing single path. The tray learns two origins and the pass one driver, and the bounds on direct writes fail closed.

**Tech Stack:** Python 3.12, FastAPI, SQLite, plain JS (one script, no build step), pytest, node for page tests. The speech environment (not Factotum's venv): `kokoro-onnx` 0.6.1, `onnxruntime-gpu` 1.26.0, numpy.

**Spec:** `docs/superpowers/specs/2026-11-20-review-aloud-design.md` (stage 2 is section 10 item 2, built from sections 5, 6, 7.1 to 7.3, 8 and 9) and the measurements `docs/superpowers/research/2026-11-20-review-aloud/speech.md`. Where the owner's brief for this stage differs from the design it wins: no microphone, no recogniser, no Claude process; `af_heart` is the default voice; Settings gets a voice picker that lists every voice the installed model ships, with a Play button.

## Global Constraints

- Work in `/home/robert/factotum/.worktrees/spoken-review` on branch `review-aloud`. `/home/robert/factotum` is the owner's live system: read only. The lead merges and deploys.
- Tests: `cd /home/robert/factotum/.worktrees/spoken-review && /home/robert/factotum/.venv/bin/pytest -q` (1,814 pass at `1c6b203`). Green before every commit. Never weaken or delete a test to get green; a test that pins behaviour this plan changes is changed in the same commit and named in the report.
- Commit message: one long plain sentence saying what changed and why, a blank line, `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>`. `git add` files by name; never `-A`, never stash, never push.
- Never touch the running service or `/home/robert/factotum/data/factotum.db`. A database to try things on is a copy made with Python's `sqlite3` backup API from `file:/home/robert/factotum/data/factotum.db?mode=ro`. Never read `.env`. No `claude` run of any kind. End a server you started by its recorded PID (start it on its own line, not after `cd … &&`); never `pkill -f`.
- The suite never needs a GPU, a speech package, a network or an audio device. The worker is exercised through its own `silent` engine under `sys.executable`; the page controller is cut out of `app.js` and run in node with stubs, as `tests/test_review_page.py` and `tests/test_usage_page.py` do.
- `factotum/speech/worker.py` runs under a different Python that has the speech packages and none of Factotum's: it imports only the standard library at its top (speech packages inside functions) and never `factotum.*`. It is run as `<speech python> -I <repo>/factotum/speech/worker.py …`.
- No path of this machine in code. The one default is `~/.local/share/factotum-speech` (venv at `venv/`, Kokoro files at `models/kokoro/`), expanded with `Path.expanduser`; config keys override it.
- The feature is "Review aloud" on the page and `aloud` in code, never "voice" for the feature (a voice is a Plaud recording here); Kokoro's speaker is the "reading voice". "Blocked" and "dependency" appear in nothing read or heard.
- Every word spoken about a task is the server's (`spoken` on the pass View, through `review_mcp.speakable`). The page sends item keys and fixed-sentence names, never text to speak.
- Every Settings key gets every whitelist line (CLAUDE.md "Settings-tab keys are a whitelist"); file-only keys keep their literal default in code and the same value in `config/factotum.example.yaml`, `config/factotum.starter.yaml` and `tests/fixtures/factotum.fixture.yaml`.
- A route that writes is a plain `def`, takes `commit_lock`, starts with `db.begin_write`, rolls back on any exception it does not answer, and never holds the lock while the worker speaks or a clip is awaited. `/api` never answers 401, 403 or a redirect.
- After editing `factotum/web/app.js`: `node --check` it, load the page, and take screenshots at 1280×900 and 390×844, light and dark, on a database copy served by `python -m factotum serve --port 8751 --no-scheduler` with `FACTOTUM_DB=<copy>`. Report what you saw.

## Review Focus

1. **A tap that leaves the same item in front** (List, "Show how it would be read", an editor field, the tray) stops the reading at once and does not restart it; a finger scrolling the card (a pointerdown on no control) never stops it. Pinned in Task 8.
2. **The worker dies, hangs or never says ready** (no GPU room, a missing model, killed): the clip answers 503 with one sentence inside its timeout, the bar says it, and the next request starts a fresh worker; the API never waits past the timeout. Pinned in Tasks 5 and 7.
3. **Two pages, one session**: the phone starts while the desktop is reading; the desktop stops within one request or one follow poll and says "Review aloud moved to iPhone", and its late `said` records nothing. Pinned in Tasks 6, 7 and 8.
4. **A card holding someone else's words**: quote marks with full stops inside, an address, a link, a 700-character `say`: split into sentences never inside “…”, every clip through `speakable`, none over the worker's 1,000-character limit. Pinned in Task 7.
5. **A `review` batch that names no hand**: an unknown or missing `applied_by` now counts toward the hourly cap; Create on a suggestion card (which wrote no cause until now) names `page` and stays the owner's, its address still known. Pinned in Task 2.

---

## File structure

| File | Responsibility |
|---|---|
| `factotum/claude/runner.py`, `factotum/chat.py` | Task 1's leftovers |
| `factotum/tray.py`, `review_pass.py`, `mcp_server.py`, `review_mcp.py`, `api.py` (`create_suggestion`) | the origins `said` / `assistant`, the driver `aloud`, `Context.driver`, the fail-closed bounds, the `moved_by` fix |
| `factotum/config.py`, the three YAML files | `review.aloud.enabled`, `speech.voice`, the file-only `speech.*` keys |
| `factotum/speech/__init__.py` (new) | `paths`, `ready`, `worker_command`, `Voice` (the client), `SpeechError`, `voice_for`, the `Ear` protocol (declared only) |
| `factotum/speech/worker.py` (new) | the worker: protocol loop, `silent` and `kokoro` engines, WAV writing; standard library at its top |
| `factotum/aloud/__init__.py`, `factotum/aloud/session.py` (new) | the one live session, `said`, readiness, `SAID` (fixed sentences) |
| `factotum/aloud/clips.py` (new) | sentences, clip ids, the clip store and its one making thread |
| `factotum/db.py` | `aloud_sessions` in `SCHEMA` |
| `factotum/api.py` | the `/api/aloud*` routes, `aloud` on `/api/review/pass/now`, ending a live session at start-up |
| `factotum/__main__.py` | `speech-check` |
| `factotum/web/index.html`, `app.js`, `app.css` | the bar, the `<audio>`, the controller, the hooks, Settings controls |
| tests: `test_aloud_origins.py`, `test_speech.py`, `test_speech_worker.py`, `test_aloud_session.py`, `test_aloud_api.py`, `test_aloud_page.py` (new) | below |

---

### Task 1: Five leftovers from part 1

**Files:**
- Modify: `factotum/chat.py:532` (the status line before the retry), `factotum/claude/runner.py` (`usage_of`, `_finish`), `factotum/web/app.js` (`usageHtml`, the `data-l="runs"` cell near line 3747)
- Test: `tests/test_usage.py`, `tests/test_usage_page.py`, `tests/test_phase5.py`

**Interfaces:** Produces: `usage_of(env, model)` returns `known=True` for any dict `env` (a dict without `usage` is zeros, known); `known=False` only for `None`. `_finish` reads `total_cost_usd` through `_num` and `duration_ms` through `_n`.

- [ ] **Step 1: Write the failing tests**

```python
def test_an_envelope_without_usage_is_a_known_zero_and_only_no_envelope_is_unknown():
    assert usage_of({"result": "x", "is_error": True}, "sonnet") == Usage(model="sonnet")
    assert usage_of(None, "haiku") == Usage(model="haiku", known=False)

@pytest.mark.parametrize("cost", [float("inf"), float("nan"), "0.5", -1, None, [1]])
def test_finish_never_raises_on_a_strange_cost_or_duration(cost):
    r = runner._finish(dict(ENV, total_cost_usd=cost, duration_ms="12"), 0, "")
    assert r.ok and r.cost_usd == 0.0 and r.duration_ms == 0
```

Change `test_usage_of_an_envelope_without_usage_is_unknown_with_the_model_asked_for` (line 26) to the new rule and name it in the report. In `tests/test_phase5.py`, beside the lost-session test: a resumed run that fails with `"final message has no JSON object"` and a fresh one that succeeds; collect `on_event`; the only `status` event's text is exactly `"The resumed run failed; starting a fresh one with the thread's history"`. In `tests/test_usage_page.py`: a feature with `runs=1` draws `data-l="run"`, one with `runs=2` draws `data-l="runs"`.

- [ ] **Step 2: Run** the three files. Expected: FAIL on each.
- [ ] **Step 3: Implement.** `known = isinstance(env, dict)` taken before `env` is replaced by `{}`. The status text above, for every failed resume. The cell's label is `run` for exactly one.
- [ ] **Step 4: Run** the files, then the suite. Expected: PASS.
- [ ] **Step 5: Commit.**

### Task 2: Two origins, one driver, bounds that fail closed

**Files:**
- Modify: `factotum/tray.py:33` (`ORIGINS`), `factotum/review_pass.py:38` (`DRIVERS`) and `last_apply` (474-485), `factotum/mcp_server.py` (`Context` 45-87, `SPOKE`/`BY_HAND` 568-569, `_spoken_applies`, `direct_used`, the `source IN (…)` in `known_recipients`), `factotum/review_mcp.py` (every `ctx.source` listed below, `elsewhere` 453-506, the three other `("page", "carry")` tests at 1134, 1230, 1246), `factotum/api.py:603` (`create_suggestion`), `factotum/web/app.js` (`throughClaude`/`saidToClaude` 1692-1693, `movedWhere` 2266, `trayFromWords` 3857, `trayClaude` 3864)
- Test: `tests/test_aloud_origins.py`

**Interfaces:**
- Produces: `tray.ORIGINS = ("page", "carry", "connector", "skill", "said", "assistant")`; `review_pass.DRIVERS = ("page", "connector", "skill", "aloud")`; `last_apply` names `said` too. `mcp_server.SPOKE = ("skill", "connector", "assistant")`, `BY_HAND = {"page", "carry", "said"}`, new `HAND_APPLIED = ("page", "said")`. `Context.driver: str | None = None`, set to `source` in `__post_init__` when not given. `review_mcp.SCREEN = ("page", "carry", "said")`. Page: `const CLAUDE_ORIGINS = ['connector', 'skill', 'assistant'];`.
- In `review_mcp`, **the driver** is what reads or records who walked the pass: `_seen`, every `elsewhere(…)` call, `_arrived(…)`, `said_by(…)`, `review_pass.seen` in `apply`, and `by=` of `begin_or_resume`, `move`, `regroup`, `decide`. **The source** is what writes: `tray.write(…, origin)`, `decide(origin=…)`, `cause["applied_by"]`.
- **Plan's call (fail closed, as design 5.1 scopes it):** `direct_used` counts a `review` batch's rows unless its cause's `applied_by` is in `HAND_APPLIED` (a missing or unknown one counts). `_spoken_applies` treats a `review` batch whose cause is a dict with `applied_by` outside `HAND_APPLIED` as spoken; a batch with no cause at all stays the owner's, because until now only `create_suggestion` wrote one (a tap on Create), and reading those as Claude's would drop real addresses from `known_recipients`. From now on `create_suggestion` passes `cause={"applied_by": "page"}`. `'assistant'` joins the `source IN ('skill', 'connector')` lists of both SQL statements.
- **Plan's call (`_speaking_look`):** it keeps reading `connector` and `skill` only. With `aloud` there, the page would draw "Through Claude" over the owner's own session as soon as `said` writes the driver's `at`. Stage 4 decides whether the assistant counts.
- **The `moved_by` fix:** `review_pass.driver_of(label: str | None) -> str` returns the part before `" · "` (`"page · iPhone"` → `"page"`); `elsewhere` compares `driver_of(v["moved_by"]) == "page"`.

- [ ] **Step 1: Write the failing tests** (build the world as `tests/test_stage3_review_tools.py` does with `ctx_for`, `ok`, `at`; tray entries as `tests/test_tray.py` builds them):
  - `test_the_tray_takes_said_and_assistant_and_refuses_others`: a put of a Keep on Task-1 with origin `"said"` reads back with `meta["origin"] == "said"`; `"assistant"` likewise; `"robot"` raises `ValueError`.
  - `test_the_driver_is_the_source_unless_named`: `Context(c1, cfg, source="connector").driver == "connector"`; `Context(c2, cfg, source="said", driver="aloud").driver == "aloud"`.
  - `test_a_tool_reads_the_driver_and_writes_the_source`: with `source="said", driver="aloud"`, after `review_start` and a `review_decide` keep on the item in front, the tray row's origin is `"said"`, `drivers_json` has `"aloud"` and no `"said"`, and the pass's `moved_by` is `"aloud"`.
  - `test_aloud_is_a_driver`: `review_pass.seen(conn, pid, "aloud", said={"t:1": {}})` then `"t:1" in review_pass.said_by(review_pass.live(conn), "aloud")`.
  - `test_a_review_batch_counts_toward_the_cap_unless_a_hand_applied_it`: five `review` batches of one change each, causes `{"applied_by": "page"}`, `{"applied_by": "said"}`, `{"applied_by": "assistant"}`, `{"staged_by": {"page": 1}}`, `{"applied_by": "robot"}`; `M.direct_used(conn, "2000-01-01") == 3`.
  - `test_create_on_a_card_names_the_page_and_its_address_stays_known`: `POST /api/review/suggestions/<mail card>/create`; the batch's cause has `applied_by == "page"`, `direct_used == 0`, the sender is in `known_recipients`.
  - `test_an_unknown_applier_of_a_tray_claude_staged_is_not_trusted`: as `test_an_address_stays_known_when_the_owner_tapped_apply…` (line 1233) but `cause={"applied_by": "robot"}`: the address is not known.
  - `test_elsewhere_hears_a_move_made_on_a_named_device`: the driver saw the cursor on item A; the page moves to B with `by="page · iPhone"`; `elsewhere` returns `SAID["moved_screen"]` with B's name.
  - `test_the_page_counts_the_assistant_as_claude`: source pins in `app.js`: `CLAUDE_ORIGINS` contains `'assistant'` and is used in `throughClaude`, `saidToClaude`, `trayFromWords`, `trayClaude`; `movedWhere` has a branch for `/^aloud/` returning `'by Review aloud'`.
- [ ] **Step 2: Run** `pytest tests/test_aloud_origins.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** as the Interfaces say. `SCREEN` replaces the four `("page", "carry")` tuples in `review_mcp`.
- [ ] **Step 4: Run** the file, `node --check factotum/web/app.js`, then the suite (`tests/test_stage3_review_tools.py` must pass unchanged). Expected: PASS.
- [ ] **Step 5: Commit.**

### Task 3: The configuration and where speech lives

**Files:**
- Modify: `factotum/config.py` (`SETTINGS_KEYS`, `DEFAULTS`, `setting_problem`), `config/factotum.example.yaml`, `config/factotum.starter.yaml`, `tests/fixtures/factotum.fixture.yaml`
- Create: `factotum/speech/__init__.py`
- Test: `tests/test_speech.py`

**Interfaces:**
- Produces in `config`: Settings keys `review.aloud.enabled` (default `False`; absent means off; in neither `PAID_SWITCHES` nor `ON_WHEN_NEW`) and `speech.voice` (default `"af_heart"`, checked by `VOICE_RE = re.compile(r"[a-z]{1,3}_[a-z0-9]{1,30}")` in `setting_problem`, since its choices come from the worker and cannot be a `CHOICES` tuple). File-only keys with these literal defaults: `speech.home: ""`, `speech.python: ""`, `speech.models: ""` (empty means the default below), `speech.device: auto` (`auto | gpu | cpu`), `speech.cpu_threads: 6`, `speech.idle_s: 300`. YAML: `review: { …, aloud: { enabled: false } }` and a `speech:` block whose comments say what each key does and that the venv is set up by hand (SETUP §23).
- Produces in `factotum/speech/__init__.py`:
  ```python
  HOME = "~/.local/share/factotum-speech"
  WORKER = Path(__file__).with_name("worker.py")
  MODEL_FILES = {"fp32": "kokoro-v1.0.onnx", "int8": "kokoro-v1.0.int8.onnx", "voices": "voices-v1.0.bin"}
  def paths(cfg: dict) -> dict[str, Path]          # {"home", "python", "kokoro"}: home/venv/bin/python, home/models/kokoro unless a key names them
  def ready(cfg: dict) -> str | None               # one sentence for Settings, or None; reads the file system only
  def worker_command(cfg: dict, engine: str = "kokoro") -> list[str]
  class Ear(Protocol):                             # declared for stage 3; nothing implements it here
      def hear(self, pcm16: bytes, rate: int, hints: list[str]) -> tuple[str, dict]: ...
  ```
- **Plan's call, the sentences** (exact): `"Speech is not installed: there is no Python at {python} (docs/SETUP.md §23)."` and `"The reading voice's model is missing: {path} (docs/SETUP.md §23)."` (the voices file, or the fp32 file when neither model file exists).

- [ ] **Step 1: Write the failing tests**

```python
def test_speech_lives_under_the_users_home_unless_a_key_says_otherwise(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    p = speech.paths({})
    h = tmp_path / ".local/share/factotum-speech"
    assert p == {"home": h, "python": h / "venv/bin/python", "kokoro": h / "models/kokoro"}
    q = speech.paths({"speech": {"home": str(tmp_path / "s"), "python": "/opt/py/bin/python3"}})
    assert q["python"] == Path("/opt/py/bin/python3") and q["kokoro"] == tmp_path / "s/models/kokoro"

def test_ready_says_what_is_missing(tmp_path):
    cfg = {"speech": {"home": str(tmp_path)}}
    assert speech.ready(cfg) == f"Speech is not installed: there is no Python at {tmp_path}/venv/bin/python (docs/SETUP.md §23)."
    py = tmp_path / "venv/bin/python"; py.parent.mkdir(parents=True); py.write_text(""); py.chmod(0o755)
    assert speech.ready(cfg).startswith("The reading voice's model is missing: ")
    k = tmp_path / "models/kokoro"; k.mkdir(parents=True)
    for f in ("kokoro-v1.0.int8.onnx", "voices-v1.0.bin"): (k / f).write_bytes(b"x")
    assert speech.ready(cfg) is None

def test_the_worker_runs_by_path_isolated(tmp_path):
    cmd = speech.worker_command({"speech": {"home": str(tmp_path), "device": "cpu", "cpu_threads": 4}})
    assert cmd == [str(tmp_path / "venv/bin/python"), "-I", str(speech.WORKER), "--engine", "kokoro",
                   "--models", str(tmp_path / "models/kokoro"), "--device", "cpu", "--threads", "4"]
```

Plus `test_the_two_aloud_settings_keys` in the style of `tests/test_recommend.py:395`: both in `SETTINGS_KEYS`, defaults `False` and `"af_heart"`, in neither switch tuple, the same value in all three YAML files; `setting_problem("speech.voice", "bf_emma") is None`, `setting_problem("speech.voice", "../x")` is a sentence.

- [ ] **Step 2: Run.** Expected: FAIL, `No module named 'factotum.speech'`.
- [ ] **Step 3: Implement.** The code reads `C.value(cfg, "review.aloud.enabled")` and `C.value(cfg, "speech.voice")`, never `C.get(…, default)` (`tests/test_stage3.py::_code_defaults`). The Settings controls come in Task 9.
- [ ] **Step 4: Run** the file and the suite. **Step 5: Commit.**

### Task 4: The speech worker

**Files:**
- Create: `factotum/speech/worker.py`
- Test: `tests/test_speech_worker.py`

**Interfaces (Plan's call, the protocol):**
- Command line: `worker.py --engine kokoro|silent [--models DIR] [--device auto|gpu|cpu] [--threads N]`.
- First line on stdout: `{"ready": true, "engine": "kokoro", "device": "gpu", "model": "fp32", "voices": [...], "load_ms": 1430}`; or `{"ready": false, "error": "<one line>"}` and exit 2.
- Then one JSON request per stdin line, one answer per stdout line, in order:
  - `{"id": 7, "op": "speak", "text": "…", "voice": "af_heart"}` → `{"id": 7, "ok": true, "wav": "<base64 WAV, PCM16 mono 24 kHz>", "seconds": 6.1, "ms": 170}`
  - `{"id": 8, "op": "voices"}` → `{"id": 8, "ok": true, "voices": [...]}`
  - `{"id": 9, "op": "quit"}` → `{"id": 9, "ok": true}`, then exit 0. End of stdin also exits 0.
  - Errors: `{"id": <id or null>, "ok": false, "error": "…"}` for `"not JSON"`, `"unknown op <op>"`, `"unknown voice <voice>"`, `"no text"`, `"text over 1000 characters"`, and any engine exception as its one-line message. The worker lives on after an error.
- stdout carries protocol lines only; everything else goes to stderr. onnxruntime's log level is set to errors.
- Python inside: `serve(engine, inp, out) -> int`, `wav(pcm16: bytes, rate: int) -> bytes` (the `wave` module), `class Silent` (voices `["af_heart", "am_michael", "bf_emma"]`; 0.06 s of zeros per word at 24 kHz), `load_kokoro(models: str, device: str, threads: int)`; an engine has `.info: dict`, `.voices() -> list[str]`, `.speak(text, voice) -> tuple[bytes, int]`.
- **Plan's call, the engine (from speech.md):** `auto` uses the GPU when `onnxruntime.get_available_providers()` holds `CUDAExecutionProvider`: `preload_dlls()`, then `kokoro-v1.0.onnx` on `["CUDAExecutionProvider", "CPUExecutionProvider"]`; if that session fails, or `cpu`, `kokoro-v1.0.int8.onnx` on the CPU with `intra_op_num_threads = threads`. `Kokoro.from_session(sess, voices_path)`; voices from `get_voices()`, all of them (54 in v1.0); every text is English, so `lang` is `"en-gb"` for a voice starting with `b`, else `"en-us"`. Float audio is clipped to ±1 and written as PCM16. No MP3 in this stage (the clips stay on this machine; stage 5 may add it for the phone).
- **Kokoro reads a closing question as a statement** (speech.md §7). Plan's call: stage 2 changes nothing about it (Kokoro offers no intonation control, and the owner judges the voice in this stage); the Settings sample ends with a question so he hears it.

- [ ] **Step 1: Write the failing tests.** Run the worker as `[sys.executable, "-I", str(WORKER), "--engine", "silent"]` with `cwd=tmp_path`:
  - `test_the_worker_says_ready_with_its_voices`: first line `ready is True`, `engine == "silent"`, `"af_heart" in voices`.
  - `test_speak_answers_a_wav`: the base64 decodes to bytes starting `b"RIFF"`; `wave.open` on them: 1 channel, sample width 2, 24000 Hz; `seconds > 0`.
  - `test_errors_name_the_request_and_the_worker_lives_on`: `{"id": 2, …, "voice": "zz_none"}` answers `{"id": 2, "ok": False, "error": "unknown voice zz_none"}`; the line `not json` answers `{"id": None, "ok": False, "error": "not JSON"}`; a text of 1,001 characters answers `"text over 1000 characters"`; then a good speak still answers `ok`; `quit` answers `{"id": …, "ok": True}` and the process exits 0 within 5 s.
  - `test_stdout_holds_protocol_lines_only`: every stdout line of the session above parses as JSON.
  - `test_the_worker_imports_only_the_standard_library_at_its_top`: the module-level `import` / `from` names of `worker.py` (by `ast`) are a subset of `{"argparse", "base64", "io", "json", "os", "sys", "time", "wave"}` and no name starts with `factotum`.
  - `test_a_kokoro_that_cannot_load_says_why`: `--engine kokoro --models <empty tmp dir>` under `sys.executable` prints `{"ready": false, …}` with a non-empty `error` and exits 2 (Factotum's venv has no `kokoro_onnx`).
- [ ] **Step 2: Run** `pytest tests/test_speech_worker.py -q`. Expected: FAIL (no file).
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the file and the suite. Expected: PASS. (The real engine is checked once, by `speech-check` in Task 5.)
- [ ] **Step 5: Commit.**

### Task 5: The client, and `speech-check`

**Files:**
- Modify: `factotum/speech/__init__.py`, `factotum/__main__.py` (a `speech-check` parser and branch beside `claude-check`)
- Test: `tests/test_speech.py`

**Interfaces:**
- Consumes: Task 3's `worker_command`, `ready`; Task 4's protocol.
- Produces:
  ```python
  class SpeechError(Exception): ...
  class Voice:
      def __init__(self, cmd: list[str], *, idle_s: float = 300, start_timeout_s: float = 60, call_timeout_s: float = 30): ...
      started: int                      # workers started so far
      last_error: str | None
      @property
      def running(self) -> bool: ...
      def warm(self) -> dict            # starts the worker if none runs; its ready line
      def speak(self, text: str, voice: str) -> bytes   # WAV bytes
      def voices(self) -> list[str]
      def stop(self) -> None            # quit, then kill after 3 s
  def voice_for(cfg: dict) -> Voice     # Voice(worker_command(cfg), idle_s=C.get(cfg, "speech.idle_s", 300))
  ```
- Behaviour: one lock serialises calls; a reader thread puts stdout lines on a queue so every wait has a deadline; another keeps the last 20 stderr lines. A call that finds no live worker starts one (so a dead worker is replaced by the next call, once). A timeout kills the worker and raises `SpeechError("the reading voice took longer than 30 s")`; a worker that ends raises `SpeechError` with its last stderr line; a `ready: false` raises its `error`. `last_error` keeps the newest message, cleared by a success. After `idle_s` without a call the worker is stopped (a `threading.Timer` reset after each call).
- **Plan's call, the worker's environment:** only `PATH`, `HOME`, `LANG=C.UTF-8`, `HF_HUB_OFFLINE=1`, `HF_HUB_DISABLE_TELEMETRY=1`: the service's secrets never reach it. No `LD_LIBRARY_PATH` in this stage: `onnxruntime.preload_dlls()` finds the CUDA wheels itself (speech.md §5); stage 3's recogniser may need it.
- **Plan's call, `speech-check` prints** (exit 0), or the `ready()` sentence or the `SpeechError` (exit 1):
  ```
  speech: <python>
  models: <kokoro dir>
  worker: ready in 1.4 s · gpu · fp32 · 54 voices
  reading voice af_heart: 12 words in 0.17 s, 6.1 s of audio
  ```
  It does not download anything; SETUP §23 says where the files come from.

- [ ] **Step 1: Write the failing tests** with `SILENT = [sys.executable, "-I", str(speech.WORKER), "--engine", "silent"]`:
  - `test_speak_starts_one_worker_and_answers_wav`: two speaks answer `RIFF…` bytes, `started == 1`, `running`; `stop()` leaves `not running`.
  - `test_voices_come_from_the_worker`: `Voice(SILENT).voices() == ["af_heart", "am_michael", "bf_emma"]`.
  - `test_an_unknown_voice_is_a_speech_error_and_the_worker_lives_on`: `SpeechError` naming `zz_none`; the next speak succeeds with `started == 1`.
  - `test_a_dead_worker_is_replaced_on_the_next_call`: kill the process; the next speak succeeds, `started == 2`.
  - `test_a_worker_that_never_says_ready_fails_in_time`: `Voice([sys.executable, "-c", "import time; time.sleep(30)"], start_timeout_s=0.5)`; `warm()` raises `SpeechError` in under 3 s.
  - `test_a_worker_that_cannot_load_says_why`: a `-c` script printing `{"ready": false, "error": "no model here"}`; `SpeechError("no model here")` and `last_error == "no model here"`.
  - `test_the_worker_stops_when_idle`: `idle_s=0.3`; after one speak, `running` turns False within 3 s.
  - `test_the_worker_gets_no_secrets`: with `monkeypatch.setenv("NOTION_TOKEN", "x")`, a `-c` worker that prints `{"ready": true, "voices": sorted(os.environ)}`: `"NOTION_TOKEN" not in voices()` and `"HF_HUB_OFFLINE" in voices()`.
  - `test_speech_check_says_ready_or_why`: with `speech.voice_for` monkeypatched to `Voice(SILENT)` and `speech.ready` to `None`, `main(["speech-check"]) == 0` and the output holds `"worker: ready in"` and `"reading voice af_heart:"`; with `ready` returning a sentence, exit 1 and the sentence printed.
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.** **Step 4: Run** the file and the suite.
- [ ] **Step 5 (real speech, skip in the suite):** `python -m factotum speech-check` from the worktree with `FACTOTUM_DB=<copy>`; paste its four lines into the report.
- [ ] **Step 6: Commit.**

### Task 6: The session

**Files:**
- Modify: `factotum/db.py` (`SCHEMA`)
- Create: `factotum/aloud/__init__.py` (empty), `factotum/aloud/session.py`
- Modify: `tests/test_stage4_agent.py` (the forbidden-words test reads `session.SAID`)
- Test: `tests/test_aloud_session.py`

**Interfaces:**
- Produces, the table (no migration: `SCHEMA` creates it; stage 3 adds the pending question and the open turn as `MIGRATIONS` columns; `aloud_turns` is stage 3's):
  ```sql
  CREATE TABLE IF NOT EXISTS aloud_sessions (        -- one Review aloud session (factotum/aloud/session.py)
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL, device TEXT, pass_id INTEGER,
    last_at TEXT NOT NULL,                           -- its last start, speak or said: a session quiet for STALE_S is over
    items_read INTEGER NOT NULL DEFAULT 0,           -- items whose own sentence was heard to the end
    ended_at TEXT, end_why TEXT                      -- stopped | left | closed | idle | taken_over | restart
  );
  CREATE UNIQUE INDEX IF NOT EXISTS idx_aloud_live ON aloud_sessions((ended_at IS NULL)) WHERE ended_at IS NULL;
  ```
- Produces in `session.py` (nothing commits; every write starts with `db.begin_write`):
  ```python
  STALE_S = 1800
  PAGE_WHY = ("stopped", "left", "closed")                 # what a page may say when it stops (idle and the rest are the server's)
  SAID = {"paused": "Review aloud paused. Tap Resume to go on.",
          "sample": "This is how Review aloud will read your tasks. Keep it, mark it done, or later?"}
  class NotLive(Exception):                                  # .why: the row's end_why, or "unknown"; .live: live(conn)
  def ready(cfg: dict) -> str | None        # "Review aloud is off: switch it on in Settings → Review." when off, else speech.ready(cfg)
  def live(conn) -> dict | None             # {"id", "device", "started_at"} of the live row unless its last_at is STALE_S old; reads only
  def start(conn, device: str | None) -> tuple[dict, dict | None]   # (the new session, {"id", "device"} of the one taken over or None)
  def stop(conn, session_id: int, why: str) -> bool
  def touch(conn, session_id: int) -> None   # raises NotLive; moves last_at
  def said(conn, cfg: dict, today: date, session_id: int, key: str) -> bool
  def end_live(conn, why: str) -> int
  ```
- **Plan's calls:** a start ends the live row first: `taken_over` when it was fresh, `idle` when stale (then `took` is None). `start` records the live pass's id. `said` touches, then, when the live pass holds `key` (`review_pass.entry`), calls `review_pass.seen(conn, pass_id, "aloud", said=review_mcp._said_recs(entry))` and adds one to `items_read`; False and nothing recorded otherwise. **"Read out" means the item's `say` was heard to the end, or the owner cut it short by pressing a control** (the lead's ruling, as design 7.2 says "finished or was cut": he pressed something on that very card, so he has seen it). The page reports either once per item; an item that was only queued, or whose reading the page abandoned because another item came in front by itself, is not recorded.

- [ ] **Step 1: Write the failing tests** (a pass begun on the world `tests/test_review_pass.py` builds):
  - `test_one_live_session_and_a_second_start_takes_over`: `a, took = start(conn, "Chrome on Windows")` → `took is None`; `b, took = start(conn, "iPhone")` → `took == {"id": a["id"], "device": "Chrome on Windows"}`; `live(conn)["id"] == b["id"]`; `a`'s `end_why == "taken_over"`.
  - `test_a_session_taken_over_is_refused_with_the_live_one`: `touch(conn, a["id"])` raises `NotLive` with `why == "taken_over"` and `live["device"] == "iPhone"`.
  - `test_stop_ends_only_the_live_session`: `stop(conn, b["id"], "stopped") is True`, again `False`, `live(conn) is None`.
  - `test_a_quiet_session_is_not_live_and_the_next_start_ends_it_idle`: `last_at` set 31 minutes back → `live` is None; `start` → its `end_why == "idle"` and `took is None`.
  - `test_said_records_the_item_for_the_aloud_driver_with_its_suggested_answer`: `said(conn, cfg, today, sid, key) is True`; `review_pass.said_by(review_pass.live(conn), "aloud")[key] == review_mcp._said_recs(review_pass.entry(conn, cfg, today, key))[key]`; `items_read == 1`; `said(…, "t:99999") is False`.
  - `test_end_live_ends_the_live_row`: `end_live(conn, "restart") == 1`, the row's `end_why == "restart"`.
  - `test_ready_says_off_first`: off → the off sentence; on with no speech → `speech.ready`'s sentence.
  - `test_the_fixed_sentences_are_speakable`: `review_mcp.speakable(s) == s` for every `SAID` value.
- [ ] **Step 2: Run.** **Step 3: Implement.** Add `session.SAID.values()` to the texts of `test_nothing_the_user_or_the_agent_reads_says_blocked_or_dependency`. **Step 4: Run** the file and the suite. **Step 5: Commit.**

### Task 7: Clips and the routes

**Files:**
- Create: `factotum/aloud/clips.py`
- Modify: `factotum/api.py` (routes beside `/api/review/pass*`; `aloud` on `/api/review/pass/now`; `create_app` ends a live session; the module docstring's route list)
- Test: `tests/test_aloud_api.py`

**Interfaces:**
- Consumes: `speech.Voice`, `speech.voice_for`, `session.*`, `review_pass.entry`, `review_mcp.speakable`.
- Produces in `clips.py`:
  ```python
  MAX_CHARS = 600
  def sentences(text: str) -> list[str]
  def parts(entry: dict | None) -> list[tuple[str, str]]   # [(part, text)], part "say" | "basis" | "question"
  def clip_id(voice: str, text: str) -> str                # sha256(f"{voice}\n{text}") hex, first 24
  class ClipFailed(Exception): ...
  class Clips:
      def __init__(self, make: Callable[[str, str], bytes], cap: int = 64): ...   # make(text, voice) -> WAV
      def request(self, texts: list[str], voice: str) -> list[str]   # ids, in order; the missing ones queued
      def get(self, clip_id: str, timeout_s: float = 30.0) -> bytes  # KeyError unknown, ClipFailed, TimeoutError
  ```
  `sentences` splits after `.`, `?` or `!` (and a closing `”` or `"`) followed by a space, never inside “…”, never after `Dr.`, `Mr.`, `Mrs.`, `Ms.`, `St.`, `e.g.`, `i.e.`, `vs.`; a piece over `MAX_CHARS` is cut at a word. `parts` takes `entry["spoken"]`'s `say` and `basis` (each through `speakable(…, MAX_CHARS)` then `sentences`) and `question` whole; empty ones are left out. **Plan's call, clip ids and lifetime:** an id is the hash of the voice and the text, so one sentence in one voice is made once and the next item's clips, made ahead, are found by the same id; the store keeps the newest `cap` clips in memory for the process's life (a clip of 15 s is 0.7 MB), made one at a time in request order by one daemon thread; a failed clip is made again when requested again.
- Produces, the routes (bodies are pydantic models; `session_id: int`; every writing route under `commit_lock`, `begin_write` first, rollback on any exception it does not answer; the worker and `Clips.get` are never called under the lock):

| Route | Answer |
|---|---|
| `GET /api/aloud` | `{"enabled", "ready", "why", "voice", "live"}`: `why` is `session.ready(cfg)`, else the voice's `last_error`, else None; `ready` is `why is None`; reads only, no lock |
| `POST /api/aloud/start {device}` | `{"session", "took_over", "voice"}`; 400 `{detail: why}` when not ready; warms the worker on a thread after the commit |
| `POST /api/aloud/stop {session_id, why}` | `{"ended": bool}`; 400 for a `why` outside `PAGE_WHY`; stops the worker on a thread when nothing is live |
| `POST /api/aloud/speak {session_id, key? , say?}` | `{"key", "clips": [{"id", "part", "text"}]}`: exactly one of `key` (an item of the live pass) or `say` (a `SAID` name, part `"said"`); 409 `{detail, why, live}` when the session is not live; 404 a key the pass does not hold; 400 otherwise |
| `GET /api/aloud/audio/{clip_id}` | the WAV, `audio/wav`, `Cache-Control: no-store`; 404 unknown; 503 `{detail}` failed or not made in 30 s |
| `POST /api/aloud/said {session_id, key}` | `{"said": bool}`; 409 as speak |
| `GET /api/aloud/voices` | `{"voices": [...], "voice", "why"}`; asks the worker (starts it); `voices: []` with `why` when speech is not ready or the worker fails; no session needed |
| `POST /api/aloud/sample {voice?}` | `{"clips": [...]}` of `SAID["sample"]` in that voice (else `speech.voice`); 400 when speech is not ready (the switch need not be on, so a voice can be heard before Review aloud is switched on) |

  `app.state.voice` (built with `voice_for(eff_cfg())` on first need; tests assign a `Voice(SILENT)`) and `app.state.clips = Clips(lambda t, v: voice().speak(t, v))`. `GET /api/review/pass/now` gains `"aloud": session.live(conn)`. `create_app` calls `session.end_live(conn, "restart")` and commits after `init_db` (design 6.4; a second `serve` on the same database ends the owner's session too, which CLAUDE.md will say).
- **Plan's call, how the page learns of a takeover or a restart:** every speak and said answers 409 with `why` (`taken_over`, `restart`, `idle`, …) and `live`; the page's follow poll reads `aloud` from `/api/review/pass/now` every 3 s.

- [ ] **Step 1: Write the failing tests**
  - `test_sentences` parametrised: `"Keep it?"` → one; `"A linked task changed. Send the files by Friday."` → two; `"Sahar wrote “Can we meet. Friday?” about it. Keep?"` → `["Sahar wrote “Can we meet. Friday?” about it.", "Keep?"]`; `"Dr. Lee wrote."` → one; 700 characters with no full stop → one piece of at most 600 ending on a whole word; `""` → `[]`.
  - `test_parts_are_speakable_and_in_order`: an entry whose `say` holds `mallory@example.com` and `https://x.test/a` gives parts `["say", …, "basis", "question"]` in that order, no text holds `@` or `http`, none is over 600.
  - `test_get_aloud_says_why_when_off`: `== {"enabled": False, "ready": False, "why": "Review aloud is off: switch it on in Settings → Review.", "voice": "af_heart", "live": None}`; `POST /api/aloud/start` answers 400 with that detail.
  - `test_start_speak_hear_said_stop` (switch on through `PUT /api/settings`, `speech.ready` monkeypatched to None, `app.state.voice = Voice(SILENT)`, a pass begun with `POST /api/review/pass`): the speak of the cursor's key answers parts starting `"say"` and ending `"question"`; every clip's audio is 200 `audio/wav` starting `RIFF`; said answers `{"said": True}`; stop answers `{"ended": True}`; a speak after it answers 409 with `why == "stopped"`.
  - `test_a_second_start_takes_over_and_the_first_page_learns_it`: start with device `"Chrome on Windows"`, then `"iPhone"` (`took_over.device == "Chrome on Windows"`); the first session's speak and said answer 409 with `why == "taken_over"` and `live.device == "iPhone"`; `/api/review/pass/now` answers `aloud.id` of the second.
  - `test_one_sentence_in_one_voice_is_made_once`: two speaks of one key answer the same ids; a counting `make` saw each text once.
  - `test_a_clip_that_cannot_be_made_is_503_and_an_unknown_one_404`: with `speech.voice` set to `"zz_none"` the audio answers 503 whose detail names `zz_none`; `/api/aloud/audio/abc` answers 404.
  - `test_a_hung_worker_answers_503_in_time`: `app.state.voice` a `Voice` over a `-c` worker that says ready then never answers, `call_timeout_s=0.5`: the audio answers 503 within 4 s, its detail is the timeout sentence, and `app.state.voice.running` is False (the hung worker was killed, so the next call starts a fresh one).
  - `test_voices_and_the_sample_need_no_session`: voices equal the silent engine's; the sample answers one clip whose text is `SAID["sample"]`.
  - `test_a_restart_ends_the_live_session`: start, then `create_app` again on the same file: `GET /api/aloud` has `live is None` and the row's `end_why == "restart"`.
- [ ] **Step 2: Run.** **Step 3: Implement.** **Step 4: Run** the file and the suite (`tests/test_review_fixes.py::test_every_write_on_the_shared_connection_in_the_api_takes_commit_lock` must pass). **Step 5: Commit.**

### Task 8: The page reads aloud

**Files:**
- Modify: `factotum/web/index.html` (after `</header>`, outside `<main>`: `<div class="aloud" id="aloud" role="status" hidden></div><audio id="aloud-audio" preload="none"></audio>`), `factotum/web/app.js`, `factotum/web/app.css`
- Test: `tests/test_aloud_page.py`

**Interfaces:**
- Consumes: Task 7's routes and answers exactly.
- Produces (top-level functions in the page's closure, so node tests can cut them out):
  ```js
  const aloud = { state: 'off', session: null, info: null, key: null, queue: [], seq: 0, saidKey: null, blobs: new Map(), lost: '', last: '', idle: null, wake: null };
  // state: 'off' | 'starting' | 'speaking' | 'waiting' | 'paused'   (stage 3 adds listening, hearing, thinking, asking)
  async function aloudInfo()            // GET /api/aloud → aloud.info
  function aloudOn()                    // state !== 'off'
  function aloudStartHtml()             // the "Review aloud" button for navHtml: '' unless info.ready and state is 'off'
  async function aloudStart()           // the tap: unlock the <audio> first (play a silent data: WAV synchronously), then POST start, wake lock, read the item in front
  async function aloudStop(why)         // POST stop (fetch keepalive for 'closed'), audio off, wake lock released, state 'off'
  function aloudFront(key)              // hook 1: a new item came in front
  function aloudPress(e)                // hook 2: the owner pressed
  function aloudHush()                  // audio off, state 'waiting', the item stays what it was
  async function aloudSpeak(key)        // POST speak; queue its clips; play; then make the ahead item's clips and fetch their audio
  async function aloudPlayNext(seq)     // the next clip of the queue, from aloud.blobs or fetched (fetch with redirect 'manual', noteBuild, expired → signedOut)
  function aloudPause(why)              // background, a task page over Review, idle; says SAID 'paused' only for idle
  async function aloudResume()          // a tap: unlock, POST start again if the server ended the session meanwhile, read the item in front
  function aloudLost(live, why)         // not this page's any more: state 'off', aloud.lost = 'Review aloud moved to <device>' or 'Review aloud stopped. Tap to start again.'
  function aloudBarHtml()               // pure, from `aloud` and the clip text the server sent
  function aloudBar()                   // draws #aloud when its html changed; hidden off Review
  ```
- **The two hooks, no second path:** (1) in `wire()`, the line that ends with `rp.drawnAt = Date.now();` (near 4941) also calls `aloudFront(rp.drawn)`; (2) the capture-phase listener becomes `document.addEventListener('pointerdown', e => { pressing = true; aloudPress(e); }, true);`, and a capture-phase `keydown` on Review calls `aloudPress(e)` too. `aloudPress` hushes only while `speaking`, only when the target is inside `button, a, input, select, textarea, label, [data-opt]`, never inside `#aloud`, and before anything else (the settle guard stays in the click handler). A keydown in a text box or a modifier alone does not hush.
- **Plan's calls, the controller:** `aloudInfo()` runs when Review is first drawn (`aloud.info === null`) and in `loadSettings`. `aloudFront` reads only when `rp.view.cursor_key === key` and `rp.view.current.spoken` exists (the checkpoint, the end and a finished pass are silent in this stage). Each play carries `aloud.seq`; an `ended` or `error` of an older seq does nothing. After the last `say` clip of a key ends, or when `aloudPress` hushes a reading of that key before then, `POST /api/aloud/said {session_id, key}`, once per key (`aloud.saidKey`). After the last clip the state is `waiting` (the bar says "Your turn"; stage 3 replaces it with listening). The ahead item is `rp.view.ahead.key`; at most 12 blobs are kept. In `waiting` with no press and no new item for 120 s, `aloudPause('idle')` speaks `say: "paused"` once. `visibilitychange` to hidden and a task page over Review (`ui.page !== null`) pause; coming back stays paused until Resume is tapped (iOS needs the tap). `render()` stops the session with `'left'` when `ui.tab !== 'review'`, and calls `aloudBar()`. `pagehide` stops it with `'closed'`. A 409 from speak or said, or `followCheck` finding `n.aloud` absent or another id (checked before its early return), calls `aloudLost`. A 503 shows "Could not read this item: <detail>" in the bar and goes to `waiting`. The wake lock (`navigator.wakeLock.request('screen')`, inside `try`) is held from start or resume to pause or stop.
- **The bar** (outside `#panel`, one line at 390 px, nothing at the bottom of the phone): a state dot and word (Starting… / Reading / Your turn / Paused), the clip text being read (the server's, cut by CSS), and buttons Read again (in `waiting`), Pause or Resume, and ✕ (Stop). `typingNow()` is not changed. In `onReturn`, a new build waits while `aloudOn()`: `if (typingNow() || trayUnsent() || aloudOn())`. `navHtml` draws `${aloudStartHtml()}` beside the position; `wire()` wires `[data-aloud="start"]`.

- [ ] **Step 1: Write the failing tests** (cut functions as `tests/test_usage_page.py::_fn` does; stub `api`, `fetch`, `rp`, `ui`, `toast`, `render`, `document.getElementById('aloud-audio')` as an object with `play()`, `pause()`, `src`, `onended`, `onerror`, `paused`):
  - `test_an_item_in_front_is_read_in_order_and_said_once`: `aloudFront('t:1')` with three clips `say`, `say`, `question` posts speak with `key: 't:1'`, plays the three in order as each `onended` fires, posts said once with `key: 't:1'` after the second, and ends in `waiting`.
  - `test_a_press_on_a_control_hushes_at_once_and_a_scroll_does_not`: while `speaking`, `aloudPress({target: <button inside .card>})` pauses the audio and sets `waiting`; a target `<div>` with no control leaves `speaking`; a button inside `#aloud` leaves `speaking`; a keydown with `target` an `<input>` leaves `speaking`.
  - `test_a_late_ended_of_a_hushed_clip_plays_nothing`: hush during the first `say` clip (said is posted once, by the hush), then fire the old clip's `onended`; no new `play()` and no second said.
  - `test_a_409_means_another_page_has_it`: speak answers an error with `status 409` and `body {why: 'taken_over', live: {device: 'iPhone'}}`; state `off`, `aloud.lost == 'Review aloud moved to iPhone'`; with `why: 'restart'` it is `'Review aloud stopped. Tap to start again.'`.
  - `test_the_hooks_sit_in_the_one_path`: source pins: the `wire()` line with `rp.drawnAt = Date.now();` contains `aloudFront(rp.drawn)`; `"document.addEventListener('pointerdown', e => { pressing = true; aloudPress(e); }, true);"` is in `JS`; `rvSettles` is not in `aloudPress`; `aloud` is not in `typingNow`; `onReturn` holds `aloudOn()`.
  - `test_the_bar_and_the_audio_live_outside_the_panel`: in `index.html`, `id="aloud"` and `<audio id="aloud-audio"` come before `id="panel"` and outside `<main>`; `aloudBarHtml` for `speaking`, `waiting`, `paused` contains `Reading`, `Your turn`, `Resume` respectively and no `undefined`.
  - `test_the_start_button_is_drawn_only_when_ready`: `aloudStartHtml()` is `''` for `info {ready: false}` and for state `speaking`; with `ready: true` and `off` it holds `data-aloud="start"` and `Review aloud`.
- [ ] **Step 2: Run** `pytest tests/test_aloud_page.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** CSS: `.aloud` one line, `white-space: nowrap; overflow: hidden; text-overflow: ellipsis` on the text; at 390 px the buttons are icons with `aria-label`s and 44 px targets.
- [ ] **Step 4: Run** the file, `node --check factotum/web/app.js`, then the suite.
- [ ] **Step 5: Look at it (real speech, skip in the suite).** Serve a copy on 8751 with `--no-scheduler` (the owner's config names no `speech` keys, so the default home, where speech is installed, is used) and switch the feature on through `PUT /api/settings` on that server. Screenshots of Review at both sizes, light and dark: off with the button, reading, your turn, paused. The card's first line must stay above the fold at 390×844.
- [ ] **Step 6 (real speech, skip in the suite):** in headless Chromium on that server (launch with `--autoplay-policy=no-user-gesture-required`; nobody can hear it, so judge by the `<audio>` element's events): start Review aloud, let three items be read (`playing` then `ended` for each clip, in order), tap Keep in the middle of one (the element pauses within the same task, the next item's first clip reaches `playing`), switch tabs (it stops and the session ends `left`), and report the time from the tap on Keep to `playing` of the next item's first clip.
- [ ] **Step 7: Commit.**

### Task 9: Settings: the switch, the reading voice, Play

**Files:**
- Modify: `factotum/web/app.js` (`renderSettings`, its wiring, `loadSettings`), `factotum/web/app.css`
- Test: `tests/test_aloud_page.py`

**Interfaces:**
- Consumes: `GET /api/aloud`, `GET /api/aloud/voices`, `POST /api/aloud/sample`, the playing of Task 8 (`aloudPlayNext` on a queue of the sample's clips, with no session).
- Produces: under "Review and lifecycle", `f('review.aloud.enabled', 'Review aloud', …, bool('review.aloud.enabled'))` with the sub-line "Review reads each item aloud from a tap on Review aloud; you answer by tapping. Needs the speech extra (docs/SETUP.md §23)." and, when `aloud.info.why`, that sentence under it; then `f('speech.voice', 'Reading voice', …)` holding a `<select id="s-speech.voice" data-key="speech.voice">` from `voiceOptionsHtml(list, cur)` and `<button class="btn small" data-aloud="sample">Play</button>`. `voiceOptionsHtml` is pure: optgroups "American English" (`a…`), "British English" (`b…`), "Other languages" (the rest), each sorted; the current value is selected, and is added first when the list lacks it (as `rippleModels` does). **Plan's call:** the list is asked for when Settings opens, never cached across loads; while it loads, or when speech is not ready, the select holds only the current value.

- [ ] **Step 1: Write the failing tests:** `test_voice_options_group_by_language_and_keep_the_current` (node: `["bf_emma", "af_heart", "jf_alpha", "am_adam"]` with `cur 'af_heart'` → three optgroups in that order, `af_heart` selected; `cur 'zz_old'` → `zz_old` first and selected); `test_settings_has_the_switch_and_the_voice` (source pins for both `f(…)` calls, `data-aloud="sample"`, and that Play's handler posts `/api/aloud/sample` with the select's value).
- [ ] **Step 2: Run.** **Step 3: Implement.** **Step 4: Run**, `node --check`, the suite.
- [ ] **Step 5: Look at it** at both sizes, with speech ready and with `speech.python` pointing nowhere (the sentence shows, Play is disabled). Pressing Play for two voices is part of the stage's one real listen (Task 8 step 6); report it there.
- [ ] **Step 6: Commit.**

### Task 10: The documents

**Files:**
- Modify: `SPEC.md` (§4 `aloud_sessions` and the two origins, §9 Review aloud on the page and in Settings, §13 the fail-closed cap, §15 the origins and the driver), `CLAUDE.md`, `docs/SETUP.md` (new §23)

- [ ] **Step 1: SETUP §23 "Review aloud: the speech extra"**, from speech.md §1 and §8: `python3 -m venv ~/.local/share/factotum-speech/venv`; `pip install kokoro-onnx soundfile numpy`, then `pip uninstall -y onnxruntime && pip install "onnxruntime-gpu[cuda,cudnn]==1.26.0"` for the GPU (1.26.0 is the newest for CUDA 12; without a GPU keep the CPU `onnxruntime`); the three Kokoro files from the kokoro-onnx release `model-files-v1.0` into `models/kokoro/` with their sha256 prefixes from speech.md; the sizes; the config keys; `python -m factotum speech-check` and its four lines; that the worker holds about 1.2 GB of GPU memory while a session is on and gives it back when it ends.
- [ ] **Step 2: CLAUDE.md**: one sentence in the phase paragraph; a "Where things live" row for `factotum/speech/` (`worker.py`, `Voice`, `ready`), `factotum/aloud/` (`session`, `clips`), the routes, `web/app.js` (`aloud`, `aloudFront`, `aloudPress`, `aloudBar`, `voiceOptionsHtml`), the new tests; and these conventions, dated the day they land:
  - `factotum/speech/worker.py` runs under the speech environment's Python: standard library at its top, never `factotum.*`, stdout for protocol lines only (a test reads its imports).
  - The worker gets no secrets: its environment is built by `speech.Voice`, not inherited.
  - A clip id is the hash of the reading voice and the text; the page sends item keys and fixed-sentence names, never words to speak.
  - "Read out" for the `aloud` driver means the item's `say` was heard to the end or the owner cut it short with a press; the page says so once per item (`/api/aloud/said`).
  - A `review` batch counts toward the hourly cap unless `applied_by` is `page` or `said`; a new path that writes a `review` batch names its `applied_by`.
  - A service start ends the live aloud session (`restart`); a second `serve` on the same database does too. The speech worker under the service is not a Claude run: a restart with one running loses nothing but the session.
  - The aloud bar and `<audio>` live outside `#panel`; the session never makes `typingNow()` true; a new item in front reaches it only through `aloudFront` in `wire()`, a press only through `aloudPress` in the capture listeners.
- [ ] **Step 3:** Run the suite (documentation tests read these files). Commit.

**After stage 2 the lead listens on a copy at both sizes, backs up the live database, merges, restarts when no Claude run is in flight, and asks the owner to judge the voice on his phone.**

---

## What follows

Stage 3 (listening) plugs into: the `waiting` state, which becomes `listening` after an item is read; the worker's protocol, which gains a `hear` op (faster-whisper behind the Silero gate, speech.md §8) behind the declared `speech.Ear`, with the environment's `LD_LIBRARY_PATH` if ctranslate2 needs it; `aloud_sessions`, which gains the pending question as `MIGRATIONS` columns, and `aloud_turns`; `POST /api/aloud/say` beside `speak`; matched answers through `review_mcp` with `Context(source="said", driver="aloud")`, already a hand in both bounds; the decide and move routes telling the live session the owner pressed; a spoken Apply with `applied_by: "said"`; the vendored detector. Stage 4 adds the origin `assistant` (already Claude's in both bounds and on the page), the kept-open process, `review_edit` and the run kind `aloud-turn`; stage 5 the phone (MP3 over the tunnel, the earbud option, loudness, a twenty-minute session).
