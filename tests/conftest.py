"""Shared fixtures. test_core.py keeps its own copies; new test modules use these."""
import os
import re
from datetime import date
from pathlib import Path

import pytest

from factotum import config as C
from factotum.db import connect, init_db

TODAY = date(2026, 11, 1)
FIXTURE = Path(__file__).parent / "fixtures" / "factotum.fixture.yaml"
SPEECH_HOME = __import__("factotum.speech", fromlist=["HOME"]).HOME   # the code's default, read before _no_real_speech moves it


def _example_env_names() -> set[str]:
    """The variable names `.env.example` lists (lines like NAME=...)."""
    text = (C.ROOT / ".env.example").read_text()
    return set(re.findall(r"^([A-Z][A-Z0-9_]*)=", text, re.M))


@pytest.fixture(autouse=True)
def _no_real_env(monkeypatch):
    """The owner's .env sits in the main checkout's root; a test that passes only because a real token is present proves nothing (and may reach the real service)."""
    monkeypatch.setattr(C, "load_dotenv", lambda *a, **k: False)
    for name in _example_env_names():
        monkeypatch.delenv(name, raising=False)
    for name in [k for k in os.environ if k.startswith("SLACK_TOKEN_")]:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def _no_real_speech(monkeypatch, tmp_path_factory):
    """The fixture config's empty `speech.home` falls back to `speech.HOME`, which on the owner's machine is a real install
    (it warmed a real model inside the suite once, and a glob read it another time): every test gets an empty folder
    instead. A test that needs speech files builds them under its own tmp_path and names that home in its config."""
    from factotum import speech
    monkeypatch.setattr(speech, "HOME", str(tmp_path_factory.mktemp("speech-home")))


@pytest.fixture(autouse=True)
def _no_real_claude(monkeypatch):
    """Review aloud's assistant (stage 4) is made by the API on a sentence's first need, and sentences are on when absent:
    a test that forgets to put its own in `app.state.assistant` must never start the real `claude`. An Assistant made with
    the real Popen gets one that refuses, as a machine with no `claude` program would (it answers "missing")."""
    import subprocess
    from factotum.aloud import assistant as A
    real = A.Assistant.__init__

    def refuse(cmd, **kw):
        raise FileNotFoundError("the suite never runs claude")

    def init(self, *a, popen_=subprocess.Popen, **kw):
        real(self, *a, popen_=refuse if popen_ is subprocess.Popen else popen_, **kw)
    monkeypatch.setattr(A.Assistant, "__init__", init)


@pytest.fixture
def cfg():
    return C.load(FIXTURE)


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "t.db")
    init_db(c)
    return c


def task(**kw):
    base = dict(id=1, name="x", project="COMPE 510", status="open", hard=0, mentions=1,
                created_at="2026-10-01T00:00:00+00:00", edited_at="2026-10-01T00:00:00+00:00", last_mention_at="2026-10-01")
    base.update(kw)
    return base
