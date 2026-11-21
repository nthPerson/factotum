"""Throwaway measurement of local speech for Review aloud (stage 0, task 0.2; 2026-11-20).

Runs ONLY under the speech venv (/home/robert/.local/share/factotum-speech/venv by default), never under
Factotum's own venv, and never imports Factotum. The sentences come from a JSON file written beforehand by
Factotum's code on a COPY of the database (keys: first {say, basis, question}, twelve, longest,
task_name_hint); this script holds no sentence of the owner's.

    PY=/home/robert/.local/share/factotum-speech/venv/bin/python
    $PY -I speech_measure.py env                                   # what the venv sees (providers, CUDA)
    $PY -I speech_measure.py tts --device cpu --model fp32 SENTENCES.json OUT_DIR
    $PY -I speech_measure.py tts --device gpu --model fp32 SENTENCES.json OUT_DIR
    $PY -I speech_measure.py sample SENTENCES.json SAMPLES_DIR      # the first item in three voices
    $PY -I speech_measure.py clips SENTENCES.json CLIPS_DIR         # 16 kHz mono test clips made by the voice
    $PY -I speech_measure.py ear --model large-v3-turbo --device cuda --compute int8_float16 SENTENCES.json CLIPS_DIR OUT_DIR
    $PY -I speech_measure.py worker SENTENCES.json CLIPS_DIR OUT_DIR   # the recogniser in a child process

The venv: faster-whisper kokoro-onnx soundfile numpy nvidia-cublas-cu12 'nvidia-cudnn-cu12==9.*', then for Kokoro on the
GPU `pip uninstall onnxruntime && pip install 'onnxruntime-gpu[cuda,cudnn]==1.26.0'` (the newest built for CUDA 12).
Files are read with soundfile, never faster_whisper.decode_audio (it fails with av 19: see speech.md §6).

Every timing is time.perf_counter (monotonic; WSL's wall clock jumps). Results go to OUT_DIR as JSON lines.
Model files are found under SPEECH_HOME (default /home/robert/.local/share/factotum-speech): models/kokoro/ and the
Hugging Face cache in models/hf (HF_HOME is set here before faster_whisper is imported).
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import statistics
import subprocess
import sys
import time

SPEECH_HOME = os.environ.get("SPEECH_HOME", "/home/robert/.local/share/factotum-speech")
os.environ.setdefault("HF_HOME", os.path.join(SPEECH_HOME, "models", "hf"))
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("HF_HUB_OFFLINE", "1")          # every model was fetched beforehand; nothing downloads here

KOKORO_DIR = os.path.join(SPEECH_HOME, "models", "kokoro")
KOKORO_MODELS = {"fp32": "kokoro-v1.0.onnx", "int8": "kokoro-v1.0.int8.onnx"}
VOICES = "voices-v1.0.bin"
SAMPLE_VOICES = ("af_heart", "bf_emma", "am_michael")   # one US female, one UK female, one US male
REPEATS = 3

# The ear's test clips: what the owner might say. None of these is the owner's text.
WORD_CLIPS = {"keep": "Keep.", "done": "Done.", "drop": "Drop.", "later_friday": "Later, Friday."}
PHRASE_CLIPS = {
    "repeat": "Can you repeat that?",
    # sixteen words, a command the owner might give on a card
    "sixteen": "Push this one to next Wednesday afternoon and remind me about it at nine tomorrow morning.",
}
HOTWORDS = "keep done drop later"


# ---------------------------------------------------------------- helpers

def now() -> float:
    return time.perf_counter()


def median_ms(xs: list[float]) -> float:
    return round(statistics.median(xs) * 1000, 1)


def gpu_used_mib() -> int | None:
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=20).stdout.strip()
        return int(out.splitlines()[0])
    except Exception:
        return None


def rss_mib() -> tuple[float, float]:
    vals = {}
    with open("/proc/self/status") as f:
        for line in f:
            if line.startswith(("VmRSS", "VmHWM")):
                k, v = line.split(":")
                vals[k] = int(v.split()[0]) / 1024
    return round(vals.get("VmRSS", 0), 1), round(vals.get("VmHWM", 0), 1)


def emit(out_dir: str, name: str, rec: dict) -> None:
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, name + ".jsonl"), "a") as f:
        f.write(json.dumps(rec) + "\n")
    print(json.dumps(rec), flush=True)


def load_sentences(path: str) -> dict:
    with open(path) as f:
        return json.load(f)


def nvidia_lib_dirs() -> list[str]:
    """The lib directories of the nvidia-* wheels in this venv (cuBLAS, cuDNN, …)."""
    import site
    dirs = []
    for sp in site.getsitepackages():
        dirs += sorted(glob.glob(os.path.join(sp, "nvidia", "*", "lib")))
    return dirs


def resample(x, src: int, dst: int):
    """Band-limited resampling by FFT (what scipy.signal.resample does), for short clips."""
    import numpy as np
    n = int(round(len(x) * dst / src))
    X = np.fft.rfft(x)
    m = n // 2 + 1
    Y = np.zeros(m, dtype=complex)
    k = min(len(X), m)
    Y[:k] = X[:k]
    return (np.fft.irfft(Y, n) * (n / len(x))).astype("float32")


def wav_bytes(audio, rate: int, subtype: str = "PCM_16", fmt: str = "WAV") -> bytes:
    import soundfile as sf
    buf = io.BytesIO()
    sf.write(buf, audio, rate, subtype=subtype, format=fmt)
    return buf.getvalue()


# ---------------------------------------------------------------- the voice

def kokoro(device: str, model: str, threads: int = 0):
    import onnxruntime as rt
    from kokoro_onnx import Kokoro
    providers = ["CUDAExecutionProvider", "CPUExecutionProvider"] if device == "gpu" else ["CPUExecutionProvider"]
    if device == "gpu" and hasattr(rt, "preload_dlls"):
        rt.preload_dlls()                     # loads CUDA / cuDNN from the nvidia-* wheels (onnxruntime-gpu ≥ 1.21)
    so = rt.SessionOptions()
    if threads:
        so.intra_op_num_threads = threads
    sess = rt.InferenceSession(os.path.join(KOKORO_DIR, KOKORO_MODELS[model]), sess_options=so, providers=providers)
    return Kokoro.from_session(sess, os.path.join(KOKORO_DIR, VOICES)), sess.get_providers()


def cmd_env(a) -> None:
    import onnxruntime as rt
    info = {"onnxruntime": rt.__version__, "providers": rt.get_available_providers(), "nvidia_lib_dirs": nvidia_lib_dirs()}
    try:
        import ctranslate2
        info["ctranslate2"] = ctranslate2.__version__
        info["ct2_cuda_devices"] = ctranslate2.get_cuda_device_count()
        info["ct2_cuda_compute_types"] = sorted(ctranslate2.get_supported_compute_types("cuda")) if info["ct2_cuda_devices"] else []
        info["ct2_cpu_compute_types"] = sorted(ctranslate2.get_supported_compute_types("cpu"))
    except Exception as e:  # noqa: BLE001
        info["ctranslate2_error"] = repr(e)
    info["LD_LIBRARY_PATH"] = os.environ.get("LD_LIBRARY_PATH", "")
    print(json.dumps(info, indent=1))


def cmd_tts(a) -> None:
    s = load_sentences(a.sentences)
    first = s["first"]["say"]
    longest = s["longest"]
    texts = {"first_say": first, "twelve": s["twelve"], "longest": longest}
    # the first sentence of the longest, as a worker that speaks sentence by sentence would start with
    texts["longest_first_sentence"] = longest.split(". ")[0] + "."
    voice = a.voice
    g0 = gpu_used_mib()
    t = now()
    k, providers = kokoro(a.device, a.model, a.threads)
    load = now() - t
    g1 = gpu_used_mib()
    tag = f"tts-{a.device}-{a.model}" + (f"-t{a.threads}" if a.threads else "")
    emit(a.out, tag, {"what": "load", "device": a.device, "model": a.model, "threads": a.threads, "providers": providers,
                      "load_ms": round(load * 1000, 1), "gpu_mib_before": g0, "gpu_mib_after": g1, "rss_mib": rss_mib()})
    for name, text in texts.items():
        t = now()
        audio, rate = k.create(text, voice=voice)
        cold = now() - t
        warm = []
        for _ in range(REPEATS):
            t = now()
            audio, rate = k.create(text, voice=voice)
            warm.append(now() - t)
        t = now()
        wav = wav_bytes(audio, rate)
        wav_ms = (now() - t) * 1000
        rec = {"what": "speak", "device": a.device, "model": a.model, "voice": voice, "sentence": name,
               "words": len(text.split()), "chars": len(text), "audio_s": round(len(audio) / rate, 2),
               "first_call_ms": round(cold * 1000, 1), "warm_ms": [round(x * 1000, 1) for x in warm],
               "warm_median_ms": median_ms(warm), "rtf": round(statistics.median(warm) / (len(audio) / rate), 3),
               "wav_bytes": len(wav), "wav_encode_ms": round(wav_ms, 2)}
        # MP3 through soundfile (libsndfile ≥ 1.1 has MPEG; the wheel bundles its own libsndfile)
        try:
            ts = []
            for _ in range(REPEATS):
                t = now()
                mp3 = wav_bytes(audio, rate, subtype="MPEG_LAYER_III", fmt="MP3")
                ts.append(now() - t)
            rec.update(mp3_ok=True, mp3_bytes=len(mp3), mp3_encode_median_ms=median_ms(ts))
        except Exception as e:  # noqa: BLE001
            rec.update(mp3_ok=False, mp3_error=repr(e)[:200])
        emit(a.out, tag, rec)
    g2 = gpu_used_mib()
    emit(a.out, tag, {"what": "end", "gpu_mib_loaded": g2, "rss_mib": rss_mib()})


def cmd_sample(a) -> None:
    s = load_sentences(a.sentences)
    f = s["first"]
    text = " ".join(x for x in (f["say"], f["basis"], f["question"]) if x)
    k, providers = kokoro(a.device, "fp32")
    os.makedirs(a.samples, exist_ok=True)
    for v in SAMPLE_VOICES:
        audio, rate = k.create(text, voice=v)
        path = os.path.join(a.samples, f"review-first-item-{v}.wav")
        with open(path, "wb") as fh:
            fh.write(wav_bytes(audio, rate))
        print(json.dumps({"voice": v, "path": path, "audio_s": round(len(audio) / rate, 2), "providers": providers}))


def cmd_clips(a) -> None:
    """16 kHz mono PCM16 clips made with the voice (no recording of the owner exists), plus silence and noise."""
    import numpy as np
    s = load_sentences(a.sentences)
    k, _ = kokoro("cpu", "fp32")
    os.makedirs(a.clips, exist_ok=True)
    texts = dict(WORD_CLIPS)
    texts.update(PHRASE_CLIPS)
    texts["twelve_real"] = s["twelve"]       # a real Review sentence that holds a task name (scratch only)
    made = {}
    for name, text in texts.items():
        audio, rate = k.create(text, voice=a.voice)
        x = resample(audio, rate, 16000)
        made[name] = x
        if name in WORD_CLIPS:
            pad = np.zeros(int(0.4 * 16000), dtype="float32")
            made[name + "_pad"] = np.concatenate([pad, x, pad])
    rng = np.random.default_rng(20261120)
    made["silence"] = np.zeros(3 * 16000, dtype="float32")
    noise = rng.standard_normal(3 * 16000).astype("float32")
    made["noise"] = (noise / np.sqrt(np.mean(noise ** 2)) * 10 ** (-20 / 20)).astype("float32")   # white, -20 dBFS RMS
    for name, x in made.items():
        import soundfile as sf
        sf.write(os.path.join(a.clips, name + ".wav"), np.clip(x, -1, 1), 16000, subtype="PCM_16")
        print(json.dumps({"clip": name, "seconds": round(len(x) / 16000, 2)}))


# ---------------------------------------------------------------- the ear

CLIP_ORDER = ["keep", "keep_pad", "done", "done_pad", "drop", "drop_pad", "later_friday", "later_friday_pad",
              "repeat", "sixteen", "twelve_real", "silence", "noise"]


def read_clip(clips: str, name: str):
    import soundfile as sf
    x, rate = sf.read(os.path.join(clips, name + ".wav"), dtype="float32")
    assert rate == 16000
    return x


def transcribe(model, x, hotwords: str | None, beam: int, vad: bool):
    segs, info = model.transcribe(x, language="en", beam_size=beam, hotwords=hotwords, vad_filter=vad,
                                  condition_on_previous_text=False)
    segs = list(segs)                       # the generator does the work
    return segs, info


def cmd_ear(a) -> None:
    from faster_whisper import WhisperModel
    s = load_sentences(a.sentences)
    conditions = [("none", None), ("verbs", HOTWORDS), ("task_name", s["task_name_hint"])]
    if a.only_none:
        conditions = conditions[:1]
    tag = (f"ear-{a.model}-{a.device}-{a.compute}" + (f"-beam{a.beam}" if a.beam != 5 else "") + ("-vad" if a.vad else "")
           + (f"-t{a.threads}" if a.threads else ""))
    g0, r0 = gpu_used_mib(), rss_mib()
    t = now()
    model = WhisperModel(a.model, device=a.device, compute_type=a.compute, cpu_threads=a.threads)
    load = now() - t
    g1, r1 = gpu_used_mib(), rss_mib()
    emit(a.out, tag, {"what": "load", "model": a.model, "device": a.device, "compute": a.compute, "beam": a.beam,
                      "vad": a.vad, "threads": a.threads, "load_ms": round(load * 1000, 1),
                      "gpu_mib_before": g0, "gpu_mib_after": g1, "rss_mib_before": r0, "rss_mib_after": r1})
    # the first transcription after a load is slower: time it alone
    x = read_clip(a.clips, "keep")
    t = now()
    transcribe(model, x, None, a.beam, a.vad)
    emit(a.out, tag, {"what": "first_call", "clip": "keep", "ms": round((now() - t) * 1000, 1)})
    for cond, hw in conditions:
        for name in CLIP_ORDER:
            x = read_clip(a.clips, name)
            times, segs = [], []
            for _ in range(REPEATS):
                t = now()
                segs, info = transcribe(model, x, hw, a.beam, a.vad)
                times.append(now() - t)
            text = " ".join(sg.text.strip() for sg in segs)
            emit(a.out, tag, {"what": "clip", "hotwords": cond, "clip": name, "clip_s": round(len(x) / 16000, 2),
                              "ms": [round(v * 1000, 1) for v in times], "median_ms": median_ms(times),
                              "text": text, "segments": len(segs),
                              "no_speech_prob": [round(sg.no_speech_prob, 3) for sg in segs],
                              "avg_logprob": [round(sg.avg_logprob, 3) for sg in segs]})
    emit(a.out, tag, {"what": "end", "gpu_mib_loaded": gpu_used_mib(), "rss_mib": rss_mib()})


# ---------------------------------------------------------------- the worker shape

def cmd_worker(a) -> None:
    """Parent: start the recogniser in a child whose environment carries the nvidia wheels' library path, read VRAM
    while it is loaded, ask it to leave, read VRAM after it has gone."""
    env = dict(os.environ)
    env["LD_LIBRARY_PATH"] = ":".join(nvidia_lib_dirs() + ([env["LD_LIBRARY_PATH"]] if env.get("LD_LIBRARY_PATH") else []))
    g0 = gpu_used_mib()
    t = now()
    child = subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), "child", a.sentences, a.clips],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
    ready = json.loads(child.stdout.readline())
    t_ready = now() - t
    g1 = gpu_used_mib()
    child.stdin.write(json.dumps({"hear": "done"}) + "\n")
    child.stdin.flush()
    heard = json.loads(child.stdout.readline())
    child.stdin.write("quit\n")
    child.stdin.flush()
    child.wait(timeout=60)
    t_exit = now()
    gaps = []
    g2 = gpu_used_mib()
    gaps.append(g2)
    emit(a.out, "worker", {"pid": child.pid, "gpu_mib_before": g0, "gpu_mib_loaded": g1, "gpu_mib_after_exit": g2,
                           "start_to_ready_ms": round(t_ready * 1000, 1), "child": ready, "heard": heard,
                           "exit_code": child.returncode, "ld_library_path_dirs": len(nvidia_lib_dirs())})


def cmd_child(a) -> None:
    import ctranslate2
    from faster_whisper import WhisperModel
    t = now()
    n = ctranslate2.get_cuda_device_count()
    model = WhisperModel("large-v3-turbo", device="cuda", compute_type="int8_float16")
    x = read_clip(a.clips, "keep")
    transcribe(model, x, None, 5, False)             # warm it
    with open("/proc/self/maps") as f:            # which CUDA libraries the process really loaded, and from where
        libs = sorted({ln.split()[-1] for ln in f if any(k in ln for k in ("libcudnn", "libcublas", "libcudart"))})
    print(json.dumps({"cuda_devices": n, "load_and_warm_ms": round((now() - t) * 1000, 1), "pid": os.getpid(),
                      "cuda_libs": libs}), flush=True)
    for line in sys.stdin:
        if line.strip() == "quit":
            break
        req = json.loads(line)
        x = read_clip(a.clips, req["hear"])
        t = now()
        segs, _ = transcribe(model, x, HOTWORDS, 5, False)
        print(json.dumps({"text": " ".join(sg.text.strip() for sg in segs), "ms": round((now() - t) * 1000, 1)}), flush=True)


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("env").set_defaults(fn=cmd_env)
    t = sub.add_parser("tts")
    t.add_argument("--device", choices=("cpu", "gpu"), default="cpu")
    t.add_argument("--model", choices=tuple(KOKORO_MODELS), default="fp32")
    t.add_argument("--voice", default="af_heart")
    t.add_argument("--threads", type=int, default=0)
    t.add_argument("sentences")
    t.add_argument("out")
    t.set_defaults(fn=cmd_tts)
    sm = sub.add_parser("sample")
    sm.add_argument("--device", choices=("cpu", "gpu"), default="cpu")
    sm.add_argument("sentences")
    sm.add_argument("samples")
    sm.set_defaults(fn=cmd_sample)
    c = sub.add_parser("clips")
    c.add_argument("--voice", default="af_heart")
    c.add_argument("sentences")
    c.add_argument("clips")
    c.set_defaults(fn=cmd_clips)
    e = sub.add_parser("ear")
    e.add_argument("--model", default="large-v3-turbo")
    e.add_argument("--device", default="cuda")
    e.add_argument("--compute", default="int8_float16")
    e.add_argument("--beam", type=int, default=5)
    e.add_argument("--threads", type=int, default=0)
    e.add_argument("--vad", action="store_true")
    e.add_argument("--only-none", action="store_true")
    e.add_argument("sentences")
    e.add_argument("clips")
    e.add_argument("out")
    e.set_defaults(fn=cmd_ear)
    w = sub.add_parser("worker")
    w.add_argument("sentences")
    w.add_argument("clips")
    w.add_argument("out")
    w.set_defaults(fn=cmd_worker)
    ch = sub.add_parser("child")
    ch.add_argument("sentences")
    ch.add_argument("clips")
    ch.set_defaults(fn=cmd_child)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
