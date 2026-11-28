"""The planned day, stage 1, Task 2: Today's two new groups ("Planned today", "Planned earlier", design 2026-11-28 §5.4), a
staged `<id>:plan` tray row laid over its task row by `views.overlay`, and the `planned` key on the page's readers (GET
/api/tasks, GET /api/lists, GET /api/tasks/{id}) beside Review's, which Task 1 gave it. With no plans every reader answers
what it answered; a row without a live plan never gains a key. The day is the fixed D; made-up task names only."""
import json
from datetime import timedelta

from factotum import batches, definitions, plans, tray, views
from factotum.db import rows
import test_screen_lists as SL
from screen_helpers import D, world, world_client  # noqa: F401  (pytest fixtures)

TODAY_ORDER = ["today:overdue", "today:today", "today:planned", "today:planned_earlier", "today:tomorrow", "today:starting",
               "today:week"]
PD1 = ("today:planned", "today:planned_earlier")


def _iso(n: int) -> str:
    return (D + timedelta(days=n)).isoformat()


def plan(conn, tid: int, day: str | None, on=D) -> None:
    """The `plan` op applied as of the day `on` (C5 reads that day: a plan for an earlier day is made on that day)."""
    r = batches.apply(conn, [{"op": "plan", "task_id": tid, "fields": {"day": day}}], "ui", on)
    assert r["applied"] == 1, r
    conn.commit()


def stage_plan(conn, tid: int, day) -> None:
    tray.write(conn, [{"put": f"{tid}{plans.SUFFIX}", "entry": {"task_id": tid, "op": "plan", "fields": {"day": day}, "label": "plan"}}],
               "page")
    conn.commit()


def today_ids(lists, lv="all") -> dict[str, list[int]]:
    return {g["key"]: g["ids"] for g in lists["today"][lv]}


def test_planned_today_and_planned_earlier_in_order(conn, cfg):
    earlier_mid, earlier_new, earlier_old = (SL.mk(conn, f"planned earlier {n}") for n in ("mid", "new", "old"))
    now_a, now_b = SL.mk(conn, "planned today a"), SL.mk(conn, "planned today b")
    conn.commit()
    plan(conn, earlier_mid, _iso(-3), on=D - timedelta(days=3))
    plan(conn, earlier_new, _iso(-1), on=D - timedelta(days=1))
    plan(conn, earlier_old, _iso(-5), on=D - timedelta(days=5))
    plan(conn, now_a, _iso(0))
    plan(conn, now_b, _iso(0))
    lists = views.screen_lists(conn, cfg, today=D)
    for lv in ("all", "ready"):
        gs = lists["today"][lv]
        assert [g["key"] for g in gs] == TODAY_ORDER, lv
        by = {g["key"]: g for g in gs}
        assert by["today:planned"]["title"] == "Planned today" and by["today:planned_earlier"]["title"] == "Planned earlier"
        assert by["today:planned"]["cls"] == "" and by["today:planned_earlier"]["cls"] == ""
        assert sorted(by["today:planned"]["ids"]) == sorted([now_a, now_b]), lv
        assert by["today:planned_earlier"]["ids"] == [earlier_old, earlier_mid, earlier_new], lv      # oldest plan first
    assert [g["key"] for g in definitions.GROUPS if g["tab"] == "today"] == TODAY_ORDER
    assert definitions.orders(cfg)["planned"]({"id": 3, "planned": "2026-11-20"}) < definitions.orders(cfg)["planned"]({"id": 1, "planned": "2026-11-21"})


def test_a_row_due_today_or_overdue_is_not_repeated(conn, cfg):
    due_today = SL.mk(conn, "due today, planned today", due=_iso(0))
    firm_over = SL.mk(conn, "firm, overdue, planned earlier", due=_iso(-2), hard=1)
    soft_passed = SL.mk(conn, "soft date passed, planned today", due=_iso(-2))
    conn.commit()
    plan(conn, due_today, _iso(0))
    plan(conn, firm_over, _iso(-3), on=D - timedelta(days=3))
    plan(conn, soft_passed, _iso(0))
    lists = views.screen_lists(conn, cfg, today=D)
    for lv in ("all", "ready"):
        g = today_ids(lists, lv)
        where = lambda tid: [k for k, ids in g.items() if tid in ids]          # noqa: E731
        assert where(due_today) == ["today:today"], lv
        assert where(firm_over) == ["today:overdue"], lv
        assert where(soft_passed) == ["today:planned"], lv
        assert all(ids.count(i) <= 1 for ids in g.values() for i in ids)


def test_later_hides_a_planned_task_from_today(conn, cfg):
    later = SL.mk(conn, "set for later, planned today", snoozed_until=_iso(3))
    earlier = SL.mk(conn, "set for later, planned earlier", snoozed_until=_iso(3))
    conn.commit()
    plan(conn, later, _iso(0))
    plan(conn, earlier, _iso(-1), on=D - timedelta(days=1))
    lists = views.screen_lists(conn, cfg, today=D)
    for lv in ("all", "ready"):
        assert not [k for k, ids in today_ids(lists, lv).items() if later in ids or earlier in ids], lv
        assert {later, earlier} <= set(lists["today"]["later_only"][lv]), lv


def test_a_staged_plan_moves_its_row_and_a_staged_clear_takes_it_out(conn, cfg):
    staged, stored = SL.mk(conn, "staged plan for today"), SL.mk(conn, "stored plan, staged clear")
    conn.commit()
    plan(conn, stored, _iso(0))
    lists = views.screen_lists(conn, cfg, today=D, keep_rows=True)
    assert today_ids(lists)["today:planned"] == [stored]
    assert "planned" not in lists["rows"][staged] and lists["rows"][stored]["planned"] == _iso(0)
    stage_plan(conn, staged, _iso(0))
    stage_plan(conn, stored, None)
    lists = views.screen_lists(conn, cfg, today=D, keep_rows=True)
    assert today_ids(lists)["today:planned"] == [staged]
    assert lists["rows"][staged]["planned"] == _iso(0) and "planned" not in lists["rows"][stored]
    assert plans.of(conn) == {stored: _iso(0)}                                          # staged, not applied
    tray.write(conn, [{"del": f"{staged}{plans.SUFFIX}"}, {"del": f"{stored}{plans.SUFFIX}"}], "page")
    conn.commit()
    lists = views.screen_lists(conn, cfg, today=D, keep_rows=True)                      # the tray rows gone: as stored
    assert today_ids(lists)["today:planned"] == [stored] and "planned" not in lists["rows"][staged]


def test_overlay_lays_a_plan_only_from_a_plan_op_and_an_iso_day():
    rows = [{"id": i, "status": "open", "name": f"made-up {i}"} for i in range(1, 9)]
    rows[1]["planned"] = "2026-11-20"
    rows[6]["planned"] = "2026-11-20"
    e = lambda tid, op, fields: (f"{tid}{plans.SUFFIX}", {"task_id": tid, "op": op, "fields": fields})      # noqa: E731
    entries = [
        e(1, "set", {"day": "2026-11-25"}),             # not the plan op: nothing
        e(2, "plan", {"day": "fri"}),                   # not an ISO day: the stored plan stays
        e(3, "plan", {"day": 5}),                       # not a string: nothing
        e(4, "plan", {"day": "2026-11-25"}),            # laid over
        e(5, "plan", {"day": "٢٠٢٦-11-25"}),          # digits outside ASCII: nothing
        e(7, "plan", {"day": None}),                    # a clear: the stored plan goes
        e(8, "set", {"planned": "2026-11-25"}),         # `planned` is no field a tray row sets
    ]
    out = {v["id"]: v for v in views.overlay(rows, entries, lambda i: None)}
    for i in (1, 3, 5, 6, 8):
        assert "planned" not in out[i], i
    assert out[2]["planned"] == "2026-11-20" and out[4]["planned"] == "2026-11-25" and "planned" not in out[7]
    assert rows[6]["planned"] == "2026-11-20" and "planned" not in rows[3]           # the rows themselves untouched
    plain = views.overlay(rows, [], lambda i: None)
    assert plain == rows and ["planned" in v for v in plain] == ["planned" in r for r in rows]


# --- the readers: with no plans as before; a planned task gains one key ----------------------------------------------------

def _no_plan(monkeypatch):
    """The readers as they were before the planned day, without any of its code: `plans.attach` reads nothing,
    `plans.open_rows` is the plain `SELECT * FROM tasks WHERE status = 'open'` each caller made before (with `task_id`: `AND
    id = ?`; with `ordered`: `ORDER BY COALESCE(due, '9999'), id`), and `definitions.GROUPS` is without PD1's two entries."""
    def open_rows(conn, task_id=None, ordered=False):
        sql, args = "SELECT * FROM tasks WHERE status = 'open'", ()
        if task_id is not None:
            sql, args = sql + " AND id = ?", (task_id,)
        if ordered:
            sql += " ORDER BY COALESCE(due, '9999'), id"
        return rows(conn, sql, args)
    monkeypatch.setattr(plans, "attach", lambda conn, rows_: rows_)
    monkeypatch.setattr(plans, "open_rows", open_rows)
    monkeypatch.setattr(definitions, "GROUPS", tuple(g for g in definitions.GROUPS if g["key"] not in PD1))


def _answers(client, open_id: int, closed_id: int) -> dict:
    """The page's readers and Review's. GET /api/lists' PD1 groups, when it has them, are checked empty and left out."""
    tasks = client.get("/api/tasks", params={"status": "open"}).json()
    tasks.pop("lists", None)
    lists = client.get("/api/lists").json()
    for lv in ("all", "ready"):
        for g in [g for g in lists["today"][lv] if g["key"] in PD1]:
            assert g["ids"] == [] and g["under"] == [] and g["pulled"] == {}, (lv, g["key"])
        lists["today"][lv] = [g for g in lists["today"][lv] if g["key"] not in PD1]
    return {"tasks": tasks, "lists": lists,
            "open": client.get(f"/api/tasks/{open_id}", params={"peek": 1}).json(),
            "closed": client.get(f"/api/tasks/{closed_id}", params={"peek": 1}).json(),
            "review": client.get("/api/review").json(), "pass": client.get("/api/review/pass").json()}


def test_with_no_plans_every_reader_answers_as_before(world_client, monkeypatch):
    """On a database with no plans (the parity world): no answer of GET /api/tasks, GET /api/lists, GET /api/tasks/{id}
    (open and closed), GET /api/review or GET /api/review/pass holds a `planned` key; GET /api/lists holds PD1's two groups,
    empty in both link views; and every answer, those two groups left out, is byte for byte what the same calls answer with
    the planned day's reads replaced by the plain reads of before and GROUPS without PD1 (`_no_plan`: no code of the planned
    day on that side). That the plain side is what the old build answered is held by the frozen parities
    (tests/test_screen_parity.py, tests/test_screen_page.py, tests/test_as_applied_parity.py) and the byte pins
    (tests/test_screen_lists.py::test_tasks_answers_what_it_answered_plus_lists, Review's recordings)."""
    client, w = world_client
    assert client.post("/api/review/pass", json={}).status_code == 200
    now = _answers(client, w["soft_yesterday"], w["closed_done"])
    assert '"planned"' not in json.dumps(now)
    assert all(k in {g["key"] for g in client.get("/api/lists").json()["today"][lv]} for k in PD1 for lv in ("all", "ready"))
    _no_plan(monkeypatch)
    assert not [k for lv in ("all", "ready") for g in client.get("/api/lists").json()["today"][lv] for k in PD1 if g["key"] == k]
    before = _answers(client, w["soft_yesterday"], w["closed_done"])
    assert json.dumps(now) == json.dumps(before)
    assert now["review"]["items"] and now["pass"]["pass"] and now["tasks"]["tasks"]


def _with_plan(x, tid: int, day: str):
    """`x` (a plan-less answer) with each row of task `tid` given `planned` and, where it had one, `fade_at` None."""
    if isinstance(x, list):
        return [_with_plan(y, tid, day) for y in x]
    if not isinstance(x, dict):
        return x
    out = {k: _with_plan(v, tid, day) for k, v in x.items()}
    if out.get("id") == tid and "status" in out and "name" in out:
        out["planned"] = day
        if "fade_at" in out:
            out["fade_at"] = None
    return out


def _rows_of(x, tid: int) -> int:
    if isinstance(x, list):
        return sum(_rows_of(y, tid) for y in x)
    if not isinstance(x, dict):
        return 0
    me = int(x.get("id") == tid and "status" in x and "name" in x)
    return me + sum(_rows_of(v, tid) for v in x.values())


def test_a_planned_task_gains_exactly_one_key_everywhere(world_client, conn, monkeypatch):
    client, w = world_client
    tid, day = w["soft_yesterday"], _iso(2)                 # Review offers it (a soft date passed); a later plan: no group moves
    plan(conn, tid, day)
    assert client.post("/api/review/pass", json={}).status_code == 200
    now = _answers(client, tid, w["closed_done"])
    _no_plan(monkeypatch)
    before = _answers(client, tid, w["closed_done"])
    assert '"planned"' not in json.dumps(before["tasks"]) and "planned" not in before["open"]
    assert now == _with_plan(before, tid, day)
    assert now["open"]["planned"] == day and now["open"]["fade_at"] is None
    for k in ("tasks", "review"):
        assert _rows_of(now[k], tid) >= 1, k                 # the task really is in each answer that lists rows
    assert sum(1 for t in now["tasks"]["tasks"] if "planned" in t) == 1
    assert "planned" not in now["closed"]


def test_a_closed_task_is_not_read_as_planned_and_a_reopen_brings_it_back(world_client, conn):
    """C8: a task with a live plan, then closed (done), keeps its `task_plans` row as a record but is read as planned nowhere:
    no `planned` key in GET /api/tasks?status=all or GET /api/tasks/{id}?peek=1, in no Today group; reopened, the key is back
    and the task is in Planned today again."""
    client, w = world_client
    tid = w["filler_20"]
    plan(conn, tid, _iso(0))

    def read():
        every = {t["id"]: t for t in client.get("/api/tasks", params={"status": "all"}).json()["tasks"]}
        one = client.get(f"/api/tasks/{tid}", params={"peek": 1}).json()
        lists = client.get("/api/lists").json()
        today = {k for lv in ("all", "ready") for g in lists["today"][lv] for k in [g["key"]] if tid in g["ids"]}
        return every[tid], one, today | ({"later"} if tid in lists["today"]["later_only"]["all"] else set())
    row, one, where = read()
    assert row["planned"] == one["planned"] == _iso(0) and where == {"today:planned"}
    r = batches.apply(conn, [{"op": "done", "task_id": tid}], "ui", D)
    assert r["applied"] == 1
    conn.commit()
    row, one, where = read()
    assert row["status"] == one["status"] == "done"
    assert "planned" not in row and "planned" not in one and where == set()
    assert conn.execute("SELECT day FROM task_plans WHERE task_id = ?", (tid,)).fetchone()[0] == _iso(0)     # kept as a record
    r = batches.apply(conn, [{"op": "reopen", "task_id": tid}], "ui", D)
    assert r["applied"] == 1
    conn.commit()
    row, one, where = read()
    assert row["status"] == "open" and row["planned"] == one["planned"] == _iso(0) and where == {"today:planned"}
