"""Task stats 1b, Task 1: the `tag` op of batches.apply, its list-by-list undo, the two readers of "changed since", the tray,
the closed outside paths, a followup_answer of kind tag, and the opened task's tags."""
import copy
import inspect
import json
import re
from datetime import date

import pytest
from fastapi.testclient import TestClient

from conftest import task
from factotum import batches, chat, mcp_server as M, notion_mirror, planner, relations, tags, task_records as TR, tray, views
from factotum.aloud import assist as A
from factotum.api import create_app
from factotum.db import connect, get_task, init_db, upsert_task

from test_assist_turn import db, s  # noqa: F401: fixtures by name, for the voice's undo of an add
from test_assist_add import made_by_turn

TODAY = date(2026, 11, 27)
KEYS = {"type": frozenset({"writing", "study"}), "skill": frozenset({"python", "sql", "stats"}), "signal": frozenset({"decided", "led_others"})}


def mk(conn, i=5, **kw):
    upsert_task(conn, task(id=i, name=f"t{i}", **kw))
    conn.commit()


def tag(conn, tid, lists, source="tagging", cause=None, tag_keys=KEYS):
    return batches.apply(conn, [{"op": "tag", "task_id": tid, "fields": {"lists": lists}}], source, TODAY, cause=cause, tag_keys=tag_keys)


def live(conn, tid):
    return [(r["list"], r["key"], r["by"]) for r in conn.execute("SELECT * FROM task_tags WHERE task_id = ? ORDER BY list, rowid", (tid,))]


def tag_changes(conn):
    return [(r["task_id"], json.loads(r["old"]), json.loads(r["new"])) for r in conn.execute("SELECT * FROM changes WHERE field = 'tags' ORDER BY id")]


# --- the op -----------------------------------------------------------------------------------------------------------------

def test_the_op_writes_rows_and_one_change_and_no_task_column(conn):
    mk(conn, 5)
    mk(conn, 6)
    batches.apply(conn, [{"op": "link", "task_id": 5, "fields": {"kind": "waits_on", "other": 6}}], "ui", TODAY)
    conn.execute("UPDATE tasks SET mirrored_at = edited_at")
    conn.execute("DELETE FROM ripple_queue")
    conn.commit()
    edited = get_task(conn, 5)["edited_at"]
    r = tag(conn, 5, {"type": ["writing"], "skill": ["python", "sql"], "signal": ["decided"]}, cause={"versions": {"type": "x"}})
    assert r["applied"] == 1 and r["skipped"] == [] and r["ripple_queued"] == []
    assert live(conn, 5) == [("signal", "decided", "model"), ("skill", "python", "model"), ("skill", "sql", "model"), ("type", "writing", "model")]
    assert tag_changes(conn) == [(5, {"type": [], "skill": [], "signal": []}, {"type": ["writing"], "skill": ["python", "sql"], "signal": ["decided"]})]
    assert get_task(conn, 5)["edited_at"] == edited
    assert notion_mirror._pending(conn, False) == [] and conn.execute("SELECT COUNT(*) FROM ripple_queue").fetchone()[0] == 0
    u = json.loads(conn.execute("SELECT undo_json FROM batches WHERE id = ?", (r["batch_id"],)).fetchone()[0])
    assert u == [{"task_id": 5, "tags": {"type": {"old": [], "new": ["writing"]}, "skill": {"old": [], "new": ["python", "sql"]},
                                         "signal": {"old": [], "new": ["decided"]}}, "batch_id": r["batch_id"]}]
    r = tag(conn, 6, {"skill": ["stats"]}, source="ui")
    assert r["applied"] == 1 and live(conn, 6) == [("skill", "stats", "owner")]
    assert "tag" in batches.OPS and "tag" not in batches.RECORD_OPS and batches.TAG_FIELD not in batches.SETTABLE | batches.CREATABLE


def test_unknown_keys_are_skipped_and_the_rest_stands(conn):
    mk(conn, 5)
    r = tag(conn, 5, {"skill": ["python", "x" * 60, "python"], "signal": ["nope"]})
    assert r["applied"] == 1
    assert [s["why"] for s in r["skipped"]] == [f"'{'x' * 40}' is not in your list of skills", "'nope' is not in your list of signals"]
    assert live(conn, 5) == [("skill", "python", "model")]
    assert tag_changes(conn) == [(5, {"skill": []}, {"skill": ["python"]})]          # the signal list, every key refused, is not written
    r = tag(conn, 5, {"type": ["writing", "study"]})
    assert r["applied"] == 0 and r["batch_id"] is None and r["skipped"][-1]["why"] == batches.TWO_TYPES
    r = tag(conn, 5, {"type": ["oops"]})
    assert r["skipped"][0]["why"] == "'oops' is not in your list of kind of work"
    for bad in ({}, {"colour": ["red"]}, {"skill": "python"}, {"skill": [1]}, None):
        r = batches.apply(conn, [{"op": "tag", "task_id": 5, "fields": {"lists": bad}}], "tagging", TODAY, tag_keys=KEYS)
        assert r["applied"] == 0 and r["skipped"][0]["why"] == batches.TAG_SHAPE
    assert tag(conn, 99, {"skill": ["python"]})["skipped"][0]["why"] == "no such task"


def test_a_list_whose_every_key_is_refused_is_left_as_it_is(conn):
    """Fix round 1 (the lead's ruling): his skills are [python, sql]; a batch sends skill [old_one]; the list is not wiped."""
    mk(conn, 5)
    tag(conn, 5, {"skill": ["python", "sql"]}, source="ui")
    for source in ("ui", "tagging"):
        r = tag(conn, 5, {"skill": ["old_one"]}, source=source)
        assert r["applied"] == 0 and r["batch_id"] is None and [s["why"] for s in r["skipped"]] == ["'old_one' is not in your list of skills"]
        assert live(conn, 5) == [("skill", "python", "owner"), ("skill", "sql", "owner")]
    # The stage fix pass (F1) moved the two lines below to his batches: a run's batch now leaves a list he set (his skills here)
    r = tag(conn, 5, {"skill": ["old_one", "stats"], "type": ["writing"]}, source="ui")     # some kept: written with the kept ones
    assert r["applied"] == 1 and tag_changes(conn)[-1] == (5, {"type": [], "skill": ["python", "sql"]}, {"type": ["writing"], "skill": ["stats"]})
    r = tag(conn, 5, {"skill": []}, source="ui")                                   # explicitly empty: written, "nothing fits"
    assert r["applied"] == 1 and live(conn, 5) == [("type", "writing", "owner")] and tag_changes(conn)[-1] == (5, {"skill": ["stats"]}, {"skill": []})


def test_without_tag_keys_the_op_is_skipped_whole(conn, cfg, tmp_path):
    mk(conn, 5)
    r = tag(conn, 5, {"skill": ["python"]}, tag_keys=None)
    assert r["applied"] == 0 and r["batch_id"] is None and r["skipped"] == [{"task_id": 5, "why": batches.NO_TAG_KEYS}]
    client = TestClient(create_app(cfg, db_path=str(tmp_path / "a.db")))
    c = connect(tmp_path / "a.db")
    mk(c, 5)
    res = client.post("/api/batches/apply", json={"source": "ui", "changes": [{"op": "tag", "task_id": 5, "fields": {"lists": {"type": ["writing"]}}}]}).json()
    assert res["applied"] == 0 and res["skipped"][0]["why"] == batches.NO_TAG_KEYS
    assert c.execute("SELECT COUNT(*) FROM task_tags").fetchone()[0] == 0


def test_a_run_writes_its_row_even_when_nothing_changes_and_an_owner_edit_does_not(conn):
    mk(conn, 5)
    tag(conn, 5, {"skill": ["python"]})
    assert tag(conn, 5, {"skill": ["python"]})["applied"] == 1                    # a run's row: the record that it looked
    assert tag(conn, 5, {"skill": []})["applied"] == 1 and live(conn, 5) == []     # also when the set it names is empty
    assert len(tag_changes(conn)) == 3
    tag(conn, 5, {"skill": ["sql"]}, source="ui")
    r = tag(conn, 5, {"skill": ["sql"]}, source="ui")
    assert r["applied"] == 0 and r["batch_id"] is None and len(tag_changes(conn)) == 4
    r = tag(conn, 5, {"skill": ["sql"], "type": ["study"]}, source="ui")          # an owner's edit writes only the lists it changes
    assert tag_changes(conn)[-1] == (5, {"type": []}, {"type": ["study"]}) and r["applied"] == 1


def test_undo_list_by_list_and_skip_what_changed_since(conn):
    mk(conn, 5)
    tag(conn, 5, {"type": ["study"]})          # an earlier run's type (the fix pass, F1: a run no longer writes over a type he set)
    run = tag(conn, 5, {"type": ["writing"], "skill": ["python"]})["batch_id"]
    tag(conn, 5, {"skill": ["sql"]}, source="ui")
    u = batches.undo(conn, run)
    assert u["undone"] is True and u["restored"] == 1
    assert [s["why"] for s in u["skipped"]] == ["Task-5: its skills were changed after this batch; left as they are"]
    assert live(conn, 5) == [("skill", "sql", "owner"), ("type", "study", "model")]
    st = tags.state(conn, [5])[5]
    assert not st["type"].owner and st["type"].keys == ("study",) and st["skill"].keys == ("sql",) and st["skill"].owner


def test_undoing_the_owners_edit_gives_the_list_back_to_the_model(conn):
    mk(conn, 5)
    tag(conn, 5, {"skill": ["python", "stats"]}, cause={"versions": {"skill": "v1"}})
    row = conn.execute("SELECT batch_id, at FROM task_tags WHERE key = 'python'").fetchone()
    mine = tag(conn, 5, {"skill": ["sql"]}, source="ui")["batch_id"]
    assert tags.state(conn, [5])[5]["skill"].owner is True
    u = batches.undo(conn, mine)
    assert u["undone"] is True and u["restored"] == 1 and u["skipped"] == []
    assert live(conn, 5) == [("skill", "python", "model"), ("skill", "stats", "model")]
    assert tuple(conn.execute("SELECT batch_id, at FROM task_tags WHERE key = 'python'").fetchone()) == tuple(row)
    st = tags.state(conn, [5])[5]["skill"]
    assert st == tags.ListState(set=True, owner=False, keys=("python", "stats"), version="v1")
    assert batches.undo(conn, mine)["already"] is True


def test_a_run_in_flight_leaves_a_list_he_picked_meanwhile(conn):
    """The stage fix pass, F1: a run read the lists when it started; he picked the kind while it ran; its batch leaves his kind,
    writes the rest and says so; once his pick is undone the list is the runs' again."""
    mk(conn, 5)
    mine = tag(conn, 5, {"type": ["study"]}, source="ui")["batch_id"]               # his Apply, after the run's read
    r = tag(conn, 5, {"type": ["writing"], "signal": ["decided"]}, cause={"versions": {"type": "v1"}})
    assert r["applied"] == 1 and [s["why"] for s in r["skipped"]] == ["Task-5: its kind of work are yours now; left as they are"]
    assert live(conn, 5) == [("signal", "decided", "model"), ("type", "study", "owner")]
    assert tag_changes(conn)[-1] == (5, {"signal": []}, {"signal": ["decided"]})
    assert tags.state(conn, [5])[5]["type"].owner is True
    assert batches.undo(conn, mine)["undone"] is True
    r = tag(conn, 5, {"type": ["writing"]})
    assert r["applied"] == 1 and r["skipped"] == [] and live(conn, 5) == [("signal", "decided", "model"), ("type", "writing", "model")]


def test_an_older_builds_undo_leaves_rows_that_are_not_live(conn):
    mk(conn, 5)
    b = tag(conn, 5, {"type": ["writing"], "skill": ["python"]})["batch_id"]
    conn.execute("UPDATE batches SET undone_at = '2026-11-27T00:00:00+00:00' WHERE id = ?", (b,))    # it marks the batch, leaves the rows
    conn.commit()
    assert len(live(conn, 5)) == 2
    assert tags.state(conn, [5])[5] == {lst: tags.EMPTY for lst in tags.LISTS}
    r = tag(conn, 5, {"skill": ["sql"]})                                          # the slot is free: the old rows go with the list
    assert r["applied"] == 1 and live(conn, 5) == [("skill", "sql", "model"), ("type", "writing", "model")]
    assert tag_changes(conn)[-1] == (5, {"skill": []}, {"skill": ["sql"]})


def test_a_malformed_undo_entry_is_unknown(conn):
    mk(conn, 5)
    b = tag(conn, 5, {"skill": ["python"]})["batch_id"]
    conn.execute("UPDATE batches SET undo_json = ? WHERE id = ?", (json.dumps([{"task_id": 5, "tags": {"skill": {"old": "x"}}, "batch_id": b}]), b))
    conn.commit()
    u = batches.undo(conn, b)
    assert u["skipped"] == [{"task_id": 5, "why": batches.UNKNOWN_UNDO}] and u["undone"] is True and live(conn, 5) == [("skill", "python", "model")]


# --- changed since ----------------------------------------------------------------------------------------------------------

def test_neither_reader_calls_it_changed_since(conn, cfg):
    mk(conn, 5)
    add = batches.apply(conn, [{"op": "set", "task_id": 5, "fields": {"effort": "M"}}], "ui", TODAY)["batch_id"]
    since = "2000-01-01T00:00:00+00:00"
    tag(conn, 5, {"type": ["writing"]})
    tag(conn, 5, {"skill": ["sql"]}, source="ui")
    rows = relations.annotate(conn, [get_task(conn, 5)], cfg)
    for compared in (False, True):
        changed, _ = views.changed_since(conn, rows, since=since, compared_only=compared)
        assert "tags" not in changed[5], changed
    assert A.changed_since(conn, 5, add) is False
    held = re.search(r"NOT IN \(([^)]*)\)", inspect.getsource(A.changed_since)).group(1)
    # the planned day, stage 1: `planned` joined NOT_CHANGES and the SQL on purpose (a plan is no change to the task, C9)
    assert tuple(x.strip().strip("'") for x in held.split(",")) == batches.NOT_CHANGES == ("time", "answer", "tags", "planned")
    batches.apply(conn, [{"op": "set", "task_id": 5, "fields": {"name": "renamed"}}], "ui", TODAY)
    assert A.changed_since(conn, 5, add) is True


def test_the_voices_undo_of_an_add_still_drops_a_task_tagged_after_it(s, db):  # noqa: F811
    s.say("add a task to call the dentist")
    t = made_by_turn(s, s.seq)
    c = connect(db)
    assert tag(c, t["id"], {"type": ["writing"], "signal": ["decided"]})["applied"] == 1
    c.close()
    s.say("undo")
    assert s.read(lambda c: c.execute("SELECT status FROM tasks WHERE id = ?", (t["id"],)).fetchone()[0]) == "dropped"


# --- the tray and the outside paths -----------------------------------------------------------------------------------------

def test_a_tag_row_in_the_tray_decides_nothing_and_applies_as_the_owners(conn, cfg):
    mk(conn, 7)
    e = {"op": "tag", "task_id": 7, "fields": {"lists": {"skill": ["python"]}}}
    assert tray.clean_entry("7:tags:skill", e)["op"] == "tag"
    assert tray.decides_of("7:tags:skill", e) is None and tray.decides_of("7", e) is None
    row = task(id=7)
    assert views.overlay([row], [("7:tags:skill", e)], lambda i: None) == [row]
    assert views.overlay([row], [("7", e)], lambda i: None) == [row]
    c2 = copy.deepcopy(cfg)
    c2["taxonomy"]["skills"] = [{"key": "python", "name": "Python", "description": "Python code."}]
    tray.write(conn, [{"put": "7:tags:skill", "entry": e}], "page")
    conn.commit()
    res = tray.apply(conn, c2, TODAY, source="ui")
    assert res["applied"] == 1 and live(conn, 7) == [("skill", "python", "owner")]
    tray.write(conn, [{"put": "7:tags:skill", "entry": dict(e, fields={"lists": {"skill": ["sql"]}})}], "page")
    conn.commit()
    res = tray.apply(conn, c2, TODAY, source="ui")                                 # not a key of his list: refused, his list left as it is
    assert res["applied"] == 0 and res["skipped"][0]["why"] == "'sql' is not in your list of skills" and live(conn, 7) == [("skill", "python", "owner")]


def test_no_outside_path_can_send_a_tag(cfg, tmp_path):
    for ops in (M.STAGE_OPS, chat.CHAT_OPS, planner.TASK_OPS | planner.LINK_OPS):
        assert "tag" not in ops
    p = tmp_path / "s.db"
    c = connect(p)
    init_db(c)
    mk(c, 5)
    ctx = M.Context(connect(p), cfg, run_dir=tmp_path / "r", writer=lambda: connect(p))
    with pytest.raises(M.ToolError, match="tag"):
        M.stage_changes(ctx, {"changes": [{"op": "tag", "task_id": 5, "fields": {"lists": {"type": ["writing"]}}}]})
    assert c.execute("SELECT COUNT(*) FROM tray").fetchone()[0] == 0


def test_a_tag_on_a_closed_task_applies(conn):
    mk(conn, 5, status="done", completed_at="2026-11-26", closed_by="ui")
    mk(conn, 6, status="dropped", completed_at="2026-11-26", closed_by="ui")
    for tid in (5, 6):
        assert tag(conn, tid, {"type": ["writing"]})["applied"] == 1
    assert get_task(conn, 5)["status"] == "done" and live(conn, 6) == [("type", "writing", "model")]


def test_followup_answer_takes_kind_tag(conn):
    mk(conn, 5, status="done", completed_at="2026-11-26", closed_by="ui")
    assert batches.ANSWER_KINDS["tag"] == ("right", "not_right", "unsure") and TR.TABLE_OF["tag"] == "task_answers"

    def answer(a, how="check", **f):
        return batches.apply(conn, [{"op": "followup_answer", "task_id": 5, "fields": dict(kind="tag", answer=a, how=how, **f)}], "ui", TODAY)
    for a in batches.ANSWER_KINDS["tag"]:
        assert answer(a)["applied"] == 1 and TR.live(conn, "task_answers", 5, "tag")["answer"] == a
    assert answer("unsure")["applied"] == 0                                        # the same answer writes nothing
    assert answer("right", how="ui")["skipped"][0]["why"].startswith("a follow-up answer's how is one of")
    assert answer("maybe")["applied"] == 0
    d = {"type": False, "skill": ["python"]}
    assert answer("not_right", detail=d)["applied"] == 1
    assert json.loads(TR.live(conn, "task_answers", 5, "tag")["detail_json"]) == d
    assert answer("not_right", detail={"type": True})["applied"] == 1             # another detail is another answer
    assert answer("right", detail={"x": "y" * 5000})["skipped"][0]["why"] == "a tag answer's detail is an object of at most 4 KB"
    assert answer("right", detail=["a list"])["applied"] == 0
    r = batches.apply(conn, [{"op": "followup_answer", "task_id": 5, "fields": {"kind": "dropped", "answer": "unsure", "how": "check", "detail": {}}}], "ui", TODAY)
    assert r["skipped"][0]["why"] == "only an answer about tags takes a detail"
    assert TR.answered(conn, 5, "tag") is True


# --- the opened task --------------------------------------------------------------------------------------------------------

def test_the_opened_task_carries_its_tags_and_the_list_does_not(cfg, tmp_path):
    client = TestClient(create_app(cfg, db_path=str(tmp_path / "a.db")))
    c = connect(tmp_path / "a.db")
    mk(c, 5)
    mk(c, 6, status="done", completed_at="2026-11-26", closed_by="ui")
    tag(c, 5, {"type": ["writing"], "signal": ["decided", "led_others"]}, cause={"versions": tags.versions(cfg, c)})
    tag(c, 5, {"signal": ["decided"]}, source="ui")
    c.execute("INSERT INTO task_tags (task_id, list, key, by, batch_id, at) SELECT 5, 'skill', 'retired_one', 'model', MAX(id), 'x' FROM batches")
    c.commit()
    t = client.get("/api/tasks/5").json()["tags"]
    assert t["now"]["type"] == {"keys": ["writing"], "set": True, "by": "model", "earlier": False}
    assert t["now"]["signal"] == {"keys": ["decided"], "set": True, "by": "owner", "earlier": False}
    assert t["now"]["skill"] == {"keys": [], "set": False, "by": None, "earlier": False} and t["gone"]["skill"] == ["retired_one"]
    assert len(t["lists"]["type"]) == 17 and t["lists"]["type"][0] == {"key": "writing", "name": "Writing"}
    closed = client.get("/api/tasks/6").json()["tags"]
    assert all(closed["now"][lst] == {"keys": [], "set": False, "by": None, "earlier": False} for lst in tags.LISTS)
    assert all("tags" not in r for r in client.get("/api/tasks").json()["tasks"])
    old = json.dumps({"versions": {"type": "000000000000"}})
    c.execute("UPDATE batches SET cause_json = ? WHERE source = 'tagging'", (old,))
    c.commit()
    assert client.get("/api/tasks/5").json()["tags"]["now"]["type"]["earlier"] is True
