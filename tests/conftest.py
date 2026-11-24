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


@pytest.fixture(autouse=True)
def _no_real_reader(monkeypatch):
    """Stage 4's reader run (`factotum/claude/reader.py`) starts `claude` with web tools: no test may. Its Popen is read at
    call time from `reader.POPEN`, so every run a test does not hand its own popen_ (tests/fake_reader.py) refuses, as a
    machine with no `claude` program would (the run answers "claude binary not found")."""
    from factotum.claude import reader

    def refuse(cmd, **kw):
        raise FileNotFoundError("the suite never runs claude")
    monkeypatch.setattr(reader, "POPEN", refuse)


@pytest.fixture(autouse=True)
def _no_real_resolve(monkeypatch):
    """`urlcheck.public_url` looks a name up through `urlcheck.RESOLVE` unless it is given a resolver: no test resolves a real
    name (the network, and an answer that changes under the suite). A name is refused unless a test passes its own resolver."""
    from factotum import urlcheck

    def refuse(*a, **k):
        raise OSError("the suite never resolves a real name")
    monkeypatch.setattr(urlcheck, "RESOLVE", refuse)


REFUSED_HOSTS: list = []    # hosts the source guard refused during the running test (cleared at each test's start)


@pytest.fixture(autouse=True)
def _no_real_source(monkeypatch):
    """Stage 4's source client (`factotum/mcp_http.py`) given no transport would open a real connection: every Client made
    without one gets a transport that reaches this machine only (the fake MCP servers on 127.0.0.1) and refuses any other
    host before a socket is opened, as a machine with no network would (the call answers `unreachable`)."""
    import httpx
    from factotum import mcp_http
    REFUSED_HOSTS.clear()

    class LoopbackOnly(httpx.BaseTransport):
        def __init__(self):
            self._real = None

        def handle_request(self, request):
            host = request.url.host
            if host not in ("127.0.0.1", "localhost", "::1"):
                REFUSED_HOSTS.append(host)
                raise httpx.ConnectError("the suite never opens a real connection", request=request)
            if self._real is None:
                self._real = httpx.HTTPTransport(verify=True)
            return self._real.handle_request(request)

        def close(self):
            if self._real is not None:
                self._real.close()
    monkeypatch.setattr(mcp_http, "TRANSPORT", LoopbackOnly)


KEEPERS: list = []      # the Keepers begun during the running test (per-test state: cleared at each test's start and end)


@pytest.fixture(autouse=True)
def _stop_keepers(monkeypatch, request):
    """Every Keeper begun during the test, whoever made its app (a fixture, a helper, a harness such as
    tests/review_said.py's _Run), is stopped at the test's end and its thread joined (bounded); a keeper thread still
    alive after that fails the test by name. A test that starts a session through a client and never stops its app left a
    daemon thread `aloud-keeper` looking at the database every 30 s for the rest of the process (35 alive at once were
    seen), and a look that fell inside a test counting connections or ear touches tipped it. `KEEPERS` is the one list,
    emptied at the start and the end of each test, so no test sees another's; stopping twice is harmless (a test that
    stops its own keeper, as test_assist_api's client does)."""
    import threading
    from factotum.aloud.keep import Keeper
    KEEPERS.clear()
    real = Keeper.begin

    def begin(self, *a, **k):
        if self not in KEEPERS:
            KEEPERS.append(self)
        return real(self, *a, **k)
    monkeypatch.setattr(Keeper, "begin", begin)
    yield
    made = list(KEEPERS)
    KEEPERS.clear()
    for k in made:
        try:
            k.stop()
        except Exception:                      # noqa: BLE001: one keeper's failure never skips the others nor masks the test's own
            pass
    for k in made:
        t = k._thread
        if t is not None and t is not threading.current_thread():
            t.join(3)
    alive = [k._thread for k in made if k._thread is not None and k._thread.is_alive()]
    if alive:
        pytest.fail(f"{request.node.nodeid}: {len(alive)} aloud-keeper thread(s) still alive after stop and a 3 s join", pytrace=False)


@pytest.fixture(autouse=True)
def _stop_lookups():
    """Every lookup worker made during the test (`outside.Lookups`, an app's or a test's own) is stopped at its end: its thread
    and any reader it started (the stand-in, tests/fake_reader.py) never outlive the test that started them."""
    from factotum import outside
    before = set(outside._WORKERS)
    yield
    for w in list(outside._WORKERS):
        if w not in before:
            try:
                w.stop(wait_s=5)
            except Exception:                      # noqa: BLE001: one worker's failure never masks the test's own
                pass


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
