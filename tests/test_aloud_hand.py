"""Review aloud, part 3, task 1 (listening): the review tools for a driver that is the owner. A spoken answer matched in
Python acts through the review tools' own functions as the owner's word (origin `said`, driver `aloud`). The tools' Context
gains three hooks for it: `guard`, run inside every review tool's write right after its BEGIN IMMEDIATE (it raises to drop
a turn the owner has tapped past); `confirm_key`, the settings row of this context's one outstanding question, so an aloud
question never replaces a connector's; and `reads_out`, False when the caller reads the items aloud itself and records
what was heard to the end (`POST /api/aloud/said`). And the owner's word applies: a hand (`mcp_server.HAND_APPLIED`) is
not refused in stage mode and is outside the hourly cap of Claude's direct writes, while everyone else is exactly as
before."""
import copy
import json

import pytest

from test_stage3_review_tools import D, _reviews_day, at, ctx_for, db, ok, page_view, world  # noqa: F401 — fixtures used by name

from factotum import mcp_server as M, review_decide, review_mcp as RM, review_pass as P, tray
from factotum.db import connect


class No(Exception):
    pass


def _entries(db):
    c = connect(db)
    try:
        return tray.read(c)["entries"]
    finally:
        c.close()


def _row(db, key):
    c = connect(db)
    try:
        r = c.execute("SELECT value_json FROM settings WHERE key = ?", (key,)).fetchone()
        return json.loads(r[0]) if r else None
    finally:
        c.close()


def _cfg(cfg, cap=100, writes="stage"):
    out = copy.deepcopy(cfg)
    out.setdefault("server", {})["mcp_apply_hourly_cap"] = cap
    out["server"]["mcp_writes"] = writes
    return out


def test_the_guard_runs_inside_every_review_tool_write(cfg, db):
    ctx = ctx_for(db, cfg)
    front = ok(ctx, "review_start")["item"]["ref"]
    seen = []

    def refuse(w):
        seen.append(w.in_transaction)
        if len(seen) == 1:
            raise No()

    ctx.guard = refuse
    with pytest.raises(No):
        RM.decide(ctx, {"ref": front, "decision": "keep"})
    assert seen == [True] and _entries(db) == []
    calls = []
    ctx.guard = lambda w: calls.append(w.in_transaction)
    out = RM.next_(ctx, {"move": "next", "from": front})
    assert out["moved"] is True and calls == [True]
    assert page_view(db, cfg)["cursor_key"] != front


def test_an_aloud_question_leaves_the_connectors_alone(cfg, db):
    con = ctx_for(db, cfg)
    ok(con, "review_start")
    at(con, "t:1")
    a = ok(con, "review_decide", {"ref": "t:1", "decision": "done"})
    assert a["status"] == "confirm"
    aloud = M.Context(connect(db), cfg, writer=lambda: connect(db), source="said", driver="aloud", confirm_key="state.review.confirm.aloud", today=D)
    b = RM.decide(aloud, {"ref": "t:5", "decision": "done"})
    assert b["status"] == "confirm" and b["confirm"] != a["confirm"]
    assert _row(db, "state.review.confirm")["token"] == a["confirm"]
    q = _row(db, "state.review.confirm.aloud")
    assert q["token"] == b["confirm"] and q["ref"] == "t:5" and q["what"] == "decide"
    y = ok(con, "review_decide", {"ref": "t:1", "decision": "done", "confirm": a["confirm"]})
    assert y["status"] == "staged" and any(k == "1" and e["op"] == "done" for k, e, _ in _entries(db))
    assert _row(db, "state.review.confirm") is None and _row(db, "state.review.confirm.aloud")["token"] == b["confirm"]


@pytest.mark.parametrize("reads_out", [False, True])
def test_a_driver_that_reads_out_itself_is_not_recorded_by_the_tools(cfg, db, reads_out):
    ctx = M.Context(connect(db), cfg, writer=lambda: connect(db), source="said", driver="aloud", reads_out=reads_out, today=D)
    front = RM.start(ctx, {})["item"]["ref"]
    c = connect(db)
    P.seen(c, P.live(c)["id"], "aloud", said={front: {}})          # the page heard it to the end (POST /api/aloud/said)
    c.commit()
    out = RM.decide(ctx, {"ref": front, "decision": "keep"})
    assert out["status"] == "staged"
    nxt = out["next"]["ref"]
    said = P.said_by(P.live(c), "aloud")
    c.close()
    assert front in said and nxt != front
    assert (nxt in said) is reads_out


def test_the_owners_word_applies_in_stage_mode_and_outside_the_cap(cfg, db):
    cf = _cfg(cfg, cap=0)
    calls = []
    said = M.Context(connect(db), cf, writer=lambda: connect(db), apply_writes=False, source="said", driver="aloud", today=D,
                     guard=lambda w: calls.append(w.in_transaction))
    front = RM.start(said, {})["item"]["ref"]
    assert RM.decide(said, {"ref": front, "decision": "keep"})["status"] == "staged"
    con = M.Context(connect(db), cf, writer=lambda: connect(db), apply_writes=False, source="connector", today=D)
    with pytest.raises(M.ToolError, match="stage only"):
        RM.apply(con, {})
    calls.clear()
    a = RM.apply(said, {})
    assert a["status"] == "confirm" and a["confirm"] and len(_entries(db)) == 1
    r = RM.apply(said, {"confirm": a["confirm"]})
    assert r["status"] == "applied" and r["batch_id"] and _entries(db) == []
    assert calls and all(calls)                                     # the guard ran inside each of apply's writes
    c = connect(db)
    try:
        cause = json.loads(c.execute("SELECT cause_json FROM batches WHERE id = ?", (r["batch_id"],)).fetchone()[0])
        assert cause["applied_by"] == "said" and cause["kind"] == "review"
        assert M.direct_used(c, "2000-01-01") == 0
        assert r["batch_id"] not in M._spoken_applies(c)
    finally:
        c.close()


@pytest.mark.parametrize("source", ["assistant", "robot", "connector", "skill"])
def test_anyone_but_a_hand_is_still_refused_in_stage_mode_and_held_to_the_cap(cfg, db, source):
    c = connect(db)
    P.begin_or_resume(c, cfg, D, by="page")
    review_decide.stage(c, cfg, "t:9", "done", {}, D, origin="page")      # a Done writes several rows
    c.commit()
    c.close()
    staged = _entries(db)
    stage = M.Context(connect(db), _cfg(cfg), writer=lambda: connect(db), apply_writes=False, source=source, today=D)
    with pytest.raises(M.ToolError, match="stage only"):
        RM.apply(stage, {})
    none_left = M.Context(connect(db), _cfg(cfg, cap=0), writer=lambda: connect(db), apply_writes=True, source=source, today=D)
    with pytest.raises(M.ToolError, match="more than Claude may apply"):
        RM.apply(none_left, {})
    one_left = M.Context(connect(db), _cfg(cfg, cap=1), writer=lambda: connect(db), apply_writes=True, source=source, today=D)
    a = RM.apply(one_left, {})
    assert a["status"] == "confirm"
    with pytest.raises(M.ToolError, match="more than Claude may apply"):       # max_rows: the Done writes more than one row
        RM.apply(one_left, {"confirm": a["confirm"]})
    assert _entries(db) == staged
    c = connect(db)
    try:
        assert c.execute("SELECT COUNT(*) FROM batches WHERE source = 'review'").fetchone()[0] == 0
    finally:
        c.close()
