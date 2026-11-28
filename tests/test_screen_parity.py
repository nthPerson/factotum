"""The screen's groups in Python (`views.screen_lists`, served as `lists` by GET /api/tasks) are the page's own grouping
(`todayGroups`, `timelineGroups`, `arrangeToday`, `nestWaiting`, `readyRow`, `topList` in factotum/web/app.js) frozen at
db5dfbc in tests/js/screen_db5dfbc.js, run in node over what GET /api/tasks and GET /api/tray answer on the fixture world.

The only differences allowed are the design's S1 and S2 (docs/superpowers/specs/2026-11-22-assistant-design.md §5.8):
S1 "Timeline's Overdue holds firm dates only; a new group, "Soft dates passed", follows it."
S2 "Rows inside Today's Overdue, Due today and Due tomorrow, and Timeline's Overdue, are in Top-then-score order."
With S2 switched off (`definitions.URGENT_ORDER = "due"`) every other group is the old page's, row for row and in order;
with it on, membership is exact and the four urgent groups follow the switch's order. PD1 (the planned day, stage 1, design
docs/superpowers/specs/2026-11-28-calendar-and-planned-day-design.md §5.4) is declared below: Today's "Planned today" and
"Planned earlier", which the frozen page never drew, empty on every world here (none holds a plan)."""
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
# PD1 (the planned day, stage 1, design §5.4): two Today groups the frozen page never drew; on a world with no plans both are
# empty for every link view, and every other group is the frozen page's
PD1 = ("today:planned", "today:planned_earlier")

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


def _check_s1(old, new, rows, cfg=None):
    """S1: the new Overdue holds the old Overdue's firm rows; "Soft dates passed" its soft rows, due newest first (the
    planner's call 11, `ORDERS["slipped"]` over the rows as the old view draws them), drawn plain. Returns the firm rows
    in the old order."""
    hard = lambda i: bool(rows[str(i)]["hard"])                                   # noqa: E731
    o = _ids(old["timeline:overdue"])
    assert set(new["timeline:overdue"]["ids"]) == {i for i in o if hard(i)}
    soft = [i for i in o if not hard(i)]
    assert new["timeline:slipped"]["ids"] == sorted(soft, key=lambda i: definitions.orders(cfg)["slipped"](dict(rows[str(i)], id=i)))
    assert new["timeline:slipped"]["cls"] == "" and new["timeline:slipped"]["title"] == "Soft dates passed"
    assert new["timeline:overdue"]["under"] == [] and new["timeline:slipped"]["under"] == []
    return [i for i in o if hard(i)]


def _parity(data, old, s2: bool, cfg=None) -> None:
    """Every group, `later_only`, `ready` and `top` against the old page: with S2 off every group but S1's in the old
    order; with it on, membership exact and the four urgent groups, less the arrangement's rows, in the switch's order."""
    score = {t["id"]: t["score"] for t in data["tasks"]}
    rank = {t["id"]: t.get("top_rank") for t in data["tasks"]}                # Ruling 16: score and Top rank as stored
    key = definitions.orders(cfg)[definitions.URGENT_ORDER]                   # "by due" where the world's owner is
    drawn = lambda i: dict(old["rows"][str(i)], id=i, score=score[i], top_rank=rank[i])          # noqa: E731
    lists = data["lists"]
    for lv in LVS:
        og, ng = _old_groups(old, lv), _new_groups(lists, lv)
        assert set(ng) - set(S1) - set(PD1) == set(og) - set(S1), lv
        for k in PD1:
            assert ng[k]["ids"] == [], (lv, k)
        for k in og:
            if k in S1:
                continue
            assert set(ng[k]["under"]) == _under(og[k]), (lv, k)
            assert ng[k]["title"] == og[k]["title"] and ng[k]["cls"] == og[k]["cls"], (lv, k)
            if s2 and k in URGENT:
                assert sorted(ng[k]["ids"]) == sorted(_ids(og[k])), (lv, k)
            else:
                assert ng[k]["ids"] == _ids(og[k]), (lv, k)
        firm = _check_s1(og, ng, old["rows"], cfg)
        if not s2:
            assert ng["timeline:overdue"]["ids"] == firm, lv
        else:
            for k in URGENT:
                arranged = set(ng[k]["under"]) | {int(i) for i in ng[k]["pulled"]}
                rest = [i for i in ng[k]["ids"] if i not in arranged]
                assert rest == sorted(rest, key=lambda i: key(drawn(i))), (lv, k)
        with_later = {i for g in old["lv"][lv]["todayLater"] for i in _ids(g)}
        assert lists["today"]["later_only"][lv] == sorted(with_later - {i for g in old["lv"][lv]["today"] for i in _ids(g)}), lv
    assert lists["ready"] == old["ready"] and lists["top"] == old["top"]


@needs_node
def test_screen_lists_equal_the_old_page_but_s1_with_s2_off(world_client, monkeypatch):
    monkeypatch.setattr(definitions, "URGENT_ORDER", "due")
    client, w = world_client
    data, old = _both(client)
    lists = data["lists"]
    for lv in LVS:
        og, ng = _old_groups(old, lv), _new_groups(lists, lv)
        assert set(ng) - set(S1) - set(PD1) == set(og) - set(S1) and "timeline:slipped" in ng and "timeline:slipped" not in og
        assert all(ng[k]["ids"] == [] and k not in og for k in PD1), lv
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
    assert [g["key"] for g in lists["today"]["all"] if g["key"] not in PD1] == [k for k in _old_groups(old, "all") if k.startswith("today:")]


@needs_node
def test_s2_orders_the_four_urgent_groups_top_then_score(world_client):
    client, w = world_client
    data, old = _both(client)
    lists = data["lists"]
    score = {t["id"]: t["score"] for t in data["tasks"]}
    rank = {t["id"]: t.get("top_rank") for t in data["tasks"]}                # Ruling 16: score and Top rank as stored
    key = definitions.ORDERS[definitions.URGENT_ORDER]
    drawn = lambda i: dict(old["rows"][str(i)], id=i, score=score[i], top_rank=rank[i])          # noqa: E731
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
        # a staged Pin does not lift its row inside the group before Apply (Ruling 16); the rail's order takes it at once
        tomorrow = ng["today:tomorrow"]["ids"]
        assert w["staged_pin"] in tomorrow and tomorrow[0] != w["staged_pin"] and w["staged_pin"] in lists["top"]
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
        if g["key"] in PD1:
            continue
        assert ng[g["key"]]["ids"], g["key"]
    for k in PD1:                                     # PD1: the world holds no plan, so both are there and empty
        assert ng[k]["ids"] == [] and _new_groups(lists, "ready")[k]["ids"] == [], k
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


# --- a small world of its own: the cases the main world (Task 3's) does not hold, kept apart so its counts stay as they are

def g_all(data) -> dict:
    return _new_groups(data["lists"], "all")


def _edge_world(conn, cfg) -> dict[str, int]:
    from factotum import relations, tray
    from factotum.db import upsert_task
    from screen_helpers import D, _projects
    from datetime import timedelta
    P = _projects(cfg)
    ids: dict[str, int] = {}
    iso = lambda n: (D + timedelta(days=n)).isoformat()          # noqa: E731

    def add(case, *, due=None, hard=0, project=None, created="2026-10-01T08:00:00+00:00", **kw):
        n = len(ids) + 1
        stamp = created if created != "2026-10-01T08:00:00+00:00" else f"2026-10-01T{8 + n // 60:02d}:{n % 60:02d}:00+00:00"
        ids[case] = upsert_task(conn, dict(name=case.replace("_", " ").capitalize(), project=project or P["plain"], status="open",
                                           hard=hard, mentions=kw.pop("mentions", 1), created_at=stamp, edited_at=stamp,
                                           last_mention_at="2026-11-20", due=iso(due) if isinstance(due, int) else due, **kw))

    def waits(a, b):
        relations.add(conn, ids[a], ids[b], "waits_on", None, "ui", None, at="2026-11-15T08:00:00+00:00")

    # S2 in both Overdue groups: the oldest date is not the pinned one (overdue scores cap at 100, so the pin decides)
    add("overdue_oldest_plain", due=-10, hard=1)
    add("overdue_newer_heavy", due=-2, hard=1, project=P["heavy"], mentions=5)
    add("overdue_newest_pinned", due=-1, hard=1, top_rank=1)
    # "Soft dates passed": due newest first, ids in another order
    add("slipped_six", due=-6)
    add("slipped_one", due=-1)
    add("slipped_three", due=-3)
    # a Later that carries a time (Ruling 5): today's keeps the task aside all today; yesterday's does not; a date alone of today does not
    add("later_until_three_today", due=0, snoozed_until=f"{iso(0)}T15:00")
    add("later_until_three_yesterday", due=0, snoozed_until=f"{iso(-1)}T15:00")
    add("later_until_today", due=0, snoozed_until=iso(0))
    # the pull: a task already in the firm task's group, one in an earlier group, and two pullers in front of one firm task
    # (drawn in due order; the firm task under the first it waits on in id order, as the page draws it)
    add("firm_tomorrow_a", due=1, hard=1)
    add("frees_a_same_group", due=1)
    waits("firm_tomorrow_a", "frees_a_same_group")
    add("firm_tomorrow_b", due=1, hard=1)
    add("frees_b_from_today", due=0)
    waits("firm_tomorrow_b", "frees_b_from_today")
    add("firm_tomorrow_c", due=1, hard=1)
    add("frees_c_second", due=5)
    add("frees_c_first", due=3)
    waits("firm_tomorrow_c", "frees_c_first")
    waits("firm_tomorrow_c", "frees_c_second")
    # never pulled: a step of a firm-dated goal (needed_by via "goal"), and the one task that frees a firm task set for Later
    # (that task is in no group of Today's, so the task that frees it stays where it is; with Later kept, it is pulled)
    add("firm_goal", due=1, hard=1)
    add("step_of_the_goal", due=4)
    relations.add(conn, ids["step_of_the_goal"], ids["firm_goal"], "part_of", None, "ui", None, at="2026-11-15T08:00:00+00:00")
    add("firm_set_for_later", due=1, hard=1, snoozed_until=iso(3))
    add("frees_the_later_one", due=3)
    waits("firm_set_for_later", "frees_the_later_one")
    # two children under one parent, drawn in their order
    add("parent", due=4)
    add("child_two", due=4, created="2026-10-02T08:00:00+00:00")
    add("child_one", due=4, created="2026-10-02T09:00:00+00:00")
    waits("child_two", "parent")
    waits("child_one", "parent")
    # two staged pins, both rank 99: the page keeps its own order (due, then id), not the id
    add("pinned_later_date", due=6)
    add("pinned_sooner_date", due=2)
    # dues with a time and an offset (S6): the owner's day of the instant, as the page in his zone reads it
    add("offset_due_today", due=f"{iso(1)}T07:59:00.000+00:00")             # 11:59 pm today where the owner is
    add("offset_overdue_firm", due=f"{iso(0)}T07:00:00Z", hard=1)          # 11 pm yesterday there: Overdue, firm
    add("offset_day_seven", due=f"{iso(8)}T06:30:00+00:00")                 # 10:30 pm on day 7 there, written on day 8
    add("offset_west_today", due=f"{iso(0)}T23:59:00.000-07:00")           # 10:59 pm today there, written with another offset
    # a snoozed reminder (Starting soon reads pending and snoozed ones)
    add("snoozed_reminder")
    conn.execute("INSERT INTO reminders (task_id, fire_at, label, status, created_at) VALUES (?, ?, 'reminder', 'snoozed', ?)",
                 (ids["snoozed_reminder"], f"{iso(0)}T10:00", "2026-11-20T08:00:00+00:00"))
    tray.write(conn, [{"put": f"{ids[c]}:top", "entry": {"task_id": ids[c], "op": "pin_top", "fields": {}, "label": "pin to top"}}
                      for c in ("pinned_later_date", "pinned_sooner_date")], "page")
    conn.commit()
    return ids


@pytest.fixture
def edge_client(conn, cfg, tmp_path, monkeypatch):
    from datetime import datetime
    from fastapi.testclient import TestClient
    from factotum import reminders
    from factotum.api import create_app
    from screen_helpers import D
    monkeypatch.setattr(reminders, "local_now", lambda c: datetime(D.year, D.month, D.day, 9, 0))
    w = _edge_world(conn, cfg)
    return TestClient(create_app(cfg, db_path=str(tmp_path / "t.db"))), w


@needs_node
@pytest.mark.parametrize("s2", [False, True])
def test_the_edge_world_equals_the_old_page_but_s1(edge_client, cfg, monkeypatch, s2):
    client, w = edge_client
    if not s2:
        monkeypatch.setattr(definitions, "URGENT_ORDER", "due")
    data, old = _both(client)
    _parity(data, old, s2, cfg)
    # S6: each due with an offset is in the group of the owner's day, as the frozen page in his zone draws it
    assert w["offset_due_today"] in g_all(data)["today:today"]["ids"] and w["offset_due_today"] not in g_all(data)["today:tomorrow"]["ids"]
    assert w["offset_west_today"] in g_all(data)["today:today"]["ids"]
    assert w["offset_overdue_firm"] in g_all(data)["today:overdue"]["ids"] and w["offset_overdue_firm"] in g_all(data)["timeline:overdue"]["ids"]
    assert w["offset_day_seven"] in g_all(data)["today:week"]["ids"] and w["offset_day_seven"] in g_all(data)["timeline:week"]["ids"]
    assert w["offset_day_seven"] not in g_all(data)["timeline:nextweek"]["ids"]
    g = _new_groups(data["lists"], "all")
    # each case really is reached (a parity of two empty groups would prove nothing)
    first = w["overdue_newest_pinned"] if s2 else w["overdue_oldest_plain"]       # overdue rows' scores cap at 100: the pin decides
    assert g["today:overdue"]["ids"][0] == g["timeline:overdue"]["ids"][0] == first
    assert _ids(_old_groups(old, "all")["today:overdue"])[0] == w["overdue_oldest_plain"]
    assert g["timeline:slipped"]["ids"] == [w["slipped_one"], w["slipped_three"], w["slipped_six"]]
    assert w["later_until_three_today"] not in g["today:today"]["ids"] and w["later_until_three_today"] in data["lists"]["today"]["later_only"]["all"]
    assert {w["later_until_three_yesterday"], w["later_until_today"]} <= set(g["today:today"]["ids"])
    assert g["today:today"]["ids"].count(w["frees_b_from_today"]) == 1 and w["frees_b_from_today"] not in g["today:tomorrow"]["ids"]
    t = g["today:tomorrow"]
    assert t["ids"].count(w["frees_a_same_group"]) == 1 and str(w["frees_a_same_group"]) not in t["pulled"]
    assert w["firm_tomorrow_a"] in t["under"]
    c = [i for i in t["ids"] if i in (w["frees_c_first"], w["frees_c_second"], w["firm_tomorrow_c"])]
    assert c == [w["frees_c_first"], w["frees_c_second"], w["firm_tomorrow_c"]] and w["firm_tomorrow_c"] in t["under"]
    assert t["pulled"] == {str(w["frees_c_first"]): w["firm_tomorrow_c"], str(w["frees_c_second"]): w["firm_tomorrow_c"]}
    week = g["today:week"]["ids"]
    assert week[week.index(w["parent"]):week.index(w["parent"]) + 3] == [w["parent"], w["child_two"], w["child_one"]]
    assert data["lists"]["top"][1:] == [w["pinned_sooner_date"], w["pinned_later_date"]]
    assert w["snoozed_reminder"] in g["today:starting"]["ids"]
    assert w["step_of_the_goal"] in g["today:week"]["ids"] and str(w["step_of_the_goal"]) not in t["pulled"]
    assert next(x for x in data["tasks"] if x["id"] == w["step_of_the_goal"])["rel"]["needed_by_via"] == "goal"
    assert w["frees_the_later_one"] in g["today:week"]["ids"] and w["firm_set_for_later"] not in t["ids"]
    assert w["firm_set_for_later"] in data["lists"]["today"]["later_only"]["all"]


@needs_node
def test_a_staged_link_of_a_task_to_itself_is_drawn_as_the_page_draws_it(conn, cfg, edge_client):
    """Relations refuse a self-link, but a staged one reaches the overlay; the page's nesting skips a task's wait on itself
    and draws it under the task it really waits on. `entries` given to both sides, as the page would hold them."""
    from factotum import views
    from screen_helpers import D
    client, w = edge_client
    data, entries = page_input(client)
    me = w["child_one"]
    more = entries + [[f"rel:{me}:waits_on:{me}", {"task_id": me, "op": "link", "fields": {"kind": "waits_on", "other": me}}, {}]]
    old = run_old(data, more, OLD_BODY)
    new = views.screen_lists(conn, cfg, today=D, entries=[(k, e) for k, e, _ in more])
    for lv in LVS:
        og, ng = _old_groups(old, lv), _new_groups(new, lv)
        for k in og:
            if k not in S1 and k not in URGENT:
                assert ng[k]["ids"] == _ids(og[k]) and set(ng[k]["under"]) == _under(og[k]), (lv, k)
    assert me in _new_groups(new, "all")["today:week"]["under"]
