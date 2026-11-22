import base64
import os
import signal
import sys
import threading
import time
from pathlib import Path

import pytest

from factotum import config as C
from factotum import speech


def test_speech_lives_under_the_users_home_unless_a_key_says_otherwise(monkeypatch, tmp_path):
    from conftest import SPEECH_HOME
    assert SPEECH_HOME == "~/.local/share/factotum-speech"
    monkeypatch.setattr(speech, "HOME", SPEECH_HOME)           # the code's default (conftest moves it), read under a HOME in tmp
    monkeypatch.setenv("HOME", str(tmp_path))
    p = speech.paths({})
    h = tmp_path / ".local/share/factotum-speech"
    assert p == {"home": h, "python": h / "venv/bin/python", "kokoro": h / "models/kokoro"}
    q = speech.paths({"speech": {"home": str(tmp_path / "s"), "python": "/opt/py/bin/python3"}})
    assert q["python"] == Path("/opt/py/bin/python3") and q["kokoro"] == tmp_path / "s/models/kokoro"


def test_ready_says_what_is_missing(tmp_path):
    cfg = {"speech": {"home": str(tmp_path)}}
    assert speech.ready(cfg) == f"Speech is not installed: there is no Python at {tmp_path}/venv/bin/python (docs/SETUP.md §23)."
    py = tmp_path / "venv/bin/python"
    py.parent.mkdir(parents=True)
    py.write_text("")
    py.chmod(0o755)
    assert speech.ready(cfg).startswith("The reading voice's model is missing: ")
    k = tmp_path / "models/kokoro"
    k.mkdir(parents=True)
    for f in ("kokoro-v1.0.int8.onnx", "voices-v1.0.bin"):
        (k / f).write_bytes(b"x")
    assert speech.ready(cfg) is None


def test_the_worker_runs_by_path_isolated(tmp_path):
    cmd = speech.worker_command({"speech": {"home": str(tmp_path), "device": "cpu", "cpu_threads": 4}})
    assert cmd == [str(tmp_path / "venv/bin/python"), "-I", str(speech.WORKER), "--engine", "kokoro",
                   "--models", str(tmp_path / "models/kokoro"), "--device", "cpu", "--threads", "4"]


def test_the_two_aloud_settings_keys():
    from conftest import FIXTURE
    assert "review.aloud.enabled" in C.SETTINGS_KEYS and C.DEFAULTS["review.aloud.enabled"] is False
    assert "speech.voice" in C.SETTINGS_KEYS and C.DEFAULTS["speech.voice"] == "af_heart"
    assert C.value({}, "review.aloud.enabled") is False and C.value({}, "speech.voice") == "af_heart"
    for k in ("review.aloud.enabled", "speech.voice"):
        assert k not in C.PAID_SWITCHES and k not in C.ON_WHEN_NEW
    for path in (C.EXAMPLE_CONFIG, FIXTURE, C.STARTER_CONFIG):
        cfg = C.load(path)
        assert C.get(cfg, "review.aloud.enabled", "absent") is False, path.name
        assert C.get(cfg, "speech.voice", "absent") == "af_heart", path.name
    assert C.setting_problem("speech.voice", "bf_emma") is None
    assert isinstance(C.setting_problem("speech.voice", "../x"), str)
    assert isinstance(C.setting_problem("speech.voice", 3), str)


# --- forgiving reads (Task 3's review) -----------------------------------------------------------------------------

def test_a_mistyped_speech_key_is_read_as_unset(monkeypatch, tmp_path):
    from conftest import SPEECH_HOME
    monkeypatch.setattr(speech, "HOME", SPEECH_HOME)           # the code's default (conftest moves it), read under a HOME in tmp
    monkeypatch.setenv("HOME", str(tmp_path))
    h = tmp_path / ".local/share/factotum-speech"
    p = speech.paths({"speech": {"home": 3, "python": ["/x"], "models": 7.5}})
    assert p == {"home": h, "python": h / "venv/bin/python", "kokoro": h / "models/kokoro"}
    assert isinstance(speech.ready({"speech": {"home": 3}}), str)
    cmd = speech.worker_command({"speech": {"cpu_threads": "many", "home": str(tmp_path)}})
    assert cmd[-2:] == ["--threads", "6"]
    for bad in (0, -2, True, "4", None):
        assert speech.worker_command({"speech": {"cpu_threads": bad}})[-1] == "6"
        assert speech.voice_for({"speech": {"idle_s": bad}}).idle_s == 300
    assert speech.voice_for({"speech": {"idle_s": 12.5}}).idle_s == 12.5


def _installed(tmp_path, *files):
    py = tmp_path / "venv/bin/python"
    py.parent.mkdir(parents=True, exist_ok=True)
    py.write_text("")
    py.chmod(0o755)
    k = tmp_path / "models/kokoro"
    k.mkdir(parents=True, exist_ok=True)
    for f in files:
        (k / f).write_bytes(b"x")
    return {"speech": {"home": str(tmp_path)}}


def test_ready_without_the_voices_file(tmp_path):
    cfg = _installed(tmp_path, "kokoro-v1.0.onnx")
    assert speech.ready(cfg) == f"The reading voice's model is missing: {tmp_path}/models/kokoro/voices-v1.0.bin (docs/SETUP.md §23)."


def test_ready_with_only_the_fp32_model(tmp_path):
    assert speech.ready(_installed(tmp_path, "kokoro-v1.0.onnx", "voices-v1.0.bin")) is None


def test_ready_when_the_python_is_a_directory(tmp_path):
    d = tmp_path / "pydir"
    d.mkdir()
    cfg = {"speech": {"home": str(tmp_path), "python": str(d)}}
    assert speech.ready(cfg) == f"Speech is not installed: there is no Python at {d} (docs/SETUP.md §23)."


def test_ready_says_so_when_the_file_system_refuses_a_look(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("root reads through a closed folder")
    cfg = _installed(tmp_path, "kokoro-v1.0.onnx", "voices-v1.0.bin")
    shut = tmp_path / "venv"
    shut.chmod(0)
    try:
        why = speech.ready(cfg)
    finally:
        shut.chmod(0o755)
    assert why.startswith("Speech could not be checked: ") and "Permission denied" in why and why.endswith(".")


def _voices_zip(path, members):
    import zipfile
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        for m in members:
            z.writestr(m, b"\x93NUMPY")


def test_voice_names_come_from_the_voices_file(tmp_path):
    """Fix pass 2026-11-21, item 1: the voices are listed from the zip with no worker: the `.npy` members, sorted."""
    cfg = {"speech": {"home": str(tmp_path)}}
    _voices_zip(tmp_path / "models/kokoro/voices-v1.0.bin", ["bf_emma.npy", "af_heart.npy", "README.txt"])
    assert speech.voice_names(cfg) == ["af_heart", "bf_emma"]
    assert speech.voice_names({"speech": {"models": str(tmp_path / "models/kokoro")}}) == ["af_heart", "bf_emma"]


def test_voice_names_of_a_missing_file_is_empty(tmp_path):
    assert speech.voice_names({"speech": {"home": str(tmp_path)}}) == []


def test_voice_names_of_a_file_that_is_not_a_zip_is_empty(tmp_path):
    k = tmp_path / "models/kokoro"
    k.mkdir(parents=True)
    (k / "voices-v1.0.bin").write_bytes(b"x" * 100)
    assert speech.voice_names({"speech": {"home": str(tmp_path)}}) == []
    (k / "voices-v1.0.bin").unlink()
    (k / "voices-v1.0.bin").mkdir()                             # a folder where the file should be
    assert speech.voice_names({"speech": {"home": str(tmp_path)}}) == []


def test_the_file_only_speech_defaults_are_the_yaml_files_values():
    """Fix pass 2026-11-21, item 6: what the code reads for an absent file-only `speech.*` key is what the example, the
    starter and the fixture say."""
    import yaml
    from conftest import FIXTURE
    keys = ("home", "python", "models", "device", "cpu_threads", "idle_s", "ear_model", "ear_cpu_model", "clip_format", "keep_warm_s")
    assert set(speech.FILE_DEFAULTS) == set(keys)
    assert speech.FILE_DEFAULTS["cpu_threads"] == speech.CPU_THREADS == 6 and speech.FILE_DEFAULTS["idle_s"] == speech.IDLE_S == 300
    for path in (C.EXAMPLE_CONFIG, C.STARTER_CONFIG, FIXTURE):
        sp = yaml.safe_load(Path(path).read_text(encoding="utf-8"))["speech"]
        assert {k: sp[k] for k in keys} == speech.FILE_DEFAULTS, path.name
    cmd = speech.worker_command({})                             # and the code reads them: absent is the table's value
    assert cmd[-4:] == ["--device", "auto", "--threads", "6"] and speech.voice_for({}).idle_s == 300


def test_clip_format_bounds():
    assert speech.clip_format({}) == "wav" and speech.FILE_DEFAULTS["clip_format"] == "wav"
    assert speech.clip_format({"speech": {"clip_format": "mp3"}}) == "mp3"
    for bad in ("ogg", "", 3, None, ["mp3"], "MP3x"):
        assert speech.clip_format({"speech": {"clip_format": bad}}) == "wav"


def test_clip_format_in_the_three_files():
    import yaml
    from conftest import FIXTURE
    root = FIXTURE.parent.parent.parent / "config"
    example = root / ("factotum." + "example.yaml")
    for path in (example, root / "factotum.starter.yaml", FIXTURE):
        assert yaml.safe_load(Path(path).read_text(encoding="utf-8"))["speech"]["clip_format"] == "wav", path.name


def test_voice_speak_asks_for_the_format(tmp_path):
    v = speech.Voice(SILENT)
    try:
        assert v.speak("Keep it now.", "af_heart", fmt="mp3")[:2] == b"\xff\xfb"
        assert v.speak("Keep it now.", "af_heart").startswith(b"RIFF")
    finally:
        v.stop()


# --- the client --------------------------------------------------------------------------------------------------

SILENT = [sys.executable, "-I", str(speech.WORKER), "--engine", "silent"]


def _gone(pid: int) -> bool:
    """The process has ended and been reaped (no zombie left behind)."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def _until(cond, within: float = 3.0) -> bool:
    end = time.monotonic() + within
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


@pytest.fixture
def voices():
    made = []

    def make(*a, **k):
        v = speech.Voice(*a, **k)
        made.append(v)
        return v
    yield make
    for v in made:
        v.stop()


def test_speak_starts_one_worker_and_answers_wav(voices):
    v = voices(SILENT)
    assert not v.running and v.started == 0
    a = v.speak("Keep this one for Friday.", "af_heart")
    b = v.speak("And this one too.", "bf_emma")
    assert a.startswith(b"RIFF") and b.startswith(b"RIFF") and len(a) > len(b)
    assert v.started == 1 and v.running and v.last_error is None
    pid = v.pid
    v.stop()
    assert not v.running and v.pid is None and _gone(pid)


def test_voices_come_from_the_worker(voices):
    assert voices(SILENT).voices() == ["af_heart", "am_michael", "bf_emma"]


def test_warm_answers_the_ready_line(voices):
    v = voices(SILENT)
    r = v.warm()
    assert r["ready"] is True and r["engine"] == "silent" and r["voices"] == ["af_heart", "am_michael", "bf_emma"]
    assert v.warm() == r and v.started == 1


def test_an_unknown_voice_is_a_speech_error_and_the_worker_lives_on(voices):
    v = voices(SILENT)
    with pytest.raises(speech.SpeechError, match="zz_none"):
        v.speak("Hello there.", "zz_none")
    assert v.last_error is None                  # one request refused: the worker is fine (GET /api/aloud reads last_error)
    assert v.speak("Still here.", "af_heart").startswith(b"RIFF")
    assert v.started == 1 and v.last_error is None


def test_last_error_is_the_workers_own_failure_and_a_success_clears_it(voices, tmp_path):
    """Ruling 7: last_error records a worker that cannot start, says it is not ready, takes too long or dies; never an
    error the worker answered for one request (an unknown voice, an answer without a sound)."""
    v = voices([str(tmp_path / "no-python"), "-I", "worker.py"])
    with pytest.raises(speech.SpeechError, match="could not start"):
        v.speak("Hello there.", "af_heart")
    assert v.last_error and "could not start" in v.last_error
    v.cmd = list(SILENT)                                         # the program is there now
    with pytest.raises(speech.SpeechError, match="zz_none"):
        v.speak("Hello there.", "zz_none")
    assert v.last_error is None                                  # it started and answered: the worker is fine
    v.cmd = [str(tmp_path / "no-python")]
    v.stop()
    with pytest.raises(speech.SpeechError):
        v.warm()
    assert "could not start" in v.last_error
    v.cmd = list(SILENT)
    assert v.speak("Back.", "af_heart").startswith(b"RIFF") and v.last_error is None


def test_a_dead_worker_is_replaced_on_the_next_call(voices):
    v = voices(SILENT)
    v.warm()
    os.kill(v.pid, signal.SIGKILL)
    assert _until(lambda: not v.running)
    assert v.speak("Back again.", "af_heart").startswith(b"RIFF")
    assert v.started == 2 and v.running


def test_a_worker_that_never_says_ready_fails_in_time(voices):
    v = voices([sys.executable, "-c", "import time; time.sleep(30)"], start_timeout_s=0.5)
    t = time.monotonic()
    with pytest.raises(speech.SpeechError, match="took longer than 0.5 s"):
        v.warm()
    assert time.monotonic() - t < 3
    assert not v.running and v.last_error == "the reading voice took longer than 0.5 s"


HUNG = ("import json, sys, time\nprint(json.dumps({'ready': True, 'voices': ['af_heart']}), flush=True)\n"
        "for line in sys.stdin:\n    if 'quit' in line: break\n    time.sleep(30)\n")


def test_a_call_that_takes_too_long_kills_the_worker(voices):
    v = voices([sys.executable, "-c", HUNG], call_timeout_s=0.5)
    v.warm()
    pid = v.pid
    t = time.monotonic()
    with pytest.raises(speech.SpeechError) as e:
        v.speak("Hello there.", "af_heart")
    assert str(e.value) == "the reading voice took longer than 0.5 s" and time.monotonic() - t < 3
    assert not v.running and _gone(pid)
    assert v.warm()["ready"] is True and v.started == 2          # the next call starts a fresh one


def test_stop_kills_a_worker_that_does_not_quit(voices):
    deaf = "import json, sys, time\nprint(json.dumps({'ready': True, 'voices': ['af_heart']}), flush=True)\ntime.sleep(30)\n"
    v = voices([sys.executable, "-c", deaf])
    v.warm()
    pid = v.pid
    t = time.monotonic()
    v.stop()
    assert 2.5 < time.monotonic() - t < 6 and _gone(pid) and not v.running     # quit, 3 s, then kill


def test_a_worker_that_cannot_load_says_why(voices):
    script = "import json; print(json.dumps({'ready': False, 'error': 'no model here'}), flush=True); raise SystemExit(2)"
    v = voices([sys.executable, "-c", script])
    with pytest.raises(speech.SpeechError) as e:
        v.warm()
    assert str(e.value) == "no model here" and v.last_error == "no model here" and not v.running


def test_a_worker_that_ends_says_its_last_stderr_line(voices):
    script = ("import json, sys; print(json.dumps({'ready': True, 'voices': ['af_heart']}), flush=True); "
              "sys.stdin.readline(); print('first', file=sys.stderr); print('CUDA went away', file=sys.stderr); raise SystemExit(1)")
    v = voices([sys.executable, "-c", script])
    with pytest.raises(speech.SpeechError) as e:
        v.speak("Hello there.", "af_heart")
    assert str(e.value) == "CUDA went away" and not v.running


def test_a_program_that_is_not_there_is_a_speech_error(voices, tmp_path):
    v = voices([str(tmp_path / "no-python"), "-I", "worker.py"])
    with pytest.raises(speech.SpeechError, match="could not start"):
        v.warm()
    assert v.started == 0 and not v.running


def test_the_worker_stops_when_idle(voices):
    v = voices(SILENT, idle_s=0.3)
    v.speak("Hello there.", "af_heart")
    pid = v.pid
    assert v.running
    assert _until(lambda: not v.running, 3.0) and _until(lambda: _gone(pid), 3.0)
    assert v.speak("Hello again.", "af_heart").startswith(b"RIFF") and v.started == 2


def test_a_call_keeps_the_idle_timer_away(voices):
    v = voices(SILENT, idle_s=0.6)
    end = time.monotonic() + 1.5
    while time.monotonic() < end:                                # a call every 0.2 s for longer than idle_s
        v.speak("Still reading.", "af_heart")
        time.sleep(0.2)
    assert v.running and v.started == 1


def test_stop_waits_for_a_call_in_flight_and_the_voice_starts_again(voices):
    v = voices(SILENT)
    v.warm()
    errors, done = [], []

    def talk():
        try:
            for _ in range(20):
                v.speak("One two three four five.", "af_heart")
            done.append(True)
        except speech.SpeechError as e:                           # a stop between two calls is fine; a hang is not
            errors.append(str(e))
    th = threading.Thread(target=talk)
    th.start()
    for _ in range(5):
        v.stop()
        time.sleep(0.02)
    th.join(timeout=10)
    assert not th.is_alive() and not errors and done
    v.stop()
    assert not v.running
    assert v.speak("Again.", "af_heart").startswith(b"RIFF") and v.running


def test_calls_from_several_threads_are_served_one_at_a_time(voices):
    v = voices(SILENT)
    out, errors = [], []

    def talk(i):
        try:
            out.append(len(v.speak(" ".join(["word"] * (i + 1)), "af_heart")))
        except Exception as e:  # noqa: BLE001
            errors.append(e)
    ths = [threading.Thread(target=talk, args=(i,)) for i in range(8)]
    for th in ths:
        th.start()
    for th in ths:
        th.join(timeout=10)
    assert not errors and len(out) == 8 and len(set(out)) == 8 and v.started == 1


def test_the_worker_gets_no_secrets(voices, monkeypatch):
    monkeypatch.setenv("NOTION_TOKEN", "x")
    script = "import json, os, sys; print(json.dumps({'ready': True, 'voices': sorted(os.environ)}), flush=True); sys.stdin.read()"
    names = voices([sys.executable, "-c", script]).voices()
    assert "NOTION_TOKEN" not in names and "HF_HUB_OFFLINE" in names
    assert set(names) <= {"PATH", "HOME", "LANG", "HF_HUB_OFFLINE", "HF_HUB_DISABLE_TELEMETRY", "LC_CTYPE"}


def test_speech_check_says_ready_or_why(tmp_path, monkeypatch, capsys):
    from conftest import FIXTURE
    from factotum import __main__ as cli
    from factotum.db import connect, init_db
    db = tmp_path / "check.db"
    init_db(connect(db))
    monkeypatch.setenv("FACTOTUM_CONFIG", str(FIXTURE))
    monkeypatch.setenv("FACTOTUM_DB", str(db))
    monkeypatch.setenv("HOME", str(tmp_path))                    # nothing resolved names the owner's real speech install
    made = []
    monkeypatch.setattr(speech, "voice_for", lambda cfg: made.append(speech.Voice(SILENT)) or made[-1])
    monkeypatch.setattr(speech, "ready", lambda cfg: None)
    monkeypatch.setattr(speech, "ear_ready", lambda cfg: None)                  # stage 3: the ear's two lines follow
    hears = _ear_hearing("Keep it.", short_is_sound=True)                           # the silent voice's clip is zeros
    monkeypatch.setattr(speech, "ear_for", lambda cfg: made.append(speech.Ear([sys.executable, "-c", hears])) or made[-1])
    assert cli.main(["speech-check"]) == 0
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert lines[0].startswith("speech: ") and lines[1].startswith("models: ")
    assert "worker: ready in" in out and "· cpu · silent · 3 voices" in out
    assert "reading voice af_heart: 12 words in " in out and "s of audio" in out
    assert " ms to make as MP3)" in out and "to encode" not in out   # S5: it times a whole speak, not the encode alone
    assert made and not any(w.running for w in made)             # the check lets its workers go
    monkeypatch.setattr(speech, "ready", lambda cfg: "Speech is not installed: there is no Python at /nowhere (docs/SETUP.md §23).")
    assert cli.main(["speech-check"]) == 1
    assert "Speech is not installed: there is no Python at /nowhere" in capsys.readouterr().out
    monkeypatch.setattr(speech, "ready", lambda cfg: None)
    monkeypatch.setattr(speech, "voice_for", lambda cfg: speech.Voice([sys.executable, "-c", "print('{\"ready\": false, \"error\": \"no model here\"}')"]))
    assert cli.main(["speech-check"]) == 1
    assert "no model here" in capsys.readouterr().out
    assert not connect(db).execute("SELECT COUNT(*) FROM runs").fetchone()[0]     # not a Claude run: no runs row


# --- fix round 1: a worker's descendant holding a pipe, an answer without a sound -----------------------------------

HUNG_WITH_CHILD = (
    "import json, subprocess, sys, time\n"
    "c = subprocess.Popen(['sleep', '30'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)\n"   # keeps our stderr
    "print(json.dumps({'ready': True, 'voices': [str(c.pid)]}), flush=True)\n"
    "sys.stdin.readline()\n"
    "time.sleep(30)\n")


def test_a_hung_worker_whose_child_holds_its_stderr_still_fails_in_time(voices):
    v = voices([sys.executable, "-c", HUNG_WITH_CHILD], call_timeout_s=0.5)
    child = int(v.voices()[0])
    pid = v.pid
    t = time.monotonic()
    with pytest.raises(speech.SpeechError, match="took longer than 0.5 s"):
        v.speak("Hello there.", "af_heart")
    assert time.monotonic() - t < 3
    t = time.monotonic()
    v.stop()
    assert time.monotonic() - t < 3
    assert _gone(pid) and _until(lambda: _gone(child), 3.0)          # the worker and its child


def test_a_stop_while_a_hung_worker_with_a_child_is_waited_on_returns_in_time(voices):
    v = voices([sys.executable, "-c", HUNG_WITH_CHILD], call_timeout_s=0.5)
    child = int(v.voices()[0])
    errors = []
    th = threading.Thread(target=lambda: errors.append(pytest.raises(speech.SpeechError, v.speak, "Hi.", "af_heart")))
    th.start()
    time.sleep(0.1)
    t = time.monotonic()
    v.stop()
    assert time.monotonic() - t < 3
    th.join(timeout=5)
    assert not th.is_alive() and errors and _until(lambda: _gone(child), 3.0)


WAV_B64 = base64.b64encode(b"RIFF" + bytes(40)).decode()
DIES_ONCE_WITH_CHILD = (
    "import json, os, subprocess, sys\n"
    "mark = sys.argv[1]\n"
    "c = subprocess.Popen(['sleep', '30'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)\n"
    "print(json.dumps({'ready': True, 'voices': [str(c.pid)]}), flush=True)\n"
    "for line in sys.stdin:\n"
    "    req = json.loads(line)\n"
    "    if req.get('op') == 'quit': break\n"
    "    if not os.path.exists(mark):\n"
    "        open(mark, 'w').close()\n"
    "        print('going away', file=sys.stderr, flush=True)\n"
    "        os._exit(1)\n"                                                  # the child keeps our stderr open
    f"    print(json.dumps({{'id': req['id'], 'ok': True, 'wav': '{WAV_B64}'}}), flush=True)\n")


def test_a_worker_that_dies_leaving_a_child_on_its_stderr_is_replaced_in_time(voices, tmp_path):
    v = voices([sys.executable, "-c", DIES_ONCE_WITH_CHILD, str(tmp_path / "died")], call_timeout_s=5)
    child = int(v.voices()[0])
    t = time.monotonic()
    with pytest.raises(speech.SpeechError, match="going away"):
        v.speak("Hello there.", "af_heart")
    assert time.monotonic() - t < 3 and _until(lambda: _gone(child), 3.0)
    assert v.speak("Hello again.", "af_heart").startswith(b"RIFF") and v.started == 2


def test_an_answer_without_a_sound_is_a_speech_error(voices):
    for wav in ("", None):
        script = ("import json, sys\nprint(json.dumps({'ready': True, 'voices': ['af_heart']}), flush=True)\n"
                  "for line in sys.stdin:\n    req = json.loads(line)\n    if req.get('op') == 'quit': break\n"
                  f"    print(json.dumps({{'id': req['id'], 'ok': True, 'wav': {wav!r}}}), flush=True)\n")
        v = voices([sys.executable, "-c", script])
        with pytest.raises(speech.SpeechError) as e:
            v.speak("Hello there.", "af_heart")
        assert str(e.value) == "the reading voice answered without a sound" and v.running and v.last_error is None


def _speech_home(home):
    py = home / "venv/bin/python"
    py.parent.mkdir(parents=True)
    py.write_text("")
    py.chmod(0o755)
    k = home / "models/kokoro"
    k.mkdir(parents=True)
    for f in ("kokoro-v1.0.int8.onnx", "voices-v1.0.bin"):
        (k / f).write_bytes(b"x")


def test_the_ear_lives_beside_the_voice(tmp_path):
    cfg = {"speech": {"home": str(tmp_path), "device": "cpu", "cpu_threads": 4}}
    assert speech.worker_command(cfg, "whisper") == [
        str(tmp_path / "venv/bin/python"), "-I", str(speech.WORKER), "--engine", "whisper", "--models", str(tmp_path / "models/hf"),
        "--device", "cpu", "--threads", "4", "--ear-model", "large-v3-turbo", "--cpu-ear-model", "small.en"]
    assert speech.ear_dir(cfg, "small.en") == tmp_path / "models/hf/hub/models--Systran--faster-whisper-small.en"
    assert speech.ear_dir(cfg, "me/mine") == tmp_path / "models/hf/hub/models--me--mine"
    assert speech.ear_dir(cfg, "/opt/ear") == Path("/opt/ear")


def test_ear_ready_says_what_is_missing(tmp_path):
    cfg = {"speech": {"home": str(tmp_path)}}
    assert speech.ear_ready(cfg) == speech.ready(cfg) and "no Python" in speech.ear_ready(cfg)
    _speech_home(tmp_path)
    turbo = tmp_path / "models/hf/hub/models--mobiuslabsgmbh--faster-whisper-large-v3-turbo"
    assert speech.ear_ready(cfg) == f"The listening model is missing: {turbo} (docs/SETUP.md §23)."
    (tmp_path / "models/hf/hub/models--Systran--faster-whisper-small.en").mkdir(parents=True)
    assert speech.ear_ready(cfg) is None


def test_the_ear_gets_its_libraries_and_no_secrets(tmp_path, monkeypatch):
    cfg = {"speech": {"home": str(tmp_path)}}
    monkeypatch.setenv("NOTION_TOKEN", "secret")
    assert "LD_LIBRARY_PATH" not in speech.ear_env(cfg)
    for n in ("cudnn", "cublas"):
        (tmp_path / f"venv/lib/python3.12/site-packages/nvidia/{n}/lib").mkdir(parents=True)
    libs = speech.cuda_libs(cfg)
    assert libs == sorted(libs) and len(libs) == 2 and libs[0].endswith("cublas/lib")
    env = speech.ear_env(cfg)
    assert env["LD_LIBRARY_PATH"] == ":".join(libs) and env["HF_HOME"] == str(tmp_path / "models/hf")
    assert "NOTION_TOKEN" not in env and "NOTION_TOKEN" not in speech.worker_env()


def test_the_listen_key():
    import yaml
    from conftest import FIXTURE
    assert "review.aloud.listen" in C.SETTINGS_KEYS and C.DEFAULTS["review.aloud.listen"] is True
    assert "review.aloud.listen" not in C.PAID_SWITCHES and "review.aloud.listen" not in C.ON_WHEN_NEW
    assert C.value({}, "review.aloud.listen") is True
    for path in (C.EXAMPLE_CONFIG, C.STARTER_CONFIG, FIXTURE):
        assert yaml.safe_load(Path(path).read_text(encoding="utf-8"))["review"]["aloud"]["listen"] is True, Path(path).name


# --- stage 3: the ear's client (Review aloud, part 3, task 5) ------------------------------------------------------

@pytest.fixture
def ears():
    made = []

    def make(*a, **k):
        e = speech.Ear(*a, **k)
        made.append(e)
        return e
    yield make
    for e in made:
        e.stop()


def _script(text: str, logprob=None) -> bytes:
    """A clip the silent engine answers with `text` (padded to whole PCM16 samples)."""
    import json
    raw = b"SCRIPT:" + json.dumps({"text": text, "logprob": logprob}).encode()
    return raw + b"\0" * (len(raw) % 2)


def test_the_ear_hears_through_its_worker(ears):
    e = ears(SILENT)
    assert not e.running and e.started == 0
    clip = _script("Keep.", -0.2)
    h = e.hear(clip)
    assert isinstance(h, speech.Heard) and isinstance(h, tuple)
    assert (h.text, h.logprob, h.speech_ms) == ("Keep.", -0.2, round(len(clip) / 2 / 16000 * 1000))
    assert isinstance(h.ms, int) and h.ms >= 0
    n = e.hear(bytes(3200))                                       # nothing heard
    assert (n.text, n.logprob, n.speech_ms) == ("", None, 0) and isinstance(n.ms, int) and n.ms >= 0
    assert e.started == 1 and e.running and e.last_error is None
    pid = e.pid
    e.stop()
    assert not e.running and e.pid is None and _gone(pid)


def test_an_ear_refusal_is_not_last_error(ears):
    e = ears(SILENT)
    with pytest.raises(speech.Refused, match="not 16 kHz"):
        e.hear(bytes(3200), 8000)
    assert e.last_error is None and e.running
    with pytest.raises(speech.Refused, match="not PCM16"):
        e.hear(b"\x01\x02\x03")
    assert e.last_error is None and e.hear(_script("Next.")).text == "Next." and e.started == 1


def test_a_dead_ear_is_replaced(ears):
    e = ears(SILENT)
    e.warm()
    os.kill(e.pid, signal.SIGKILL)
    assert _until(lambda: not e.running)
    assert e.hear(_script("Undo.")).text == "Undo."
    assert e.started == 2 and e.running and e.last_error is None


def test_voice_still_speaks(voices):
    """Voice and Ear are one Worker: starting, deadlines, the group kill, the idle stop, last_error; each adds its calls."""
    assert issubclass(speech.Voice, speech.Worker) and issubclass(speech.Ear, speech.Worker)
    assert not hasattr(speech.Ear, "speak") and not hasattr(speech.Voice, "hear")
    v = voices(SILENT)
    assert v.speak("Keep this one.", "af_heart").startswith(b"RIFF") and v.started == 1 and v.last_error is None


def test_the_ear_says_who_failed(ears):
    e = ears([sys.executable, "-c", "import time; time.sleep(30)"], start_timeout_s=0.5)
    with pytest.raises(speech.SpeechError, match="^the listening model took longer than 0.5 s$"):
        e.warm()
    assert e.last_error == "the listening model took longer than 0.5 s"
    e = ears([sys.executable, "-c", "raise SystemExit(3)"])
    with pytest.raises(speech.SpeechError, match="^the listening model stopped \\(exit 3\\)$"):
        e.warm()


def test_a_whole_30_second_clip_goes_through_the_pipe(ears):
    """960,000 bytes of PCM is about 1.3 MB of base64 on one line: written whole, answered within the call's deadline."""
    e = ears(SILENT, call_timeout_s=15)
    t = time.monotonic()
    h = e.hear(bytes(speech.MAX_PCM))
    assert h.text == "" and h.logprob is None and time.monotonic() - t < 15
    assert e.hear(_script("Keep it.")).text == "Keep it." and e.started == 1
    with pytest.raises(speech.Refused, match="audio over 30 seconds"):
        e.hear(bytes(speech.MAX_PCM + 2))
    assert e.last_error is None and e.started == 1


DEAF = "import json, time\nprint(json.dumps({'ready': True, 'voices': []}), flush=True)\ntime.sleep(30)\n"


def test_a_clip_to_a_worker_that_never_reads_fails_in_time(ears):
    """The pipe fills and the write would block for good: the write is bounded by the call's deadline too."""
    e = ears([sys.executable, "-c", DEAF], call_timeout_s=0.5)
    e.warm()
    pid = e.pid
    t = time.monotonic()
    with pytest.raises(speech.SpeechError, match="^the listening model took longer than 0.5 s$"):
        e.hear(bytes(speech.MAX_PCM))
    assert time.monotonic() - t < 3 and _gone(pid) and not e.running
    assert e.last_error == "the listening model took longer than 0.5 s"
    t = time.monotonic()
    e.stop()
    assert time.monotonic() - t < 1


def test_the_ear_gets_the_environment_it_is_given_and_no_secrets(ears, monkeypatch, tmp_path):
    monkeypatch.setenv("NOTION_TOKEN", "x")
    script = "import json, os, sys; print(json.dumps({'ready': True, 'voices': sorted(os.environ)}), flush=True); sys.stdin.read()"
    cfg = {"speech": {"home": str(tmp_path)}}
    names = ears([sys.executable, "-c", script], env=speech.ear_env(cfg)).warm()["voices"]
    assert "HF_HOME" in names and "NOTION_TOKEN" not in names
    names = ears([sys.executable, "-c", script]).warm()["voices"]                # no env given: worker_env()
    assert "HF_HOME" not in names and "HF_HUB_OFFLINE" in names and "NOTION_TOKEN" not in names


def test_ear_for_runs_the_whisper_engine(tmp_path):
    cfg = {"speech": {"home": str(tmp_path), "idle_s": 40}}
    e = speech.ear_for(cfg)
    assert isinstance(e, speech.Ear) and e.cmd == speech.worker_command(cfg, "whisper") and e.env == speech.ear_env(cfg)
    assert e.call_timeout_s == 15 and e.idle_s == 40 and e.started == 0 and not e.running
    assert speech.ear_for({"speech": {"home": str(tmp_path), "idle_s": "x"}}).idle_s == 300
    assert not hasattr(speech, "Protocol")                         # stage 2's declared Ear is gone


def test_the_ear_limits_are_the_workers():
    from factotum.speech import worker
    assert speech.MAX_PCM == worker.MAX_PCM == 960_000 and speech.EAR_RATE == worker.EAR_RATE == 16000


def test_resample_is_linear():
    import array
    up = array.array("h", [0, 300, 600, 900, 1200, 1500]).tobytes()
    out = array.array("h")
    out.frombytes(speech.resample(up, 24000, 16000))
    assert list(out) == [0, 450, 900, 1350]
    assert speech.resample(up, 16000, 16000) == up and speech.resample(b"", 24000, 16000) == b""
    assert len(speech.resample(bytes(2 * 24000), 24000, 16000)) == 2 * 16000
    loud = array.array("h", [32767, -32768] * 50).tobytes()
    assert len(speech.resample(loud, 24000, 16000)) == 2 * 66
    with pytest.raises(ValueError):
        speech.resample(up, 0, 16000)


TONE_VOICE = (
    "import base64, io, json, sys, wave\n"
    "print(json.dumps({'ready': True, 'device': 'cpu', 'model': 'tone', 'voices': ['af_heart']}), flush=True)\n"
    "for line in sys.stdin:\n"
    "    req = json.loads(line)\n"
    "    if req.get('op') == 'quit': break\n"
    "    b = io.BytesIO()\n"
    "    with wave.open(b, 'wb') as w:\n"
    "        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)\n"
    "        w.writeframes(b'\\x00\\x10' * (2400 * len(req['text'].split())))\n"
    "    print(json.dumps({'id': req['id'], 'ok': True, 'wav': base64.b64encode(b.getvalue()).decode()}), flush=True)\n")


def _ear_hearing(sound: str, silence: str = "", short_is_sound: bool = False) -> str:
    """A stand-in ear: `sound` for a 16 kHz clip that has any sound in it (or, with `short_is_sound`, that is shorter than
    a second, as the silent reading voice's zeros are), `silence` for the rest."""
    return ("import base64, json, sys\n"
            "print(json.dumps({'ready': True, 'device': 'cpu', 'model': 'fake-ear', 'voices': []}), flush=True)\n"
            "for line in sys.stdin:\n"
            "    req = json.loads(line)\n"
            "    if req.get('op') == 'quit': break\n"
            "    pcm = base64.b64decode(req['pcm'])\n"
            f"    loud = len(pcm) < 32000 if {short_is_sound!r} else any(pcm)\n"
            f"    said = ({sound!r} if loud else {silence!r}) if req['rate'] == 16000 else ''\n"
            "    print(json.dumps({'id': req['id'], 'ok': True, 'text': said, 'logprob': -0.1 if said else None,\n"
            "                      'speech_ms': 0, 'ms': 1}), flush=True)\n")


HEARS_SOUND = _ear_hearing("Keep it.")


def _check_env(tmp_path, monkeypatch):
    """speech-check's surroundings in tmp_path: the fixture's config, a database, and a HOME there, so nothing it resolves
    names the owner's real speech install (the reads that would look there are monkeypatched as well)."""
    from conftest import FIXTURE
    from factotum.db import connect, init_db
    db = tmp_path / "check.db"
    init_db(connect(db))
    monkeypatch.setenv("FACTOTUM_CONFIG", str(FIXTURE))
    monkeypatch.setenv("FACTOTUM_DB", str(db))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(speech, "ready", lambda cfg: None)
    monkeypatch.setattr(speech, "ear_ready", lambda cfg: None)
    return db


def test_speech_check_has_the_ear_lines(tmp_path, monkeypatch, capsys):
    from factotum import __main__ as cli
    from factotum.db import connect
    db = _check_env(tmp_path, monkeypatch)
    made = []
    monkeypatch.setattr(speech, "voice_for", lambda cfg: made.append(speech.Voice([sys.executable, "-c", TONE_VOICE])) or made[-1])
    monkeypatch.setattr(speech, "ear_for", lambda cfg: made.append(speech.Ear([sys.executable, "-c", HEARS_SOUND])) or made[-1])
    assert cli.main(["speech-check"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 7 and lines[2].startswith("worker: ready in") and lines[3].startswith("reading voice af_heart: ")
    assert lines[4].startswith("clip: MP3 could not be made here: ")      # the fake voice answers no MP3; WAV is the default, so not a failure
    assert lines[5].startswith("ear: ready in ") and lines[5].endswith(" s · cpu · fake-ear")
    assert lines[6].startswith('heard "Keep it." in ') and lines[6].endswith(" s; silence: nothing heard")
    assert len(made) == 2 and not any(w.running for w in made)   # both workers let go
    monkeypatch.setattr(speech, "ear_ready", lambda cfg: "The listening model is missing: /nowhere (docs/SETUP.md §23).")
    assert cli.main(["speech-check"]) == 1
    out = capsys.readouterr().out
    assert out.splitlines()[-1] == "The listening model is missing: /nowhere (docs/SETUP.md §23)." and "Traceback" not in out
    monkeypatch.setattr(speech, "ear_ready", lambda cfg: None)
    bad = "import json; print(json.dumps({'ready': False, 'error': 'no ear here'}), flush=True); raise SystemExit(2)"
    monkeypatch.setattr(speech, "ear_for", lambda cfg: made.append(speech.Ear([sys.executable, "-c", bad])) or made[-1])
    assert cli.main(["speech-check"]) == 1
    assert capsys.readouterr().out.splitlines()[-1] == "speech check failed: no ear here"
    assert not any(w.running for w in made)
    assert not connect(db).execute("SELECT COUNT(*) FROM runs").fetchone()[0]


def test_speech_check_fails_when_mp3_is_chosen_and_cannot_be_made(tmp_path, monkeypatch, capsys):
    from factotum import __main__ as cli
    _check_env(tmp_path, monkeypatch)
    real = speech.clip_format
    monkeypatch.setattr(speech, "clip_format", lambda cfg: "mp3")
    monkeypatch.setattr(speech, "voice_for", lambda cfg: speech.Voice([sys.executable, "-c", TONE_VOICE]))
    assert cli.main(["speech-check"]) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[-1] == "speech check failed: speech.clip_format is mp3 and MP3 could not be made" and real({}) == "wav"


def test_speech_check_prints_only_the_silence_half_without_a_clip(tmp_path, monkeypatch, capsys):
    """A reading voice whose sound cannot be made into a clip for the ear (not mono PCM16): only the silence half."""
    from factotum import __main__ as cli
    _check_env(tmp_path, monkeypatch)
    stereo = TONE_VOICE.replace("w.setnchannels(1)", "w.setnchannels(2)")
    monkeypatch.setattr(speech, "voice_for", lambda cfg: speech.Voice([sys.executable, "-c", stereo]))
    monkeypatch.setattr(speech, "ear_for", lambda cfg: speech.Ear([sys.executable, "-c", HEARS_SOUND]))
    assert cli.main(["speech-check"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "silence: nothing heard"
    monkeypatch.setattr(speech, "ear_for", lambda cfg: speech.Ear([sys.executable, "-c", _ear_hearing("", "Thank you.")]))
    assert cli.main(["speech-check"]) == 1                       # words in silence: listening does not work
    assert capsys.readouterr().out.splitlines()[-2:] == [
        'silence: heard "Thank you."', "speech check failed: the listening model heard words in a second of silence"]


@pytest.mark.parametrize("sound, silence, code, line, why", [
    ("", "", 1, "heard nothing in {t} s; silence: nothing heard",
     'speech check failed: the listening model heard nothing in the reading voice\'s "Keep it."'),
    ("Keep it.", "Thank you.", 1, 'heard "Keep it." in {t} s; silence: heard "Thank you."',
     "speech check failed: the listening model heard words in a second of silence"),
    ("Keep hit.", "", 0, 'heard "Keep hit." in {t} s; silence: nothing heard', None),
])
def test_speech_check_says_whether_listening_works(tmp_path, monkeypatch, capsys, sound, silence, code, line, why):
    """Ruling 7: nothing heard in the reading voice's clip, or words in silence, is a failed check (exit 1, the line still
    printed, then why); other words than "Keep it." are only printed."""
    import re
    from factotum import __main__ as cli
    _check_env(tmp_path, monkeypatch)
    made = []
    monkeypatch.setattr(speech, "voice_for", lambda cfg: made.append(speech.Voice([sys.executable, "-c", TONE_VOICE])) or made[-1])
    monkeypatch.setattr(speech, "ear_for", lambda cfg: made.append(speech.Ear([sys.executable, "-c", _ear_hearing(sound, silence)])) or made[-1])
    assert cli.main(["speech-check"]) == code
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == (8 if why else 7) and lines[5].startswith("ear: ready in ")
    assert re.fullmatch(re.escape(line).replace(re.escape("{t}"), r"\d+\.\d\d"), lines[6]), lines[6]
    assert (lines[7] if why else None) == why
    assert len(made) == 2 and not any(w.running for w in made)


def test_the_suite_never_finds_the_owners_speech_install(cfg):
    """Clock fix round, ruling 13: conftest points speech.HOME at a temp folder for every test, so the fixture config's
    empty `speech.home` cannot reach the real install under the owner's home."""
    import os
    from pathlib import Path
    real = Path(os.path.expanduser("~")).resolve()
    home = speech.paths(cfg)["home"].resolve()
    assert real not in home.parents and home != real
    assert not home.is_relative_to(Path(os.path.expanduser("~/.local/share")).resolve())
    assert speech.ready(cfg).startswith("Speech is not installed")


def test_touch_moves_a_running_workers_idle_clock_and_starts_nothing(voices):
    """B8 (2026-11-21): a live aloud session touches the ear, so its model is not unloaded mid-session."""
    v = voices(SILENT, idle_s=0.8)
    v.warm()
    first = v.idle_at
    assert first is not None and v.running
    time.sleep(0.3)
    v.touch()
    assert v.idle_at > first and v.running and v.started == 1
    time.sleep(0.6)                                               # past the first deadline, before the touched one
    assert v.running
    assert _until(lambda: not v.running, 3.0) and v.idle_at is None
    v.touch()                                                     # stopped: nothing starts, no timer
    assert not v.running and v.started == 1 and v.idle_at is None and v._timer is None
    cold = voices(SILENT, idle_s=0.8)
    cold.touch()
    assert cold.started == 0 and not cold.running and cold._timer is None
