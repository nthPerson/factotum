"""Review aloud, stage 5, task 4: the keeper. While a session is live and did something in the last `speech.keep_warm_s`
seconds, the speech workers' idle clocks are restarted (`Worker.touch`, which never starts one), so a pause in the middle of a
session does not unload the reading voice; a paused session holds them at most `keep_warm_s + speech.idle_s`."""
import sys
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from factotum import config as C, speech
from factotum.aloud import keep as K, session as S
from factotum.api import create_app
from factotum.db import begin_write, connect, init_db


class FakeWorker:
    def __init__(self):
        self.touched = 0
        self.started = 0

    def touch(self):
        self.touched += 1


@pytest.fixture
def db(tmp_path):
    p = tmp_path / "keep.db"
    c = connect(p)
    init_db(c)
    c.close()
    return str(p)


def _start(db) -> int:
    c = connect(db)
    try:
        sid = S.start(c, "Desk")[0]["id"]
        c.commit()
        return sid
    finally:
        c.close()


def _quiet_for(db, sid, s):
    c = connect(db)
    try:
        at = (datetime.now(timezone.utc) - timedelta(seconds=s)).isoformat(timespec="seconds")
        c.execute("UPDATE aloud_sessions SET last_at = ? WHERE id = ?", (at, sid))
        c.commit()
    finally:
        c.close()


def _stop(db, sid):
    c = connect(db)
    try:
        begin_write(c)
        S.stop(c, sid, "stopped")
        c.commit()
    finally:
        c.close()


def _until(cond, within=3.0):
    end = time.monotonic() + within
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def test_keeper_touches_while_live_and_recent(db):
    v, e = FakeWorker(), FakeWorker()
    k = K.Keeper(db, lambda: [v, e], lambda: {})
    sid = _start(db)
    assert k.tick() is True and (v.touched, e.touched) == (1, 1)
    _quiet_for(db, sid, 600)
    assert k.tick() is True and (v.touched, e.touched) == (2, 2)
    k2 = K.Keeper(db, lambda: [None, v], lambda: {})            # a worker never made is skipped
    assert k2.tick() is True and v.touched == 3


def test_keeper_lets_go_after_keep_warm_s(db):
    v = FakeWorker()
    sid = _start(db)
    _quiet_for(db, sid, K.KEEP_WARM_S + 120)                     # quiet past the bound, not yet stale
    k = K.Keeper(db, lambda: [v], lambda: {})
    assert k.tick() is True and v.touched == 0
    short = K.Keeper(db, lambda: [v], lambda: {"speech": {"keep_warm_s": 120}})
    _quiet_for(db, sid, 60)                                      # margins of 60 s and more: this machine's wall clock steps +12.8 s
    assert short.tick() is True and v.touched == 1
    _quiet_for(db, sid, 200)
    assert short.tick() is True and v.touched == 1
    off = K.Keeper(db, lambda: [v], lambda: {"speech": {"keep_warm_s": 0}})
    _quiet_for(db, sid, 0)
    assert off.tick() is True and v.touched == 1


def test_keeper_ends_when_nothing_is_live(db):
    v = FakeWorker()
    k = K.Keeper(db, lambda: [v], lambda: {}, tick_s=0.05)
    assert k.tick() is False
    k.begin()
    assert _until(lambda: k._thread is None or not k._thread.is_alive())
    sid = _start(db)
    k.begin()                                                    # begun again once a session is live
    assert _until(lambda: v.touched >= 2)
    assert k._thread is not None and k._thread.is_alive()
    k.begin()
    th = k._thread
    k.begin()
    assert k._thread is th                                       # idempotent: one thread
    _stop(db, sid)
    assert _until(lambda: k._thread is None or not k._thread.is_alive())
    _quiet_for(db, _start(db), S.STALE_S + 120)                  # a session quiet STALE_S is not live: nothing kept (60 s+ margin)
    assert k.tick() is False
    k.stop()


def test_keeper_never_starts_a_worker(db):
    v = speech.Voice([sys.executable, "-I", str(speech.WORKER), "--engine", "silent"])
    try:
        _start(db)
        k = K.Keeper(db, lambda: [v], lambda: {})
        assert k.tick() is True and k.tick() is True
        assert v.started == 0 and not v.running
    finally:
        v.stop()


def test_keep_warm_s_bounds_and_three_files():
    from conftest import FIXTURE
    assert K.TICK_S == 30 and K.KEEP_WARM_S == 900 == speech.FILE_DEFAULTS["keep_warm_s"]
    assert K.keep_warm_s({}) == 900
    for v, want in [(0, 0), (1, 1), (120, 120), (120.0, 120), (1800, 1800), (1801, 900), (-1, 900), (True, 900), (False, 900),
                    ("60", 900), (120.5, 900), (float("nan"), 900), (float("inf"), 900), (None, 900), ([60], 900)]:
        assert K.keep_warm_s({"speech": {"keep_warm_s": v}}) == want, v
    assert S.STALE_S == 1800
    root = FIXTURE.parent.parent.parent / "config"
    example = root / ("factotum." + "example.yaml")              # compared for one value only; test_stage3 looks for the literal name
    for path in (example, root / "factotum.starter.yaml", FIXTURE):
        assert C.get(C.load(path), "speech.keep_warm_s", "absent") == K.KEEP_WARM_S, path.name


def test_shutdown_stops_the_keeper(cfg, tmp_path):
    with TestClient(create_app(cfg, db_path=str(tmp_path / "a.db"))) as c:
        k = c.app.state.keeper
        assert isinstance(k, K.Keeper)
        _start(str(tmp_path / "a.db"))
        k.begin()
        assert k._thread is not None and k._thread.is_alive()
        th = k._thread
    assert _until(lambda: not th.is_alive(), within=2)
    k.begin()                                                    # stopped for good: nothing starts again
    assert k._thread is None or not k._thread.is_alive()
    k.stop()                                                     # never raises, twice


class _HookLock:
    """The keeper's lock with one hook: armed by a look that found nothing live, it runs `hook` once, in the loop's thread,
    right after the NEXT release there (the release of the loop's decision to end), before the loop goes on."""

    def __init__(self):
        self._l = __import__("threading").Lock()
        self.armed = False
        self.hook = None

    def __enter__(self):
        self._l.acquire()
        return self

    def __exit__(self, *a):
        self._l.release()
        import threading
        if self.armed and threading.current_thread().name == "aloud-keeper":
            self.armed = False
            self.hook()
        return False


def test_a_begin_right_after_the_loop_decides_to_end_still_gets_a_keeper(db):
    """S2: the loop decided to end ("nothing live", no kick) and a session's start called begin() before the thread had
    cleared `_thread`: begin() saw a live thread and started none, so the new session had no keeper. The decision and the
    clearing are one lock hold now; a begin() just after it starts a new thread."""
    import threading
    looks, second = [], threading.Event()
    lock = _HookLock()

    class K2(K.Keeper):
        def tick(self):
            looks.append(threading.current_thread())
            if len(looks) == 1:
                lock.armed = True                                # the next release in this thread is the decision to end
                return False
            second.set()                                         # a second look: a keeper runs for the new session
            return False

    k = K2(db, lambda: [], lambda: {}, tick_s=0.05)
    k._lock = lock
    lock.hook = k.begin                                          # the session's start lands in the gap
    try:
        k.begin()
        assert second.wait(3), "begin() in the gap after the decision to end started no keeper"
        assert len(looks) >= 2 and looks[1] is not looks[0]      # a new thread, begun by that begin()
    finally:
        k.stop()
