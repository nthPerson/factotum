# Review aloud, part 3 (stage 3: listening): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** With Review aloud on and started by a tap, the app listens whenever it is not speaking. A whole short utterance (keep, done, later Friday, next, undo, apply, yes, …) is matched in Python and goes through the review tools' own functions as the owner's word (origin `said`, driver `aloud`); a risky step or a spoken Apply asks first, and the question is answered by Yes / No, spoken or tapped. Anything else is said back as not understood, with what was heard, and nothing is staged. A typed box does what saying the same words does. No Claude run anywhere.

**Architecture:** The page opens the microphone inside the start tap and runs the vendored detector (`@ricky0123/vad-web` 0.0.31, Silero v5, all on the device); a finished utterance goes up as 16 kHz PCM16 in JSON to `POST /api/aloud/say`. The route opens a turn on the session row (one short write under `commit_lock`), has the ear transcribe it with no lock held (faster-whisper in a second worker process, always behind Silero VAD, no hint words), and hands the text to `factotum/aloud/turns.py`, which matches it (`factotum/aloud/match.py`, pure) and acts through `review_mcp`'s functions on connections of its own, with a guard inside every write that drops a turn the owner has tapped past. The reply is the server's words, made into clips by the existing clip store.

**Tech Stack:** Python 3.12, FastAPI, SQLite, plain JS (one script, no build step), pytest, node for page tests. Speech environment (not Factotum's venv): `faster-whisper` 1.2.1 (ctranslate2 4.9.0) beside stage 2's `kokoro-onnx` and `onnxruntime-gpu` 1.26.0. Page: `@ricky0123/vad-web` 0.0.31 with `onnxruntime-web` 1.22.0's wasm pair, vendored.

**Spec:** `docs/superpowers/specs/2026-11-20-review-aloud-design.md` (stage 3 is §10 item 3; built from §5.1, 5.2, 5.3, 6.1, 6.2, 6.4, 7.1, 7.2, 7.3, 8, 9) and the measurements `docs/superpowers/research/2026-11-20-review-aloud/speech.md` and `detector.md`, which win where they differ from the design: **no hint words** (noise came back as the hinted words), **`no_speech_prob` is not used** (always 0.0 on turbo), the ear is always behind the VAD gate, audio reaches faster-whisper as an array (av 19 cannot decode files). The lead's brief for this stage wins over the design where they differ (listed under "Planner's calls").

## Global Constraints

- Work in `/home/robert/factotum/.worktrees/spoken-review` on branch `review-aloud`, after the stage-2 fix pass (`.superpowers/sdd/2026-11-20-review-aloud-part-2/final-fix-list.md`) has landed: plan against its end state (`speech.voice_names`, `GET /api/aloud`'s static `ready` plus `error`, `session.said(…, write=…)` building the entry outside any write). `/home/robert/factotum` is the owner's live system: read only. The lead merges and deploys.
- The rules in `.superpowers/sdd/2026-11-21-review-aloud-part-3/implementer-rules.md` bind every implementer (database copies, the dev server on 8751 by PID, the browser, TDD, the whole suite before each commit, one commit, the message's last line `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>`, `git add` by name, no subagents).
- Tests: `/home/robert/factotum/.venv/bin/pytest -q` from the worktree, green before every commit; the starting count is the fix pass's. Never weaken or delete a test; one that pins behaviour this plan changes is changed in the same commit and named in the report.
- The suite never needs a GPU, a speech package, a microphone, a network or an audio device. The ear is exercised through the worker's `silent` engine (scripted) or a Python fake with `hear()`; the detector never runs in the suite; the page controller is cut out of `app.js` and run in node as `tests/test_aloud_page.py` does.
- `factotum/speech/worker.py` keeps its rule: standard library at its top, `faster_whisper` and `numpy` imported inside functions, never `factotum.*`, stdout for protocol lines only.
- **Nothing in this stage runs Claude.** No new run kind, no `runs` row.
- **Connections.** The shared API connection is written only under `commit_lock`, in short writes that start with `db.begin_write` and roll back on any exception they do not answer. The ear, an entry or View build and a review tool's work never happen under `commit_lock` or inside a transaction on the shared connection. A matched answer acts through `review_mcp` on a `mcp_server.Context` whose `conn` and `writer` are connections of the turn's own (`db.connect(db_path)`, as the `/mcp` route makes them), closed when the turn ends.
- Every word the app says about a task is the server's; the page sends item keys, a turn's audio or typed text, and `yes` / `no`, never words to speak. Every new fixed sentence goes in `turns.SAID` (or `session.SAID`), joins the texts of `tests/test_stage4_agent.py::test_nothing_the_user_or_the_agent_reads_says_blocked_or_dependency`, and passes `review_mcp.speakable(s) == s`.
- The owner's audio is never stored or logged; what was heard is kept as text, at most 300 characters, in `aloud_turns`.
- After editing `factotum/web/app.js`: `node --check`, load the page on a copy, screenshots at 1280×900 and 390×844, light and dark. The phone's "one thing at the bottom" and `kb-open` rules hold: the bar is at the top and adds nothing at the bottom.

## Review Focus

1. **A clip spoken about item A never decides item B.** The turn carries the item drawn in front when speech began and a sequence number; the guard inside the review tool's own write compares both, and the session's press count, with the database. Pinned in Tasks 1, 5, 6 and 7.
2. **A tap while a clip is in flight wins.** A decision or move route counts a press on the session; a turn that has not written yet is dropped by the guard; the page ignores the late answer and lets the follow poll bring whatever landed. Pinned in Tasks 5, 6 and 8.
3. **Noise is never an answer.** The ear returns no text for what the VAD gate rejects; a filler-only transcript is noise; nothing is said or staged for either. Pinned in Tasks 2, 3 and 6.
4. **A stranger's words never become a command.** Only the owner's audio or typing reaches the matcher, and an option is matched only when its words are one of the fixed templates in `spoken.TEMPLATES` (or the fixed synonym table); a card's name or a mail's text never enters the vocabulary. Pinned in Task 2.
5. **The shared connection.** The say route holds `commit_lock` only to open the turn; transcription, matching and acting run with none held. Pinned in Task 7 (a decide tapped from inside the ear's call answers 200) and by `tests/test_review_fixes.py::test_every_write_on_the_shared_connection_in_the_api_takes_commit_lock`.
6. **Typed text and the redraws.** The typed box lives outside the bar's redrawn markup and outside `#panel`; `draft`, `DRAFT_BOXES`, `typingNow` know it. Pinned in Task 9.

---

## File structure

| File | Responsibility |
|---|---|
| `factotum/review_mcp.py`, `factotum/mcp_server.py` (`Context`) | the hooks a hand driver needs: a guard inside every write, its own confirm row, tool answers not taken as read out, Apply by the owner's word |
| `factotum/aloud/match.py` (new) | pure: normalise an utterance, match it whole to a command, a yes or no, or an option of the item in front |
| `factotum/config.py`, the three YAML files, `factotum/speech/__init__.py` | `review.aloud.listen`; `speech.ear_model`, `speech.ear_cpu_model`; `ear_ready`, `ear_env`, `cuda_libs`, the `whisper` command |
| `factotum/speech/worker.py` | the `hear` op, the `whisper` engine, the scripted `silent` ear |
| `factotum/speech/__init__.py`, `factotum/__main__.py` | `Worker` (the old `Voice` machinery), `Voice(Worker)`, `Ear(Worker)`, `Heard`, `ear_for`; `speech-check`'s ear lines |
| `factotum/db.py`, `factotum/aloud/session.py`, `factotum/api.py` (four routes) | `aloud_turns`; the session's turn, press and question columns; the press hook |
| `factotum/aloud/turns.py` (new) | one turn: match, act through `review_mcp`, the reply, the question, the record |
| `factotum/aloud/detector.py` (new), `factotum/web/vendor/vad/0.0.31/` (new, five files and `NOTICE.txt`), `tools/vendor_vad.py` (new), `factotum/aloud/clips.py`, `factotum/api.py` | the detector's files and their route; `POST /api/aloud/say`; the ear on `app.state`; reply clips |
| `factotum/web/index.html`, `app.js`, `app.css` | the microphone, the detector, the listening states, Yes / No, the typed box, Settings' switch |
| tests: `test_aloud_hand.py`, `test_aloud_match.py`, `test_aloud_turns.py`, `test_aloud_say.py` (new); `test_speech.py`, `test_speech_worker.py`, `test_aloud_session.py`, `test_aloud_page.py` | below |

---

### Task 1: The review tools for a driver that is the owner

**Files:** Modify `factotum/mcp_server.py` (`Context`), `factotum/review_mcp.py` (`_tx`, every `begin_write(w)` inside the module, `_seen`, `_confirm_ask`, `_confirm_take` and their callers, `apply`). Test: `tests/test_aloud_hand.py` (new).

**Interfaces (Produces):**
- `Context.guard: object = None` — called with the writer right after its `BEGIN IMMEDIATE`, inside every review tool's write; it raises to refuse the write (the exception propagates, `_tx` rolls back). Every `begin_write(w)` in `review_mcp` (the one in `_tx`, the re-begins after `w.rollback()` in `next_` and `decide`, the ones in `apply`) goes through `_begin(w, ctx)`, which runs the guard each time.
- `Context.confirm_key: str = "state.review.confirm"` — the settings row of this context's one outstanding question. `_confirm_ask(w, what, *, store=CONFIRM_KEY, **bound)` and `_confirm_take(w, token, what, *, store=CONFIRM_KEY, **bound)`; every caller passes `store=ctx.confirm_key`.
- `Context.reads_out: bool = True` — the caller reads a tool's items aloud itself. When False, `_seen` calls `review_pass.seen(w, pid, ctx.driver)` with no `said`: the page's `POST /api/aloud/said` stays the only record that an item was read out for the driver `aloud`.
- `review_mcp.apply` for a hand: `hand = ctx.source in mcp_server.HAND_APPLIED` (imported lazily). A hand is not refused in stage mode (`stage_only`), `_under_cap` is not called and `tray.apply(max_rows=None)`; `cause = {"kind": "review", "pass": pid, "applied_by": ctx.source}` as now. Everything else (`_need_writer`, the two calls bound to the tray's revision, never the proposals) is unchanged.
- Leftovers: none ride here. The fix list's "leave" items stay as ruled; stage 3 needs none of them changed (a `said` Apply is drawn by the page that made it, Task 8; another device sees `last_apply.by == "said"`, which `spokenApply` already treats as not Claude's).

- [ ] **Step 1: Write the failing tests** (the world of `tests/test_stage3_review_tools.py`: `ctx_for`, `ok`, `at`):
  - `test_the_guard_runs_inside_every_review_tool_write`: a guard that records `w.in_transaction` and raises `class No(Exception)` on its first call; `review_mcp.decide(ctx, {"ref": front, "decision": "keep"})` raises `No`, the recorded value is True and `tray.read(conn)["entries"] == []`; with a guard that records only, `next_` with `move: "next"` calls it once and the move lands.
  - `test_an_aloud_question_leaves_the_connectors_alone`: a connector context asks a risky Done (status `confirm`); a context with `confirm_key="state.review.confirm.aloud"` asks one on another item; the connector's token still stages its Done, and the row `state.review.confirm.aloud` holds the second question.
  - `test_a_driver_that_reads_out_itself_is_not_recorded_by_the_tools`: `Context(…, source="said", driver="aloud", reads_out=False)`; after `decide` keep on the item in front, `review_pass.said_by(review_pass.live(conn), "aloud")` does not hold the new item in front; with `reads_out=True` it does.
  - `test_the_owners_word_applies_in_stage_mode_and_outside_the_cap`: `server.mcp_writes: stage`, `server.mcp_apply_hourly_cap: 0`, a Keep staged; `apply` with `source="said", apply_writes=False` answers `confirm`; with its token, `applied`, the batch's cause `applied_by == "said"`, `mcp_server.direct_used(conn, "2000-01-01") == 0`. The same with `source="connector"` answers `stage_only`.
- [ ] **Step 2: Run** `pytest tests/test_aloud_hand.py -q`. Expected: FAIL (`unexpected keyword argument 'guard'`).
- [ ] **Step 3: Implement** as the Interfaces say. **Step 4: Run** the file, then the suite (`tests/test_stage3_review_tools.py` and `tests/test_aloud_origins.py` pass unchanged). **Step 5: Commit.**

### Task 2: The matcher

**Files:** Create `factotum/aloud/match.py`. Test: `tests/test_aloud_match.py` (new).

**Interfaces (Produces, all pure):**
```python
@dataclass(frozen=True)
class Match:
    kind: str                 # yes | no | decide | beside | remind | remind_unclear | move | repeat | more | undo | apply | status | pause | stop | continue
    option: str | None = None # decide: an option id the item offers (keep, done, drop, later, create, dismiss, keep_all, rec, accept:12, link:14, …); beside: pin | longterm
    day: str | None = None    # decide later: the day's words as said ("friday"); None for "later" alone
    on: bool | None = None    # beside: on or off, from the option's own words (pin it to Top / take it off Top)
    at: str | None = None     # remind: YYYY-MM-DDTHH:MM in the owner's time
    move: str | None = None   # move: next | back | one_by_one
    words: str = ""           # the utterance as normalised (what "Did you say" repeats)
def normalise(text: str) -> str
def clock(text: str) -> tuple[int, int] | None
def match(text: str, *, options: list[dict] | None, state: str, question: bool, today: date, now: datetime) -> Match | None
```
- `normalise`: at most 300 characters read; lower case; `a.m.`/`p.m.` → `am`/`pm`; curly quotes → `'`; `1st`…`31st` → `dates.ordinal_words`; every character outside `[a-z0-9: ]` dropped (apostrophes too: "it's" → "its"); spaces collapsed; then, repeatedly, a leading filler (`um uh er erm hmm oh so well hey okay so ok so please just can you could you would you`) and a trailing one (`please thanks thank you then`) removed. A result in `NOISE = {"", "you", "thank you", "thanks", "bye", "bye bye", "so"}` is `""`. The turn treats `""` as noise.
- `match` takes **whole utterances only**, in this order, and returns None for anything else (never a part of a sentence):
  1. `question` true: `YES = {yes, yeah, yep, yup, yes please, correct, right, thats right, sure, ok, okay, do it, go ahead, please do}` → `yes`; `NO = {no, nope, no thanks, dont, cancel, never mind, not that, wrong}` → `no`.
  2. Commands, in any state: `stop` ← {stop, stop reading, thats all, thats it, thats everything, quit, end review}; `pause` ← {pause, wait, hold on}; `repeat` ← {repeat, repeat that, again, say that again, read it again, read that again, what was that, pardon, come again}; `move next` ← {next, next one, skip, skip it, skip this, skip this one, pass, move on}; `move back` ← {back, go back, previous, the one before}; `move one_by_one` ← {one by one, one at a time} (a group only); `more` ← {more, what else, tell me more, why, details}; `undo` ← {undo, undo that, take that back, take it back, scratch that}; `apply` ← {apply, apply them, apply it, apply all, apply everything, apply now}; `status` ← {how many left, how many are left, how many more, how much is left}.
  3. `state == "checkpoint"`: {keep going, continue, go on, carry on} or a word of YES → `continue`; a word of NO → `stop`. Other states with no options: None.
  4. `yes` words outside a question: `decide rec` when an option id is `rec`, else `Match("yes")`; NO words → `Match("no")`.
  5. Later: `^(?:later|snooze|snooze it|put it off|put it off until|put it off till|not now|not now until)(?: (?P<day>.{1,60}))?$` when `later` is offered → `decide later`, `day` the rest or None.
  6. Remind: `^remind me(?: about it| about this)?(?: (?P<rest>.{1,60}))?$` on an item offering `pin` (a task): the rest split at its last ` at `: a day (`dates.resolve_spoken`; none means today) and `clock(time)`; the minute built is after `now` → `remind` with `at`; anything else → `remind_unclear`.
  7. Options: an option is matched by its words only when they are one of `TEMPLATE_WORDS` (every `spoken.TEMPLATES` value under an `o_` key, formatted with `nth` = `dates.ordinal_words(1…9)`, normalised), or by `SYNONYMS[id]`: `keep` {keep, keep it, keep this, keep this one, still on}; `done` {done, its done, thats done, mark it done, mark done, finished, completed, i did it, already done}; `drop` {drop, drop it, drop this, drop this one, forget it, not doing it}; `create` {create, create it, make it, add it}; `dismiss` on a card {dismiss, dismiss it, not a task, ignore it}; `keep_all` {keep all, keep them, keep them all, keep all of them, keep}. `pin` and `longterm` → `beside` with `on` from their words (`o_unpin`, `o_not_longterm` → False). `undecide` → `undo`. Two offered options with the same words → None.
- `clock`: `noon`/`midday` → (12, 0); `H`, `H:MM`, `H MM` (minutes in digits or words), `half past H`, `quarter past H`, `quarter to H`, each with optional `am`/`pm`/`in the morning`/`in the afternoon`/`in the evening`/`tonight`; hours in digits or words one to twelve; without a marker 7–11 are morning, 12 is noon, 1–6 afternoon. Anything else None.

- [ ] **Step 1: Write the failing tests**, as tables (`today = date(2026, 11, 18)` a Wednesday, `now` 10:00):
  - `test_normalise`: `"Keep."` → `"keep"`; `"Um, keep it, please."` → `"keep it"`; `"It's done!"` → `"its done"`; `"Later, Friday."` → `"later friday"`; `"Thank you."` → `""`; `"you"` → `""`; `"Link the 2nd."` → `"link the second"`.
  - `test_task_options` (options `done keep later drop pin longterm`): `"Done."` → `decide done`; `"keep it"` → `decide keep`; `"Drop this one"` → `decide drop`; `"later friday"` → `decide later`, `day == "friday"`; `"later"` → `day is None`; `"pin it to top"` → `beside pin`, `on is True`; `"remind me tomorrow at 9"` → `remind`, `at == "2026-11-19T09:00"`; `"remind me at half past four"` → `"2026-11-18T16:30"`; `"remind me friday"` → `remind_unclear`.
  - `test_whole_utterances_only`: `"keep it but remind me friday"`, `"done with the slides for Sahar"`, `"I think we should keep it"`, `"drop the other one"` → None.
  - `test_commands`: one row per command family above, and `"keep going"` → None on an item, `continue` at the checkpoint.
  - `test_yes_and_no`: with `question=True`: `"Yeah."` → `yes`, `"no thanks"` → `no`, `"keep"` → `decide keep`. With `question=False`: `"yes"` → `decide rec` when `rec` is offered, `Match("yes")` when not; `"okay"` → None.
  - `test_ordinals_come_from_the_templates`: options `link:14` words `"link the second"` and `not_related:14` words `"the second is not related"` → each matches its own words exactly; `"the second"` → None.
  - `test_a_strangers_words_are_never_a_command`: an option `{"id": "accept:9", "words": "pay mallory now"}` (not a template) → `"pay mallory now"` → None; a card offering `create` and `dismiss` whose name is `"done"` → `"done"` → None.
  - `test_clock`: `"9"` → (9, 0); `"3 pm"` → (15, 0); `"nine thirty"` → (9, 30); `"quarter to 5"` → (16, 45); `"noon"` → (12, 0); `"half nine"` → None.
- [ ] **Step 2: Run.** Expected: FAIL (no module). **Step 3: Implement.** **Step 4: Run** the file and the suite. **Step 5: Commit.**

### Task 3: The configuration and the ear's readiness

**Files:** Modify `factotum/config.py` (`SETTINGS_KEYS`, `DEFAULTS`), `config/factotum.example.yaml`, `config/factotum.starter.yaml`, `tests/fixtures/factotum.fixture.yaml`, `factotum/speech/__init__.py` (`FILE_DEFAULTS`, `worker_command`, `worker_env`, new functions), `factotum/aloud/session.py` (`listen_ready`). Test: `tests/test_speech.py`, `tests/test_aloud_session.py`.

**Interfaces (Produces):**
- Settings key `review.aloud.listen`, default **True** (free, sends nothing: in neither `PAID_SWITCHES` nor `ON_WHEN_NEW`, like `review.recommend`); YAML `review: { …, aloud: { enabled: false, listen: true } }` in all three files, the example's comment saying off keeps Review aloud read-only. The control is Task 9's.
- File-only keys: `speech.ear_model: large-v3-turbo`, `speech.ear_cpu_model: small.en`, in `FILE_DEFAULTS` and the same values in the three YAML files (the fix pass's test over file-only defaults gains both names).
- In `factotum/speech/__init__.py`:
  ```python
  EAR_REPOS = {"large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo", "small.en": "Systran/faster-whisper-small.en"}
  def ear_dir(cfg: dict, name: str) -> Path        # <home>/models/hf/hub/models--<org>--<name> for a known or "org/name" model; else the name as a path
  def ear_ready(cfg: dict) -> str | None           # the Python as `ready`; then None when ear_dir of ear_model or of ear_cpu_model is a directory, else
                                                   # "The listening model is missing: {ear_dir(ear_model)} (docs/SETUP.md §23)."
  def cuda_libs(cfg: dict) -> list[str]            # sorted <venv>/lib/python3*/site-packages/nvidia/*/lib directories, venv = the speech Python's parent's parent
  def worker_env(extra: dict | None = None) -> dict[str, str]
  def ear_env(cfg: dict) -> dict[str, str]         # worker_env plus HF_HOME=<home>/models/hf and, when cuda_libs is not empty, LD_LIBRARY_PATH joined by ":"
  def worker_command(cfg, engine="kokoro")         # engine "whisper": [python, "-I", WORKER, "--engine", "whisper", "--models", <home>/models/hf,
                                                   #   "--device", device, "--threads", n, "--ear-model", ear_model, "--cpu-ear-model", ear_cpu_model]
  ```
- `session.LISTEN_OFF = "Listening is off: switch it on in Settings → Review."`; `session.listen_ready(cfg) -> str | None`: `ready(cfg)` first, then `LISTEN_OFF` when `C.value(cfg, "review.aloud.listen") is not True`, then `speech.ear_ready(cfg)`.

- [ ] **Step 1: Write the failing tests:** `test_the_ear_lives_beside_the_voice` (`worker_command(cfg, "whisper")` equals the list above for a tmp home); `test_ear_ready_says_what_is_missing` (no Python → stage 2's sentence; no model directory → the listening sentence naming the turbo directory; `models/hf/hub/models--Systran--faster-whisper-small.en/` alone → None); `test_the_ear_gets_its_libraries_and_no_secrets` (two fake `nvidia/*/lib` directories → `LD_LIBRARY_PATH` holds both, sorted; `NOTION_TOKEN` set in the test's environment is not in `ear_env`; `HF_HOME` is); `test_the_listen_key` (in `SETTINGS_KEYS`, default True, in neither tuple, the same value in the three files); `test_listen_ready_says_why` (aloud off → `OFF`; listen off → `LISTEN_OFF`; no model → the ear's sentence).
- [ ] **Step 2: Run.** **Step 3: Implement** (`C.value(cfg, "review.aloud.listen")`, never `C.get(…, True)`). **Step 4: Run** the files and the suite. **Step 5: Commit.**

### Task 4: The worker hears

**Files:** Modify `factotum/speech/worker.py`. Test: `tests/test_speech_worker.py`.

**Interfaces (Produces, the protocol):**
- Command line gains `--engine whisper` and `--ear-model NAME`, `--cpu-ear-model NAME` (defaults `large-v3-turbo`, `small.en`).
- Request `{"id": 5, "op": "hear", "pcm": "<base64 PCM16 little-endian mono>", "rate": 16000}` → `{"id": 5, "ok": true, "text": "Keep.", "logprob": -0.31, "speech_ms": 420, "ms": 190}`; nothing heard → `"text": ""`, `"logprob": null`, `"speech_ms": 0`. Errors (the worker lives on): `"not 16 kHz"`, `"no audio"` (empty or bad base64), `"not PCM16"` (odd length), `"audio over 30 seconds"` (over 960,000 bytes); an engine without `hear` (Kokoro) answers `"unknown op hear"`, one without `speak` (whisper) `"unknown op speak"`.
- `MAX_PCM = 960_000`. `Silent` gains `hear(pcm, rate) -> dict`: bytes that start with `b"SCRIPT:"` are a JSON object after it (trailing zero bytes ignored) giving `text` and `logprob`; anything else is nothing heard. Test only.
- `load_whisper(models, device, threads, model, cpu_model)`: imports `ctranslate2` and `faster_whisper.WhisperModel` inside; the GPU when `device` is `auto` or `gpu` and `ctranslate2.get_cuda_device_count() > 0`: `WhisperModel(model, device="cuda", compute_type="int8_float16", local_files_only=True)`; else (or when that fails, noted on stderr) `WhisperModel(cpu_model, device="cpu", compute_type="int8", cpu_threads=threads, local_files_only=True)`. Warmed by one transcription of 0.5 s of zeros with `vad_filter=False` before the ready line. `info = {"engine": "whisper", "device", "model"}`; the ready line's `voices` is `[]`.
- `WhisperEngine.hear(pcm, rate)`: `numpy.frombuffer(pcm, "<i2").astype("float32") / 32768`; `model.transcribe(audio, language="en", beam_size=1, temperature=0.0, condition_on_previous_text=False, vad_filter=True, without_timestamps=True)`, **no `hotwords`, no `initial_prompt`**; the segments listed; `text` the stripped segment texts joined by spaces; `logprob` the lowest segment `avg_logprob`, rounded to 3 places; `speech_ms` from `info.duration_after_vad`. `no_speech_prob` is not read (speech.md §4).

- [ ] **Step 1: Write the failing tests** (`[sys.executable, "-I", str(WORKER), "--engine", "silent"]`): `test_hear_answers_the_script` (a script `{"text": "Later, Friday.", "logprob": -0.4}` → that text and logprob, `ms >= 0`); `test_hear_of_silence_is_nothing` (6,400 zero bytes → `text == ""`, `logprob is None`, `speech_ms == 0`); `test_hear_refuses_bad_audio` (rate 8000, an odd length, 960,002 bytes, `"pcm": "!!"` → the four errors; a good request after them succeeds); `test_a_whisper_that_cannot_load_says_why` (`--engine whisper` under Factotum's Python prints `ready: false` with a non-empty error and exits 2); the import test still passes with `load_whisper` added.
- [ ] **Step 2: Run.** **Step 3: Implement.** **Step 4: Run** the file and the suite. **Step 5: Commit.**

### Task 5: The ear's client, and `speech-check`

**Files:** Modify `factotum/speech/__init__.py`, `factotum/__main__.py` (`_speech_check`). Test: `tests/test_speech.py`.

**Interfaces (Consumes Tasks 3, 4; Produces):**
```python
class Worker:                 # what Voice was, less speak and voices: start, deadlines, the group kill, the idle stop, last_error, started, running, pid, warm, stop
    def __init__(self, cmd, *, env: dict | None = None, idle_s=IDLE_S, start_timeout_s=60, call_timeout_s=30): ...   # env None → worker_env()
class Voice(Worker):          # speak, voices: unchanged behaviour and tests
class Heard(NamedTuple):
    text: str; logprob: float | None; speech_ms: int; ms: int
class Ear(Worker):
    def hear(self, pcm16: bytes, rate: int = 16000) -> Heard   # Refused for an error the worker answered; SpeechError for the worker itself
def ear_for(cfg: dict) -> Ear  # Ear(worker_command(cfg, "whisper"), env=ear_env(cfg), idle_s=…, call_timeout_s=15)
```
The `Ear` protocol declared in stage 2 is removed (the class replaces it). **Plan's call: two processes,** one per model, both from `worker.py`: a hear never waits behind a clip being made ahead (the CPU fallback makes a long card in 2 to 3 s), and a crash of one leaves the other. Cost: about 2.4 GB of GPU memory while a session listens (speech.md §8) plus a second CUDA context (not measured), loaded in parallel at a session's start.
- `speech-check` prints two more lines after stage 2's four, or exits 1 with the sentence or error:
  ```
  ear: ready in 3.1 s · gpu · large-v3-turbo
  heard "Keep it." in 0.19 s; silence: nothing heard
  ```
  The clip is the reading voice's own `"Keep it."` (when speech is ready), resampled from 24 kHz to 16 kHz in Python (linear, standard library); silence is 1 s of zeros. Without the reading voice, only the silence half is printed.

- [ ] **Step 1: Write the failing tests:** `test_the_ear_hears_through_its_worker` (`Ear(SILENT).hear(script)` → `Heard("Keep.", -0.2, 0, …)`; `started == 1`); `test_an_ear_refusal_is_not_last_error` (rate 8000 → `Refused`, `last_error is None`); `test_a_dead_ear_is_replaced`; `test_voice_still_speaks` (stage 2's tests pass unchanged against `Voice(Worker)`); `test_speech_check_has_the_ear_lines` (`speech.ear_for` monkeypatched to an `Ear` over a silent worker whose script answers `"Keep it."`: output holds `ear: ready in` and `heard "Keep it."` and `silence: nothing heard`).
- [ ] **Step 2: Run.** **Step 3: Implement.** **Step 4: Run** the file and the suite.
- [ ] **Step 5 (real speech, skip in the suite):** install the ear per SETUP §23 (Task 10's text) into `~/.local/share/factotum-speech`, run `python -m factotum speech-check` with `FACTOTUM_DB=<copy>`, paste its six lines and `nvidia-smi --query-gpu=memory.used --format=csv` taken while both workers run. **Step 6: Commit.**

### Task 6: Turns, presses and the question on the session row

**Files:** Modify `factotum/db.py` (`SCHEMA`, `MIGRATIONS`), `factotum/aloud/session.py`, `factotum/api.py` (`/api/review/decide`, `/api/review/pass/{id}/move`, `/api/review/pass/{id}/group`, `/api/tray/apply`). Test: `tests/test_aloud_session.py`.

**Interfaces (Produces):**
```sql
CREATE TABLE IF NOT EXISTS aloud_turns (           -- one thing the owner said, typed or tapped in a Review aloud session (aloud/turns.py); never audio
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id INTEGER NOT NULL, seq INTEGER NOT NULL, at TEXT NOT NULL,
  front TEXT,                                      -- the item drawn in front when it began (rp.drawn)
  by TEXT NOT NULL,                                -- voice | typed | tap
  heard TEXT,                                      -- what the ear wrote, or what was typed: at most 300 characters
  how TEXT NOT NULL,                               -- hearing | matched | asked | answered | not_understood | noise | dropped | failed
  what TEXT,                                       -- the match (keep, later, next, apply, yes, …) or why it was dropped (old, newer, pressed, moved, ended, lapsed)
  logprob REAL, speech_ms INTEGER, audio_ms INTEGER, hear_ms INTEGER, act_ms INTEGER,
  UNIQUE (session_id, seq)
);
```
`MIGRATIONS["aloud_sessions"] = {"turn_seq": "INTEGER NOT NULL DEFAULT 0", "presses": "INTEGER NOT NULL DEFAULT 0", "question_json": "TEXT"}` (stage 2 may be deployed before this, so not in the `CREATE`).
```python
CONFIRM_KEY = "state.review.confirm.aloud"       # the aloud context's confirm_key (Task 1)
QUESTION_S = review_mcp.CONFIRM_S                # 600
KEEP = object()
class Dropped(Exception): ...                    # .why: old | newer | pressed | moved | ended
def open_turn(conn, session_id: int, seq: int, front: str, by: str, audio_ms: int | None = None) -> dict | None
    # begin_write; NotLive as touch; None (nothing written) when seq <= turn_seq; else moves last_at, sets turn_seq = seq,
    # inserts the aloud_turns row (how "hearing") and answers {"presses": n}
def front_of(conn) -> str                        # review_pass.now: "checkpoint:<cursor_key>" | "<cursor_key>" on an item | the state | "none"
def guard(w, session_id: int, seq: int, presses: int, front: str | None) -> None
    # reads only: Dropped("ended") unless live; ("newer") unless turn_seq == seq; ("pressed") unless presses unchanged;
    # ("moved") when front is given and front_of(w) differs
def pressed(conn) -> None                        # in a write already begun: with a live session, presses + 1, question_json NULL, the CONFIRM_KEY row deleted
def question(conn, session_id: int) -> dict | None   # {seq, kind: decide | apply | heard, front, args, token, ask, at}, None when absent or older than QUESTION_S
def close_turn(w, session_id: int, seq: int, *, how: str, what: str | None = None, heard: str | None = None, logprob=None,
               speech_ms=None, hear_ms=None, act_ms=None, question=KEEP) -> None
    # begin_write; the turn row updated always (the record); question set (a dict) or cleared (None) only while live and turn_seq == seq
```
- The press hook: each of the four routes calls `aloud_session.pressed(conn)` inside its own transaction before its commit (the move route only when something moved). A tap on Review's Yes / No in the bar is not a press (it goes to the say route).
- **Plan's call:** any device's press counts (the owner's hand is the owner's, design 5.3); a review tool's write (connector, skill, the aloud turn itself) never calls `pressed`.

- [ ] **Step 1: Write the failing tests:** `test_a_turn_opens_once_per_newer_seq` (seq 1 → `{"presses": 0}`; seq 1 again → None and no second row; seq 3 → opened); `test_the_guard_drops_a_turn_the_owner_tapped_past` (open seq 2; `pressed` in another transaction; `guard(…, presses=0, …)` raises `Dropped` with `why == "pressed"`); `test_the_guard_drops_a_turn_about_another_item` (front `t:A`, the pass moved to `t:B` → `"moved"`; at a checkpoint the front `checkpoint:<cursor>` passes); `test_the_guard_drops_an_older_turn` (seq 2 opened after seq 1 → seq 1's guard `"newer"`); `test_a_press_clears_the_question` (`close_turn(…, question={…})`, then `POST /api/review/decide` keep on the front → `question(conn, sid) is None`, `presses == 1`, the `CONFIRM_KEY` row gone); `test_a_question_lapses` (`at` eleven minutes back → None); `test_close_records_even_when_ended` (stop, then close → row `how` set, `question_json` untouched).
- [ ] **Step 2: Run.** **Step 3: Implement.** **Step 4: Run** the file, `tests/test_review_fixes.py` and the suite. **Step 5: Commit.**

### Task 7: One turn: match, act, reply

**Files:** Create `factotum/aloud/turns.py`; modify `tests/test_stage4_agent.py` (the forbidden-words test reads `turns.SAID`). Test: `tests/test_aloud_turns.py` (new).

**Interfaces (Consumes Tasks 1, 2, 6; Produces):**
```python
LOW_LOGPROB = -1.0           # under it a close is asked first ("Did you say …?"); clean one-word clips measured -0.45 to -0.99 (speech.md §4); stage 5 tunes it from aloud_turns
HEARD_CAP = 300              # characters of what was heard, kept and shown
SAID_CAP = 12                # words of what was heard, said back
SAID = {
  "not_understood": "I heard “{heard}”, which isn't an answer here. You can say {choices}, or tap.",
  "not_understood_plain": "I heard “{heard}”, which isn't an answer here.",
  "did_you_say": "Did you say “{heard}”?",
  "heard_no": "Then nothing is staged. Say it again, or tap.",
  "decide_no": "Nothing is staged for it.",
  "apply_no": "Nothing was applied; everything staged stays in the tray.",
  "nothing_asked": "Nothing is being asked right now.",
  "lapsed": "That question has lapsed.",
  "stopped": "Review aloud stopped. {staged}",
}
def context(db: str, cfg: dict, *, guard, wake=None) -> mcp_server.Context
    # Context(connect(db), cfg, writer=lambda: connect(db), source="said", driver="aloud", apply_writes=True,
    #         confirm_key=session.CONFIRM_KEY, reads_out=False, guard=guard, wake=wake)
def take(db: str, cfg: dict, today: date, *, session_id: int, seq: int, front: str, presses: int, by: str,
         heard: speech.Heard | None = None, text: str | None = None, answer: str | None = None, question_seq: int | None = None,
         wake=None) -> dict
    # → {"how", "what", "heard", "reply": [str], "question": {"seq", "ask"} | None, "reread": bool, "pause": bool, "stop": bool,
    #    "applied": {"batch_id"} | None, "tray": tray.read(…), "pass": review_pass.view(…)}
```
- **Connections:** `take` opens the context (its reader and a writer per write), reads the front's entry (`review_pass.entry(reader, cfg, today, key)`, with `spoken`) and the question on the reader, acts through `review_mcp.guarded(fn)(ctx, args)` (each write runs `session.guard` with `front` for an act on the item in front and `None` for stop, pause, apply, undo, status and yes to an Apply), records the turn with `session.close_turn` on a writer of its own, reads `tray` and the View on the reader, and closes both connections in `finally`. Nothing touches the API's shared connection.
- **The steps** (`how` and `what` recorded on every path):
  1. The words: `answer` (a tapped `yes` / `no`, `by="tap"`), else `text` (typed), else `heard.text`. `normalise` gives `""` → `noise`, nothing said, the question kept.
  2. `q = session.question(reader, session_id)`. A tapped answer whose `question_seq != q["seq"]` → `dropped` / `lapsed`, reply `SAID["lapsed"]`.
  3. `m = match(words, options=entry's spoken options or None, state=…, question=q is not None, today, now=reviews local now)`. None → `not_understood`; reply `not_understood` with `heard` (the owner's words, at most `SAID_CAP` words, “ ” removed from inside) and `choices = review_mcp._choices(entry)`, or `not_understood_plain` without an item; the question is cleared.
  4. A question and `yes` → by its kind: `decide` → `review_mcp.decide(ctx, dict(q["args"], confirm=q["token"]))`; `apply` → `review_mcp.apply(ctx, {"confirm": q["token"]})`; `heard` → step 6 with the stored match as sure. `no` → reply `decide_no`, `apply_no` or `heard_no`. Either clears the question; `how` is `answered`. Any other match clears it too and goes on.
  5. Low confidence: `by == "voice"`, `heard.logprob is not None and < LOW_LOGPROB`, and the match is risky (`decide` whose option `review_mcp._closes(entry, option)`, or `dismiss`, or `rec` whose recommended steps close) → `asked`: question `{kind: "heard", match, front}`, reply `did_you_say` with the normalised words. A non-risky step at low confidence is staged at once; its `said` is the read-back. Apply always reads back first, so it is never asked this way.
  6. Act, by kind: `decide` → `review_mcp.decide(ctx, {"ref": key, "decision": option, "day": day})`; `beside` → `decide` with `{"ref": key, option: on}`; `remind` → `decide` with `remind_at`; `remind_unclear` → reply `review_mcp.SAID["bad_remind"]`; `move` → `next_(ctx, {"move": move, "from": key})`; `continue` → `next_(ctx, {"move": "continue"})`; `repeat` → nothing, `reread` true; `more` → `more(ctx, {"ref": key, "what": "all"})`; `undo` → `undo(ctx, {})`; `apply` → `apply(ctx, {})`; `status` → `status(ctx, {})`; `pause` → reply `session.SAID["paused"]`, `pause` true; `stop` → reply `stopped` with `staged` = `review_mcp._decisions(tray.summary(reader), staged=True)` or `review_mcp.SAID["nothing_staged"]`, `stop` true; `yes` with no question and no `rec` → reply `review_mcp.SAID["no_rec"]` with the choices; `no` with no question → `nothing_asked`.
  7. The reply from a tool's answer: status `confirm` → question `{kind: "decide" | "apply", args, token, ask, front}` and reply `[say, ask]` (say is "ask_again" or None); `staged` → `[said, replaced, say]`; `changed` / `settled` → `[say]` and `reread`; `applied` / `nothing` and the reads → `[say]`; `applied` also sets `applied = {"batch_id"}`. A `ToolError` → its message as the reply (every one is a `review_mcp.SAID` sentence). `elsewhere` is never said (the screen is this page). `session.Dropped` → `dropped` with its `why`, no reply.
  8. A tapped answer (`by == "tap"`) returns its reply for the bar but the route makes no clips of it (design 6.2: after a tap nothing is confirmed aloud).
  9. **A typed answer is about the item on the screen** (the lead's call): for `by == "typed"` with a `front` that is an item, `take` first records that item as read out for the driver `aloud` (the write `POST /api/aloud/said` makes: `session.said`'s own function, on a writer of the turn's, under the guard), so a line typed while the item is still being read is not answered with the item read back and "not looked at yet". A voice turn never does this: the page's `said` (a reading heard to its end, or cut by a press) is its only record.

- [ ] **Step 1: Write the failing tests** (a pass begun on the world of `tests/test_review_pass.py`, a live aloud session, `take` called directly with `text=` or `heard=Heard(...)`):
  - `test_keep_said_is_the_owners_word`: `text="Keep."` → `how == "matched"`, `what == "keep"`, `reply == ["Kept."]`; the tray row's origin `said`; the pass's `moved_by == "aloud"`; `said_by(…, "aloud")` does not hold the new item in front.
  - `test_later_friday`: `heard=Heard("Later, Friday.", -0.4, 600, 190)` → the tray's later row until the coming Friday.
  - `test_a_quiet_close_is_asked_first`: `Heard("Done.", -1.4, 300, 200)` → `how == "asked"`, `reply == ["Did you say “done”?"]`, nothing staged; then `answer="yes", question_seq=` that seq, `by="tap"` → Done staged, `how == "answered"`; with `"no"` instead → `["Then nothing is staged. Say it again, or tap."]`, nothing staged.
  - `test_a_risky_done_asks_through_the_aloud_row`: a task due tomorrow and hard; `text="done"` → question kind `decide`, the ask names the reason; the connector's `state.review.confirm` row untouched; `text="yes"` → staged.
  - `test_apply_by_word`: Keep staged; `"apply"` → question kind `apply`, reply starts `"Apply one decision"`; `"yes"` → `applied.batch_id`, the batch's cause `applied_by == "said"`, `server.mcp_writes` left `stage`.
  - `test_a_clip_about_one_item_never_decides_another`: front `t:A`; a page move to `t:B` after `open_turn`; `text="done"` → `how == "dropped"`, `what == "moved"`, no tray row for A or B.
  - `test_a_press_after_the_turn_opened_drops_it`: `open_turn` gives presses 0; `pressed` committed on another connection; `take(…, presses=0, text="keep")` → `dropped` / `pressed`, nothing staged.
  - `test_not_understood_says_what_was_heard`: `text="keep it but remind me friday"` → `how == "not_understood"`, reply `["I heard “keep it but remind me friday”, which isn't an answer here. You can say done, keep, later, with a day, or drop, or tap."]` (the choices as `_choices` gives them for that item), nothing staged; a pending question is cleared.
  - `test_yes_takes_the_suggested_answer_that_was_read_out`: an item whose entry carries a recommendation, recorded as read out through `session.said` (as the page does after its last clip); `text="yes"` → `how == "matched"`, `what == "rec"`, the tray holds exactly the recommendation's steps as they were read; the same `"yes"` by voice on an item the driver `aloud` has NOT had read out stages nothing and replies with the tool's own read-back and question (`review_mcp`'s rule for an item not read out).
  - `test_a_typed_answer_counts_the_item_as_read`: an item in front that `said_by(…, "aloud")` does not hold; `take(…, by="typed", text="keep")` → `["Kept."]`, the Keep staged, no question; the same by voice (`heard=`) asks first.
  - `test_noise_is_nothing`: `Heard("Thank you.", -0.2, 0, 4)` → `how == "noise"`, `reply == []`, a pending question kept.
  - `test_the_fixed_sentences_are_speakable`: every `SAID` value, formatted with sample words, equals its `speakable`; `turns.SAID` added to the forbidden-words test.
  - `test_a_turn_closes_its_connections`: a counting `connect` monkeypatched in `turns` → every connection opened is closed, an exception path included.
- [ ] **Step 2: Run.** **Step 3: Implement.** **Step 4: Run** the file and the suite. **Step 5: Commit.**

### Task 8: The say route, the ear on the server, the detector's files

**Files:** Create `factotum/aloud/detector.py`, `tools/vendor_vad.py`, `factotum/web/vendor/vad/0.0.31/` (the five files and `NOTICE.txt`); modify `factotum/aloud/clips.py`, `factotum/api.py` (routes, `app.state.ear`, the docstring's route list). Test: `tests/test_aloud_say.py` (new).

**Interfaces (Produces):**
- `factotum/aloud/detector.py`: `VERSION = "0.0.31"`; `FILES = {name: (media_type, sha256, size)}`; `TARBALLS = {"vad-web": ("@ricky0123/vad-web@0.0.31", "d1a211cf1a2ed26297da52cc08de79e75d79838a274bfc6de546feb1f828c940"), "onnxruntime-web": ("onnxruntime-web@1.22.0", "e293551f9d36d003e293d0f2937fee7b3dfdcef76d71d1449b55e2d4157c7aea")}`:

| Served as | From (tarball path) | Type | Bytes | sha256 |
|---|---|---|---|---|
| `bundle.min.js` | vad-web `package/dist/bundle.min.js` | `text/javascript` | 69,345 | `4b3f72db78dc5f65c0ba9047a9033581e15fe57810a3ac5742aca274d1702e1f` |
| `vad.worklet.bundle.min.js` | vad-web `package/dist/` | `text/javascript` | 2,480 | `8a48fdc7429948a2fde3d29a84bb1a64c1f67b4ba578ccaa7548b7f989f06a74` |
| `silero_vad_v5.onnx` | vad-web `package/dist/` | `application/octet-stream` | 2,327,524 | `2623a2953f6ff3d2c1e61740c6cdb7168133479b267dfef114a4a3cc5bdd788f` |
| `ort-wasm-simd-threaded.mjs` | onnxruntime-web `package/dist/` | `text/javascript` | 20,856 | `30dd851d9c00622940500f71ddd2ff8820c5cb65270816080175b958705385a8` |
| `ort-wasm-simd-threaded.wasm` | onnxruntime-web `package/dist/` | `application/wasm` | 11,210,254 | `71aef04959c5c1b6de461b6538e2058e306610034a85aad2742d0c7fd4533fe4` |

- `tools/vendor_vad.py <vad-web.tgz> <onnxruntime-web.tgz>`: checks each tarball's sha256 against `TARBALLS`, reads the five members with `tarfile` (never extracting to disk, never following a link), checks size and sha256, writes them into `factotum/web/vendor/vad/0.0.31/`, and writes `NOTICE.txt` (vad-web's `package.json` licence ISC and its homepage; onnxruntime-web MIT and `dist/bundle.min.js.LICENSE.txt` verbatim; "Silero VAD v5 weights: MIT upstream (snakers4/silero-vad); neither package states it"). The tarballs come from `npm pack @ricky0123/vad-web@0.0.31 onnxruntime-web@1.22.0` in an empty directory (the only network step; a copy from stage 0 is in the scratchpad's `stage0-vad/`). The run is reported with the five checksums.
- `GET /vendor/vad/0.0.31/{name}`: only the five names of `FILES` (anything else 404, `..` included); `FileResponse` with the table's type and `Cache-Control: private, max-age=31536000, immutable`. Not in `api.STAMPED`; no service-worker change; outside `/api` (so not under the JSON middleware).
- `clips.reply_parts(texts: list[str]) -> list[tuple[str, str]]`: each text through `speakable` with the wide cap, then `sentences`, as `("reply", s)`.
- `app.state.ear` made with `speech.ear_for(eff_cfg())` on first need (tests assign their own); `aloud/start` also warms it on a thread when `session.listen_ready(ecfg) is None`; `aloud/stop` with nothing live stops it on a thread, as the voice.
- `GET /api/aloud` gains `"listen": listen_ready(ecfg) is None`, `"listen_why"` (that sentence or null) and `"ear_error"` (the ear's `last_error`); it starts no worker.
- `POST /api/aloud/say` (plain `def`):

| Body | Meaning |
|---|---|
| `session_id` (`ALOUD_SID`), `seq: int` (1 … 2^31), `front: str` (at most 200) | the turn, and the item drawn in front when it began |
| exactly one of `pcm: str` (base64 PCM16 mono 16 kHz, decoded at most 960,000 bytes, even length), `text: str` (1 … 300 characters), `answer: "yes" \| "no"` with `question: int` | what was said, typed or tapped |

  1. Bad body → 400 `{detail}`: `"Send one of pcm, text or answer."`, `"A clip is at most 30 seconds."`, `"The clip is not 16-bit audio."`, `"An answer names the question it answers."`. `pcm` while `listen_ready` is not None → 400 with that sentence; `text` and `answer` need only `session.ready`.
  2. `with _aloud_write(): t = session.open_turn(conn, …, by, audio_ms)`; `NotLive` → `_not_live`; None → `{"turn": {"seq", "how": "dropped", "what": "old"}, "reply": [], …}` with the tray and pass read as below.
  3. With no lock held: `heard = _ear().hear(pcm)` for a clip; a `SpeechError` that is not `Refused` → the turn closed `failed` on a connection of its own and 503 `{detail}`; `Refused` → 400 `{detail}`.
  4. `out = turns.take(db, ecfg, today, …, wake=scheduler.wake or None)`.
  5. Answer `{"turn": {"seq", "how", "what", "heard"}, "reply": [{"id", "part": "reply", "text"}] (no clips for a tap), "question", "reread", "pause", "stop", "applied", "tray", "pass"}`; reply clips made with `_clip_list(clips.reply_parts(out["reply"]), voice)`.

- [ ] **Step 1: Write the failing tests** (switch on through `PUT /api/settings`, `speech.ready` and `ear_ready` monkeypatched to None, `app.state.voice = Voice(SILENT)`, `app.state.ear` a fake with `hear()` returning a set `Heard`, a pass begun, a session started):
  - `test_say_keep_by_text_and_by_voice`: `text: "keep"` → `turn.how == "matched"`, one reply clip whose text is `"Kept."` and whose audio is 200 `audio/wav`; the answer's pass has moved on; then `pcm` of 3,200 bytes with the fake hearing `"Done."` → done staged on the new front.
  - `test_say_answers_a_question_by_tap`: a risky Done asks; `answer: "yes"` with its `question` → staged, `reply == []`.
  - `test_say_refuses_bad_bodies`: the four 400s and `pcm` with listening switched off (its sentence).
  - `test_an_old_seq_is_dropped`: seq 2 then seq 1 → `how == "dropped"`, `what == "old"`.
  - `test_the_say_route_holds_nothing_while_hearing`: the fake's `hear` asserts `app.state.conn.in_transaction is False` and, from a thread, makes `POST /api/review/decide` keep on another task, which answers 200 within 5 s; the turn then answers `dropped` / `pressed`.
  - `test_a_failing_ear_is_503_and_recorded`: the fake raises `SpeechError("the listening model died")` → 503 with that detail; the turn row `how == "failed"`; `GET /api/aloud`'s `ear_error` (from the fake's `last_error`).
  - `test_get_aloud_says_whether_it_listens`: `listen`, `listen_why`, `ear_error`; `app.state.ear` untouched (`started == 0` on a real `Ear(SILENT)`).
  - `test_the_detector_files`: each of the five files on disk has the table's size and sha256; each `GET /vendor/vad/0.0.31/<name>` answers 200 with its type and `immutable`; `GET /vendor/vad/0.0.31/README.md`, `/vendor/vad/0.0.31/..%2Fapi.py` → 404; none of the five is in `api.STAMPED`.
- [ ] **Step 2: Run.** **Step 3: Implement** (run `tools/vendor_vad.py` on the tarballs; commit the five files and `NOTICE.txt` with the code). **Step 4: Run** the file, `tests/test_review_fixes.py` and the suite. **Step 5: Commit.**

### Task 9: The page listens

**Files:** Modify `factotum/web/index.html` (inside `#aloud`: `<div id="aloud-row"></div><form id="aloud-typed" hidden><input id="aloud-type" autocomplete="off" enterkeyhint="send" placeholder="Type an answer: keep, done, later friday…" aria-label="Type an answer"></form>`), `factotum/web/app.js`, `factotum/web/app.css`. Test: `tests/test_aloud_page.py`.

**Interfaces (Consumes Task 8's answers exactly; Produces, top-level in the page's closure):**
```js
const ALOUD_EAR = { minSpeechMs: 128, preSpeechPadMs: 320, redemptionMs: 1100, positiveSpeechThreshold: 0.3, negativeSpeechThreshold: 0.25,
                    shortSpeechMs: 1500, shortEndMs: 500, maxUtteranceMs: 30000, echoTailMs: 250 };   // the one place the pauses live (stage 5 tunes them)
const ALOUD_VAD = '/vendor/vad/0.0.31/';
// aloud gains: mic ('' | 'asking' | 'open' | 'refused' | 'missing' | 'failed'), micP, stream, ctx, vad, turn (seq of the turn awaited, or 0),
// turnSeq, heard, question ({seq, ask} | null), lead (reply clips to play before an item's), then ('listen' | 'read' | 'pause' | 'stop'), speech (frames heard), quiet
function aloudMicAsk()          // inside the tap, before any await: getUserMedia({audio: {echoCancellation, noiseSuppression, autoGainControl: true, channelCount: 1}}), new AudioContext(); only when info.listen
async function aloudMicOpen()   // await the stream; add <script src=ALOUD_VAD + 'bundle.min.js'> once; vad.MicVAD.new({model: 'v5', baseAssetPath: ALOUD_VAD, onnxWASMBasePath: ALOUD_VAD,
                                //   audioContext, getStream/resumeStream → the stream, pauseStream no-op, startOnLoad: false, submitUserSpeechOnPause: true, the ALOUD_EAR thresholds,
                                //   onSpeechStart, onSpeechEnd: aloudUtterance, onVADMisfire, onFrameProcessed: aloudFrame})
function aloudListen()          // state 'listening' ('asking' with a question): the detector started echoTailMs after the last clip; the idle timer runs
function aloudDeaf()            // the detector paused (no submit): speaking, hearing, paused, the typed box focused
function aloudFrame(p)          // counts speech frames (32 ms each) and the quiet run; under shortSpeechMs of speech, shortEndMs of quiet ends it now; maxUtteranceMs ends it
function aloudEndNow()          // vad.pause() (submits the open utterance), then the detector stays paused until the answer
function aloudPcm16(f32)        // pure: Float32Array -1..1 → base64 of PCM16 little-endian; s = clamp(x, -1, 1); s < 0 ? round(s * 32768) : round(s * 32767)
function aloudUtterance(f32)    // dropped unless state is listening or asking and the typed box is not focused; else aloudSend({pcm})
async function aloudSend(body)  // seq = ++aloud.turnSeq; aloud.turn = seq; state 'hearing'; POST /api/aloud/say {session_id, seq, front: rp.drawn at speech start, ...body}
function aloudAnswer(r, seq)    // ignored unless aloud.turn === seq; the tray and the View drawn as decideOn draws a decide answer (trayAnswer / passAnswer);
                                // a new item in front: lead = reply, its reading starts with them; else the reply plays, then `then`
function aloudMicClose()        // the detector destroyed, the tracks stopped, the context closed
```
- **Hooks stay the two of stage 2.** `aloudPress` (capture pointerdown and Review's keys) also: in `hearing`, `aloud.turn = 0` (the late answer is not drawn or played; the follow poll brings what landed, as for another device); in `listening` / `asking`, an utterance under way is discarded (`aloud.discard`), `aloud.question = null`. `aloudFront` plays `aloud.lead` before the item's clips. The bar's own buttons never hush.
- Half-duplex: the detector runs only in `listening` and `asking`; `aloudSpeak`, `aloudSay` and every play call `aloudDeaf()` first. When a queue ends: `then` `read` → `aloudReadFront()`; `pause` → `aloudPause('asked')`; `stop` → `aloudStop('stopped')`; otherwise `aloudListen()` (or `waiting` with no microphone). `reread` sets `then = 'read'`.
- The microphone is asked once per session, inside the start tap (and inside Resume only when the stream ended). Refused → `aloud.mic = 'refused'` and the bar says once `"The microphone was refused: answer by tapping or typing."`; none → `"No microphone here: answer by tapping or typing."`; the detector fails to load → `"Listening could not start: the detector did not load."`. Each leaves stage 2's reading and `waiting` as they are. Pause keeps the stream; stop, lost and `pagehide` close it.
- States and words: `ALOUD_WORD` gains `listening: 'Listening…'`, `hearing: 'One moment'`, `asking: 'Yes or no?'`; `waiting` stays `'Your turn'` (no microphone). The bar's text in `listening` is `Heard “<heard>”` after a turn, the clip text while a reply plays, `Could not hear that: <detail>` after a 503 or a network failure.
- A `said` Apply (`r.applied`): `lastBatch` and `rp.lastApply` set to its batch, then `afterSpokenApply()` (what the page's own Apply does after its answer).
- A 409 from say → `aloudLost`, as speak.

- [ ] **Step 1: Write the failing tests** (node, stubs as stage 2's plus a fake `vad.MicVAD.new` that records `start` / `pause` / `destroy` and keeps the callbacks, `navigator.mediaDevices.getUserMedia`, `AudioContext`):
  - `test_the_microphone_is_asked_inside_the_start_tap`: `getUserMedia` called before `aloudStart()`'s first await resolves; in the source, `aloudMicAsk()` comes before the first `await` of `aloudStart`.
  - `test_it_listens_only_when_it_is_not_speaking`: after the last clip's `onended` and `echoTailMs`, the detector's `start` and state `listening`; `aloudSpeak('t:2')` → `pause` before `play()`.
  - `test_an_utterance_goes_up_as_pcm16`: `aloudPcm16(new Float32Array([0, 0.5, -1, 1, 2]))` decodes to int16 `[0, 16384, -32768, 32767, 32767]`; `onSpeechEnd` posts say with `seq: 1`, `front` the drawn key, `pcm` that string.
  - `test_short_answers_end_after_half_a_second`: 10 speech frames then 16 quiet frames → `aloudEndNow` once; 60 speech frames then 16 quiet → not called.
  - `test_a_press_while_hearing_wins`: state `hearing`, `aloudPress({target: <button in .card>})`, then the answer resolves with reply clips and a moved pass → no `play()`, no `passAnswer`, no `trayAnswer`.
  - `test_a_reply_is_said_before_the_next_item`: answer with reply `[Kept.]` and a pass whose cursor is `t:2` → the queue of `t:2` starts with the reply clip.
  - `test_a_refused_microphone_keeps_reading`: `getUserMedia` rejects `NotAllowedError` → items are read, state `waiting` after, the bar holds the refused sentence once.
  - `test_the_hooks_are_still_the_two`: stage 2's source pins hold; `aloud` is still not in `typingNow` except through `draft.aloudType` (Task 10).
- [ ] **Step 2: Run** `pytest tests/test_aloud_page.py -q`. Expected: FAIL. **Step 3: Implement.** **Step 4: Run** the file, `node --check`, the suite.
- [ ] **Step 5: Look at it (real speech, skip in the suite):** a copy on 8751, headless Chromium with `--use-fake-ui-for-media-stream --use-fake-device-for-media-stream --use-file-for-fake-audio-capture=<a WAV of "Keep." made by the reading voice at 16 kHz>` and `--autoplay-policy=no-user-gesture-required`: start, let one item be read, report the bar's states in order, the turn's `heard`, the staged Keep, and the times from the end of the fake speech to the say answer and to `playing` of the next item's first clip. Screenshots at both sizes, light and dark: listening, hearing, a reply. **Step 6: Commit.**

### Task 10: Yes / No, the typed box, Settings' switch

**Files:** Modify `factotum/web/app.js` (`aloudBarHtml`, `aloudBar`, `draft`, `DRAFT_BOXES`, `typingNow`, `renderSettings`), `factotum/web/app.css`. Test: `tests/test_aloud_page.py`.

**Interfaces (Produces):**
- `aloudBarHtml()` draws into `#aloud-row` only (never the typed form): in `asking`, the question on a line of its own under the state line (`white-space: normal`, at most three lines) and buttons `Yes` (`data-aloud="yes"`) and `No` (`data-aloud="no"`); else, with the microphone open, `Listen` (`data-aloud="mic"`: in `speaking` it hushes and listens, in `listening` it ends the utterance now); and `Type` (`data-aloud="type"`, toggles `#aloud-typed`). Stop and Pause / Resume as in stage 2.
- `aloudAnswerTap(yes)`: `aloudSend({answer: yes ? 'yes' : 'no', question: aloud.question.seq})`, the question cleared at once.
- The typed box: `draft.aloudType`; `'aloud-type'` in `DRAFT_BOXES`; `typingNow` counts `draft.aloudType` only while `#aloud-typed` is shown; Enter first stops the voice as a press on the card does (`aloudHush`, so nothing is read over the answer), then sends `aloudSend({text})` and clears the box on an answer that is not a failure (the text stays on a failure); focus makes `aloudUtterance` drop what the microphone hears; the box is never redrawn by `aloudBar` (its markup is in `index.html`). Typed answers work with `listen` off and with no microphone.
- Phone: the bar stays at the top (sticky), one line except the question line and the open typed row; nothing at the bottom; while `#aloud-type` has focus `kb-open` hides the bottom bars as for any box, and the bar stays in view.
- Settings, under the Review aloud switch: `f('review.aloud.listen', 'Listen for answers', …)` with the sub-line "While Review aloud is on, the app listens between its sentences and takes short answers (keep, done, later Friday, next, undo, apply). Off: it only reads; you answer by tapping or typing." and, when on, `aloud.info.listen_why` and `ear_error` under it, escaped.

- [ ] **Step 1: Write the failing tests:** `test_a_question_shows_yes_and_no` (an answer with `question {seq: 3, ask: 'Mark it done? Its firm date is tomorrow.'}` → the bar holds the ask, `data-aloud="yes"`, `data-aloud="no"`; a tap on Yes posts `{answer: 'yes', question: 3}`); `test_the_typed_box_survives_redraws` (`aloudBarHtml()` never contains `aloud-type`; `isDraftBox('aloud-type')`; with `draft.aloudType = 'later fri'` and the form shown `typingNow()` is true, hidden it is false; Enter posts `{text: 'later fri'}` and a 503 leaves the text); `test_settings_has_the_listen_switch` (source pins for the `f(…)` call and the sentence).
- [ ] **Step 2: Run.** **Step 3: Implement.** **Step 4: Run**, `node --check`, the suite.
- [ ] **Step 5: Look at it** at 390×844 and 1280×900, light and dark: asking with a two-line question, the typed box open with the phone's keyboard simulated (`kb-open`), Settings with listening on, off, and with the model missing. The card's first line stays above the fold at 390×844 in each. **Step 6: Commit.**

### Task 11: The documents

**Files:** Modify `SPEC.md`, `CLAUDE.md`, `docs/SETUP.md`.

- [ ] **Step 1: SETUP §23** gains "Listening": `venv/bin/pip install faster-whisper==1.2.1` into the speech environment (ctranslate2 4.9.0 comes with it; the GPU's CUDA libraries are the `nvidia-*` wheels already there, put on `LD_LIBRARY_PATH` by Factotum); the models once, with the network: `HF_HOME=~/.local/share/factotum-speech/models/hf venv/bin/python -c "from faster_whisper import download_model as d; d('large-v3-turbo'); d('small.en')"` (1.6 GB and 0.46 GB); the keys `review.aloud.listen`, `speech.ear_model`, `speech.ear_cpu_model`; `speech-check`'s two new lines; about 1.2 GB more GPU memory while a session listens, given back when it ends; the microphone is asked at the Review aloud tap; the detector's five files ship in the repository (`factotum/web/vendor/vad/0.0.31/`, how to refresh them with `tools/vendor_vad.py`).
- [ ] **Step 2: SPEC:** §4 `aloud_turns` and the three session columns, and the origin `said` now written by the matcher; §5 the matcher's rule (whole utterances, the fixed vocabulary, what asks first); §9 listening on the page, Yes / No, the typed box, Settings' switch; §13 an Apply by the owner's word is by hand (outside the cap, `applied_by: "said"`); §15 the aloud context (`guard`, `confirm_key`, `reads_out`).
- [ ] **Step 3: CLAUDE.md:** the phase sentence (stage 3: listening); Where-things-live rows for `aloud/match.py`, `aloud/turns.py`, `aloud/detector.py`, the say route, the page's listening functions and the new tests; and these conventions, dated the day they land:
  - A matched answer acts only through `review_mcp`'s functions on the turn's own connections (`turns.context`), never the shared one; `Context.guard` runs inside every review tool write, so a new `begin_write` in `review_mcp` goes through `_begin`.
  - A turn names the item drawn in front and a sequence number; a press on Review (decide, move, group, tray Apply) counts on the session and drops a turn that has not written; a new route that decides or moves calls `aloud_session.pressed`.
  - The matcher takes whole utterances only, and an option's words only when they are a fixed template; a new option needs its `o_` template (or a synonym line) to be sayable.
  - The ear never gets hint words, is always behind the VAD gate, and `no_speech_prob` is not used (speech.md §4); `LOW_LOGPROB` decides only whether a close is asked first.
  - An aloud question lives on the session row and its token under `state.review.confirm.aloud`; neither leaves the server.
  - The detector's files are vendored under a versioned folder, served with a year's cache, never in `api.STAMPED`; a new version is a new folder and a new `detector.py` table.
  - No audio is kept; `aloud_turns.heard` is at most 300 characters.
  - The pauses live in `ALOUD_EAR` in `app.js`, and nowhere else.
- [ ] **Step 4:** Run the suite. Commit.

**After stage 3 the lead tries it on a copy at both sizes with a fake microphone, backs up the live database, merges, restarts when no Claude run is in flight, and asks the owner to try one-word answers on his phone.**

---

## What follows

Stage 4 (sentences) takes the turn `not_understood` and gives it to the kept-open Claude process instead of saying so: the origin `assistant` (already Claude's in both bounds), `review_edit`, the open-turn columns on `aloud_sessions` and their Claude timings and cost on `aloud_turns`, `review.aloud.sentences`, and the question asked by a tool answered through the same session row (`turns.take` step 4). Stage 5 tunes `ALOUD_EAR` and `LOW_LOGPROB` on the phone from `aloud_turns`, the microphone permission across launches, loudness with the microphone open, MP3 for long cards, the earbud option, and speaking the checkpoint when a tap reached it.

## Planner's calls

1. **Two worker processes (voice and ear), one `worker.py`.** A hear never queues behind a clip made ahead; a crash takes one. Cost if wrong: a second CUDA context (unmeasured, perhaps 0.3 GB) and two loads at start; merging later is a change to `ear_for` only.
2. **The aloud question reuses `review_mcp`'s token machinery under its own settings row** (`state.review.confirm.aloud`), with the token and the arguments kept on the session row. The design (5.3) wanted the question only on the session row; this keeps one question rule (bound to the tray's revision, single use, ten minutes) instead of a second. Cost if wrong: a moved storage key.
3. **`Context.reads_out = False` for the aloud driver.** The tools record the next item as read when they answer; here the page records it when it is heard. Cost if wrong: a decision on an item never heard is staged without the "not looked at yet" question.
4. **A spoken Apply by the owner works in stage mode and outside the hourly cap** (design 5.2; `HAND_APPLIED` already holds `said`). Cost if wrong: an Apply nobody tapped, bounded only by the read-back and the yes.
5. **The guard drops a turn on any press, from any device,** and on a moved cursor; a press after the turn's write is not undone (the tap then changes the decision, as a changed mind). Cost if wrong: a spoken word lost when the owner taps something unrelated during the second it is heard.
6. **The short pause is the page's, not the detector's:** vad-web has one `redemptionMs` (1100 here); `aloudFrame` ends an utterance under 1.5 s after 500 ms of quiet with `pause()` and `submitUserSpeechOnPause`. Whether `setOptions` mid-utterance would do it was not read from the bundle. Cost if wrong: short answers wait 1.1 s.
7. **`minSpeechMs` 128, `preSpeechPadMs` 320, thresholds 0.3 / 0.25** (detector.md's untested starting point for one-word answers). Stage 5 tunes them.
8. **`LOW_LOGPROB = -1.0`,** and only closes are asked "Did you say …?"; Apply always reads back, a non-risky step is staged and read back. Real voices may score lower than the clean clips: too many questions until stage 5 tunes it from `aloud_turns`.
9. **Ordinals are matched only as part of an option's whole words** ("link the second"), never "the second" alone, and group members by ordinal are stage 4's.
10. **"later" alone stages nothing and says "Which day: tomorrow, Friday, or next week?"** (review_mcp's own refusal); no question of kind "day". The owner says "later Friday" again.
11. **A reminder needs a time** ("remind me Friday at nine"); a day alone says review_mcp's `bad_remind`. Hours without am / pm: 7–11 morning, 12 noon, 1–6 afternoon.
12. **Yes / No tapped are not confirmed aloud** (design 6.2: after a tap nothing is), the answer shown on the bar.
13. **A checkpoint reached by voice is said** (from the tool's answer); one reached by a tap stays silent as in stage 2, and "keep going" works at either.
14. **The scripted ear is in-band** (`b"SCRIPT:"` + JSON in the PCM) in the `silent` engine only, so the worker's real path is exercised with no model.
15. **The detector route answers `private, max-age=31536000, immutable`** (behind Access, never a shared cache); the five files are in git (13.6 MB), per design 7.1.
16. **`review.aloud.listen` defaults on** (free, sends nothing), in neither switch tuple.
17. **`aloud_turns` is never pruned in this stage**, as `aloud_read` was left by the fix list.
18. **(The lead's, on review of this plan.)** A typed answer counts the item on the screen as read out and stops the voice like a press; a spoken one never does (Task 7 step 9, Task 10). Cost if wrong: a typed close on an item the owner did not read is staged without the "not looked at yet" question (it is on his screen, and he typed it).

Where the design and the code or measurements disagree:
- Design 7.3 gives the ear hint words from the card; speech.md showed noise transcribed as those words. **Followed speech.md:** no hints; `Ear.hear(pcm16, rate)` has no `hints`.
- Design 6.4 and 7.3 gate on the recogniser's no-speech score; turbo's is always 0.0. **Followed speech.md:** the VAD gate decides noise, `logprob` only confidence.
- Design 7.3 has one worker for both models. **Changed:** two (call 1).
- Design 9 makes the detector's pauses file-only config keys. **Followed the lead's brief:** constants in `ALOUD_EAR`.
- Design 7.2's `aloud_turns` carries Claude timings and cost. **Stage 3 has no Claude:** those columns are stage 4's.
- Design 5.3 keeps the question only on the session row. **Call 2.**
- Design 7.1 "a tap on the microphone button sends at once": kept as `Listen` ends an utterance; the lead's "no push-to-talk" holds (it is never needed).
