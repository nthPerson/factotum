"""`views.screen_lists`: the screen's groups (definitions.GROUPS) over the open rows with the tray laid over, every group
always present, S2 behind the one switch `definitions.URGENT_ORDER`, a staged change that moves a row moving it (S3),
read-only, and served the same by GET /api/tasks (as `lists`) and GET /api/lists. Its parity with the page's own grouping
is tests/test_screen_parity.py. No test reads the wall clock: the day is the fixed D."""
import json
from datetime import datetime, timedelta

import pytest

from factotum import definitions, reminders, tray, views
from factotum.db import connect, upsert_task
from screen_helpers import D, world, world_client  # noqa: F401  (pytest fixtures)

KEYS = [g["key"] for g in definitions.GROUPS]
TODAY_KEYS = [k for k in KEYS if k.startswith("today:")]
TIMELINE_KEYS = [k for k in KEYS if k.startswith("timeline:")]


def _iso(n: int) -> str:
    return (D + timedelta(days=n)).isoformat()


def mk(conn, name: str, **kw) -> int:
    row = dict(name=name, project="COMPE 510", status="open", hard=0, mentions=1, created_at="2026-10-01T08:00:00+00:00",
               edited_at="2026-10-01T08:00:00+00:00", last_mention_at="2026-11-20")
    row.update(kw)
    return upsert_task(conn, row)


def groups(lists, lv="all") -> dict:
    return {g["key"]: g for g in lists["today"][lv] + lists["timeline"][lv]}


def stage_due(conn, tid: int, due: str) -> None:
    tray.write(conn, [{"put": f"{tid}:due", "entry": {"task_id": tid, "op": "set", "fields": {"due": due}, "label": "due"}}], "page")
    conn.commit()


@pytest.fixture
def owners_day(monkeypatch):
    """The owner's day is D for every route (definitions.today reads reminders.local_now)."""
    monkeypatch.setattr(reminders, "local_now", lambda c: datetime(D.year, D.month, D.day, 9, 0))


def test_every_group_is_present_even_empty(conn, cfg):
    a, b = mk(conn, "one"), mk(conn, "two")
    conn.commit()
    lists = views.screen_lists(conn, cfg, today=D)
    for lv in ("all", "ready"):
        assert [g["key"] for g in lists["today"][lv]] == TODAY_KEYS and [g["key"] for g in lists["timeline"][lv]] == TIMELINE_KEYS
        for g in lists["today"][lv] + lists["timeline"][lv]:
            assert set(g) == {"key", "title", "cls", "ids", "under", "pulled"}
            assert isinstance(g["ids"], list) and g["under"] == [] and g["pulled"] == {}
        assert all(g["ids"] == [] for g in lists["today"][lv])
        assert sorted(groups(lists, lv)["timeline:backlog"]["ids"]) == [a, b]
        assert lists["today"]["later_only"][lv] == []
    assert lists["day"] == D.isoformat() and lists["rev"] == tray.rev(conn) and lists["open"] == 2
    assert lists["top"] == [] and sorted(lists["ready"]) == [a, b] and "rows" not in lists
    # nothing open at all: every group still there, every one empty
    conn.execute("UPDATE tasks SET status = 'done'")
    conn.commit()
    empty = views.screen_lists(conn, cfg, today=D)
    assert [g["key"] for g in empty["today"]["all"] + empty["timeline"]["all"]] == KEYS
    assert all(g["ids"] == [] for lv in ("all", "ready") for g in empty["today"][lv] + empty["timeline"][lv]) and empty["open"] == 0


def test_s2_is_one_switch(conn, cfg, world, monkeypatch):
    for name in ("due", "important"):
        monkeypatch.setattr(definitions, "URGENT_ORDER", name)
        lists = views.screen_lists(conn, cfg, today=D, keep_rows=True)
        rows, key = lists["rows"], definitions.ORDERS[name]
        for k in ("today:overdue", "timeline:overdue"):
            ids = groups(lists)[k]["ids"]
            assert len(ids) >= 3 and ids == sorted(ids, key=lambda i: key(rows[i])), (name, k)
        if name == "due":
            assert groups(lists)["today:overdue"]["ids"][0] == world["firm_old_top"]        # its date is the oldest too
    # the two orders really differ on the world: Due today's rows by score, not by date
    monkeypatch.setattr(definitions, "URGENT_ORDER", "due")
    by_due = groups(views.screen_lists(conn, cfg, today=D))["today:today"]["ids"]
    monkeypatch.setattr(definitions, "URGENT_ORDER", "important")
    by_top = groups(views.screen_lists(conn, cfg, today=D))["today:today"]["ids"]
    assert sorted(by_due) == sorted(by_top) and by_due != by_top


def test_a_staged_date_orders_by_its_new_date(conn, cfg):
    undated = mk(conn, "undated, staged to day five")          # the lowest id
    five, six = mk(conn, "day five", due=_iso(5)), mk(conn, "day six", due=_iso(6))
    conn.commit()
    assert groups(views.screen_lists(conn, cfg, today=D))["today:week"]["ids"] == [five, six]
    stage_due(conn, undated, _iso(5))
    lists = views.screen_lists(conn, cfg, today=D)
    assert groups(lists)["today:week"]["ids"] == [undated, five, six]
    assert undated not in groups(lists)["timeline:backlog"]["ids"] and groups(lists)["timeline:week"]["ids"] == [undated, five, six]


def test_a_staged_long_term_moves_its_row(conn, cfg):
    """S3 (Planner's call 3): the old page never moved a staged Long-term row (it kept the server's longterm_effective);
    Python works it out after the overlay, so the row is in Undated · long-term before Apply."""
    tid = mk(conn, "undated, in a project that fades")
    conn.commit()
    g = groups(views.screen_lists(conn, cfg, today=D))
    assert tid in g["timeline:backlog"]["ids"] and tid not in g["timeline:longterm"]["ids"]
    tray.write(conn, [{"put": f"{tid}:lt", "entry": {"task_id": tid, "op": "longterm", "fields": {}, "label": "long-term"}}], "page")
    conn.commit()
    lists = views.screen_lists(conn, cfg, today=D, keep_rows=True)
    g = groups(lists)
    assert tid in g["timeline:longterm"]["ids"] and tid not in g["timeline:backlog"]["ids"]
    assert lists["rows"][tid]["longterm_effective"] is True
    assert conn.execute("SELECT longterm FROM tasks WHERE id = ?", (tid,)).fetchone()[0] in (0, None)


def test_screen_lists_follow_the_tray_by_revision(conn, cfg, tmp_path, owners_day):
    from fastapi.testclient import TestClient
    from factotum.api import create_app
    tid = mk(conn, "undated")
    conn.commit()
    client = TestClient(create_app(cfg, db_path=str(tmp_path / "t.db")))
    first = client.get("/api/lists").json()
    assert first["rev"] == tray.rev(conn) and first["day"] == D.isoformat()
    assert tid in groups(first)["timeline:backlog"]["ids"]
    stage_due(conn, tid, _iso(1))
    second = client.get("/api/lists").json()
    assert second["rev"] == first["rev"] + 1 == tray.rev(conn)
    assert tid in groups(second)["today:tomorrow"]["ids"] and tid not in groups(second)["timeline:backlog"]["ids"]
    assert conn.execute("SELECT due FROM tasks WHERE id = ?", (tid,)).fetchone()[0] is None       # staged, not applied


def test_the_lists_route_reads_only(conn, cfg, tmp_path, world, owners_day):
    from fastapi.testclient import TestClient
    from factotum.api import create_app
    client = TestClient(create_app(cfg, db_path=str(tmp_path / "t.db")))
    api_conn = client.app.state.conn
    before = (api_conn.total_changes, tray.rev(conn))
    assert client.get("/api/lists").status_code == 200
    assert (api_conn.total_changes, tray.rev(conn)) == before and not api_conn.in_transaction
    q = connect(tmp_path / "t.db")
    q.execute("PRAGMA query_only = ON")
    n = q.total_changes
    lists = views.screen_lists(q, cfg, today=D)
    assert lists == client.get("/api/lists").json() and q.total_changes == n and not q.in_transaction


def _commit_lock(app):
    """The API's commit_lock, as the /api/lists route closes over it."""
    import threading
    ep = next(r.endpoint for r in app.routes if getattr(r, "path", None) == "/api/lists")
    locks = [c.cell_contents for c in ep.__closure__ or () if isinstance(c.cell_contents, type(threading.RLock()))]
    assert len(locks) == 1
    return locks[0]


def test_the_lists_are_read_under_commit_lock(conn, cfg, tmp_path, world, owners_day, monkeypatch):
    """Ruling 11: GET /api/lists and the lists of GET /api/tasks read under commit_lock, alone. On the one shared connection a
    read during another request's tray write would see its rows and bumped revision before the commit; if that write rolled
    back, the page would hold lists of a revision the next good write reuses."""
    import threading
    import time
    from fastapi.testclient import TestClient
    from factotum.api import create_app
    client = TestClient(create_app(cfg, db_path=str(tmp_path / "t.db")))
    lock, api_conn = _commit_lock(client.app), client.app.state.conn
    real, held = views.screen_lists, []
    monkeypatch.setattr(views, "screen_lists", lambda *a, **k: (held.append(lock._is_owned()), real(*a, **k))[1])
    assert client.get("/api/lists").status_code == 200 and client.get("/api/tasks").status_code == 200
    assert held == [True, True] and not lock._is_owned()
    # another request's tray write, half done on the shared connection, then rolled back: the lists never show its revision
    rev = client.get("/api/lists").json()["rev"]
    started, done = threading.Event(), threading.Event()

    def writer():
        with lock:
            tray.write(api_conn, [{"put": "1:due", "entry": {"task_id": 1, "op": "set", "fields": {"due": _iso(9)}, "label": "due"}}], "page")
            started.set()
            time.sleep(0.3)
            api_conn.rollback()
        done.set()
    t = threading.Thread(target=writer)
    t.start()
    assert started.wait(5)
    got = client.get("/api/lists").json()["rev"], client.get("/api/tasks").json()["lists"]["rev"]
    t.join(5)
    assert done.is_set() and got == (rev, rev)


def test_a_firm_overdue_task_waiting_on_someone_stays_on_the_screen(conn, cfg, world):
    """Review Focus 2: a firm-dated task that waits on a person, or on another open task, stays in its group under Ready
    now as well as All (the page's readyRow; the views leave it out and count it, Task 5)."""
    from factotum import relations
    person = mk(conn, "firm overdue, waits on a person", due=_iso(-2), hard=1, waiting_on="Dana Lee")
    on_task = mk(conn, "firm overdue, waits on a task", due=_iso(-3), hard=1)
    relations.add(conn, on_task, world["soft_day15"], "waits_on", None, "ui", None, at="2026-11-15T08:00:00+00:00")
    conn.commit()
    lists = views.screen_lists(conn, cfg, today=D)
    for lv in ("all", "ready"):
        g = groups(lists, lv)
        assert world["firm_tomorrow_waiting"] in g["today:tomorrow"]["ids"], lv
        assert {person, on_task} <= set(g["today:overdue"]["ids"]) and {person, on_task} <= set(g["timeline:overdue"]["ids"]), lv
    assert {person, on_task, world["firm_tomorrow_waiting"]} <= set(lists["ready"])
    assert world["waiting_child"] not in lists["ready"]


def test_tasks_and_lists_answer_the_same(world_client):
    client, w = world_client
    a = client.get("/api/tasks", params={"status": "open"}).json()["lists"]
    assert a == client.get("/api/lists").json() and a == client.get("/api/tasks").json()["lists"]
    assert "lists" not in client.get("/api/tasks", params={"status": "all"}).json()
    project = client.get("/api/tasks").json()["tasks"][0]["project"]
    assert "lists" not in client.get("/api/tasks", params={"project": project}).json()


def test_tasks_answers_what_it_answered_plus_lists(world_client, monkeypatch):
    """GET /api/tasks answers every field it answered before, byte for byte; `lists` is the one field added."""
    client, w = world_client
    with_lists = client.get("/api/tasks", params={"status": "open"}).json()
    monkeypatch.setattr(views, "screen_lists", lambda *a, **k: None)          # what the route answered before Task 4
    without = client.get("/api/tasks", params={"status": "open"}).json()
    assert with_lists.pop("lists") and "lists" not in without          # no lists: the key is left out (Ruling 18)
    assert json.dumps(with_lists) == json.dumps(without)
    assert list(with_lists) == ["today", "tasks", "neighbours", "projects", "top_cap"]


def test_a_past_reminder_still_counts_as_starting_soon(conn, cfg):
    """app.js:2221 counts a reminder whose day has passed (`daysTo(...) <= 1`), kept as it was; one two days ahead does not."""
    past, ahead = mk(conn, "undated, reminder three days ago"), mk(conn, "undated, reminder in two days")
    for tid, n in ((past, -3), (ahead, 2)):
        conn.execute("INSERT INTO reminders (task_id, fire_at, label, status, created_at) VALUES (?, ?, 'reminder', 'pending', ?)",
                     (tid, f"{_iso(n)}T09:00", "2026-11-01T08:00:00+00:00"))
    conn.commit()
    assert groups(views.screen_lists(conn, cfg, today=D))["today:starting"]["ids"] == [past]


def test_a_task_that_waits_with_a_firm_date_is_not_pulled(conn, cfg):
    """app.js arrangeToday: a task that frees a firm-dated one is pulled in front of it, unless it waits itself and has a
    firm date of its own. Here the last task frees both (the first through the chain) and is pulled in front of the first;
    the middle one frees the first too but waits with a firm date, so it stays in Rest of the week."""
    from factotum import relations
    first = mk(conn, "firm tomorrow, waits on the next", due=_iso(1), hard=1)
    middle = mk(conn, "firm day five, waits on the last", due=_iso(5), hard=1)
    last = mk(conn, "undated, frees the middle one")
    for a, b in ((first, middle), (middle, last)):
        relations.add(conn, a, b, "waits_on", None, "ui", None, at="2026-11-15T08:00:00+00:00")
    conn.commit()
    g = groups(views.screen_lists(conn, cfg, today=D))
    assert g["today:tomorrow"]["ids"] == [last, first] and g["today:tomorrow"]["pulled"] == {str(last): first}
    assert g["today:tomorrow"]["under"] == []                       # the first waits on the middle one, not on the last
    assert g["today:week"] == dict(g["today:week"], ids=[middle], under=[], pulled={})


def test_two_tasks_that_wait_on_each_other_are_both_drawn(conn, cfg):
    """app.js nestWaiting's second walk: rows of a loop, which no root reaches, are drawn where they stand, the one it
    waits on under the first (a loop in the data must never make rows vanish from the screen)."""
    from factotum import relations
    a, b = mk(conn, "waits on b", due=_iso(3)), mk(conn, "waits on a", due=_iso(3))
    relations.add(conn, a, b, "waits_on", None, "ui", None, at="2026-11-15T08:00:00+00:00")
    relations.add(conn, b, a, "waits_on", None, "ui", None, at="2026-11-15T08:00:00+00:00")
    conn.commit()
    week = groups(views.screen_lists(conn, cfg, today=D))["today:week"]
    assert week["ids"] == [a, b] and week["under"] == [b]


def test_a_staged_change_rescores_its_row_but_keeps_its_place(conn, cfg):
    """Ruling 16 (amends planner's call 2 for the screen): every open row is still scored after the tray is laid over (the
    row's `score` is as applied), but a group ordered by score (here the backlog) orders by the score as stored until
    Apply, so a staged "who" does not move the row under the next tap."""
    from factotum import relations
    a, b = mk(conn, "undated a"), mk(conn, "undated b")
    conn.commit()
    lists = views.screen_lists(conn, cfg, today=D, keep_rows=True)
    assert groups(lists)["timeline:backlog"]["ids"] == [a, b] and lists["rows"][a]["score"] == lists["rows"][b]["score"]
    tray.write(conn, [{"put": f"{b}:edit-who", "entry": {"task_id": b, "op": "set", "fields": {"counterpart": "Dana Lee"}, "label": "who"}}], "page")
    conn.commit()
    lists = views.screen_lists(conn, cfg, today=D, keep_rows=True)
    row = lists["rows"][b]
    assert row["counterpart"] == "Dana Lee" and row["score"] == relations.score_one(row, D, cfg)[0] != lists["rows"][a]["score"]
    assert row["score"] > lists["rows"][a]["score"] and groups(lists)["timeline:backlog"]["ids"] == [a, b]       # owed, yet in place
    assert conn.execute("SELECT counterpart FROM tasks WHERE id = ?", (b,)).fetchone()[0] is None
    # the named views re-score as applied: the voice's most important puts the owed one first (do not make them agree)
    assert views.run(conn, cfg, "most_important", {}, today=D)["keys"][:2] == [f"t:{b}", f"t:{a}"]


def _apply(conn, tid: int, key: str, fields: dict) -> None:
    """What an Apply leaves: the field written, the tray row gone."""
    conn.execute(f"UPDATE tasks SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?", (*fields.values(), tid))
    tray.write(conn, [{"del": key}], "page")
    conn.commit()


def test_a_staged_effort_does_not_reorder_due_today(conn, cfg):
    """The page review's first measurement: three firm rows due today of a low-weight project, effort XS staged on the
    third (a quick win, +5): the screen keeps [1, 2, 3]; the voice's view puts the third first; after Apply the screen does."""
    ids = [mk(conn, f"due today {n}", project="FAMAIL", due=_iso(0), hard=1) for n in (1, 2, 3)]
    conn.commit()
    assert groups(views.screen_lists(conn, cfg, today=D))["today:today"]["ids"] == ids
    c = ids[2]
    tray.write(conn, [{"put": f"{c}:edit-effort", "entry": {"task_id": c, "op": "set", "fields": {"effort": "XS"}, "label": "effort"}}], "page")
    conn.commit()
    lists = views.screen_lists(conn, cfg, today=D, keep_rows=True)
    assert lists["rows"][c]["effort"] == "XS" and lists["rows"][c]["score"] > lists["rows"][ids[0]]["score"]
    assert groups(lists)["today:today"]["ids"] == ids and groups(lists)["timeline:today"]["ids"] == ids
    assert views.run(conn, cfg, "most_important", {}, today=D)["keys"] == [f"t:{c}", f"t:{ids[0]}", f"t:{ids[1]}"]
    assert views.run(conn, cfg, "due", {"window": {"key": "today", "start": D.isoformat(), "end": D.isoformat(), "starts_today": True}},
                     today=D)["keys"] == [f"t:{i}" for i in ids]          # the due view orders by date: unchanged
    _apply(conn, c, f"{c}:edit-effort", {"effort": "XS"})
    assert groups(views.screen_lists(conn, cfg, today=D))["today:today"]["ids"] == [c, ids[0], ids[1]]


def test_a_staged_pin_does_not_move_its_row_inside_overdue(conn, cfg):
    """S2 reads the Top rank as stored: a staged Pin leaves the row where it is in Overdue (both tabs) until Apply, then it
    is first; the voice's views and lists.top (the rail's order) take the staged Pin at once."""
    ids = [mk(conn, f"firm overdue {n}", project="FAMAIL", due=_iso(-n), hard=1) for n in (3, 2, 1)]
    conn.commit()
    before = groups(views.screen_lists(conn, cfg, today=D))
    assert before["today:overdue"]["ids"] == ids == before["timeline:overdue"]["ids"]          # all score 100: by date
    c = ids[2]
    tray.write(conn, [{"put": f"{c}:top", "entry": {"task_id": c, "op": "pin_top", "fields": {}, "label": "pin to top"}}], "page")
    conn.commit()
    lists = views.screen_lists(conn, cfg, today=D, keep_rows=True)
    assert lists["rows"][c]["top_rank"] == 99 and lists["top"] == [c]
    assert groups(lists)["today:overdue"]["ids"] == ids and groups(lists)["timeline:overdue"]["ids"] == ids
    assert views.run(conn, cfg, "overdue", {}, today=D)["keys"][0] == f"t:{c}"
    assert views.run(conn, cfg, "most_important", {}, today=D)["keys"][0] == f"t:{c}"
    _apply(conn, c, f"{c}:top", {"top_rank": 1})
    after = groups(views.screen_lists(conn, cfg, today=D))
    assert after["today:overdue"]["ids"] == [c, ids[0], ids[1]] == after["timeline:overdue"]["ids"]
    # a staged Unpin of a ranked row: still first until Apply
    tray.write(conn, [{"put": f"{c}:top", "entry": {"task_id": c, "op": "unpin", "fields": {}, "label": "unpin"}}], "page")
    conn.commit()
    assert groups(views.screen_lists(conn, cfg, today=D))["today:overdue"]["ids"] == [c, ids[0], ids[1]]


def test_a_row_moved_into_a_group_takes_its_place_by_its_stored_score_and_rank(conn, cfg):
    """A staged date moves a row INTO Due today (membership follows the tray); inside the group it is placed by its stored
    score and stored Top rank: an undated row (stored score low) goes after the firm rows due today, an undated row whose
    stored rank is Top goes first."""
    firm = [mk(conn, f"due today {n}", project="FAMAIL", due=_iso(0), hard=1) for n in (1, 2)]
    plain, ranked = mk(conn, "undated, staged to today"), mk(conn, "undated Top, staged to today", top_rank=1)
    conn.commit()
    for tid in (plain, ranked):
        tray.write(conn, [{"put": f"{tid}:due", "entry": {"task_id": tid, "op": "set", "fields": {"due": _iso(0), "hard": 1}, "label": "due"}}], "page")
    conn.commit()
    lists = views.screen_lists(conn, cfg, today=D, keep_rows=True)
    assert groups(lists)["today:today"]["ids"] == [ranked, *firm, plain]
    assert lists["rows"][plain]["score"] >= lists["rows"][firm[0]]["score"]          # as applied it scores with them
    assert plain not in groups(lists)["timeline:backlog"]["ids"]


def test_a_staged_project_moves_a_row_only_by_group(conn, cfg):
    """A staged project: one of high weight raises the score as applied but the row keeps its place in the backlog; one
    that never fades makes the row long-term after the overlay (planner's call 3), so it changes GROUP to Undated ·
    long-term, placed there by date order (undated: by id)."""
    a, b, c = mk(conn, "undated a", project="FAMAIL"), mk(conn, "undated b", project="FAMAIL"), mk(conn, "undated c", project="FAMAIL")
    lt = mk(conn, "long-term already", longterm=1)
    conn.commit()
    assert groups(views.screen_lists(conn, cfg, today=D))["timeline:backlog"]["ids"] == [a, b, c]
    tray.write(conn, [{"put": f"{c}:edit-project", "entry": {"task_id": c, "op": "set", "fields": {"project": "COMPE 510"}, "label": "project"}}], "page")
    conn.commit()
    lists = views.screen_lists(conn, cfg, today=D, keep_rows=True)
    assert lists["rows"][c]["score"] > lists["rows"][a]["score"] and groups(lists)["timeline:backlog"]["ids"] == [a, b, c]
    tray.write(conn, [{"put": f"{a}:edit-project", "entry": {"task_id": a, "op": "set", "fields": {"project": "BDA M.S."}, "label": "project"}}], "page")
    conn.commit()
    g = groups(views.screen_lists(conn, cfg, today=D))
    assert g["timeline:backlog"]["ids"] == [b, c] and g["timeline:longterm"]["ids"] == [a, lt]


def test_given_entries_are_laid_over_instead_of_the_tray(conn, cfg, owners_day):
    tid = mk(conn, "undated")
    conn.commit()
    staged = [(f"{tid}:due", {"task_id": tid, "op": "set", "fields": {"due": _iso(1)}})]
    lists = views.screen_lists(conn, cfg, today=D, entries=staged)
    assert lists["rev"] is None and groups(lists)["today:tomorrow"]["ids"] == [tid]
    assert tray.rev(conn) == 0 and groups(views.screen_lists(conn, cfg))["timeline:backlog"]["ids"] == [tid]   # no today: the owner's day
    assert views.screen_lists(conn, cfg)["day"] == D.isoformat()
