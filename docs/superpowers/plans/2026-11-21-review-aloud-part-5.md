# Review aloud, part 5 (stage 5: on the phone): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Review aloud ready for the owner's iPhone without having the iPhone: instruments that tell what his sessions did (`aloud-report`), every pause and threshold adjustable from the config file, one-word answers measured through the real detector and the real ear, a warm Claude process and a warm reading voice, an opt-in earbud mode, MP3 clips where the speech environment can make them, a restart that loses nothing and leaves no process behind, a twenty-minute session run by a machine, the phone layout looked at, and a field checklist that turns every remaining assumption into one thing he tries.

**Architecture:** No new path for a decision or a sentence. Server: `factotum/aloud/report.py` (read-only figures from `aloud_turns`, `aloud_sessions`, `runs`; pruning in the nightly `expire` job), `factotum/aloud/tune.py` (the file-only `review.aloud.tune.*` keys, bounded, read by `turns` and delivered to the page through `GET /api/aloud`), `factotum/aloud/keep.py` (a keeper that touches the two speech workers while a session is live and recently active), `Assistant.warm` (spawn only, no turn), the worker's `format` and `speed`, a parent watch in the worker, the shutdown handler stopping both workers. Page: `aloudTune` (the overrides into `ALOUD_EAR`), two per-device switches in browser storage (earbud mode with Media Session keys and the microphone let go while the app speaks; the WebKit audio session type), the microphone's permission state, phone CSS. Tools (by hand, never in the suite): `tools/aloud_words.py`, `tools/aloud_restart.py`, `tools/aloud_soak.py`.

**Tech Stack:** Python 3.12, FastAPI, SQLite, plain JS (one script, no build step), pytest, node for page tests; playwright-core and Chromium for the tools; the speech environment under `~/.local/share/factotum-speech` (Kokoro, faster-whisper, soundfile 0.14 with libsndfile 1.2.2, av 19) for the tools only.

**Spec:** `docs/superpowers/specs/2026-11-20-review-aloud-design.md` §10 item 5 (from §3, §6.2, §6.4, §7.1, §9); research `docs/superpowers/research/2026-11-20-review-aloud/` (`detector.md` §3-4, `speech.md` §2 and §4-7, `kept-open.md`), `docs/superpowers/research/2026-11-19-voice-review-findings.md` §2.2-2.3 and §12 (the phone test), `docs/superpowers/research/2026-11-19-voice-review/04-browser-voice.md` §2.4-2.5, §3.1, §5. The lead's brief for this stage wins over the design where they differ (under "Planner's calls").

## Global Constraints

- Work in `/home/robert/factotum/.worktrees/spoken-review`, branch `review-aloud`, from the branch's head when the plan starts (after `83bd83a` and the small stage-4 commit landing beside it). `/home/robert/factotum` is the live system: read only. The lead merges and deploys.
- The implementer and reviewer rules in this plan's workspace (`.superpowers/sdd/2026-11-21-review-aloud-part-5/implementer-rules.md`, `reviewer-rules.md`: stage 4's, with this plan's path) bind every dispatch. **A `claude` run happens only in the paid check its task names**, through the code under test, on a database COPY made with the backup API, logging to the copy's `runs`, under that check's ceiling; the report quotes those rows (`kind, cost_usd, input_tokens, cache_read_tokens, cache_write_tokens, output_tokens, duration_ms`). The commit message's last line is `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>` (CLAUDE.md's rule).
- Tests: `/home/robert/factotum/.venv/bin/pytest -q`, green before every commit. The suite never needs a GPU, a speech package, a network, an audio device or a `claude` program (`conftest._no_real_speech`, `_no_real_claude`, `tests/fake_claude.py`, the worker's `silent` engine). A tool under `tools/` is run by hand in the step that names it and is never imported by a test.
- **File-only keys** keep their literal default in the code, and `config/factotum.example.yaml`, `config/factotum.starter.yaml` and `tests/fixtures/factotum.fixture.yaml` carry the same value (a test per key group). No new Settings key in this stage; the two per-device switches are browser storage, never `SETTINGS_KEYS`, never saved by `settingsDirty`.
- **The speech worker** (`factotum/speech/worker.py`) imports only the standard library at its top and never `factotum`; stdout carries protocol lines only; it gets no secrets (`speech.worker_env`). Every wait on it is bounded; a kill hits its group.
- **Connections and locks.** Nothing new runs under `commit_lock` or holds a transaction on the API's shared connection; a new thread uses `db.connect(db_file)` of its own, closed in `finally`. No route that writes is `async def`. No GET writes.
- **Words.** A new fixed sentence the owner hears goes in a `SAID` table the forbidden-words test reads; one the owner only reads on the page goes in an `ALOUD_*` table in `app.js`. Plain words, no "blocked", no "dependency", no em dash in anything spoken.
- **The page.** After editing `factotum/web/app.js`: `node --check`, never code after a `//` comment on a line, a page load on a copy, screenshots at 1280×900 and 390×844, light and dark. Timers use `setTimeout` and `performance.now()`, never differences of `Date.now()`. Browser storage is read and written inside `try`. Nothing new at the bottom of the phone (the bar is at the top, outside `#panel`). A new aloud timer or listener is set with the session's token and cleared in `aloudEnd` or `aloudMicClose`.
- **With both per-device switches off and no `review.aloud.tune` in the config, the session behaves exactly as at the start of this stage** (the tests of stages 2 to 4 pass unchanged; a test pins the off path).
- No audio is kept; `aloud_turns.heard` stays at most 300 characters; `aloud-report` prints heard text only for unmatched turns.
- A dev server runs on its own line so `$!` is its PID, is never piped through `tail` / `head`, and is killed by that PID; never `pkill -f`.

## Paid checks (the only Claude runs of this stage)

| Who | What | Turns | Ceiling |
|---|---|---|---|
| Task 4's implementer | first words of a session's first sentence, without and with the warm start, on a copy (two sessions, two typed sentences each) | 4 | $0.30 |
| Task 7's implementer | a real `claude` started warm (no turn written), then the dev server killed: what survives | 0 | $0.05 |
| Task 9's implementer | the twenty-minute soak: four typed sentences and one spoken | 5 | $0.30 |
| The lead, before the deploy | a pass on a fresh copy with the tuned values: sentences after a restart, one after twenty paused minutes | ~5 | $0.30 |

Whole stage: at most $0.95 at API prices (kept-open.md: about $0.05 a process's first turn, half a cent to two cents later). The owner is on a subscription; this is usage, not a bill. Task 7's ceiling covers the one unmeasured fact that a warm start makes no model call.

## Review Focus

1. **The phone's behaviour is assumed, and every assumption must fall back.** Media Session actions with the microphone closed, `getUserMedia` called again outside a tap, `navigator.audioSession.type`, `navigator.permissions.query({name: 'microphone'})` and MP3 in WebKit are unverified on the owner's iPhone. With both per-device switches off and `speech.clip_format: wav`, not one new line may run in a session; with one on, every refusal must land in a state the bar already knows (paused with a sentence that names Resume). The reviewer reads every new branch for its fallback.
2. **Three copies of one number.** A page default lives in `ALOUD_EAR`, `tune.PAGE` and three YAML files, a server default in `turns` and `tune.SERVER`; a bound that lets `negativeSpeechThreshold` reach `positiveSpeechThreshold` throws inside the detector (it validates), and a value that changes after `MicVAD.new` applies only from the next microphone open. Task 5 may move defaults: all five places move together.
3. **A warm process races the first sentence.** A warm start that lands after the first turn started, after a takeover, or after a stop must never leave a process untracked, never store one for a session that is no longer live, and never keep a nonce a newer process replaced; at most one process per service, ever.
4. **Nothing outlives the server.** A dev server killed with SIGKILL takes no Claude process, MCP child or speech worker with it unless each notices (stdin's end, the parent watch); a worker left behind holds 1.2 GB of the GPU the owner shares. The keeper must never start a worker, and its bound (`keep_warm_s + idle_s`) must hold.
5. **The instruments read the live database.** `aloud-report` must not migrate, write or leave `-wal` / `-shm` behind; pruning must never touch a live session's turns or a turn the Usage view's 30-day window counts.

## File structure

| File | Responsibility |
|---|---|
| `factotum/aloud/report.py` (new), `factotum/__main__.py`, `factotum/scheduler.py` | Task 1: the figures, the command, the pruning |
| `factotum/aloud/tune.py` (new), `factotum/aloud/turns.py`, `factotum/api.py`, `factotum/web/app.js`, three YAML | Task 2: the tuning keys and their delivery |
| `factotum/speech/worker.py`, `factotum/speech/__init__.py`, `factotum/aloud/clips.py`, `factotum/api.py`, `factotum/__main__.py` | Task 3: MP3 clips; Task 5: `speed` |
| `factotum/aloud/assistant.py`, `factotum/aloud/keep.py` (new), `factotum/api.py` | Task 4: the warm process and the warm voice |
| `tools/aloud_words.py`, `tools/aloud_words.mjs`, `tools/aloud_words.html` (new) | Task 5: one-word answers measured |
| `factotum/web/app.js`, `app.css` | Task 6: earbud mode and the audio session; Task 8: the phone |
| `factotum/speech/worker.py`, `factotum/api.py`, `deploy/factotum.service`, `tests/fake_claude.py`, `tools/aloud_restart.py` (new) | Task 7: a restart in the middle |
| `tools/aloud_soak.py`, `tools/aloud_soak.mjs` (new) | Task 9: twenty minutes |
| `docs/SETUP.md`, `SPEC.md`, `CLAUDE.md`, `factotum/web/aloud-field.html` (new) | Task 10: the field checklist and the documents |

---

### Task 1: `aloud-report` and pruning

**Files:** Create `factotum/aloud/report.py`, `tests/test_aloud_report.py`. Modify `factotum/__main__.py` (the subcommand, beside `links-check` and `effective` before `init_db`), `factotum/scheduler.py` (`_expire`), the three YAML files.

**Interfaces (Produces):**
```python
KEEP_DAYS = 90                       # file-only review.aloud.turns_keep_days; 0 = never pruned
KEEP_MIN = 31                        # Usage looks back at most 30 days: nothing it counts is pruned
SHOWN = 20                           # sessions listed, newest first
UNMATCHED = ("not_understood", "noise", "claude")   # turns whose heard text is printed (never what = "echo")
HEARD_SHOWN = 40
def keep_days(cfg) -> int            # an int in [KEEP_MIN, 3650] or 0; anything else (a bool, a string, 5) is KEEP_DAYS
def pct(values: list, p: float) -> float | None    # nearest-rank percentile; None for an empty list
def report(conn, *, days: int | None = 30, session: int | None = None, now=None) -> dict
def text(rep: dict) -> str           # the printed lines
def prune(conn, days: int, now=None) -> int        # deletes aloud_turns of ENDED sessions with at < now - days; the caller commits
```
- `report` returns `{"window": {...}, "overall": S, "sessions": [S + {"id", "started_at", "device", "end_why", "items_read", "cost_usd", "cost_unknown"}], "heard": [{"session", "seq", "how", "what", "heard"}]}` where S = `{"turns", "by": {voice, typed, tap}, "how": {...}, "what": {...} (matched only), "rates": {"noise", "echo", "late", "dropped", "heard_not_answer", "asked_again", "claude"} (fractions of turns, 3 decimals), "logprob": {"yes_no": {"n", "min", "p10", "median"}, "closes": {…}} (voice turns matched yes / no; matched done / drop), "speech_ms_matched": {"shortest": [five smallest], "median"}, "ms": {"hear_ms", "act_ms", "first_ms", "claude_ms": {"n", "median", "p90"}}}`. `late` is `what = 'late'`; `heard_not_answer` is `how = 'not_understood'` with no Claude turn; `asked_again` is `how = 'asked' AND what = 'again'`. Cost per session from `runs` (`kind = 'aloud-turn'`, `session = str(id)`), through `usage.COUNTS` (the one predicate); a Claude row with NULL cost counts in `cost_unknown` and prints `+`.
- The command: `python -m factotum aloud-report [--days N] [--session ID] [--json]`. It opens the database with `_open_reading` (never `init_db`), and an unmigrated database (`_not_migrated`) prints `aloud-report reads only and this database is older than this code (<why>); run it on a copy made after a start of this release.` and exits 1. `text` begins with one line naming the window and that dollar figures are at API prices, not a bill. `--json` prints `report`'s dict.
- Pruning: `Scheduler._expire` prunes first (`report.prune(self.conn, report.keep_days(ecfg))` when the days are not 0) and adds `aloud turns pruned N` to its summary when N > 0; the expire part is unchanged, and the job returns a summary when either did something.
- YAML (three files, under `review: aloud:`): `turns_keep_days: 90  # file only. Review aloud's turn records older than this many days are deleted at night (at least 31, so Log → Usage keeps its 30 days; 0 = never)`.

- [ ] **Step 1: Write the failing tests:** `test_report_counts_and_rates` (two sessions of seeded rows: counts by `by` / `how`, `rates["echo"]` for one echo in eight turns is 0.125); `test_percentiles_are_nearest_rank` (`pct([1,2,3,4,5,6,7,8,9,10], 90) == 9`, `pct([], 50) is None`); `test_heard_text_only_for_unmatched` (a matched "keep" never appears in `text`, a `not_understood` "what about the budget" does, an echo does not); `test_cost_per_session` (a NULL-cost Claude row → `cost_unknown == 1`, `+` in the text); `test_the_command_reads_only` (a file database: `main(["aloud-report"])` returns 0, the file's bytes and the absence of `-wal` unchanged; an old schema without `aloud_turns.claude_ms` → exit 1 with the sentence); `test_prune_spares_live_and_recent` (a live session's 100-day-old turn stays, an ended session's 100-day-old turn goes, its 10-day-old one stays); `test_keep_days_bounds` (True, "90", 5, 4000 → 90; 0 → 0; 31 → 31); `test_keep_days_in_the_three_files`; `test_expire_job_prunes` (a tick past 03:30 with an old ended turn → gone, the summary names it).
- [ ] **Step 2: Run.** FAIL (`no module factotum.aloud.report`). **Step 3: Implement.** **Step 4: Run** the file, `tests/test_scheduler*.py`, the suite.
- [ ] **Step 5 (free):** run `aloud-report --days 7` on a copy of the live database; paste the output in the report. **Step 6: Commit.**

### Task 2: The pauses and thresholds in the config file

**Files:** Create `factotum/aloud/tune.py`, `tests/test_aloud_tune.py`. Modify `factotum/aloud/turns.py` (`take`, `_turn`, `_echoed`, `_sure_yes`, the sentence rule), `factotum/aloud/report.py` (`text`: one line of the values in use), `factotum/api.py` (`aloud_state`), `factotum/web/app.js` (`aloudInfo`, new `aloudTune`, `ALOUD_TUNED`), the three YAML files. Tests: `tests/test_aloud_turns.py`, `tests/test_aloud_api.py`, `tests/test_aloud_page.py`.

**Interfaces (Produces):**
```python
# review.aloud.tune.<name>, file only; read when the service starts (a change needs a restart, not a deploy)
SERVER = {"low_logprob": (-1.0, -5.0, 0.0, float), "min_words": (2, 1, 6, int), "echo_guard_ms": (1500, 0, 5000, int)}   # (default, lo, hi, kind)
PAGE = {"min_speech_ms": ("minSpeechMs", 128, 32, 1000, int), "pre_speech_pad_ms": ("preSpeechPadMs", 320, 0, 1600, int),
        "redemption_ms": ("redemptionMs", 1100, 256, 3000, int), "positive_speech_threshold": ("positiveSpeechThreshold", 0.3, 0.05, 0.95, float),
        "negative_speech_threshold": ("negativeSpeechThreshold", 0.25, 0.01, 0.9, float), "short_speech_ms": ("shortSpeechMs", 1500, 0, 5000, int),
        "short_end_ms": ("shortEndMs", 500, 128, 3000, int), "echo_tail_ms": ("echoTailMs", 400, 0, 2000, int)}
def server(cfg, name: str) -> int | float      # the value, or the default for a bool, a string, NaN / inf, a number out of bounds, an int key given 1.5
def page(cfg) -> dict[str, int | float]         # camelCase → value for all eight; a negative threshold >= the positive one makes both their defaults
def in_use(cfg) -> dict[str, tuple]             # name → (value, "file" | "default"), for aloud-report
```
- `turns.LOW_LOGPROB`, `MIN_WORDS`, `ECHO_GUARD_MS` stay as module constants equal to `SERVER`'s defaults (a test), and every comparison reads `tune.server(cfg, …)` with the `cfg` `take` was given: `_sure_yes(by, norm, heard, low)`, `_echoed(norm, after_ms, tail, guard_ms)`, the close asked first, the sentence's word count.
- `GET /api/aloud` gains `"tune": tune.page(ecfg)` (still reads only, starts nothing).
- Page: `const ALOUD_TUNED = ['minSpeechMs', 'preSpeechPadMs', 'redemptionMs', 'positiveSpeechThreshold', 'negativeSpeechThreshold', 'shortSpeechMs', 'shortEndMs', 'echoTailMs'];` and `function aloudTune(t)`: for each name in `ALOUD_TUNED`, `ALOUD_EAR[name] = t[name]` only when `typeof t[name] === 'number' && isFinite(t[name])`; then, when `ALOUD_EAR.negativeSpeechThreshold >= ALOUD_EAR.positiveSpeechThreshold`, both go back to the literal defaults (kept in a frozen copy `ALOUD_EAR0` made beside `ALOUD_EAR`). `aloudInfo` calls it with the answer's `tune`. The detector reads them at `MicVAD.new` (each microphone open) and `aloudFrame` at every frame.
- YAML (three files): `review: aloud: tune: { low_logprob: -1.0, min_words: 2, echo_guard_ms: 1500, min_speech_ms: 128, pre_speech_pad_ms: 320, redemption_ms: 1100, positive_speech_threshold: 0.3, negative_speech_threshold: 0.25, short_speech_ms: 1500, short_end_ms: 500, echo_tail_ms: 400 }` with the example's comment: "file only; the pauses and thresholds of listening (docs/SETUP.md §23, On the phone). A value out of its bounds is the default. Restart the service after a change."

- [ ] **Step 1: Write the failing tests:** `test_defaults_equal_the_code` (`SERVER` defaults == the three `turns` constants; `PAGE` defaults == the numbers in app.js's `const ALOUD_EAR = {…}` line, parsed by regex); `test_three_files_carry_the_defaults`; `test_bounds_fall_back` (True, "x", nan, 1e9, -10, `min_words: 1.5` → default); `test_negative_never_reaches_positive` (0.4 / 0.3 → 0.3 / 0.25); `test_take_reads_the_configured_values` (low_logprob -2.0: a spoken yes heard at -1.5 answers the question; min_words 3: a clear two-word clip is `not_understood`, not a sentence; echo_guard_ms 0: the tail's last words are matched as words); `test_get_aloud_carries_tune`; node `test_tune_overrides_the_ear` (valid values land in the `MicVAD.new` options of the stage-3 fake detector; `"x"`, `NaN` and a negative above the positive leave the defaults); `test_off_path_unchanged` (no `tune` in the answer → `ALOUD_EAR` deep-equals `ALOUD_EAR0`).
- [ ] **Step 2: Run.** **Step 3: Implement.** **Step 4: Run** the files, `node --check`, the suite. **Step 5: Commit.**

### Task 3: Smaller clips (MP3), off by default

**Files:** Modify `factotum/speech/worker.py` (op `speak`: `format`), `factotum/speech/__init__.py` (`Voice.speak`, `FILE_DEFAULTS`, `clip_format`), `factotum/aloud/clips.py` (`clip_id`, the stored format), `factotum/api.py` (`aloud_audio`'s media type), `factotum/__main__.py` (`_speech_check`: one line of sizes), the three YAML files. Tests: `tests/test_speech_worker.py`, `tests/test_speech.py`, `tests/test_aloud_api.py`, `tests/test_aloud_session.py` (clips).

The finding that decides it: the speech environment already has `soundfile` 0.14.0 with libsndfile 1.2.2 (`_soundfile_data/libsndfile_x86_64.so`), and speech.md §2 measured MP3 through it: 50,976 bytes for a 6.1 s sentence against 294,956 as WAV (a sixth), encoded in 32 to 54 ms. No new package. WAV stays the default until the owner's phone plays MP3 (Task 10's checklist).

**Interfaces (Produces):**
```python
# worker.py, request: {"id", "op": "speak", "text", "voice", "format": "wav" | "mp3"}; answer {"id", "ok": true, "wav": b64} as today, or {"id", "ok": true, "mp3": b64}
def encode_mp3(pcm16: bytes, rate: int) -> bytes      # soundfile imported inside: sf.write(buf, int16 array, rate, format="MP3", subtype="MPEG_LAYER_III")
# an unknown format → {"ok": false, "error": "unknown format <x>"}; an encoder that fails → {"ok": false, "error": "mp3 could not be made: <one line>"} (Refused: the worker lives on)
# the silent engine answers mp3 with SILENT_MP3 = b"\xff\xfb\x90\x00" + bytes(413) per started second: plumbing only
FILE_DEFAULTS["clip_format"] = "wav"                  # file-only speech.clip_format: wav | mp3 (anything else wav)
def clip_format(cfg) -> str
class Voice: def speak(self, text: str, voice: str, *, fmt: str = "wav") -> bytes
CLIP_TYPES = {"wav": "audio/wav", "mp3": "audio/mpeg"}      # clips.py
def clip_id(voice: str, fmt: str, text: str) -> str         # the hash covers the format: a clip made as WAV is never served as MP3
```
- `Clips` reads the format when a clip is requested (`clip_format(cfg)` through the clip maker's own config read) and stores it with the clip; `GET /api/aloud/audio/{id}` answers `media_type=CLIP_TYPES[fmt]`. The page needs no change (it plays a blob of the response's type). `SILENT_WAV` (the unlock) stays WAV.
- `speech-check` prints, after the reading voice's line: `clip: <n> KB as WAV, <m> KB as MP3 (<ms> ms to encode)`, or `clip: MP3 could not be made here: <why>`; the latter fails the check only when `speech.clip_format` is `mp3`.
- YAML: `clip_format: wav  # file only. wav | mp3: MP3 is about a sixth of the size over the tunnel; switch it only after the phone has played it (docs/SETUP.md §23, On the phone)`.

- [ ] **Step 1: Write the failing tests:** `test_speak_mp3_silent` (the silent engine's answer has `mp3`, bytes start `ff fb`); `test_unknown_format_is_refused_and_the_worker_lives`; `test_clip_format_bounds` and `test_clip_format_in_the_three_files`; `test_clip_id_covers_the_format`; `test_audio_route_type_follows_the_format` (a fake voice; `speech.clip_format: mp3` → `audio/mpeg`; absent → `audio/wav`); `test_worker_top_imports_only_the_standard_library` still passes.
- [ ] **Step 2: Run.** **Step 3: Implement.** **Step 4: Run.**
- [ ] **Step 5 (free, the real worker):** `speech-check` on the owner's config (read only; no database write); then a scratchpad script makes three real sentences (a twelve-word `say`, the longest `say` of a copy's pass, a one-word confirmation) in both formats and writes `docs/superpowers/research/2026-11-20-review-aloud/clip-size.md`: bytes, seconds of audio, encode ms, and the time to fetch each from a dev server on a copy over loopback. **Step 6: Commit.**

### Task 4: A warm Claude process and a warm reading voice

**Files:** Modify `factotum/aloud/assistant.py` (`Assistant.warm`, `_process`, `WARM_WAIT_S`), `factotum/api.py` (`aloud_start`, `_shutdown`, `app.state.keeper`), `factotum/speech/__init__.py` (`FILE_DEFAULTS["keep_warm_s"]`), the three YAML files. Create `factotum/aloud/keep.py`, `tests/test_aloud_keep.py`. Tests: `tests/test_aloud_assistant.py`, `tests/test_aloud_api.py`.

**Interfaces (Produces):**
```python
WARM_WAIT_S = 5                       # a first turn waits this long for a warm start in flight for its session, then starts its own
def warm(self, session_id: int) -> str | None
    # None: a process for this session now waits (or one already did). Else why not: "busy" (a turn runs), "unavailable"
    # (why_not would refuse, or missing / signed out remembered), "spent", "passed" (the session is not live, or set_nonce_for refused),
    # "start" (start_error). Never raises, writes no runs row and no user line: the prompt still rides on the first turn (aloud_prompted False).
# keep.py
TICK_S = 30
KEEP_WARM_S = 900                     # file-only speech.keep_warm_s: 0 = off; bounds 0 .. session.STALE_S (1800); anything else 900
def keep_warm_s(cfg) -> int
class Keeper:
    def __init__(self, db: str, workers_fn, cfg_fn, *, tick_s: float = TICK_S)   # workers_fn() -> [voice or None, ear or None]
    def begin(self) -> None           # starts the daemon thread when none runs; idempotent
    def tick(self) -> bool            # one look on a connection of its own: False when no session is live (the loop ends)
    def stop(self) -> None            # the thread ends within tick_s; never raises
```
- **The warm start.** `aloud_start`, after its commit and only when `C.value(ecfg, "review.aloud.sentences") is True` and `runner.unavailable_today(conn, date.today())` is None, runs `_aloud_job(lambda: _assistant().warm(s["id"]))`. `warm` takes the same steps `_process` takes for a start (budget left, a fresh nonce on the row, `_start`) and stores the process under the lock only when `_proc is None`, no turn runs, and the session is still live; otherwise it kills what it started. While it runs it holds an `Event` per session; `_process` waits on it up to `WARM_WAIT_S`, then reuses a live process of this session exactly as today (a dead one is replaced as today, with a new nonce). The init is checked at the first turn as today (`KeptOpen` reads and checks an init that arrived between turns before it writes).
- **The warm voice.** `app.state.keeper = keep.Keeper(db_file, lambda: [app.state.voice, app.state.ear], _own_cfg)`; `aloud_start` calls `keeper.begin()`. `tick`: `session.live(conn)`; none → False. When the live row's `last_at` is less than `keep_warm_s` old, `touch()` each worker that exists (`touch` never starts one). So a paused session holds the GPU at most `keep_warm_s + speech.idle_s` (15 + 5 minutes by default) after its last start, reading, `said` or turn, and a session quiet `STALE_S` is over anyway. `_shutdown` calls `keeper.stop()`.
- YAML (three files, under `speech:`): `keep_warm_s: 900  # file only. While a Review aloud session is live and did something in the last this many seconds, its speech workers are kept loaded (0 = off; at most 1800)`.

- [ ] **Step 1: Write the failing tests** (`tests/fake_claude.py`, `FakeClaude`, fake workers with a `touch` counter and a clock): `test_warm_spawns_and_writes_nothing` (one spawn, no stdin line, no `runs` row, a nonce on the row); `test_first_turn_uses_the_warm_process_and_carries_the_prompt` (one spawn in all; the first stdin line starts with `assistant.head(cfg)`); `test_a_turn_waits_for_a_warm_start_in_flight` (a start that takes 1 s → one spawn); `test_a_failed_warm_start_is_silent` (`start_error` → `"start"`, then `begin` starts its own as today); `test_a_dead_warm_process_is_replaced` (killed → a second spawn, a new nonce); `test_warm_refused` (busy, unavailable, spent, a session ended meanwhile → its process killed, nothing stored); `test_start_route_warms_only_with_sentences_on`; `test_keeper_touches_while_live_and_recent`, `test_keeper_lets_go_after_keep_warm_s`, `test_keeper_ends_when_nothing_is_live`, `test_keeper_never_starts_a_worker`, `test_keep_warm_s_bounds_and_three_files`, `test_shutdown_stops_the_keeper`.
- [ ] **Step 2: Run.** **Step 3: Implement.** **Step 4: Run** the files, `tests/test_aloud_say.py`, the suite.
- [ ] **Step 5 (paid check, ceiling $0.30):** a dev server on 8751 over a copy (`review.aloud.enabled` on in the copy's settings), driven by a scratchpad script through the routes: start a session, wait 5 s, type "What does the latest mail on this say?", then "And what is due after it?"; stop; then the same with `Assistant.warm` replaced by `lambda *a: "off"` (the script runs the app in-process with uvicorn so it can do so). Report each turn's `aloud_turns.first_ms` and `claude_ms`, the runs rows, and for the warm session's first turn whether `total_cost_usd` equals the sum of `model_usage_since_last_result` (no model call before the first line). Then, free: with `speech.idle_s: 60` and `keep_warm_s: 120` in the copy's config, pause a session (no requests) 90 s and speak: `voice.started` unchanged; pause 200 s: restarted (the bound held). **Step 6: Commit.**

### Task 5: One-word answers, measured through the real detector and the real ear

**Files:** Modify `factotum/speech/worker.py` (op `speak`: `speed`), `factotum/speech/__init__.py` (`Voice.speak(…, speed=1.0)`). Create `tools/aloud_words.py`, `tools/aloud_words.mjs`, `tools/aloud_words.html`, `docs/superpowers/research/2026-11-20-review-aloud/one-word.md`. Possibly modify (only if Step 6 moves a value): `factotum/web/app.js` `ALOUD_EAR`, `factotum/aloud/tune.py` `PAGE`, the three YAML files. Tests: `tests/test_speech_worker.py`, `tests/test_aloud_tune.py` (unchanged, still pinning the five places).

**Interfaces (Produces):**
```python
# worker.py speak: "speed": a number in [0.5, 2.0], default 1.0 (anything else refused); kokoro's create(text, voice=, speed=); the silent engine's length is divided by it
WORDS = ["done", "keep", "yes", "no", "drop", "undo", "next", "apply", "stop", "later friday"]   # tools/aloud_words.py
VOICES, SPEEDS, GAINS_DB = ["af_heart", "am_michael", "bf_emma"], [0.85, 1.0, 1.2], [0, -12, -24]
# python tools/aloud_words.py --config PATH --out DIR [--quick] [--set name=value,…]   (names from tune.PAGE; exit 1 when a required case fails)
```
- **The clips.** The real reading voice (`speech.voice_for(cfg)`), each word in each voice and speed, resampled to 48 kHz, scaled by each gain, laid on one timeline per voice: 1.0 s before, the word, 2.5 s after, under a noise floor at -60 dBFS (never digital silence). The same timeline carries the cases that must NOT become an answer: 5 s of the floor alone; three cough-length bursts (200 ms of shaped noise with a 20 ms attack at -20 and -10 dBFS); the last 600 ms of a reading-voice sentence at -30 dBFS (the app's own voice coming back). `--quick`: `af_heart`, speed 1.0, gains 0 and -12.
- **The browser.** `tools/aloud_words.mjs` (playwright-core at the path the rules name, the Chromium named there) launches Chromium with `--use-fake-ui-for-media-stream --use-fake-device-for-media-stream --use-file-for-fake-audio-capture=<timeline>.wav%noloop`, serves `tools/aloud_words.html` and the five files of `factotum/web/vendor/vad/0.0.31/` through `page.route` from disk with `aloud.detector.FILES`' media types, and runs the detector with the options Task 2's `tune.page` gives (or `--set`), `model: 'v5'`, the page's `getStream` / `pauseStream` / `resumeStream` shape. The short-answer cut is the page's own: the script cuts `aloudFrame` out of `factotum/web/app.js` by the brace rule of `tests/test_aloud_page.py::_fn` and runs it with stubbed `aloud` and `aloudEndNow`, so the rule measured is the page's, not a copy. Each utterance's start time on the timeline, its frames over the positive threshold, misfires, and its PCM16 (base64) go to a JSON file.
- **The ear.** `tools/aloud_words.py` hears each utterance with the real ear (`speech.ear_for(cfg).hear`) and writes, per case: detected (one utterance whose start falls in the case's window), the words heard, `match.normalise`'s form, `logprob`, `speech_ms`, the clip's length, and whether `match.match` on a Keep-recommended task item takes it.
- **Pass.** Every word, every voice, speeds 0.85 to 1.2, gains 0 and -12 dB: detected as exactly one utterance and heard as the word (normalised). -24 dB is reported, not required. The floor alone: no utterance. A cough: no utterance, or one the ear hears as "" (the server's noise). The app's voice tail: no utterance, or one the server's `_echoed` would take (reported with its `after_ms`). The page never listens while a clip plays (`aloudDeaf`), so the tail case is the only echo the thresholds meet.

- [ ] **Step 1: Write the failing tests:** `test_speak_speed` (silent engine: speed 2.0 gives half the bytes of 1.0; 0.3 and "fast" refused, the worker lives).
- [ ] **Step 2: Run.** **Step 3: Implement** the `speed` field and the three tool files. **Step 4: Run** the file and the suite; `node --check tools/aloud_words.mjs`.
- [ ] **Step 5 (free, by hand):** `--quick` with today's values, then the full run. **Step 6 (tune):** if a required case fails, try `--set` candidates (in this order: `min_speech_ms` 96, then `short_end_ms` 400, then `positive_speech_threshold` 0.25 with the negative 0.2, then `pre_speech_pad_ms` 480) and keep the first set where every required case passes and every must-not case holds; if one moves, change it in all five places (Task 2's tests pin them). Write `one-word.md`: the table per voice, the values tried and kept, what failed and why. **Step 7: Commit** (one commit for the code, one for the research and any moved default).

### Task 6: The earbud option and the audio session (per device, off by default)

**Files:** Modify `factotum/web/app.js` (`aloudMicOpen` (`getStream` / `resumeStream`), `aloudDeaf`, `aloudEars`, `aloudStart`, `aloudOpened`, `aloudPause`, `aloudResume`, `aloudEnd`, `aloudPlayNext`, `aloudListen`, Settings' Review aloud group; new `aloudDevice`, `aloudDeviceSet`, `aloudMediaKeys`, `aloudMediaAction`, `aloudStreamNow`, `aloudMicLetGo`, `aloudSessionType`, `ALOUD_DEVICE`, `ALOUD_MIC.again`). Test: `tests/test_aloud_page.py`.

**What is known, from where.** *From the research (the owner's phone test, findings §12):* with the microphone open no AirPods press reaches the page and iOS shows "Cannot Control Mic with AirPods Pro"; with it closed one, two and three presses arrived as play / pause, next and previous; the microphone opened in 0.4 s the second time in one launch; an `<audio>` element played on silent. *From documentation the plan relies on:* `track.stop()` fires no `ended` event; `navigator.mediaSession.setActionHandler` with `play`, `pause`, `stop`, `nexttrack`, `previoustrack` (Safari 15+); the Audio Session API's `navigator.audioSession.type` with `playback` and `play-and-record` (Safari 16.4+, absent elsewhere); `MicVAD` calls `resumeStream` on every `start()` and builds a new source node from what it returns (detector.md §4). *Assumptions only the phone can confirm (Task 10 lists each):* that `getUserMedia` called again outside a tap, with permission already given in this launch, is allowed; that a press arrives while our `<audio>` plays with the microphone closed in an installed app; that the reopen gap is short enough not to lose a quick answer; that playback is louder with the microphone closed, or with the session type set; that the session type does not deafen capture.

**Interfaces (Produces):**
```js
const ALOUD_DEVICE = { earbud: 'factotum.aloud.earbud', session: 'factotum.aloud.sessiontype' };   // localStorage keys, '1' = on
// Settings → Review, under Review aloud, two checkboxes with ids aloud-dev-earbud / aloud-dev-session (never s-…: the Settings saver never sees them):
//   "Earbud press interrupts (this device)": "The microphone closes while Review aloud speaks, so an earbud press can stop the voice, and the phone plays at full loudness. Listening starts a moment later."
//   "Tell the phone when it speaks and when it listens (this device)": "Try this if the voice is quiet while listening is on."  (drawn only where navigator.audioSession exists)
ALOUD_MIC.again = 'The microphone did not open again: tap Resume to listen.'
function aloudDevice(name)            // true only when localStorage says '1'; false on any error
function aloudDeviceSet(name, on)
function aloudStreamNow()             // the live stream; in earbud mode one that is not live is asked for again (getUserMedia), watched with the session's micTok
function aloudMicLetGo()              // earbud mode only: the stream's tracks stopped, the detector object kept
function aloudMediaKeys(on)           // handlers set (on) or set to null (off); metadata {title: 'Review aloud', artist: 'Factotum'}; playbackState follows speaking
function aloudMediaAction(action)
function aloudSessionType(kind)       // 'speak' → 'playback', 'listen' → 'play-and-record', 'end' → 'auto'; only with its switch on and navigator.audioSession present; in try
```
- **Earbud mode on:** `aloudMicOpen` passes `getStream: aloudStreamNow, resumeStream: aloudStreamNow` (the same stream while it is live, so nothing changes with the mode off); `aloudDeaf` calls `aloudMicLetGo` after pausing the detector when a clip is about to play (`aloudPlayNext`), not while hearing or thinking, where today's half-duplex already holds; `aloudEars` starts the detector through `aloudVadDo`, whose `start()` calls `resumeStream`, so the bound `vadCallMs` covers the reopen. A reopen refused (`NotAllowedError`, `SecurityError`) or failed: `aloudMicClose()`, `aloud.mic = ''`, `aloud.note = ALOUD_MIC.again`, `aloudPause('mic')` (Resume asks inside its tap, as for a lost microphone). The bar may say Listening… during the reopen (0.4 s for a second open in one launch, findings §12); the step's look reports the gap, and Task 10's check 8 asks whether a quick answer is lost in it.
- **Media keys** (only in earbud mode, set in `aloudOpened`, cleared in `aloudEnd` and when the switch goes off): `play` / `pause` / `stop` while speaking → `aloudCut()` then listen (the press that stops the voice; the item counts as read once its own clip was heard); while paused → `aloudResume()` (if the browser refuses audio or the microphone outside a tap, its existing failures say "tap Resume"); while listening → nothing. `nexttrack` → `document.dispatchEvent(new KeyboardEvent('keydown', {key: ']', bubbles: true}))` (Next's key: the capture listener's `aloudPress` and Review's key handler run exactly as for the key); `previoustrack` → `aloudReadFront()` (read the item again). Nothing happens off Review or with no session.
- **Session type** (only with its switch on): `aloudSessionType('speak')` in `aloudPlayNext` before `play()`, `'listen'` in `aloudEars`, `'end'` in `aloudEnd`.

- [ ] **Step 1: Write the failing tests** (node, the stage-3 harness with a fake `navigator.mediaDevices`, `mediaSession`, `audioSession`, `localStorage`): `test_both_switches_off_change_nothing` (a session's calls to `getUserMedia`, `mediaSession.setActionHandler` and `audioSession.type` writes: one, none, none, exactly as before); `test_earbud_lets_the_microphone_go_while_speaking` (tracks stopped before `play()`; after the clip ends and `echoTailMs`, a second `getUserMedia`; listening); `test_a_refused_reopen_pauses_with_the_sentence`; `test_storage_that_throws_is_off`; `test_media_keys` (pause while speaking → the voice stopped and listening; nexttrack → a `]` keydown reaches the capture listener; previoustrack → the item read again; handlers null after `aloudEnd`); `test_session_type_follows_speaking_and_listening` (playback, play-and-record, auto; never written when the switch is off or the API is absent); `test_device_checkboxes_are_not_settings` (their ids are not `s-…`; a change of one leaves `settingsDirty` empty).
- [ ] **Step 2: Run.** **Step 3: Implement.** **Step 4: Run**, `node --check`, the suite, a page load on a copy; Chromium with a fake microphone: earbud mode on, one item read and one answer heard (report the reopen ms between the clip's end and the detector's start). Screenshots of the two checkboxes at both sizes. **Step 5: Commit.**

### Task 7: A restart in the middle

**Files:** Modify `factotum/speech/worker.py` (`watch_parent`, `PARENT_POLL_S`), `factotum/api.py` (`_shutdown`), `deploy/factotum.service`, `tests/fake_claude.py` (mode `serve_mcp`), `factotum/web/app.js` (only if Step 1's page test fails: `aloudClaudeFailed`, `aloudLost`). Create `tools/aloud_restart.py`. Tests: `tests/test_speech_worker.py`, `tests/test_aloud_api.py`, `tests/test_aloud_page.py`, `tests/test_runner_kept.py`.

**What exists (followed, not rebuilt):** a start ends a session the service did not end (`session.end_live(conn, "restart")` in `create_app`); the page's follow reads `/api/review/pass/now` every 3 s and a missing `aloud` is `aloudLost` → "Review aloud stopped. Tap to start again."; the shutdown handler ends the assistant's process; systemd's default `KillMode=control-group` kills every process of the unit, whatever its process group. **What is missing:** the shutdown handler leaves the two speech workers running until systemd kills them; a dev server killed by PID with SIGKILL leaves the workers (own process groups) to notice their stdin's end only between requests, and a worker mid-load does not.

**Interfaces (Produces):**
```python
PARENT_POLL_S = 1.0                   # worker.py
def watch_parent(ppid: int, poll_s: float = PARENT_POLL_S) -> threading.Thread   # daemon; os._exit(0) when os.getppid() != ppid; started first thing in main()
# api._shutdown: keeper.stop(); clips.clear_queue(); voice.stop() and ear.stop(), each on a thread joined at most speech.STOP_GRACE_S + 1 s; the assistant as today. Never raises.
# fake_claude mode "serve_mcp": reads --mcp-config, starts the factotum server's command with its env as its own child (stdin a pipe it keeps), prints the init, then answers turns from "events"
```
- `deploy/factotum.service` gains, under `[Service]`, `KillMode=control-group` (today's default, written out) and `TimeoutStopSec=20`, with a comment: every child (the kept-open `claude`, its MCP server, the two speech workers) dies with the service. The owner's next unit install picks `TimeoutStopSec` up; nothing depends on it before then.
- `tools/aloud_restart.py --copy-of /home/robert/factotum/data/factotum.db --port 8751 [--real-claude]`: makes a copy (backup API) and a config copy whose `claude.binary` is a shim running `tests/fake_claude.py` in mode `serve_mcp` with a reply that says one sentence, waits 20 s, says another; starts the dev server on its own line; Chromium at 390×844 with a fake microphone; starts Review aloud; types a sentence; at the first reply sentence ("Answering"), records the server's descendants (`ps -o pid,pgid,ppid,args`: the shim, the MCP child, the voice and ear workers) and the tray and pass rows; kills the server (round 1 SIGTERM, round 2 SIGKILL); 10 s later lists survivors among the recorded PIDs; restarts the server; within 6 s the bar reads "Review aloud stopped. Tap to start again."; the tray and pass rows equal the recorded ones (the session row's `end_why` is `restart`); Start again reads the item. A table of pass / fail per check; exit 1 on any fail. `--real-claude` (Step 5) uses the owner's `claude` with sentences on, waits for the warm start (Task 4) and kills with SIGKILL before any turn.

- [ ] **Step 1: Write the failing tests:** `test_worker_ends_when_its_parent_goes` (a parent process starts the silent worker and is killed with SIGKILL → the worker is gone within 3 s); `test_shutdown_stops_both_workers` (fake voice and ear record `stop`; a voice whose stop hangs does not hold the shutdown past its bound); node `test_a_restart_mid_reply_says_stopped` (a reply poll that fails with a network error, then a follow answer with `aloud: null` → the bar's lost sentence is "Review aloud stopped. Tap to start again.", not "No reply came in time."); `test_serve_mcp_mode_starts_its_child` (fake_claude with a stub server command: the child runs and ends when stdin closes).
- [ ] **Step 2: Run.** **Step 3: Implement.** **Step 4: Run** the files and the suite; then `tools/aloud_restart.py` (free, fake claude): both rounds pass; paste the table.
- [ ] **Step 5 (paid check, ceiling $0.05):** `--real-claude`, SIGKILL round only: report whether the `claude` process and its MCP child were gone within 10 s, and the copy's `runs` rows (none expected: no turn was written). **Step 6: Commit.**

### Task 8: The phone layout and the microphone's permission

**Files:** Modify `factotum/web/app.js` (`aloudPermission`, `ALOUD_PERM`, `aloudStartHtml`'s title, Settings' Listen for answers line, `aloudInfo`), `factotum/web/app.css` (the phone rules of `.aloud`). Test: `tests/test_aloud_page.py`.

**Interfaces (Produces):**
```js
const ALOUD_PERM = { granted: 'This device lets Review aloud use the microphone.', prompt: 'This device will ask for the microphone when Review aloud starts.', denied: 'This device refused the microphone. Allow it in the browser or the phone settings, then start again.' };
async function aloudPermission()   // navigator.permissions.query({name: 'microphone'}) in try → aloud.perm = 'granted' | 'prompt' | 'denied' | null; its onchange redraws Settings and the start button
```
- Shown under Settings → Listen for answers (`#aloud-perm`, a hint line, empty when `aloud.perm` is null) and as the start button's `title` (beside today's words). Asked from `aloudInfo`, never inside a tap and never before `getUserMedia` in one (it must not delay the tap's request).
- Phone CSS (`@media (max-width: 700px)`): Yes and No at least 44×64 px; the bar's buttons at least 44 px high; the question's line wraps to two lines at most; in `display-mode: standalone` the sticky top accounts for `env(safe-area-inset-top)` once (header and bar); with `body.kb-open` and focus in `#aloud-type` the typed row stays visible (the existing `fitKeyboard` leaves `#aloud` out; check it, change only what the look shows wrong). Nothing at the bottom.
- No sentence about the iPhone asking again at each launch: the research did not establish it (04-browser-voice.md §3.1: "unknown, device test"); it is a field check (Task 10).

- [ ] **Step 1: Write the failing tests:** node `test_permission_line` (granted / prompt / denied / a query that throws → the three sentences and none; never called inside `aloudStart` before `getUserMedia`); `test_phone_rules` (app.css under the phone query: `.aloud .ayes`, `.aloud .ano` with `min-height: 44px`).
- [ ] **Step 2: Run.** **Step 3: Implement.** **Step 4: Run**, `node --check`, the suite.
- [ ] **Step 5 (the look, free):** a copy on 8751; Chromium at 390×844 with `hasTouch`, `isMobile`, device scale 3, and `display-mode: standalone` emulated (CDP `Emulation.setEmulatedMedia` features), light and dark; and at 1280×900. Screenshots, each named in the report with what it shows and whether the card's first line is above the fold: listening; asking with Yes / No (measure both targets); thinking with a tool's status; Answering; the typed row open with the viewport cut to 390×500 (a keyboard's room); paused with the lost-microphone sentence; the stopped bar after a restart; Settings with the permission line in each state (forced through a stubbed `permissions.query`) and Task 6's two checkboxes. Fix what the look shows; safe-area insets cannot be emulated here: read the rules and leave them to Task 10. **Step 6: Commit.**

### Task 9: Twenty minutes, run by a machine

**Files:** Create `tools/aloud_soak.py`, `tools/aloud_soak.mjs`. No product code unless the soak finds a fault (then a separate commit with a failing test first, named in the report).

**Interfaces (Produces):**
```
python tools/aloud_soak.py --copy-of /home/robert/factotum/data/factotum.db --port 8751 --minutes 20 --sentences 5 --out DIR
```
- **The microphone is the tool's.** An init script replaces `navigator.mediaDevices.getUserMedia` with one that returns the stream of a `MediaStreamAudioDestinationNode` on an `AudioContext` of its own; `window.__soak.say(b64wav)` plays a clip into it, `window.__soak.lose()` dispatches `ended` on its tracks, `window.__soak.tracks()` reports their `readyState`. The page's real detector and the server's real ear hear what is said; the tool says a clip only when the bar's state word is Listening… or Yes or no?, so the timeline follows the app. The clips are the reading voice's ("keep", "next", "done", "later friday", "drop", "undo", "yes", "no") and one spoken sentence ("what does the latest mail on this say").
- **Counted from outside the page** (init-script wrappers; the page's closure is never reached into): timers outstanding (`setTimeout` / `setInterval` minus fired and cleared), listeners added minus removed per target kind, `navigator.wakeLock.request` calls and their sentinels' `release` (a stub where headless Chromium has none), the JS heap (CDP `Performance.getMetrics` `JSHeapUsedSize`), the voice's and the ear's RSS (`/proc/<pid>/status` of the dev server's worker children), console errors, and the bar's state word sampled every 500 ms.
- **The timeline** (`--minutes 20`): items answered by matched words for the whole run (about forty items, the pass restarted from the end screen by Read again or Start again as needed; nothing is ever applied); at minute 4, four typed sentences (the typed box) and one spoken (`--sentences 5`, real Claude); at 7, Pause for 70 s (then `tracks()` all `ended`: the microphone let go after a paused minute), Resume; at 10, hidden for 20 s (`visibilityState` overridden and `visibilitychange` dispatched), shown, Resume (a new wake-lock request after the release); at 12, `lose()` (the bar's lost sentence, paused), Resume; at 14, silence for 130 s (Paused, "Review aloud paused. Tap Resume to go on." said once); then answers to the end; Stop.
- **The report** (`DIR/soak.md` and `soak.json`): stuck states (a transient state, starting, hearing or thinking, held more than 30 s; Answering more than 95 s); each check above pass / fail; timers and listeners at start, after Stop, and the difference; heap and the two RSS at start and end; the session's turns from `aloud-report --session <id>` (Task 1) and the copy's runs rows.

- [ ] **Step 1:** write the tool; `node --check tools/aloud_soak.mjs`; a two-minute dry run with `--sentences 0`.
- [ ] **Step 2 (paid check, ceiling $0.30):** the twenty-minute run. Pass: no stuck state; every scheduled check passes; after Stop no more than the baseline's timers and listeners (the page's own pollers excepted, named); the heap within 20 % of the start after a forced GC; the workers' RSS within 15 %. Paste `soak.md`. A fault found: a failing test, the fix, a run again of the part that failed. **Step 3: Commit** (the tool).

### Task 10: The field checklist and the documents

**Files:** Modify `docs/SETUP.md` (§23 gains "On the phone (stage 5)"), `SPEC.md`, `CLAUDE.md`, `factotum/web/app.js` (Settings → Review: one link "What to try on the phone" to `/static/aloud-field.html`). Create `factotum/web/aloud-field.html` (plain HTML, no script, the same checklist, readable at 390 px; served by `/static` behind the sign-in like every page file; not in `api.STAMPED`).

- [ ] **Step 1: The checklist** (SETUP §23 and the page say the same, in this order; each item: what to do, what it should look and sound like, what to switch if not, what to note):
  1. Open the installed app from the Home Screen; Settings → Review: the microphone line (Task 8). *Check:* the browser reports a permission state at all.
  2. Start Review aloud: one prompt for the microphone. Close the app fully (swipe it away), open it, start again. *Check:* asked again or not (the research could not say; note which).
  3. Loudness with listening on and both device switches off, the phone on the counter at cooking distance. *If quiet or from the earpiece:* tick "Tell the phone when it speaks and when it listens", start again, compare; then "Earbud press interrupts" instead, compare. Note which is loudest.
  4. The ringer switch on silent: the voice still plays (the phone test found an `<audio>` element plays on silent).
  5. One-word answers, fan off then on: done, keep, yes, no, drop, undo, next, apply, stop, later Friday, each said once at normal speed after the voice ends. *If a word is missed:* `review.aloud.tune.min_speech_ms` down by 32, or `short_end_ms` down by 100 (restart after editing the file); *if answers are cut or joined:* `redemption_ms` / `short_end_ms` up. Task 5's table is the starting point.
  6. The app's own voice heard as an answer (a "keep" nobody said): `echo_tail_ms` up by 200, then `echo_guard_ms` up by 500.
  7. A faint spoken yes asked again too often, or a close asked "Did you say …?" too often: `low_logprob` down by 0.2 (to -1.2); words spoken as sentences too often: `min_words` 3.
  8. AirPods: with "Earbud press interrupts" off a press does nothing (expected: the microphone is open). On: while it reads, one press stops the voice and listens; two presses are Next; three read the item again. *Check:* presses arrive; the gap before listening; if "The microphone did not open again" appears, the phone refuses a reopen without a tap: leave the option off.
  9. A short lock (10 s) and an app switch: Resume brings back the voice and the microphone in one tap.
  10. Twenty minutes on the counter: the screen stays on; nothing stops by itself but the two-minute pause.
  11. A sentence ("what did her last mail say") right after starting: first words in about N s (Task 4's measured figure); one after ten paused minutes: no longer than the first.
  11b. A mail lookup, on a task that follows a mail thread: "what does the latest mail on this say?" *Check:* Claude answers from the mail and names its sender (the build could never try this: its test instance has no mail connection); if it says the mail could not be read, note the sentence and send Settings → Claude's line.
  12. Clips as MP3: `speech.clip_format: mp3`, restart, a few items. *Check:* every clip plays and starts no later than before; if any does not, set it back to `wav`.
  13. The look: the bar with the keyboard open, Yes and No easy to hit, the card's first line in view, nothing under the notch.
  14. Send back: `python -m factotum aloud-report --days 1` (and `--json` if asked), with the notes from 2, 3, 8 and 12.
- [ ] **Step 2: SPEC:** §4 `aloud_turns` pruned at night (`review.aloud.turns_keep_days`); §5 the tuning keys and what each decides; §9 the device switches, the media keys, the permission line, the warm process and voice, MP3 clips; §13 `aloud-report`.
- [ ] **Step 3: CLAUDE.md:** the phase paragraph (stage 5 built here, with what is left for the phone); Where-things-live rows (`aloud/report.py`, `aloud/tune.py`, `aloud/keep.py`, `Assistant.warm`, the worker's `format`, `speed` and `watch_parent`, the page's device switches and media keys, the three tools); Commands (`aloud-report`, the three tools); and these conventions, dated the day they land: the pauses' convention REPLACED by "`ALOUD_EAR` holds the code defaults; the eight names in `ALOUD_TUNED` are overridden by the file-only `review.aloud.tune.*` through `GET /api/aloud`'s `tune`, read at the service's start; a default lives in five places (`ALOUD_EAR`, `tune.PAGE` or `tune.SERVER` and `turns`, the three YAML files) and moves in all of them"; "Every subcommand but `effective`, `links-check` and `aloud-report` runs `init_db`"; "`aloud_turns` is pruned at night, only for ended sessions, never under 31 days"; "a warm start spawns and writes nothing; only a turn costs"; "the keeper only touches; a paused session holds the GPU at most `keep_warm_s + idle_s`"; "a clip's id covers its format"; "the device switches are browser storage, never Settings keys; with both off the session is stage 4's"; "the worker ends when its parent goes; the shutdown handler stops both workers".
- [ ] **Step 4:** Run the suite; a page load; a screenshot of `aloud-field.html` at 390 px. Commit.

**After stage 5 the lead does the paid pass in the table (a fresh copy, the tuned values), backs up the live database, merges, restarts with no recording's Claude run in flight, and sends the owner the link to the field page.**

---

## What follows

The owner's checklist decides: the device switches' defaults, `clip_format`, the tuning values, whether the iPhone keeps the permission across launches. Not in this stage (decided): interrupting a running Claude turn by voice, the Factotum card inside the Claude app (design appendix A), any change to what a decision or a sentence does.

## Planner's calls

1. **The detector's values are in `ALOUD_EAR`, not `ALOUD_VAD`** (in the code `ALOUD_VAD` is the vendored folder's path). The keys cover `ALOUD_EAR`'s eight values of taste; `sayTimeoutMs`, `pollMs`, `claudeMs`, `vadCallMs`, `maxUtteranceMs` and `hiddenCloseMs` are bounds of correctness or privacy and stay in code.
2. **One file-only group `review.aloud.tune.*` for the page and the server**, read at the service's start (`cfg` is loaded once): "without a deploy" means an edit and a restart. Hot reload would need the config read per request; not worth it for a tuning pass.
3. **Out of bounds means the default, silently in the page, by name in `aloud-report`'s "in use" line**, so the owner sees a typo in what he sends back.
4. **Pruning lives in the nightly `expire` job, default 90 days, never under 31** (Usage's sessions table reads `aloud_turns` over at most 30 days), only ended sessions.
5. **`aloud-report` is read-only like `links-check`** and refuses an unmigrated database rather than migrating it.
6. **The warm start spawns only**; the prompt stays in the first turn's line (the measured path), so a warm process costs nothing until a sentence. No new switch: it follows `review.aloud.sentences`. Task 4's check confirms no model call happens before the first line.
7. **The voice is kept warm by a keeper that only touches**, bounded by `speech.keep_warm_s` (900 s) after the session's last activity, so a forgotten paused session lets the GPU go within twenty minutes.
8. **The earbud mode and the session type are two per-device switches in browser storage, both off**, so a phone where either misbehaves is one untick away from stage 4. The media keys exist only in earbud mode (with the microphone open iOS never delivers them).
9. **Media keys:** play / pause / stop cut the voice and listen (or resume when paused); next is Next through Review's own key; previous reads the item again rather than going Back (with eyes off the screen, a jump back is hard to follow).
10. **Session type `playback` while speaking and `play-and-record` while listening**, `auto` at the end: the reported workaround (04-browser-voice.md §3.1), unproven, so behind its switch.
11. **MP3, not AAC:** soundfile in the speech environment makes MP3 (measured in speech.md); `av` could make AAC but nothing measured it, and MP3 plays in Safari. WAV stays the default until the phone confirms.
12. **The restart check uses a stand-in Claude** (free and repeatable) with an MCP child, and one real warm-only kill ($0.05 ceiling).
13. **The worker watches its parent by polling `os.getppid()`**, not `prctl` through `preexec_fn` (unsafe in a process with threads); the `claude` CLI ends on stdin's end (kept-open.md), its MCP child with it, which the check verifies.
14. **The one-word tool uses Chromium's fake capture file** (as the brief says) and the page's own `aloudFrame`; **the soak uses an init-script microphone**, because twenty minutes of answers must follow the app's state, which a fixed file cannot.
15. **No in-app sentence about the iPhone asking again at each launch**: the research leaves it unknown; it is check 2 of the field list.
16. **The field page is a static file behind the sign-in** (`/static/aloud-field.html`), linked from Settings, so the owner reads it on the phone he is testing.
17. **The worker's `speak` gains `speed`** (0.5 to 2.0) for the tool; nothing in the product passes it.
18. **`KillMode=control-group` is written out** (it is systemd's default) with `TimeoutStopSec=20`: documentation and a shorter stop, no change of behaviour.

Where the brief and the code disagree:
- The brief names `ALOUD_VAD` for the detector's values; **the code keeps them in `ALOUD_EAR`** (call 1).
- Already built before this stage, so planned as checks, not as work: the screen wake lock and its release on pause (`aloudWake`, `aloudRelease`; re-acquired at Resume through `aloudOpened`), the pause on a hidden page, the microphone let go after a paused minute, the two-minute quiet pause, the lost-microphone pause, and "Review aloud stopped. Tap to start again." after a restart (`aloudLost` through the follow's `aloud: null`).
- The brief says starting the process is free; **kept-open.md never measured a process started without a turn**: Task 4's check compares the first turn's `total_cost_usd` with its own figure, and Task 7's ceiling covers a surprise.
