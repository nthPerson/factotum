"""The speech worker as a process: run by path, isolated, under this Python with the `silent` engine (no package,
no GPU, no audio device). The `kokoro` engine is checked by hand and by `speech-check`, never here."""
import ast
import base64
import io
import json
import subprocess
import sys
import time
import wave

import pytest

from factotum.speech import WORKER

ALLOWED = {"argparse", "base64", "io", "json", "os", "sys", "threading", "time", "wave"}


def _start(tmp_path, *args):
    return subprocess.Popen([sys.executable, "-I", str(WORKER), *args], cwd=tmp_path, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def _session(tmp_path, lines: list[str]) -> tuple[list[str], int]:
    """Every request at once, then the stdout lines and the exit code."""
    p = _start(tmp_path, "--engine", "silent")
    try:
        out, _ = p.communicate("".join(line + "\n" for line in lines), timeout=5)
    finally:
        if p.poll() is None:
            p.kill()
    return out.splitlines(), p.returncode


def _ask(p, req) -> dict:
    p.stdin.write((req if isinstance(req, str) else json.dumps(req)) + "\n")
    p.stdin.flush()
    return json.loads(p.stdout.readline())


def test_the_worker_says_ready_with_its_voices(tmp_path):
    lines, code = _session(tmp_path, [])
    ready = json.loads(lines[0])
    assert ready["ready"] is True and ready["engine"] == "silent" and "af_heart" in ready["voices"]
    assert code == 0                                    # end of stdin exits 0


def test_speak_answers_a_wav(tmp_path):
    lines, _ = _session(tmp_path, [json.dumps({"id": 1, "op": "speak", "text": "Keep this one for Friday.",
                                               "voice": "af_heart"})])
    ans = json.loads(lines[1])
    assert ans["id"] == 1 and ans["ok"] is True and ans["seconds"] > 0 and "ms" in ans
    data = base64.b64decode(ans["wav"])
    assert data.startswith(b"RIFF")
    with wave.open(io.BytesIO(data)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, 24000)
        assert w.getnframes() == 5 * 1440               # 0.06 s a word at 24 kHz


def test_speak_speed(tmp_path):
    """`speed` in [0.5, 2.0], 1.0 when absent: the silent engine's length is divided by it; anything else is refused and the
    worker lives on (tools/aloud_words.py reads each word at 0.85, 1.0 and 1.2)."""
    def frames(ans):
        with wave.open(io.BytesIO(base64.b64decode(ans["wav"]))) as w:
            return w.getnframes()
    p = _start(tmp_path, "--engine", "silent")
    try:
        assert json.loads(p.stdout.readline())["ready"] is True
        say = {"op": "speak", "text": "Keep this one now.", "voice": "af_heart"}
        plain = _ask(p, {"id": 1, **say})
        one = _ask(p, {"id": 2, **say, "speed": 1.0})
        two = _ask(p, {"id": 3, **say, "speed": 2.0})
        assert plain["ok"] and one["ok"] and two["ok"]
        assert frames(plain) == frames(one) == 4 * 1440 and frames(two) == frames(one) // 2
        assert len(base64.b64decode(two["wav"])) - 44 == (len(base64.b64decode(one["wav"])) - 44) // 2
        assert _ask(p, {"id": 4, **say, "speed": 0.5})["ok"] and _ask(p, {"id": 5, **say, "speed": 2})["ok"]
        for rid, bad in ((6, 0.3), (7, "fast"), (8, 2.01), (9, True), (10, None), (11, float("nan"))):
            got = _ask(p, json.dumps({"id": rid, **say, "speed": bad}) if bad == bad else
                       '{"id": %d, "op": "speak", "text": "Keep this one now.", "voice": "af_heart", "speed": NaN}' % rid)
            assert got["id"] == rid and got["ok"] is False and got["error"].startswith("speed"), (bad, got)
        assert _ask(p, {"id": 12, **say, "speed": 0.85})["ok"] is True          # it lives on
    finally:
        if p.poll() is None:
            p.kill()
        p.stdin.close()
        p.stdout.close()
        p.stderr.close()
    from factotum import speech
    v = speech.Voice([sys.executable, "-I", str(WORKER), "--engine", "silent"])
    try:
        a, b = v.speak("Keep this one now.", "af_heart"), v.speak("Keep this one now.", "af_heart", speed=2.0)
        assert len(b) - 44 == (len(a) - 44) // 2
    finally:
        v.stop()


def test_errors_name_the_request_and_the_worker_lives_on(tmp_path):
    p = _start(tmp_path, "--engine", "silent")
    try:
        assert json.loads(p.stdout.readline())["ready"] is True
        assert _ask(p, {"id": 2, "op": "speak", "text": "Hello there.", "voice": "zz_none"}) == {
            "id": 2, "ok": False, "error": "unknown voice zz_none"}
        assert _ask(p, "not json") == {"id": None, "ok": False, "error": "not JSON"}
        assert _ask(p, {"id": 3, "op": "speak", "text": "a" * 1001, "voice": "af_heart"}) == {
            "id": 3, "ok": False, "error": "text over 1000 characters"}
        assert _ask(p, {"id": 4, "op": "speak", "text": "   ", "voice": "af_heart"}) == {
            "id": 4, "ok": False, "error": "no text"}
        assert _ask(p, {"id": 5, "op": "sing"}) == {"id": 5, "ok": False, "error": "unknown op sing"}
        assert _ask(p, {"id": 6, "op": "speak", "text": "Still here.", "voice": "bf_emma"})["ok"] is True
        assert _ask(p, {"id": 7, "op": "voices"}) == {"id": 7, "ok": True, "voices": ["af_heart", "am_michael", "bf_emma"]}
        assert _ask(p, {"id": 8, "op": "quit"}) == {"id": 8, "ok": True}
        assert p.wait(timeout=5) == 0
    finally:
        if p.poll() is None:
            p.kill()
        p.stdin.close()
        p.stdout.close()
        p.stderr.close()


def test_stdout_holds_protocol_lines_only(tmp_path):
    lines, code = _session(tmp_path, [
        json.dumps({"id": 2, "op": "speak", "text": "Hello there.", "voice": "zz_none"}),
        "not json",
        json.dumps({"id": 3, "op": "speak", "text": "a" * 1001, "voice": "af_heart"}),
        json.dumps({"id": 4, "op": "speak", "text": "Still here.", "voice": "af_heart"}),
        json.dumps({"id": 5, "op": "voices"}),
        json.dumps({"id": 6, "op": "quit"}),
        json.dumps({"id": 7, "op": "voices"}),          # after quit: never read
    ])
    assert code == 0 and len(lines) == 7               # the ready line and six answers
    assert all(isinstance(json.loads(line), dict) for line in lines)
    assert [json.loads(line).get("id") for line in lines[1:]] == [2, None, 3, 4, 5, 6]


# --- hear: the silent engine's script (the real ear is checked by hand, never here) ---------------------------------

def _hear(rid, pcm: bytes, rate: int = 16000) -> dict:
    return {"id": rid, "op": "hear", "pcm": base64.b64encode(pcm).decode("ascii"), "rate": rate}


def _script(obj: dict) -> bytes:
    """A scripted clip: b"SCRIPT:" and the JSON, padded with zero bytes to an even length (PCM16 is two bytes a sample)."""
    data = b"SCRIPT:" + json.dumps(obj).encode()
    return data + b"\0" * (len(data) % 2) + b"\0" * 8


def test_hear_answers_the_script(tmp_path):
    lines, code = _session(tmp_path, [json.dumps(_hear(5, _script({"text": "Later, Friday.", "logprob": -0.4})))])
    ans = json.loads(lines[1])
    assert ans["id"] == 5 and ans["ok"] is True and code == 0
    assert ans["text"] == "Later, Friday." and ans["logprob"] == -0.4
    assert ans["ms"] >= 0 and isinstance(ans["speech_ms"], int)


def test_hear_of_silence_is_nothing(tmp_path):
    lines, _ = _session(tmp_path, [json.dumps(_hear(6, bytes(6400)))])
    ans = json.loads(lines[1])
    assert ans["id"] == 6 and ans["ok"] is True
    assert ans["text"] == "" and ans["logprob"] is None and ans["speech_ms"] == 0 and ans["ms"] >= 0


def test_hear_refuses_bad_audio(tmp_path):
    p = _start(tmp_path, "--engine", "silent")
    try:
        assert json.loads(p.stdout.readline())["ready"] is True
        assert _ask(p, _hear(1, bytes(3200), rate=8000)) == {"id": 1, "ok": False, "error": "not 16 kHz"}
        assert _ask(p, _hear(2, bytes(3201))) == {"id": 2, "ok": False, "error": "not PCM16"}
        assert _ask(p, _hear(3, bytes(960_002))) == {"id": 3, "ok": False, "error": "audio over 30 seconds"}
        assert _ask(p, {"id": 4, "op": "hear", "pcm": "!!", "rate": 16000}) == {"id": 4, "ok": False, "error": "no audio"}
        assert _ask(p, _hear(5, b"")) == {"id": 5, "ok": False, "error": "no audio"}
        assert _ask(p, {"id": 6, "op": "hear", "rate": 16000}) == {"id": 6, "ok": False, "error": "no audio"}
        ok = _ask(p, _hear(7, bytes(960_000)))          # exactly 30 seconds is allowed
        assert ok["id"] == 7 and ok["ok"] is True and ok["text"] == ""
        assert _ask(p, {"id": 8, "op": "quit"}) == {"id": 8, "ok": True}
        assert p.wait(timeout=5) == 0
    finally:
        if p.poll() is None:
            p.kill()
        p.stdin.close()
        p.stdout.close()
        p.stderr.close()


def test_a_whisper_that_cannot_load_says_why(tmp_path):
    """Factotum's own Python has no ctranslate2 or faster_whisper: the load fails and says so in one line."""
    p = _start(tmp_path, "--engine", "whisper", "--models", str(tmp_path / "hf"), "--device", "cpu", "--threads", "2",
               "--ear-model", "large-v3-turbo", "--cpu-ear-model", "small.en")
    try:
        out, _ = p.communicate("", timeout=30)
    finally:
        if p.poll() is None:
            p.kill()
    lines = out.splitlines()
    assert len(lines) == 1
    ready = json.loads(lines[0])
    assert ready["ready"] is False and ready["error"].strip() and "\n" not in ready["error"]
    assert "bad command line" not in ready["error"]     # whisper and its flags are known: the packages are what is missing
    assert p.returncode == 2


def test_each_engine_answers_only_its_own_ops():
    w = _worker_module()

    class Kokoro:
        def voices(self):
            return ["af_heart"]

        def speak(self, text, voice):
            return b"\0\0", 24000

    class Ear:
        def voices(self):
            return []

        def hear(self, pcm, rate):
            return {"text": "Keep.", "logprob": -0.31, "speech_ms": 420}

    assert w._answer(Kokoro(), {"af_heart"}, _hear(1, bytes(64))) == {"id": 1, "ok": False, "error": "unknown op hear"}
    assert w._answer(Ear(), set(), {"id": 2, "op": "speak", "text": "Hi.", "voice": "af_heart"}) == {
        "id": 2, "ok": False, "error": "unknown op speak"}
    got = w._answer(Ear(), set(), _hear(3, bytes(64)))
    assert {k: got[k] for k in ("id", "ok", "text", "logprob", "speech_ms")} == {
        "id": 3, "ok": True, "text": "Keep.", "logprob": -0.31, "speech_ms": 420}
    assert w.MAX_PCM == 960_000


def _imported(node) -> set[str]:
    if isinstance(node, ast.Import):
        return {a.name.split(".")[0] for a in node.names}
    if isinstance(node, ast.ImportFrom):
        return {"." if node.level else (node.module or "").split(".")[0]}
    return set()


def _imports_outside_functions(tree) -> set[str]:
    """Every module imported anywhere a function body does not hide it: the module's top, a module-level `try:` or
    `if`, a class body (it runs at import too). What is inside a `def` or a lambda runs only when called."""
    out: set[str] = set()

    def walk(node):
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                continue
            out.update(_imported(ch))
            walk(ch)
    walk(tree)
    return out


def test_the_worker_imports_only_the_standard_library_at_its_top():
    """Fix pass 2026-11-21, item 8: the whole file is walked. No import of `factotum` anywhere (inside functions too,
    nor a relative one); every import that runs when the module loads is the standard library's."""
    tree = ast.parse(WORKER.read_text())
    everywhere = set().union(*(_imported(n) for n in ast.walk(tree)))
    assert not any(n.startswith("factotum") for n in everywhere) and "." not in everywhere, everywhere
    top = _imports_outside_functions(tree)
    assert top and top <= ALLOWED, top - ALLOWED


def test_the_import_check_sees_what_a_block_hides():
    src = ("import json\ntry:\n    import numpy\nexcept ImportError:\n    pass\nif True:\n    from kokoro_onnx import Kokoro\n"
           "class A:\n    import onnxruntime\ndef f():\n    import soundfile\n    from factotum import db\n")
    tree = ast.parse(src)
    assert _imports_outside_functions(tree) == {"json", "numpy", "kokoro_onnx", "onnxruntime"}
    assert "factotum" in set().union(*(_imported(n) for n in ast.walk(tree)))


def test_pcm16_cleans_nan_and_infinity_before_the_clip():
    """Fix pass 2026-11-21, item 7. Skipped where numpy is missing (Factotum's own Python has none; the speech
    environment's has)."""
    import pytest
    np = pytest.importorskip("numpy")
    w = _worker_module()
    got = np.frombuffer(w.pcm16([0.0, 0.5, -0.5, 2.0, -2.0, float("nan"), float("inf"), float("-inf")]), dtype="<i2")
    assert got.tolist() == [0, 16383, -16383, 32767, -32767, 0, 32767, -32767]


def test_a_bad_command_line_still_answers_ready_false(tmp_path):
    p = _start(tmp_path, "--engine", "piper")
    out, err = p.communicate("", timeout=5)
    assert [json.loads(line)["ready"] for line in out.splitlines()] == [False] and p.returncode == 2
    assert "piper" in err                               # argparse's own words go to stderr


def test_a_kokoro_that_cannot_load_says_why(tmp_path):
    models = tmp_path / "models"
    models.mkdir()
    p = _start(tmp_path, "--engine", "kokoro", "--models", str(models), "--device", "cpu", "--threads", "2")
    try:
        out, _ = p.communicate("", timeout=30)
    finally:
        if p.poll() is None:
            p.kill()
    lines = out.splitlines()
    assert len(lines) == 1
    ready = json.loads(lines[0])
    assert ready["ready"] is False and ready["error"].strip() and "\n" not in ready["error"]
    assert p.returncode == 2


# --- the kokoro path with fake packages (the real one is checked by speech-check) -----------------------------------

def _worker_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("factotum_speech_worker_under_test", WORKER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _Engine:
    def __init__(self, fail=None):
        self.calls, self.fail = [], fail

    def voices(self):
        return ["af_heart", "bf_emma"]

    def speak(self, text, voice):
        self.calls.append((text, voice))
        if self.fail:
            raise self.fail
        return b"\0\0", 24000


def test_the_warm_up_speaks_once_in_the_first_voice():
    w = _worker_module()
    e = _Engine()
    assert w.warm_up(e) is None                         # the audio is thrown away
    assert e.calls == [(w.WARM_TEXT, "af_heart")] and w.WARM_TEXT.strip()


def test_a_warm_up_that_fails_is_the_load_failure():
    w = _worker_module()
    import pytest
    with pytest.raises(RuntimeError, match="CUDA out of memory"):
        w.warm_up(_Engine(fail=RuntimeError("CUDA out of memory")))


def _fake_packages(monkeypatch, cuda: bool, cuda_session: bool = True):
    import types
    made = []

    class Options:
        intra_op_num_threads = 0
        log_severity_level = 2

    class Session:
        def __init__(self, path, sess_options=None, providers=()):
            self.path, self.options, self.asked = path, sess_options, list(providers)
            made.append(self)

        def get_providers(self):
            return [p for p in self.asked if p != "CUDAExecutionProvider" or cuda_session]

    rt = types.ModuleType("onnxruntime")
    rt.SessionOptions = Options
    rt.InferenceSession = Session
    rt.set_default_logger_severity = lambda n: None
    rt.get_available_providers = lambda: (["CUDAExecutionProvider"] if cuda else []) + ["CPUExecutionProvider"]
    rt.preload_dlls = lambda: None

    class Kokoro:
        def __init__(self, sess):
            self.sess = sess

        @classmethod
        def from_session(cls, sess, voices_path):
            return cls(sess)

        def get_voices(self):
            return ["af_heart"]
    ko = types.ModuleType("kokoro_onnx")
    ko.Kokoro = Kokoro
    monkeypatch.setitem(sys.modules, "onnxruntime", rt)
    monkeypatch.setitem(sys.modules, "kokoro_onnx", ko)
    return made


def _models(tmp_path, *names):
    d = tmp_path / "kokoro"
    d.mkdir(exist_ok=True)
    for n in names:
        (d / n).write_bytes(b"x")
    return str(d)


def test_the_cpu_takes_fp32_with_the_threads_and_int8_only_when_fp32_is_missing(tmp_path, monkeypatch):
    w = _worker_module()
    warmed = []
    monkeypatch.setattr(w, "warm_up", lambda engine: warmed.append(engine))
    made = _fake_packages(monkeypatch, cuda=True)
    models = _models(tmp_path, "kokoro-v1.0.onnx", "kokoro-v1.0.int8.onnx", "voices-v1.0.bin")
    e = w.load_kokoro(models, "cpu", 6)
    s = made[-1]
    assert e.info == {"engine": "kokoro", "device": "cpu", "model": "fp32"}
    assert s.path.endswith("kokoro-v1.0.onnx") and s.asked == ["CPUExecutionProvider"] and s.options.intra_op_num_threads == 6
    assert warmed == [e]                                # warmed before the ready line, inside the load
    (tmp_path / "kokoro/kokoro-v1.0.onnx").unlink()
    e = w.load_kokoro(models, "cpu", 4)
    assert e.info["model"] == "int8" and made[-1].path.endswith("kokoro-v1.0.int8.onnx")
    assert made[-1].options.intra_op_num_threads == 4


def test_a_gpu_that_cannot_be_used_falls_back_to_fp32_on_the_cpu(tmp_path, monkeypatch):
    w = _worker_module()
    monkeypatch.setattr(w, "warm_up", lambda engine: None)
    made = _fake_packages(monkeypatch, cuda=True, cuda_session=False)
    models = _models(tmp_path, "kokoro-v1.0.onnx", "kokoro-v1.0.int8.onnx", "voices-v1.0.bin")
    e = w.load_kokoro(models, "auto", 6)
    assert e.info == {"engine": "kokoro", "device": "cpu", "model": "fp32"}
    assert made[-1].asked == ["CPUExecutionProvider"] and made[-1].options.intra_op_num_threads == 6
    made = _fake_packages(monkeypatch, cuda=True)
    e = w.load_kokoro(models, "auto", 6)
    assert e.info == {"engine": "kokoro", "device": "gpu", "model": "fp32"} and made[-1].options.intra_op_num_threads == 0


# --- Ruling 6 through main(): the warm-up is part of the load ---------------------------------------------------------
# main() points descriptor 1 at stderr for the rest of its process's life, so it runs in a process of its own: this
# driver loads the worker by path, puts fake onnxruntime and kokoro_onnx modules in sys.modules (no speech package),
# swaps warm_up for the one under test and calls main().
DRIVER = '''
import importlib.util, sys, time, types
worker_path, models, how = sys.argv[1], sys.argv[2], sys.argv[3]
spec = importlib.util.spec_from_file_location("speech_worker_driven", worker_path)
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)
rt = types.ModuleType("onnxruntime")
class Options:
    intra_op_num_threads = 0
    log_severity_level = 2
class Session:
    def __init__(self, path, sess_options=None, providers=()):
        self.asked = list(providers)
    def get_providers(self):
        return self.asked
rt.SessionOptions, rt.InferenceSession = Options, Session
rt.set_default_logger_severity = lambda n: None
rt.get_available_providers = lambda: ["CPUExecutionProvider"]
ko = types.ModuleType("kokoro_onnx")
class Kokoro:
    @classmethod
    def from_session(cls, sess, voices_path):
        return cls()
    def get_voices(self):
        return ["af_heart"]
ko.Kokoro = Kokoro
sys.modules["onnxruntime"], sys.modules["kokoro_onnx"] = rt, ko
def fail(engine):
    raise RuntimeError("warm-up went wrong")
def slow(engine):
    time.sleep(0.2)
w.warm_up = fail if how == "fail" else slow
sys.exit(w.main(["--engine", "kokoro", "--models", models, "--device", "cpu", "--threads", "2"]))
'''


def _driven(tmp_path, how: str):
    models = _models(tmp_path, "kokoro-v1.0.onnx", "voices-v1.0.bin")
    p = subprocess.Popen([sys.executable, "-I", "-c", DRIVER, str(WORKER), models, how], cwd=tmp_path,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        out, err = p.communicate("", timeout=10)
    finally:
        if p.poll() is None:
            p.kill()
    return [json.loads(line) for line in out.splitlines()], p.returncode, err


def test_a_warm_up_that_raises_fails_the_load_through_main(tmp_path):
    lines, code, err = _driven(tmp_path, "fail")
    assert lines == [{"ready": False, "error": "warm-up went wrong"}] and code == 2


def test_the_load_time_includes_the_warm_up(tmp_path):
    lines, code, err = _driven(tmp_path, "slow")
    assert len(lines) == 1 and code == 0, err
    r = lines[0]
    assert r["ready"] is True and r["engine"] == "kokoro" and r["model"] == "fp32" and r["load_ms"] >= 200


# --- the whisper load with fake packages (the real one is checked by hand) -------------------------------------------

def _fake_whisper(monkeypatch, devices: int, cuda_fails: bool = False):
    import types
    made = []

    class WhisperModel:
        def __init__(self, name, device="auto", compute_type="default", cpu_threads=0, download_root=None,
                     local_files_only=False, **kw):
            made.append(dict(name=name, device=device, compute_type=compute_type, cpu_threads=cpu_threads,
                             download_root=download_root, local_files_only=local_files_only, **kw))
            if device == "cuda" and cuda_fails:
                raise RuntimeError("Library libcublas.so.12 is not found or cannot be loaded")
    ct = types.ModuleType("ctranslate2")
    ct.get_cuda_device_count = lambda: devices
    fw = types.ModuleType("faster_whisper")
    fw.WhisperModel = WhisperModel
    monkeypatch.setitem(sys.modules, "ctranslate2", ct)
    monkeypatch.setitem(sys.modules, "faster_whisper", fw)
    return made


def test_the_ear_takes_the_gpu_when_it_is_there_and_the_small_model_on_the_cpu_otherwise(tmp_path, monkeypatch):
    w = _worker_module()
    warmed = []
    monkeypatch.setattr(w, "warm_ear", lambda m: warmed.append(m))
    hf = str(tmp_path / "hf")
    made = _fake_whisper(monkeypatch, devices=1)
    e = w.load_whisper(hf, "auto", 6, "large-v3-turbo", "small.en")
    assert e.info == {"engine": "whisper", "device": "gpu", "model": "large-v3-turbo"} and e.voices() == []
    assert made == [dict(name="large-v3-turbo", device="cuda", compute_type="int8_float16", cpu_threads=0,
                         download_root=str(tmp_path / "hf" / "hub"), local_files_only=True)]
    assert len(warmed) == 1                             # warmed before the ready line, inside the load
    made = _fake_whisper(monkeypatch, devices=0)
    e = w.load_whisper(hf, "gpu", 4, "large-v3-turbo", "small.en")
    assert e.info == {"engine": "whisper", "device": "cpu", "model": "small.en"}
    assert made == [dict(name="small.en", device="cpu", compute_type="int8", cpu_threads=4,
                         download_root=str(tmp_path / "hf" / "hub"), local_files_only=True)]
    made = _fake_whisper(monkeypatch, devices=1)
    e = w.load_whisper(hf, "cpu", 6, "large-v3-turbo", "small.en")
    assert e.info["device"] == "cpu" and [m["device"] for m in made] == ["cpu"]   # cpu never asks for the GPU


def test_a_gpu_ear_that_fails_falls_back_to_the_cpu(tmp_path, monkeypatch, capsys):
    w = _worker_module()
    monkeypatch.setattr(w, "warm_ear", lambda m: None)
    made = _fake_whisper(monkeypatch, devices=1, cuda_fails=True)
    e = w.load_whisper(str(tmp_path), "auto", 6, "large-v3-turbo", "small.en")
    assert e.info == {"engine": "whisper", "device": "cpu", "model": "small.en"}
    assert [m["device"] for m in made] == ["cuda", "cpu"]
    assert "libcublas" in capsys.readouterr().err       # noted on stderr, never on stdout


def test_a_gpu_ear_whose_warm_up_fails_falls_back_to_the_cpu(tmp_path, monkeypatch):
    """A missing CUDA library shows at the first transcription, not at load: the GPU warm-up is inside the GPU try."""
    w = _worker_module()
    made = _fake_whisper(monkeypatch, devices=1)

    def warm(m):
        if made[-1]["device"] == "cuda":
            raise RuntimeError("cuBLAS failed")
    monkeypatch.setattr(w, "warm_ear", warm)
    e = w.load_whisper(str(tmp_path), "auto", 6, "large-v3-turbo", "small.en")
    assert e.info["device"] == "cpu" and [m["device"] for m in made] == ["cuda", "cpu"]


def test_the_ear_hears_behind_its_gate_with_no_hint_words():
    """Skipped where numpy is missing (Factotum's own Python has none)."""
    import pytest
    pytest.importorskip("numpy")
    import types
    w = _worker_module()
    calls = []

    class Model:
        def __init__(self, segs, after):
            self.segs, self.after = segs, after

        def transcribe(self, audio, **kw):
            calls.append((audio, kw))
            return iter(self.segs), types.SimpleNamespace(duration_after_vad=self.after)
    seg = lambda t, lp: types.SimpleNamespace(text=t, avg_logprob=lp, no_speech_prob=0.99)
    e = w.WhisperEngine(Model([seg(" Later, ", -0.21), seg(" Friday. ", -0.4567)], 0.42), "gpu", "large-v3-turbo")
    assert e.hear(bytes([0, 0x80, 0xff, 0x7f]), 16000) == {"text": "Later, Friday.", "logprob": -0.457, "speech_ms": 420}
    audio, kw = calls[0]
    assert audio.tolist() == [-1.0, 32767 / 32768]
    assert kw == dict(language="en", beam_size=1, temperature=0.0, condition_on_previous_text=False, vad_filter=True,
                      without_timestamps=True)
    assert w.WhisperEngine(Model([], 0.0), "gpu", "t").hear(bytes(4), 16000) == {"text": "", "logprob": None, "speech_ms": 0}


def test_speak_mp3_silent(tmp_path):
    lines, _ = _session(tmp_path, [json.dumps({"id": 1, "op": "speak", "text": "Keep this one for Friday.",
                                               "voice": "af_heart", "format": "mp3"})])
    ans = json.loads(lines[1])
    assert ans["ok"] is True and "wav" not in ans
    data = base64.b64decode(ans["mp3"])
    assert data[:2] == b"\xff\xfb" and len(data) > 0


def test_unknown_format_is_refused_and_the_worker_lives(tmp_path):
    p = _start(tmp_path, "--engine", "silent")
    try:
        assert json.loads(p.stdout.readline())["ready"] is True
        assert _ask(p, {"id": 1, "op": "speak", "text": "Hello there.", "voice": "af_heart", "format": "ogg"}) == {
            "id": 1, "ok": False, "error": "unknown format ogg"}
        assert _ask(p, {"id": 2, "op": "speak", "text": "Still here.", "voice": "af_heart", "format": "wav"})["ok"] is True
        assert _ask(p, {"id": 3, "op": "quit"}) == {"id": 3, "ok": True}
    finally:
        if p.poll() is None:
            p.kill()


# --- Part 5, task 7: a worker whose parent goes ends itself ------------------------------------------------------------
# The driver below is the grandparent: it starts a parent (a plain Python process standing for the service), which starts
# the silent worker in a process group of its own, as `speech._Worker` does, with stdin a pipe whose write end the driver
# keeps open (so the end of stdin cannot be what ends it: only the parent watch can). The parent says the worker is ready,
# then the driver kills it with SIGKILL and looks for the worker for 3 s. With `subreaper` the driver has made itself the
# child subreaper first, so the orphaned worker's new parent is the driver (neither the dead parent nor 1) and the driver
# reaps it; without, the worker goes to whoever reaps orphans here.
PARENT_GOES = r'''
import ctypes, json, os, signal, subprocess, sys, time
worker, subreaper = sys.argv[1], sys.argv[2] == "1"
if subreaper:
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(36, 1, 0, 0, 0) != 0:                      # PR_SET_CHILD_SUBREAPER
        print(json.dumps({"skip": "no subreaper here"})); sys.exit(0)
r, w = os.pipe()
PARENT = """
import subprocess, sys, time
p = subprocess.Popen([sys.executable, "-I", sys.argv[1], "--engine", "silent"], stdin=int(sys.argv[2]), stdout=subprocess.PIPE,
                     stderr=subprocess.DEVNULL, text=True, start_new_session=True)
print(p.pid, flush=True)
print(p.stdout.readline().strip(), flush=True)
time.sleep(120)
"""
parent = subprocess.Popen([sys.executable, "-I", "-c", PARENT, worker, str(r)], pass_fds=(r,), stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True)
os.close(r)
try:
    wpid = int(parent.stdout.readline())
    ready = json.loads(parent.stdout.readline())
finally:
    os.kill(parent.pid, signal.SIGKILL)                       # whatever happened, the parent goes (that is the test)
parent.wait()
t0 = time.monotonic()

def state():
    try:
        with open(f"/proc/{wpid}/stat") as f:
            s = f.read().rsplit(")", 1)[1].split()
        return s[0], int(s[1])
    except (FileNotFoundError, ProcessLookupError, IndexError):
        return None, None

st, ppid = state()
adopted = ppid == os.getpid()
gone = False
while time.monotonic() - t0 < 3:
    if subreaper:
        try:
            if os.waitpid(wpid, os.WNOHANG)[0] == wpid:
                gone = True
        except ChildProcessError:
            gone = True
    st, _ = state()
    if gone or st in (None, "Z"):
        gone = True
        break
    time.sleep(0.05)
took = time.monotonic() - t0
if not gone:
    os.kill(wpid, signal.SIGKILL)                             # never left running by the test
os.close(w)
print(json.dumps({"ready": ready.get("ready"), "gone": gone, "s": round(took, 2), "adopted": adopted}))
'''


@pytest.mark.parametrize("subreaper", [False, True])
def test_worker_ends_when_its_parent_goes(tmp_path, subreaper):
    out = subprocess.run([sys.executable, "-I", "-c", PARENT_GOES, str(WORKER), "1" if subreaper else "0"], cwd=tmp_path,
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    r = json.loads(out.stdout.strip().splitlines()[-1])
    if "skip" in r:
        pytest.skip(r["skip"])
    assert r["ready"] is True
    assert r["gone"] is True, r
    assert r["s"] < 3
    if subreaper:
        assert r["adopted"] is True                                # its new parent is neither the dead one nor 1: it still went


def test_the_parent_watch_ends_only_on_a_change():
    """watch_parent compares with the pid it was given, never with 1: a worker whose parent was init from the start, or
    under a subreaper, is judged by the change only. Nothing global is patched: the two functions are passed in, and the
    thread is stopped in a `finally`, so a failed assertion can never leave it calling the real `os._exit` in pytest."""
    import importlib.util
    import threading
    spec = importlib.util.spec_from_file_location("speech_worker_under_test", WORKER)
    w = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(w)
    assert w.PARENT_POLL_S == 1.0
    exits, now, stop = [], {"ppid": 1}, threading.Event()
    t = w.watch_parent(1, poll_s=0.01, getppid=lambda: now["ppid"], exit_=lambda code: exits.append(code), stop=stop)
    try:
        assert t.daemon
        time.sleep(0.1)
        assert exits == []                                          # the parent it was given is still the parent, even when it is 1
        now["ppid"] = 4242
        deadline = time.monotonic() + 2
        while not exits and time.monotonic() < deadline:
            time.sleep(0.01)
        assert exits[:1] == [0]
        t.join(2)
        assert not t.is_alive()                                     # it ends with its exit (a stand-in here): nothing polls on after
    finally:
        stop.set()
        t.join(2)


def test_the_parent_watch_stops_on_its_event_and_defaults_to_the_real_functions():
    """`stop` ends the thread without an exit; with no stand-ins the real `os.getppid` and `os._exit` are what it calls (read
    from the source, never run)."""
    import importlib.util
    import inspect
    import threading
    spec = importlib.util.spec_from_file_location("speech_worker_under_test2", WORKER)
    w = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(w)
    exits, stop = [], threading.Event()
    t = w.watch_parent(7, poll_s=0.01, getppid=lambda: 7, exit_=lambda code: exits.append(code), stop=stop)
    try:
        time.sleep(0.05)
    finally:
        stop.set()
        t.join(2)
    assert not t.is_alive() and exits == []
    src = inspect.getsource(w.watch_parent)
    assert "getppid or os.getppid" in src and "exit_ or os._exit" in src
    assert "watch_parent(os.getppid())" in inspect.getsource(w.main)
