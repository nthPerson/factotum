"""Task stats 1t, Task 2: Review's own side of the tag question (`f:tag:<id>`): the rule (`review_decide`), the tray (a
correction stages two rows that decide one item, checked by content at Apply against the opened task's tag picker) and the
pass (the fixed answers and one named option per kind). Made-up tasks; the kinds are the shipped defaults' keys."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from conftest import task
from test_followups_tag import W
from test_polish import _card as kind_card

from factotum import batches, config as C, definitions as D, followups as F, lifecycle, review_decide, review_pass as P, review_queue, tags, tray
from factotum.api import create_app
from factotum.db import connect, upsert_task

BY = "page · Desk"


def today(cfg):
    return review_queue.today(cfg)


def asked(conn, cfg, *, kinds=None, signals=None, own_type=None, tid=7, w=None):
    """A finished task `tid` tagged by a run (`kinds`, `signals`), optionally with the kind his own (so the signal is asked),
    whose tag question the job made; its `made_at` moved two days back so it waits on Review today."""
    w = w or W(conn, cfg)
    w.mk(tid, name=f"Plan the spring beds {tid}")
    w.tag(tid, type=list(kinds if kinds is not None else ["writing"]), signal=list(signals or []))
    if own_type is not None:
        w.own(tid, type=own_type)
    w.close([tid])
    w.run()
    back = (datetime.now(timezone.utc) - timedelta(days=2)).replace(microsecond=0).isoformat()
    conn.execute("UPDATE followups SET made_at = ? WHERE task_id = ?", (back, tid))
    conn.commit()
    return w


def begin(conn, cfg):
    v = P.begin_or_resume(conn, cfg, today(cfg), by=BY)
    conn.commit()
    return v


def decide(conn, cfg, key, option, **kw):
    out = P.decide(conn, cfg, today(cfg), P.live(conn)["id"], key, option, origin="page", by=BY, **kw)
    conn.commit()
    return out


def rows_of(conn):
    return [(k, e, m["decides"]) for k, e, m in tray.read(conn)["entries"]]


def apply_all(conn, cfg, **kw):
    return tray.apply(conn, cfg, today(cfg), finish=True, cause={"applied_by": "page"}, **kw)


def live_tags(conn, tid, lst):
    return [(r[0], r[1]) for r in conn.execute("SELECT t.key, t.by FROM task_tags t JOIN batches b ON b.id = t.batch_id WHERE t.task_id = ? "
                                               "AND t.list = ? AND b.undone_at IS NULL ORDER BY t.rowid", (tid, lst))]


def live_answer(conn, tid):
    r = conn.execute("SELECT a.answer, a.how, a.detail_json, a.batch_id FROM task_answers a JOIN batches b ON b.id = a.batch_id WHERE a.task_id = ? "
                     "AND a.kind = 'tag' AND a.removed_batch_id IS NULL AND b.undone_at IS NULL", (tid,)).fetchone()
    return tuple(r) if r else None


def page_put(conn, key, entry, decides=None):
    """What the opened task's picker (or the tray's own × for a del) sends: POST /api/tray/ops, whose route strips `decides`."""
    tray.write(conn, [{"put": key, "entry": entry}] if entry is not None else [{"del": key}], "page")
    conn.commit()


def pick(tid, lst, keys):
    return {"task_id": tid, "op": "tag", "fields": {"lists": {lst: keys}}, "label": "tags"}


def kind_names(conn, cfg):
    return [(e.key, e.name) for e in tags.lists(cfg, conn)["type"]]


def api(cfg, tmp_path):
    path = tmp_path / "api.db"
    app = create_app(cfg, db_path=str(path))
    return TestClient(app), connect(path)


# --- the item and its options ----------------------------------------------------------------------------------------------

def test_a_tag_question_is_an_item_with_its_answers(conn, cfg):
    C.set_(cfg, "review.followups.tag_share", 3)
    upsert_task(conn, task(id=1, name="Hand in the form", hard=1, due=today(cfg).isoformat()))
    conn.commit()
    eid = kind_card(conn, "planner")
    w = asked(conn, cfg, kinds=["writing"], tid=7)
    asked(conn, cfg, kinds=["writing"], signals=["decided", "led_others"], own_type=["design"], tid=8, w=w)
    asked(conn, cfg, kinds=[], tid=9, w=w)
    v = begin(conn, cfg)
    assert [x["key"] for x in v["list"]] == ["t:1", f"s:{eid}", "f:tag:7", "f:tag:8", "f:tag:9"]
    names = kind_names(conn, cfg)
    e = P.entry(conn, cfg, today(cfg), "f:tag:7")
    assert [o["id"] for o in e["options"]] == ["right", "not_right", "unsure"] + [f"kind:{k}" for k, _ in names]
    assert [o["label"] for o in e["options"][:3]] == ["Right", "Not right", "Not sure"]
    assert {o["kind"] for o in e["options"][:3]} == {"answer_f"} and not any(o.get("named") for o in e["options"][:3])
    assert [(o["label"], o["kind"], o["named"]) for o in e["options"][3:]] == [(n, "kind_f", True) for _, n in names]
    s = P.entry(conn, cfg, today(cfg), "f:tag:8")
    assert s["item"]["asks"]["list"] == "signal" and [o["id"] for o in s["options"]] == ["right", "not_right", "unsure"]
    assert not any(o.get("named") for o in s["options"])
    n = P.entry(conn, cfg, today(cfg), "f:tag:9")
    assert [o["id"] for o in n["options"]] == [f"kind:{k}" for k, _ in names] + ["none", "unsure"]
    assert [o["label"] for o in n["options"][-2:]] == ["None of them", "Not sure"]
    assert v["labels"]["followup_tag"] == "A question about a tag"


def test_right_and_unsure_stage_one_record_row(cfg, tmp_path):
    client, c = api(cfg, tmp_path)
    w = asked(c, cfg, tid=7)
    asked(c, cfg, tid=8, w=w)
    v = begin(c, cfg)
    assert v["cursor_key"] == "f:tag:7"
    r = client.post("/api/review/decide", json={"key": "f:tag:7", "option": "right"})
    assert r.status_code == 200, r.json()
    v1 = c.execute("SELECT 1").fetchone()                  # the test's connection reads the API's write
    got = rows_of(c)
    assert len(got) == 1 and got[0][0] == "f:tag:7" and got[0][2] == "f:tag:7" and v1
    rec = got[0][1]
    assert rec["op"] == "followup_answer" and rec["label"] == "the tag: right"
    assert rec["fields"]["kind"] == "tag" and rec["fields"]["answer"] == "right" and rec["fields"]["how"] == "review"
    assert rec["fields"]["detail"] == {"type": {"was": ["writing"], "now": ["writing"]}, "versions": {"type": tags.versions(cfg, c)["type"]}}
    assert r.json()["pass"]["cursor_key"] == "f:tag:8"
    r = client.post("/api/review/decide", json={"key": "f:tag:8", "option": "unsure"})
    assert r.status_code == 200
    assert [(k, e["fields"]["answer"], d) for k, e, d in rows_of(c)] == [("f:tag:7", "right", "f:tag:7"), ("f:tag:8", "unsure", "f:tag:8")]


# --- a kind named ----------------------------------------------------------------------------------------------------------

def test_a_kind_stages_the_record_and_the_tag(conn, cfg):
    asked(conn, cfg, tid=7)
    begin(conn, cfg)
    decide(conn, cfg, "f:tag:7", "kind:engineering")
    got = rows_of(conn)
    assert [(k, d) for k, _, d in got] == [("f:tag:7", "f:tag:7"), ("7:tags:type", "f:tag:7")]
    assert got[0][1]["fields"]["answer"] == "not_right" and got[0][1]["label"] == "the tag: it was Engineering"
    assert got[1][1] == {"task_id": 7, "op": "tag", "fields": {"lists": {"type": ["engineering"]}}, "label": "kind: Engineering"}
    assert P.entry(conn, cfg, today(cfg), "f:tag:7")["staged"]["decision"]["label"] == "the tag: it was Engineering"
    res = apply_all(conn, cfg)
    assert res["skipped"] == [] and res["applied"] == 2
    assert live_tags(conn, 7, "type") == [("engineering", "owner")]
    b = conn.execute("SELECT source, cause_json FROM batches WHERE id = ?", (res["batch_id"],)).fetchone()
    import json
    assert D.owner_batch(b[0], json.loads(b[1]))[0] is True               # his answer: a tagging run can no longer overwrite it
    a = live_answer(conn, 7)
    assert a[0] == "not_right" and a[1] == "review" and a[3] == res["batch_id"]
    assert json.loads(a[2])["type"] == {"was": ["writing"], "now": ["engineering"]}
    assert P.live(conn) is None                                            # the item decided: nothing left, the pass ended applied
    assert "f:tag:7" not in F.waiting_keys(conn, cfg, today(cfg))
    u = batches.undo(conn, res["batch_id"])                               # History's Undo: one batch, both rows
    conn.commit()
    assert u["undone"] is True and u["skipped"] == []
    assert live_tags(conn, 7, "type") == [("writing", "model")] and live_answer(conn, 7) is None
    assert "f:tag:7" in F.waiting_keys(conn, cfg, today(cfg))
    v = P.begin_or_resume(conn, cfg, today(cfg), by=BY, fresh=True)
    conn.commit()
    assert {x["key"]: x["state"] for x in v["list"]}["f:tag:7"] in P.UNDECIDED
    decide(conn, cfg, "f:tag:7", "kind:writing")                          # the filed kind named: that is Right
    assert [(k, e["fields"]["answer"], e["label"]) for k, e, _ in rows_of(conn)] == [("f:tag:7", "right", "the tag: right")]


def test_not_right_on_a_kind_stages_nothing(cfg, tmp_path):
    client, c = api(cfg, tmp_path)
    w = asked(c, cfg, tid=7)
    asked(c, cfg, kinds=[], tid=8, w=w)
    begin(c, cfg)
    for key in ("f:tag:7", "f:tag:8"):
        r = client.post("/api/review/decide", json={"key": key, "option": "not_right"})
        assert r.status_code == 400 and r.json()["detail"] == review_decide.NO_KIND == "say or pick the kind it was"
        assert r.json()["pass"]["cursor_key"] == "f:tag:7"
    assert rows_of(c) == []
    for body in ({"option": "kind:no_such_kind"}, {"option": "none"}, {"option": "hour"}, {"option": "done"},
                 {"option": "right", "note": "it was"}):
        r = client.post("/api/review/decide", json=dict(body, key="f:tag:7"))
        assert r.status_code == 400, (body, r.json())
    assert rows_of(c) == []


def test_not_right_on_a_signal_removes_it(conn, cfg):
    asked(conn, cfg, signals=["decided", "led_others", "initiative"], own_type=["design"], tid=7)
    begin(conn, cfg)
    assert P.entry(conn, cfg, today(cfg), "f:tag:7")["item"]["asks"]["key"] == "decided"
    decide(conn, cfg, "f:tag:7", "not_right")
    got = rows_of(conn)
    assert [(k, d) for k, _, d in got] == [("f:tag:7", "f:tag:7"), ("7:tags:signal", "f:tag:7")]
    assert got[1][1]["fields"] == {"lists": {"signal": ["led_others", "initiative"]}}
    res = apply_all(conn, cfg)
    assert res["skipped"] == []
    assert live_tags(conn, 7, "signal") == [("led_others", "owner"), ("initiative", "owner")]
    assert live_tags(conn, 7, "type") == [("design", "owner")] and live_answer(conn, 7)[0] == "not_right"


# --- Take back, a changed mind, Apply ---------------------------------------------------------------------------------------

def test_take_back_and_a_changed_mind(conn, cfg):
    asked(conn, cfg, tid=7)
    begin(conn, cfg)
    decide(conn, cfg, "f:tag:7", "kind:engineering")
    assert len(rows_of(conn)) == 2
    decide(conn, cfg, "f:tag:7", "undecide")
    assert rows_of(conn) == []
    decide(conn, cfg, "f:tag:7", "kind:engineering")
    decide(conn, cfg, "f:tag:7", "right")
    assert [(k, e["fields"]["answer"]) for k, e, _ in rows_of(conn)] == [("f:tag:7", "right")]
    decide(conn, cfg, "f:tag:7", "kind:design")
    decide(conn, cfg, "f:tag:7", "kind:research")                         # one kind, then another
    got = rows_of(conn)
    assert [(k, d) for k, _, d in got] == [("f:tag:7", "f:tag:7"), ("7:tags:type", "f:tag:7")]
    assert got[0][1]["fields"]["detail"]["type"]["now"] == ["research"] and got[1][1]["fields"]["lists"] == {"type": ["research"]}
    assert tray.summary(conn)["decisions"]["answer"] == 1 and tray.summary(conn)["beside"] == 0


def test_apply_leaves_out_both_rows_when_the_question_went(conn, cfg):
    w = asked(conn, cfg, tid=7)
    begin(conn, cfg)
    decide(conn, cfg, "f:tag:7", "kind:engineering")
    w.own(7, type=["design"])                                             # he set the kind on the task and applied it first
    res = apply_all(conn, cfg)
    assert [s["why"] for s in res["skipped"]] == [tray.NOT_ASKED] * 2 == ["Not written: that question is no longer asked."] * 2
    assert live_tags(conn, 7, "type") == [("design", "owner")] and live_answer(conn, 7) is None and rows_of(conn) == []


def test_a_correction_goes_only_with_the_tag_it_says(conn, cfg):
    """The coordinator's case 1: checked by content. The picker rewrote the row (another kind), took it out (the kind
    back), or wrote the very same kind: only the last writes the answer; each time the picker's row applies as his own."""
    for n, (entry, want_tag, written) in enumerate((
            (pick(7, "type", ["design"]), [("design", "owner")], False),
            (None, [("writing", "model")], False),
            (pick(7, "type", ["engineering"]), [("engineering", "owner")], True))):
        conn.execute("DELETE FROM tray")
        conn.commit()
        tid = 7 + 10 * n
        asked(conn, cfg, tid=tid)
        begin(conn, cfg)
        decide(conn, cfg, f"f:tag:{tid}", "kind:engineering")
        page_put(conn, f"{tid}:tags:type", entry if entry is None else dict(entry, task_id=tid))
        assert [d for k, _, d in rows_of(conn) if k == f"{tid}:tags:type"] == ([] if entry is None else [None])
        res = apply_all(conn, cfg)
        assert [s["why"] for s in res["skipped"]] == ([] if written else [tray.TAG_CHANGED])
        assert tray.TAG_CHANGED == "Not written: the tag was changed on the task after your answer."
        assert live_tags(conn, tid, "type") == want_tag
        assert (live_answer(conn, tid) is not None) is written


def test_both_rows_go_in_one_batch_from_the_opened_tasks_apply(conn, cfg):
    asked(conn, cfg, tid=7)
    begin(conn, cfg)
    decide(conn, cfg, "f:tag:7", "kind:engineering")
    res = apply_all(conn, cfg, keys=["7:tags:type"], whole_tray=False)   # what the opened task's Apply picks: its own keys
    assert res["skipped"] == [] and rows_of(conn) == []
    assert live_tags(conn, 7, "type") == [("engineering", "owner")] and live_answer(conn, 7)[3] == res["batch_id"]
    batches.undo(conn, res["batch_id"])
    conn.commit()
    assert live_tags(conn, 7, "type") == [("writing", "model")] and live_answer(conn, 7) is None


def test_a_question_gone_leaves_out_only_the_rules_rows(conn, cfg):
    """The coordinator's case 3: the question went (the task was reopened); a tag row the picker rewrote is his and applies."""
    asked(conn, cfg, tid=7)
    asked(conn, cfg, tid=8, w=None)
    begin(conn, cfg)
    decide(conn, cfg, "f:tag:7", "kind:engineering")
    decide(conn, cfg, "f:tag:8", "kind:engineering")
    page_put(conn, "8:tags:type", pick(8, "type", ["design"]))
    batches.apply(conn, [{"op": "reopen", "task_id": 7}, {"op": "reopen", "task_id": 8}], "ui", today(cfg))
    conn.commit()
    res = apply_all(conn, cfg)
    assert sorted((s["task_id"], s["why"]) for s in res["skipped"]) == [(7, tray.NOT_ASKED), (7, tray.NOT_ASKED), (8, tray.NOT_ASKED)]
    assert live_tags(conn, 7, "type") == [("writing", "model")] and live_tags(conn, 8, "type") == [("design", "owner")]
    assert live_answer(conn, 7) is None and live_answer(conn, 8) is None


def test_take_back_leaves_a_tag_the_picker_rewrote(conn, cfg):
    """The coordinator's case 4: Take back and a changed mind take out the paired row only while it holds what the rule staged."""
    asked(conn, cfg, tid=7)
    begin(conn, cfg)
    decide(conn, cfg, "f:tag:7", "kind:engineering")
    page_put(conn, "7:tags:type", pick(7, "type", ["design"]))
    decide(conn, cfg, "f:tag:7", "undecide")
    assert [(k, e["fields"]["lists"], d) for k, e, d in rows_of(conn)] == [("7:tags:type", {"type": ["design"]}, None)]
    decide(conn, cfg, "f:tag:7", "right")                                 # a changed mind to Right leaves it too
    assert sorted((k, d) for k, _, d in rows_of(conn)) == [("7:tags:type", None), ("f:tag:7", "f:tag:7")]


def test_right_or_none_beside_a_tag_that_says_otherwise_is_left_out(conn, cfg):
    """Fix round 1 (the coordinator's ruling on case 5): Right or None of them is written only while the picker's row under
    the same key agrees with it; otherwise it is left out with TAG_CHANGED and his pick applies. Not sure is unchecked."""
    w = asked(conn, cfg, tid=7)
    asked(conn, cfg, kinds=[], tid=8, w=w)
    begin(conn, cfg)
    decide(conn, cfg, "f:tag:7", "right")
    decide(conn, cfg, "f:tag:8", "none")
    page_put(conn, "7:tags:type", pick(7, "type", ["design"]))
    page_put(conn, "8:tags:type", pick(8, "type", ["design"]))
    res = apply_all(conn, cfg, keys=["7:tags:type", "8:tags:type"], whole_tray=False)     # the panel's Apply drags the answers in
    assert sorted((s["task_id"], s["why"]) for s in res["skipped"]) == [(7, tray.TAG_CHANGED), (8, tray.TAG_CHANGED)]
    assert live_tags(conn, 7, "type") == [("design", "owner")] == live_tags(conn, 8, "type")
    assert live_answer(conn, 7) is None and live_answer(conn, 8) is None and rows_of(conn) == []
    asked(conn, cfg, tid=9, w=w)
    begin(conn, cfg)
    decide(conn, cfg, "f:tag:9", "unsure")
    page_put(conn, "9:tags:type", pick(9, "type", ["design"]))
    assert apply_all(conn, cfg)["skipped"] == [] and live_answer(conn, 9)[0] == "unsure"


def test_right_on_a_signal_goes_only_beside_a_list_that_keeps_it(conn, cfg):
    for tid, keeps, written in ((7, ["decided"], True), (8, ["led_others"], False)):
        asked(conn, cfg, signals=["decided", "led_others"], own_type=["design"], tid=tid)
        begin(conn, cfg)
        decide(conn, cfg, f"f:tag:{tid}", "right")
        page_put(conn, f"{tid}:tags:signal", pick(tid, "signal", keeps))
        res = apply_all(conn, cfg)
        assert [s["why"] for s in res["skipped"]] == ([] if written else [tray.TAG_CHANGED])
        assert [k for k, _ in live_tags(conn, tid, "signal")] == keeps
        assert (live_answer(conn, tid) is not None) is written


def test_a_tag_row_whose_answer_was_taken_out_alone_is_not_written(conn, cfg):
    asked(conn, cfg, tid=7)
    begin(conn, cfg)
    decide(conn, cfg, "f:tag:7", "kind:engineering")
    page_put(conn, "f:tag:7", None)                                       # the tray's × on the answer's row: the server takes both
    assert rows_of(conn) == []
    decide(conn, cfg, "f:tag:7", "kind:engineering")
    conn.execute("DELETE FROM tray WHERE key = 'f:tag:7'")                # any other way the answer's row went alone: the last defence
    conn.commit()
    res = apply_all(conn, cfg)
    assert [s["why"] for s in res["skipped"]] == [tray.TAG_ALONE]
    assert live_tags(conn, 7, "type") == [("writing", "model")] and live_answer(conn, 7) is None


def test_no_outside_path_stages_a_tag_answer(cfg, tmp_path):
    from factotum import chat, mcp_server as M
    client, c = api(cfg, tmp_path)
    asked(c, cfg, tid=7)
    begin(c, cfg)
    item = F.item(c, cfg, today(cfg), "f:tag:7")
    (rk, rec), (tk, tag) = F.tag_stage(item, "kind:engineering")
    assert not ({"tag", "followup_answer"} & (set(M.STAGE_OPS) | set(chat.CHAT_OPS)))
    p = tmp_path / "api.db"
    for source in ("connector", "skill"):
        ctx = M.Context(connect(p), cfg, run_dir=tmp_path / "r", writer=lambda: connect(p), source=source)
        for ch in (rec, tag):
            with pytest.raises(M.ToolError):
                M.stage_changes(ctx, {"changes": [ch]})
    r = client.post("/api/tray/ops", json={"ops": [{"put": rk, "entry": rec, "decides": "f:tag:7"},
                                                    {"put": tk, "entry": tag, "decides": "f:tag:7"}]})
    assert r.status_code == 200
    assert not [k for k, _, d in rows_of(c) if d == "f:tag:7"]
    res = client.post("/api/tray/apply", json={"source": "review"}).json()
    assert [s["why"] for s in res["skipped"]] == [tray.RECORD_ELSEWHERE] and live_answer(c, 7) is None


# --- the guard: no tag question, Review as before -----------------------------------------------------------------------------

def test_with_no_tag_question_review_answers_as_before(cfg, tmp_path):
    """ADVERSARIAL (the design's guard): tasks, a card, a took and a dropped row and the tray holding a decision and an
    answer; then model tags on EVERY task, no tag row: every Review route, the tray's summary and each item's options are
    key for key what they were."""
    client, c = api(cfg, tmp_path)
    w = W(c, cfg)
    C.set_(cfg, "review.followups.tag_per_week", 0)                       # the job makes no tag row
    for i, kw in ((1, {"hard": 1, "due": today(cfg).isoformat()}), (2, {"hard": 1, "due": today(cfg).isoformat()})):
        upsert_task(c, task(id=i, name=f"Hand in form {i}", **kw))
    c.commit()
    kind_card(c, "planner")
    for i in (10, 11):
        w.mk(i, effort="L")
    batches.apply(c, [{"op": "done", "task_id": 10}], "ui", w.day())
    batches.apply(c, [{"op": "drop", "task_id": 11}], "ui", w.day())
    c.commit()
    w.run()
    back = (datetime.now(timezone.utc) - timedelta(days=2)).replace(microsecond=0).isoformat()
    c.execute("UPDATE followups SET made_at = ?", (back,))
    c.commit()
    assert client.post("/api/review/pass", json={}).status_code == 200
    assert client.post("/api/review/decide", json={"key": "t:1", "option": "keep"}).status_code == 200
    assert client.post("/api/review/decide", json={"key": "f:took:10", "option": "hour"}).status_code == 200

    def look():
        v = client.get("/api/review/pass").json()["pass"]
        return {"review": client.get("/api/review").json(), "pass": v, "now": client.get("/api/review/pass/now").json(),
                "count": client.get("/api/review/count").json(), "summary": tray.summary(c),
                "options": {x["key"]: (P.entry(c, cfg, today(cfg), x["key"]) or {}).get("options") for x in v["list"]}}
    before = look()
    assert set(before["options"]) == {"t:1", "t:2", next(k for k in before["options"] if k.startswith("s:")), "f:took:10", "f:dropped:11"}
    for i in (1, 2, 10, 11):
        w.tag(i, type=["writing"], signal=["decided"])
    w.run()
    assert c.execute("SELECT COUNT(*) FROM followups WHERE kind = 'tag'").fetchone()[0] == 0
    after = look()
    assert after == before
    assert "followup_tag" not in after["pass"]["labels"] and "followup_tag" not in after["review"].get("labels", {})
    assert not [o for opts in after["options"].values() for o in opts or [] if o.get("named")]


def test_the_settled_screen_and_the_list_name_the_task(conn, cfg):
    w = asked(conn, cfg, tid=7)
    asked(conn, cfg, tid=8, w=w)
    v = begin(conn, cfg)
    row = next(x for x in v["list"] if x["key"] == "f:tag:7")
    assert row["name"] == "Plan the spring beds 7" and row["why"] == "A question about a tag" == lifecycle.label("followup_tag")
    assert lifecycle.ORDER[-1] == "followup_tag"
    w.own(7, type=["design"])                                             # his pick in the editor, applied
    e = P.entry(conn, cfg, today(cfg), "f:tag:7")
    assert e["settled"] == "It is no longer asked." and e["options"] == [] and e["item"]["name"] == "Plan the spring beds 7"
