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
def _no_real_runner(monkeypatch):
    """`runner.run` (every headless run: tagging, filing, ripples, the planner…) given no `exec_` / `popen_` of its own would
    start the real `claude`; tagging is on when its key is absent, so a ticked Scheduler could reach it (task stats 1b, fix
    round 1). Such a call gets a stand-in that refuses, as a machine with no `claude` program would (the run answers "claude
    binary not found"). A test that hands its own `exec_` or `popen_`, or replaces `runner.run`, is untouched."""
    import subprocess
    from factotum.claude import runner
    real = runner.run

    def refuse(cmd, *a, **kw):
        raise FileNotFoundError("the suite never runs claude")

    def guarded(*a, exec_=subprocess.run, popen_=subprocess.Popen, **kw):
        return real(*a, exec_=refuse if exec_ is subprocess.run else exec_, popen_=refuse if popen_ is subprocess.Popen else popen_, **kw)
    monkeypatch.setattr(runner, "run", guarded)


@pytest.fixture(autouse=True)
def _no_marks(monkeypatch):
    """A test marks Claude runs (`claude/marks.py`) only in the database it names itself: the process-wide target starts unset."""
    from factotum.claude import marks
    monkeypatch.setattr(marks, "_PATH", None)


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


class Pushes:
    """Stands in for app_push.send_all: records each notice; `sent` devices took it (0: none did, as with no device)."""
    def __init__(self, sent=1):
        self.notices, self.sent = [], sent

    def __call__(self, conn, cfg, notice):
        self.notices.append(notice)
        return {"devices": max(self.sent, 1), "sent": self.sent, "removed": 0, "failed": 0, "errors": []}


def a_device(conn, endpoint="https://push.invalid/test-phone"):
    """One row in push_subscriptions, so the scheduler sends reminders (it waits while no device has notifications on)."""
    conn.execute("INSERT OR IGNORE INTO push_subscriptions (endpoint, p256dh, auth, label, origin, created_at) VALUES (?, 'k', 'a', 'Phone', "
                 "'https://f.example', '2026-11-01T00:00:00+00:00')", (endpoint,))
    conn.commit()


def task(**kw):
    base = dict(id=1, name="x", project="COMPE 510", status="open", hard=0, mentions=1,
                created_at="2026-10-01T00:00:00+00:00", edited_at="2026-10-01T00:00:00+00:00", last_mention_at="2026-10-01")
    base.update(kw)
    return base


TEST_APPROVER = {"id": "dGVzdC1wYXNza2V5LWNyZWRlbnRpYWwtaWQ", "label": "Test phone"}    # made up for the suite: no one's key


def v2_describe(*, most="act", where=("worktree", "branch", "main"), max_budget=10.0, uncapped=False, max_hours=4,
                logged_in=True, approvers=(TEST_APPROVER,), version="2", claude_version="2.1.0") -> dict:
    """A version 2 wrapper's `describe` (tools/factotum-handoff do_describe): this machine's limits and the passkeys it trusts."""
    return {"version": version, "limits": {"most": most, "where": list(where), "max_budget_usd": max_budget, "uncapped": uncapped,
                                           "max_hours": max_hours},
            "max_running": 2, "detach": "setsid", "approvers": [dict(a) for a in approvers], "rp_id": "factotum.invalid",
            "wait_s": 600, "warnings": [],
            "claude": {"version": claude_version, "auth_method": "claude.ai", "login_expires_at": "2099-01-01T00:00:00Z",
                       "logged_in": logged_in}}


def v2_check(repo, *, path="/home/you/src/checkout", ok=True, why=None, clean=True, ignored=True, default_branch="main") -> dict:
    """A version 2 wrapper's `check` of a checkout whose origin holds `repo` (do_check's shape)."""
    return {"ok": ok, "why": why, "clean": clean if ok else None, "ignored": ignored if ok else None, "path": path,
            "remote_url": f"https://git.example.invalid/{repo}.git" if ok else None, "default_branch": default_branch if ok else None,
            "warn": None}


class FakeMachine:
    """A scripted machine for the hand-off tests, standing in for `handoff_machines.RUN` (the stage 5 seam). `answer(verb, value)`
    sets what every later call of that verb gets: a dict or a list (sent as its JSON on stdout, exit 0), bytes (sent as they are),
    ("exit", n) (that exit code, nothing on stdout; ("exit", n, stderr) with that stderr), an exception instance (raised, as subprocess.TimeoutExpired would be), or a
    callable(cmd, kw) returning one of those. `status` with no answer set is {"state": "unknown"}. `calls` records each call:
    {cmd, verb, args, input, env, timeout, json}: `json` is the object a version 2 verb took on stdin (check, request,
    approve), else None. `v2_describe` and `v2_check` above build the version 2 answers."""

    def __init__(self):
        self.calls: list[dict] = []
        self._answers: dict = {}

    def answer(self, verb: str, value) -> None:
        self._answers[verb] = value

    def __call__(self, cmd, input=None, capture_output=True, env=None, timeout=None, shell=False, check=False, **kw):
        import json
        import subprocess
        cmd = list(cmd)
        i = cmd.index("--") + 2 if "--" in cmd else 3
        verb, args = cmd[i], cmd[i + 1:]
        obj = None
        if verb in ("check", "request", "approve") and isinstance(input, bytes) and input:
            try:
                obj = json.loads(input.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                obj = None
        self.calls.append({"cmd": cmd, "verb": verb, "args": args, "input": input, "env": dict(env or {}), "timeout": timeout,
                           "json": obj})
        v = self._answers.get(verb, {"state": "unknown"} if verb == "status" else {})
        if callable(v):
            v = v(cmd, {"input": input, "env": env, "timeout": timeout})
        if isinstance(v, BaseException):
            raise v
        if isinstance(v, tuple) and len(v) in (2, 3) and v[0] == "exit":
            return subprocess.CompletedProcess(cmd, v[1], b"", v[2] if len(v) == 3 else b"")
        out = v if isinstance(v, bytes) else json.dumps(v).encode()
        return subprocess.CompletedProcess(cmd, 0, out, b"")


@pytest.fixture(autouse=True)
def _no_real_machine(monkeypatch):
    """Stage 5's hand-off reaches a machine only through `handoff_machines.RUN` (ssh, or the wrapper on this machine through
    the local route): no test may. Its RUN refuses here, loudly, so a test that builds an enabled config and forgets the
    fake raises instead of running `ssh` or a wrapper; `fake_machine` installs a scripted one. The readiness cache is emptied
    so one test's answer never reaches another."""
    from factotum import handoff_machines

    def refuse(cmd, *a, **kw):
        raise RuntimeError("the suite never reaches a machine (handoff_machines.RUN); use the fake_machine fixture")
    monkeypatch.setattr(handoff_machines, "RUN", refuse)
    handoff_machines.forget()
    yield
    handoff_machines.forget()


@pytest.fixture
def fake_machine(monkeypatch):
    """A scripted machine in place of `handoff_machines.RUN` for this test (FakeMachine)."""
    from factotum import handoff_machines
    m = FakeMachine()
    monkeypatch.setattr(handoff_machines, "RUN", m)
    return m
