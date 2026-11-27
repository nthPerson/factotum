"""Task 3: what Canvas said of each item (flags only, never a grade) and the sweep's close notes."""
import json
import subprocess
import sys
from datetime import datetime

import httpx
import pytest

from factotum import canvas
from factotum.db import one, rows, upsert_task

from conftest import TODAY, task


def _item(ptype, pid, title, sub=None, override=None, course=1, assignment=None, points=10.0):
    p = {"id": pid, "title": title, "due_at": "2026-11-05T06:59:59Z", "points_possible": points}
    if assignment is not None:
        p["assignment_id"] = assignment
    return {"plannable_type": ptype, "plannable_id": pid, "plannable": p, "course_id": course, "context_name": "COMPE510-01:Machine Learning",
            "html_url": f"/courses/{course}/{ptype}s/{pid}", "submissions": sub, "planner_override": override}


def _mk(conn, tid, key, **kw):
    upsert_task(conn, task(id=tid, name=f"t{tid}", source="Canvas", source_key=key, hard=1, due="2026-11-05T06:59", **kw))


GRADED = {"graded": True, "submitted": False, "excused": False}


def test_the_sweep_records_every_item_that_has_a_task_open_or_closed(conn, cfg):
    _mk(conn, 1, "canvas:assignment:1")
    _mk(conn, 2, "canvas:assignment:2", status="done", completed_at="2026-10-30", closed_by="user")
    _mk(conn, 3, "canvas:assignment:3", status="dropped", closed_by="merge")
    items = [_item("assignment", i, f"A{i}", sub={"missing": i == 1}) for i in (1, 2, 3, 4)]
    canvas.sweep(conn, cfg, canvas.normalize(cfg, items), TODAY)
    got = {r["task_id"]: r for r in rows(conn, "SELECT * FROM canvas_states")}
    assert set(got) == {1, 2, 3} and got[1]["missing"] == 1 and got[1]["state"] == "missing" and got[2]["missing"] == 0 and got[1]["seen_at"]


def test_an_item_handed_in_then_graded_keeps_its_submitted_flag(conn, cfg):
    _mk(conn, 1, "canvas:assignment:1")
    canvas.sweep(conn, cfg, canvas.normalize(cfg, [_item("assignment", 1, "A", sub={"submitted": True})]), TODAY)
    later = TODAY.replace(day=9)
    canvas.record_states(conn, cfg, canvas.normalize(cfg, [_item("assignment", 1, "A", sub={"submitted": True, "graded": True})]), later)
    r = one(conn, "SELECT * FROM canvas_states WHERE task_id = 1")
    assert (r["state"], r["submitted"], r["graded"]) == ("graded", 1, 1)
    assert r["submitted_seen"] == TODAY.isoformat() and r["graded_seen"] == later.isoformat()
    canvas.record_states(conn, cfg, canvas.normalize(cfg, [_item("assignment", 1, "A", sub={"submitted": True, "graded": True})]), later.replace(day=12))
    r = one(conn, "SELECT * FROM canvas_states WHERE task_id = 1")
    assert r["submitted_seen"] == TODAY.isoformat() and r["graded_seen"] == later.isoformat()


def test_the_closes_note_names_the_state(conn, cfg):
    cases = [({"excused": True}, None, "excused"), ({"submitted": True, "graded": True}, None, "handed_in"), ({}, {"marked_complete": True}, "ticked"),
             ({"graded": True}, None, "graded_only"), ({"graded": True}, None, "zero")]
    for n, _ in enumerate(cases, 1):
        _mk(conn, n, f"canvas:assignment:{n}")
    items = [_item("assignment", n, f"A{n}", sub=s, override=o) for n, (s, o, _) in enumerate(cases, 1)]
    norm = canvas.normalize(cfg, items)
    norm[4]["zero"] = 1
    canvas.sweep(conn, cfg, norm, TODAY)
    for n, (_, _, kind) in enumerate(cases, 1):
        notes = {r["note"] for r in rows(conn, "SELECT note FROM changes WHERE task_id = ?", (n,))}
        assert notes == {canvas.STATE_NOTES[kind]}, (n, notes)


def test_a_moved_due_carries_no_note(conn, cfg):
    _mk(conn, 1, "canvas:assignment:1")
    it = _item("assignment", 1, "A")
    it["plannable"]["due_at"] = "2026-11-20T06:59:59Z"
    canvas.sweep(conn, cfg, canvas.normalize(cfg, [it]), TODAY)
    assert {r["note"] for r in rows(conn, "SELECT note FROM changes WHERE task_id = 1")} <= {None, ""}


def test_which_items_close_is_unchanged(conn, cfg):
    _mk(conn, 1, "canvas:assignment:1")
    _mk(conn, 2, "canvas:assignment:2")
    canvas.sweep(conn, cfg, canvas.normalize(cfg, [_item("assignment", 1, "A", sub={"graded": True}), _item("assignment", 2, "B", sub={"missing": True})]), TODAY)
    t1, t2 = one(conn, "SELECT * FROM tasks WHERE id = 1"), one(conn, "SELECT * FROM tasks WHERE id = 2")
    assert (t1["status"], t1["closed_by"], t1["completed_at"]) == ("done", "canvas", TODAY.isoformat()) and t2["status"] == "open"


def test_zero_reading_trusts_only_what_it_can_read():
    Z = canvas.zero_reading
    assert Z({"score": 0, "submitted_at": None, "workflow_state": "graded", "excused": False}, 10) == {"handed_in": False, "excused": False, "zero": True}
    assert Z({"score": 0, "excused": None}, 10) == {"handed_in": False, "excused": False, "zero": True}
    assert Z({"score": 0.0, "submitted_at": None}, 10)["zero"] is True
    assert Z({"score": 7.5, "submitted_at": None}, 10)["zero"] is False
    assert Z({"score": 0, "submitted_at": "2026-11-20T10:00:00Z"}, 10) == {"handed_in": True, "excused": False, "zero": False}
    assert Z({"score": 0, "excused": True}, 10)["zero"] is False
    assert Z({"score": 0}, 0)["zero"] is False and Z({"score": 0}, None)["zero"] is False
    assert Z({"score": None, "entered_score": 0}, 10)["zero"] is True
    for sub in (None, {}, {"score": "0"}, {"score": True}, {"score": None}):
        assert Z(sub, 10)["zero"] is None


def _transport(paths, answer=None):
    def handler(req):
        paths.append(req.url.path)
        if "submissions/self" in req.url.path:
            return answer(req) if answer else httpx.Response(200, json={"score": 0, "submitted_at": None, "workflow_state": "graded"})
        return httpx.Response(200, json=ITEMS if req.url.path.endswith("planner/items") else [])
    return httpx.MockTransport(handler)


ITEMS = [_item("assignment", 1, "graded, nothing in", sub=GRADED),
         _item("assignment", 2, "handed in", sub={"graded": True, "submitted": True}),
         _item("assignment", 3, "excused", sub={"graded": True, "excused": True}),
         _item("assignment", 4, "open", sub={}),
         _item("quiz", 5, "a quiz", sub=GRADED, assignment=50, course=2),
         _item("quiz", 6, "a quiz with no assignment", sub=GRADED),
         _item("announcement", 7, "news", sub=None)]


def test_the_extra_read_is_made_only_for_graded_and_not_handed_in(cfg):
    paths = []
    data = canvas.fetch(cfg, "tok", TODAY, transport=_transport(paths))
    assert sorted(p for p in paths if "submissions" in p) == ["/api/v1/courses/1/assignments/1/submissions/self", "/api/v1/courses/2/assignments/50/submissions/self"]
    assert canvas.normalize(cfg, data["items"])[0]["zero"] == 1
    paths.clear()
    canvas.fetch(cfg, "tok", TODAY, transport=_transport(paths), zero_reads=1)
    assert len([p for p in paths if "submissions" in p]) == 1


@pytest.mark.parametrize("answer", [lambda r: httpx.Response(403, json={}), lambda r: httpx.Response(200, content=b"<html>no")])
def test_a_failed_extra_read_never_fails_the_sweep(conn, cfg, answer):
    _mk(conn, 1, "canvas:assignment:1")
    data = canvas.fetch(cfg, "tok", TODAY, transport=_transport([], answer))
    norm = canvas.normalize(cfg, data["items"])
    assert norm[0]["zero"] is None
    canvas.sweep(conn, cfg, norm, TODAY)
    assert one(conn, "SELECT status FROM tasks WHERE id = 1")["status"] == "done"
    assert one(conn, "SELECT note FROM changes WHERE task_id = 1")["note"] == canvas.STATE_NOTES["graded_only"]


def test_the_flag_follows_canvas_and_a_failed_read_keeps_it(conn, cfg):
    _mk(conn, 1, "canvas:assignment:1")
    _mk(conn, 2, "canvas:assignment:2")

    def rec(z, tid=1, sub=None):
        it = canvas.normalize(cfg, [_item("assignment", tid, "A", sub=sub or GRADED)])[0]
        it["zero"] = z
        canvas.record_states(conn, cfg, [it], TODAY)
        return one(conn, "SELECT zero_unsubmitted AS z FROM canvas_states WHERE task_id = ?", (tid,))["z"]
    assert rec(1) == 1 and rec(0) == 0 and rec(1) == 1 and rec(None) == 1
    assert rec(1, 2, sub={"graded": True, "submitted": True}) == 0


def test_only_the_flag_is_kept(conn, cfg, capsys, monkeypatch):
    cols = [r["name"] for r in rows(conn, "PRAGMA table_info(canvas_states)")]
    assert not [c for c in cols if any(w in c for w in ("score", "point", "grade_", "_grade")) or c == "grade"]
    _mk(conn, 1, "canvas:assignment:1")
    conn.commit()
    ans = lambda r: httpx.Response(200, json={"score": 73.25, "entered_score": 73.25, "grade": "ZZTOP", "entered_grade": "ZZTOP", "submitted_at": None, "workflow_state": "graded"})
    data = canvas.fetch(cfg, "tok", TODAY, transport=_transport([], ans))
    norm = canvas.normalize(cfg, data["items"])
    assert "73.25" not in json.dumps(norm) and "ZZTOP" not in json.dumps(norm)
    canvas.sweep(conn, cfg, norm, TODAY)
    monkeypatch.setenv("CANVAS_TOKEN", "tok")
    monkeypatch.setattr(canvas, "fetch", lambda *a, **k: data)
    out = canvas.states_job(conn, cfg, datetime(2026, 11, 2, 8, 0), 30)
    tables = [t for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()]
    dump = json.dumps({t: [list(map(str, r)) for r in conn.execute(f"SELECT * FROM {t}")] for t in tables})
    cap = capsys.readouterr()
    seen = dump + out + cap.out + cap.err
    assert "73.25" not in seen and "ZZTOP" not in seen


def test_the_wider_read_writes_states_and_changes_no_task(conn, cfg, monkeypatch):
    _mk(conn, 1, "canvas:assignment:1")
    _mk(conn, 2, "canvas:assignment:2")
    conn.commit()
    monkeypatch.setenv("CANVAS_TOKEN", "tok")
    data = canvas.fetch(cfg, "tok", TODAY, transport=_transport([]))
    monkeypatch.setattr(canvas, "fetch", lambda *a, **k: data)
    dump = lambda: [[tuple(r) for r in conn.execute(f"SELECT * FROM {t}")] for t in ("tasks", "batches", "changes", "settings")]
    before = dump()
    out = canvas.states_job(conn, cfg, datetime(2026, 11, 2, 8, 0), 30)
    assert dump() == before and out.startswith("Canvas states kept for 2 tasks")
    got = rows(conn, "SELECT * FROM canvas_states")
    assert len(got) == 2 and all(r["submitted_seen"] is None and r["graded_seen"] is None for r in got)


def test_the_states_flags_are_refused_off_canvas(tmp_path):
    env = {"FACTOTUM_DB": str(tmp_path / "x.db"), "PATH": "/usr/bin:/bin"}
    r = subprocess.run([sys.executable, "-m", "factotum", "sweep", "canvas", "--states"], capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 2 and len(r.stderr.strip().splitlines()) == 1


def test_a_wider_read_stamps_no_first_seen_day_and_a_skipped_course_spends_no_read(conn, cfg):
    _mk(conn, 1, "canvas:assignment:1")
    canvas.record_states(conn, cfg, canvas.normalize(cfg, [_item("assignment", 1, "A", sub={})]), TODAY)
    graded = canvas.normalize(cfg, [_item("assignment", 1, "A", sub={"graded": True})])
    canvas.record_states(conn, cfg, graded, TODAY.replace(day=20), wide=True)
    r = one(conn, "SELECT * FROM canvas_states WHERE task_id = 1")
    assert r["graded"] == 1 and r["graded_seen"] is None
    canvas.record_states(conn, cfg, graded, TODAY.replace(day=21))
    assert one(conn, "SELECT graded_seen FROM canvas_states WHERE task_id = 1")["graded_seen"] is None
    skipped = _item("assignment", 9, "Z", sub=GRADED)
    skipped["context_name"] = cfg["sources"]["canvas"]["skip_context_patterns"][0].replace("*", "x")
    paths = []
    canvas.fetch(cfg, "tok", TODAY, transport=_transport(paths, None))
    ITEMS.append(skipped)
    try:
        paths.clear()
        canvas.fetch(cfg, "tok", TODAY, transport=_transport(paths))
    finally:
        ITEMS.pop()
    assert not [p for p in paths if "assignments/9/" in p]


def test_a_new_row_stamps_a_day_only_while_its_task_is_open_and_the_zero_flag_clears_on_a_hand_in(conn, cfg, monkeypatch):
    _mk(conn, 1, "canvas:assignment:1", status="done", completed_at="2026-10-30", closed_by="canvas")
    _mk(conn, 2, "canvas:assignment:2")
    sub = {"submitted": True, "graded": True}
    canvas.sweep(conn, cfg, canvas.normalize(cfg, [_item("assignment", 1, "A", sub=sub), _item("assignment", 2, "B", sub=sub)]), TODAY)
    a, b = one(conn, "SELECT * FROM canvas_states WHERE task_id = 1"), one(conn, "SELECT * FROM canvas_states WHERE task_id = 2")
    assert (a["submitted"], a["graded"], a["submitted_seen"], a["graded_seen"]) == (1, 1, None, None)
    assert b["submitted_seen"] == TODAY.isoformat() and b["graded_seen"] == TODAY.isoformat()
    _mk(conn, 3, "canvas:assignment:3")
    z = canvas.normalize(cfg, [_item("assignment", 3, "C", sub=GRADED)])
    z[0]["zero"] = 1
    canvas.record_states(conn, cfg, z, TODAY)
    assert one(conn, "SELECT zero_unsubmitted AS z FROM canvas_states WHERE task_id = 3")["z"] == 1
    canvas.record_states(conn, cfg, canvas.normalize(cfg, [_item("assignment", 3, "C", sub={"graded": True, "submitted": True})]), TODAY)
    assert one(conn, "SELECT zero_unsubmitted AS z FROM canvas_states WHERE task_id = 3")["z"] == 0


def test_the_sweep_still_closes_when_the_state_keeping_fails(conn, cfg, monkeypatch):
    _mk(conn, 1, "canvas:assignment:1")
    monkeypatch.setattr(canvas, "record_states", lambda *a, **k: (_ for _ in ()).throw(ValueError("boom")))
    canvas.sweep(conn, cfg, canvas.normalize(cfg, [_item("assignment", 1, "A", sub={"submitted": True})]), TODAY)
    assert one(conn, "SELECT status FROM tasks WHERE id = 1")["status"] == "done"
