"""Ruling 29 (assistant, stage 2B, task 1): every keeper a test begins is stopped by conftest's `_stop_keepers`, whoever made
its app. These tests are correct under any order and any distribution: none depends on another having run."""
import subprocess
import threading
import time

import pytest
from fastapi.testclient import TestClient

import conftest
from factotum import speech
from factotum.api import create_app


def _alive():
    return [t for t in threading.enumerate() if t.name == "aloud-keeper" and t.is_alive()]


def _session(cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(speech, "ready", lambda cfg: None)
    monkeypatch.setattr(speech, "ear_ready", lambda cfg: None)
    c = TestClient(create_app(cfg, db_path=str(tmp_path / "k.db")))
    assert c.put("/api/settings", json={"values": {"review.aloud.enabled": True}}).status_code == 200
    r = c.post("/api/aloud/start", json={"device": "Desk"})
    assert r.status_code == 200, r.text
    return c


def test_a_test_that_starts_a_session_leaves_the_keeper_to_the_fixture(cfg, tmp_path, monkeypatch):
    """The session's start begins the app's keeper, the fixture has recorded it, and the test never stops its app."""
    c = _session(cfg, tmp_path, monkeypatch)
    k = c.app.state.keeper
    assert k in conftest.KEEPERS and k._thread is not None and k._thread.is_alive()
    assert len(conftest.KEEPERS) == 1                      # only this test's: no other test's keeper is listed


def test_the_fixtures_stop_list_ends_the_thread_within_three_seconds(cfg, tmp_path, monkeypatch):
    """Without relying on another test having run: start a session, stop what the fixture recorded, and the thread is gone."""
    c = _session(cfg, tmp_path, monkeypatch)
    mine = list(conftest.KEEPERS)
    assert mine and mine[0] is c.app.state.keeper
    threads = [k._thread for k in mine if k._thread is not None]
    assert threads and all(t.is_alive() for t in threads)
    for k in mine:
        k.stop()
        k.stop()                                           # twice is harmless
    deadline = time.monotonic() + 3
    while any(t.is_alive() for t in threads) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not any(t.is_alive() for t in threads)


def test_the_fixture_stops_a_keeper_begun_directly_and_survives_a_failing_stop(tmp_path, monkeypatch):
    """A keeper begun with no app at all is recorded too; the teardown's loop is the fixture's own, so it is run here by
    hand on a list whose first stop raises: the second still stops (the logic of the fixture's loop, not a pytest hook)."""
    from factotum.aloud.keep import Keeper
    ks = [Keeper(str(tmp_path / "x.db"), lambda: [], lambda: {}, tick_s=0.005) for _ in range(2)]
    for k in ks:
        k.begin()
    assert all(k in conftest.KEEPERS for k in ks)
    calls = []

    def boom():
        calls.append("boom")
        raise RuntimeError("stop failed")
    real = ks[1].stop
    monkeypatch.setattr(ks[0], "stop", boom)
    for k in list(conftest.KEEPERS):                       # the fixture's loop
        try:
            k.stop()
        except Exception:
            pass
    assert calls == ["boom"] and ks[1]._stop.is_set()
    real()
    ks[0]._stop.set()


def test_keepers_are_per_test_state():
    """Whatever ran before in this process, this test starts with an empty list."""
    assert conftest.KEEPERS == []


def test_review_said_is_not_edited():
    try:
        r = subprocess.run(["git", "diff", "--quiet", "8fb301c", "--", "tests/review_said.py", "tests/golden/review_said.json"],
                           cwd=conftest.C.ROOT, capture_output=True, timeout=30)
        have = subprocess.run(["git", "cat-file", "-e", "8fb301c^{commit}"], cwd=conftest.C.ROOT, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        pytest.skip("git is not available")
    if have.returncode != 0:
        pytest.skip("the commit 8fb301c is not in this checkout")
    assert r.returncode == 0, "tests/review_said.py or tests/golden/review_said.json differ from 8fb301c"
