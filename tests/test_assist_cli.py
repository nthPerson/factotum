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


def test_a_signal_while_the_model_answers_kills_its_process_group(inproc, monkeypatch, capsys):
    """In-process with the stand-in: SIGTERM while a model turn hangs: the stand-in's process is killed, the session closed."""
    import os
    import signal
    import threading
    p = inproc
    fake = FakeClaude([[{"delta": "Thinking"}, {"hang": True}]])
    monkeypatch.setattr(M, "_ASSISTANT_KW", {"popen_": fake, "killpg_": fake.killpg})
    old = signal.getsignal(signal.SIGTERM)

    def later():
        if _wait_for(lambda: fake.lines, 30):
            os.kill(os.getpid(), signal.SIGTERM)
    threading.Thread(target=later, daemon=True).start()
    rc = M.main(["assistant", "--db", str(p), "--sentences", "tell me something about the weather tomorrow"])
    assert rc == 128 + signal.SIGTERM and signal.getsignal(signal.SIGTERM) is old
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
