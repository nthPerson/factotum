from pathlib import Path

from factotum import config as C
from factotum import speech


def test_speech_lives_under_the_users_home_unless_a_key_says_otherwise(monkeypatch, tmp_path):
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
