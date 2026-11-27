"""Task stats 1a, Task 5: the follow-up rows (factotum/followups.py), the scheduler's line, the toast's route and the
snapshot's count of waiting follow-ups."""
import json
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from conftest import task
from factotum import batches, config as C, definitions as D, followups as F
from factotum.api import NOT_PRESS, PRESS_ROUTES, create_app
from factotum.db import connect, get_settings, init_db, set_setting, upsert_task

T0 = datetime(2026, 11, 20, 18, 0, tzinfo=timezone.utc)      # 10:00 on the 20th where the fixture's owner is (Los Angeles)
TODAY = date(2026, 11, 20)
ROOT = Path(__file__).resolve().parent.parent


def mk(conn, i, **kw):
    upsert_task(conn, task(id=i, name=f"t{i}", **kw))
    conn.commit()


def at(conn, batch_id, when):
    """Stamp a batch as applied at `when` (UTC)."""
    s = when.replace(microsecond=0).isoformat()
    conn.execute("UPDATE batches SET created_at = ?, applied_at = ? WHERE id = ?", (s, s, batch_id))
    conn.commit()


def close(conn, ids, source="ui", op="done", when=None):
    r = batches.apply(conn, [{"op": op, "task_id": i} for i in ids], source, TODAY)
    conn.commit()
    if when is not None:
        at(conn, r["batch_id"], when)
    return r["batch_id"]


def started(conn, cfg):
    """The job's first run: marks and makes nothing."""
    assert F.make_rows(conn, cfg, T0 - timedelta(hours=1)) is None
    conn.commit()


def frows(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM followups ORDER BY id")]


def kinds(conn):
    return sorted((r["task_id"], r["kind"]) for r in frows(conn))


def small_id(want: bool, start=100):
    """A task id whose fixed draw says `want` at the default share."""
    i = start
    while D.time_draw(i, D.SAMPLE_SMALL) != want:
        i += 1
    return i


def row(conn, task_id, kind, made_at, toast_at=None, why="close"):
    return conn.execute("INSERT INTO followups (kind, task_id, made_at, why, toast_at) VALUES (?,?,?,?,?)",
                        (kind, task_id, made_at.isoformat(), why, toast_at)).lastrowid


# --- making rows -----------------------------------------------------------------------------------------------------------

def test_the_first_run_marks_and_makes_nothing(conn, cfg):
    set_setting(conn, F.SEEDED_KEY, {"at": T0.isoformat(), "rows": 0})      # 1f: the catch-up made already (it has tests of its own)
    mk(conn, 1, effort="L")
    mk(conn, 2, effort="M")
    close(conn, [1])
    b = close(conn, [2])
    assert F.make_rows(conn, cfg, T0 + timedelta(hours=2)) is None
    assert frows(conn) == []
    assert get_settings(conn)[F.SINCE_KEY] == b
    assert F.make_rows(conn, cfg, T0 + timedelta(hours=3)) is None and frows(conn) == []


def test_how_long_rows(conn, cfg):
    started(conn, cfg)
    ids = []
    for n, src in enumerate(("ui", "review", "canvas", "plaud", "planner")):
        mk(conn, 10 + n, effort="L")
        mk(conn, 20 + n, effort="M")
        close(conn, [10 + n, 20 + n], src, when=T0)
        ids += [10 + n, 20 + n]
    s_yes, s_no = small_id(True), small_id(False)
    mk(conn, s_yes, effort="S")
    mk(conn, s_no, effort="S")
    mk(conn, 30, effort="L")                                       # a task with steps
    mk(conn, 31, effort="L")
    conn.execute("INSERT INTO relations (src, dst, kind, source, created_at) VALUES (31, 30, 'part_of', 'test', '2026-10-01T00:00:00+00:00')")
    mk(conn, 32, effort="L")                                       # a Canvas item that went in with nothing
    conn.execute("INSERT INTO canvas_states (task_id, state, zero_unsubmitted, seen_at) VALUES (32, 'graded', 1, '2026-11-20')")
    mk(conn, 33, effort="L")                                       # a merged duplicate
    mk(conn, 34, effort="L")
    conn.commit()
    close(conn, [s_yes, s_no, 30, 32], when=T0)
    m = batches.apply(conn, [{"op": "merge", "task_id": 33, "fields": {"into": 34}}], "ui", TODAY)
    conn.commit()
    at(conn, m["batch_id"], T0)
    assert F.make_rows(conn, cfg, T0 + timedelta(minutes=9)) is None and frows(conn) == []
    assert F.make_rows(conn, cfg, T0 + timedelta(minutes=11)) == f"{len(ids) + 1} questions made"
    assert kinds(conn) == sorted((i, "took") for i in ids + [s_yes])
    assert {r["why"] for r in frows(conn)} == {"close"}


def test_why_dropped_rows(conn, cfg):
    started(conn, cfg)
    for i, src in ((1, "ui"), (2, "plaud"), (3, "planner")):
        mk(conn, i, effort="L")
        close(conn, [i], src, op="drop", when=T0)
    mk(conn, 4, effort="S")
    close(conn, [4], op="drop", when=T0)
    mk(conn, 5, effort="L"); mk(conn, 6, effort="L"); mk(conn, 7, effort="L"); mk(conn, 8, effort="L")
    m = batches.apply(conn, [{"op": "merge", "task_id": 5, "fields": {"into": 6}}], "ui", TODAY)
    at(conn, m["batch_id"], T0)
    close(conn, [7], "automation", op="fade", when=T0)
    close(conn, [8], "automation", op="lapse", when=T0)
    mk(conn, 9, effort="L")
    close(conn, [9], when=T0)
    cfg["stats"]["time"]["ask"] = False
    F.make_rows(conn, cfg, T0 + timedelta(minutes=11))
    assert kinds(conn) == [(1, "dropped"), (2, "dropped"), (3, "dropped")]
    assert {r["why"] for r in frows(conn)} == {"drop"}


def test_a_close_undone_before_the_delay_makes_no_row(conn, cfg):
    started(conn, cfg)
    mk(conn, 1, effort="L")
    b = close(conn, [1], when=T0)
    batches.undo(conn, b)
    conn.commit()
    assert F.make_rows(conn, cfg, T0 + timedelta(minutes=11)) is None
    assert frows(conn) == [] and get_settings(conn)[F.SINCE_KEY] == b
    assert F.make_rows(conn, cfg, T0 + timedelta(minutes=30)) is None and frows(conn) == []


def test_one_row_per_task_and_kind_ever(conn, cfg):
    started(conn, cfg)
    mk(conn, 1, effort="L")
    close(conn, [1], when=T0)
    F.make_rows(conn, cfg, T0 + timedelta(minutes=11))
    first = frows(conn)
    close(conn, [1], op="reopen", when=T0 + timedelta(minutes=20))
    close(conn, [1], when=T0 + timedelta(minutes=21))
    F.make_rows(conn, cfg, T0 + timedelta(minutes=40))
    assert frows(conn) == first and len(first) == 1


def test_the_mark_never_passes_a_batch_that_is_too_young(conn, cfg):
    started(conn, cfg)
    for i in (1, 2, 3):
        mk(conn, i, effort="L")
    now = T0 + timedelta(hours=1)
    b1 = close(conn, [1], when=now - timedelta(minutes=15))
    b2 = close(conn, [2], when=now - timedelta(minutes=5))
    b3 = close(conn, [3], when=now - timedelta(minutes=12))
    assert F.make_rows(conn, cfg, now) == "1 questions made"
    assert kinds(conn) == [(1, "took")] and get_settings(conn)[F.SINCE_KEY] == b1
    F.make_rows(conn, cfg, now + timedelta(minutes=10))
    assert kinds(conn) == [(1, "took"), (2, "took"), (3, "took")] and get_settings(conn)[F.SINCE_KEY] == b3 > b2


# --- the catch-up (stage 1f) -----------------------------------------------------------------------------------------------

def done(conn, i, effort, closed, **kw):
    upsert_task(conn, task(id=i, name=f"t{i}", status="done", effort=effort, completed_at=closed, **kw))
    conn.commit()


def test_the_catch_up_is_seeded_once_large_first(conn, cfg, tmp_path):
    done(conn, 1, "L", "2026-09-01")
    done(conn, 2, "L", "2026-10-01")
    done(conn, 3, "L", None)                                      # no recorded close day: last of the large ones
    done(conn, 4, "M", (TODAY - timedelta(days=5)).isoformat())
    done(conn, 5, "M", (TODAY - timedelta(days=40)).isoformat())
    done(conn, 6, "S", (TODAY - timedelta(days=1)).isoformat())
    done(conn, 7, "L", "2026-11-01")                              # a task with steps
    mk(conn, 8)
    conn.execute("INSERT INTO relations (src, dst, kind, source, created_at) VALUES (8, 7, 'part_of', 'test', '2026-10-01T00:00:00+00:00')")
    done(conn, 9, "L", "2026-11-02", closed_by="merge")
    assert F.make_rows(conn, cfg, T0) == "4 catch-up questions made"
    conn.commit()
    assert [(r["task_id"], r["kind"], r["why"], r["batch_id"]) for r in frows(conn)] == \
        [(2, "took", "catchup", None), (1, "took", "catchup", None), (3, "took", "catchup", None), (4, "took", "catchup", None)]
    assert get_settings(conn)[F.SEEDED_KEY] == {"at": T0.isoformat(), "rows": 4}
    done(conn, 10, "L", "2026-11-03")
    assert F.make_rows(conn, cfg, T0 + timedelta(hours=1)) is None and len(frows(conn)) == 4
    other = connect(tmp_path / "off.db")
    init_db(other)
    done(other, 1, "L", "2026-09-01")
    C.set_(cfg, "stats.time.ask", False)
    assert F.make_rows(other, cfg, T0) is None
    assert frows(other) == [] and F.SEEDED_KEY not in get_settings(other)


def test_a_catch_up_row_waits_from_the_next_day_for_twenty_one_days(conn, cfg):
    done(conn, 1, "L", "2026-09-01")
    done(conn, 2, "L", (TODAY - timedelta(days=1)).isoformat())
    row(conn, 2, "took", T0 - timedelta(days=1))                  # a recent row, made the day before
    F.make_rows(conn, cfg, T0)
    conn.commit()
    keys = lambda d: [(r["task_id"], r["why"]) for r in F.waiting_all(conn, cfg, d)]
    assert keys(TODAY) == [(2, "close")]
    assert keys(TODAY + timedelta(days=1)) == [(2, "close"), (1, "catchup")]
    assert (1, "catchup") in keys(TODAY + timedelta(days=21))
    assert (1, "catchup") not in keys(TODAY + timedelta(days=22))


# --- waiting ---------------------------------------------------------------------------------------------------------------

def test_made_today_is_judged_on_the_owners_day(conn, cfg):
    cfg["owner"]["timezone"] = "Etc/GMT+8"                     # eight hours behind UTC
    mk(conn, 1, effort="L", status="done", closed_by="ui")
    row(conn, 1, "took", datetime(2026, 11, 2, 8, 5, tzinfo=timezone.utc))      # 00:05 on his 2nd
    conn.commit()
    assert F.waiting(conn, cfg, date(2026, 11, 2)) == []
    assert [r["task_id"] for r in F.waiting(conn, cfg, date(2026, 11, 3))] == [1]


def test_waiting_for_twenty_one_days(conn, cfg):
    mk(conn, 1, effort="L", status="done", closed_by="ui")
    row(conn, 1, "took", T0)
    conn.commit()
    on = lambda n: bool(F.waiting(conn, cfg, TODAY + timedelta(days=n)))
    assert (on(0), on(1), on(21), on(22)) == (False, True, True, False)


def test_a_row_whose_task_left_its_state_is_not_waiting(conn, cfg):
    started(conn, cfg)
    day = TODAY + timedelta(days=1)
    ids = lambda: sorted((r["task_id"], r["kind"]) for r in F.waiting(conn, cfg, day))
    mk(conn, 1, effort="L"); mk(conn, 2, effort="L"); mk(conn, 3, effort="L"); mk(conn, 4, effort="L")
    close(conn, [1, 3], when=T0)
    close(conn, [2], op="drop", when=T0)
    F.make_rows(conn, cfg, T0 + timedelta(minutes=11))
    assert ids() == [(1, "took"), (2, "dropped"), (3, "took")]
    close(conn, [1], op="reopen")
    m = batches.apply(conn, [{"op": "reopen", "task_id": 2}, {"op": "merge", "task_id": 2, "fields": {"into": 4}}], "ui", TODAY)
    conn.commit()
    conn.execute("INSERT INTO canvas_states (task_id, state, zero_unsubmitted, seen_at) VALUES (3, 'graded', 1, '2026-11-20')")
    conn.commit()
    assert ids() == []
    close(conn, [1])
    batches.undo(conn, m["batch_id"])
    conn.execute("UPDATE canvas_states SET zero_unsubmitted = 0 WHERE task_id = 3")
    conn.commit()
    assert ids() == [(1, "took"), (2, "dropped"), (3, "took")]


def test_an_answer_or_not_sure_ends_it_and_undo_brings_it_back(conn, cfg):
    day = TODAY + timedelta(days=1)
    mk(conn, 1, effort="L", status="done", closed_by="ui")
    mk(conn, 2, effort="L", status="done", closed_by="ui")
    mk(conn, 3, effort="L", status="dropped", closed_by="ui")
    for i, k in ((1, "took"), (2, "took"), (3, "dropped")):
        row(conn, i, k, T0)
    conn.commit()
    b = D.time_bounds(cfg)
    a1 = batches.apply(conn, [{"op": "time_answer", "task_id": 1, "fields": {"bucket": "hour", "how": "review"}}], "ui", TODAY, time_bounds=b)
    a2 = batches.apply(conn, [{"op": "time_answer", "task_id": 2, "fields": {"bucket": "unsure", "how": "review"}}], "ui", TODAY, time_bounds=b)
    a3 = batches.apply(conn, [{"op": "followup_answer", "task_id": 3, "fields": {"kind": "dropped", "answer": "no_time", "how": "review"}}], "ui", TODAY)
    conn.commit()
    assert F.waiting(conn, cfg, day) == []
    before = frows(conn)
    for a in (a1, a2, a3):
        batches.undo(conn, a["batch_id"])
    conn.commit()
    assert sorted(r["task_id"] for r in F.waiting(conn, cfg, day)) == [1, 2, 3]
    assert frows(conn) == before


def test_the_order_and_the_ten(conn, cfg):
    day = TODAY + timedelta(days=1)
    made = []
    for i in range(1, 13):
        mk(conn, i, effort="L", status="done", closed_by="ui")
        why = "catchup" if i in (1, 2) else "close"
        made.append((why == "catchup", T0 - timedelta(minutes=(i * 7) % 12), row(conn, i, "took", T0 - timedelta(minutes=(i * 7) % 12), why=why)))
    conn.commit()
    want = [rid for _, _, rid in sorted(made)]
    assert [r["id"] for r in F.waiting_all(conn, cfg, day)] == want
    assert [r["id"] for r in F.waiting(conn, cfg, day)] == want[:10]
    assert set(F.waiting(conn, cfg, day)[0]) == {"id", "kind", "task_id", "made_at", "why", "batch_id", "toast_at"}
    cfg["review"]["followups"]["per_sitting"] = 3
    assert [r["id"] for r in F.waiting(conn, cfg, day)] == want[:3]


# --- the toast -------------------------------------------------------------------------------------------------------------

def test_the_toast_offers_one_task_of_an_apply(conn, cfg):
    mk(conn, 1, effort="S", created_at="2026-09-01T00:00:00+00:00")
    mk(conn, 2, effort="M")
    mk(conn, 3, effort="L")
    b = close(conn, [1, 2, 3])
    assert F.toast_offer(conn, cfg, b, T0) == {"task_id": 3, "name": "t3"}
    assert F.toast_offer(conn, cfg, b, T0) == {"task_id": 2, "name": "t2"}
    r = frows(conn)
    assert [(x["task_id"], x["kind"], x["why"], x["batch_id"]) for x in r] == [(3, "took", "close", b), (2, "took", "close", b)]
    assert all(x["toast_at"] == x["made_at"] for x in r)
    conn.commit()
    mk(conn, 4, effort="L"); mk(conn, 5, effort="L"); mk(conn, 6, effort="L")
    rb = close(conn, [4], "review")
    ub = close(conn, [5])
    batches.undo(conn, ub); conn.commit()
    before = frows(conn)
    assert F.toast_offer(conn, cfg, rb, T0) is None
    assert F.toast_offer(conn, cfg, ub, T0) is None
    assert F.toast_offer(conn, cfg, 9999, T0) is None
    ob = close(conn, [6])
    cfg["stats"]["time"]["ask"] = False
    assert F.toast_offer(conn, cfg, ob, T0) is None
    assert frows(conn) == before


def test_three_toasts_a_day_by_the_owners_day(conn, cfg):
    cfg["owner"]["timezone"] = "Etc/GMT+8"
    late = datetime(2026, 11, 21, 7, 0, tzinfo=timezone.utc)      # 23:00 on his 20th
    for i in range(1, 6):
        mk(conn, i, effort="L")
    bs = [close(conn, [i]) for i in range(1, 6)]
    assert [F.toast_offer(conn, cfg, b, late) is not None for b in bs[:3]] == [True, True, True]
    assert F.toast_offer(conn, cfg, bs[3], late) is None
    assert F.toast_offer(conn, cfg, bs[3], late + timedelta(minutes=59)) is None          # 23:59 his time
    assert F.toast_offer(conn, cfg, bs[3], late + timedelta(hours=1, minutes=1)) == {"task_id": 4, "name": "t4"}


def test_the_toast_row_is_the_jobs_row(conn, cfg):
    started(conn, cfg)
    mk(conn, 1, effort="L")
    b = close(conn, [1], when=T0)
    F.toast_offer(conn, cfg, b, T0)
    conn.commit()
    first = frows(conn)
    F.make_rows(conn, cfg, T0 + timedelta(minutes=11))
    assert frows(conn) == first and first[0]["toast_at"]
    assert F.waiting(conn, cfg, TODAY) == []
    assert [r["task_id"] for r in F.waiting(conn, cfg, TODAY + timedelta(days=1))] == [1]


# --- who writes the table --------------------------------------------------------------------------------------------------

def test_only_the_job_and_the_toast_route_write_the_table():
    write = re.compile(r"\b(INSERT\s+(OR\s+\w+\s+)?INTO|UPDATE|DELETE\s+FROM|REPLACE\s+INTO)\s+followups\b", re.I)
    found = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "factotum").rglob("*.py") if write.search(p.read_text(encoding="utf-8")))
    assert found == ["factotum/followups.py"]
    untouched = ["review_queue.py", "review_decide.py", "review_pass.py", "review_mcp.py", "review_cards.py", "walk.py", "tray.py",
                 "recommend.py", "spoken.py", "lifecycle.py", "mcp_server.py"]
    files = [ROOT / "factotum" / f for f in untouched] + list((ROOT / "factotum" / "aloud").rglob("*.py"))      # prompts read no table
    # Widened in 1f (Task 1): Review now reads the follow-ups, so instead of "no Review file names them", no file but
    # followups.py (and the schema) names the table in SQL, and a Review file reaches it only through these names.
    sql = re.compile(r"\b(FROM|JOIN|INTO|UPDATE|TABLE(\s+IF\s+NOT\s+EXISTS)?)\s+followups\b", re.I)
    named = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "factotum").rglob("*.py") if sql.search(p.read_text(encoding="utf-8")))
    # Widened in 1s: the Stats engine reads the rows' history in its one read-only pass (the Rhythm panel), which
    # followups.waiting does not give. It only SELECTs: the writer scan above still finds followups.py alone.
    assert named == ["factotum/db.py", "factotum/followups.py", "factotum/stats.py"]
    allowed = {"waiting", "waiting_keys", "items", "item", "KEY_RE", "parse_key", "key_of", "ANSWERS", "stage_entry",
               "still_asked",       # the fix pass: tray.changes_for writes an answer only while its question is still asked
               "answer_ids", "tag_stage", "TAG_LABELS",     # 1t: a tag question's offered ids, staged rows and their labels
               "KIND",              # 1t, Task 2: the option-id prefix `kind:`, read by the pass to build the named options
               "TAG_LISTS"}         # 1t, Task 2: the lists a tag answer's detail may name, read by tray.changes_for to pair it with its tag row
    for f in files:
        text = f.read_text(encoding="utf-8") if f.is_file() else ""
        assert not re.search(r"from\s+\S*followups\s+import|followups\s+as\s+\w", text), f.name
        assert {m for m in re.findall(r"\bfollowups\.(\w+)", text)} <= allowed, f.name


# --- the route -------------------------------------------------------------------------------------------------------------

def test_the_route(cfg, tmp_path):
    client = TestClient(create_app(cfg, db_path=str(tmp_path / "a.db")))
    c = connect(tmp_path / "a.db")
    mk(c, 1, effort="L")
    mk(c, 2, effort="L")
    b = close(c, [1])
    rb = close(c, [2], "review")
    r = client.post("/api/stats/time/ask", json={"batch_id": b})
    assert r.status_code == 200 and r.json() == {"task": {"id": 1, "name": "t1"}}
    assert c.execute("SELECT toast_at FROM followups WHERE task_id = 1").fetchone()[0]
    assert client.post("/api/stats/time/ask", json={"batch_id": rb}).json() == {"task": None}
    for bad in ({}, {"batch_id": "x"}, {"batch_id": "5"}, {"batch_id": 1.5}, {"batch_id": None}):
        assert client.post("/api/stats/time/ask", json=bad).status_code == 422, bad
    key = ("POST", "/api/stats/time/ask")
    assert key in NOT_PRESS and key not in PRESS_ROUTES


def test_the_route_offers_nothing_when_the_write_fails(cfg, tmp_path, monkeypatch):
    client = TestClient(create_app(cfg, db_path=str(tmp_path / "a.db")))
    c = connect(tmp_path / "a.db")
    mk(c, 1, effort="L")
    b = close(c, [1])

    def boom(conn, *a, **k):
        conn.execute("INSERT INTO followups (kind, task_id, made_at, why) VALUES ('took', 1, 'x', 'close')")
        raise RuntimeError("no")
    monkeypatch.setattr(F, "toast_offer", boom)
    assert client.post("/api/stats/time/ask", json={"batch_id": b}).json() == {"task": None}
    assert c.execute("SELECT COUNT(*) FROM followups").fetchone()[0] == 0


# --- the scheduler ---------------------------------------------------------------------------------------------------------

def test_the_job_is_free_and_commits(conn, cfg):
    from factotum.scheduler import Scheduler
    cfg["notify"]["ntfy"]["topic"] = "factotum-test"
    s = Scheduler(cfg, conn, push=lambda *a, **k: None, mailer=lambda *a, **k: None, calendar=None)
    now = datetime(2026, 11, 20, 10, 0)
    s.tick(now)                                                       # the first run: the mark
    mk(conn, 1, effort="L")
    close(conn, [1], when=datetime.now(timezone.utc) - timedelta(minutes=11))
    s.tick(now + timedelta(minutes=6))
    other = sqlite3.connect(conn.execute("PRAGMA database_list").fetchone()[2])
    assert other.execute("SELECT task_id, kind FROM followups").fetchall() == [(1, "took")]
    assert [r[0] for r in other.execute("SELECT claude FROM runs WHERE kind = 'followups'")] == [0]
