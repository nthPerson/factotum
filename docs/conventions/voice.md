# Conventions: Review aloud (speech, listening, the matcher, sentences through Claude, the phone)

Moved whole from `CLAUDE.md` on 2026-11-26 (nothing reworded). Read this file before touching this area; each bullet names the
code and, where one exists, the test that pins it. The always-loaded rules are in `CLAUDE.md`; the other areas are beside this file.

- **`factotum/speech/worker.py` runs under the speech environment's Python, not Factotum's** (2026-11-21): the standard library at its top, never
  `factotum.*`, stdout for protocol lines only (fd 1 is pointed at stderr before anything loads); a test reads its imports. The suite runs it with
  `--engine silent` and never needs a GPU, a speech package or an audio device.
- **The speech worker gets no secrets** (2026-11-21): `speech.worker_env` builds its environment (`PATH`, `HOME`, `ENV_SET`), nothing is inherited.
- **`speech.Voice` bounds every wait and kills the group** (2026-11-21): the worker starts in its own process group and a kill hits the group; a pipe
  whose reader thread is still blocked is never closed (a child of the worker holding its stderr made a 1 s timeout take 8 s). `last_error` is for
  worker-level failures only; an error the worker answered for one request is `speech.Refused` and leaves it alone.
- **The worker prefers the full model on the CPU** (2026-11-21; measured 2026-11-20 in the installed environment): fp32 at 6 threads took 0.6 s for twelve
  words, int8 2.4 s under the GPU build of onnxruntime, so int8 is used only when the fp32 file is missing. It speaks one throwaway sentence before it says ready.
- **A clip id is the hash of the reading voice and the text; the page sends item keys and fixed-sentence names, never words to speak** (2026-11-21,
  `clips.parts`, `session.SAID`): every sentence comes from the server's `spoken` through `review_mcp.speakable`. A long `say` is cleaned with a wide cap
  and split into sentences before any piece is capped at 600 characters.
- **A worker-level failure fails every clip still queued at once** (2026-11-21, `Clips(is_fatal=…)`, `api._worker_failed`), so the next request starts a fresh
  worker; a stop that leaves nothing live drops the queued clips (`Clips.clear_queue`).
- **"Read out" for the driver `aloud` means the item's `say` was heard to the end or the owner cut it short with a press** (2026-11-21): the page says so once
  per item (`POST /api/aloud/said`); `aloud_sessions.items_read` is exact per session through `aloud_read (session_id, key)` (the pass's `said` record keeps
  only the newest 40).
- **`said` and speak never build an item's entry inside a write transaction** (fix pass 2026-11-21): the entry is the whole queue, a tray read and the
  spoken sentences, and the page posts `said` at the press, just before the decision. speak touches and commits, then builds it; `session.said` writes
  twice through the `write` context it is given (the route's `_aloud_write`: `commit_lock`, commit, rollback), the entry built between, and the second
  write checks the session again. `commit_lock` is held only round each short write.
- **The reading voices are listed from the voices file, with no worker** (fix pass 2026-11-21, `speech.voice_names`): `voices-v1.0.bin` is a zip of
  `<name>.npy`; a missing or unreadable file, or one that is not a zip, is `[]` and `GET /api/aloud/voices` says why. Asking the worker loaded the model
  (about 1.2 GB of GPU memory for five minutes) on every visit to Settings with the feature off. Only Play, a session start and a clip start the worker.
- **`GET /api/aloud`'s `ready` and `why` are static; a worker failure is `error`** (fix pass 2026-11-21): `ready` is the switch and what is installed
  (`session.ready`), and the start button is drawn whenever it is true; `voice.last_error` is `error`, shown under the switch in Settings. A start warms
  the worker, so pressing Review aloud is the retry; after a failed start or a 503 the page reads `GET /api/aloud` again.
- **The aloud bar and `<audio>` live outside `#panel`** (2026-11-21): the session never makes `typingNow()` true; a new item in front reaches it only
  through `aloudFront` in `wire()`, a press only through `aloudPress` in the capture listeners (before the settle guard). The checkpoint is keyed
  `checkpoint:<key>` in `rp.drawing`, so the item after "Keep going" counts as a new item in front (it is read, the settle guard restarts, the page scrolls up).

- **The matcher takes whole utterances only, and an option's words only from a fixed template or the synonym tables** (2026-11-21, `aloud/match.py`
  `match`, `tests/test_aloud_match.py`): what a stranger wrote (a card's name, a mail) must never become a command, and a part of a sentence is not
  an answer. A new option is sayable only when its `o_` template is in `spoken.TEMPLATES` (`TEMPLATE_WORDS`) or it has a line in `SYNONYMS` /
  `PHRASES`, else the owner can only tap it. The direction of Pin / Long-term is the one he SAID and nothing matches when the item offers the other;
  a Later's day must be one `dates.resolve_spoken` reads, else it is not a Later (it was staged for a day nobody could read); `normalise` turns
  hyphens into spaces and "well" is not a filler. Outside a question only `YES_PLAIN` is a yes: "ok" / "right" / "sure" taking the suggested answer
  would stage a Drop from a murmur, so a soft word is a yes inside a question when typed or tapped and at the checkpoint, noise otherwise.
- **A turn names the item drawn in front and a sequence number, and a press counts on the session** (2026-11-21, `session.open_turn`, `guard`,
  `pressed`): a decision, a move, a group's answer or the tray's Apply, from any device, adds one to `aloud_sessions.presses` and a turn that began
  before it and has not written is dropped. A new route that decides or moves calls `aloud_session.pressed(conn)` inside its own transaction, before its
  commit; `pressed` never fails a route (a savepoint, a note on stderr) and does nothing with no live session. `guard` only reads: it checks the
  session is live, the presses, then the stored front, and on a mismatch the front as the View would draw it (`front_seen`, `seen_front`); a pass
  cursor the stored row has not caught up with was dropping good turns. A press after a turn's write is not undone: the tap changes the decision.
- **A question is stored only if no press landed, and its token is deleted only when it is that question's** (2026-11-21, `session.close_turn(presses=)`
  returns whether it stored, `_drop_token`): a press that lands while a turn is being heard must not leave a question standing for the old item,
  and a new question's token must not be deleted by an old turn's cleanup. The question is on the session row (`question_json`) and its token under
  `state.review.confirm.aloud` (`session.CONFIRM_KEY`, which reuses `review_mcp`'s single-use, ten-minute, revision-bound token); neither leaves
  the server: the say answer carries only `{seq, ask}`.
- **A spoken yes must be a plain yes heard clearly; typed and tapped answers take any yes word** (2026-11-21, `turns._sure_yes`, `LOW_LOGPROB`): a
  spoken `YES_PLAIN` at or above `LOW_LOGPROB` (-1.0) answers the question, else the question is kept and asked again (`how = "asked"`, `what =
  "again"`); a spoken no always counts. `LOW_LOGPROB` decides two things and nothing else reads the ear's score: whether a spoken yes counts
  (`_sure_yes`) and whether a close is asked first ("Did you say …? Yes or no?"). A typed answer counts the item on the screen as read out, after the match and only for a match that acts on the item
  (`_typed_read`); a voice turn never does, the page's `POST /api/aloud/said` is its only record (`aloud.keyRead`).
- **The ear gets no hint words, is always behind the voice gate, and `no_speech_prob` is not used** (2026-11-21, `speech/worker.py` `load_whisper`,
  `docs/superpowers/research/2026-11-20-review-aloud/speech.md` §4): hints made noise come back as the card's words, without the gate silence came
  back as "thank you", and turbo's no-speech score is always 0.0. `speech-check` exits 1 on those mishears (nothing heard in the voice's clip, words
  in a second of silence). The ear and the voice are two worker processes (`speech.Worker`), so a hear never waits behind a clip made ahead; neither
  is stopped on a request thread or under `commit_lock` (`_aloud_job`).
- **The say route holds `commit_lock` only to open the turn** (2026-11-21, `api.aloud_say`, `tests/test_aloud_say.py`): never across the ear or `turns.take`,
  which write on their own connections. It never echoes or logs a clip, caps its body (`SayBodyCap`, `SAY_BODY_CAP`) before reading it, and bounds a
  typed line at 300 characters; a tapped answer's reply is text with `id: null` (nothing is spoken after a tap).
- **The detector's files are vendored under a versioned folder, served with a year's cache, never in `api.STAMPED`, never from `/static/vendor`**
  (2026-11-21, `aloud/detector.py`, `tools/vendor_vad.py`): `WebAssembly.instantiateStreaming`, a module script and a worklet each refuse a wrong media
  type, and a stamp would reload the page for 13 MB. A new version is a new folder and a new `detector.py` table (`TARBALLS`, `FILES`) made by the tool;
  the page loads the files only when a session first listens (`aloudVadScript`).
- **No audio is kept; `aloud_turns.heard` is at most 300 characters** (2026-11-21, `turns.HEARD_CAP`, `api.SAY_BODY_CAP`): the clip is heard and dropped;
  the table keeps text, the match and the timings, for tuning. Since 2026-11-21 it is pruned at night (below).
- **`ALOUD_EAR` holds the code defaults; the eight names in `ALOUD_TUNED` are overridden by the file-only `review.aloud.tune.*`** (2026-11-21, stage 5, `factotum/aloud/tune.py`):
  delivered through `GET /api/aloud`'s `tune` and read at the service's start (an edit, a restart and a page reload), the three server ones (`low_logprob`, `min_words`, `echo_guard_ms`) through
  `tune.server`. A default lives in five places (`ALOUD_EAR`, `tune.PAGE` or `tune.SERVER` and `turns`, the three YAML files) and moves in all of them; a test pins them together. A value out of
  its bounds, not a number, not finite or too large for a float is the default (`tune._value` never raises, for anything YAML can hold), and a negative threshold at or above the positive one puts both back (the detector throws on it).
  A key under `review.aloud.tune` that nothing reads is named by `aloud-report` ("Not read:", `tune_not_read` in `--json`; names only, never values). Timers and intervals on the page use `setTimeout` and `performance.now()`, never differences of `Date.now()`.
- **On the page a say's answer counts only while it is still `aloud.sayReq`; the turn counter never restarts within a page load** (2026-11-21,
  `aloudSend`, `aloudEnd`, `tests/test_aloud_page.py`): an older session's late 409 or answer must not end or redraw the new one, and a reused number
  would collide with `UNIQUE (session_id, seq)`. `aloudEnd` clears everything of a session (the question, the note, the lead, what comes next, the
  fetch). The question is dropped only by a press the server also counts (`ALOUD_NOT_PRESS`, `ALOUD_PRESS_KEYS`). **Never put code after a `//` comment
  on a line in `app.js`**: a fix once turned six assignments into comment text and the page still loaded (the test pins it).
- **Half-duplex: the detector never runs while a clip plays** (2026-11-21, `aloudDeaf`, `ALOUD_EAR.echoTailMs`): the reading voice would be heard as
  the owner. The microphone is asked inside the start tap (an `await` before it makes iOS refuse) and closed when the session is not live or the page
  has been hidden `hiddenCloseMs` (a minute); a refused or missing microphone leaves stage 2's reading and waiting, with the typed box.
- **`aloud_turns` is pruned at night, only for ended sessions, never under 31 days** (2026-11-21, `report.prune` in the nightly expire job, `review.aloud.turns_keep_days`, file-only, 90, 0 = never): Log → Usage's sessions table reads
  at most 30 days of it, and a live session's turns are never touched. The prune is committed at once, before `lifecycle.expire` reads the open tasks (`report.prune` itself does not commit). `aloud-report` reads only and never migrates, as `links-check` does;
  it prints heard text for unmatched turns only, and with no database file it says so in one stderr line and exits 2 (it never creates one).
- **A warm start spawns the process and writes no `runs` row; it was not measured to be free** (2026-11-21, `Assistant.warm`): at most a fraction of a cent a session (a first turn cost $0.0140 warm against $0.0170 cold), and
  the figure "a start makes no model call" does not follow from the rows (a process's first `total_cost_usd` equals its `model_usage_since_last_result` by construction), so never write "free". It follows `review.aloud.sentences`; there is
  no second switch. It puts its nonce on the row only while the row still holds the one read before (`set_nonce_for(expect=)`), stores the process only when nothing ended or replaced it, and kills what it does not store; a late warm start checks its session is the live one before it takes a stored process out, and a turn of its own session beginning meanwhile is not "busy". A first turn waits
  `WARM_WAIT_S` (5 s) for one in flight, cancels it, then waits up to `WARM_CANCEL_WAIT_S` (5 s) more for it to end, so two `claude` processes never run side by side (the worst first wait is 10 s).
- **The keeper only touches** (2026-11-21, `factotum/aloud/keep.py`): it restarts the speech workers' idle clocks every 30 s while the live session did something within `speech.keep_warm_s` and never starts a worker, so a paused session holds the GPU at most
  `keep_warm_s + idle_s` (900 + 300 s by default). It ends when nothing is live or a look fails, on a connection of its own, and is stopped at shutdown; deciding to end and clearing its thread are one lock hold, so a `begin()` just after starts a new keeper.
- **A clip's id covers its format** (2026-11-21, `clips.clip_id(voice, fmt, text)`): a WAV is never served as MP3 after `speech.clip_format` changes; the stored type decides the audio route's media type. `wav` is the default and the answer for anything else; MP3
  stays off until the phone has played it (SETUP §23 checklist 12). The suite never makes an MP3 on a real encoder (the `silent` engine's `SILENT_MP3`). An MP3 the worker refuses to make is made again as WAV for that clip
  (served `audio/wav`, its id still the MP3 one); only when that WAV succeeds does `GET /api/aloud`'s `error` say "MP3 could not be made here, so clips are sent as WAV: …" (`Clips.mp3_error`, cleared by the next MP3 made);
  a WAV retry that fails too is the clip's own failure, and a worker-level failure never falls back.
- **The device switches are browser storage, never Settings keys; with both off the session is stage 4's** (2026-11-21, `ALOUD_DEVICE`, `aloudDevice`): `factotum.aloud.earbud` and `factotum.aloud.sessiontype`, read once at `aloudStart` and inside `try`,
  not in `SETTINGS_KEYS`, no `data-key`, never `settingsDirty`. With both off a whole session makes exactly the calls stage 4 made (`test_both_switches_off_change_nothing`); every refusal in earbud mode lands in a paused state with a sentence that names Resume.
  The media keys exist only in earbud mode (with the microphone open iOS does not deliver them); next dispatches Review's `]` on `document.body`, never on `document`. No key acts on a hidden page
  or behind the sign-in screen (fix pass 2026-11-21, `aloudMediaAction`); Next and Previous act only where a real key would, never with `ui.sheet` or a focused input, select, textarea or contenteditable, so the
  page never counts a press it does not send; play, pause and stop act there too (Ruling 11: the typed box keeps the caret after Enter, and the earbuds must still stop the reply); Previous never while `aloud.hold` (it would cancel a spoken stop); and Resume by a key never opens a session another device holds (Ruling 9: `aloudLost`; a Resume TAP takes over as designed).
  In earbud mode the bar says Your turn, not Listening…, until the detector's start (the stream asked for again) has resolved (`aloud.earWait`, `aloudShown`), and a start after which no frame comes within
  `ALOUD_EAR.noFramesMs` (1.5 s) is `aloudMicAgain` (`aloud.frameT`, set with the session's `micTok`, cleared by a frame, `aloudDeaf` and `aloudMicClose`). With the session-type switch on the type goes back
  to `auto` wherever the microphone is closed for a pause (`aloudPause`'s minute), lost or not opened again; the next listen writes `play-and-record`.
- **The worker ends when its parent goes; the shutdown handler stops both workers** (2026-11-21, `speech/worker.py` `watch_parent`, `api.py` shutdown): the worker compares `os.getppid()` with the pid it read at its start (never with 1) once a second, also in the middle of a
  load or a request. The shutdown handler is best effort (an open reply poll can hold uvicorn past `TimeoutStopSec=20`); `KillMode=control-group` in `deploy/factotum.service` sends the stop to every child anyway. The installed unit is the owner's to refresh (sudo); the running service works without it.
  The shutdown sets `app.state.shutting_down` first, under `aloud_lock`, and `_assistant()` stores no new assistant after it, so a warm job whose thread first runs after the shutdown starts no `claude`.
- **A session's clip that stops without ending pauses the session, and the `pause` the spec fires just before `ended` is not that** (fix pass 2026-11-21, Ruling 6, `aloudWatch`, `aloudStallArm`, `aloudStalled`):
  armed only in `aloudPlayNext` for a session's clip (`fail === aloudFailed && aloud.session`: never Settings' Play, never the unlock's silence), on the element's `playing`, again whenever `timeupdate` shows the clock moved;
  `ALOUD_EAR.stallMs` (8 s) with the clock standing, or a `pause` the page did not cause, sets `ALOUD_MIC.stalled` ("The voice stopped: tap Resume to go on.", never said) and `aloudPause('stalled')`.
  At a clip's natural end the element fires `pause` (with `ended` true) just before `ended`: an `onpause` that does not check `a.ended` would pause every session at every clip's end. Also ignored: another seq
  (every page pause bumps `aloud.seq` first), a state that is not speaking, a hidden page (the ordinary hidden pause), a stale event (`!a.paused`), and in earbud mode a pause while the page reopens or lets go of
  the microphone (`aloud.reopening`, `aloud.letGoing`, held by every stop in `aloudMicLetGo` for `ALOUD_EAR.letGoMs`, 1.5 s, since the event comes after the stop: played once, then the timer judges); after
  it the element keeps no clip (`removeAttribute('src')`), so a system media key's play plays nothing under the Paused bar. Disarmed in `onended` before the next clip is fetched (the gap and a reply's wait never count), in the `failed` closure before
  `fail` or `aloudReplyFailed` (which pauses the element with the SAME seq), and in `aloudEnd`, `aloudUnlock`, `aloudSampleStop` (`aloudUnwatch` nulls `onplaying`, `onpause`, `ontimeupdate`). It is always on and inert in a
  healthy session: `test_both_switches_off_change_nothing` runs the whole session with the element's own events and a 300 ms bound and finds the same calls.
- **The matcher's loose path is one small word, start-only, and never a yes, a no, a day or a Later** (2026-11-21, `match.EAR_LEAD`, `Match.loose`, `_loose_ok`, "keeper" as keep): a spoken loose close is asked first ("Did you say …? Yes or no?") whatever the
  ear's score, a loose keep or stop acts as a plain match, a typed line is never asked. A filler `normalise` takes off goes before the small word ("uh and keep" is a loose keep), never three words; "stop it" and "let's stop" are stop. Measured on 180 synthetic one-word cases: 168 taken (162 the word's own, 4 loose at once, 2 loose and asked first), 12 not, 0 taken as a different answer; no detector default moved.
  A synthetic voice cannot show the owner's voice on his phone: the field checklist (item 5) does.
- **The field page is a static file, not in `api.STAMPED`** (2026-11-21, `factotum/web/aloud-field.html`, `/static/aloud-field.html`): plain HTML with no script and no person's facts, the same items in the same order as SETUP §23 "On the phone" (`tests/test_aloud_field.py`
  pins order, the tuning keys' spelling and the forbidden words); Settings → Review links it with a real path (`aloudFieldHtml`), never a fragment. A change to the checklist is made in both.
- **A stamp slightly in the future is not expired** (2026-11-21, `review_mcp.CLOCK_SLACK_S` = 60, used by `_confirm_take` and `session.question`): on
  this WSL2 machine the wall clock was seen stepping 12.8 s forward for about 150 ms every 5 s, and a question asked in that window read as not yet
  asked, then lapsed. A test that fails once and passes alone may be the clock, not the code. Python measures an interval with
  `time.monotonic()` (`turns.clock`, the echo guard's and the late bound's); the page with `setTimeout` / `performance.now()`, never
  differences of `Date.now()`.
- **A say names the question the page's bar shows, and the server answers that one and no other** (fix pass 2026-11-21, `turns.take` `showing`,
  `aloudSend`): a spoken or typed turn sends `showing` (the question's seq) while the bar draws one; a stored question the turn does not name is
  cleared with its own token before the words are matched, which are then matched as with nothing asked; a tap names it by `question` (else
  lapsed). Words that are nothing (empty, a filler, the app's echo, a soft word with nothing asked) leave it as it is. Before this a "yes" meant
  for the item just read answered an Apply the page had stopped showing (Read again, a pause), and applied the tray. The page's own rules for
  dropping its question stay; a new place that drops or draws a question needs nothing on the server, only that the next say names what is drawn.
- **The app's own last words are its echo, not an answer** (fix pass 2026-11-21, `turns._echoed`, `ECHO_GUARD_MS` = 1500, `ALOUD_EAR.echoTailMs` =
  400): a `pcm` say carries `after_ms` (from the end of the last clip, `aloud.endAt` set only on a clip's `ended`, to the speech's start,
  `aloud.uttAt`) and `tail` (that clip's text, its last 200 characters); a voice turn under the guard whose words are a whole-word suffix of the
  tail (`match.normalise` on both) is `noise` / `echo`, a question kept. `tail` is compared only: never matched, stored or said. A clip cut short
  leaves no tail (`endAt` null), so nothing is dropped as its echo.
- **"On the screen" is said only of rows made there** (fix pass 2026-11-21, `review_mcp.ON_SCREEN` = page, carry): `SCREEN` (with `said`) stays
  what `elsewhere` reports; the read-back counts screen rows only, a change of mind or an undo of a said row uses `replaced` / `undo_said`. The
  connector's and the skill's words for page and carry rows are unchanged (`tests/test_stage3_review_tools.py` pins them). The tools' "start one
  with review_start" never reaches the owner: `turns._answer` says `turns.SAID` `no_review` / `no_undo` for `no_pass` and `ended`.
- **"Which day?" is a question of kind `day`** (fix pass 2026-11-21, `turns._day`, `match.day`): stored on the session row with no token, answered
  only when named by `showing` by a whole utterance `dates.resolve_spoken` reads (a leading until / till / on taken off), on the item it was
  asked about; a no is "Left as it is."; any other match clears it and goes on. The say answer's question is `{seq, ask, kind}` and the page draws
  no Yes / No for `day` (state `listening`, not `asking`); a tap is never sent for it.
- **A turn has a monotonic age, and an overtaken one is never heard** (fix pass 2026-11-21, `turns.SAY_LATE_S` = 20, `turns.clock`, `api._overtaken`):
  the say route notes `turns.clock()` on arrival; the guard drops a turn past the bound as `late` inside any write, and a question a late turn
  would ask is not stored (its token goes). Before the ear is asked the route reads `turn_seq` and `presses` and records `newer` / `pressed`
  without transcribing. `speech.Worker.touch()` restarts a running worker's idle clock (never starts one, never waits on a call) from speak,
  said and say, outside every lock.
- **On the page, the microphone is let go after `hiddenCloseMs` of any pause, at sign-out, and when it is lost** (fix pass 2026-11-21, `aloudPause`'s
  `hideT`, `signedOut`, `aloudMicWatch`, `aloudMicGone`): a track's `ended`, a `mute` lasting `ALOUD_MUTE_MS` (2 s) or a closed context closes it,
  says `ALOUD_MIC.lost` once and pauses (Resume asks again inside its tap); a context not `running` (WebKit's `interrupted` too) is resumed before
  listening and in Resume (`aloudCtxWake`). A new aloud timer or listener is set with the session's token and cleared in `aloudEnd` or
  `aloudMicClose`. While hearing only a press the server counts drops the turn's answer and aborts its say (`aloudLetGo`); the follow still reads
  `/pass/now` while something is typed, for the takeover only (`followCheck(typing)`). After an Apply by word that ended the pass the page reads it
  with GET (`aloudPassOf` → `passReread(true)`). `role="status"` sits on the state word, the stopped reason and the page's own sentence, never on
  `#aloud` (the typed form and the clip text are in no live region).

- **A dead turn's thread starts nothing, and a process is bound to the session row by a nonce** (fix pass 2026-11-21, Ruling 28, `Assistant._run`, `_live`,
  `_process`, `aloud_sessions.claude_nonce`, `session.set_nonce_for`, `assistant_guard(nonce=)`): `_run` checks under the lock that its turn is still the
  running one and neither passed, killed nor dropped before waiting for the turn before it, after, before and after starting a process (one started for a
  turn that died meanwhile is killed at once; the slot stores a process only for the running turn), and before writing the line. Each start writes a fresh
  `secrets.token_hex(8)` on the row and hands it to the MCP child as `FACTOTUM_ALOUD_NONCE`; the child reads it once at its start and the guard refuses
  every write (`Dropped("stale")`, said as `moved_on`) unless it equals the row's, read at the write; an empty or missing nonce on either side is refused,
  even on both (final round 2026-11-21, M2). A new place that ends a session clears it with `session.CLAUDE_COLS`; a test that plays the child passes the
  row's nonce (`tests/test_aloud_assistant.py::mcp_call`, `tests/test_mcp_aloud.py::ctx_of`). The running turn gets its thread, started, under the
  assistant's lock (`Assistant.begin`), so `running` and `drop` never see a running turn with no thread; the watchdog ends only the session it watched
  (`end(only=)`).
- **The aloud mode is reachable only through the environment of the process that starts the stdio server** (2026-11-21, `mcp_server.aloud_context`,
  `FACTOTUM_ALOUD_SESSION`): never from a network caller, never from an argument, never beside `FACTOTUM_RUN_DIR` (that is a chat turn's child with no writer),
  and the assistant's process never writes `chat_threads.claude_session_id`. `ASSISTANT_TOOLS` is the whole surface: a tool joins it on purpose, and one that
  writes outside the tray or sends mail also joins `runner.DISALLOWED_KEPT` (`tests/test_mcp_aloud.py`).
- **The assistant's decide, edit and take-back act only on the item in front, and a decision carries nothing else** (2026-11-21, `mcp_server.FRONT_BOUND`,
  `ASSISTANT_SAID`): `ref` is required and must be the open turn's front (a member of the group in front for a decision); no extras and no note beside a
  decision, so change first (`focus_edit`; until 2026-11-23 `review_edit`) and decide last. A stored question holds only what the question says (the ref, the decision, a Later's day, a
  group's exceptions), and a token the model passes is dropped, so a yes confirms exactly what was asked. Once a tool has asked, that turn writes nothing more,
  and the asked question is said only while its item is in front.
- **`focus_edit` (until 2026-11-23 `review_edit`) writes the page editor's keys and shapes only** (2026-11-21, `review_mcp.edit`, `EDIT_FIELDS`; in Assist mode also `waiting_on` by name, Ruling 19, below): never an address, a value over its limit
  (text 2,000, why now 300, name 80) is refused and never cut (cutting would lose the end of the owner's own words at Apply), and a refusal never repeats the
  value. A note is `<id>:note-a<rev>`, so a second note never replaces the first. The Apply read-back names what Claude staged, a note beside a decision too; since 2026-12-11 a rename Claude staged is said there with its new
  name, "renamed to “…”", quoted as Claude's words and marked as others' words, while Review mode's own "Staged: renamed." right after the edit stays as
  recorded (`assistant.md`, the rename read-back).
- **The model's words reach the owner only through `assistant.clean_sentence`** (2026-11-21): at most `MAX_SPOKEN` (3) sentences, the rest only on the card;
  the server says what this turn staged after them. "Staged this turn" is the TRAY's answer, read on the turn's own connection when a sentence is judged
  (`Assistant._tray_now`: rows of origin `assistant` above the revision read when the turn began, the read-back's own source; fix pass 2026-11-21, Ruling 23):
  a tool answering `staged` decides nothing (focus_edit answers it for an edit that changed nothing). With nothing staged, tier 1 of `claim_tier` is dropped (a
  bare option word, a first-person claim; the closing verbs too: closed, completed, finished, removed, deleted, cleared, cancelled, archived, resolved, unpinned)
  and tier 2 (any other claim-like sentence) is said and followed once by "Nothing new was staged."; the `assistant_status` (until 2026-11-23 `review_status`) exemption is per sentence. A model
  sentence opening in the server's words (`SERVER_WORDS_RE`: "Taken back", "Nothing was staged", "Nothing new was staged") is tier 1 staged or not; one with
  "staged" elsewhere (`STAGED_RE`, final round 2026-11-21, Ruling 30) is tier 1 when this turn staged or the tray holds no row on the item in front, and tier 2
  when nothing was staged this turn and a row of any origin is held there (`held`, from the same tray read as `staged`, a group's members included through
  `turns.front_keys` / `group_ids`: it may describe that row); a question or an `assistant_status` sentence of this turn is exempt from both. No flag a tool's result sets may switch a check off (a check a tool call can flip is not a guard), and a result counts
  only as the result of ITS call: `KeptOpen` passes the `tool_use` id and the `tool_result`'s `tool_use_id` (`id` on both events) and `_tool_result` reads
  `t.calls[id]`; a result with no id or another id marks and exempts nothing. A prompt rule is not the check: the checks stand behind it.
- **The server says what a turn took back or replaced, from the tray, not from a tool** (fix pass 2026-11-21, Ruling 25, `Assistant._tray_diff`,
  `turns.of_item`): the item's rows at the turn's start (`t.snap`) gone now are "Taken back: its date left as it was." (focus_edit's `back` words for an
  edit or a due date, the read-back's words otherwise), those of origin page, carry or said that an `assistant` row of this turn replaced are "That replaces
  what you had staged: its name."; a decision focus_undo took back (and what was staged beside it) is only focus_undo's own sentence. With "Taken back…"
  said and every claim an undo claim (`UNDO_CLAIM_RE`), "Nothing new was staged." is not added; any other claim still gets it. A passed turn builds neither
  sentence (M3, final round: a press or an Apply may have changed the tray meanwhile). A turn the owner let go (dropped, passed, replaced, its session ended)
  is stored on the card as what it said and `SAID["let_go"]` ("Let go before it was answered."), with no error; one that failed by itself keeps its error.
- **A sentence is decided in Python first; noise never reaches the model** (2026-11-21, `turns.take`, `MIN_WORDS`, `match.BACKCHANNEL`): not matched, not soft,
  not a back-channel sound, two words and a clear clip by voice. Claude's own question takes a plain yes or no on its item for `session.ASKED_S` (120 s) and any
  counted press clears it. The prompt carries no stranger's text and no person's facts; the message is one JSON value on one line built by the server
  (`assistant.message`), and `item`, `just_said`, `question` and tool results are data. The aloud descriptions (`mcp_server.ALOUD_DESC`) must agree with what the
  server does; the connector's and the skill's stay the shared ones.
- **On the page ANY press on a Review control lets a Claude reply go** (2026-11-21, `aloudLetGo`, `aloudEnd`, `tests/test_aloud_page.py`): the poll aborted, the voice
  stopped, nothing more said, counted or not; after an uncounted press the tray and the pass are read again. One poll is outstanding per page; the final's question
  is drawn only when its clips have ended; a final with a null tray or pass means "read again"; everything of a reply is cleared by `aloudEnd` (`discard`,
  `chain`, `released`, `waitHint`, `placeAfter` too). The reply route (`GET /api/aloud/reply`) reads only the liveness check. The whole turn's bound
  (`ALOUD_EAR.claudeMs`) is 95 s: a session's first sentence may take a 30 s start plus a 60 s turn.
- **A reply the page let go is named on the next say, or the server keeps it running and answers busy** (fix pass 2026-11-21, Ruling 29, `aloudReleased`,
  `aloud.released`, `say_body` `released`, `api.aloud_say`): an uncounted press, Pause, a hidden page, a failed or late poll and the page's own bound all set
  it (a counted press does not: the server passed that turn already); every kind of say carries it, the server drops that open turn (`Assistant.drop`,
  process first) before the ear and the match, and it is cleared when that say is answered and by `aloudEnd`. A new way to let a reply go calls
  `aloudReleased`. After an uncounted press the card's conversation is read again once the turn has ended (`aloud.placeAfter`: the next say's answer, or
  the follow's `/api/review/pass/now` `aloud_claude`).
- **The bar's words for a reply live in the `ALOUD_*` tables** (fix pass 2026-11-21): `ALOUD_WORD.answering` ("Answering") while Claude's reply is said
  (the item's own reading stays "Reading"), kept between two sentences of one reply (`aloud.claude.idle`; never back to "One moment…"); `ALOUD_TYPED.wait`
  under the box for a typed Enter held meanwhile (`#aloud-hint`, the one static `role="status"` in `index.html`); `ALOUD_REPLY.late` ("No reply came in time.")
  for a reply that did not come, never "Could not hear that". A reply's clips are fetched as the poll brings them and made at the front of the voice's
  queue (`clips.Clips.request(front=True)`, B6).
- **A courtesy word before a whole command is taken off for the commands only** (fix pass 2026-11-21, `match.COURTESY`): "thanks, that's all" is stop and
  costs no Claude turn; "ok keep it" stays what it was. Never strip a courtesy word before an option's words.
- **The voice lays a staged `name`, `waiting_on` or `counterpart` over the stored value only from the owner's hand** (2026-11-24, Ruling 27
  widened, the whole-stage fix pass; `views.as_applied(..., speech=True)`, `views.SPEECH_ORIGINS` (`page`, `carry`, `said`),
  `SPEECH_TEXT`, `_for_speech`): every reader that SAYS a task passes `speech=True` (`views.say_task`, `_rows_now` and so `say_page`,
  `run`, `_people`), so a row of origin `assistant` (the model's `focus_edit`), a connector's or a skill's, or an entry with no meta
  keeps the stored value of those three until Apply; the boundary is the ALLOWED set, so a new origin is closed by default. Every
  other field is laid over whoever staged it (each said in `spoken`'s own words); a view's membership follows the speech reading too.
  The screen keeps today's reading (`speech` False: `screen_lists`, the routes' lists, `still`, `changed_since`;
  `tests/test_as_applied_parity.py`, `tests/test_screen_lists.py`, `tests/test_screen_parity.py` unedited), and Review's spoken card
  never read the tray's text. A new voice reader of task rows passes `speech=True`; a new free-text field a voice reader says joins
  `SPEECH_TEXT`. The class test: `tests/test_assist_speech_overlay.py` (hostile markers staged by five origins (three not his, two his) in five fields, every
  speaking path of Assist mode; a mutant passing `speech=False` in any one of the four readers fails it).
- **The guide's page code never reads `aloud.`, and it catches its own presses first** (2026-11-24, Rulings 6 and 7; `voiceGuideCapture`
  on `window` in the capture phase; `tests/test_voice_guide_page.py::test_the_guide_never_touches_the_voice_controller`): a pointerdown on
  `#voice-guide` or on `a[data-vguide]` is stopped before the document's capture listeners (`aloudPress` would hush a reading, the page's
  `pressing` flag, `handoffDismiss`), and while it is open a trusted key outside a text box acts on nothing beneath (a dispatched
  earbud key is not trusted and goes on). The control stands in the header and in Settings, never inside `#aloud` (Review aloud's bar
  is held byte-equal; a button there would be a deliberate change with a new frozen recording); the Settings link is one declared
  `GLUE_EDITS` edit; `/help` is in `api.SHORTCUT_PATHS` and `/help/voice` has its own route. `GET /api/voice/guide` reads only, on its
  own `query_only` connection, and counts no press.
- **The stats rows are tried in Review mode only after Review's own table answered "not understood", after the views and before the captures, and
  only for a session with `assist_ok` 1** (2026-11-27, task stats 1v; `match._assist_rows` (`_stats_ask`, `_stats_follow`), `assist.review_row`
  (`LEFT_OVER` gains `stats`), `assist.stats_plan`): Review's table (`turns.take`) runs first and is not edited, so no word it takes is ever a stats
  word; a session started for Review only has `match_in` IS `match` and takes nothing new. In Review mode the numbers are said, then the item's own
  question (`_item_question`, nothing at a checkpoint or the end); the session stays in Review mode, no pass call, no walk, no focus
  (`tests/test_stats_voice_fast.py::test_review_takes_its_own_words_first` (every said-script line, every golden-walk line and every follow-up
  answer word, with the flag on and off), `::test_in_review_aloud_the_numbers_then_the_items_question`, `::test_a_review_only_session_takes_nothing_new_for_stats`,
  `tests/test_assist_match.py::test_review_mode_with_assist_ok_takes_session_mode_view_and_stats_asks_only`).
- **`dates.resolve_period` refuses every follow-up answer word and reads a whole utterance only** (2026-11-27; `dates.resolve_period`, its own
  reader beside the three of Review, none edited): "a few days", "about a week", "skip", "not sure", every `match.SYNONYMS` phrase and every option of
  `followups.ANSWERS` read as None, so a span slot never takes a Review answer. It never raises and `dates.py` imports nothing of Factotum's, so
  `week_start` and the named spans come in as arguments
  (`tests/test_period_reader.py::test_the_reader_reads_no_follow_up_answer`, `::test_the_three_meanings_of_this_week_stay_apart`).
- **The follow-up rows are tried only while a stats answer was the session's newest answered turn, and the flag costs a Review-only say nothing**
  (2026-11-27; `state.MatchState.stats`, `state._ROW`'s CASE column, `stats_voice.just_answered`, `stats_voice.UNANSWERED`): the flag is folded into
  `state_of`'s FIRST statement as a `CASE WHEN s.assist_ok = 1`, so it adds no statement and an `assist_ok` 0 session never runs its subqueries
  (`TYPED_STMTS` 265 and `VOICE_STMTS` 155 in `tests/test_assist_api.py` do not move; `test_state_of_reads_only`'s bound of 14 holds); a test holds
  the CASE equal to `stats_voice.just_answered`'s statement. A hearing, noise, dropped and not-understood turn do not end a follow-up; a view, an
  ask, a model turn and a failed turn do
  (`tests/test_stats_voice_fast.py::test_the_stats_flag_costs_a_review_only_say_nothing`, `::test_follow_ups_build_on_the_last_ask`,
  `::test_what_about_this_week_has_two_readings`, `tests/test_stats_voice.py::test_just_answered_is_one_statement`).
- **The fast path's write takes the guard with `any_focus=True`** (2026-11-27, the Task 3 review accepted; `assist._stats`): a stats answer stores its
  one `assistant_stats` row under `T.write(any_focus=True)`, not `front=None`, because it moves no focus and a focus moved meanwhile must not drop an
  answer already said; a newer turn or a press still drops it. A split or a comparison the words refuse is said (`st_v_no_split`,
  `st_v_no_compare`, and since the fix pass `st_v_same_span` for a comparison span equal to the ask's own) and stored never
  (`tests/test_stats_voice_fast.py::test_each_fixed_question_is_answered_in_talk`, `::test_follow_ups_build_on_the_last_ask`).
- **An engine fault while planning a stats answer is a miss, never a failed turn** (2026-11-27, the fix pass; `assist.safe_stats_plan`, called by the
  Assist turn and `review_row` instead of `stats_plan`): an exception is one stderr line `factotum: stats by voice: <type>` and None, so the Assist turn
  goes to `_missed` and `review_row` returns None, leaving Review's own answer standing
  (`tests/test_stats_voice_fast.py::test_an_engine_fault_is_a_miss_never_a_failed_turn`, Review mode compared key for key with `turns.take` on a twin).

**Stage 1t: the tag question by voice** (`tests/test_followups_tag_voice.py`)

- **A kind's name is read last, after Review's table and the length reader, only from the item's own named options** (2026-11-27; `aloud/match.py`
  `named_answer`, `NAMED_LEADS`, `FIXED`, `fixed_word`, `_kind_forms`; `::test_a_kind_is_taken_only_on_a_tag_question_and_only_from_his_list`,
  `::test_every_shipped_kind_is_sayable_bare`): `match` tries it only when nothing else did and the state is an item; it reads only options with
  `named is True` and id `kind:<key>`, one kind or none (two hits: None), and `_match` skips a named option so a kind named like a template word
  is never taken by the table. A name that any of Review's tables takes (`FIXED`, computed once from every phrase table) is a kind only after
  "it was", "no it was" or "not right it was" (`::test_a_fixed_word_kind_is_taken_only_after_it_was`). No statement, no config read.
- **The first small rule is live** (2026-11-27; `match.SYNONYMS` `right`, `not_right`, `none`; `::test_todays_corpus_answers_as_before`): "yes" answers a
  tag question's Right and "no" its Not right, a standing question first; every item of before answers as before (1f's collision sweep holds, its
  `right`, `not_right` and `none` words removed from the set it compares). "No" at a kind question then asks which kind.
- **The review tools carry a kind question's kinds in `kinds` only** (2026-11-27; `review_mcp.item_out`, `_choices`, `_which_kind`, `KINDS_SAID` 20;
  `::test_the_review_tools_carry_kinds_only_on_a_kind_question`): never in `options` or the not-understood list; no schema, description or GUIDE
  changes (the 1f hashes hold). A bare "not right" on a kind or nothing-fits question is refused with "Which kind was it? You can say …" (the filed
  kind left out, at most `KINDS_SAID` named, then "or another kind of work") and stages nothing; nothing is stored as a question, so the next
  utterance that names a kind decides it. A tag answer's words are read back only from a label equal to `followups.tag_stage`'s for one of the
  item's own `answer_ids` (`_answer_of`, `_answer_words`); a kind is said "it was <his name>"; a Claude-staged correction's own tag row says nothing
  (`_claude_words`).
- **The voice guide's kind entry is his first kind** (2026-11-27; `aloud/guide.example_kind`, `tests/test_voice_guide.py::_run`): "it was <his first
  kind>", left out when his list holds none.

**Stage 1t's fix pass** (2026-11-27, after the listening; replaces the lead's ruling 6, "what are the options at a tag question is not built")

- **"What are the options" at a tag question naming kinds is taken like the time question's** (`match.kinds_followup`, `_followup_ask`, `assist.review_row`,
  `assist._kinds_said`, `review_mcp._which_kind`; `::test_the_options_ask_is_taken_at_a_tag_question_naming_kinds`,
  `::test_asked_for_the_options_a_tag_question_names_its_kinds`): `FOLLOWUP_ASKS` are taken at a time question and at an item with a named `kind:<key>` option, only
  in a Review-mode session with the assistant on (with it off, as before: not understood; `turns.py` is not edited). The reply is `q_took_options` at a
  time question and "Which kind was it? You can say …" at a tag question (the filed kind left out, "none of them" last at "found no kind", which also ends
  the tools' refusal of a bare not right there); nothing is staged and the item stays. A signal question is not understood, as before. The guide lists the ask
  at a tag question (`d_f_tag_options`, state `review followup tag assist`, same phrase, src and expect as the time entry).
- **The not-understood help names "the kind it was", never the kinds** (`review_mcp._choices`, `SAID["kind_it_was"]`;
  `::test_the_not_understood_help_names_the_kind_at_a_tag_question`): "You can say right, not right, the kind it was, or not sure, or tap."
- **A tag answer Claude staged is read back in the rule's own words** (`review_mcp._tag_row_words`, `_claude_words`;
  `::test_a_model_staged_tag_answer_is_read_back_in_the_rules_words`): "Staged: it was Research.", "Staged: right.", "Staged: none of them.", "Staged: not sure.";
  read only from a `followups.TAG_LABELS` answer label whose answer the record holds, else "answer to a question". A signal's not right reads "Staged: not
  right." (as the typed path's `o_not_right`), and the filed kind named reads "Staged: right." (the rule stages Right's own row for it), so the two paths cannot drift.
- **A kind's forms hold its name and key as `normalise` reads them** (`match._kind_forms`; `::test_a_kind_named_with_a_filler_word_or_a_dashed_key_is_taken`): a
  name with a filler word ("Just admin") or a dashed key is taken bare and after "it was"; one match or none.
- **Review aloud's fixed table has no plan row; a plan at a Review item is a sentence Claude reads** (2026-11-28, the plan by voice, stage 3, C13; `aloud/turns.py` untouched, `match.CHANGES`' plan rows are
  Assist mode's only and `_NOT_IN_REVIEW` holds the three "what's planned" asks): with sentences through Claude on, the edit tool's `plan` field (`review_mcp.edit`, the aloud mode's `focus_edit`) stages
  `<id>:plan` beside any decision and decides nothing (the item in front stays undecided); with sentences off, "plan it for Friday" at a Review item is "I heard “plan it for friday”, which isn't an answer here.", as "make it due Friday" is.
  Tests: `tests/test_plan_voice_edit.py::test_focus_edit_plans_in_review_mode_and_decides_nothing`, `::test_with_sentences_off_plan_it_at_a_review_item_is_not_understood`,
  `tests/test_plan_voice_fast.py::test_review_mode_never_tries_a_plan_row`.
- **A turn may carry the calendar's screen, `{from, to, day}`, and nothing else on the say route changes** (2026-11-29, the calendar's Edit menu and Talk; `api.say_body`, `_say_screen`, `aloud_say`, `core.turn(screen=)`,
  `assist.take`, `assist._T.screen`, `MatchState.screen`; `tests/test_screen_voice.py::test_say_body_takes_a_screen_and_refuses_a_bad_one`, `::test_the_route_passes_a_screen_only_when_sent`): the field is an object with exactly
  `from` and `to` (and `day`), ISO days (an impossible date is refused), `from <= to`, at most 400 days apart (`dates.SCREEN_MAX_DAYS`), `day` null or inside the span; anything else is `SAY_ONE`, as for the other optional fields;
  `screen: null` counts as absent. `say_body` keeps it for a spoken or typed turn only, a tap keeps none, and `aloud_say` passes `screen=` to `core.turn` only when one was sent, so a say without it calls `core.turn` exactly as
  before. It reaches `assist.take` in Assist mode only: `turns.take` and the Review sentence path never get it (`aloud/turns.py` is untouched), and a Review-only session's answer is the same with and without a screen
  (`::test_a_review_only_say_is_the_same_with_and_without_a_screen`).
- **The screen is kept on the turn's row, `aloud_turns.screen_json`, not on the session's** (2026-11-29; `db.MIGRATIONS["aloud_turns"]["screen_json"]`, `assist.hand_off`, `assist.screen_of`): a column of `aloud_sessions`
  fails both golden walks at "aloud start" (`session.start` returns the whole session row and the golden file records it, and it is never re-recorded), and a per-turn value belongs on the turn's row. `hand_off` writes it, as compact
  sorted JSON, inside the hand-off's own write, only when a screen came (a turn without one runs exactly the statements it ran before); every other turn's value is NULL, which is how "a turn without the field clears it". The turn's
  tools and the server's second read of the model's view read it by the turn's number (`screen_of(conn, session_id, seq)`, None for a value that is not a screen or a file without the column). It is kept as long as the turn's row
  is, as `heard` is (it is not nulled at close: `session.close_claude` and `CLAUDE_COLS` are pinned by statement differentials); it holds three dates. The column is additive, with no version bump, and is the first of four on the turn's row and a fifth on `assistant_read` (`claude_mode`, `named_json`, `fed_strangers` and `assistant_read.strangers` follow it, see `assistant.md`; `__main__._not_migrated` names a missing one for an old file). Test: `::test_the_screen_is_on_the_turns_row_only_for_a_sentence_to_claude_and_cleared_without_one`.
- **Screen words are fixed phrases only in Assist mode AND only on a turn that carries a screen** (2026-11-29; `dates.SCREEN_DAY` "this day", "that day", "the day on screen", `dates.SCREEN_SPAN` "on screen", "the days on screen",
  "these days", `dates.screen_word(text, window=)`, `match._screen_words`, `_slot`): a `<day>` slot takes a day word, a `<window>` slot a day or span word, and a window's day word may carry a leading "on " (a span word never does:
  "on on screen" is none). Without a screen the words are matched exactly as before the stage, because off the Calendar tab "plan it for that day" must still reach Claude, who may know the day from the talk so far; the guide's
  screen entries therefore run only in the states "calendar start" and "calendar focus heard", which carry a screen. Review mode never reads one whatever the state holds. Tests: `::test_review_mode_never_reads_a_screen_word`,
  `::test_a_turn_without_a_screen_is_as_before` (every screen-word phrase matched as at `c9cae66`), `::test_the_guide_lists_the_screen_phrases`.
- **Three refusals, said in fixed words, and a screen day is checked by the row's own rules** (2026-11-29; `dates.SCREEN_PROBLEMS`, `dates.screen_window`, `views.PROBLEMS`, `assist.SAID` `no_screen_day`, `no_screen`, `day_passed`,
  `assist._payload`): "No day is selected on the calendar." (a screen with no `day`; nothing is staged), "The calendar is not on the screen." (a screen word with no screen: reachable only through the model's own view call)
  and "That day has passed." (a day word for a passed day, or a span whose end has passed; a span that began before today is read from today, `Window("screen", max(from, today), to, start == today)`). A plan for a passed or too
  distant selected day is refused in the plan's own words (`plans.PAST`, `plans.FAR`), a due move by the rule "move it to <day>" has (`due_past`, `too_far`), a Later by `after_today`; a compound ("plan the second one for this
  day") is refused before the focus moves; with the focus unheard the plan asks first and holds the day. A backward view (`added`, `freed`) takes no screen word and answers `no_window`. Tests:
  `::test_plan_it_for_this_day_stages_the_selected_day`, `::test_move_it_to_this_day_stages_the_due_date`, `::test_no_selected_day_is_said_and_nothing_is_staged`, `::test_a_passed_or_far_selected_day_is_refused_in_the_plans_own_words`,
  `::test_whats_due_and_planned_this_day_and_on_screen`, `::test_asks_without_a_screen_or_on_a_passed_day`, `::test_a_voice_plan_for_this_day_on_an_unheard_focus_asks_and_holds_the_day`, `::test_the_new_words_pass_the_checks`.
- **A suggested link of no known kind is asked "Link it, or not related?", and its answers are heard in natural words only with ONE suggestion on the card** (2026-11-29; `spoken.TEMPLATES` `q_link_any`,
  `q_link_any_n`, `o_has_step_*`, `o_frees_*`, `spoken._question`; `match.LINK_SYNONYMS`, `LINK_NAMES`, `_link_yes`, `_loose_ok`): `LINK_SYNONYMS` are read only for an option `<name>:<E>` of a link answer's name and only
  when the item offers exactly one such option and one `not_related:`; with two suggestions only the ordinal template words ("for the first, this one is a step of the other") answer, and "dismiss it" never reaches a proposal's
  `dismiss:<E>`. A plain yes is `link:<E>` only with no `rec` offered and a `step:<E>` of the same suggestion (never "and yes"). `LINK_SYNONYMS` are deliberately NOT in `match.FIXED` (two pins of FIXED against the base
  would break; only a tag question reads FIXED and it offers no link answer). The old ordinal words "the {nth} is a step of it" / "waits on it" are gone on a two-suggestion card. Tests:
  `tests/test_link_question_voice.py::test_a_kind_any_link_card_asks_the_links_question`, `::test_each_phrase_names_its_one_option`, `::test_a_proposals_dismiss_takes_no_card_phrase`,
  `::test_yes_is_link_only_on_a_kind_any_suggestion`, `::test_two_suggestions_take_only_the_ordinal_words`, `::test_every_other_card_asks_what_it_asked`.
- **"Link it" on a suggestion of no known kind stages nothing and is answered "Which way?"; a way is said back from the staged row** (2026-11-29; `review_mcp.decide`, `_which_way`, `_kind_any`, `_way_said`, `SAID` `which_way`,
  `edited`; `spoken.change(..., own=)`, `TEMPLATES` `c_has_step`, `c_frees`): the twin of 1t's "Which kind was it?" (`_which_kind`): `decide` raises `_fail(_which_way(...))` before the rule runs, so no question is stored
  and the tray is untouched; the card's own option words are the choices (long by ear on a two-suggestion card, unpinned). A way (`step`, `has_step`, `waits`, `frees`) on a kind-`any` suggestion is said "Staged: making it a
  step of <other>." (and "making <other> a step of it", "wait on"), read from the row through `spoken.change` with `own` the card's task, and marks the answer as data (the other task's name). A known kind's `link`, `same`,
  `merge`, `not_related` keep today's words ("Linked."). Tests: `tests/test_link_question_voice.py::test_link_it_on_kind_any_asks_which_way_and_the_next_words_decide`, `::test_each_way_is_said_back_with_its_direction`,
  `::test_a_known_kinds_link_and_the_same_task_say_todays_words`, `::test_change_in_words_without_own_is_as_before_and_with_own_says_the_direction`, `::test_the_new_words_pass_the_spoken_checks`.
- **Keep says "Kept, and not linked to the other task." only on a card whose unanswered suggestion is of kind `any`** (2026-11-29, reworded 2026-12-11
  when Keep came to leave such a link unlinked, `review.md`; `review_mcp.SAID["kept_unlinked"]`, `_keep_unlinks`; it was `kept_link`, "Kept. The suggested
  link still waits, so it comes back."): said on a known kind's card it changed a recorded answer in the golden walk (step 131, Keep on a `part_of` card),
  so the spoken line is kind `any` only, and a known kind's Keep still leaves its link waiting. The guide lists "link it",
  "not related" and "the other is a step of this one" in the matcher state "review link". Tests: `tests/test_link_question_voice.py::test_keep_on_a_link_card_says_it_is_left_unlinked`,
  `::test_the_guide_lists_the_link_cards_answers`, `::test_what_are_the_options_names_link_first_then_the_ways`.
