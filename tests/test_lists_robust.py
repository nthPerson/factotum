"""Ruling 18 (stage 0): lists that cannot be built never take the page down. GET /api/tasks answers without `lists` and
GET /api/lists answers `lists: null` when `views.screen_lists` raises (one stderr line naming the route and the exception's
type, never a task's text); `views.overlay` lays over only settable fields, and a staged `top_rank` that is not an int (or
null) is ignored; a stored `top_rank` that is not an int sorts as unranked. No test reads the wall clock: the day is D."""
import random
from datetime import datetime, timedelta

import pytest

from factotum import batches, definitions, reminders, tray, views
from factotum.db import upsert_task
from screen_helpers import D

SECRET = "Call the dentist about the crown"          # a task's text: never in a stderr line


def _iso(n: int) -> str:
    return (D + timedelta(days=n)).isoformat()


def mk(conn, name: str, **kw) -> int:
    row = dict(name=name, project="COMPE 510", status="open", hard=0, mentions=1, created_at="2026-10-01T08:00:00+00:00",
               edited_at="2026-10-01T08:00:00+00:00", last_mention_at="2026-11-20")
    row.update(kw)
    return upsert_task(conn, row)


def groups(lists, lv="all") -> dict:
    return {g["key"]: g for g in lists["today"][lv] + lists["timeline"][lv]}


def stage(conn, key: str, tid: int, fields: dict, op: str = "set") -> None:
    tray.write(conn, [{"put": key, "entry": {"task_id": tid, "op": op, "fields": fields, "label": "x"}}], "page")
    conn.commit()


@pytest.fixture
def client(conn, cfg, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from factotum.api import create_app
    monkeypatch.setattr(reminders, "local_now", lambda c: datetime(D.year, D.month, D.day, 9, 0))
    return TestClient(create_app(cfg, db_path=str(tmp_path / "t.db")))


def _lock(app):
    import threading
    ep = next(r.endpoint for r in app.routes if getattr(r, "path", None) == "/api/lists")
    return next(c.cell_contents for c in ep.__closure__ or () if isinstance(c.cell_contents, type(threading.RLock())))


def test_when_the_lists_cannot_be_built_the_routes_answer_without_them(conn, client, monkeypatch, capfd):
    a, b = mk(conn, SECRET, due=_iso(0), hard=1), mk(conn, "undated")
    conn.commit()

    def boom(*args, **kw):
        raise RuntimeError(f"cannot sort {SECRET}")
    monkeypatch.setattr(views, "screen_lists", boom)
    capfd.readouterr()
    r = client.get("/api/tasks")
    assert r.status_code == 200
    body = r.json()
    assert "lists" not in body and sorted(t["id"] for t in body["tasks"]) == [a, b] and body["today"] == D.isoformat()
    err = capfd.readouterr().err
    lines = [x for x in err.splitlines() if x.strip()]
    assert len(lines) == 1 and "/api/tasks" in lines[0] and "RuntimeError" in lines[0], err
    assert SECRET not in err and "cannot sort" not in err
    r = client.get("/api/lists")
    assert r.status_code == 200 and r.json() == {"rev": tray.rev(conn), "lists": None}
    err = capfd.readouterr().err
    lines = [x for x in err.splitlines() if x.strip()]
    assert len(lines) == 1 and "/api/lists" in lines[0] and "RuntimeError" in lines[0] and SECRET not in err
    lock, api_conn = _lock(client.app), client.app.state.conn
    assert not lock._is_owned() and not api_conn.in_transaction
    # the lock was let go on the error path: a write that takes it goes through at once
    assert client.post("/api/tray/ops", json={"ops": [{"put": f"{b}:due", "entry": {"task_id": b, "op": "set", "fields": {"due": _iso(1)}, "label": "due"}}]}).status_code == 200


@pytest.mark.parametrize("bad", ["1", [1], "part_of", 2.5, True, {"a": 1}])
def test_a_staged_top_rank_that_is_not_an_int_is_ignored(conn, cfg, client, bad):
    ranked, plain, other = mk(conn, "firm overdue, ranked", due=_iso(-2), hard=1, top_rank=2), \
        mk(conn, "firm overdue, unranked", due=_iso(-3), hard=1), mk(conn, "undated")
    conn.commit()
    for tid in (ranked, plain, other):
        stage(conn, f"{tid}:top", tid, {"top_rank": bad})
    lists = views.screen_lists(conn, cfg, today=D, keep_rows=True)
    assert lists["rows"][ranked]["top_rank"] == 2 and lists["rows"][plain]["top_rank"] is None
    assert lists["rows"][other]["top_rank"] is None and lists["top"] == [ranked]
    assert groups(lists)["today:overdue"]["ids"] == [ranked, plain]
    for name in ("most_important", "top"):
        views.run(conn, cfg, name, {}, today=D)
    for path in ("/api/tasks", "/api/lists"):
        r = client.get(path)
        assert r.status_code == 200
        got = r.json()["lists"] if path == "/api/tasks" else r.json()
        assert groups(got)["today:overdue"]["ids"] == [ranked, plain]


def test_a_staged_top_rank_that_is_an_int_or_null_is_laid_over(conn, cfg):
    ranked, plain = mk(conn, "ranked", top_rank=2), mk(conn, "plain")
    conn.commit()
    stage(conn, f"{ranked}:top", ranked, {"top_rank": None})
    stage(conn, f"{plain}:top", plain, {"top_rank": 3})
    rows = views.screen_lists(conn, cfg, today=D, keep_rows=True)["rows"]
    assert rows[ranked]["top_rank"] is None and rows[plain]["top_rank"] == 3


def test_only_settable_fields_are_laid_over(conn, cfg):
    tid = mk(conn, "undated", mentions=1)
    conn.commit()
    junk = {"mentions": "many", "score": 5, "created_at": 5, "id": "x", "rel": True, "reminders": False, "status": "done",
            "last_mention_at": [1], "priority": "P0"}
    stage(conn, str(tid), tid, dict(junk, waiting_on="Dana Lee"))
    lists = views.screen_lists(conn, cfg, today=D, keep_rows=True)
    row = lists["rows"][tid]
    assert row["waiting_on"] == "Dana Lee" and row["id"] == tid and row["mentions"] == 1 and row["status"] == "open"
    assert row["created_at"] == "2026-10-01T08:00:00+00:00" and isinstance(row["rel"], dict) and row["reminders"] == []
    assert tid in groups(lists)["timeline:backlog"]["ids"]
    views.run(conn, cfg, "most_important", {}, today=D)
    # what the overlay may lay over is what a batch may set (the cleaner refuses the rest at Apply)
    assert set(views.LAID_OVER) == batches.SETTABLE


def test_a_stored_top_rank_that_is_not_an_int_sorts_as_unranked(conn, cfg, client):
    bad, ranked, plain = mk(conn, "firm overdue, rank x", due=_iso(-1), hard=1), \
        mk(conn, "firm overdue, ranked", due=_iso(-2), hard=1, top_rank=1), mk(conn, "firm overdue, plain", due=_iso(-3), hard=1)
    conn.execute("UPDATE tasks SET top_rank = 'x' WHERE id = ?", (bad,))
    conn.commit()
    assert conn.execute("SELECT typeof(top_rank) FROM tasks WHERE id = ?", (bad,)).fetchone()[0] == "text"
    lists = views.screen_lists(conn, cfg, today=D)
    assert groups(lists)["today:overdue"]["ids"][0] == ranked and set(groups(lists)["today:overdue"]["ids"]) == {bad, ranked, plain}
    for name in ("most_important", "top"):
        views.run(conn, cfg, name, {}, today=D)
    for path in ("/api/tasks", "/api/lists"):
        assert client.get(path).status_code == 200
    assert "lists" in client.get("/api/tasks").json()
    # the order keys themselves: a rank that is not an int is no rank
    rows = [{"id": 1, "top_rank": "x"}, {"id": 2, "top_rank": 3}, {"id": 3, "top_rank": None}, {"id": 4, "top_rank": [1]},
            {"id": 5, "top_rank": True}, {"id": 6, "top_rank": 1}, {"id": 7, "top_rank": 0}, {"id": 8, "top_rank": 2.5}]
    O = definitions.orders(None)
    assert [r["id"] for r in sorted(rows, key=O["top"])] == [6, 2, 1, 3, 4, 5, 7, 8]
    assert [r["id"] for r in sorted(rows, key=O["important"])] == [6, 2, 1, 3, 4, 5, 7, 8]
    assert [definitions.top_rank(r) for r in rows] == [None, 3, None, None, None, 1, None, None]


def test_a_fuzzed_tray_never_raises(conn, cfg):
    """A few thousand random entries the tray accepts, a batch of thirty at a time: Today, Timeline and the views are built."""
    ids = [mk(conn, f"T{i}", due=None if i % 3 == 0 else _iso(i - 4), hard=i % 2, top_rank=(i if i in (2, 5) else None))
           for i in range(12)]
    conn.commit()
    vals = ["1", [1], {"a": 1}, None, True, False, 2.5, -3, 0, 10 ** 30, "part_of", "", "2026-13-45", "soon", 20261201, "x" * 50,
            "2026-11-25", "2026-11-22T15:00", "2026-11-23T07:59:00Z", "XS", "S", "P0", "COMPE 510", 7, [], {}]
    fields = sorted(batches.SETTABLE) + ["mentions", "score", "created_at", "last_mention_at", "status", "rel", "id", "priority",
                                          "reminders", "links", "waiting_since", "edited_at"]
    ops = sorted(batches.OPS)
    rng = random.Random(20261122)
    week = {"key": "week", "start": D.isoformat(), "end": _iso(7), "starts_today": True}
    written = 0
    for _ in range(100):
        conn.execute("DELETE FROM tray")
        conn.commit()
        good = []
        for _ in range(30):
            tid = rng.choice(ids)
            k = rng.choice([str(tid), f"{tid}:due", f"{tid}:top", f"{tid}:lt", f"{tid}:edit-" + rng.choice(views.EDIT_FIELDS),
                            f"rel:{tid}:waits_on:{rng.choice(ids)}", f"e:{rng.randint(1, 5)}"])
            e = {"op": rng.choice(ops), "task_id": int(k) if k.isdigit() else rng.choice([tid, rng.choice(ids), None]),
                 "fields": {rng.choice(fields): rng.choice(vals) for _ in range(rng.randint(0, 3))}, "label": "x"}
            try:
                tray.clean_entry(k, e)
            except ValueError:
                continue
            good.append({"put": k, "entry": e})
        tray.write(conn, good, "page")
        conn.commit()
        written += len(good)
        views.screen_lists(conn, cfg, today=D)
        views.run(conn, cfg, "most_important", {}, today=D)
        views.run(conn, cfg, "top", {}, today=D)
        views.run(conn, cfg, "due", {"window": week}, today=D)
    assert written >= 2000
