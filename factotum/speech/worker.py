"""Review aloud's speech worker: one process that turns text into a WAV, run by path under the speech environment's own
Python (`python -I worker.py --engine kokoro --models DIR --device auto|gpu|cpu --threads N`), never Factotum's.

It imports only the standard library at its top and never `factotum`: the speech packages are imported inside
`load_kokoro`, so the suite runs it under Factotum's Python with `--engine silent`. It reads nothing from the network;
the model files are local.

The protocol is JSON lines. The first line on stdout says ready (`{"ready": true, "engine", "device", "model",
"voices", "load_ms"}`) or why not (`{"ready": false, "error"}`, exit 2). Then one request per stdin line and one
answer per stdout line, in order: `speak` (a base64 WAV, PCM16 mono), `voices`, `quit`; an error answers
`{"id", "ok": false, "error"}` and the worker lives on. stdout carries protocol lines only: file descriptor 1 is
pointed at stderr before anything is loaded, so what a library or its native code prints lands on stderr, and the
protocol is written to a private duplicate of the original stdout.
"""
import argparse
import base64
import io
import json
import os
import sys
import time
import wave

RATE = 24000
MAX_TEXT = 1000
FILES = {"fp32": "kokoro-v1.0.onnx", "int8": "kokoro-v1.0.int8.onnx", "voices": "voices-v1.0.bin"}
CUDA, CPU = "CUDAExecutionProvider", "CPUExecutionProvider"
ORT_ERRORS = 3                         # onnxruntime's severity: 0 verbose … 3 error, 4 fatal
WARM_TEXT = "Ready."                    # spoken once while loading, never heard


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

    def speak(self, text: str, voice: str) -> tuple:
        frames = int(0.06 * RATE) * len(text.split())
        return bytes(2 * frames), RATE


class KokoroEngine:
    def __init__(self, kokoro, device: str, model: str):
        self.k = kokoro
        self.info = {"engine": "kokoro", "device": device, "model": model}
        self._voices = list(kokoro.get_voices())

    def voices(self) -> list:
        return list(self._voices)

    def speak(self, text: str, voice: str) -> tuple:
        lang = "en-gb" if voice.startswith("b") else "en-us"     # every text is English
        audio, rate = self.k.create(text, voice=voice, lang=lang)
        return pcm16(audio), int(rate)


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


def _answer(engine, voices: set, req: dict) -> dict:
    rid, op = req.get("id"), req.get("op")
    if op == "voices":
        return {"id": rid, "ok": True, "voices": engine.voices()}
    if op != "speak":
        return {"id": rid, "ok": False, "error": f"unknown op {op}"}
    text, voice = req.get("text"), req.get("voice")
    if not isinstance(text, str) or not text.strip():
        return {"id": rid, "ok": False, "error": "no text"}
    if len(text) > MAX_TEXT:
        return {"id": rid, "ok": False, "error": f"text over {MAX_TEXT} characters"}
    if not isinstance(voice, str) or voice not in voices:
        return {"id": rid, "ok": False, "error": f"unknown voice {voice}"}
    t = time.perf_counter()
    try:
        pcm, rate = engine.speak(text, voice)
        data = wav(pcm, rate)
    except Exception as e:  # noqa: BLE001 - the engine's message, and the worker lives on
        return {"id": rid, "ok": False, "error": one_line(e) or type(e).__name__}
    ms = round((time.perf_counter() - t) * 1000)
    return {"id": rid, "ok": True, "wav": base64.b64encode(data).decode("ascii"),
            "seconds": round(len(pcm) / 2 / rate, 2), "ms": ms}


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
    # The protocol gets a private copy of stdout; descriptor 1 (and Python's sys.stdout) become stderr, so nothing a
    # library prints, in Python or in native code, can land between two protocol lines.
    proto = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    p = argparse.ArgumentParser(prog="worker.py")
    p.add_argument("--engine", choices=("kokoro", "silent"), required=True)
    p.add_argument("--models", default="")
    p.add_argument("--device", choices=("auto", "gpu", "cpu"), default="auto")
    p.add_argument("--threads", type=int, default=6)
    try:
        a = p.parse_args(argv)
    except SystemExit as e:                                      # argparse has said why on stderr
        if not e.code:
            return 0                                             # --help
        _send(proto, {"ready": False, "error": "bad command line (the worker's stderr says why)"})
        return 2
    t = time.perf_counter()
    try:
        engine = Silent() if a.engine == "silent" else load_kokoro(a.models, a.device, a.threads)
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
