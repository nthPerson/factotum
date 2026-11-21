# Speech on this machine (stage 0, task 0.2; measured 2026-11-20)

Local speech-to-text (the ear) and text-to-speech (the voice) installed with pip alone into a venv of their own,
measured on this machine, and one spoken sample of a real Review item for the owner to hear. Throwaway: the
numbers decide the plan of stage 2 (read aloud) and stage 3 (listening). Script:
`probe/speech_measure.py` (run under the speech venv with `-I`; it never imports Factotum).

Machine at the time: RTX 3070 8 GB (0 MiB in use before and after every run), Intel Core Ultra 9 285H (16 logical
CPUs), 47 GB RAM, WSL2, Python 3.12.3, driver CUDA 13.3; system `libcublas.so.12` (12.0.2) in
`/usr/lib/x86_64-linux-gnu`; no cuDNN, no ffmpeg, no espeak-ng binary. Nothing needed `sudo` or `apt`.

How every number was taken: `time.perf_counter` (monotonic; WSL's wall clock jumped once during a download, by
-4 s). "Load" is cold (a fresh process, files in the page cache after the first fetch). "First call" is the first
synthesis or transcription after the load. "Median" is the median of three warm repeats after the first call.
VRAM is `nvidia-smi --query-gpu=memory.used` for the whole card (WSL shows no per-process figure; nothing else was
on the card). RSS is `/proc/self/status` VmRSS (VmHWM for the peak). One model per process, one process at a time.

## 1. What was installed

Venv: `/home/robert/.local/share/factotum-speech/venv` (`python3 -m venv`, pip only).

| Package | Version | Why |
|---|---|---|
| faster-whisper | 1.2.1 | the ear |
| ctranslate2 | 4.9.0 | faster-whisper's runtime (sees CUDA: 1 device; float16, int8_float16, int8 … on cuda) |
| kokoro-onnx | 0.6.1 | the voice; pulls `espeakng-loader` 0.2.4 and `phonemizer` 3.6.0, which **bundle espeak-ng**: no system package needed |
| onnxruntime-gpu | 1.26.0 (replaces `onnxruntime` 1.32.0, see below) | Kokoro on the GPU; also faster-whisper's Silero VAD (on the CPU) |
| soundfile | 0.14.0 (bundled libsndfile 1.2.2) | WAV and MP3 writing |
| numpy | 2.5.5 | |
| av | 19.0.2 | faster-whisper's file decoder (see the failure below) |
| nvidia-cublas-cu12 | 12.9.3.13 | cuBLAS for both runtimes |
| nvidia-cudnn-cu12 | 9.28.1.4 | cuDNN, for onnxruntime-gpu |
| nvidia-cuda-runtime-cu12, -cufft-cu12, -curand-cu12, -nvjitlink-cu12, -cuda-nvrtc-cu12 | 12.9.x / 11.4.1.4 / 10.3.10.19 | pulled by `onnxruntime-gpu[cuda,cudnn]` |

The brief's install line (`faster-whisper kokoro-onnx soundfile numpy nvidia-cublas-cu12 nvidia-cudnn-cu12==9.*`)
installed cleanly in 44 s and gave a 2.6 GB venv, but its onnxruntime (1.32.0) is CPU-only, so Kokoro could not
use the GPU. To measure the GPU, `onnxruntime` was uninstalled and `onnxruntime-gpu[cuda,cudnn]==1.26.0` installed:
**1.26.0 is the newest onnxruntime-gpu built for CUDA 12**; 1.27.0 and later need CUDA 13 wheels
(`nvidia-cudnn-cu13`, `nvidia-cuda-runtime` 13), which would put a second CUDA stack beside ctranslate2's. The swap
added 0.9 GB. `pip check` now says faster-whisper and kokoro-onnx "require onnxruntime, which is not installed":
metadata only, since `onnxruntime-gpu` provides the same `onnxruntime` module and both work. A real extra would have
to name one of the two distributions per machine (`speech[gpu]` / `speech[cpu]`).

Every CPU timing below ran on onnxruntime 1.32.0 (before the swap); every Kokoro GPU timing on onnxruntime-gpu 1.26.0.

### Disk

| What | Size |
|---|---|
| venv after the swap | 3.5 GB (of it: `nvidia/` 2.8 GB: cuDNN 1.1 GB, cuBLAS 0.8 GB, cuFFT 0.3 GB, NVRTC 0.2 GB, cuRAND 0.2 GB; onnxruntime-gpu 0.44 GB) |
| venv with the brief's line only (CPU onnxruntime) | 2.6 GB |
| faster-whisper `large-v3-turbo` (`mobiuslabsgmbh/faster-whisper-large-v3-turbo`, float16 CT2) | 1.6 GB |
| faster-whisper `small.en` (`Systran/faster-whisper-small.en`) | 0.46 GB |
| Kokoro `kokoro-v1.0.onnx` / `kokoro-v1.0.int8.onnx` / `voices-v1.0.bin` | 326 MB / 92 MB / 28 MB |
| samples | 2.5 MB |
| **Total under `/home/robert/.local/share/factotum-speech`** | **5.9 GB** (the pip download cache, 2.3 GB, was deleted afterwards) |

Where the models are: the two Whisper models in the Hugging Face cache at
`/home/robert/.local/share/factotum-speech/models/hf/hub/` (`HF_HOME` set there; nothing landed in
`~/.cache/huggingface`); Kokoro's three files in `/home/robert/.local/share/factotum-speech/models/kokoro/`, from the
kokoro-onnx GitHub release `model-files-v1.0` (sha256 7d5df8ec… fp32, 6e742170… int8, bca610b8… voices). The script
runs with `HF_HUB_OFFLINE=1` and `HF_HUB_DISABLE_TELEMETRY=1`: no measurement downloads or sends anything.

## 2. The voice (Kokoro-82M through kokoro-onnx)

Sentences, all from a copy of the database through `review_pass.begin_or_resume` + `view` / `entry` (31 items in
the pass, all with a `spoken` card):

- **the first item's `say`**: a group of four new tasks from one recording, 235 characters, 39 words, 15.3 s of
  audio. It is also the longest `say` in the queue, so "first" and "longest" are the same text (two rows below give
  two independent measurements of it);
- **twelve words**: a "linked task changed" `say` holding one task name and a day, 73 characters, 6.1 s of audio;
- **the longest's first sentence**: 6 words, 2.0 s, as a worker that speaks sentence by sentence would start.

Voice `af_heart`, speed 1.0. Kokoro has no streaming for a single batch: the time to the finished WAV is the time to
the first audio. A text splits into batches only past 510 phonemes; none of these did.

| Device, model, threads | Load | 12 words: first call / **median** | Longest (39 words): median | First sentence (6 words): median | Real-time factor (12 w) | Memory |
|---|---|---|---|---|---|---|
| CPU, fp32, default (16) | 0.92 s | 1354 / **1433 ms** | 3082 ms (3729 in the other row) | 638 ms | 0.23 | RSS 1.1 GB |
| CPU, fp32, 4 threads | 0.68 s | 1113 / **1113 ms** | 2941 ms | 418 ms | 0.18 | RSS 1.1 GB |
| CPU, fp32, 6 threads | 0.72 s | 889 / **930 ms** | 2228 ms | 353 ms | 0.15 | RSS 1.1 GB |
| CPU, fp32, 8 threads | 0.72 s | 990 / **959 ms** | 2305 ms | 388 ms | 0.16 | RSS 1.1 GB |
| CPU, fp32, 16 threads | 0.87 s | 1300 / **1321 ms** | 3229 ms | 605 ms | 0.22 | RSS 1.1 GB |
| CPU, int8, default (16) | 0.56 s | 1157 / **1107 ms** | 2911 ms | 429 ms | 0.18 | RSS 0.86 GB |
| CPU, int8, 6 threads | 0.45 s | 664 / **652 ms** | 1774 ms | 237 ms | 0.11 | RSS 0.86 GB |
| **GPU, fp32** | 1.43 s | 177 / **169 ms** | 353 ms (first call 668) | 86 ms | 0.027 | VRAM 677 MiB loaded, **1203 MiB** after use; RSS 1.2 GB |
| GPU, int8 | 1.05 s | 7140 / **6895 ms** | 13661 ms | 2929 ms | 1.13 | unusable: 547 Memcpy nodes, the int8 ops run on the CPU |

Reading it:

- On this hybrid CPU onnxruntime's default (all 16 logical CPUs) is the slowest; **6 threads is the best** (the six
  performance cores). A worker should set `intra_op_num_threads` (6 here; a config key, since it is per machine).
- **GPU fp32: 0.17 s for a twelve-word sentence, 0.35 s for the longest card.** The card that comes next can be made
  while the owner decides on the current one, so on the GPU the voice is never what he waits for.
- CPU int8 at 6 threads makes the twelve-word sentence in 0.65 s and a first sentence in 0.24 s. int8 changes the
  voice slightly (the WAV lengths differ by about 1 %); whether he hears a difference is his call.
- The output is 24 kHz mono. **WAV PCM16: 48 KB per second of audio** (294,956 bytes for the 6.1 s sentence,
  735,276 for 15.3 s). Encoding the WAV in memory: 1 to 5 ms.
- **MP3 through soundfile works** (libsndfile 1.2.2 in the soundfile 0.14 wheel; `format="MP3",
  subtype="MPEG_LAYER_III"`): 50,976 bytes for the 6.1 s sentence (about 66 kbit/s, a sixth of the WAV), encoded in
  **32 to 54 ms** (median over three, per run); 77 to 135 ms for 15.3 s. Over the tunnel to the phone that is
  worth it for long cards; for one short confirmation WAV costs nothing to make.
- Phonemisation runs on espeak-ng bundled in `espeakng-loader`: no `apt install espeak-ng`.

Intelligibility check (not a quality judgement): the three samples transcribed back through `large-v3-turbo` matched
the text word for word but for a person's name spelt another way (both spellings are common), "Four" heard as "For" in
the male voice, and the closing question's "?" written as ".": the question intonation is weak.

## 3. The sample to hear

The first Review item's `say`, then its `basis`, then its `question`, as one WAV (24 kHz PCM16, Kokoro fp32 on the CPU)
in three voices:

| Voice | Kokoro's description | File | Length |
|---|---|---|---|
| `af_heart` | American English, female (Kokoro's best-graded voice) | `/home/robert/.local/share/factotum-speech/samples/review-first-item-af_heart.wav` | 17.7 s |
| `bf_emma` | British English, female | `/home/robert/.local/share/factotum-speech/samples/review-first-item-bf_emma.wav` | 15.8 s |
| `am_michael` | American English, male | `/home/robert/.local/share/factotum-speech/samples/review-first-item-am_michael.wav` | 19.4 s |

They hold the owner's real task names and stay outside git.

## 4. The ear (faster-whisper)

No recording of the owner exists, so the clips were made by the voice (`af_heart`, Kokoro fp32), resampled to
16 kHz mono PCM16: "Keep.", "Done.", "Drop.", "Later, Friday." (each also padded with 0.4 s of silence before and
after), "Can you repeat that?", one sixteen-word command ("Push this one to next Wednesday afternoon and remind me
about it at nine tomorrow morning."), the twelve-word Review sentence above (a task name with a course code and a
number), 3 s of digital silence, 3 s of white noise at -20 dBFS RMS. All decodes: `language="en"`,
`condition_on_previous_text=False`, faster-whisper's defaults otherwise (beam 5, temperature fallback on), no VAD
unless the row says so. Clips are passed as float32 arrays.

### Speed and memory (hot words off)

| Model, device, compute | Load (cold) | First call | One word ("keep", 0.7 s): median | One word padded: median | Sixteen words (5.1 s) | Twelve-word Review sentence (6.1 s) | Memory held |
|---|---|---|---|---|---|---|---|
| **turbo, GPU, int8_float16** | 2.5 s | 371 ms | **193 ms** (done 188, drop 192) | 209 ms | **285 ms** | 318 ms | **VRAM 1145 MiB** after load, 1227 MiB in use; RSS 1.0 to 1.3 GB, peak 1.75 GB during load |
| turbo, GPU, float16 | 2.1 s | 479 ms | 192 ms (done 195, drop 204) | 210 ms | 304 ms | 318 ms | VRAM 2105 MiB after load, 2251 MiB in use |
| turbo, GPU, int8_float16, beam 1 | 2.4 s | 355 ms | **173 ms** (done 168, drop 169) | 195 ms | 252 ms | 249 ms | as int8_float16 |
| **small.en, CPU, int8** (CT2 default threads) | 0.67 s | 705 ms | **656 ms** (done 656, drop 658) | 678 ms | **883 ms** | 879 ms | RSS 0.57 GB after load, 1.2 GB in use |
| small.en, CPU, int8, 8 threads | 0.69 s | 663 ms | 632 ms | 659 ms | 839 ms | 840 ms | RSS 0.73 GB |
| small.en, CPU, int8, 6 threads, beam 1 | 0.67 s | 617 ms | **565 ms** | 587 ms | 744 ms | 753 ms | RSS 0.66 GB |
| turbo, CPU, int8, 8 threads | 2.0 s | 2548 ms | 2478 ms | 2559 ms | 2727 ms | 2945 ms | RSS 1.7 to 2.0 GB |

Whisper pads every clip to 30 s, so a one-word clip costs most of a sentence: about 0.19 s on the GPU and 0.6 s on
the CPU whatever is said. turbo on the CPU (2.5 s) is too slow to be the fallback; `small.en` is.

### What it heard

Without hot words, every speech clip came back right on all three models: "Keep." "Done." "Drop." (once "drop,"),
"Later Friday.", "Can you repeat that?", the sixteen words exactly (with "9" for "nine"), and the twelve-word Review
sentence right but for one word ("A link task changed" for "A linked task changed") on turbo; small.en also got the
course code and number right. Padding with 0.4 s of silence changed no word and cost 10 to 20 ms. These are clean
synthetic clips: they say nothing about the owner's voice, accent or kitchen.

### Silence, noise and hot words

| Clip | Hot words | turbo GPU int8_float16 | turbo GPU float16 | small.en CPU int8 |
|---|---|---|---|---|
| silence | none | "Thank you." (avg_logprob -0.25) | "Thank you." (-0.22) | "You" (no_speech 0.88, -0.62) |
| noise | none | "." (-0.84) | "Thank you." (-0.71) | "You" (no_speech 0.85, -0.98) |
| silence | `keep done drop later` | "you" (-0.95) | "you" (-0.96) | "you" (no_speech 0.53) |
| noise | `keep done drop later` | **"drop later"** (-1.04) | **"drop later"** (-0.92) | "you" (no_speech 0.55) |
| silence | a task name (5 words) | **the first four words of the task name**, one digit wrong (-0.65) | **the first four words of the task name** (-0.46) | **the task name less its verb** (no_speech 0.61) |
| noise | a task name | **the first four words of the task name** (-0.62) | same (-0.57) | **the task name less its verb** (no_speech 0.55) |

**Yes: hot words make noise and silence come back as those words**, on every model. With the verbs, white noise
became "drop later" on turbo, which a matcher would take as a decision. With a task name, silence and noise became
that task's name on all three. Hot words on real speech changed nothing that mattered (lower case, no full stop, one
"DONE"); they did not help either, since every clip was already right without them.

The scores cannot gate it:

- **`no_speech_prob` is 0.0 on every turbo segment**, silence included (the `<|nospeech|>` token is in its vocabulary;
  the turbo model simply never predicts it). It is useless as a filter on turbo.
- On small.en it works without hot words (0.85 to 0.88 on silence and noise against at most 0.15 on speech) but hot
  words pull it down to 0.53 to 0.61, below faster-whisper's default threshold of 0.6 in half the cases.
- `avg_logprob` overlaps: the hallucinated "Thank you." on silence scored -0.22 to -0.25, better than every real
  one-word answer (-0.45 to -0.99).
- Temperature fallback (on by default) shows as outliers: 480 ms for noise with the verbs, 3.5 s for noise on
  small.en, when the first decode's log-probability fell below -1.

**The voice-activity gate does it.** With `vad_filter=True` (faster-whisper's bundled Silero VAD, on the CPU, default
parameters) turbo int8_float16 returned **no segment at all for silence and noise, in 3.5 to 4 ms, under every hot-word
condition**, and kept every speech clip, one-word clips included, with the same words and timings (182 to 220 ms).
The clips are synthetic and the noise white: the gate has to be tried again on his phone's microphone with a fan
running, since the design records that one-word answers were lost with the in-page detector's default thresholds.

## 5. The worker shape

`speech_measure.py worker`: the parent starts `venv/bin/python -I speech_measure.py child …` with `LD_LIBRARY_PATH`
set to the seven `nvidia/*/lib` directories of the venv's wheels, the child loads turbo int8_float16 on `cuda`,
decodes one clip to warm, says ready on stdout (JSON lines), answers one request ("done" clip, hot words on), and
exits on `quit`. Three runs:

| Run | GPU before | Child sees | Start to ready (load + warm) | Heard | VRAM loaded | VRAM after the child exits |
|---|---|---|---|---|---|---|
| 1 | 0 MiB | 1 CUDA device | 3.16 s | "done", 179 ms | 1227 MiB | 0 MiB |
| 2 | 0 MiB | 1 | 3.09 s | "done", 191 ms | 1227 MiB | 0 MiB |
| 3 | 0 MiB | 1 | 3.03 s | "done", 189 ms | 1227 MiB | 0 MiB |

Median start to ready **3.09 s**: start the worker when the session starts, not at the first word. All the VRAM comes
back when the process ends (read right after `wait()`), which is the design's reason for a process.

Which CUDA libraries load (from the child's `/proc/self/maps`, fourth run):

- with the wheels' path: `libcublas.so.12` and `libcublasLt.so.12` **from the venv's `nvidia/cublas/lib`** (12.9);
- without it (the plain ear runs above): the system's `/usr/lib/x86_64-linux-gnu/libcublas.so.12.0.2.224`. On this
  machine faster-whisper on the GPU works with no `LD_LIBRARY_PATH` at all, because a CUDA toolkit's cuBLAS is
  installed system-wide;
- **cuDNN is never loaded by ctranslate2 4.9 for Whisper**, with or without the path. The cuDNN wheel (1.1 GB) is
  needed only by onnxruntime-gpu, which loads it itself with `onnxruntime.preload_dlls()` (no environment variable).

So the worker's environment is still the safe choice (another person's machine may have no system cuBLAS), and it is
one `env=` on `subprocess.Popen` from the API: no systemd `Environment=` line, since the API is not the process that
needs it.

## 6. What failed or surprised

1. **The brief's install line gives no Kokoro on the GPU**: `kokoro-onnx` pulls CPU onnxruntime. GPU needs
   `onnxruntime-gpu`, and the newest one for CUDA 12 is 1.26.0. The two distributions cannot both be installed.
2. **faster-whisper 1.2.1 cannot decode a file with av 19.0.2**: `decode_audio` calls `av.open(…,
   metadata_errors="ignore")` and av 19 has no such argument (`TypeError`). Passing a float32 array works; reading a
   WAV with soundfile works. A worker that is sent raw PCM never meets it; one that decodes WebM or a file must pin
   `av<19` (not tried) or decode itself.
3. **GPU int8 Kokoro is 40 times slower than GPU fp32** (int8 ops have no CUDA kernel; onnxruntime copies to the CPU).
4. **turbo's `no_speech_prob` is always 0.0** (§4).
5. **Hot words write themselves over noise** (§4).
6. onnxruntime-gpu prints two warnings when Kokoro loads on CUDA (17 Memcpy nodes; ScatterND "only guarantees to be
   correct if indices are not duplicated"); the audio was right. A worker should set the session's log level to
   errors so they do not reach its stderr every start.
7. The faster-whisper model name `large-v3-turbo` resolves to `mobiuslabsgmbh/faster-whisper-large-v3-turbo`, a
   third-party conversion (float16 weights, MIT like Whisper).

## 7. What still needs the owner's real voice

- His three to five one-word answers and "later Friday" / "next Tuesday" said into the phone, in the kitchen, with the
  extractor fan on and off: accuracy of turbo and small.en on his voice, and whether the VAD gate (Silero, in the
  worker, default thresholds) keeps every one-word answer. The in-page detector's thresholds are a separate question
  (task 0.3).
- Real noise: the fan, a tap running, music, someone else talking, the voice's own audio from the phone's speaker
  coming back into the microphone. Whether any of it passes the gate and comes back as a hot word.
- Task names and people's names as he says them, with and without hot words: whether the card's names help at all
  once the gate is on (on clean clips they did not).
- Which voice, at which speed, and whether int8 on the CPU sounds worse than fp32 (the three samples are fp32).
- The question at the end of a card: Kokoro's question intonation is weak ("Keep them all?" came back as a statement).

## 8. Recommendation

- **Ear**: faster-whisper `large-v3-turbo` on the GPU, `int8_float16` (1.15 GB VRAM, 0.19 s a word, 0.29 s a sentence,
  beam 1 saves 20 to 70 ms), always behind `vad_filter=True` (or the same Silero gate), no hot words until his
  recordings show they help, `temperature=0` only so a bad clip cannot take seconds (not measured; the outliers in §4 are the fallback), and no trust in `no_speech_prob`.
- **Voice**: Kokoro-82M fp32 through onnxruntime-gpu 1.26 on the GPU (1.2 GB VRAM, 0.17 s for twelve words), voice
  chosen by the owner from the three samples, sentence by sentence, the next card made ahead; MP3 for long cards. Both models in one worker hold about 2.4 GB of the 8 GB card.
- **Fallback**: no GPU or no room on it: `small.en` int8 on the CPU (0.57 to 0.66 s a word, 0.74 to 0.88 s a sentence)
  and Kokoro **int8 on the CPU with 6 threads** (0.65 s for twelve words, 0.24 s for a first sentence); both in the
  same worker, chosen at start by whether ctranslate2 and onnxruntime see CUDA.
