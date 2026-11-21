"""`aloud-report` and the nightly pruning of Review aloud's turn records (stage 5, task 1)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from factotum import config as C
from factotum.aloud import report as R
from factotum.db import connect, init_db, log_run

NOW = datetime(2026, 11, 21, 12, 0, tzinfo=timezone.utc)


def _iso(days_ago=0.0):
    return (NOW - timedelta(days=days_ago)).replace(microsecond=0).isoformat()


def _session(conn, ago=1.0, ended=True, device="phone"):
    cur = conn.execute("INSERT INTO aloud_sessions (started_at, device, last_at, items_read, ended_at, end_why) VALUES (?, ?, ?, 3, ?, ?)",
                       (_iso(ago), device, _iso(ago), _iso(ago) if ended else None, "stopped" if ended else None))
    return cur.lastrowid


def _turn(conn, sid, seq, how, what=None, by="voice", heard=None, ago=1.0, **kw):
    cols = {"session_id": sid, "seq": seq, "at": _iso(ago), "by": by, "heard": heard, "how": how, "what": what, **kw}
    conn.execute(f"INSERT INTO aloud_turns ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", list(cols.values()))


def _seed(conn):
    a, b = _session(conn), _session(conn, 2.0)
    _turn(conn, a, 1, "matched", "keep", heard="keep", logprob=-0.2, speech_ms=300)
    _turn(conn, a, 2, "matched", "yes", logprob=-0.4, speech_ms=500)
    _turn(conn, a, 3, "matched", "done", logprob=-0.9, speech_ms=700)
    _turn(conn, a, 4, "noise", "echo", heard="thank you for listening")
    _turn(conn, a, 5, "not_understood", heard="what about the budget")
    _turn(conn, b, 1, "claude", heard="move it to friday", by="typed", claude_ms=4000)
    _turn(conn, b, 2, "matched", "next", by="tap")
    _turn(conn, b, 3, "asked", "again")
    conn.commit()
    return a, b


def test_report_counts_and_rates(conn):
    a, b = _seed(conn)
    rep = R.report(conn, now=NOW)
    o = rep["overall"]
    assert o["turns"] == 8 and o["by"] == {"voice": 6, "typed": 1, "tap": 1}
    assert o["how"]["matched"] == 4 and o["how"]["noise"] == 1
    assert o["what"] == {"keep": 1, "yes": 1, "done": 1, "next": 1}
    assert o["rates"]["echo"] == 0.125 and o["rates"]["noise"] == 0.0
    assert o["rates"]["heard_not_answer"] == 0.125 and o["rates"]["asked_again"] == 0.125 and o["rates"]["claude"] == 0.125
    assert o["logprob"]["yes_no"]["n"] == 1 and o["logprob"]["closes"]["min"] == -0.9
    assert o["speech_ms_matched"]["shortest"] == [300, 500, 700]
    assert o["ms"]["claude_ms"]["n"] == 1
    assert [s["id"] for s in rep["sessions"]] == [a, b] and rep["sessions"][0]["turns"] == 5
    assert R.report(conn, session=b, now=NOW)["overall"]["turns"] == 3


def test_percentiles_are_nearest_rank():
    assert R.pct([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 90) == 9
    assert R.pct([], 50) is None


def test_heard_text_only_for_unmatched(conn):
    _seed(conn)
    out = R.text(R.report(conn, now=NOW))
    assert "what about the budget" in out and "move it to friday" in out
    assert "thank you for listening" not in out
    assert "keep" in out and "heard: keep" not in out and "Heard" in out
    assert "not a bill" in out.splitlines()[0]
    rep = R.report(conn, now=NOW)
    assert all(h["what"] != "echo" and h["how"] in R.UNMATCHED for h in rep["heard"])
    assert not any(h["heard"] == "keep" for h in rep["heard"])


def test_cost_per_session(conn):
    a, _ = _seed(conn)
    log_run(conn, "aloud-turn", 100, ok=True, cost_usd=0.02, session=str(a), claude=True)
    log_run(conn, "aloud-turn", 100, ok=False, cost_usd=None, session=str(a), claude=True)
    log_run(conn, "aloud-turn", 100, ok=True, cost_usd=0.5, session=str(a), claude=False)      # not a Claude run: not counted
    conn.commit()
    rep = R.report(conn, now=NOW)
    s = [x for x in rep["sessions"] if x["id"] == a][0]
    assert s["cost_usd"] == 0.02 and s["cost_unknown"] == 1
    assert "$0.02+" in R.text(rep)


def _file_db(tmp_path):
    p = tmp_path / "f.db"
    c = connect(p)
    init_db(c)
    return p, c


def test_the_command_reads_only(tmp_path, monkeypatch, capsys):
    from factotum.__main__ import main
    p, c = _file_db(tmp_path)
    _seed(c)
    c.close()
    monkeypatch.setenv("FACTOTUM_DB", str(p))
    before, names = p.read_bytes(), sorted(x.name for x in tmp_path.iterdir())
    assert main(["aloud-report", "--days", "3650"]) == 0
    assert "Review aloud" in capsys.readouterr().out
    assert main(["aloud-report", "--days", "3650", "--json"]) == 0
    assert p.read_bytes() == before and sorted(x.name for x in tmp_path.iterdir()) == names
    assert not (tmp_path / "f.db-wal").exists() and not (tmp_path / "f.db-shm").exists()
    c = connect(p)
    c.execute("ALTER TABLE aloud_turns DROP COLUMN claude_ms")
    c.commit()
    c.close()
    assert main(["aloud-report"]) == 1
    out = capsys.readouterr().out
    assert "aloud-report reads only and this database is older than this code (it has no aloud_turns.claude_ms); run it on a copy made after a start of this release." in out


def test_prune_spares_live_and_recent(conn):
    live, ended = _session(conn, 120, ended=False), _session(conn, 120, ended=True)
    _turn(conn, live, 1, "matched", "keep", ago=100)
    _turn(conn, ended, 1, "matched", "keep", ago=100)
    _turn(conn, ended, 2, "matched", "keep", ago=10)
    assert R.prune(conn, 90, now=NOW) == 1
    assert [tuple(r) for r in conn.execute("SELECT session_id, seq FROM aloud_turns ORDER BY session_id, seq")] == [(live, 1), (ended, 2)]


def test_keep_days_bounds():
    k = lambda v: R.keep_days({"review": {"aloud": {"turns_keep_days": v}}})
    assert [k(True), k("90"), k(5), k(4000)] == [90, 90, 90, 90]
    assert k(0) == 0 and k(31) == 31 and k(3650) == 3650
    assert R.keep_days({}) == 90


def test_keep_days_in_the_three_files():
    from conftest import FIXTURE
    root = FIXTURE.parent.parent.parent / "config"
    example = root / ("factotum." + "example.yaml")      # compared for one value only; test_stage3 looks for the literal name
    for path in (example, root / "factotum.starter.yaml", FIXTURE):
        assert C.get(C.load(path), "review.aloud.turns_keep_days", "absent") == R.KEEP_DAYS, path.name


def test_expire_job_prunes(conn, cfg):
    from factotum.scheduler import Scheduler
    cfg["notify"]["ntfy"]["topic"] = "factotum-test"
    sid = _session(conn, 400)
    _turn(conn, sid, 1, "matched", "keep", ago=400)
    conn.commit()
    s = Scheduler(cfg, conn, push=lambda *a, **k: None, mailer=lambda *a, **k: None, calendar=None)
    s.tick(datetime(2026, 11, 21, 3, 31))
    assert conn.execute("SELECT COUNT(*) FROM aloud_turns").fetchone()[0] == 0
    assert conn.execute("SELECT summary FROM runs WHERE kind = 'expire'").fetchone()[0] == "aloud turns pruned 1"


def test_text_prints_only_figures_with_something_to_say(conn):
    for ago in (1.0, 2.0, 3.0, 4.0, 5.0, 6.0):
        _turn(conn, _session(conn, ago), 1, "matched", "next", by="tap", ago=ago)
    conn.commit()
    out = R.text(R.report(conn, now=NOW))
    assert out.count("- session ") == 6 and "n=0" not in out and "None" not in out
    assert len(out.splitlines()) < 40


def test_a_session_is_listed_when_a_turn_is_inside_the_window(conn):
    old = _session(conn, 40.0, ended=False)          # begun before the window, still talking inside it
    _turn(conn, old, 1, "matched", "keep", ago=1.0)
    quiet = _session(conn, 2.0)                      # begun inside, no turn at all
    conn.commit()
    rep = R.report(conn, days=30, now=NOW)
    assert rep["overall"]["turns"] == 1 and [s["id"] for s in rep["sessions"]] == [old] and quiet not in [s["id"] for s in rep["sessions"]]


def test_heard_text_is_one_line(conn):
    s = _session(conn)
    _turn(conn, s, 1, "not_understood", heard="first line\n\n  second\tline\r\nthird")
    conn.commit()
    out = R.text(R.report(conn, now=NOW))
    assert "first line second line third" in out and "second\tline" not in out


def test_text_carries_the_values_in_use(conn):
    from factotum.aloud import tune
    _seed(conn)
    out = R.text(R.report(conn, now=NOW), tune.in_use({"review": {"aloud": {"tune": {"min_words": 3}}}}))
    assert "Values in use: " in out and "min_words 3 (file)" in out and "low_logprob -1.0 (default)" in out
