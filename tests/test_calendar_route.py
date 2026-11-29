"""The Calendar tab, stage 2, Task 2: the server's layout of the calendar (`factotum/calendar_view.py`) and its one read route,
GET /api/calendar (design 2026-11-28 §6.2, §6.4, §6.6, §6.8; C2, C3, C14, C15, C16). The route reads on a `query_only`
connection of its own and writes nothing; every day is the owner's day by the definitions' helpers; Due is drawn for open
tasks only, Finished and Created agree with Stats; a staged plan, a staged clear, a staged Done and a staged due date are laid
over and marked. The owner's day is fixed at 2026-11-28 (a Saturday); the zone is the fixture's (America/Los_Angeles); every
stamp is written out by hand; names and event titles are made up."""
import copy
import json
import re
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import stats_world as W
import test_screen_lists as SL
from factotum import api, batches, calendar_view, definitions, plans, relations, reminders, stats, tray, views
from factotum.db import connect, set_setting
from factotum.gcal import KEPT_KEY

NOW = datetime(2026, 11, 28, 9, 0)
D = date(2026, 11, 28)
ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN = ("blocked", "dependency", "overdue", "slipped", "late", "worked", "logged", "spent")
HEAD_KEYS = {"from", "to", "today", "detail", "rev", "week_start", "events_on", "kept"}
T_KEYS = {"id", "name", "status", "project", "effort", "due_day", "due_time", "hard", "created_day", "origin", "why_now", "planned",
          "plan_staged", "staged_fields", "gone", "finished_day", "took", "links", "reminders"}
DAY_KEYS = {"events", "due", "planned", "finished", "created", "reminders"}


@pytest.fixture
def fixed_day(monkeypatch):
    monkeypatch.setattr(reminders, "local_now", lambda c: NOW)


def events_on(cfg) -> dict:
    c = copy.deepcopy(cfg)
    c["sources"]["calendar"]["enabled"] = True
    return c


def utc(day: str, hh: int = 20) -> str:
    return f"{day}T{hh:02d}:00:00+00:00"


def ev(conn, eid: str, start: str, end: str, all_day: int = 0, status=None, title="Made-up meeting") -> None:
    conn.execute("INSERT INTO calendar_events (id, summary, start_at, end_at, all_day, self_status, link, seen_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (eid, title, start, end, all_day, status, f"https://calendar.example.invalid/{eid}", "2026-11-28T00:00:00+00:00"))


def remind(conn, tid: int, fire_at: str, label="Made-up reminder", status="pending") -> int:
    return conn.execute("INSERT INTO reminders (task_id, fire_at, label, status, created_at) VALUES (?, ?, ?, ?, ?)",
                        (tid, fire_at, label, status, "2026-11-20T20:00:00+00:00")).lastrowid


def plan(conn, tid: int, day: str, on: date = D) -> None:
    r = batches.apply(conn, [{"op": "plan", "task_id": tid, "fields": {"day": day}}], "ui", on)
    assert r["applied"] == 1, r
    conn.commit()


def stage(conn, key: str, entry: dict) -> None:
    tray.write(conn, [{"put": key, "entry": entry}], "page")
    conn.commit()


def db_of(conn) -> str:
    return conn.execute("PRAGMA database_list").fetchone()[2]


def client_of(cfg, conn):
    conn.commit()
    app = api.create_app(cfg, db_path=db_of(conn))
    return app, TestClient(app)


def read(client, frm: str, to: str, detail: str | None = None) -> dict:
    p = {"from": frm, "to": to}
    if detail is not None:
        p["detail"] = detail
    r = client.get("/api/calendar", params=p)
    assert r.status_code == 200, r.text
    return r.json()


def day(ans: dict, d: str) -> dict:
    return ans["days"].get(d) or {k: [] for k in DAY_KEYS}


def test_days_around_midnight_and_the_zone_offset(conn, cfg, fixed_day):
    late_evening = SL.mk(conn, "made in the evening", created_at="2026-11-28T07:30:00+00:00")
    morning = SL.mk(conn, "made in the morning", created_at="2026-11-28T08:30:00Z")
    at_night = SL.mk(conn, "due at night", due="2026-12-01T07:30:00+00:00")
    on_a_day = SL.mk(conn, "due on a day", due="2026-12-01")
    last_minute = SL.mk(conn, "due at the last minute", due="2026-12-01T23:59", hard=1)
    rid = remind(conn, on_a_day, "2026-12-02T09:00")
    done = SL.mk(conn, "finished before", status="done", completed_at="2026-11-26", closed_by="ui",
                 created_at="2026-11-20T20:00:00+00:00")
    ev(conn, "e-timed", "2026-12-02T23:30", "2026-12-03T00:30", title="Made-up late call")
    ev(conn, "e-allday", "2026-12-03", "2026-12-04", all_day=1, title="Made-up retreat")
    _, client = client_of(events_on(cfg), conn)
    a = read(client, "2026-11-26", "2026-12-05")
    assert a["today"] == "2026-11-28" and a["from"] == "2026-11-26" and a["to"] == "2026-12-05" and a["detail"] == "days"
    assert late_evening in day(a, "2026-11-27")["created"] and late_evening not in day(a, "2026-11-28")["created"]
    assert morning in day(a, "2026-11-28")["created"]
    assert a["tasks"][str(late_evening)]["created_day"] == "2026-11-27"
    assert day(a, "2026-11-30")["due"] == [{"id": at_night, "time": "23:30", "hard": False, "staged": False, "gone": False}]
    assert a["tasks"][str(at_night)]["due_day"] == "2026-11-30" and a["tasks"][str(at_night)]["due_time"] == "23:30"
    assert day(a, "2026-12-01")["due"] == [{"id": last_minute, "time": "23:59", "hard": True, "staged": False, "gone": False},
                                           {"id": on_a_day, "time": None, "hard": False, "staged": False, "gone": False}]
    assert day(a, "2026-12-02")["reminders"] == [{"id": rid, "task": on_a_day, "time": "09:00"}]
    assert a["tasks"][str(on_a_day)]["reminders"] == [{"id": rid, "at": "2026-12-02T09:00", "label": "Made-up reminder"}]
    assert day(a, "2026-11-26")["finished"] == [done] and a["tasks"][str(done)]["finished_day"] == "2026-11-26"
    assert day(a, "2026-12-02")["events"] == [{"id": "e-timed", "title": "Made-up late call", "all_day": False, "start": "23:30",
                                              "end": "24:00", "link": "https://calendar.example.invalid/e-timed", "part": "start",
                                              "from": "23:30", "to": "24:00", "starts": "2026-12-02T23:30", "ends": "2026-12-03T00:30"}]
    # the fix pass (2026-11-28): a timed event past midnight also sits on the day it ends, in the strip's terms (no start, until 00:30)
    assert [e["id"] for e in day(a, "2026-12-03")["events"]] == ["e-allday", "e-timed"]
    assert {k: day(a, "2026-12-03")["events"][1][k] for k in ("part", "start", "end", "from", "to")} == {
        "part": "end", "start": None, "end": None, "from": "00:00", "to": "00:30"}
    assert [e["id"] for e in day(a, "2026-12-04")["events"]] == ["e-allday"]
    assert day(a, "2026-12-03")["events"][0]["all_day"] is True and day(a, "2026-12-03")["events"][0]["start"] is None
    assert set(a["days"]) <= {(date(2026, 11, 26) + timedelta(days=i)).isoformat() for i in range(10)}
    assert all(set(v) == DAY_KEYS for v in a["days"].values())


def test_finished_agrees_with_stats(conn, cfg, fixed_day):
    ids = W.build(conn, cfg)
    _, client = client_of(cfg, conn)
    a = read(client, "2026-11-01", "2026-11-30")
    c = connect(db_of(conn))
    try:
        total = 0
        for i in range((D - date(2026, 11, 1)).days + 1):             # Stats answers no day after today: 11-01 to 11-28
            d = (date(2026, 11, 1) + timedelta(days=i)).isoformat()
            said = stats.run(c, cfg, {"period": "custom", "from": d, "to": d, "panels": ["flow"]}, D)
            assert said["range"]["from"] == d and said["range"]["to"] == d, said["range"]
            want = said["panels"]["flow"]["figures"]["finished"]
            assert len(day(a, d)["finished"]) == want, d
            total += want
    finally:
        c.close()
    assert total > 10
    assert day(a, "2026-11-29")["finished"] == [] and day(a, "2026-11-30")["finished"] == []
    drawn = {tid for v in a["days"].values() for tid in v["finished"]}
    for k in ("m_bike", "m_fade", "m_undo", "imp_change_done", "m_drop", "m_lapse"):
        assert ids[k] not in drawn, k
    created = {tid for v in a["days"].values() for tid in v["created"]}
    assert ids["m_fade"] in day(a, "2026-11-05")["created"] and ids["m_bike"] in day(a, "2026-11-03")["created"]
    assert ids["m_undo"] not in created
    for v in a["days"].values():
        status = {tid: a["tasks"][str(tid)]["status"] for tid in v["created"]}
        opened = [t for t in v["created"] if status[t] == "open"]
        closed = [t for t in v["created"] if status[t] != "open"]
        assert v["created"] == sorted(opened) + sorted(closed)
    m3 = day(a, "2026-11-03")["created"]
    assert m3.index(ids["m_goal"]) < m3.index(ids["m_bike"])
    assert a["tasks"][str(ids["m_report"])]["took"] == definitions.TIME_LABELS["hour"]
    assert a["tasks"][str(ids["m_bike"])]["links"] == [] and a["tasks"][str(ids["m_bike"])]["why_now"] is None


def test_due_is_drawn_for_open_tasks_only(conn, cfg, fixed_day):
    done = SL.mk(conn, "finished with a date", due="2026-12-01", hard=1, status="done", completed_at="2026-11-27T20:00:00+00:00",
                 closed_by="ui")
    dropped = SL.mk(conn, "let go with a date", due="2026-12-02", status="dropped", completed_at="2026-11-28T20:00:00+00:00",
                    closed_by="ui", created_at="2026-11-28T20:00:00+00:00")
    old_drop = SL.mk(conn, "let go long ago", due="2026-12-02", status="dropped", completed_at="2026-10-02T20:00:00+00:00")
    _, client = client_of(cfg, conn)
    a = read(client, "2026-11-25", "2026-12-05")
    dues = {i["id"] for v in a["days"].values() for i in v["due"]}
    assert done not in dues and dropped not in dues and old_drop not in dues
    assert day(a, "2026-11-27")["finished"] == [done]
    assert dropped in day(a, "2026-11-28")["created"]
    assert dropped not in {t for v in a["days"].values() for t in v["finished"]}
    assert str(old_drop) not in a["tasks"]
    assert a["tasks"][str(done)]["status"] == "done" and a["tasks"][str(dropped)]["status"] == "dropped"
    assert set(a["tasks"][str(done)]) == T_KEYS


def test_a_staged_plan_a_staged_done_and_a_staged_due_are_laid_over(conn, cfg, fixed_day):
    t7 = SL.mk(conn, "to be planned")
    t8 = SL.mk(conn, "to be finished", due="2026-12-02", hard=1)
    t9 = SL.mk(conn, "to be moved", due="2026-12-01")
    t10 = SL.mk(conn, "to be taken off its day")
    conn.commit()
    plan(conn, t8, "2026-12-03")
    plan(conn, t10, "2026-12-04")
    stage(conn, f"{t7}{plans.SUFFIX}", {"task_id": t7, "op": "plan", "fields": {"day": "2026-12-03"}, "label": "plan"})
    stage(conn, str(t8), {"task_id": t8, "op": "done", "label": "done"})
    SL.stage_due(conn, t9, "2026-12-05")
    stage(conn, f"{t10}{plans.SUFFIX}", {"task_id": t10, "op": "plan", "fields": {"day": None}, "label": "plan"})
    _, client = client_of(cfg, conn)
    a = read(client, "2026-11-28", "2026-12-06")
    assert a["rev"] == tray.read(conn)["rev"] and a["rev"] > 0
    p3 = day(a, "2026-12-03")["planned"]
    assert {"id": t7, "earlier": False, "staged": True, "gone": False} in p3
    assert {"id": t8, "earlier": False, "staged": False, "gone": True} in p3
    assert a["tasks"][str(t7)]["planned"] == "2026-12-03" and a["tasks"][str(t7)]["plan_staged"] is True
    assert day(a, "2026-12-02")["due"] == [{"id": t8, "time": None, "hard": True, "staged": False, "gone": True}]
    assert a["tasks"][str(t8)]["gone"] is True and a["tasks"][str(t8)]["status"] == "open"
    assert t9 not in [i["id"] for i in day(a, "2026-12-01")["due"]]
    assert day(a, "2026-12-05")["due"] == [{"id": t9, "time": None, "hard": False, "staged": True, "gone": False}]
    assert a["tasks"][str(t9)]["due_day"] == "2026-12-05"
    assert day(a, "2026-12-04")["planned"] == []
    assert a["tasks"][str(t10)]["planned"] is None and a["tasks"][str(t10)]["plan_staged"] is True
    assert t10 in a["unplanned"]["ids"] and t7 not in a["unplanned"]["ids"] and t8 not in a["unplanned"]["ids"]
    stage(conn, str(t9), {"task_id": t9, "op": "set", "fields": {"due": "2026-12-06"}, "label": "due"})
    tray.write(conn, [{"del": f"{t9}:due"}], "page")
    conn.commit()
    b = read(client, "2026-11-28", "2026-12-06")
    assert b["rev"] > a["rev"]
    assert day(b, "2026-12-06")["due"] == [{"id": t9, "time": None, "hard": False, "staged": True, "gone": False}]


# (tray key suffix, entry op, its fields, staged_fields expected, the due item's day, its `staged`, its `hard`): one case per
# row `views.overlay` lays a chip's field from; the last case is a row overlay does NOT lay (`:top` with an op other than set).
EDIT_CASES = [
    (":edit-hard", "set", {"hard": 1}, ["hard"], "2026-12-02", True, True),
    (":edit-name", "set", {"name": "made-up new name"}, ["name"], "2026-12-02", False, False),
    (":edit-project", "set", {"project": "Made-up project"}, ["project"], "2026-12-02", False, False),
    (":edit-effort", "set", {"effort": "L"}, ["effort"], "2026-12-02", False, False),
    (":due", "set", {"due": "2026-12-03", "hard": 1}, ["due", "hard"], "2026-12-03", True, True),
    ("", "set", {"hard": 1}, ["hard"], "2026-12-02", True, True),
    ("", "set", {"name": "made-up decided name"}, ["name"], "2026-12-02", False, False),
    (":top", "set", {"project": "Made-up project"}, ["project"], "2026-12-02", False, False),
    (":lt", "set", {"effort": "S"}, ["effort"], "2026-12-02", False, False),
    (":top", "pin_top", {"name": "made-up ignored name"}, [], "2026-12-02", False, False),
]


def test_a_staged_edit_of_a_chips_field_is_marked(conn, cfg, fixed_day):
    made = [SL.mk(conn, f"made-up edited {n}", due="2026-12-02", effort="M") for n in range(len(EDIT_CASES))]
    conn.commit()
    for tid, (suffix, op, fields, *_rest) in zip(made, EDIT_CASES):
        stage(conn, f"{tid}{suffix}", {"task_id": tid, "op": op, "fields": fields, "label": "edit"})
    _, client = client_of(cfg, conn)
    a = read(client, "2026-11-28", "2026-12-06")
    year = read(client, "2026-01-01", "2026-12-31", "counts")
    for tid, (suffix, op, fields, want, d, due_staged, hard) in zip(made, EDIT_CASES):
        t = a["tasks"][str(tid)]
        assert t["staged_fields"] == want, (suffix, op, fields)
        item = next(i for i in day(a, d)["due"] if i["id"] == tid)
        assert item == {"id": tid, "time": None, "hard": hard, "staged": due_staged, "gone": False}, (suffix, op, fields)
        laid = op == "set"
        for f, v in fields.items():
            shown = {"due": t["due_day"], "hard": t["hard"]}.get(f, t.get(f))
            assert (shown == (bool(v) if f == "hard" else v)) is laid, (suffix, f)
    assert year["counts"]["2026-12-02"]["hard"] == 2 and year["counts"]["2026-12-03"] == dict(
        {"due": 1, "hard": 1}, planned=0, created=0, finished=0, events=0)
    assert sum(1 for i in day(a, "2026-12-02")["due"] if i["hard"] and not i["staged"]) == 0
    assert calendar_view.STAGED_FIELDS == ("name", "project", "effort", "due", "hard")


def test_counts_agree_with_the_days(conn, cfg, fixed_day):
    firm = SL.mk(conn, "made-up firm", due="2026-12-01T17:00", hard=1, created_at="2026-11-24T20:00:00+00:00")
    soft = SL.mk(conn, "made-up soft", due="2026-12-01")
    to_finish = SL.mk(conn, "made-up to finish", due="2026-12-02", hard=1, created_at="2026-11-25T20:00:00+00:00")
    to_plan = SL.mk(conn, "made-up to plan", due="2026-12-04")
    for n in range(3):
        SL.mk(conn, f"made-up closed {n}", status="done", closed_by="ui", completed_at=f"2026-11-2{n + 1}T20:00:00+00:00",
              created_at=f"2026-11-2{n}T20:00:00+00:00")
    SL.mk(conn, "made-up dropped", status="dropped", closed_by="ui", completed_at="2026-11-26T20:00:00+00:00",
          created_at="2026-11-26T20:00:00+00:00")
    ev(conn, "e-timed", "2026-12-01T10:00", "2026-12-01T11:00")
    ev(conn, "e-span", "2026-11-30", "2026-12-02", all_day=1)
    ev(conn, "e-declined", "2026-12-01T12:00", "2026-12-01T13:00", status="declined")
    ev(conn, "e-three", "2026-12-04T18:00", "2026-12-06T09:00")          # a timed event over three days (the fix pass)
    remind(conn, soft, "2026-12-03T09:00")
    conn.commit()
    plan(conn, to_finish, "2026-12-01")
    plan(conn, firm, "2026-11-26", on=date(2026, 11, 26))
    stage(conn, str(to_finish), {"task_id": to_finish, "op": "done", "label": "done"})
    stage(conn, f"{to_plan}{plans.SUFFIX}", {"task_id": to_plan, "op": "plan", "fields": {"day": "2026-12-03"}, "label": "plan"})
    _, client = client_of(events_on(cfg), conn)
    frm, to = date(2026, 11, 18), date(2026, 12, 8)
    a = read(client, frm.isoformat(), to.isoformat())
    c = read(client, frm.isoformat(), to.isoformat(), "counts")
    zero = dict.fromkeys(("due", "hard", "planned", "created", "finished", "events"), 0)
    seen = dict(zero)
    for i in range((to - frm).days + 1):
        d = (frm + timedelta(days=i)).isoformat()
        v, n = day(a, d), c["counts"].get(d, zero)
        for k in ("due", "planned", "created", "finished", "events"):
            assert n[k] == len(v[k]), (d, k)
            seen[k] += n[k]
        assert n["hard"] == sum(1 for x in v["due"] if x["hard"]), d
        seen["hard"] += n["hard"]
    assert all(seen[k] > 0 for k in seen), seen
    assert [d for d in sorted(a["days"]) if any(e["id"] == "e-three" for e in a["days"][d]["events"])] == ["2026-12-04", "2026-12-05", "2026-12-06"]
    assert all(c["counts"][d]["events"] >= 1 for d in ("2026-12-04", "2026-12-05", "2026-12-06"))
    assert any(x["gone"] for v in a["days"].values() for x in v["due"] + v["planned"])
    assert any(x["staged"] for v in a["days"].values() for x in v["planned"])
    assert set(c["counts"]) == {d for d, v in a["days"].items() if any(v[k] for k in ("due", "planned", "created", "finished", "events"))}


def test_planned_earlier_and_later_tasks(conn, cfg, fixed_day):
    passed = SL.mk(conn, "planned a few days ago")
    later_planned = SL.mk(conn, "set aside, with a plan", snoozed_until="2026-12-10")
    later_alone = SL.mk(conn, "set aside, no plan", snoozed_until="2026-12-10")
    free = SL.mk(conn, "on no day")
    conn.commit()
    plan(conn, passed, "2026-11-25", on=date(2026, 11, 25))
    plan(conn, later_planned, "2026-12-01")
    _, client = client_of(cfg, conn)
    a = read(client, "2026-11-23", "2026-12-06")
    assert day(a, "2026-11-25")["planned"] == [{"id": passed, "earlier": True, "staged": False, "gone": False}]
    assert day(a, "2026-12-01")["planned"] == [{"id": later_planned, "earlier": False, "staged": False, "gone": False}]
    assert a["unplanned"]["ids"] == [free] and a["unplanned"]["n"] == 1
    assert later_alone not in a["unplanned"]["ids"] and passed not in a["unplanned"]["ids"]
    assert a["tasks"][str(later_alone)]["planned"] is None


def test_unplanned_is_open_unplanned_not_later_most_pressing_first(conn, cfg, fixed_day):
    made = [SL.mk(conn, "plain one"), SL.mk(conn, "firm soon", due="2026-11-30", hard=1), SL.mk(conn, "pinned", top_rank=1),
            SL.mk(conn, "soft later", due="2026-12-20"), SL.mk(conn, "firm passed", due="2026-11-20", hard=1),
            SL.mk(conn, "plain two", effort="S"), SL.mk(conn, "to be staged")]
    conn.commit()
    stage(conn, f"{made[-1]}{plans.SUFFIX}", {"task_id": made[-1], "op": "plan", "fields": {"day": "2026-12-01"}, "label": "plan"})
    _, client = client_of(cfg, conn)
    a = read(client, "2026-11-23", "2026-12-06")
    c = connect(db_of(conn))
    try:
        rows = relations.scored(c, plans.open_rows(c, ordered=True), D, cfg)
        applied = views.as_applied(c, rows)
    finally:
        c.close()
    want = [t["id"] for t in sorted(applied, key=definitions.group_order("urgent", cfg)) if plans.not_on_a_day(t, D)]
    assert a["unplanned"]["ids"] == want and a["unplanned"]["n"] == len(want) == 6
    assert made[-1] not in want and want[0] == made[2]
    assert len(set(want)) == len(want)
    assert set(map(str, want)) <= set(a["tasks"])


def test_the_popup_details_ride_in_the_answer(conn, cfg, fixed_day):
    goal = SL.mk(conn, "Give the made-up talk")
    steps = [SL.mk(conn, f"made-up step {n}") for n in range(1, 5)]
    me = steps[1]
    conn.execute("UPDATE tasks SET source = 'Plaud', why_now = 'A made-up reason', effort = 'M', due = '2026-12-04', "
                 "created_at = '2026-11-25T20:00:00+00:00', context = ? WHERE id = ?",
                 (("word " * 80).strip(), me))
    waits = SL.mk(conn, "made-up thing it waits on")
    freed = SL.mk(conn, "made-up thing it frees")
    for s in steps:
        relations.add(conn, s, goal, "part_of", None, "ui", None)
    relations.add(conn, me, waits, "waits_on", None, "ui", None)
    relations.add(conn, freed, me, "waits_on", None, "ui", None)
    r_late = remind(conn, me, "2026-12-03T10:00", label="Made-up second")
    r_soon = remind(conn, me, "2026-12-01T08:00", label="Made-up first")
    remind(conn, me, "2026-11-29T08:00", label="Made-up sent", status="sent")
    conn.commit()
    plan(conn, me, "2026-12-01")
    _, client = client_of(cfg, conn)
    a = read(client, "2026-11-23", "2026-12-06")
    t = a["tasks"][str(me)]
    assert set(t) == T_KEYS
    assert t["name"] == "made-up step 2" and t["status"] == "open" and t["effort"] == "M" and t["origin"] == "recording"
    assert t["why_now"] == "A made-up reason" and t["planned"] == "2026-12-01" and t["plan_staged"] is False
    assert t["created_day"] == "2026-11-25" and t["due_day"] == "2026-12-04" and t["due_time"] is None and t["hard"] is False
    assert t["gone"] is False and t["finished_day"] is None
    assert t["links"] == [{"kind": "step_of", "other": goal, "name": "Give the made-up talk", "n": 2, "of": 4},
                          {"kind": "waits_on", "other": waits, "name": "made-up thing it waits on", "open": True},
                          {"kind": "frees", "other": freed, "name": "made-up thing it frees"}]
    assert a["tasks"][str(goal)]["links"][0] == {"kind": "steps", "open": 4, "total": 4}
    assert t["reminders"] == [{"id": r_soon, "at": "2026-12-01T08:00", "label": "Made-up first"},
                              {"id": r_late, "at": "2026-12-03T10:00", "label": "Made-up second"}]
    assert "head" not in t
    one = read(client, "2026-12-01", "2026-12-01")
    h = one["tasks"][str(me)]["head"]
    assert h.endswith("…") and len(h) <= calendar_view.HEAD_CHARS + 1 and h[:-1] == h[:-1].rstrip()
    assert ("word " * 80).startswith(h[:-1] + " ")
    assert one["tasks"][str(goal)]["head"] == ""


def test_a_read_writes_nothing(conn, cfg, fixed_day):
    tid = SL.mk(conn, "made-up task", due="2026-12-01", created_at="2026-11-28T20:00:00+00:00")
    other = SL.mk(conn, "made-up other")
    relations.add(conn, tid, other, "waits_on", None, "ui", None)
    ev(conn, "e1", "2026-12-01T10:00", "2026-12-01T11:00")
    conn.commit()
    plan(conn, tid, "2026-12-02")
    stage(conn, f"{other}{plans.SUFFIX}", {"task_id": other, "op": "plan", "fields": {"day": "2026-12-03"}, "label": "plan"})
    app, client = client_of(events_on(cfg), conn)
    shared = app.state.conn

    def snapshot():
        c = sqlite3.connect(db_of(conn))
        try:
            dump = list(c.iterdump())
            counts = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("changes", "batches", "runs", "tray")}
            seen = c.execute("SELECT group_concat(COALESCE(neighbours_seen_at, '-')) FROM tasks").fetchone()[0]
        finally:
            c.close()
        return dump, counts, seen

    before, total = snapshot(), shared.total_changes
    read(client, "2026-11-28", "2026-12-05")
    read(client, "2026-12-01", "2026-12-01")
    read(client, "2026-01-01", "2026-12-31", "counts")
    assert client.get("/api/calendar", params={"from": "2026-12-05", "to": "2026-12-01"}).status_code == 400
    assert snapshot() == before
    assert shared.total_changes == total and not shared.in_transaction
    assert shared.execute("PRAGMA query_only").fetchone()[0] == 0
    c = connect(db_of(conn))
    c.execute("PRAGMA query_only = ON")
    try:
        calendar_view.read(c, events_on(cfg), date(2026, 11, 28), date(2026, 12, 5), "days", D)
        assert not c.in_transaction
        with pytest.raises(sqlite3.OperationalError):
            c.execute("UPDATE tasks SET neighbours_seen_at = 'x'")
    finally:
        c.close()


def test_the_span_and_the_detail_are_checked(conn, cfg, fixed_day):
    _, client = client_of(cfg, conn)

    def ask(**p):
        return client.get("/api/calendar", params={("from" if k == "frm" else k): v for k, v in p.items()})
    W_ = calendar_view.WORDS
    cases = [(dict(to="2026-12-01"), W_["dates"]), (dict(frm="2026-13-01", to="2026-12-01"), W_["dates"]),
             (dict(frm="2026-12-05", to="2026-12-01"), W_["dates"]), (dict(frm="2026-12-01", to="20261205"), W_["dates"]),
             (dict(frm="2026-W48-1", to="2026-12-05"), W_["dates"]), (dict(frm=" 2026-12-1", to="2026-12-05"), W_["dates"]),
             (dict(frm="2026-01-01", to="2027-02-05"), W_["span"]), (dict(frm="2026-12-01", to="2026-12-05", detail="week"), W_["detail"])]
    for p, why in cases:
        r = ask(**p)
        assert r.status_code == 400 and r.json() == {"detail": why}, p
    assert (date(2027, 2, 5) - date(2026, 1, 1)).days + 1 == 401
    assert ask(frm="2026-01-01", to="2027-02-04").status_code == 200
    assert ask(frm="2026-12-01", to="2026-12-01").json()["detail"] == "days"
    assert ask(frm="2026-12-01", to="2026-12-01", detail="counts").json()["detail"] == "counts"
    assert calendar_view.span("2026-12-01", "2026-12-02", None) == (date(2026, 12, 1), date(2026, 12, 2), "days")
    assert calendar_view.span(None, "2026-12-02", "days") == W_["dates"]


def test_counts_for_the_year(conn, cfg, fixed_day):
    for n, hard in ((1, 1), (2, 1), (3, 0)):
        SL.mk(conn, f"due on the fifth {n}", due="2026-12-05", hard=hard)
    passed = SL.mk(conn, "planned earlier")
    SL.mk(conn, "made today", created_at="2026-11-28T20:00:00+00:00")
    ev(conn, "e1", "2026-12-05T10:00", "2026-12-05T11:00")
    ev(conn, "e2", "2026-12-05", "2026-12-05", all_day=1)
    ev(conn, "e3", "2026-12-05T12:00", "2026-12-05T13:00", status="declined")
    conn.commit()
    plan(conn, passed, "2026-11-25", on=date(2026, 11, 25))
    _, client = client_of(events_on(cfg), conn)
    a = read(client, "2026-01-01", "2026-12-31", "counts")
    assert set(a) == HEAD_KEYS | {"counts"}
    assert a["counts"]["2026-12-05"] == {"due": 3, "hard": 2, "planned": 0, "created": 0, "finished": 0, "events": 2}
    assert a["counts"]["2026-11-25"]["planned"] == 1
    assert a["counts"]["2026-11-28"]["created"] == 1
    assert a["counts"]["2026-10-01"]["created"] == 4
    assert all(any(v.values()) for v in a["counts"].values())
    assert a["week_start"] == definitions.week_start(cfg) == 0


def test_a_timed_event_sits_on_every_day_it_covers(conn, cfg, fixed_day):
    """The fix pass (2026-11-28): a timed event past midnight or over several days is on every owner day from its start day to
    its end day, each day's item saying which part it is with that day's own wall clocks; an end exactly at 00:00 does not count
    the day that begins then; a week that begins after its start still shows it; a declined one is still absent."""
    ev(conn, "e-night", "2026-11-28T23:30", "2026-11-29T00:30")
    ev(conn, "e-trip", "2026-11-29T18:00", "2026-12-01T09:00")
    ev(conn, "e-to24", "2026-12-02T10:00", "2026-12-03T00:00")
    ev(conn, "e-two24", "2026-12-04T20:00", "2026-12-06T00:00")
    ev(conn, "e-no", "2026-11-29T18:00", "2026-12-01T09:00", status="declined")
    _, client = client_of(events_on(cfg), conn)
    a = read(client, "2026-11-28", "2026-12-07")
    on = lambda eid: {d: e for d, v in a["days"].items() for e in v["events"] if e["id"] == eid}       # noqa: E731
    pick = lambda e: {k: e[k] for k in ("part", "start", "end", "from", "to", "starts", "ends")}       # noqa: E731
    night = on("e-night")
    assert sorted(night) == ["2026-11-28", "2026-11-29"]
    assert pick(night["2026-11-28"]) == {"part": "start", "start": "23:30", "end": "24:00", "from": "23:30", "to": "24:00",
                                         "starts": "2026-11-28T23:30", "ends": "2026-11-29T00:30"}
    assert pick(night["2026-11-29"]) == {"part": "end", "start": None, "end": None, "from": "00:00", "to": "00:30",
                                         "starts": "2026-11-28T23:30", "ends": "2026-11-29T00:30"}
    trip = on("e-trip")
    assert sorted(trip) == ["2026-11-29", "2026-11-30", "2026-12-01"]
    assert [trip[d]["part"] for d in sorted(trip)] == ["start", "middle", "end"]
    assert pick(trip["2026-11-30"]) == {"part": "middle", "start": None, "end": None, "from": "00:00", "to": "24:00",
                                        "starts": "2026-11-29T18:00", "ends": "2026-12-01T09:00"}
    assert (trip["2026-11-29"]["start"], trip["2026-11-29"]["end"], trip["2026-12-01"]["to"]) == ("18:00", "24:00", "09:00")
    assert sorted(on("e-to24")) == ["2026-12-02"]
    assert pick(on("e-to24")["2026-12-02"]) == {"part": "whole", "start": "10:00", "end": "24:00", "from": "10:00", "to": "24:00",
                                                "starts": "2026-12-02T10:00", "ends": "2026-12-03T00:00"}
    two = on("e-two24")
    assert sorted(two) == ["2026-12-04", "2026-12-05"] and two["2026-12-05"]["part"] == "end" and two["2026-12-05"]["to"] == "24:00"
    assert on("e-no") == {}
    ev(conn, "e-offset", "2026-12-06T22:00:00-08:00", "2026-12-07T01:15:00-08:00")
    conn.commit()
    off = {d: e for d, v in read(client, "2026-11-28", "2026-12-07")["days"].items() for e in v["events"] if e["id"] == "e-offset"}
    assert sorted(off) == ["2026-12-06", "2026-12-07"] and off["2026-12-07"]["to"] == "01:15" and off["2026-12-06"]["start"] == "22:00"
    w = read(client, "2026-11-30", "2026-12-06")
    assert [d for d in sorted(w["days"]) if any(e["id"] == "e-trip" for e in w["days"][d]["events"])] == ["2026-11-30", "2026-12-01"]
    c = read(client, "2026-11-30", "2026-12-06", "counts")["counts"]
    assert c["2026-11-30"]["events"] == 1 and c["2026-12-01"]["events"] == 1
    one = calendar_view.events_in(conn, events_on(cfg), date(2026, 12, 1), date(2026, 12, 1))["2026-12-01"]
    assert [e["id"] for e in one] == ["e-trip"]
    ev(conn, "e-plain", "2026-12-01T10:00", "2026-12-01T11:00")
    plain = calendar_view.events_in(conn, events_on(cfg), date(2026, 12, 1), date(2026, 12, 1))["2026-12-01"]
    assert [e["id"] for e in plain] == ["e-trip", "e-plain"]
    assert plain[1] == {"id": "e-plain", "title": "Made-up meeting", "all_day": False, "start": "10:00", "end": "11:00",
                        "link": "https://calendar.example.invalid/e-plain", "part": "whole", "from": "10:00", "to": "11:00",
                        "starts": "2026-12-01T10:00", "ends": "2026-12-01T11:00"}


def test_declined_and_switched_off_events_are_not_drawn(conn, cfg, fixed_day):
    ev(conn, "e-yes", "2026-12-01T10:00", "2026-12-01T11:00", status="accepted")
    ev(conn, "e-none", "2026-12-01T09:00", "2026-12-01T09:30")
    ev(conn, "e-no", "2026-12-01T12:00", "2026-12-01T13:00", status="declined")
    ev(conn, "e-tent", "2026-12-01", "2026-12-01", all_day=1, status="tentative")
    conn.commit()
    _, on_client = client_of(events_on(cfg), conn)
    a = read(on_client, "2026-11-30", "2026-12-02")
    assert a["events_on"] is True and a["kept"] is None
    assert [e["id"] for e in day(a, "2026-12-01")["events"]] == ["e-tent", "e-none", "e-yes"]
    set_setting(conn, KEPT_KEY, {"from": "2026-08-30", "to": "2027-12-03"})
    conn.commit()
    assert read(on_client, "2026-11-30", "2026-12-02")["kept"] == {"from": "2026-08-30", "to": "2027-12-03"}
    _, off_client = client_of(cfg, conn)
    b = read(off_client, "2026-11-30", "2026-12-02")
    assert b["events_on"] is False and all(v["events"] == [] for v in b["days"].values())
    assert read(off_client, "2026-11-30", "2026-12-02", "counts")["counts"] == {}
    assert calendar_view.events_in(conn, cfg, date(2026, 11, 30), date(2026, 12, 2)) == {}


def test_a_busy_day_answers_every_id(conn, cfg, fixed_day):
    made = [SL.mk(conn, f"made-up busy {n}", created_at="2026-11-20T20:00:00+00:00") for n in range(44)]
    _, client = client_of(cfg, conn)
    a = read(client, "2026-11-16", "2026-12-20")
    assert day(a, "2026-11-20")["created"] == sorted(made)
    assert all(str(t) in a["tasks"] for t in made)
    assert len(json.dumps(a)) < 60_000


def test_the_layout_reads_only():
    src = (ROOT / "factotum" / "calendar_view.py").read_text(encoding="utf-8")
    for bad in ("INSERT", "UPDATE", "DELETE", "REPLACE", "commit", "date.today", "[:10]", "utcnow", "set_setting", "tray.write",
                "neighbours_seen_at", "fetch_events", "access_token", "sweep", "keep_job", "create_event", "authorize",
                "gcal.events", "commit_lock"):
        assert bad not in src, bad
    assert not re.search(r"^\s*(from|import)\s+.*\breview_", src, re.M)
    assert not re.search(r"from\s+\.gcal\s+import\s+(?!KEPT_KEY\s*$)", src, re.M)


def test_the_words_pass_the_forbidden_list():
    assert set(calendar_view.WORDS) == {"dates", "span", "detail"}
    assert calendar_view.MAX_DAYS == 400 and calendar_view.DETAILS == ("days", "counts") and calendar_view.HEAD_CHARS == 280
    for s in calendar_view.WORDS.values():
        for w in FORBIDDEN:
            assert not re.search(rf"\b{w}\b", s, re.I), (w, s)
