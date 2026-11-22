"""Review aloud's speech worker: one process that turns text into a WAV (the reading voice) or a short clip of the
owner's speech into text (the ear), run by path under the speech environment's own Python, never Factotum's:
`python -I worker.py --engine kokoro --models DIR --device auto|gpu|cpu --threads N`, or `--engine whisper --models
<home>/models/hf … --ear-model NAME --cpu-ear-model NAME` (one engine a process).

It imports only the standard library at its top and never `factotum`: the speech packages are imported inside
`load_kokoro` and `load_whisper`, so the suite runs it under Factotum's Python with `--engine silent`. It reads nothing
from the network; the model files are local (`local_files_only`).

The protocol is JSON lines. The first line on stdout says ready (`{"ready": true, "engine", "device", "model",
"voices", "load_ms"}`) or why not (`{"ready": false, "error"}`, exit 2). Then one request per stdin line and one
answer per stdout line, in order: `speak` (a base64 WAV, PCM16 mono; `speed` from 0.5 to 2.0, 1.0 when absent),
`hear` (base64 PCM16 little-endian mono at 16 kHz in; `text`, `logprob`, `speech_ms`, `ms` out, `text` "" when nothing
was heard), `voices`, `quit`; an engine
answers only the ops it has (`unknown op hear` from the reading voice, `unknown op speak` from the ear). An error
answers `{"id", "ok": false, "error"}` and the worker lives on. stdout carries protocol lines only: file descriptor 1 is
pointed at stderr before anything is loaded, so what a library or its native code prints lands on stderr, and the
protocol is written to a private duplicate of the original stdout.

A worker whose parent goes ends itself (part 5, task 7): `watch_parent` looks every PARENT_POLL_S whether the parent it
was started by is still its parent, and exits at once when not. The end of stdin ends a worker that is waiting for a
request, but not one in the middle of loading a model or of a request, and a service killed with SIGKILL leaves the
worker (in a process group of its own) behind; the watch is what ends that one. It compares with the parent's pid read
when the worker starts, never with 1: an orphan goes to init or to the nearest subreaper, whatever its pid.
"""
import argparse
import base64
import io
import json
import os
import sys
import threading
import time
import wave

RATE = 24000
MAX_TEXT = 1000
FILES = {"fp32": "kokoro-v1.0.onnx", "int8": "kokoro-v1.0.int8.onnx", "voices": "voices-v1.0.bin"}
CUDA, CPU = "CUDAExecutionProvider", "CPUExecutionProvider"
ORT_ERRORS = 3                         # onnxruntime's severity: 0 verbose … 3 error, 4 fatal
WARM_TEXT = "Ready."                    # spoken once while loading, never heard
EAR_RATE = 16000                        # what Whisper hears; the client resamples
MAX_PCM = 960_000                       # 30 s of PCM16 at 16 kHz: one Whisper window
SCRIPT = b"SCRIPT:"                     # the silent engine's scripted clip (the suite only)
SPEEDS = (0.5, 2.0)                     # a speak's `speed` (1.0 when absent): tools/aloud_words.py reads slower and faster
PARENT_POLL_S = 1.0                     # how often the worker looks whether its parent is still there (watch_parent)


def one_line(text, cap: int = 300) -> str:
    s = " ".join(str(text).split())
    return s[:cap]


def note(text: str) -> None:
    print(f"speech worker: {text}", file=sys.stderr, flush=True)


def wav(pcm16: bytes, rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm16)
    return buf.getvalue()


SILENT_MP3 = b"\xff\xfb\x90\x00" + bytes(413)      # the silent engine's MP3 per started second: plumbing only


def encode_mp3(pcm16: bytes, rate: int) -> bytes:
    """PCM16 mono as MP3 through soundfile's libsndfile (imported here: the worker's top is the standard library only)."""
    import numpy as np
    import soundfile as sf
    buf = io.BytesIO()
    sf.write(buf, np.frombuffer(pcm16, dtype="<i2"), rate, format="MP3", subtype="MPEG_LAYER_III")
    return buf.getvalue()


def pcm16(audio) -> bytes:
    """The model's float audio as little-endian PCM16: NaN made silence and an infinity full scale (`nan_to_num`) before
    the clip to ±1, so a sample the model got wrong is never cast from NaN (undefined) to an integer."""
    import numpy as np
    a = np.nan_to_num(np.asarray(audio, dtype=np.float32), nan=0.0, posinf=1.0, neginf=-1.0)
    return (np.clip(a, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()


class Silent:
    """An engine that needs no package: 0.06 s of zeros a word, for the suite."""

    def __init__(self):
        self.info = {"engine": "silent", "device": "cpu", "model": "silent"}

    def voices(self) -> list:
        return ["af_heart", "am_michael", "bf_emma"]

    def speak(self, text: str, voice: str, speed: float = 1.0) -> tuple:
        frames = int(int(0.06 * RATE) * len(text.split()) / speed)
        return bytes(2 * frames), RATE

    def hear(self, pcm: bytes, rate: int) -> dict:
        """A clip that starts with b"SCRIPT:" is a JSON object after it (trailing zero bytes ignored) giving `text` and
        `logprob`; anything else is nothing heard. For the suite only."""
        if not pcm.startswith(SCRIPT):
            return {"text": "", "logprob": None, "speech_ms": 0}
        said = json.loads(pcm[len(SCRIPT):].rstrip(b"\0").decode("utf-8"))
        return {"text": str(said.get("text", "")), "logprob": said.get("logprob"),
                "speech_ms": round(len(pcm) / 2 / rate * 1000)}


class KokoroEngine:
    def __init__(self, kokoro, device: str, model: str):
        self.k = kokoro
        self.info = {"engine": "kokoro", "device": device, "model": model}
        self._voices = list(kokoro.get_voices())

    def voices(self) -> list:
        return list(self._voices)

    def speak(self, text: str, voice: str, speed: float = 1.0) -> tuple:
        lang = "en-gb" if voice.startswith("b") else "en-us"     # every text is English
        audio, rate = self.k.create(text, voice=voice, speed=speed, lang=lang)
        return pcm16(audio), int(rate)


class WhisperEngine:
    """faster-whisper, always behind its voice-activity gate (`vad_filter=True`): with it silence and noise gave no
    segment at all; without it turbo heard "Thank you." in silence. No hot words and no initial prompt (noise came back
    as the hinted words), and `no_speech_prob` is not read (always 0.0 on turbo). Measured 2026-11-20, speech.md §4."""

    def __init__(self, model, device: str, name: str):
        self.m = model
        self.info = {"engine": "whisper", "device": device, "model": name}

    def voices(self) -> list:
        return []

    def hear(self, pcm: bytes, rate: int) -> dict:
        import numpy as np
        audio = np.frombuffer(pcm, "<i2").astype("float32") / 32768
        segments, info = self.m.transcribe(audio, language="en", beam_size=1, temperature=0.0,
                                           condition_on_previous_text=False, vad_filter=True, without_timestamps=True)
        segs = list(segments)
        text = " ".join(t for t in (s.text.strip() for s in segs) if t)
        if not text:
            return {"text": "", "logprob": None, "speech_ms": 0}
        return {"text": text, "logprob": round(min(s.avg_logprob for s in segs), 3),
                "speech_ms": round(float(info.duration_after_vad or 0) * 1000)}


def warm_ear(model) -> None:
    """One transcription of 0.5 s of zeros with the gate off (so the decoder really runs), the text thrown away, before
    the ready line: the first real hear is then not the slow one. On the GPU a missing CUDA library shows here, not at
    load. What it raises fails the load (or sends it to the CPU)."""
    import numpy as np
    segments, _ = model.transcribe(np.zeros(EAR_RATE // 2, dtype="float32"), language="en", beam_size=1,
                                   temperature=0.0, condition_on_previous_text=False, vad_filter=False,
                                   without_timestamps=True)
    list(segments)


def load_whisper(models: str, device: str, threads: int, model: str, cpu_model: str):
    """`model` (large-v3-turbo) on the GPU, int8_float16, when it is there (`auto`) or asked for (`gpu`) and ctranslate2
    sees a CUDA device; else, or when that load or its warm-up fails (noted on stderr), `cpu_model` (small.en) int8 on
    the CPU with `threads` threads (turbo on the CPU took 2.5 s a word; measured 2026-11-20). The models come from the
    Hugging Face cache under `models` (`<models>/hub`, the same place HF_HOME=<models> names), never the network."""
    import ctranslate2
    from faster_whisper import WhisperModel
    root = os.path.join(models, "hub") if models else None
    if device in ("auto", "gpu"):
        n = 0
        try:
            n = ctranslate2.get_cuda_device_count()
        except Exception as e:  # noqa: BLE001 - no CUDA runtime is no GPU
            note(f"CUDA could not be asked ({one_line(e)}); using the CPU")
        if n > 0:
            try:
                m = WhisperModel(model, device="cuda", compute_type="int8_float16", download_root=root,
                                 local_files_only=True)
                warm_ear(m)
                return WhisperEngine(m, "gpu", model)
            except Exception as e:  # noqa: BLE001 - any failure here means the CPU
                note(f"the GPU ear failed ({one_line(e)}); using the CPU")
        elif device == "gpu":
            note("no CUDA device; using the CPU")
    m = WhisperModel(cpu_model, device="cpu", compute_type="int8", cpu_threads=threads, download_root=root,
                     local_files_only=True)
    warm_ear(m)
    return WhisperEngine(m, "cpu", cpu_model)


def warm_up(engine) -> None:
    """One short sentence in the first voice, the audio thrown away, before the ready line: the first real speak is
    then not the slow one (0.49 s against 0.14 s on the GPU, measured 2026-11-20). What it raises fails the load."""
    names = engine.voices()
    if not names:
        raise RuntimeError("the voices file holds no voice")
    engine.speak(WARM_TEXT, names[0])


def load_kokoro(models: str, device: str, threads: int):
    """fp32 on the GPU when it is there (`auto`) or asked for (`gpu`); else, or when that session fails, fp32 on the
    CPU with `threads` threads, int8 only when the fp32 file is missing (under onnxruntime-gpu int8 on the CPU took
    about 2.4 s for twelve words, fp32 at 6 threads 0.61 s; measured 2026-11-20). Warmed up before it returns."""
    paths = {k: os.path.join(models, v) for k, v in FILES.items()}
    if not os.path.isfile(paths["voices"]):
        raise RuntimeError(f"the voices file is missing: {paths['voices']}")
    if not (os.path.isfile(paths["fp32"]) or os.path.isfile(paths["int8"])):
        raise RuntimeError(f"the model is missing: {paths['fp32']}")
    import onnxruntime as rt
    from kokoro_onnx import Kokoro
    rt.set_default_logger_severity(ORT_ERRORS)

    def options(n: int = 0):
        so = rt.SessionOptions()
        so.log_severity_level = ORT_ERRORS
        if n > 0:
            so.intra_op_num_threads = n
        return so

    sess, where, model = None, "cpu", ""
    has_cuda = CUDA in rt.get_available_providers()
    if device in ("auto", "gpu") and os.path.isfile(paths["fp32"]) and (has_cuda or device == "gpu"):
        try:
            if hasattr(rt, "preload_dlls"):
                rt.preload_dlls()                                # CUDA and cuDNN from the nvidia-* wheels
            s = rt.InferenceSession(paths["fp32"], sess_options=options(), providers=[CUDA, CPU])
            if CUDA in s.get_providers():
                sess, where, model = s, "gpu", "fp32"
            else:
                note("the GPU session came up without CUDA; using the CPU")
        except Exception as e:  # noqa: BLE001 - any failure here means the CPU
            note(f"the GPU session failed ({one_line(e)}); using the CPU")
    elif device == "gpu":
        note("no fp32 model for the GPU; using the CPU")
    if sess is None:
        model = "fp32" if os.path.isfile(paths["fp32"]) else "int8"
        sess = rt.InferenceSession(paths[model], sess_options=options(threads), providers=[CPU])
    engine = KokoroEngine(Kokoro.from_session(sess, paths["voices"]), where, model)
    warm_up(engine)
    return engine


def _send(out, obj: dict) -> None:
    out.write(json.dumps(obj) + "\n")
    out.flush()


def _audio(req: dict):
    """The request's clip as PCM16 bytes, or the error to answer."""
    if req.get("rate") != EAR_RATE:
        return None, f"not {EAR_RATE // 1000} kHz"
    b64 = req.get("pcm")
    if not isinstance(b64, str) or not b64:
        return None, "no audio"
    if len(b64) > 4 * ((MAX_PCM + 2) // 3):                  # too long before a byte is decoded
        return None, "audio over 30 seconds"
    try:
        pcm = base64.b64decode(b64, validate=True)
    except ValueError:                                           # binascii.Error is a ValueError
        return None, "no audio"
    if not pcm:
        return None, "no audio"
    if len(pcm) % 2:
        return None, "not PCM16"
    if len(pcm) > MAX_PCM:
        return None, "audio over 30 seconds"
    return pcm, None


def _hear(engine, req: dict) -> dict:
    rid = req.get("id")
    pcm, err = _audio(req)
    if err:
        return {"id": rid, "ok": False, "error": err}
    t = time.perf_counter()
    try:
        got = engine.hear(pcm, EAR_RATE)
    except Exception as e:  # noqa: BLE001 - the engine's message, and the worker lives on
        return {"id": rid, "ok": False, "error": one_line(e) or type(e).__name__}
    ms = round((time.perf_counter() - t) * 1000)
    return {"id": rid, "ok": True, "text": got["text"], "logprob": got["logprob"], "speech_ms": got["speech_ms"],
            "ms": ms}


def _answer(engine, voices: set, req: dict) -> dict:
    rid, op = req.get("id"), req.get("op")
    if op == "voices":
        return {"id": rid, "ok": True, "voices": engine.voices()}
    if op not in ("speak", "hear") or not hasattr(engine, op):
        return {"id": rid, "ok": False, "error": f"unknown op {op}"}
    if op == "hear":
        return _hear(engine, req)
    text, voice = req.get("text"), req.get("voice")
    if not isinstance(text, str) or not text.strip():
        return {"id": rid, "ok": False, "error": "no text"}
    if len(text) > MAX_TEXT:
        return {"id": rid, "ok": False, "error": f"text over {MAX_TEXT} characters"}
    if not isinstance(voice, str) or voice not in voices:
        return {"id": rid, "ok": False, "error": f"unknown voice {voice}"}
    fmt = req.get("format", "wav")
    if fmt not in ("wav", "mp3"):
        return {"id": rid, "ok": False, "error": f"unknown format {one_line(fmt, 40)}"}
    speed = req.get("speed", 1.0)
    if isinstance(speed, bool) or not isinstance(speed, (int, float)) or not SPEEDS[0] <= speed <= SPEEDS[1]:
        return {"id": rid, "ok": False, "error": f"speed not a number from {SPEEDS[0]} to {SPEEDS[1]}"}
    t = time.perf_counter()
    try:
        pcm, rate = engine.speak(text, voice) if speed == 1.0 else engine.speak(text, voice, float(speed))
    except Exception as e:  # noqa: BLE001 - the engine's message, and the worker lives on
        return {"id": rid, "ok": False, "error": one_line(e) or type(e).__name__}
    try:
        if fmt == "mp3":
            if isinstance(engine, Silent):
                data = SILENT_MP3 * max(1, -(-len(pcm) // (2 * rate)))
            else:
                data = encode_mp3(pcm, rate)
        else:
            data = wav(pcm, rate)
    except Exception as e:  # noqa: BLE001 - the encoder's message, and the worker lives on
        return {"id": rid, "ok": False, "error": ("mp3 could not be made: " if fmt == "mp3" else "") + (one_line(e) or type(e).__name__)}
    ms = round((time.perf_counter() - t) * 1000)
    return {"id": rid, "ok": True, fmt: base64.b64encode(data).decode("ascii"),
            "seconds": round(len(pcm) / 2 / rate, 2), "ms": ms}


def watch_parent(ppid: int, poll_s: float = PARENT_POLL_S, getppid=None, exit_=None,
                 stop: "threading.Event | None" = None) -> threading.Thread:
    """A daemon thread that ends the process (`os._exit(0)`, at once: no cleanup can hang on a model or a pipe) when its
    parent is no longer `ppid`: the parent died and the worker was handed to init or a subreaper. Started first thing in
    `main`, so it watches through the load too. `getppid`, `exit_` and `stop` are for a test only (the real `os.getppid`
    and `os._exit` when absent, never stopped): a test passes its own instead of patching `os`, so a failed assertion can
    never leave a thread that calls the real `os._exit` inside pytest."""
    getppid = getppid or os.getppid
    exit_ = exit_ or os._exit

    def look():
        while not (stop.wait(poll_s) if stop is not None else time.sleep(poll_s)):
            if getppid() != ppid:
                exit_(0)
                return                                           # only when exit_ is not the real one (a test)
    t = threading.Thread(target=look, daemon=True, name="parent-watch")
    t.start()
    return t


def serve(engine, inp, out) -> int:
    info = engine.info
    _send(out, {"ready": True, "engine": info.get("engine"), "device": info.get("device"), "model": info.get("model"),
                "voices": engine.voices(), "load_ms": info.get("load_ms")})
    voices = set(engine.voices())
    while True:
        line = inp.readline()
        if not line:
            return 0                                             # end of stdin
        if not line.strip():
            continue
        try:
            req = json.loads(line)
        except ValueError:
            req = None
        if not isinstance(req, dict):
            _send(out, {"id": None, "ok": False, "error": "not JSON"})
            continue
        if req.get("op") == "quit":
            _send(out, {"id": req.get("id"), "ok": True})
            return 0
        _send(out, _answer(engine, voices, req))


def main(argv=None) -> int:
    watch_parent(os.getppid())
    # The protocol gets a private copy of stdout; descriptor 1 (and Python's sys.stdout) become stderr, so nothing a
    # library prints, in Python or in native code, can land between two protocol lines.
    proto = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    p = argparse.ArgumentParser(prog="worker.py")
    p.add_argument("--engine", choices=("kokoro", "whisper", "silent"), required=True)
    p.add_argument("--models", default="")
    p.add_argument("--device", choices=("auto", "gpu", "cpu"), default="auto")
    p.add_argument("--threads", type=int, default=6)
    p.add_argument("--ear-model", default="large-v3-turbo")
    p.add_argument("--cpu-ear-model", default="small.en")
    try:
        a = p.parse_args(argv)
    except SystemExit as e:                                      # argparse has said why on stderr
        if not e.code:
            return 0                                             # --help
        _send(proto, {"ready": False, "error": "bad command line (the worker's stderr says why)"})
        return 2
    t = time.perf_counter()
    try:
        if a.engine == "silent":
            engine = Silent()
        elif a.engine == "whisper":
            engine = load_whisper(a.models, a.device, a.threads, a.ear_model, a.cpu_ear_model)
        else:
            engine = load_kokoro(a.models, a.device, a.threads)
    except Exception as e:  # noqa: BLE001 - whatever stops the load is the one line the client shows
        msg = one_line(e) or type(e).__name__
        note(f"not ready: {msg}")
        _send(proto, {"ready": False, "error": msg})
        return 2
    engine.info["load_ms"] = round((time.perf_counter() - t) * 1000)
    note(f"ready: {engine.info}")
    try:
        return serve(engine, sys.stdin, proto)
    except BrokenPipeError:
        return 0                                                 # the client went away


if __name__ == "__main__":
    sys.exit(main())
