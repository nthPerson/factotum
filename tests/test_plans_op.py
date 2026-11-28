"""The planned day, stage 1, Task 1: the `task_plans` table, `factotum/plans.py`'s reads, the `plan` op of batches.apply and
its undo, a merge's carry, the rule that a planned task does not fade (C6), the two readers of "changed since", the tray, and
Stats left where it was (C9). Made-up task names only."""
import inspect
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from conftest import task
from factotum import (batches, definitions, lifecycle, notion_mirror, plans, relations, review_queue, stats, stats_snapshot,
                      tray, views)
from factotum.aloud import assist as A
from factotum.db import get_task, now_iso, rows, upsert_task

import stats_world as W

ROOT = Path(__file__).resolve().parent.parent
TODAY = date(2026, 11, 26)
FORBIDDEN = ("overdue", "slipped", "late", "blocked", "dependency")


def mk(conn, i=5, **kw):
    kw.setdefault("project", None)
    upsert_task(conn, task(id=i, name=f"Made-up task {i}", **kw))
    conn.commit()


def plan(conn, tid, day, source="ui", today=TODAY, **kw):
    return batches.apply(conn, [{"op": "plan", "task_id": tid, "fields": {"day": day}}], source, today, **kw)


def raw(conn, tid):
    r = conn.execute("SELECT day, set_at, batch_id FROM task_plans WHERE task_id = ?", (tid,)).fetchone()
    return tuple(r) if r else None


def plan_changes(conn, batch_id=None):
    q = "SELECT task_id, field, old, new FROM changes WHERE field = 'planned'" + (" AND batch_id = ?" if batch_id else "") + " ORDER BY id"
    return [tuple(r) for r in conn.execute(q, (batch_id,) if batch_id else ())]


# --- the op -----------------------------------------------------------------------------------------------------------------

def test_the_op_writes_the_row_and_one_change_and_no_task_column(conn):
    mk(conn, 5)
    mk(conn, 6)
    batches.apply(conn, [{"op": "link", "task_id": 5, "fields": {"kind": "waits_on", "other": 6}}], "ui", TODAY)
    conn.execute("UPDATE tasks SET mirrored_at = edited_at")
    conn.execute("DELETE FROM ripple_queue")
    conn.commit()
    edited = get_task(conn, 5)["edited_at"]
    pending = notion_mirror._pending(conn, False)
    r = plan(conn, 5, "2026-11-27")
    assert r["applied"] == 1 and r["skipped"] == [] and r["ripple_queued"] == []
    assert plans.of(conn) == {5: "2026-11-27"} and plans.live_day(conn, 5) == "2026-11-27"
    assert plan_changes(conn) == [(5, "planned", None, json.dumps("2026-11-27"))]
    assert conn.execute("SELECT COUNT(*) FROM changes WHERE batch_id = ?", (r["batch_id"],)).fetchone()[0] == 1
    assert get_task(conn, 5)["edited_at"] == edited
    assert notion_mirror._pending(conn, False) == pending
    assert conn.execute("SELECT COUNT(*) FROM ripple_queue").fetchone()[0] == 0
    day, set_at, bid = raw(conn, 5)
    assert (day, bid) == ("2026-11-27", r["batch_id"]) and set_at
    u = json.loads(conn.execute("SELECT undo_json FROM batches WHERE id = ?", (r["batch_id"],)).fetchone()[0])
    assert u == [{"task_id": 5, "plan": {"old": None, "new": "2026-11-27"}, "batch_id": r["batch_id"]}]
    r2 = plan(conn, 5, "2026-11-30")                                             # a move: old is the live day, as JSON
    assert plan_changes(conn, r2["batch_id"]) == [(5, "planned", json.dumps("2026-11-27"), json.dumps("2026-11-30"))]
    r3 = plan(conn, 5, None)                                                     # a clear: new is null, the row is gone
    assert plan_changes(conn, r3["batch_id"]) == [(5, "planned", json.dumps("2026-11-30"), None)]
    assert raw(conn, 5) is None and plans.of(conn) == {}


def test_plan_is_an_op_and_nothing_else():
    assert "plan" in batches.OPS and "plan" not in batches.RECORD_OPS
    assert "plan" not in batches.SETTABLE | batches.CREATABLE and batches.PLAN_FIELD not in batches.SETTABLE | batches.CREATABLE


def test_the_day_is_checked_in_the_op(conn):
    mk(conn, 5)
    for d in (TODAY, TODAY + timedelta(days=366)):
        r = plan(conn, 5, d.isoformat())
        assert r["applied"] == 1 and r["skipped"] == [] and plans.of(conn) == {5: d.isoformat()}
    cases = [((TODAY - timedelta(days=1)).isoformat(), "A plan is for today or a later day."),
             ((TODAY + timedelta(days=367)).isoformat(), "A plan is at most a year ahead.")]
    cases += [(bad, plans.SHAPE) for bad in ("2026-13-01", "thu", "2026-12-3", 5, "20261203", "2026-W49-4", True, ["2026-11-27"])]
    for day, why in cases:
        r = plan(conn, 5, day)
        assert (r["batch_id"], r["applied"], r["skipped"]) == (None, 0, [{"task_id": 5, "why": why}]), day
    r = batches.apply(conn, [{"op": "plan", "task_id": 5, "fields": {}}], "ui", TODAY)
    assert r["skipped"] == [{"task_id": 5, "why": plans.SHAPE}]
    r = batches.apply(conn, [{"op": "plan", "task_id": 5}], "ui", TODAY)
    assert r["skipped"] == [{"task_id": 5, "why": plans.SHAPE}]
    r = batches.apply(conn, [{"op": "plan", "fields": {"day": "2026-11-27"}}], "ui", TODAY)
    assert r["skipped"] == [{"task_id": None, "why": batches.NO_PLAN_TASK}]
    r = batches.apply(conn, [{"op": "plan", "task_id": True, "fields": {"day": "2026-11-27"}}], "ui", TODAY)
    assert r["skipped"] == [{"task_id": True, "why": batches.NO_PLAN_TASK}]
    r = batches.apply(conn, [{"op": "plan", "task_id": "nope", "fields": {"day": "2026-11-27"}}], "ui", TODAY)
    assert r["skipped"] == [{"task_id": "nope", "why": "no task made in this batch has ref 'nope'"}]
    r = plan(conn, 99, "2026-11-27")
    assert r["skipped"] == [{"task_id": 99, "why": "no such task"}]
    assert plans.of(conn) == {5: (TODAY + timedelta(days=366)).isoformat()}
    assert plans.problem("2026-11-26", TODAY) is None and plans.problem(None, TODAY) == plans.SHAPE


def test_only_an_open_task_takes_a_plan_and_a_closed_one_keeps_its_own(conn):
    mk(conn, 5)
    plan(conn, 5, "2026-11-27")
    batches.apply(conn, [{"op": "done", "task_id": 5}], "ui", TODAY)
    assert raw(conn, 5)[0] == "2026-11-27"
    assert plans.of(conn) == {} and plans.live_day(conn, 5) == "2026-11-27"
    row = get_task(conn, 5)
    assert plans.attach(conn, [row]) == [row] and plans.FIELD not in row
    assert plans.open_rows(conn) == []
    r = plan(conn, 5, "2026-11-28")
    assert r["skipped"] == [{"task_id": 5, "why": "Task-5 is done; a plan is for an open task"}] and r["batch_id"] is None
    r = plan(conn, 5, None)
    assert r["skipped"] == [{"task_id": 5, "why": "Task-5 is done; a plan is for an open task"}]
    batches.apply(conn, [{"op": "reopen", "task_id": 5}], "ui", TODAY)
    assert plans.of(conn) == {5: "2026-11-27"}
    assert plans.open_rows(conn, task_id=5)[0][plans.FIELD] == "2026-11-27"


def test_the_same_day_or_a_clear_of_nothing_writes_no_batch(conn):
    mk(conn, 5)
    n = conn.execute("SELECT COUNT(*) FROM batches").fetchone()[0]
    r = plan(conn, 5, None)
    assert (r["batch_id"], r["applied"], r["skipped"]) == (None, 0, [])
    assert plan(conn, 5, "2026-11-27")["batch_id"] is not None
    r = plan(conn, 5, "2026-11-27")
    assert (r["batch_id"], r["applied"], r["skipped"]) == (None, 0, [])
    assert conn.execute("SELECT COUNT(*) FROM batches").fetchone()[0] == n + 1
    assert len(plan_changes(conn)) == 1


# --- undo -------------------------------------------------------------------------------------------------------------------

def test_undo_restores_the_day_it_replaced_and_skips_a_plan_changed_since(conn):
    mk(conn, 5)
    a = plan(conn, 5, "2026-11-27")["batch_id"]
    conn.execute("UPDATE task_plans SET set_at = '2026-11-20T10:00:00+00:00' WHERE task_id = 5")   # a stamp the undo must bring back
    conn.commit()
    was = raw(conn, 5)
    assert was == ("2026-11-27", "2026-11-20T10:00:00+00:00", a)
    b = plan(conn, 5, "2026-11-30")["batch_id"]
    u = batches.undo(conn, b)
    assert (u["undone"], u["restored"], u["skipped"]) == (True, 1, [])
    assert raw(conn, 5) == was
    c = plan(conn, 5, "2026-12-01")["batch_id"]
    u = batches.undo(conn, a)
    assert u["undone"] is False and u["restored"] == 0
    assert u["skipped"] == [{"task_id": 5, "why": "Task-5: its plan was changed after this batch; left as it is"}]
    assert conn.execute("SELECT undone_at FROM batches WHERE id = ?", (a,)).fetchone()[0] is None
    assert raw(conn, 5)[0::2] == ("2026-12-01", c)
    assert batches.undo(conn, c)["restored"] == 1 and raw(conn, 5) == was            # C undone: A's row again, so A can go
    assert batches.undo(conn, a)["undone"] is True and raw(conn, 5) is None


def test_undo_of_a_clear_brings_a_passed_plan_back(conn):
    mk(conn, 5)
    plan(conn, 5, "2026-11-27")
    was = raw(conn, 5)
    later = date(2026, 11, 29)                                                   # the plan has passed by the clear
    b = plan(conn, 5, None, today=later)["batch_id"]
    assert raw(conn, 5) is None
    u = batches.undo(conn, b)
    assert (u["undone"], u["restored"], u["skipped"]) == (True, 1, [])
    assert raw(conn, 5) == was and plans.of(conn) == {5: "2026-11-27"}


def test_a_clear_undone_after_a_new_plan_is_skipped(conn):
    mk(conn, 5)
    plan(conn, 5, "2026-11-27")
    b = plan(conn, 5, None)["batch_id"]
    plan(conn, 5, "2026-11-28")
    u = batches.undo(conn, b)
    assert u["undone"] is False and u["skipped"] == [{"task_id": 5, "why": batches.PLAN_CHANGED.format(tid=5)}]
    assert raw(conn, 5)[0] == "2026-11-28"


def test_a_malformed_plan_undo_entry_is_unknown(conn):
    mk(conn, 5)
    b = plan(conn, 5, "2026-11-27")["batch_id"]
    for bad in ({"task_id": 5, "plan": {"old": "x", "new": "2026-11-27"}, "batch_id": b},
                {"task_id": 5, "plan": "2026-11-27", "batch_id": b},
                {"task_id": "5", "plan": {"old": None, "new": "2026-11-27"}, "batch_id": b}):
        conn.execute("UPDATE batches SET undo_json = ?, undone_at = NULL WHERE id = ?", (json.dumps([bad]), b))
        conn.commit()
        u = batches.undo(conn, b)
        assert u["skipped"][0]["why"] == batches.UNKNOWN_UNDO and raw(conn, 5)[0] == "2026-11-27", bad


def test_a_create_and_its_plan_travel_in_one_batch_and_one_undo(conn):
    r = batches.apply(conn, [{"op": "create", "fields": {"name": "Draft the poster", "ref": "new"}},
                             {"op": "plan", "task_id": "new", "fields": {"day": "2026-11-28"}}], "ui", TODAY)
    nid = r["created"][0]
    assert r["skipped"] == [] and r["applied"] == 2 and r["refs"] == {"new": nid}
    assert plans.of(conn) == {nid: "2026-11-28"} and raw(conn, nid)[2] == r["batch_id"]
    u = batches.undo(conn, r["batch_id"])
    assert u["undone"] is True and u["skipped"] == []
    t = get_task(conn, nid)
    assert (t["status"], t["closed_by"]) == ("dropped", "undo") and raw(conn, nid) is None


# --- a merge (C8) -----------------------------------------------------------------------------------------------------------

def merge(conn, goes, keep):
    return batches.apply(conn, [{"op": "merge", "task_id": goes, "fields": {"into": keep}}], "ui", TODAY)


def test_a_merge_carries_the_duplicates_plan_to_a_survivor_with_none(conn):
    mk(conn, 5)
    mk(conn, 6)
    plan(conn, 5, "2026-11-28")
    m = merge(conn, 5, 6)
    assert m["applied"] == 1 and m["skipped"] == []
    assert plans.of(conn) == {6: "2026-11-28"}
    assert raw(conn, 5)[0] == "2026-11-28" and raw(conn, 6)[0::2] == ("2026-11-28", m["batch_id"])   # the duplicate's row stays as its record
    assert plan_changes(conn, m["batch_id"]) == [(6, "planned", None, json.dumps("2026-11-28"))]
    u = batches.undo(conn, m["batch_id"])
    assert u["undone"] is True and u["skipped"] == []
    assert raw(conn, 6) is None and plans.of(conn) == {5: "2026-11-28"}


def test_a_merge_carries_a_passed_plan(conn):
    mk(conn, 5)
    mk(conn, 6)
    plan(conn, 5, "2026-11-20", today=date(2026, 11, 20))
    merge(conn, 5, 6)
    assert plans.of(conn) == {6: "2026-11-20"}


def test_a_merge_keeps_the_survivors_own_plan(conn):
    mk(conn, 5)
    mk(conn, 6)
    plan(conn, 5, "2026-11-28")
    plan(conn, 6, "2026-11-30")
    was = raw(conn, 6)
    m = merge(conn, 5, 6)
    assert m["applied"] == 1 and plans.of(conn) == {6: "2026-11-30"} and raw(conn, 6) == was
    assert plan_changes(conn, m["batch_id"]) == []
    batches.undo(conn, m["batch_id"])
    assert plans.of(conn) == {5: "2026-11-28", 6: "2026-11-30"}


def test_a_merge_of_an_unplanned_duplicate_writes_no_plan(conn):
    mk(conn, 5)
    mk(conn, 6)
    m = merge(conn, 5, 6)
    assert plan_changes(conn, m["batch_id"]) == [] and plans.of(conn) == {}


# --- the reads --------------------------------------------------------------------------------------------------------------

def test_an_older_builds_undo_leaves_a_row_that_is_not_live(conn):
    mk(conn, 5)
    mk(conn, 6)
    a = plan(conn, 5, "2026-11-27")["batch_id"]
    plan(conn, 6, "2026-11-28")
    conn.execute("UPDATE batches SET undone_at = ? WHERE id = ?", (now_iso(), a))           # an older build marked the batch, left the row
    conn.commit()
    assert raw(conn, 5) is not None
    assert plans.of(conn) == {6: "2026-11-28"} and plans.of(conn, [5]) == {} and plans.live_day(conn, 5) is None
    row = get_task(conn, 5)
    plans.attach(conn, [row])
    assert plans.FIELD not in row
    got = {r["id"]: r for r in plans.open_rows(conn)}
    assert plans.FIELD not in got[5] and got[6][plans.FIELD] == "2026-11-28"
    r = plan(conn, 5, "2026-11-29")                                             # the dead row is replaced; its undo restores it as it was
    assert plan_changes(conn, r["batch_id"]) == [(5, "planned", None, json.dumps("2026-11-29"))]
    batches.undo(conn, r["batch_id"])
    assert raw(conn, 5)[0::2] == ("2026-11-27", a) and plans.live_day(conn, 5) is None


def test_open_rows_is_the_old_read_with_the_key_only_where_a_plan_lives(conn):
    for i, due in ((5, None), (6, "2026-11-30"), (7, "2026-11-28"), (8, None)):
        mk(conn, i, due=due)
    mk(conn, 9, status="done")
    plan(conn, 6, "2026-11-27")
    old = rows(conn, "SELECT * FROM tasks WHERE status = 'open'")
    new = plans.open_rows(conn)
    assert [r["id"] for r in new] == [r["id"] for r in old]
    for o, n in zip(old, new):
        if n["id"] == 6:
            assert list(n) == list(o) + [plans.FIELD] and n[plans.FIELD] == "2026-11-27"
        else:
            assert n == o and list(n) == list(o)
    ordered = rows(conn, "SELECT * FROM tasks WHERE status = 'open' ORDER BY COALESCE(due, '9999'), id")
    assert [r["id"] for r in plans.open_rows(conn, ordered=True)] == [r["id"] for r in ordered]
    assert plans.open_rows(conn, task_id=9) == [] and plans.open_rows(conn, task_id=7) == rows(conn, "SELECT * FROM tasks WHERE id = 7")
    assert plans.attach(conn, []) == []
    rs = [get_task(conn, i) for i in (5, 6, 9)]
    plans.attach(conn, rs)
    assert [plans.FIELD in r for r in rs] == [False, True, False]


def test_group_of_and_not_on_a_day(conn):
    t = {"status": "open", plans.FIELD: TODAY.isoformat()}
    assert plans.group_of(t, "undated", TODAY) == "planned_today"
    assert plans.group_of(dict(t, planned="2026-11-20"), "soon", TODAY) == "planned_earlier"
    assert plans.group_of(dict(t, planned="2026-11-28"), "soon", TODAY) is None
    for dc in ("overdue", "today"):
        assert plans.group_of(t, dc, TODAY) is None
    assert plans.group_of(dict(t, status="done"), "undated", TODAY) is None
    assert plans.group_of({"status": "open"}, "undated", TODAY) is None
    assert plans.not_on_a_day({"status": "open"}, TODAY) is True
    assert plans.not_on_a_day(t, TODAY) is False
    assert plans.not_on_a_day({"status": "open", "snoozed_until": "2026-12-01"}, TODAY) is False
    assert plans.not_on_a_day({"status": "done"}, TODAY) is False


# --- changed since, the tray ------------------------------------------------------------------------------------------------

def test_neither_reader_calls_it_changed_since(conn, cfg):
    mk(conn, 5)
    add = batches.apply(conn, [{"op": "set", "task_id": 5, "fields": {"effort": "M"}}], "ui", TODAY)["batch_id"]
    since = "2000-01-01T00:00:00+00:00"
    plan(conn, 5, "2026-11-27")
    plan(conn, 5, "2026-11-28", source="ui")
    rs = relations.annotate(conn, [get_task(conn, 5)], cfg)
    for compared in (False, True):
        changed, _ = views.changed_since(conn, rs, since=since, compared_only=compared)
        assert "planned" not in changed.get(5, []), changed
    assert A.changed_since(conn, 5, add) is False
    held = re.search(r"NOT IN \(([^)]*)\)", inspect.getsource(A.changed_since)).group(1)
    assert tuple(x.strip().strip("'") for x in held.split(",")) == batches.NOT_CHANGES == ("time", "answer", "tags", "planned")
    batches.apply(conn, [{"op": "set", "task_id": 5, "fields": {"name": "Made-up task renamed"}}], "ui", TODAY)
    assert A.changed_since(conn, 5, add) is True


def test_a_plan_row_in_the_tray_decides_nothing_and_applies(conn, cfg):
    mk(conn, 7)
    e = {"task_id": 7, "op": "plan", "fields": {"day": "2026-11-27"}}
    assert tray.clean_entry("7:plan", e)["op"] == "plan"
    assert tray.decides_of("7:plan", e) is None
    tray.write(conn, [{"put": "7:plan", "entry": e}], "page")
    conn.commit()
    res = tray.apply(conn, cfg, TODAY, source="ui")
    assert res["applied"] == 1 and plans.of(conn) == {7: "2026-11-27"}


# --- C6: a planned task does not fade ---------------------------------------------------------------------------------------

def fading_world(conn, cfg):
    """Task-5: an undated backlog task quiet for 30 days, decided on then, offered 10 days ago (so it fades tonight)."""
    quiet = (TODAY - timedelta(days=30)).isoformat()
    mk(conn, 5, created_at=quiet + "T00:00:00+00:00", edited_at=quiet + "T00:00:00+00:00", last_mention_at=quiet,
       last_reviewed_at=quiet, last_offered_at=(TODAY - timedelta(days=10)).isoformat())
    mk(conn, 8, due="2026-12-20", last_reviewed_at=TODAY.isoformat())               # a quiet neighbour Review does not offer
    t = rows(conn, "SELECT * FROM tasks WHERE id = 5")[0]
    assert lifecycle.fade_at(t, cfg) < TODAY                                         # the world is what the docstring says


def reasons_of(conn, cfg, tid):
    got = [i for i in review_queue.items(conn, cfg, TODAY)["tasks"] if i["task"]["id"] == tid]
    return got[0]["reasons"] if got else []


def test_a_planned_task_neither_fades_nor_is_warned_and_clearing_restores_both(conn, cfg):
    fading_world(conn, cfg)
    assert [x[:2] for x in lifecycle.expire(plans.open_rows(conn), TODAY, cfg)] == [(5, "faded")]
    assert "fading" in reasons_of(conn, cfg, 5)
    n = review_queue.count(conn, cfg, TODAY)
    for when in (TODAY, TODAY - timedelta(days=3)):                                  # today's plan, then a passed one
        plan(conn, 5, when.isoformat(), today=when)
        assert lifecycle.expire(plans.open_rows(conn), TODAY, cfg) == []
        assert "fading" not in reasons_of(conn, cfg, 5)
        assert review_queue.count(conn, cfg, TODAY) == n - 1
        assert relations.decorate(conn, plans.open_rows(conn, task_id=5), TODAY, cfg)[0]["fade_at"] is None
        item = review_queue.task_item(conn, cfg, TODAY, 5)
        assert "fading" not in item["reasons"] and item["task"][plans.FIELD] == when.isoformat()
    plan(conn, 5, None, today=TODAY)
    assert [x[:2] for x in lifecycle.expire(plans.open_rows(conn), TODAY, cfg)] == [(5, "faded")]
    assert "fading" in reasons_of(conn, cfg, 5) and review_queue.count(conn, cfg, TODAY) == n
    assert "fading" in review_queue.task_item(conn, cfg, TODAY, 5)["reasons"]
    hard = (TODAY - timedelta(days=20)).isoformat()                                  # past its last call, offered since
    mk(conn, 6, due=hard, hard=1, last_offered_at=(TODAY - timedelta(days=5)).isoformat())
    plan(conn, 6, TODAY.isoformat())
    assert (6, "lapsed") in [x[:2] for x in lifecycle.expire(plans.open_rows(conn), TODAY, cfg)]


def test_the_nightly_expire_reads_the_plan(conn, cfg, tmp_path):
    from factotum import scheduler
    fading_world(conn, cfg)
    plan(conn, 5, TODAY.isoformat())
    s = scheduler.Scheduler.__new__(scheduler.Scheduler)
    s.conn = conn
    assert lifecycle.expire(s._open(cfg), TODAY, cfg) == []
    assert s._open(cfg)[0][plans.FIELD] == TODAY.isoformat()


SNAP_TABLES = ("stats_days", "stats_day_counts", "stats_day_tasks")
SNAP_AT = datetime(2026, 11, 27, 11, 30, tzinfo=timezone.utc)


def snapshot(conn, cfg):
    """The night's snapshot of TODAY, taken afresh: its three tables emptied first (it writes once a day), never committed."""
    for t in SNAP_TABLES:
        conn.execute(f"DELETE FROM {t}")
    stats_snapshot.take(conn, cfg, TODAY, now_utc=SNAP_AT)
    return {t: [tuple(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY rowid")] for t in SNAP_TABLES}


def snap_counts(conn):
    return json.loads(conn.execute("SELECT counts_json FROM stats_day_counts WHERE day = ? AND scope_kind = 'all' AND scope = 'all'",
                                   (TODAY.isoformat(),)).fetchone()[0])


def test_the_nightly_snapshot_reads_the_plan_as_review_does(conn, cfg):
    fading_world(conn, cfg)
    snapshot(conn, cfg)
    assert snap_counts(conn)["fading_soon"] == 1                                    # without a plan the task is fading
    plan(conn, 5, TODAY.isoformat())
    snapshot(conn, cfg)
    c = snap_counts(conn)
    assert c["fading_soon"] == 0 and c["review_reasons"].get("fading", 0) == 0
    assert c["review_queue"] == len(review_queue.queue(conn, cfg, TODAY))
    assert c["review_queue"] == review_queue.count(conn, cfg, TODAY) - review_queue.card_count(conn) - review_queue.followup_count(conn, cfg, TODAY)
    in_review, reasons = conn.execute("SELECT in_review, reasons_json FROM stats_day_tasks WHERE day = ? AND task_id = 5",
                                      (TODAY.isoformat(),)).fetchone()
    assert (in_review, json.loads(reasons)) == (0, [])


def test_with_no_plans_the_snapshot_is_as_before(conn, cfg, monkeypatch):
    fading_world(conn, cfg)
    mk(conn, 6, due=(TODAY - timedelta(days=20)).isoformat(), hard=1, last_offered_at=(TODAY - timedelta(days=5)).isoformat())
    mk(conn, 7, due=(TODAY - timedelta(days=2)).isoformat(), effort="S")
    mk(conn, 9)
    plan(conn, 9, "2026-11-27")                                                      # a closed task's plan and an older build's undone one
    batches.apply(conn, [{"op": "done", "task_id": 9}], "ui", TODAY)
    b = plan(conn, 7, "2026-11-28")["batch_id"]
    conn.execute("UPDATE batches SET undone_at = ? WHERE id = ?", (now_iso(), b))
    conn.commit()
    now = snapshot(conn, cfg)
    assert now["stats_day_tasks"]

    def old(c, task_id=None, ordered=False):
        assert task_id is None and not ordered
        return rows(c, "SELECT * FROM tasks WHERE status = 'open'")
    monkeypatch.setattr(plans, "open_rows", old)
    assert snapshot(conn, cfg) == now


def _as_json(v):
    return json.dumps(v, sort_keys=True, default=str)


def test_with_no_plans_review_reads_as_before(conn, cfg, monkeypatch):
    fading_world(conn, cfg)
    mk(conn, 6, due=(TODAY - timedelta(days=20)).isoformat(), hard=1, last_offered_at=(TODAY - timedelta(days=5)).isoformat())
    mk(conn, 7, due=(TODAY - timedelta(days=2)).isoformat())
    mk(conn, 9)
    mk(conn, 10, status="done")
    plan(conn, 9, "2026-11-27")                                                      # a closed task's plan and an older build's undone one
    batches.apply(conn, [{"op": "done", "task_id": 9}], "ui", TODAY)
    b = plan(conn, 7, "2026-11-28")["batch_id"]
    conn.execute("UPDATE batches SET undone_at = ? WHERE id = ?", (now_iso(), b))
    conn.commit()

    def look():
        it = review_queue.items(conn, cfg, TODAY)
        return (_as_json(it), review_queue.count(conn, cfg, TODAY), _as_json(lifecycle.expire(plans.open_rows(conn), TODAY, cfg)),
                _as_json(review_queue.task_item(conn, cfg, TODAY, 5)), _as_json(review_queue.queue(conn, cfg, TODAY)))
    now = look()

    def old(c, task_id=None, ordered=False):
        assert not ordered
        if task_id is not None:
            return rows(c, "SELECT * FROM tasks WHERE id = ? AND status = 'open'", (task_id,))
        return rows(c, "SELECT * FROM tasks WHERE status = 'open'")
    monkeypatch.setattr(plans, "open_rows", old)
    assert look() == now


def test_a_passed_plan_leaves_due_class_and_the_score_as_they_were(conn, cfg):
    mk(conn, 5, due=(TODAY + timedelta(days=2)).isoformat(), hard=0)
    mk(conn, 6, due=(TODAY - timedelta(days=1)).isoformat(), hard=1)
    back = TODAY - timedelta(days=3)
    for tid in (5, 6):
        plan(conn, tid, back.isoformat(), today=back)
    planned = plans.open_rows(conn)
    assert all(r[plans.FIELD] == back.isoformat() for r in planned)
    bare = [{k: v for k, v in r.items() if k != plans.FIELD} for r in plans.open_rows(conn)]
    for p, b in zip(planned, bare):
        assert definitions.due_class(p, TODAY, cfg) == definitions.due_class(b, TODAY, cfg)
    relations.scored(conn, planned, TODAY, cfg)
    relations.scored(conn, bare, TODAY, cfg)
    for p, b in zip(planned, bare):
        assert (p["score"], p["priority"], p["score_reasons"]) == (b["score"], b["priority"], b["score_reasons"])


# --- Stats (C9) -------------------------------------------------------------------------------------------------------------

PARAMS = ({}, {"period": "all"}, {"period": "last_week"}, {"compare": True}, {"split": "project"}, {"split": "area"},
          {"split": "source", "compare": True}, {"split": "type"}, {"split": "skill"}, {"split": "signal"},
          {"period": "custom", "from": "2026-11-03", "to": "2026-11-09", "split": "project"})


def test_a_plan_moves_no_stats_figure(conn, cfg):
    """Each of the three exclusions is needed here (checked by removing each in turn: People's "touched", the changes by source
    of What Claude proposed, Rhythm's `applies`): one plan-only batch falls on a day of the range with no other batch, on a task
    with a counterpart that nothing else touched in the range."""
    W.build(conn, cfg)
    quiet = W._task(conn, 9500, "Ask about the made-up form", source="Manual", counterpart="Pat Example", created_at=W.at("2026-10-10"))
    conn.commit()
    busy = {r[0] for r in conn.execute("SELECT DISTINCT substr(created_at, 1, 10) FROM batches")}
    free = [d for d in (date(2026, 11, n).isoformat() for n in range(2, 26)) if d not in busy]
    assert free, "the world has a day of the range with no batch"
    month = {"period": "this_month"}
    before = [stats.run(conn, cfg, dict(month, **p), W.TODAY) for p in PARAMS]
    open_ids = [r[0] for r in conn.execute("SELECT id FROM tasks WHERE status = 'open' AND id != ? ORDER BY id LIMIT 2", (quiet,))]
    assert len(open_ids) == 2
    page = {"applied_by": "page"}
    a, b = open_ids

    def act(tid, day, on):
        return W._act(conn, cfg, [{"op": "plan", "task_id": tid, "fields": {"day": day}}], "ui", on, cause=page)
    assert act(quiet, "2026-11-27", free[0])["applied"] == 1                         # a plan-only batch alone on its day
    assert act(a, "2026-11-24", "2026-11-20")["applied"] == 1                       # a plan
    act(b, "2026-11-21", "2026-11-21")
    clear = act(b, None, "2026-11-23")["batch_id"]
    assert batches.undo(conn, clear)["undone"] is True                              # a passed plan restored by an undo
    assert act(a, None, "2026-11-25")["applied"] == 1                               # a clear
    assert plans.of(conn) == {b: "2026-11-21", quiet: "2026-11-27"}
    after = [stats.run(conn, cfg, dict(month, **p), W.TODAY) for p in PARAMS]
    moved = []
    for p, x, y in zip(PARAMS, before, after):
        for k in ("params", "range", "coverage"):
            if x[k] != y[k]:
                moved.append((json.dumps(p, sort_keys=True), k))
        for name in sorted(set(x["panels"]) | set(y["panels"])):
            if x["panels"].get(name) != y["panels"].get(name):
                moved.append((json.dumps(p, sort_keys=True), name))
    assert moved == []


def test_a_plan_moves_no_public_or_resume_figure(conn, cfg):
    import resume_world as RW
    rcfg = RW.resume_cfg(cfg)
    RW.build(conn, rcfg)
    spans = ({"period": "all"}, {"period": "custom", "from": "2026-11-20", "to": "2026-11-26"})

    def look():
        rec = stats.read(conn, rcfg)
        return [stats.compute(stats.select(rec, rcfg, aud), rcfg, dict(p), W.TODAY, audience=aud)
                for aud in ("public", "resume") for p in spans]
    before = look()
    open_ids = [r[0] for r in conn.execute("SELECT id FROM tasks WHERE status = 'open' ORDER BY id")]
    assert len(open_ids) >= 2
    for tid in open_ids:
        W._act(conn, rcfg, [{"op": "plan", "task_id": tid, "fields": {"day": "2026-11-24"}}], "ui", "2026-11-22", cause={"applied_by": "page"})
    assert len(plans.of(conn)) == len(open_ids)
    assert look() == before


# --- guards -----------------------------------------------------------------------------------------------------------------

def test_only_batches_writes_task_plans():
    write = re.compile(r"\b(INSERT\s+(OR\s+\w+\s+)?INTO|UPDATE|DELETE\s+FROM|REPLACE\s+INTO)\s+task_plans\b", re.I)
    found = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "factotum").rglob("*.py") if write.search(p.read_text(encoding="utf-8")))
    assert found == ["factotum/batches.py"]
    text = (ROOT / "factotum" / "batches.py").read_text(encoding="utf-8")
    writers = set()
    for m in write.finditer(text):
        head = text.rfind("\ndef ", 0, m.start())
        writers.add(re.match(r"\ndef (\w+)", text[head:]).group(1))
    assert writers == {"_plan_write", "_undo_plan"}


def test_no_review_module_names_task_plans():
    f = ROOT / "factotum"
    files = sorted(f.glob("review_*.py")) + [f / "walk.py", f / "followups.py", f / "aloud" / "turns.py", f / "aloud" / "match.py"]
    assert len(files) > 6
    for p in files:
        assert "task_plans" not in p.read_text(encoding="utf-8"), p.name


def test_the_readers_call_plans_as_a_module_attribute():
    for p in (ROOT / "factotum").rglob("*.py"):
        assert not re.search(r"from\s+\.+plans\s+import|from\s+factotum\.plans\s+import", p.read_text(encoding="utf-8")), p.name


def test_the_fixed_sentences_pass_the_forbidden_words():
    said = [*plans.WORDS.values(), plans.PAST, plans.FAR, plans.CLOSED, plans.SHAPE, batches.PLAN_CHANGED, batches.NO_PLAN_TASK]
    assert plans.WORDS == {"past": plans.PAST, "far": plans.FAR}
    for s in said:
        for w in FORBIDDEN:
            assert not re.search(rf"\b{w}\b", s, re.I), (w, s)
