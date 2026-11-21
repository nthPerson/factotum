"""The speech worker as a process: run by path, isolated, under this Python with the `silent` engine (no package,
no GPU, no audio device). The `kokoro` engine is checked by hand and by `speech-check`, never here."""
import ast
import base64
import io
import json
import subprocess
import sys
import wave

from factotum.speech import WORKER

ALLOWED = {"argparse", "base64", "io", "json", "os", "sys", "time", "wave"}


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
