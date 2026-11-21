"""Review aloud, part 2, task 2 (design 2026-11-20-review-aloud §5.1): who is acting. An aloud session is one driver,
`aloud`, that writes tray rows of two new origins: `said` (the owner's own word, matched in Python: his decision exactly
as a tap is) and `assistant` (the Claude process acting on a spoken sentence: Claude's). The tool context gains a
`driver` beside `source`; the two bounds on Claude's direct writes fail closed for `review` batches; and a move on a
named device is heard by `elsewhere`."""
import json
import re
from pathlib import Path

import pytest

from stage4_helpers import mk
from test_stage3_review_tools import D, _known, _reviews_day, at, ctx_for, db, ok, page_view, world  # noqa: F401 — fixtures used by name

from factotum import batches, mcp_server as M, review_mcp as RM, review_pass as P, tray
from factotum.db import connect, init_db

APP_JS = Path(__file__).resolve().parent.parent / "factotum" / "web" / "app.js"


def _keep(tid):
    return {"put": str(tid), "entry": {"task_id": tid, "op": "keep", "fields": {}, "label": "kept"}}


def test_the_tray_takes_said_and_assistant_and_refuses_others(tmp_path):
    c = connect(tmp_path / "t.db")
    init_db(c)
    mk(c, 1)
    mk(c, 2)
    tray.write(c, [_keep(1)], "said")
    tray.write(c, [_keep(2)], "assistant")
    c.commit()
    meta = {k: m for k, _, m in tray.read(c)["entries"]}
    assert meta["1"]["origin"] == "said" and meta["2"]["origin"] == "assistant"
    with pytest.raises(ValueError):
        tray.write(c, [_keep(1)], "robot")
    c.rollback()
    assert {k: m["origin"] for k, _, m in tray.read(c)["entries"]} == {"1": "said", "2": "assistant"}


def test_the_driver_is_the_source_unless_named(cfg, tmp_path):
    c1, c2 = connect(tmp_path / "a.db"), connect(tmp_path / "b.db")
    assert M.Context(c1, cfg, source="connector").driver == "connector"
    assert M.Context(c2, cfg, source="said", driver="aloud").driver == "aloud"
    assert M.Context(connect(tmp_path / "c.db"), cfg).driver == "skill"                  # the default source, as before


def test_a_tool_reads_the_driver_and_writes_the_source(cfg, db):
    ctx = M.Context(connect(db), cfg, writer=lambda: connect(db), source="said", driver="aloud", today=D)
    st = ok(ctx, "review_start")
    ref = st["item"]["ref"]
    ok(ctx, "review_decide", {"ref": ref, "decision": "keep"})
    c = connect(db)
    try:
        origins = {m["origin"] for _, _, m in tray.read(c)["entries"]}
        assert origins == {"said"}
        row = P.live(c)
        drivers = json.loads(row["drivers_json"] or "{}")
        assert "aloud" in drivers and "said" not in drivers
        assert row["moved_by"] == "aloud"
    finally:
        c.close()


def test_aloud_is_a_driver(cfg, db):
    c = connect(db)
    try:
        v = P.begin_or_resume(c, cfg, D, by="page")
        c.commit()
        P.seen(c, v["id"], "aloud", said={"t:1": {}})
        c.commit()
        assert "t:1" in P.said_by(P.live(c), "aloud")
    finally:
        c.close()


def test_a_review_batch_counts_toward_the_cap_unless_a_hand_applied_it(tmp_path):
    c = connect(tmp_path / "cap.db")
    init_db(c)
    causes = [{"applied_by": "page"}, {"applied_by": "said"}, {"applied_by": "assistant"}, {"staged_by": {"page": 1}}, {"applied_by": "robot"}]
    for i, cause in enumerate(causes, start=1):
        mk(c, i, name=f"Task number {i}")
    c.commit()
    for i, cause in enumerate(causes, start=1):
        res = batches.apply(c, [{"task_id": i, "op": "set", "fields": {"name": f"Renamed {i}"}}], "review", D, cause=cause)
        assert res["batch_id"] and c.execute("SELECT COUNT(*) FROM changes WHERE batch_id = ?", (res["batch_id"],)).fetchone()[0] == 1
    assert M.direct_used(c, "2000-01-01") == 3


def test_create_on_a_card_names_the_page_and_its_address_stays_known(cfg, tmp_path):
    from fastapi.testclient import TestClient
    from factotum.api import create_app
    path = tmp_path / "api.db"
    app = create_app(cfg, db_path=str(path))
    world(app.state.conn)
    client = TestClient(app)
    r = client.post("/api/review/suggestions/4/create", json={})
    assert r.status_code == 200, r.text
    c = app.state.conn
    cause = json.loads(c.execute("SELECT cause_json FROM batches WHERE id = ?", (r.json()["batch_id"],)).fetchone()[0] or "null")
    assert isinstance(cause, dict) and cause.get("applied_by") == "page"
    assert M.direct_used(c, "2000-01-01") == 0
    assert c.execute("SELECT counterpart FROM tasks WHERE id = ?", (r.json()["task_id"],)).fetchone()[0] == "mallory@example.com"
    assert "mallory@example.com" in _known(path, cfg)


def test_an_unknown_applier_of_a_tray_claude_staged_is_not_trusted(cfg, db):
    ctx = ctx_for(db, cfg, apply=True)
    ok(ctx, "review_start")
    at(ctx, "s:4")
    ok(ctx, "review_decide", {"ref": "s:4", "decision": "create"})
    c = connect(db)
    assert tray.apply(c, cfg, D, source="review", finish=True, cause={"applied_by": "robot"})["batch_id"]
    assert "mallory@example.com" not in _known(db, cfg)
    assert M.direct_used(c, "2000-01-01") > 0
    c.close()


def test_elsewhere_hears_a_move_made_on_a_named_device(cfg, db):
    ctx = ctx_for(db, cfg)
    st = ok(ctx, "review_start")
    assert st["item"]["ref"] == "t:5"                                       # the driver saw the cursor on the first item
    assert P.driver_of("page · iPhone") == "page" and P.driver_of("connector") == "connector" and P.driver_of(None) == ""
    c = connect(db)
    P.move(c, cfg, D, page_view(db, cfg)["id"], "goto", key="t:7", by="page · iPhone")
    c.commit()
    v = P.view(c, cfg, D)
    assert v["moved_by"] == "page · iPhone"
    assert RM.elsewhere(c, v, "connector", D) == RM.SAID["moved_screen"].format(name="Write the conference paper")
    c.close()


def test_the_page_counts_the_assistant_as_claude():
    js = APP_JS.read_text()
    m = re.search(r"const CLAUDE_ORIGINS = \[([^\]]*)\];", js)
    assert m and {s.strip().strip("'") for s in m.group(1).split(",")} == {"connector", "skill", "assistant"}
    at_ = js.index("const CLAUDE_ORIGINS")

    def body(sig):
        i = js.index(sig)
        assert i > at_, f"{sig} is above CLAUDE_ORIGINS: a const used above its line throws at load"
        return js[i:js.index("\n  }", i) if sig.startswith("function") else js.index(";\n", i)]

    for sig in ("const throughClaude", "const saidToClaude", "function trayFromWords", "const trayClaude"):
        b = body(sig)
        assert "CLAUDE_ORIGINS" in b, sig
        assert "=== 'connector'" not in b and "=== 'skill'" not in b, sig
    mw = js[js.index("function movedWhere"):js.index("\n  }", js.index("function movedWhere"))]
    assert "/^aloud/" in mw and "'by Review aloud'" in mw
    for name in ("const WHO = {", "const SOURCE_NAMES = {"):                     # a batch from either never prints a raw key
        m = js[js.index(name):js.index("};", js.index(name))]
        assert "assistant: 'Claude, in Review aloud'" in m and "said: 'you, aloud'" in m, name


# --- fix round 1 ----------------------------------------------------------------------------------------------
# A batch's cause marks the tasks it changed "updated by a linked task" only when a ripple wrote it (relations.annotate);
# a ripple still does: tests/test_stage5.py::test_review_says_what_the_linked_task_did_and_what_the_ripple_wrote and
# tests/test_stage4_derived.py::test_changed_names_the_task_whose_batch_touched_this_one_since_last_seen pin it.

def test_the_ripple_source_annotate_reads_is_the_ripples_run_kind():
    """Fix pass 2026-11-21, item 5: relations cannot import ripple (ripple imports relations), so the value is pinned here."""
    from factotum import relations, ripple
    assert relations.RIPPLE_SOURCE == ripple.RUN_KIND == "ripple"


def _no_linked_change(c, cfg, tid):
    from factotum import lifecycle, relations
    from factotum.db import get_task
    t = relations.annotate(c, [get_task(c, tid)])[0]
    assert t["rel"].get("changed") is None
    assert "linked_changed" not in lifecycle.review_reasons(t, D, cfg, None)


def test_create_on_a_card_does_not_mark_the_new_task_as_changed_by_a_linked_task(cfg, tmp_path):
    from fastapi.testclient import TestClient
    from factotum.api import create_app
    app = create_app(cfg, db_path=str(tmp_path / "api.db"))
    world(app.state.conn)
    r = TestClient(app).post("/api/review/suggestions/4/create", json={})
    assert r.status_code == 200, r.text
    _no_linked_change(app.state.conn, cfg, r.json()["task_id"])


def test_a_page_apply_through_the_tray_does_not_mark_its_task_as_changed_by_a_linked_task(cfg, tmp_path):
    c = connect(tmp_path / "t.db")
    init_db(c)
    mk(c, 1, name="Book the room")
    c.commit()
    tray.write(c, [{"put": "1:due", "entry": {"task_id": 1, "op": "set", "fields": {"due": "2026-12-01"}, "label": "due Dec 1"}}], "page")
    c.commit()
    res = tray.apply(c, cfg, D, source="ui", cause={"applied_by": "page"})
    assert res["batch_id"] and c.execute("SELECT due FROM tasks WHERE id = 1").fetchone()[0] == "2026-12-01"
    _no_linked_change(c, cfg, 1)


def _review_batch_adds_an_address(db, cause, source="review"):
    c = connect(db)
    mk(c, 40, name="Write back to the visitor")
    c.commit()
    batches.apply(c, [{"task_id": 40, "op": "set", "fields": {"counterpart": "eve@example.com"}}], source, D, cause=cause)
    c.close()


def test_an_address_from_a_review_batch_claude_staged_with_no_applier_is_not_trusted(cfg, db):
    _review_batch_adds_an_address(db, {"staged_by": {"connector": 1}})
    assert "eve@example.com" not in _known(db, cfg)


def test_an_address_from_a_tray_claude_staged_and_the_owner_applied_by_his_word_is_trusted(cfg, db):
    _review_batch_adds_an_address(db, {"applied_by": "said", "staged_by": {"connector": 1}})
    assert "eve@example.com" in _known(db, cfg)


def test_an_address_the_assistant_wrote_directly_is_not_trusted(cfg, db):
    _review_batch_adds_an_address(db, None, source="assistant")
    assert "eve@example.com" not in _known(db, cfg)
