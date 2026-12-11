"""A Claude run in flight is marked before its process starts (`runs_open`, factotum/claude/marks.py), so a run the service's
end cut short still becomes a `runs` row at the next start, counted by the day's bounds (the open points F5 and HIGHLIGHTS)."""
import json
import os
import sqlite3
import subprocess
from types import SimpleNamespace

import pytest

from factotum import definitions, highlights as H, outside, tagging, usage
from factotum.aloud import assistant as A
from factotum.claude import marks, reader, runner
from factotum.db import connect, init_db, log_run, now_iso


def _envelope(result='{"ok": true}', cost=0.04):
    return json.dumps({"type": "result", "is_error": False, "result": result, "total_cost_usd": cost, "duration_ms": 900, "num_turns": 1,
                       "usage": {"input_tokens": 10, "output_tokens": 5}})


def _marks(path):
    c = sqlite3.connect(str(path))
    try:
        return c.execute("SELECT id, kind, budget_usd, model, session, pid FROM runs_open ORDER BY id").fetchall()
    finally:
        c.close()


def _dead_pid() -> int:
    p = subprocess.Popen(["true"])
    p.wait()
    return p.pid


def _plant(conn, *, kind="tagging", pid=None, boot=None, start=None, at="2026-12-10T18:00:00+00:00", budget=0.15, model="sonnet",
           session=None):
    cur = conn.execute("INSERT INTO runs_open (kind, started_at, budget_usd, model, session, pid, boot_id, proc_start) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (kind, at, budget, model, session, _dead_pid() if pid is None else pid, boot, start))
    conn.commit()
    return cur.lastrowid


@pytest.fixture
def path(tmp_path):
    p = tmp_path / "m.db"
    c = connect(p)
    init_db(c)
    c.close()
    marks.mark_into(p)
    return p


def test_a_mark_is_written_before_the_child_starts_and_goes_with_the_runs_row(path, cfg):
    seen = []

    def fake(cmd, **kw):
        seen.append(_marks(path))
        return SimpleNamespace(returncode=0, stdout=_envelope(), stderr="")
    res = runner.run(cfg, "filing", "p", exec_=fake)
    assert res.ok and len(seen[0]) == 1
    _id, kind, budget, model, session, pid = seen[0][0]
    assert (kind, pid, session) == ("filing", os.getpid(), None) and budget == pytest.approx(runner.BUDGETS_USD["filing"])
    assert model == runner._asked(cfg, "filing")
    assert len(_marks(path)) == 1 and res.usage.mark == _id          # still there until the caller's row is committed
    c = connect(path)
    log_run(c, "filing", res.duration_ms, ok=True, cost_usd=res.cost_usd, usage=res.usage)
    assert len(_marks(path)) == 1                                    # the delete is in the row's transaction, not before it
    c.commit()
    assert _marks(path) == [] and c.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 1
    assert res.usage == runner.Usage(model=res.usage.model, input_tokens=10, output_tokens=5, turns=1)   # the mark is no part of equality
    assert marks.settle(c) == 0
    c.close()


def test_the_stream_path_marks_too_and_a_run_that_never_started_leaves_no_mark(path, cfg):
    seen = []

    class Proc:
        def __init__(self, cmd, **kw):
            seen.append(_marks(path))
            self.stdin = SimpleNamespace(write=lambda s: None, close=lambda: None)
            self.stdout = iter([_envelope() + "\n"])
            self.stderr = SimpleNamespace(read=lambda: "")

        def wait(self, timeout=None):
            return 0
    res = runner.run(cfg, "chat_turn", "p", on_event=lambda ev: None, popen_=Proc)
    assert res.ok and len(seen[0]) == 1 and seen[0][0][1] == "chat-turn" and res.usage.mark == seen[0][0][0]

    def missing(cmd, **kw):
        raise FileNotFoundError("no claude here")
    res = runner.run(cfg, "tagging", "p", exec_=missing)
    assert not res.ok and res.usage is None and len(_marks(path)) == 1      # only the chat turn's, not yet logged

    def dead_login(cmd, **kw):
        return SimpleNamespace(returncode=1, stdout=json.dumps({"type": "result", "is_error": True, "result": "Not logged in · Please run /login",
                                                                "total_cost_usd": 0}), stderr="")
    res = runner.run(cfg, "ripple", "p", exec_=dead_login)
    assert res.auth_failed and len(_marks(path)) == 1                       # logged once a day at most: its mark is dropped at once

    def boom(cmd, **kw):
        raise RuntimeError("the caller's own fault")
    with pytest.raises(RuntimeError):
        runner.run(cfg, "ripple", "p", exec_=boom)
    assert len(_marks(path)) == 1


def test_a_process_that_does_not_mark_writes_nothing(tmp_path, cfg):
    marks.mark_into(None)

    def fake(cmd, **kw):
        return SimpleNamespace(returncode=0, stdout=_envelope(), stderr="")
    res = runner.run(cfg, "filing", "p", exec_=fake)
    assert res.ok and res.usage.mark is None


def test_runs_a_restart_cut_are_no_failures_in_the_days_limits(path, cfg):
    """The whole-round review's F1: three restarts in his day while a run was in flight must not rest tagging or highlights
    "until tomorrow" for failures; the rows still count their budget, and a real failure beside them still counts."""
    c = connect(path)
    today = definitions.today(cfg)
    at = now_iso()
    for _ in range(max(tagging.DAY_FAILURES, H.DAY_FAILURES)):
        _plant(c, kind="tagging", at=at, budget=0.01)
        _plant(c, kind="highlight", at=at, budget=0.01)
    assert marks.settle(c) == 2 * max(tagging.DAY_FAILURES, H.DAY_FAILURES)
    rest = tagging._rested(c, cfg, today)
    assert rest is None or rest["why"] != "failures"
    assert H._day(c, cfg, today)[0] == 0
    log_run(c, "tagging", 900, ok=False, error="timeout after 60s")
    log_run(c, "highlight", 900, ok=False, error="timeout after 60s")
    c.commit()
    assert H._day(c, cfg, today)[0] == 1
    for _ in range(tagging.DAY_FAILURES - 1):
        log_run(c, "tagging", 900, ok=False, error="timeout after 60s")
    c.commit()
    rest = tagging._rested(c, cfg, today)
    assert rest is not None and rest["why"] == "failures" and rest["n"] == tagging.DAY_FAILURES
    c.close()


def test_a_dead_processs_mark_becomes_one_failed_row_counted_by_the_day_bounds(path, cfg):
    c = connect(path)
    today = definitions.today(cfg)
    at = now_iso()
    _plant(c, kind="tagging", at=at, budget=0.15)
    _plant(c, kind="highlight", at=at, budget=0.10)
    assert marks.settle(c) == 2
    assert _marks(path) == []
    rows = [dict(r) for r in c.execute("SELECT * FROM runs ORDER BY id")]
    assert len(rows) == 2
    t, h = rows
    assert (t["kind"], t["ok"], t["started_at"], t["claude"], t["cost_usd"], t["input_tokens"], t["model"]) == ("tagging", 0, at, 1, 0.0, None, "sonnet")
    assert t["error"] == marks.WORDS["error"].format(kind="tagging", at=at, budget="$0.15") and t["error"].startswith("restart: ")
    assert "ended" in t["error"] and t["summary"] == marks.WORDS["summary"]
    # tagging's day: a restart row counts its whole budget, as a timeout does
    budget = float(runner.BUDGETS_USD["tagging"])
    assert tagging._row_cost(t, budget) == budget
    log_run(c, "tagging", 900, ok=True, summary="2 tasks tagged", cost_usd=tagging.DAY_USD - budget)
    c.commit()
    rest = tagging._rested(c, cfg, today)                               # the restart's budget brings the day to its bound
    assert rest is not None and rest["why"] == "cost" and rest["usd"] == pytest.approx(tagging.DAY_USD)
    # highlights' day gate: the budget, and no failure (the whole-round review's F1: a run the restart cut did not fail)
    assert H._day(c, cfg, today) == (0, pytest.approx(H._budget(cfg)))
    # Usage shows their cost as unknown (+), never the budget
    s = usage.summary(c, cfg, days=7)
    assert s["total"]["unknown_cost"] == 2 and s["total"]["cost_usd"] == pytest.approx(tagging.DAY_USD - budget)
    # a second start writes nothing more
    assert marks.settle(c) == 0 and c.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 3
    c.close()


def test_the_lookup_and_voice_bounds_count_a_restart_row(path, cfg):
    c = connect(path)
    _plant(c, kind="lookup", budget=0.15)
    _plant(c, kind="aloud-turn", budget=1.0, session="7")
    assert marks.settle(c) == 2
    look = c.execute("SELECT cost_usd, claude, input_tokens FROM runs WHERE kind = 'lookup'").fetchone()
    assert outside.counted_usd({"cost_usd": look[0], "claude": look[1], "input_tokens": look[2]}, 0.15) == 0.15
    turn = dict(zip(("cost_usd", "claude", "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "error", "duration_ms", "session"),
                    c.execute("SELECT cost_usd, claude, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, error, duration_ms, session "
                              "FROM runs WHERE kind = 'aloud-turn'").fetchone()))
    assert turn["session"] == "7" and A.counted_usd(turn) >= A.KILLED_TURN_USD
    c.close()


def test_a_living_processs_mark_is_left_alone(path):
    c = connect(path)
    me = os.getpid()
    _plant(c, pid=me, boot=marks.boot_id(), start=marks.proc_start(me))
    other = subprocess.Popen(["sleep", "30"])
    try:
        _plant(c, pid=other.pid, boot=marks.boot_id(), start=marks.proc_start(other.pid))
        assert marks.settle(c) == 0 and len(_marks(path)) == 2
    finally:
        other.kill()
        other.wait()
    assert marks.settle(c) == 1 and len(_marks(path)) == 1          # the second process is gone now; this one still lives
    c.close()


def test_a_pid_used_again_or_another_boot_is_not_the_marks_process(path):
    c = connect(path)
    me = os.getpid()
    if marks.boot_id() is None:
        pytest.skip("no /proc boot id here")
    _plant(c, pid=me, boot=marks.boot_id(), start="1")                    # this pid, but a process that started at another time
    _plant(c, pid=me, boot="another-boot", start=marks.proc_start(me))    # this pid and start, before a reboot
    assert marks.settle(c) == 2 and _marks(path) == []
    c.close()


def test_a_run_whose_row_never_committed_is_counted_once(path, cfg):
    """The process died between the run's end and the caller's commit: the mark is still there and becomes the row; had the row
    committed, the mark would be gone with it (never both)."""
    def fake(cmd, **kw):
        return SimpleNamespace(returncode=0, stdout=_envelope(), stderr="")
    res = runner.run(cfg, "tagging", "p", exec_=fake)
    c = connect(path)
    log_run(c, "tagging", 900, ok=True, cost_usd=res.cost_usd, usage=res.usage)
    c.rollback()                                                       # the row never committed
    c.execute("UPDATE runs_open SET pid = ?", (_dead_pid(),))            # and the process that wrote the mark is gone
    c.commit()
    assert marks.settle(c) == 1 and c.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 1
    c.close()


def test_the_reader_marks_its_run_and_its_row_removes_it(path, cfg, tmp_path):
    seen = []

    def popen(cmd, **kw):
        seen.append(_marks(path))
        raise FileNotFoundError("no claude here")
    res, _ = reader.run(cfg, "q", run_dir=tmp_path / "r", model="sonnet", budget_usd=0.15, fetch=False, timeout_s=60,
                        check=lambda *a, **k: True, popen_=popen)
    assert len(seen) == 1 and len(seen[0]) == 1 and seen[0][0][1] == "lookup" and seen[0][0][2] == 0.15
    assert not res.ok and _marks(path) == []                            # no process started: no mark left


def test_an_older_database_gains_the_table_and_read_only_commands_name_it(tmp_path):
    from factotum.__main__ import _not_migrated
    p = tmp_path / "old.db"
    c = connect(p)
    init_db(c)
    c.execute("DROP TABLE runs_open")
    c.commit()
    assert _not_migrated(c) == "it has no runs_open"
    init_db(c)
    assert _not_migrated(c) is None and marks.settle(c) == 0
    c.close()
    c = sqlite3.connect(str(tmp_path / "bare.db"))
    c.execute("CREATE TABLE runs (id INTEGER PRIMARY KEY, kind TEXT)")
    assert marks.settle(c) == 0                                          # no table: nothing to settle, nothing made
    c.close()


def test_the_restart_words_say_no_forbidden_word():
    text = " ".join(marks.WORDS.values()).lower()
    assert not any(w in text for w in ("blocked", "dependency", "worked", "logged", "spent"))


# --- the voice's kept-open process: one mark per turn, removed with the turn's record ------------------------------------

from test_aloud_assistant import _breaks_once, a, db, done, world_of  # noqa: E402,F401  (fixtures by name)
from test_aloud_turns import _reviews_day  # noqa: E402,F401  (the autouse fixture by name)


def _wait_for_mark(p, timeout_s=5):
    import time
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        got = _marks(p)
        if got:
            return got
        time.sleep(0.02)
    return []


def test_a_voice_turn_is_marked_while_it_runs_and_its_record_removes_the_mark(a, world_of):
    marks.mark_into(a.db)
    w = world_of([[{"delta": "One. "}, {"sleep": 0.6}, {"result": {"total": 0.02}}]])
    r, seq, _ = w.say("first one please", wait=False)
    seen = _wait_for_mark(a.db)
    assert len(seen) == 1 and seen[0][1] == "aloud-turn" and seen[0][4] == str(a.sid) and seen[0][5] == os.getpid()
    done(r)
    assert _marks(a.db) == [] and len(w.runs()) == 1


def test_a_voice_turn_whose_record_failed_drops_its_mark(a, world_of, monkeypatch):
    marks.mark_into(a.db)
    w = world_of([[{"delta": "One."}, {"result": {"total": 0.02}}]])
    _breaks_once(monkeypatch, A.Assistant, "_record")
    r, _, _ = w.say("what is this")
    assert r.done and _marks(a.db) == []


def test_serve_settles_the_dead_marks_then_marks_its_own_runs(monkeypatch, tmp_path, capsys):
    """The service's start (`serve`): the marks of processes gone become rows before the app is built, then every run of this
    process is marked in its database. The app and the server are stand-ins: nothing listens."""
    import uvicorn

    from factotum import __main__ as M, api
    from conftest import FIXTURE
    p = tmp_path / "serve.db"
    c = connect(p)
    init_db(c)
    _plant(c, kind="ripple", budget=0.3)
    me = os.getpid()
    _plant(c, kind="filing", pid=me, boot=marks.boot_id(), start=marks.proc_start(me))
    c.close()
    monkeypatch.setenv("FACTOTUM_DB", str(p))
    monkeypatch.setenv("FACTOTUM_CONFIG", str(FIXTURE))
    seen = {}
    monkeypatch.setattr(api, "create_app", lambda cfg: (seen.setdefault("marks", marks._PATH), SimpleNamespace(state=SimpleNamespace()))[1])
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: seen.setdefault("ran", True))
    M.main(["serve", "--no-scheduler", "--no-claude", "--port", "8799"])
    assert seen["ran"] and seen["marks"] == marks._PATH == str(p)          # marking before the app (and the scheduler) is built
    c = connect(p)
    assert [r[0] for r in c.execute("SELECT kind FROM runs")] == ["ripple"] and len(_marks(p)) == 1     # this process's own is left
    c.close()
    assert "1 Claude run ended by the last restart recorded as failed" in capsys.readouterr().err
