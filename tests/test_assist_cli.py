"""The assistant, stage 2A, Task 10: `python -m factotum assistant WORDS …` drives a whole voice session in Assist mode from
a terminal (design §5.7, the owner's D7, decision 40): each WORDS a typed turn through `session.open_turn` and `core.turn`,
the words said printed one a line. It never migrates, never makes a database, refuses beside a live session without
`--db`, is free unless `--sentences` (no Assistant is made, so no `claude` can start), checks its ceiling BEFORE every model
turn, and stops its session `closed` on every exit. Subprocess runs have `PATH=/usr/bin:/bin` as their whole PATH."""
import json
import os
import sqlite3
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

import pytest

from aloud_fakes import FakeClaude
from conftest import FIXTURE
from stage4_helpers import mk

from factotum import __main__ as M, definitions, review_mcp as RM, review_queue
from factotum.aloud import core, session as S
from factotum.db import begin_write, connect, init_db

ROOT = Path(__file__).resolve().parent.parent
D = date(2026, 11, 19)


def _db(tmp_path, name="cli.db"):
    p = tmp_path / name
    c = connect(p)
    init_db(c)
    mk(c, 1, name="Renew the parking permit", hard=1, due="2026-11-17")
    mk(c, 2, name="Send the lab report", hard=1, due="2026-11-18")
    mk(c, 3, name="Book the seminar room", hard=1, due="2026-11-16")
    mk(c, 6, name="Water the plants")
    c.commit()
    c.close()
    return p


def _run(tmp_path, *args, path_extra=None):
    env = {"PATH": (f"{path_extra}:" if path_extra else "") + "/usr/bin:/bin", "HOME": str(tmp_path), "FACTOTUM_CONFIG": str(FIXTURE),
           "FACTOTUM_DB": str(tmp_path / "configured.db")}
    return subprocess.run([sys.executable, "-m", "factotum", "assistant", *args], cwd=str(ROOT), env=env, capture_output=True,
                          text=True, timeout=120)


def _rows(p, sql, args=()):
    c = connect(p)
    try:
        return [tuple(r) for r in c.execute(sql, args)]
    finally:
        c.close()


def test_the_command_drives_a_session_without_the_page(tmp_path):
    p = _db(tmp_path)
    settings0 = _rows(p, "SELECT key, value_json FROM settings ORDER BY key")
    r = _run(tmp_path, "--db", str(p), "what's overdue", "the second one")
    assert r.returncode == 0, r.stderr
    lines = r.stdout.strip().splitlines()
    assert len(lines) >= 2 and lines[0].startswith("Three overdue")
    assert "Send the lab report" in lines[-1] or "Renew the parking permit" in lines[-1] or "Book the seminar room" in lines[-1]
    (sid, mode, device, why, open_) = _rows(p, "SELECT id, mode, device, end_why, walks_open FROM aloud_sessions")[0]
    assert (mode, device, why, open_) == ("assist", "terminal", "closed", 0)
    assert _rows(p, "SELECT COUNT(*) FROM walks WHERE session_id = ? AND ended_at IS NULL", (sid,)) == [(0,)]
    assert [x[0] for x in _rows(p, "SELECT how FROM aloud_turns ORDER BY seq")] == ["matched", "matched"]
    assert _rows(p, "SELECT key, value_json FROM settings ORDER BY key") == settings0           # nothing written to Settings
    assert _rows(p, "SELECT COUNT(*) FROM runs") == [(0,)]                                        # no run, no chat turn
    assert _rows(p, "SELECT COUNT(*) FROM chat_messages m JOIN chat_threads t ON t.id = m.thread_id WHERE t.origin IS NOT 'assistant'") == [(0,)]
    j = _run(tmp_path, "--db", str(p), "--json", "what's overdue")
    one = json.loads(j.stdout.strip().splitlines()[0])
    assert one["turn"]["how"] == "matched" and one["said"][0].startswith("Three overdue") and "token" not in json.dumps(one)


def test_the_command_refuses_beside_a_live_session_without_db(tmp_path):
    p = _db(tmp_path, "configured.db")
    c = connect(p)
    begin_write(c)
    S.start(c, "iPhone")
    c.commit()
    c.close()
    r = _run(tmp_path, "what's overdue")
    assert r.returncode == 2 and len(r.stderr.strip().splitlines()) == 1 and "live" in r.stderr and r.stdout == ""
    assert _rows(p, "SELECT COUNT(*), MIN(device) FROM aloud_sessions") == [(1, "iPhone")]
    copy = tmp_path / "copy.db"
    src, dst = sqlite3.connect(p), sqlite3.connect(copy)
    src.backup(dst)
    src.close()
    dst.close()
    ok = _run(tmp_path, "--db", str(copy), "what's overdue")              # another file (a copy) is driven whatever is live
    assert ok.returncode == 0, ok.stderr


def test_the_command_never_migrates(tmp_path):
    p = _db(tmp_path)
    c = connect(p)
    c.execute("ALTER TABLE aloud_sessions DROP COLUMN page_token_hash")
    c.commit()
    before = _rows(p, "SELECT sql FROM sqlite_master ORDER BY name")
    r = _run(tmp_path, "--db", str(p), "what's overdue")
    assert r.returncode == 2 and "older than this code" in r.stderr and len(r.stderr.strip().splitlines()) == 1
    assert _rows(p, "SELECT sql FROM sqlite_master ORDER BY name") == before and _rows(p, "SELECT COUNT(*) FROM aloud_sessions") == [(0,)]
    gone = _run(tmp_path, "--db", str(tmp_path / "missing.db"), "hi")
    assert gone.returncode == 2 and not (tmp_path / "missing.db").exists()
    fresh = _db(tmp_path, "fresh.db")
    big = _run(tmp_path, "--db", str(fresh), "--ceiling", "1.5", "hi")
    assert big.returncode == 2 and "ceiling" in big.stderr and _rows(fresh, "SELECT COUNT(*) FROM aloud_sessions") == [(0,)]


def test_the_bare_command_starts_no_process(tmp_path):
    p = _db(tmp_path)
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    marker = tmp_path / "claude-started"
    fake = bin_ / "claude"
    fake.write_text(f"#!/bin/sh\ntouch {marker}\nexit 1\n")
    fake.chmod(0o755)
    r = _run(tmp_path, "--db", str(p), "tell me something about the weather tomorrow please", "and what about the day after",
             path_extra=str(bin_))
    assert r.returncode == 0, r.stderr
    assert not marker.exists() and _rows(p, "SELECT COUNT(*) FROM runs") == [(0,)]
    assert [x[0] for x in _rows(p, "SELECT how FROM aloud_turns ORDER BY seq")] == ["not_understood", "not_understood"]


def test_the_command_refuses_when_the_assistant_is_off(tmp_path):
    p = _db(tmp_path)
    c = connect(p)
    c.execute("INSERT INTO settings (key, value_json) VALUES ('assistant.enabled', 'false')")
    c.commit()
    c.close()
    r = _run(tmp_path, "--db", str(p), "what's overdue")
    assert r.returncode == 2 and "off" in r.stderr and _rows(p, "SELECT COUNT(*) FROM aloud_sessions") == [(0,)]


# --- in-process: the model through a stand-in, the ceiling, every exit ----------------------------------------------------

@pytest.fixture
def inproc(tmp_path, monkeypatch):
    monkeypatch.setenv("FACTOTUM_CONFIG", str(FIXTURE))
    monkeypatch.setattr(review_queue, "today", lambda cfg: D)
    monkeypatch.setattr(definitions, "today", lambda cfg: D)
    monkeypatch.setattr(RM, "_local_now", lambda cfg: datetime(2026, 11, 19, 8, 30))
    return _db(tmp_path)


def _spent(p, sid, usd):
    c = connect(p)
    c.execute("INSERT INTO runs (kind, started_at, duration_ms, ok, cost_usd, claude, session, input_tokens, output_tokens) "
              "VALUES ('aloud-turn', '2026-11-19T08:00:00+00:00', 900, 1, ?, 1, ?, 100, 10)", (usd, str(sid)))
    c.commit()
    c.close()


def test_the_ceiling_is_checked_before_every_model_turn(inproc, monkeypatch, capsys):
    p = inproc
    _spent(p, 1, 0.25)                                           # the session the command will start is the first one
    fake = FakeClaude([[{"delta": "It is sunny."}, {"result": {"total": 0.01}}]])
    monkeypatch.setattr(M, "_ASSISTANT_KW", {"popen_": fake, "killpg_": fake.killpg})
    rc = M.main(["assistant", "--db", str(p), "--sentences", "--ceiling", "0.30", "tell me something about the weather tomorrow"])
    out = capsys.readouterr()
    assert rc == 1 and "ceiling" in out.err and fake.lines == [] and fake.procs == []
    assert _rows(p, "SELECT how, what FROM aloud_turns WHERE session_id = 1") == [("not_understood", "why")]   # refused before any hand-off
    assert _rows(p, "SELECT end_why FROM aloud_sessions WHERE id = 1") == [("closed",)]
    rc = M.main(["assistant", "--db", str(p), "--sentences", "--ceiling", "0.30", "tell me something about the weather tomorrow"])
    out = capsys.readouterr()
    assert rc == 0 and "It is sunny." in out.out.splitlines(), out
    assert len(fake.lines) == 1 and any("--max-budget-usd" in c for c in fake.cmds[0])
    budget = float(fake.cmds[0][fake.cmds[0].index("--max-budget-usd") + 1])
    assert 0 < budget <= 0.30
    assert _rows(p, "SELECT end_why FROM aloud_sessions WHERE id = 2") == [("closed",)]


def test_the_ceiling_is_checked_again_after_a_turn_spent(inproc, monkeypatch, capsys):
    p = inproc
    fake = FakeClaude([[{"delta": "First answer."}, {"result": {"total": 0.26}}], [{"delta": "Second answer."}, {"result": {}}]])
    monkeypatch.setattr(M, "_ASSISTANT_KW", {"popen_": fake, "killpg_": fake.killpg})
    rc = M.main(["assistant", "--db", str(p), "--sentences", "--ceiling", "0.30", "tell me something about the weather tomorrow",
                 "and tell me what to wear for it"])
    out = capsys.readouterr()
    assert rc == 1 and "First answer." in out.out and "Second answer." not in out.out and len(fake.lines) == 1


def test_every_exit_stops_the_session(inproc, monkeypatch, capsys):
    p = inproc

    def boom(*a, **k):
        raise RuntimeError("inside a turn")
    monkeypatch.setattr(core, "turn", boom)
    with pytest.raises(RuntimeError):
        M.main(["assistant", "--db", str(p), "what's overdue"])
    assert _rows(p, "SELECT end_why, walks_open FROM aloud_sessions") == [("closed", 0)]
    monkeypatch.undo()
    monkeypatch.setenv("FACTOTUM_CONFIG", str(FIXTURE))

    def interrupt(*a, **k):
        raise KeyboardInterrupt
    monkeypatch.setattr(core, "turn", interrupt)
    assert M.main(["assistant", "--db", str(p), "what's overdue"]) == 130
    assert _rows(p, "SELECT end_why FROM aloud_sessions ORDER BY id") == [("closed",), ("closed",)]


def test_a_task_named_is_brought_into_focus_and_its_line_said(inproc, capsys):
    p = inproc
    assert M.main(["assistant", "--db", str(p), "--task", "6", "what is this one"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("Water the plants")
    assert _rows(p, "SELECT focus_how FROM aloud_sessions") == [("opened",)]
    assert M.main(["assistant", "--db", str(p), "--task", "999", "hi"]) == 1
    assert _rows(p, "SELECT COUNT(*) FROM aloud_sessions WHERE ended_at IS NULL") == [(0,)]


def test_a_spoken_apply_by_terminal_names_the_question_it_answers(inproc, capsys):
    """The terminal shows the last turn's question, so a "yes" names it (`showing`), as the page's bar does: the Apply is
    Assist mode's (cause kind assistant, applied by said) and its undo is History's."""
    p = inproc
    rc = M.main(["assistant", "--db", str(p), "what's overdue", "the second one", "mark it done", "apply", "yes"])
    out = capsys.readouterr().out
    assert rc == 0 and "Applied." in out, out
    (src, cause), = _rows(p, "SELECT source, cause_json FROM batches")
    cause = json.loads(cause)
    assert src == "review" and cause["kind"] == "assistant" and cause["applied_by"] == "said"


def test_the_bare_command_makes_no_assistant(inproc, monkeypatch, capsys):
    made = []
    monkeypatch.setattr(M, "_capped_assistant", lambda *a, **k: made.append(a))
    assert M.main(["assistant", "--db", str(inproc), "tell me something about the weather tomorrow please"]) == 0
    assert made == []


# --- fix round 1: every exit, the configured file by another name, the ceiling's backstop ----------------------------------

def _wait_for(fn, limit=30.0):
    import time
    end = time.monotonic() + limit
    while time.monotonic() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.05)
    return None


@pytest.mark.parametrize("sig", ["SIGTERM", "SIGHUP"])
def test_a_signal_mid_run_stops_the_session_and_leaves_nothing(tmp_path, sig):
    """Brief rule 7: SIGTERM and SIGHUP end the command through its `finally`: the session `closed`, its walks ended, no
    process of it left (checked by PID from `ps`, never a pattern kill)."""
    import signal
    p = _db(tmp_path)
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "FACTOTUM_CONFIG": str(FIXTURE), "FACTOTUM_DB": str(tmp_path / "configured.db")}
    words = ["what's overdue", "the second one", "more", "the first one"] * 300
    proc = subprocess.Popen([sys.executable, "-m", "factotum", "assistant", "--db", str(p), *words], cwd=str(ROOT), env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        assert _wait_for(lambda: _rows(p, "SELECT COUNT(*) FROM aloud_turns")[0][0] >= 3), "the run never got going"
        proc.send_signal(getattr(signal, sig))
        err = proc.communicate(timeout=60)[1]
    finally:
        if proc.poll() is None:
            proc.kill()
    assert proc.returncode == 128 + getattr(signal, sig), (proc.returncode, err[-400:])
    assert _rows(p, "SELECT end_why, walks_open, ended_at IS NOT NULL FROM aloud_sessions") == [("closed", 0, 1)]
    assert _rows(p, "SELECT COUNT(*) FROM walks WHERE ended_at IS NULL") == [(0,)]
    ps = subprocess.run(["ps", "-eo", "pid,ppid,args"], capture_output=True, text=True).stdout.splitlines()
    assert not [l for l in ps if str(p) in l], "a process of the command is still running"


def test_a_signal_while_the_model_answers_kills_its_process_group(inproc, monkeypatch, capsys, sentinels):
    """In-process with the stand-in: SIGTERM while a model turn hangs: the stand-in's process is killed, the session closed."""
    import os
    import signal
    import threading
    p = inproc
    fake = FakeClaude([[{"delta": "Thinking"}, {"hang": True}]])
    monkeypatch.setattr(M, "_ASSISTANT_KW", {"popen_": fake, "killpg_": fake.killpg})

    def later():
        if _wait_for(lambda: fake.lines, 30):
            os.kill(os.getpid(), signal.SIGTERM)
    threading.Thread(target=later, daemon=True).start()
    rc = M.main(["assistant", "--db", str(p), "--sentences", "tell me something about the weather tomorrow"])
    assert rc == 128 + signal.SIGTERM and signal.getsignal(signal.SIGTERM) is sentinels and signal.getsignal(signal.SIGHUP) is sentinels
    assert fake.procs and all(x.returncode is not None for x in fake.procs)
    assert _rows(p, "SELECT end_why, walks_open FROM aloud_sessions") == [("closed", 0)]


def test_db_naming_the_configured_file_is_refused_beside_a_live_session(tmp_path):
    import os
    p = _db(tmp_path, "configured.db")
    c = connect(p)
    begin_write(c)
    S.start(c, "iPhone")
    c.commit()
    c.close()
    link = tmp_path / "also.db"
    link.symlink_to(p)
    for name in (str(link), os.path.relpath(p, ROOT)):
        r = _run(tmp_path, "--db", name, "what's overdue")
        assert r.returncode == 2 and "live" in r.stderr, (name, r.stderr)
    assert _rows(p, "SELECT COUNT(*), MIN(device), MAX(ended_at IS NULL) FROM aloud_sessions") == [(1, "iPhone", 1)]


def test_the_ceilings_backstop_in_begin_refuses_before_anything_starts(inproc, monkeypatch):
    """Both checks are kept: `why_not` refuses first in every hand-off the fast path makes; `begin` is the backstop for a
    hand-off that does not ask `why_not` (Claude's own yes / no), tested here directly."""
    p = inproc
    c = connect(p)
    begin_write(c)
    sid = S.start(c, "terminal", mode="assist")[0]["id"]
    c.commit()
    c.close()
    _spent(p, sid, 0.25)
    fake = FakeClaude([])
    monkeypatch.setattr(M, "_ASSISTANT_KW", {"popen_": fake, "killpg_": fake.killpg})
    a = M._capped_assistant(str(p), M.C.load(FIXTURE), 0.30)
    with pytest.raises(M._CeilingReached):
        a.begin(session_id=sid, seq=1, front="none", presses=0, words="x", by="typed", today=D, token=None)
    assert fake.procs == [] and a.capped == pytest.approx(0.25) and a.reply(sid, 1) is None      # no turn was begun at all
    a.end("closed", final=True)


def test_one_turns_worst_case_is_above_the_largest_measured_first_turn():
    """The whole-stage fix pass: a session's first model turn was measured at $0.0648 cold (Task 11, 2026-11-24, the stage-2
    prompt and 30 tools), above the old 0.06; the command's gate and the soak tool's add the same 0.08 for the next turn."""
    import ast
    from factotum.aloud import assistant as A
    tree = ast.parse((ROOT / "tools" / "aloud_soak.py").read_text())
    soak = [n.value.value for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) == "TURN_WORST_USD"]
    assert soak == [A.TURN_WORST_USD] and A.TURN_WORST_USD == 0.08 > 0.0648


# --- the carried faults of stage 2A's reviews (stage 2B, Task 4) -----------------------------------------------------------

def _live_on(p, device="iPhone"):
    c = connect(p)
    begin_write(c)
    S.start(c, device)
    c.commit()
    c.close()


def test_a_hard_link_to_the_live_file_is_the_live_file(tmp_path):
    """`--db` naming the configured file through ANY path is the configured file: a hard link has another name and the same
    inode (`os.path.samefile`), where path equality is blind to it. Refused beside a live session as with no `--db`; with none
    live it runs on it; a `--db` that is another file when the configured one does not exist is simply another file."""
    p = _db(tmp_path, "configured.db")
    _live_on(p)
    hard = tmp_path / "hard.db"
    os.link(p, hard)
    sub = tmp_path / "sub"
    sub.mkdir()
    for name in (str(hard), str(sub / ".." / "configured.db")):
        r = _run(tmp_path, "--db", name, "what's overdue")
        assert r.returncode == 2 and "live" in r.stderr and r.stdout == "", (name, r.stderr)
    assert _rows(p, "SELECT COUNT(*), MIN(device), MAX(ended_at IS NULL) FROM aloud_sessions") == [(1, "iPhone", 1)]
    c = connect(p)                                                       # no live session: the owner's own tool runs on it
    begin_write(c)
    S.stop(c, S.live(c)["id"], "closed")
    c.commit()
    c.close()
    ok = _run(tmp_path, "--db", str(hard), "what's overdue")
    assert ok.returncode == 0, ok.stderr
    other = _db(tmp_path, "other.db")                                    # the configured file absent: --db is another file
    (tmp_path / "configured.db").unlink()
    (tmp_path / "hard.db").unlink()
    assert _run(tmp_path, "--db", str(other), "what's overdue").returncode == 0


def _sha(p):
    import hashlib
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _older_delete_journal_file(tmp_path, name="old.db"):
    p = _db(tmp_path, name)
    c = sqlite3.connect(p)
    c.execute("PRAGMA journal_mode = DELETE")
    c.execute("ALTER TABLE aloud_sessions DROP COLUMN page_token_hash")      # a deployed file missing a stage-2A column
    c.commit()
    c.close()
    return p


def test_an_older_delete_journal_file_is_refused_untouched(tmp_path):
    p = _older_delete_journal_file(tmp_path)
    before = _sha(p)
    r = _run(tmp_path, "--db", str(p), "what's overdue")
    assert r.returncode == 2 and "older than this code" in r.stderr and len(r.stderr.strip().splitlines()) == 1 and r.stdout == ""
    assert _sha(p) == before                                             # the bytes are as they were
    c = sqlite3.connect(p)
    assert c.execute("PRAGMA journal_mode").fetchone()[0] == "delete"    # not switched to WAL
    c.close()
    assert not Path(f"{p}-wal").exists() and not Path(f"{p}-shm").exists() and _sha(p) == before


def test_a_file_that_is_no_database_is_refused_in_one_line(tmp_path):
    junk = tmp_path / "junk.db"
    junk.write_text("this is not a database, not even close " * 40)
    before = _sha(junk)
    r = _run(tmp_path, "--db", str(junk), "hi")
    assert r.returncode == 2 and len(r.stderr.strip().splitlines()) == 1 and "Traceback" not in r.stderr and "cannot be read" in r.stderr
    assert _sha(junk) == before and not Path(f"{junk}-wal").exists()
    d = tmp_path / "adir.db"
    d.mkdir()
    r = _run(tmp_path, "--db", str(d), "hi")
    assert r.returncode == 2 and len(r.stderr.strip().splitlines()) == 1 and "Traceback" not in r.stderr
    if os.geteuid() != 0:
        locked = _db(tmp_path, "locked.db")
        locked.chmod(0)
        try:
            r = _run(tmp_path, "--db", str(locked), "hi")
        finally:
            locked.chmod(0o600)
        assert r.returncode == 2 and len(r.stderr.strip().splitlines()) == 1 and "Traceback" not in r.stderr


def test_a_current_file_still_opens_and_is_then_in_wal_mode(tmp_path):
    p = _db(tmp_path)
    c = sqlite3.connect(p)
    c.execute("PRAGMA journal_mode = DELETE")
    c.close()
    r = _run(tmp_path, "--db", str(p), "what's overdue")
    assert r.returncode == 0, r.stderr
    c = sqlite3.connect(p)
    assert c.execute("PRAGMA journal_mode").fetchone()[0] == "wal"      # unchanged behaviour: connect() sets it
    c.close()


@pytest.fixture
def sentinels():
    """Known handlers for the two signals at a test's start, so what the command leaves is read against them and not against
    whatever an earlier test's `main` left behind (F1)."""
    import signal

    def sentinel(signum, frame):
        raise AssertionError("sentinel handler called")
    old = {g: signal.signal(g, sentinel) for g in (signal.SIGTERM, signal.SIGHUP)}
    try:
        yield sentinel
    finally:
        for g, h in old.items():
            signal.signal(g, h)


def test_the_handlers_are_restored_after_every_main(inproc, monkeypatch, sentinels):
    """F1: after `M.main` (a normal exit, a refusal, a signal, a raise) SIGTERM and SIGHUP are what the test set, never the
    command's handler."""
    import signal
    p = inproc
    assert M.main(["assistant", "--db", str(p), "what's overdue"]) == 0
    assert signal.getsignal(signal.SIGTERM) is sentinels and signal.getsignal(signal.SIGHUP) is sentinels
    assert signal.getsignal(signal.SIGTERM) is not M._on_terminate
    assert M.main(["assistant", "--db", str(p), "--ceiling", "2", "hi"]) == 2
    assert signal.getsignal(signal.SIGTERM) is sentinels and signal.getsignal(signal.SIGHUP) is sentinels
    monkeypatch.setattr(core, "turn", lambda *a, **k: (_ for _ in ()).throw(M._Terminated(signal.SIGHUP)))
    assert M.main(["assistant", "--db", str(p), "what's overdue"]) == 128 + signal.SIGHUP
    assert signal.getsignal(signal.SIGTERM) is sentinels and signal.getsignal(signal.SIGHUP) is sentinels

    def boom(*a, **k):
        raise RuntimeError("inside a turn")
    monkeypatch.setattr(core, "turn", boom)
    with pytest.raises(RuntimeError):
        M.main(["assistant", "--db", str(p), "what's overdue"])
    assert signal.getsignal(signal.SIGTERM) is sentinels and signal.getsignal(signal.SIGHUP) is sentinels


def _terminated_in_a_turn(monkeypatch):
    import signal
    monkeypatch.setattr(core, "turn", lambda *a, **k: (_ for _ in ()).throw(M._Terminated(signal.SIGTERM)))


def test_closed_is_printed_only_after_the_stop(inproc, monkeypatch, capsys, sentinels):
    import signal
    p = inproc
    _terminated_in_a_turn(monkeypatch)
    seen = []
    real = S.stop

    def stop(conn, sid, why):
        seen.append((signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGHUP), capsys.readouterr().err))
        return real(conn, sid, why)
    monkeypatch.setattr(S, "stop", stop)
    rc = M.main(["assistant", "--db", str(p), "what's overdue"])
    err = capsys.readouterr().err.strip().splitlines()
    assert rc == 128 + signal.SIGTERM and err[-1].endswith("the session was closed") and "stopped by signal 15" in err[-1], err
    assert seen and "closed" not in seen[0][2]                           # nothing said before the stop was tried
    assert all(h is not sentinels and h is not signal.SIG_DFL and h is not M._on_terminate for h in seen[0][:2])   # a second signal waits
    assert _rows(p, "SELECT end_why FROM aloud_sessions") == [("closed",)]


@pytest.mark.parametrize("signalled", [False, True])
def test_a_stop_that_fails_is_said_alone_and_exits_non_zero(inproc, monkeypatch, capsys, sentinels, signalled):
    p = inproc
    if signalled:
        _terminated_in_a_turn(monkeypatch)

    def locked(conn, sid, why):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(S, "stop", locked)
    rc = M.main(["assistant", "--db", str(p), "what's overdue"])
    out = capsys.readouterr()
    assert rc != 0 and (rc == 143 if signalled else rc == 1), rc
    assert out.err.strip().splitlines() == ["assistant: the session could not be stopped: OperationalError"], out.err
    assert "closed" not in out.err


def test_a_signal_mid_turn_still_writes_its_runs_row(inproc, monkeypatch, capsys, sentinels):
    """A model turn cut by SIGTERM: the command waits for the turn's thread to write its row (the API's kills write one), kind
    aloud-turn, Claude, cost NULL (the budget counts the floor), then the session stops `closed`."""
    import os
    import signal
    import threading
    p = inproc
    fake = FakeClaude([[{"delta": "Thinking"}, {"hang": True}]])
    monkeypatch.setattr(M, "_ASSISTANT_KW", {"popen_": fake, "killpg_": fake.killpg})

    def later():
        if _wait_for(lambda: fake.lines, 30):
            os.kill(os.getpid(), signal.SIGTERM)
    threading.Thread(target=later, daemon=True).start()
    rc = M.main(["assistant", "--db", str(p), "--sentences", "tell me something about the weather tomorrow"])
    assert rc == 128 + signal.SIGTERM
    assert _rows(p, "SELECT kind, claude, cost_usd, ok, error, session FROM runs") == [("aloud-turn", 1, None, 0, "killed: ended", "1")]
    assert _rows(p, "SELECT end_why, walks_open FROM aloud_sessions") == [("closed", 0)]
    assert fake.procs and all(x.returncode is not None for x in fake.procs)


def test_a_signal_inside_a_write_rolls_it_back(inproc, monkeypatch, capsys, sentinels):
    """F5: `_Terminated` raised from inside `session.open_turn` after its BEGIN: the write is rolled back (no `hearing` turn
    left) and the session stops `closed`; without the rollback the stop's own BEGIN fails inside the open transaction."""
    import signal
    p = inproc
    real = S.open_turn

    def cut(conn, *a, **k):
        real(conn, *a, **k)                                              # BEGIN, the row written, not committed
        raise M._Terminated(signal.SIGTERM)
    monkeypatch.setattr(S, "open_turn", cut)
    rc = M.main(["assistant", "--db", str(p), "what's overdue"])
    err = capsys.readouterr().err
    assert rc == 143 and "the session was closed" in err and "could not be stopped" not in err, err
    assert _rows(p, "SELECT COUNT(*) FROM aloud_turns") == [(0,)]
    assert _rows(p, "SELECT end_why, walks_open, ended_at IS NOT NULL FROM aloud_sessions") == [("closed", 0, 1)]
    c = connect(p)                                                       # nothing holds the write lock
    begin_write(c)
    c.commit()
    c.close()


def test_screen_gives_every_turn_the_calendars_screen(tmp_path):
    """Calendar edit and Talk (2026-11-29): `--screen FROM:TO[:DAY]` is what the Calendar tab sends with a turn, checked as the say route
    checks it, so a hand-run check can say "this day" and "on screen"; a bad one is refused in one line before any session starts."""
    p = _db(tmp_path)
    for bad in ("2026-12-06:2026-11-30", "2026-11-30", "2026-11-30:2026-12-06:2027-01-01", "x:y", "2026-11-30:2026-12-06:2026-12-03:9"):
        r = _run(tmp_path, "--db", str(p), "--screen", bad, "what's planned on screen")
        assert r.returncode == 2 and r.stderr.strip() == "assistant: --screen is FROM:TO or FROM:TO:DAY in ISO days, the day inside the span", (bad, r.stderr)
    assert _rows(p, "SELECT COUNT(*) FROM aloud_sessions") == [(0,)]
    none = _run(tmp_path, "--db", str(p), "what's planned on this day")
    assert none.returncode == 0, none.stderr
    r = _run(tmp_path, "--db", str(p), "--screen", "2030-01-07:2030-01-13", "what's planned on this day")
    assert r.returncode == 0 and r.stdout.strip().splitlines()[-1] == "No day is selected on the calendar.", (r.stdout, r.stderr)
    r = _run(tmp_path, "--db", str(p), "--screen", "2030-01-07:2030-01-13:2030-01-09", "what's planned on this day")
    assert r.returncode == 0 and r.stdout.strip().startswith("Nothing is planned"), (r.stdout, r.stderr)
    assert r.stdout.strip() != none.stdout.strip()            # without a screen the words are not a fixed phrase at all
