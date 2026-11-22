"""The screen's groups in Python (`views.screen_lists`, served as `lists` by GET /api/tasks) are the page's own grouping
(`todayGroups`, `timelineGroups`, `arrangeToday`, `nestWaiting`, `readyRow`, `topList` in factotum/web/app.js) frozen at
db5dfbc in tests/js/screen_db5dfbc.js, run in node over what GET /api/tasks and GET /api/tray answer on the fixture world.

The only differences allowed are the design's S1 and S2 (docs/superpowers/specs/2026-11-22-assistant-design.md §5.8):
S1 "Timeline's Overdue holds firm dates only; a new group, "Soft dates passed", follows it."
S2 "Rows inside Today's Overdue, Due today and Due tomorrow, and Timeline's Overdue, are in Top-then-score order."
With S2 switched off (`definitions.URGENT_ORDER = "due"`) every other group is the old page's, row for row and in order;
with it on, membership is exact and the four urgent groups follow the switch's order."""
import json
import shutil

import pytest

from factotum import definitions
from screen_helpers import page_input, run_old, world, world_client  # noqa: F401  (pytest fixtures)

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")

LVS = ("all", "ready")
URGENT = ("today:overdue", "today:today", "today:tomorrow", "timeline:overdue")
S1 = ("timeline:overdue", "timeline:slipped")

# For each link view: the old page's Today groups (with and without Later rows), Timeline's groups, the Ready rows and the
# Top list, each row as [id, under]; and every open row as view() draws it (top_rank, due, hard).
OLD_BODY = f"""
const LVS = {json.dumps(LVS)}, out = {{lv: {{}}, rows: {{}}}};
const g = gs => gs.map(x => ({{key: x.key, title: x.title, cls: x.cls || '', rows: x.rows.map(r => [r.id, !!r.under])}}));
for (const lv of LVS) {{
  linkView = lv;
  out.lv[lv] = {{today: g(todayGroups(lv).groups), todayLater: g(todayGroups(lv, true).groups), timeline: g(timelineGroups())}};
}}
linkView = 'all';
out.ready = openOnes().filter(readyRow).map(x => x.id);
out.top = topList().map(x => x.id);
for (const t of data.tasks) {{ const v = view(t); out.rows[t.id] = {{top_rank: v.top_rank || null, due: v.due || null, hard: v.hard ? 1 : 0, status: v.status}}; }}
console.log(JSON.stringify(out));
"""


def _both(client):
    data, entries = page_input(client)
    assert "lists" in data, "GET /api/tasks?status=open answers no lists"
    return data, run_old(data, entries, OLD_BODY)


def _old_groups(old, lv) -> dict:
    return {x["key"]: x for x in old["lv"][lv]["today"] + old["lv"][lv]["timeline"]}


def _new_groups(lists, lv) -> dict:
    return {x["key"]: x for x in lists["today"][lv] + lists["timeline"][lv]}


def _ids(g) -> list[int]:
    return [i for i, _ in g["rows"]]


def _under(g) -> set[int]:
    return {i for i, u in g["rows"] if u}


def _check_s1(old, new, rows):
    hard = lambda i: bool(rows[str(i)]["hard"])                                   # noqa: E731
    o = _ids(old["timeline:overdue"])
    assert set(new["timeline:overdue"]["ids"]) == {i for i in o if hard(i)}
    assert set(new["timeline:slipped"]["ids"]) == {i for i in o if not hard(i)}
    assert new["timeline:overdue"]["under"] == [] and new["timeline:slipped"]["under"] == []
    return [i for i in o if hard(i)]


@needs_node
def test_screen_lists_equal_the_old_page_but_s1_with_s2_off(world_client, monkeypatch):
    monkeypatch.setattr(definitions, "URGENT_ORDER", "due")
    client, w = world_client
    data, old = _both(client)
    lists = data["lists"]
    for lv in LVS:
        og, ng = _old_groups(old, lv), _new_groups(lists, lv)
        assert set(ng) - set(S1) == set(og) - set(S1) and "timeline:slipped" in ng and "timeline:slipped" not in og
        for k in og:
            if k in S1:
                continue
            assert ng[k]["ids"] == _ids(og[k]), (lv, k)
            assert set(ng[k]["under"]) == _under(og[k]), (lv, k)
            assert ng[k]["title"] == og[k]["title"] and ng[k]["cls"] == og[k]["cls"], (lv, k)
        # S1: the old Overdue's firm rows, in the old order; its soft rows are "Soft dates passed"
        assert ng["timeline:overdue"]["ids"] == _check_s1(og, ng, old["rows"]), lv
        assert ng["timeline:overdue"]["title"] == og["timeline:overdue"]["title"]
        assert ng["timeline:slipped"]["ids"], lv
    assert [g["key"] for g in lists["today"]["all"]] == [k for k in _old_groups(old, "all") if k.startswith("today:")]


@needs_node
def test_s2_orders_the_four_urgent_groups_top_then_score(world_client):
    client, w = world_client
    data, old = _both(client)
    lists = data["lists"]
    score = {t["id"]: t["score"] for t in data["tasks"]}
    key = definitions.ORDERS[definitions.URGENT_ORDER]
    drawn = lambda i: dict(old["rows"][str(i)], id=i, score=score[i])          # noqa: E731
    for lv in LVS:
        og, ng = _old_groups(old, lv), _new_groups(lists, lv)
        for k in og:
            if k in S1:
                continue
            assert set(ng[k]["ids"]) == set(_ids(og[k])) and len(ng[k]["ids"]) == len(_ids(og[k])), (lv, k)
            assert set(ng[k]["under"]) == _under(og[k]), (lv, k)
            if k not in URGENT:
                assert ng[k]["ids"] == _ids(og[k]), (lv, k)
        _check_s1(og, ng, old["rows"])
        for k in URGENT:
            arranged = set(ng[k]["under"]) | {int(i) for i in ng[k]["pulled"]}
            rest = [i for i in ng[k]["ids"] if i not in arranged]
            assert rest == sorted(rest, key=lambda i: key(drawn(i))), (lv, k)
        assert ng["today:overdue"]["ids"][0] == w["firm_old_top"] and ng["timeline:overdue"]["ids"][0] == w["firm_old_top"]
        assert ng["today:tomorrow"]["ids"][0] == w["staged_pin"]
    assert definitions.URGENT_ORDER == "important"


@needs_node
def test_later_only_ready_and_top_equal_the_old_page(world_client):
    client, w = world_client
    data, old = _both(client)
    lists = data["lists"]
    for lv in LVS:
        with_later = {i for g in old["lv"][lv]["todayLater"] for i in _ids(g)}
        without = {i for g in old["lv"][lv]["today"] for i in _ids(g)}
        assert lists["today"]["later_only"][lv] == sorted(with_later - without), lv
    assert lists["today"]["later_only"]["all"]
    assert lists["ready"] == old["ready"]
    assert lists["top"] == old["top"] and lists["top"]
    assert lists["open"] == sum(1 for r in old["rows"].values() if r["status"] == "open")


@needs_node
def test_the_world_reaches_every_group(world_client):
    client, w = world_client
    data, old = _both(client)
    lists = data["lists"]
    ng = _new_groups(lists, "all")
    assert [g["key"] for g in definitions.GROUPS] == [g["key"] for g in lists["today"]["all"] + lists["timeline"]["all"]]
    for g in definitions.GROUPS:
        assert ng[g["key"]]["ids"], g["key"]
    tomorrow = ng["today:tomorrow"]
    assert tomorrow["ids"].index(w["puller"]) == tomorrow["ids"].index(w["firm_needed"]) - 1
    assert w["firm_needed"] in tomorrow["under"] and tomorrow["pulled"] == {str(w["puller"]): w["firm_needed"]}
    # The old page pulls `undated_parent` into Rest of the week (it frees a firm-dated task) and draws its waiting child under it.
    week = ng["today:week"]
    assert week["ids"].index(w["undated_parent"]) == week["ids"].index(w["firm_waiting_child"]) - 1
    assert w["firm_waiting_child"] in week["under"] and week["pulled"] == {str(w["undated_parent"]): w["firm_waiting_child"]}
    every = {i for lv in LVS for g in lists["today"][lv] + lists["timeline"][lv] for i in g["ids"]}
    for case in ("staged_done", "staged_drop", "staged_merge"):
        assert w[case] not in every, case
    for g in lists["today"]["ready"] + lists["timeline"]["ready"]:
        assert w["waiting_child"] not in g["ids"], g["key"]


@needs_node
def test_recently_added_keeps_the_old_order_for_rows_made_together(conn, cfg, tmp_path, monkeypatch):
    """Found on a copy of a real database, not in the world: tasks a recording makes share one created_at stamp, and the
    page's stable sort kept them in its own order (due, then id), not by id. "Recently added" must keep that order."""
    from datetime import datetime
    from fastapi.testclient import TestClient
    from factotum import reminders
    from factotum.api import create_app
    from factotum.db import upsert_task
    from screen_helpers import D
    monkeypatch.setattr(reminders, "local_now", lambda c: datetime(D.year, D.month, D.day, 9, 0))
    stamp = "2026-11-20T15:28:37+00:00"
    for name, due in (("made together, no date", None), ("made together, due later", "2026-12-20"),
                      ("made together, due sooner", "2026-11-30"), ("made alone, newer", None)):
        upsert_task(conn, dict(name=name, project="COMPE 510", status="open", hard=0, mentions=1, due=due, last_mention_at="2026-11-20",
                               created_at="2026-11-21T08:00:00+00:00" if "alone" in name else stamp, edited_at=stamp))
    conn.commit()
    client = TestClient(create_app(cfg, db_path=str(tmp_path / "t.db")))
    data, entries = page_input(client)
    old = run_old(data, entries, OLD_BODY)
    for lv in LVS:
        assert _new_groups(data["lists"], lv)["timeline:recent"]["ids"] == _ids(_old_groups(old, lv)["timeline:recent"]) == [4, 3, 2, 1]
