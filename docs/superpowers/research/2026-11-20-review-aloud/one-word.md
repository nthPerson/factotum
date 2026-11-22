# One-word answers through the real detector and the real ear (measured 2026-11-21, Review aloud stage 5, task 5)

Whether a one-word answer ("done", "keep", "yes") said after a card comes through the page's detector as one utterance and
comes back from the ear as that word. Measured with `tools/aloud_words.py` (it builds the timelines, runs the browsers through
`tools/aloud_words.mjs` and `tools/aloud_words.html`, and hears what they hand on). Free: no Claude run, no database, nothing
written outside the run's own folder.

## How it was measured

- **The words.** `done`, `keep`, `yes`, `no`, `drop`, `undo`, `next`, `apply`, `stop`, `later friday`, each read as "Done." …
  "Later friday." (no comma) by the real reading voice (`speech.voice_for`: Kokoro fp32 on the GPU, the owner's install) in
  `af_heart`, `am_michael` and `bf_emma`, at speeds 0.85, 1.0 and 1.2 (the worker's new `speed`), resampled to 48 kHz and scaled
  by 0, -12 and -24 dB. At gain 0 the clips measure -19.2 to -23.1 dBFS RMS (Kokoro's own level, its short silences included).
- **The timeline.** One 48 kHz mono PCM16 WAV per voice (about 7 minutes): each case in a window of its own, 1.0 s before the
  clip and 2.5 s after it, everything under a noise floor at -60 dBFS RMS (never digital silence). The same timeline carries the
  cases that must not become an answer: 5 s of the floor alone; three cough-length bursts at -20 and three at -10 dBFS RMS
  (200 ms of noise low-passed at about 1.6 kHz, a 20 ms attack, an exponential fall); the last 600 ms of "Keep, done, or drop?"
  (`spoken.TEMPLATES["q_task"]`, a question the app asks, ending on an answer's word) in the same voice at -30 dBFS RMS. A
  calibration word ("Done.", 1.0x, 0 dB) opens the timeline and maps the browser's clock onto it.
- **The browser.** Chromium 1228 (playwright-core, headless) with `--use-fake-device-for-media-stream
  --use-file-for-fake-audio-capture=<timeline>.wav%noloop`: the fake capture worked, so no injected microphone was needed. The
  page asks the microphone with the app's constraints (echo cancellation, noise suppression and automatic gain control on) and
  runs the vendored detector (`@ricky0123/vad-web` 0.0.31, Silero v5) with the app's options and the values `aloud.tune.page`
  gives (or `--set`). The short-answer cut is the page's own `aloudFrame`, cut out of `factotum/web/app.js` by the brace rule
  of `tests/test_aloud_page.py::_fn` and run with a stub `aloud` and `aloudEndNow` (pause, which submits, then listen again).
  The three voices ran at once, one browser each, in real time.
- **The ear.** Every utterance the detector handed on went to the real ear (`speech.ear_for`: faster-whisper large-v3-turbo,
  int8_float16 on the GPU, behind its voice gate, no hint words), then through `match.normalise`, then `match.match` on a task
  item whose suggested answer is Keep (the options `spoken` gives such an item: yes, done, keep, later, drop, pin, long-term).
- **Pass.** Gains 0 and -12 dB, every word, voice and speed (180 cases): exactly one utterance starting in the case's window
  and heard as the word, normalised. -24 dB (90 cases) is reported, not required. The floor: no utterance. A cough: none, or
  one heard as nothing the server would take. The voice's tail: none, or one heard as nothing or one `turns._echoed` takes.

## Results with today's values

Values: `minSpeechMs` 128, `preSpeechPadMs` 320, `redemptionMs` 1100, `positiveSpeechThreshold` 0.3,
`negativeSpeechThreshold` 0.25, `shortSpeechMs` 1500, `shortEndMs` 500 (the code defaults; the owner's config sets none).

| | Required (0 and -12 dB) | -24 dB (reported) |
|---|---|---|
| Detected as exactly one utterance, in its window | **180 of 180** | **90 of 90** |
| Heard as the word (the brief's pass) | 158 of 180 | 76 of 90 |
| Taken by the matcher as the word's own answer ("Keep it", "Drop it" are) | 162 of 180 | 79 of 90 |
| Taken as a DIFFERENT answer | **none** | **none** |

Must not become an answer: **24 of 24 hold**. No utterance from the floor alone, none from any of the 18 coughs (at -10 dBFS
neither), no misfire anywhere. The voice's tail at -30 dBFS was an utterance in each voice, heard as "Drop." and taken by
`_echoed` (it began during the tail, `after_ms` 0, and "drop" is the tail's last word): the server would drop it as the app's
echo. The tool's `after_ms` for this case is 0 by construction (the utterance starts inside the clip), while the page never
sends less than `echoTailMs` (400): so the case shows the echo rule's text comparison (a whole-word suffix of the tail), not
its timing. The page never listens while a clip plays and waits those 400 ms after, so on the page this case starts later
than here; how much of a real room's echo is left by then is not measured.

The `--quick` run (af_heart, 1.0x, 0 and -12 dB) passed 20 of 20 and 8 of 8.

What failed, per voice (gains 0 / -12 / -24 dB, speeds 0.85 / 1.0 / 1.2; "ok" omitted):

| Voice | Required passed | -24 dB passed | What the ear heard instead |
|---|---|---|---|
| af_heart | 58 of 60 | 26 of 30 | keep as "Keep it" (1.2x at -12 dB; 0.85x and 1.2x at -24), stop 0.85x as "is stop." (-12, -24), apply 0.85x as "and apply." (-24) |
| am_michael | 56 of 60 | 28 of 30 | keep as "Keeper" (0 dB 1.0x and 1.2x, -24 dB 1.0x), apply 0.85x as "Reply" (all three gains) |
| bf_emma | 44 of 60 | 22 of 30 | keep in every cell ("and keep.", "Heep.", "Tape.", "Keep it."), stop at 0.85x and 1.2x ("Let's stop.", "They stop.", "Stop it."), apply 0.85x as "supply", drop at 0.85x and 1.2x ("The drop.", "You drop.", "Drop it."), next 0.85x -12 as "You next.", no 0.85x -24 as "You know." |

Every failure is the ear's word, not the detector's cut: every case was one utterance, no word was split in two, none was
missed, none ran into the next window. The words that fail are the same few in every run (keep, apply, stop, drop; most in
bf_emma, most at 0.85x and 1.2x), and their misreadings sit in the ear's usual score range (log probability -0.07 to -1.06;
the required words' median is -0.22), so `LOW_LOGPROB` (-1.0) does not catch them. None of them became another answer: each
was either still the same answer ("Keep it", "Drop it") or nothing the matcher takes, which the owner hears as "I heard …,
which isn't an answer here" and says again.

**The same words fail with no browser at all.** `python tools/aloud_words.py --config … --out DIR --ear-only` sends each of
the 90 clean clips (3 voices, 10 words, 3 speeds, gain 0) straight to the ear at 16 kHz under the same -60 dBFS floor, with
`preSpeechPadMs` (320 ms) of it before the word and `shortEndMs` (500 ms) after (what the detector's pad and the short cut hand
on), with no browser and no detector. Run twice (fix round 1, after Task 5b's matcher; the same 75 both times, the noise being
seeded), it gave **75 of 90 heard as the word**, and by the server's reading 79 taken as the word's own answer ("Keeper." and
"Keep it." are), 2 taken loose and acted on at once ("is stop.", "and keep."), 1 taken loose and asked first ("The drop."), 8
not taken, none as another answer:

| Voice | Heard as the word | Not heard as the word (gain 0) |
|---|---|---|
| af_heart | 27 of 30 | keep 1.2x "Keep it.", undo 1.2x "And do.", stop 0.85x "is stop." |
| am_michael | 27 of 30 | keep 1.0x "Keeper.", apply 0.85x "Reply", stop 0.85x "Is darp." |
| bf_emma | 21 of 30 | keep at all three speeds ("and keep.", "Heep.", "Keep it."), no 0.85x "You know.", drop 0.85x "The drop." and 1.2x "Drop it.", apply 0.85x "supply", stop 0.85x "Let's stop" and 1.2x "Stop it." |

They are the same words in the same voices that failed through the browser. So these are the synthetic voice's
pronunciations as this ear reads them; the detector's values cannot change them. (bf_emma is British English: Kokoro's "Keep."
in that voice is the hardest word here.) An earlier one-off script that was not kept, with another noise seed, gave 78 of 90 on
the same clips; the table above is the tool's.

Other figures, today's run: frames over the positive threshold per utterance 11 to 42 (median 17, so even the shortest word
was about three times `minSpeechMs`); clip sent to the ear 1.18 to 2.21 s (median 1.38 s: pad, word, the short cut's quiet);
the ear took 175 ms (median, at most 217 ms); utterance start against the word's onset, mapped through the calibration word,
-94 to +271 ms (median +13 ms).

**The browser's gain control levels the input.** With `autoGainControl` on (as the page asks), the words at -12 dB and -24 dB
reached the detector at the same peak level, and those at 0 dB about 6 dB higher. Median peak of the utterances the detector
handed on, all speeds: af_heart -5.6 / -11.2 / -11.1 dBFS at 0 / -12 / -24 dB, am_michael -4.6 / -10.4 / -9.9, bf_emma -4.2 /
-11.1 / -10.0. These were worked out after the run from its saved utterances (`detector-<voice>.json`), with the tool's own
`judge` and a stand-in ear (a peak does not depend on the ear), not printed by the run itself; since fix round 1 the tool records
each utterance's `peak_dbfs` and prints these medians by gain at the end of every browser run, but the full run was not repeated
to show it. (The first version of this note quoted af_heart 1.0x alone, -8.3 to -13.3 dBFS at both gains, from a one-off script
that was not kept.) So the gain sweep tested Chromium's gain control as much as the detector: in this setup a quiet word is
lifted before the detector sees it, which is why -24 dB did as well as 0 dB. Safari's processing on the phone is not this one.

## Values tried (Step 6), each a full run

Each candidate was laid over the one before, in the brief's order. Required: heard as the word, of 180; then of 90 at -24 dB;
"same answer" counts the matcher's reading.

| Run | Values changed | Detected one (req / -24) | Heard as word (req / -24) | Same answer (req / -24) | Must not hold | Misfires |
|---|---|---|---|---|---|---|
| today | (none) | 180 / 90 | 158 / 76 | 162 / 79 | 24 of 24 | 0 |
| 1 | `min_speech_ms` 96 | 180 / 90 | 158 / 77 | 161 / 80 | 24 of 24 | 0 |
| 2 | + `short_end_ms` 400 | 180 / 90 | 159 / 74 | 162 / 76 | 24 of 24 | 0 |
| 3 | + `positive_speech_threshold` 0.25, `negative_speech_threshold` 0.2 | 180 / 90 | 159 / 76 | 163 / 78 | 24 of 24 | 0 |
| 4 | + `pre_speech_pad_ms` 480 | 180 / 90 | 156 / 76 | 162 / 78 | 24 of 24 | 0 |

What each changed:

- `min_speech_ms` 96: nothing measurable. No utterance came near the old floor (the fewest frames over the threshold in any
  utterance was 11, `minSpeechMs` 128 is 4), and there were no misfires to save.
- `short_end_ms` 400: each clip about 100 ms shorter (median 1.28 s, from 1.38); no word was cut in two ("later friday", the one
  two-word answer, stayed one utterance at every speed) and the ear's results moved within the run-to-run spread.
- The thresholds 0.25 / 0.2: no change in detection (the synthetic words score far above both), and none in what the floor,
  the coughs or the tail did.
- `pre_speech_pad_ms` 480: each clip about 130 ms longer than run 3's (median 1.44 s), 160 ms more of the floor before
  the word; two fewer heard as the word (156), am_michael the most ("Keeper." twice, "Is dark." for "Stop.", "Keep on."). A
  longer stretch of noise before the word gives the ear more room to put a word of its own there, if anything.

The run-to-run spread is real: the same timeline with the same values gives a slightly different clip each time (the 32 ms
frames fall at other places in the audio), and the ear's reading of a borderline word moves with it. Between today's run and
run 1 (whose one change is inert here), 13 of 270 word cells changed the words heard (after `match.normalise`) and 9
changed between pass and fail, while the totals moved by one. (That count came from a one-off comparison of the two runs'
`results.json` files that was not kept; the tool does not compare runs.) No candidate set is distinguishable from today's values on these figures.

**Kept: today's values, no default moved.** No candidate made every required case pass, because what fails is the ear's
reading of a few synthetic words, which no detector value reaches. The detector itself passed every required and every
reported case with today's values, and every must-not case held.

## What failed in the measuring and how it was got round

- `page.route` serves a page and its scripts, but the detector's worklet (`audioWorklet.addModule`) never reached a route
  handler, so `MicVAD.start()` waited for ever. The harness serves the page and the five vendored files from a small server of
  its own on 127.0.0.1 (a secure context, so `getUserMedia` works) with the media types `aloud.detector.FILES` names, and aborts
  every other request.
- The fake capture starts when the page opens the microphone; the browser's clock is mapped onto the timeline through the
  calibration word (offsets -0.04 to +0.13 s across the runs and voices).

## What this cannot say

- **Not the owner's voice, not a room, not a phone.** These are a synthetic voice's words played into Chromium's fake
  microphone on this machine. Kokoro's voices are clean, evenly loud and slightly slow (its "Keep." clip is 0.5 to 0.8 s with its own short silences); a person
  says "keep" shorter, softer at the end, in a room with reverberation and a fan, through the phone's microphone and Safari's
  own processing (not Chromium's). Detection held here with a wide margin (11 frames over the threshold at the least); with a
  real voice that margin is unknown, which is what the owner's field checklist (task 10) measures with `aloud-report`.
- **The ear's misreadings are of this voice.** Whether the ear hears the owner's "keep" as "keeper" or "keep it" is not
  answered here; the speech.md clips (af_heart only, one speed) were all heard right.
- **Echo in a real room.** Only one echo case (the voice's last 600 ms at -30 dBFS, during listening) was played; on the page
  the detector is deaf while a clip plays and for 400 ms after, so the real question is what reverberation is left after that,
  which a file cannot show.
- **The -24 dB case is lifted by Chromium's gain control** before the detector sees it; with the page's constraints that is
  also what the app does, but Safari's gain control may lift less or more.
- **Coughs here are shaped noise**, not coughs; a real cough, a laugh, a door, music or another voice were not played.

## After the matcher took the ear's extra word (Task 5b)

`match.match` now takes ONE word off the front of an utterance when the whole utterance is not an answer: one of `EAR_LEAD`
(`and`, `is`, `the`, `a`, `so`, `oh`), then a rest the function already takes as an option of the item or a fixed command
(`COMMANDS`, `CONTINUE`). It returns that match with `loose = True` and `words` = the rest. It never does it for a yes, a no (inside
a question or not), the suggested answer, a Later with a day, a bare day, a reminder or a time, and never takes off two words.
"keeper" is a word for Keep. In `turns._turn` a VOICE turn that is loose and closes (done, drop, a dismissal, a suggested answer that
closes) is asked first ("Did you say “done”? Yes or no?"), whatever the ear's score; a loose Keep, Stop, Apply and the like act as a
plain match does; a typed line is never asked. (`so` and `oh` are also stripped by `normalise` as fillers, so they never reach this
path.)

The same full run again (3 voices, 10 words, 3 speeds, 3 gains, today's detector values; free; the three browsers and two speech
workers were stopped by the tool, and `nvidia-smi` showed no process afterwards). The ear's readings move a little from run to run
(158 heard as the word again), so the figures below are this run's:

| Of the 180 required cases (0 and -12 dB) | |
|---|---|
| Taken as the word's own answer ("Keep", "Keeper", "Keep it", "Drop it"...) | 162 |
| Taken as a loose match and acted on at once (not a close): "and keep." x2, "is stop." x2 | 4 |
| Taken as a loose close and asked first: "The drop." x2 (bf_emma, 0.85x) | 2 |
| Still not taken | 12 ("Reply" x2, "supply" x2, "Let's stop." x2, "Stop it." x2, "Heep.", "Tape.", "Keep up.", "Keep them.") |
| Taken as a DIFFERENT answer | **0** |

Before this task the first 6 were "not taken" ("I heard ..., which isn't an answer here"); the 12 that remain are the ear's own
mishearings of the synthetic voice, which a lead word does not cover. At -24 dB (90, reported): 80 own, 1 loose ("and keep."),
9 not taken, none as another answer. The tool's own line reads "Taken by the matcher as the word's own answer: 168 of 180 required,
81 of 90" (it counts a loose match as the same answer; it was 162 and 79 before).

Must not become an answer: **24 of 24 still hold**. The floor and all 18 coughs gave no utterance. The voice's tail ("Keep, done, or
drop?", last 600 ms at -30 dBFS) was one utterance in each voice, heard as "Drop." with `after_ms` 0; `turns._echoed` still takes it
(a whole-word suffix of the tail), so the server drops it as the app's echo. What an extra word does to that tail, by the server's
rules: "Or drop." is also a whole-word suffix ("or" is not in `EAR_LEAD`), so inside the 1500 ms window it is the echo, and outside
it it is not an answer ("I heard ..."); "And drop." is not a suffix, so inside the window it is not the echo and it is a loose Drop,
which is asked first and stages nothing until a clear spoken yes (`tests/test_aloud_turns.py::test_an_and_drop_inside_the_echo_window_...`).
So an echo of the app's own question can at worst become a question, never a close.
