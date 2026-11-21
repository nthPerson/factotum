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


def test_the_worker_imports_only_the_standard_library_at_its_top():
    tree = ast.parse(WORKER.read_text())
    names = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            names.add((node.module or "").split(".")[0])
    assert names <= ALLOWED and not any(n.startswith("factotum") for n in names)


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
