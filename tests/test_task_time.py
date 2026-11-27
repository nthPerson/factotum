"""Task stats 1a, Task 4: the three record ops (time_answer, start_mark, followup_answer), their undo, the two readers of
"changed since", factotum/task_records.py and the two task routes."""
import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from conftest import task
from factotum import batches, chat, definitions as D, mcp_server as M, notion_mirror, planner, relations, stats_snapshot as SS, sync_file, \
    task_records as TR, tray, views
from factotum.api import NOT_PRESS, PRESS_ROUTES, create_app
from factotum.db import connect, get_task, upsert_task

from test_assist_turn import db, s  # noqa: F401: fixtures by name, for the voice's undo of an add
from test_assist_add import made_by_turn

TODAY = date(2026, 11, 20)
BOUNDS = D.time_bounds({})


def mk(conn, i=5, **kw):
    upsert_task(conn, task(id=i, name=f"t{i}", **kw))
    conn.commit()


def done(conn, i=5, **kw):
    mk(conn, i, status="done", completed_at="2026-11-19T10:00:00+00:00", closed_by="ui", **kw)


def ans(conn, tid, bucket, how="close", bounds=BOUNDS):
    return batches.apply(conn, [{"op": "time_answer", "task_id": tid, "fields": {"bucket": bucket, "how": how}}], "ui", TODAY, time_bounds=bounds)


def rows_of(conn, table):
    return [dict(r) for r in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]


# --- the ops ---------------------------------------------------------------------------------------------------------------

def test_the_ops_apply_on_a_task_that_is_already_closed(conn):
    done(conn, 5)
    mk(conn, 6, status="dropped", completed_at="2026-11-19T10:00:00+00:00", closed_by="ui", effort="L")
    mk(conn, 7)
    done(conn, 8)
    r = ans(conn, 5, "hour")
    assert r["applied"] == 1 and r["skipped"] == []
    r = batches.apply(conn, [{"op": "followup_answer", "task_id": 6, "fields": {"kind": "dropped", "answer": "no_time", "how": "review"}}], "ui", TODAY)
    assert r["applied"] == 1
    for tid in (7, 8):
        assert batches.apply(conn, [{"op": "start_mark", "task_id": tid}], "ui", TODAY)["applied"] == 1
    ch = [(c["task_id"], c["field"], json.loads(c["new"])) for c in conn.execute("SELECT * FROM changes ORDER BY id")]
    assert ch[0] == (5, "time", {"kind": "took", "bucket": "hour", "how": "close"})
    assert ch[1] == (6, "answer", {"kind": "dropped", "answer": "no_time"})
    assert [c[:2] for c in ch[2:]] == [(7, "time"), (8, "time")] and ch[2][2]["kind"] == "start" and ch[2][2]["at"]
    assert len(rows_of(conn, "task_time")) == 3 and len(rows_of(conn, "task_answers")) == 1


def test_the_bounds_are_stored_and_survive_a_change_of_the_working_day(conn):
    done(conn, 5)
    done(conn, 6)
    ans(conn, 5, "day")
    other = D.time_bounds({"stats": {"time": {"day_minutes": [300, 600]}}})
    assert other["day"] != (270, 720)
    ans(conn, 6, "unsure", bounds=other)
    r5, r6 = TR.live(conn, "task_time", 5, "took"), TR.live(conn, "task_time", 6, "took")
    assert (r5["lo_min"], r5["hi_min"]) == (270, 720)
    assert (r6["lo_min"], r6["hi_min"]) == (None, None)


def test_a_time_answer_without_the_callers_bounds_is_skipped(conn, cfg, tmp_path):
    done(conn, 5)
    r = batches.apply(conn, [{"op": "time_answer", "task_id": 5, "fields": {"bucket": "hour", "how": "close"}}], "ui", TODAY)
    assert r["applied"] == 0 and r["batch_id"] is None
    assert r["skipped"] == [{"task_id": 5, "why": "a time answer needs the caller's bounds"}]
    assert rows_of(conn, "batches") == [] and rows_of(conn, "task_time") == []
    client = TestClient(create_app(cfg, db_path=str(tmp_path / "a.db")))
    c = connect(tmp_path / "a.db")
    done(c, 5)
    res = client.post("/api/batches/apply", json={"changes": [{"op": "time_answer", "task_id": 5, "fields": {"bucket": "hour", "how": "close"}}],
                                                  "source": "ui"}).json()
    assert res["applied"] == 0 and rows_of(c, "task_time") == []


def test_a_second_answer_replaces_the_first_and_undo_restores_it(conn):
    done(conn, 5)
    b1 = ans(conn, 5, "hour")["batch_id"]
    r2 = ans(conn, 5, "day")
    assert r2["applied"] == 1
    assert TR.live(conn, "task_time", 5, "took")["bucket"] == "day"
    old = json.loads(conn.execute("SELECT old FROM changes WHERE batch_id = ?", (r2["batch_id"],)).fetchone()[0])
    assert old == {"kind": "took", "bucket": "hour", "how": "close"}
    u = batches.undo(conn, r2["batch_id"])
    assert u["undone"] is True and u["skipped"] == []
    live = TR.live(conn, "task_time", 5, "took")
    assert live["bucket"] == "hour" and live["batch_id"] == b1


def test_the_same_answer_twice_writes_nothing(conn):
    done(conn, 5)
    ans(conn, 5, "hour")
    before = (rows_of(conn, "batches"), rows_of(conn, "changes"), rows_of(conn, "task_time"))
    r = ans(conn, 5, "hour")
    assert r["applied"] == 0 and r["batch_id"] is None
    assert (rows_of(conn, "batches"), rows_of(conn, "changes"), rows_of(conn, "task_time")) == before


def test_undo_of_a_replaced_answer_is_skipped_and_says_so(conn):
    done(conn, 5)
    b1 = ans(conn, 5, "hour")["batch_id"]
    ans(conn, 5, "day")
    u = batches.undo(conn, b1)
    assert u["undone"] is False and u["restored"] == 0
    assert u["skipped"] == [{"task_id": 5, "why": "Task-5: the answer was changed after this batch; left as it is"}]
    assert TR.live(conn, "task_time", 5, "took")["bucket"] == "day"
    assert conn.execute("SELECT undone_at FROM batches WHERE id = ?", (b1,)).fetchone()[0] is None


def test_undo_marks_the_row_removed_and_never_deletes(conn):
    done(conn, 5)
    b = ans(conn, 5, "hour")["batch_id"]
    n = len(rows_of(conn, "task_time"))
    batches.undo(conn, b)
    assert len(rows_of(conn, "task_time")) == n
    assert rows_of(conn, "task_time")[0]["removed_batch_id"] == b
    assert TR.live(conn, "task_time", 5, "took") is None
    assert conn.execute("SELECT COUNT(*) FROM changes WHERE batch_id = ?", (b,)).fetchone()[0] == 1
    # an undo of a start mark and of a drop reason removes exactly its own row too
    mk(conn, 6)
    mk(conn, 7, status="dropped", effort="L", closed_by="ui")
    bs = batches.apply(conn, [{"op": "start_mark", "task_id": 6}], "ui", TODAY)["batch_id"]
    bd = batches.apply(conn, [{"op": "followup_answer", "task_id": 7, "fields": {"kind": "dropped", "answer": "not_real", "how": "later"}}], "ui", TODAY)["batch_id"]
    batches.undo(conn, bs)
    assert TR.live(conn, "task_time", 6, "start") is None and TR.live(conn, "task_answers", 7, "dropped")["answer"] == "not_real"
    batches.undo(conn, bd)
    assert TR.live(conn, "task_answers", 7, "dropped") is None and len(rows_of(conn, "task_answers")) == 1
    assert len(rows_of(conn, "task_time")) == 2


def test_a_record_is_not_task_state(conn):
    done(conn, 5)
    conn.execute("UPDATE tasks SET mirrored_at = edited_at WHERE id = 5")
    conn.commit()
    edited = get_task(conn, 5)["edited_at"]
    for ch, kw in (({"op": "time_answer", "task_id": 5, "fields": {"bucket": "hour", "how": "close"}}, {"time_bounds": BOUNDS}),
                   ({"op": "start_mark", "task_id": 5}, {}),
                   ({"op": "followup_answer", "task_id": 5, "fields": {"kind": "dropped", "answer": "unsure", "how": "check"}}, {})):
        r = batches.apply(conn, [ch], "ui", TODAY, **kw)
        assert r["applied"] == 1 and r["ripple_queued"] == []
        assert get_task(conn, 5)["edited_at"] == edited
    assert notion_mirror._pending(conn, False) == []
    assert rows_of(conn, "ripple_queue") == []


def test_neither_reader_calls_it_changed_since(conn, cfg):
    mk(conn, 5)
    add = batches.apply(conn, [{"op": "set", "task_id": 5, "fields": {"effort": "M"}}], "ui", TODAY)["batch_id"]
    since = "2000-01-01T00:00:00+00:00"          # before every batch: whatever a reader calls a change, it lists
    batches.apply(conn, [{"op": "start_mark", "task_id": 5}], "ui", TODAY)
    ans(conn, 5, "hour")
    rows = relations.annotate(conn, [get_task(conn, 5)], cfg)
    from factotum.aloud import assist as A
    for compared in (False, True):
        changed, _ = views.changed_since(conn, rows, since=since, compared_only=compared)
        assert not ({"time", "answer"} & set(changed[5])), changed
    assert A.changed_since(conn, 5, add) is False
    batches.apply(conn, [{"op": "set", "task_id": 5, "fields": {"name": "renamed"}}], "ui", TODAY)
    assert A.changed_since(conn, 5, add) is True


def test_the_voices_undo_of_an_add_still_drops_the_task_after_a_record(s, db):  # noqa: F811
    s.say("add a task to call the dentist")
    t = made_by_turn(s, s.seq)
    c = connect(db)
    assert batches.apply(c, [{"op": "start_mark", "task_id": t["id"]}], "ui", TODAY)["applied"] == 1
    c.close()
    s.say("undo")
    assert s.read(lambda c: c.execute("SELECT status FROM tasks WHERE id = ?", (t["id"],)).fetchone()[0]) == "dropped"


def test_no_outside_path_can_send_a_record_op(cfg, tmp_path):
    for ops in (M.STAGE_OPS, chat.CHAT_OPS, planner.TASK_OPS | planner.LINK_OPS, sync_file.INSTRUCTION_OPS):
        assert not (batches.RECORD_OPS & set(ops))
    assert not (set(batches.RECORD_FIELDS) & (batches.SETTABLE | batches.CREATABLE))
    p = tmp_path / "s.db"
    c = connect(p)
    from factotum.db import init_db
    init_db(c)
    done(c, 5)
    ctx = M.Context(connect(p), cfg, run_dir=tmp_path / "r", writer=lambda: connect(p))
    for op in sorted(batches.RECORD_OPS):
        with pytest.raises(M.ToolError, match=op):
            M.stage_changes(ctx, {"changes": [{"op": op, "task_id": 5, "fields": {"bucket": "hour", "how": "close"}}]})


def test_a_tray_row_holding_a_record_op_decides_nothing():
    entry = {"op": "time_answer", "task_id": 5, "fields": {"bucket": "hour", "how": "close"}}
    assert tray.clean_entry("5", entry)["op"] == "time_answer"
    assert tray.decides_of("5", entry) is None
    row = task(id=5, status="done")
    assert views.overlay([row], [("5", entry)], lambda i: None) == [row]


def test_a_bad_value_is_skipped_with_a_reason(conn):
    done(conn, 5)
    for ch, kw in (({"op": "time_answer", "task_id": 5, "fields": {"bucket": "2 hours", "how": "close"}}, {"time_bounds": BOUNDS}),
                   ({"op": "followup_answer", "task_id": 5, "fields": {"kind": "tag", "answer": "no_time", "how": "review"}}, {}),
                   ({"op": "start_mark", "task_id": 99}, {})):
        r = batches.apply(conn, [ch], "ui", TODAY, **kw)
        assert r["applied"] == 0 and r["batch_id"] is None and r["skipped"] and r["skipped"][0]["why"]
    assert rows_of(conn, "task_time") == [] and rows_of(conn, "task_answers") == [] and rows_of(conn, "batches") == []


def test_live_means_not_removed_and_its_batch_not_undone(conn):
    done(conn, 5)
    b = ans(conn, 5, "hour")["batch_id"]
    conn.execute("UPDATE batches SET undone_at = '2026-11-20T00:00:00+00:00' WHERE id = ?", (b,))      # an older build's undo
    conn.commit()
    assert rows_of(conn, "task_time")[0]["removed_batch_id"] is None
    assert TR.live(conn, "task_time", 5, "took") is None and TR.answered(conn, 5, "took") is False
    r = ans(conn, 5, "hour")
    assert r["applied"] == 1
    assert TR.live(conn, "task_time", 5, "took")["batch_id"] == r["batch_id"]
    assert json.loads(conn.execute("SELECT old FROM changes WHERE batch_id = ?", (r["batch_id"],)).fetchone()[0] or "null") is None


def test_the_snapshot_and_live_agree_on_an_undone_batch(conn, cfg):
    done(conn, 5, effort="M")
    done(conn, 6, effort="M")
    b = ans(conn, 5, "hour")["batch_id"]
    ans(conn, 6, "day")
    conn.execute("UPDATE batches SET undone_at = '2026-11-20T00:00:00+00:00' WHERE id = ?", (b,))
    conn.commit()
    SS.take(conn, cfg, TODAY)
    c = json.loads(conn.execute("SELECT counts_json FROM stats_day_counts WHERE scope_kind = 'all'").fetchone()[0])
    assert c["finished_time"]["M"] == {"answered": 1, "unanswered": 1}
    assert TR.answered(conn, 5, "took") is False and TR.answered(conn, 6, "took") is True


def test_of_task(conn):
    done(conn, 5)
    assert TR.of_task(conn, 5) is None
    ans(conn, 5, "few_hours")
    o = TR.of_task(conn, 5)
    assert o["took"]["bucket"] == "few_hours" and o["took"]["how"] == "close" and o["took"]["at"] and o["started_at"] is None


# --- the routes -------------------------------------------------------------------------------------------------------------

@pytest.fixture
def api(cfg, tmp_path):
    client = TestClient(create_app(cfg, db_path=str(tmp_path / "a.db")))
    c = connect(tmp_path / "a.db")
    return client, c


def test_the_time_route_writes_one_ui_batch(api):
    client, c = api
    done(c, 5)
    r = client.post("/api/tasks/5/time", json={"bucket": "hour", "how": "close"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["applied"] == 1 and body["bucket"] == "hour" and type(body["batch_id"]) is int
    assert c.execute("SELECT source FROM batches WHERE id = ?", (body["batch_id"],)).fetchone()[0] == "ui"
    assert client.get("/api/tasks/5").json()["time"]["took"]["bucket"] == "hour"
    assert client.post(f"/api/batches/{body['batch_id']}/undo", json={}).json()["undone"] is True
    assert TR.live(c, "task_time", 5, "took") is None


def test_the_page_cannot_choose_the_bounds(api):
    client, c = api
    done(c, 5)
    r = client.post("/api/tasks/5/time", json={"bucket": "day", "how": "later", "lo_min": 1, "hi_min": 2})
    assert r.status_code == 200
    row = TR.live(c, "task_time", 5, "took")
    assert (row["lo_min"], row["hi_min"]) == (270, 720) and row["how"] == "later"


def test_the_time_route_refuses_a_task_that_is_not_finished(api):
    client, c = api
    mk(c, 5)
    mk(c, 6, status="dropped", closed_by="ui")
    mk(c, 7)
    b = client.post("/api/batches/apply", json={"changes": [{"op": "done", "task_id": 7}], "source": "ui"}).json()["batch_id"]
    client.post(f"/api/batches/{b}/undo", json={})
    for tid in (5, 6, 7):
        r = client.post(f"/api/tasks/{tid}/time", json={"bucket": "hour", "how": "close"})
        assert r.status_code == 409 and r.json()["detail"] == "Only a finished task takes a time answer."
    assert rows_of(c, "task_time") == []
    done(c, 8)
    assert client.post("/api/tasks/8/time", json={"bucket": "hour", "how": "review"}).status_code == 400
    assert client.post("/api/tasks/8/time", json={"bucket": "2 hours", "how": "close"}).status_code == 400
    assert client.post("/api/tasks/99/time", json={"bucket": "hour", "how": "close"}).status_code == 404
    assert rows_of(c, "task_time") == []


def test_the_start_route_marks_once(api):
    client, c = api
    mk(c, 5)
    a = client.post("/api/tasks/5/start", json={})
    assert a.status_code == 200
    a = a.json()
    assert type(a["batch_id"]) is int and a["already"] is False and a["at"]
    n = len(rows_of(c, "batches"))
    b = client.post("/api/tasks/5/start", json={}).json()
    assert b == {"batch_id": None, "at": a["at"], "already": True}
    assert len(rows_of(c, "batches")) == n
    assert client.get("/api/tasks/5").json()["time"]["started_at"] == a["at"]
    done(c, 6)
    r = client.post("/api/tasks/6/start", json={})
    assert r.status_code == 409 and r.json()["detail"] == "Only an open task is marked as being worked on."
    assert client.post("/api/tasks/99/start", json={}).status_code == 404


def test_a_task_without_a_record_answers_as_before(api):
    client, c = api
    mk(c, 5)
    assert "time" not in client.get("/api/tasks/5").json()


def test_the_two_routes_are_classified_as_no_press():
    assert ("POST", "/api/tasks/{task_id}/time") in NOT_PRESS and ("POST", "/api/tasks/{task_id}/start") in NOT_PRESS
    assert ("POST", "/api/tasks/{task_id}/time") not in PRESS_ROUTES
