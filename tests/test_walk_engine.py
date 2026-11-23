"""The walk engine (the assistant, stage 1, Task 3): `factotum/walk.py` holds the kind, the plan of states and the reads;
Review's pass is its first kind (`review_pass.REVIEW`) behind the same facade. A test-only kind, `test_list` (not shared,
not day-bound, no arrivals, no groups, no checkpoint), proves that a later stage's kinds fit before they exist."""
import ast
import dataclasses
import json
import re
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from stage4_helpers import mk
from test_review_groups import new

import review_parity as R
from factotum import api, batches, review_mcp, review_pass, review_queue, suggestions, tray, walk
from factotum.aloud import turns as T
from factotum.db import connect, get_task, init_db

D = R.D
BY = "page · Desk"
WALK_PY = Path(__file__).resolve().parent.parent / "factotum" / "walk.py"
TEST_WORDS = {"not_found": "no test walk {id}", "ended": "test walk ended", "no_item": "not in this test walk",
              "moved_meanwhile": "test walk moved", "not_group": "no groups here", "not_member": "no member"}


def _test_source(conn, cfg, today, row):
    """An entry {key, task} for every stored key whose task exists."""
    out = []
    for r in walk.items(conn, row["id"]):
        t = get_task(conn, int(r["key"][2:])) if r["key"].startswith("t:") and r["key"][2:].isdigit() else None
        if t:
            out.append({"key": r["key"], "task": t})
    return {"tasks": out, "cards": []}


def _test_state(key, stored, entry, deciding, keys, evs):
    if key in deciding:
        return "decided"
    if entry is None:
        return "gone"
    if entry["task"].get("status") != "open":
        return "closed"
    return "passed" if stored and stored.get("passes") else "waiting"


def _kind(name="test_list", words=TEST_WORDS):
    return walk.Kind(name=name, shared=False, day_bound=False, arrivals=False, ends=("finished",), drivers=("page",),
                     words=dict(words), source=lambda conn, cfg, today, row: _test_source(conn, cfg, today, row),
                     state=lambda *a: _test_state(*a))


@pytest.fixture
def test_kind():
    k = walk.register(_kind())
    yield k
    walk.unregister("test_list")


def add_walk(conn, kind, keys, *, session_id=None, cursor=None, state="item", kinds=None, members=None) -> int:
    """A walk of `kind` holding `keys` at pos 1, 2, 3, … (a key's item kind from `kinds`, else by its key)."""
    wid = conn.execute("INSERT INTO walks (kind, session_id, day, started_at, started_by, state, cursor_key) VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (kind, session_id, D.isoformat(), "2026-11-19T08:00:00+00:00", BY, state, cursor or (keys[0] if keys else None))).lastrowid
    for i, k in enumerate(keys):
        conn.execute("INSERT INTO walk_items (walk_id, key, pos, kind, members_json, added_at) VALUES (?, ?, ?, ?, ?, ?)",
                     (wid, k, float(i + 1), (kinds or {}).get(k, walk.item_kind(k)), json.dumps((members or {})[k]) if k in (members or {}) else None,
                      "2026-11-19T08:00:00+00:00"))
    conn.commit()
    return wid


def review_world(conn, cfg):
    pcfg = R.parity_cfg(cfg)
    R.parity_world(conn, pcfg)
    v = review_pass.begin_or_resume(conn, pcfg, D, by=BY)
    conn.commit()
    return pcfg, v


# --- the engine stands alone ----------------------------------------------------------------------------------

def test_the_engine_imports_none_of_reviews_modules():
    banned = {"review_queue", "review_pass", "suggestions", "recommend", "lifecycle"}
    seen = []
    for node in ast.walk(ast.parse(WALK_PY.read_text())):             # top-level and inside functions alike
        if isinstance(node, ast.Import):
            seen += [part for a in node.names for part in a.name.split(".")]
        elif isinstance(node, ast.ImportFrom):
            seen += [part for part in (node.module or "").split(".")] + [a.name for a in node.names]
    assert seen and not banned & set(seen), sorted(banned & set(seen))
    assert "__import__" not in WALK_PY.read_text() and "importlib" not in WALK_PY.read_text()


def test_review_pass_plan_is_the_engines_plan_with_review(conn, cfg):
    pcfg, _ = review_world(conn, cfg)
    assert review_pass.plan.func is walk.plan and review_pass.plan.args == (review_pass.REVIEW,)
    assert walk.KINDS["review"] is review_pass.REVIEW and review_pass.REVIEW.name == "review"
    assert review_pass.Plan is walk.Plan and review_pass.NoPass is walk.NoWalk and review_pass.Ended is walk.Ended
    assert review_pass.UNDECIDED is walk.UNDECIDED and review_pass.SETTLED is walk.SETTLED and review_pass.SAID_KEPT == walk.SAID_KEPT
    row = review_pass.live(conn)
    q1, p1 = review_pass._read(conn, pcfg, D, row)
    q2, p2 = walk.read(conn, pcfg, D, row)
    assert q1 == q2 and p1 == p2 and p1.members and p1.order
    assert review_pass._plan(conn, pcfg, D, row, q1) == p1


def test_review_is_registered_as_the_brief_says():
    K = review_pass.REVIEW
    assert (K.shared, K.day_bound, K.arrivals) == (True, True, True)
    assert K.ends == review_pass.ENDS and K.drivers == review_pass.DRIVERS
    assert K.words["not_found"] == "no review {id}" and review_pass.WORDS["not_found"] == "no review {id}"
    assert {k: v for k, v in K.words.items()} == review_pass.WORDS
    assert (K.groups.min, K.groups.max) == (review_pass.GROUP_MIN, review_pass.GROUP_MAX)
    assert K.groups.form({"review": {"group_alike": False}}) is False
    for name in ("place", "on_open", "on_arrive", "stage", "moves_on", "ends_after_apply", "cap", "source", "state"):
        assert callable(getattr(K, name)), name


def test_reviews_hooks_look_their_callees_up_when_called(conn, cfg, monkeypatch):
    """A test that patches review_queue.items, review_queue.order_key, review_pass._state, review_pass.alike or
    suggestions.session reaches the walk: every hook looks its callee up when called, none holds the function object."""
    pcfg, _ = review_world(conn, cfg)
    row = review_pass.live(conn)
    calls = []
    for mod, name in ((review_queue, "items"), (review_queue, "order_key"), (review_pass, "_state"), (review_pass, "alike"),
                      (review_pass, "_cap"), (review_pass, "_decision"), (suggestions, "session"), (review_pass, "_offered"),
                      (review_pass, "_stage")):
        real = getattr(mod, name)
        monkeypatch.setattr(mod, name, lambda *a, _r=real, _n=name, **k: calls.append(_n) or _r(*a, **k))
    walk.read(conn, pcfg, D, row)
    assert {"items", "_state", "alike"} <= set(calls), calls
    K = review_pass.REVIEW
    entry = {"key": "t:1", "task": {"id": 1}, "reasons": ["new"]}
    P0 = walk.read(conn, pcfg, D, row)[1]
    for name, call in (("_cap", lambda: K.cap(pcfg)), ("_decision", lambda: K.moves_on(None, "t:1", "keep")),
                       ("session", lambda: K.on_open(conn, pcfg, D)), ("order_key", lambda: K.place(entry, D, pcfg)),
                       ("items", lambda: K.source(conn, pcfg, D, row)), ("alike", lambda: K.groups.alike(conn, pcfg, {"tasks": []}, D)),
                       ("_state", lambda: K.state("t:1", None, None, {}, set(), set())), ("_offered", lambda: K.on_arrive(conn, D, [], {})),
                       ("_stage", lambda: K.stage(conn, pcfg, D, P0, "t:1", "keep_all", {}, from_chat=None,
                                                  origin="page", device=None))):
        calls.clear()
        try:
            call()
        except review_pass.Refused:                                   # keep_all on a task: refused after the spy saw the call
            assert name == "_stage"
        assert calls[:1] == [name], (name, calls)                     # the hook's own callee, reached first and through the patch
    conn.rollback()


def test_a_suggested_answer_on_a_settled_item_reached_with_back_moves_on_as_its_decision(conn, cfg):
    """REVIEW.stage hands moves_on the recommendation (its dict), not the word `rec`: on an item in front that was settled
    already (reached with Back) only a decision moves on, and a suggested Keep is one, so the cursor goes on as Keep's
    own press does, where Pin there stays (tests/test_review_pass.py)."""
    from test_review_pass import begin, dec, mv, tasks
    tasks(conn, 3)
    v = begin(conn, cfg)
    assert v["current"]["recommendation"]["steps"] == ["keep"]
    dec(conn, cfg, "t:1", "keep")
    _, v = mv(conn, cfg, "back")
    assert v["cursor_key"] == "t:1" and v["current"]["state"] == "decided" and v["current"]["recommendation"]["steps"] == ["keep"]
    out, v = dec(conn, cfg, "t:1", "rec")
    assert out["advanced"] is True and v["cursor_key"] == "t:2"
    out, judged = review_pass.REVIEW.stage(conn, cfg, D, review_pass._read(conn, cfg, D, review_pass.live(conn))[1], "t:2", "rec",
                                           {"steps": ["keep"]}, from_chat=None, origin="page", device=None)
    assert isinstance(judged, dict) and judged["steps"] == ["keep"] and review_pass._decision(None, "t:2", judged) is True
    conn.rollback()


# --- a kind of its own: no arrivals, no groups, a closed task kept in place ---------------------------------------

def test_a_kind_without_arrivals_keeps_its_stored_order(conn, cfg, test_kind):
    for i in (1, 2, 3, 4):
        mk(conn, i)
    wid = add_walk(conn, "test_list", ["t:3", "t:1", "t:2"])
    src, P = walk.read(conn, cfg, D, walk.row(conn, wid, kind="test_list"))
    assert P.order == ["t:3", "t:1", "t:2"] and P.arrivals == [] and "t:4" not in P.pos
    assert [e["key"] for e in src["tasks"]] == ["t:3", "t:1", "t:2"]
    assert P.cursor == "t:3" and P.state == "item"
    assert walk.after(P, "t:3") == ("t:1", False) and walk.after(P, "t:2") == ("t:3", True)
    big = walk.plan(test_kind, walk.row(conn, wid), walk.items(conn, wid), {"tasks": [{"key": "t:4", "task": get_task(conn, 4)}] + src["tasks"]},
                    [], D)
    assert big.order == ["t:3", "t:1", "t:2"] and "t:4" not in big.states        # a source item the walk does not hold never arrives


def test_a_closed_task_keeps_its_place_in_a_test_walk(conn, cfg, test_kind):
    for i in (1, 2, 3):
        mk(conn, i)
    wid = add_walk(conn, "test_list", ["t:3", "t:1", "t:2"])
    batches.apply(conn, [{"task_id": 1, "op": "done", "fields": {}}], source="ui", today=D)
    conn.commit()
    _, P = walk.read(conn, cfg, D, walk.row(conn, wid))
    assert P.states == {"t:3": "waiting", "t:1": "closed", "t:2": "waiting"}
    assert P.order == ["t:3", "t:1", "t:2"] and P.shown() == ["t:3", "t:1", "t:2"] and P.undecided() == ["t:3", "t:2"]
    tr = [["1", {"task_id": 2, "op": "keep", "fields": {}}, {"decides": "t:2"}]]
    _, P = walk.read(conn, cfg, D, walk.row(conn, wid), tray_entries=tr)
    assert P.states["t:2"] == "decided" and P.undecided() == ["t:3"]


def test_a_kind_without_groups_never_groups(conn, cfg, test_kind):
    for i in (4, 5, 6):
        new(conn, i, rec=R.REC_A)
    wid = add_walk(conn, "test_list", ["t:4", "t:5", "t:6"])
    src, P = walk.read(conn, cfg, D, walk.row(conn, wid))
    assert P.members == {} and P.dissolved == {} and P.regrouped == {} and P.member_of == {}
    assert P.order == ["t:4", "t:5", "t:6"]
    alike = review_pass.alike(conn, cfg, review_queue.items(conn, cfg, D), D)
    assert set(alike) == {"t:4", "t:5", "t:6"}                        # Review would group them
    P = walk.plan(test_kind, walk.row(conn, wid), walk.items(conn, wid), src, [], D, alike=alike, form=True, cfg=cfg)
    assert P.members == {} and P.dissolved == {} and P.regrouped == {}
    g = add_walk(conn, "test_list", ["g:x", "t:4"], session_id=2, kinds={"g:x": "group"}, members={"g:x": [5]})      # a stored group, held as it is
    P = walk.plan(test_kind, walk.row(conn, g), walk.items(conn, g), src, [], D, alike=alike, form=True, cfg=cfg)
    assert P.dissolved == {} and P.members == {} and P.order == ["g:x", "t:4"]


def test_a_kind_with_groups_of_its_own_size_groups_by_its_bounds():
    """A kind that groups (as a later list kind may) is held to its own `groups.min` / `groups.max`, not Review's 2 and 8:
    two alike arrivals stay apart under a minimum of three, and four split into two groups under a maximum of three. Its
    `place` orders the arrivals and `form` is what the caller passes."""
    k = walk.Kind(name="test_groups", shared=False, day_bound=False, arrivals=True, ends=("finished",), drivers=("page",),
                  words=dict(TEST_WORDS), source=lambda *a: {"tasks": [], "cards": []}, state=lambda *a: _test_state(*a),
                  place=lambda e, today, cfg: (1, e["key"]),
                  groups=walk.Groups(alike=lambda *a: {}, form=lambda cfg: True, min=3, max=3))
    row = {"state": "empty", "cursor_key": None}

    def src(n):
        return {"tasks": [{"key": f"t:{i}", "task": {"id": i, "status": "open"}} for i in range(1, n + 1)], "cards": []}

    def alike(n):
        return {f"t:{i}": {"base": "g:b", "prov": {}} for i in range(1, n + 1)}
    P = walk.plan(k, row, [], src(2), [], D, alike=alike(2), form=True)
    assert P.members == {} and P.order == ["t:1", "t:2"] and P.state == "item" and P.cursor == "t:1"
    P = walk.plan(k, row, [], src(4), [], D, alike=alike(4), form=True)
    assert P.members == {"g:b": ["t:1", "t:2"], "g:b:2": ["t:3", "t:4"]} and P.order == ["g:b", "g:b:2"]
    P = walk.plan(k, row, [], src(4), [], D, alike=alike(4), form=False)
    assert P.members == {} and P.order == ["t:1", "t:2", "t:3", "t:4"]


def test_a_group_in_front_that_dissolves_to_nothing_moves_the_cursor_on_not_back():
    """A stored group in front left with no member (its members all stored by themselves, or none) is gone, and the cursor
    goes to the first undecided item AFTER where it stood, never back to one before it; with nothing undecided after it,
    the walk reads as ended (and an end with something undecided before it as back on that, as every end does)."""
    k = walk.Kind(name="test_dissolve", shared=False, day_bound=False, arrivals=False, ends=("finished",), drivers=("page",),
                  words=dict(TEST_WORDS), source=lambda *a: {"tasks": [], "cards": []}, state=lambda *a: _test_state(*a),
                  groups=walk.Groups(alike=lambda *a: {}, form=lambda cfg: False, min=2, max=8))
    src = {"tasks": [{"key": f"t:{i}", "task": {"id": i, "status": "open"}} for i in (1, 3)], "cards": []}
    stored = [{"key": "t:1", "pos": 1.0, "kind": "task"}, {"key": "g:x", "pos": 2.0, "kind": "group", "members_json": "[]"},
              {"key": "t:3", "pos": 3.0, "kind": "task"}]
    P = walk.plan(k, {"state": "item", "cursor_key": "g:x"}, stored, src, [], D)
    assert P.dissolved == {"g:x": None} and (P.state, P.cursor) == ("item", "t:3") and P.order == ["t:1", "t:3"]
    P = walk.plan(k, {"state": "item", "cursor_key": "g:x"}, stored[:2], src, [["1", {}, {"decides": "t:1"}]], D)
    assert (P.state, P.cursor) == ("end", None)
    P = walk.plan(k, {"state": "item", "cursor_key": "g:x"}, stored[:2], src, [], D)
    assert (P.state, P.cursor) == ("item", "t:1")


def test_read_takes_the_source_and_the_tray_it_is_given(conn, cfg, test_kind):
    for i in (1, 2):
        mk(conn, i)
    wid = add_walk(conn, "test_list", ["t:1", "t:2"])
    row = walk.row(conn, wid)
    src, P = walk.read(conn, cfg, D, row, source={"tasks": [{"key": "t:2", "task": get_task(conn, 2)}], "cards": []})
    assert P.states == {"t:1": "gone", "t:2": "waiting"} and [e["key"] for e in src["tasks"]] == ["t:2"]
    src, P = walk.read(conn, cfg, D, row, tray_entries=[["2", {"task_id": 2, "op": "keep"}, {"decides": "t:2"}]])
    assert P.states == {"t:1": "waiting", "t:2": "decided"}


def test_two_kinds_at_once_do_not_see_each_others_items(conn, cfg, test_kind):
    other = walk.register(_kind("test_other", dict(TEST_WORDS, not_found="no other walk {id}")))
    try:
        for i in (1, 2, 3, 4):
            mk(conn, i)
        a = add_walk(conn, "test_list", ["t:1", "t:2"])
        b = add_walk(conn, "test_other", ["t:4", "t:3"])
        _, Pa = walk.read(conn, cfg, D, walk.live(conn, "test_list"))
        _, Pb = walk.read(conn, cfg, D, walk.live(conn, "test_other"))
        assert Pa.order == ["t:1", "t:2"] and Pb.order == ["t:4", "t:3"]
        assert walk.live(conn, "test_list")["id"] == a and walk.live(conn, "test_other")["id"] == b
        with pytest.raises(walk.NoWalk, match=f"^no other walk {a}$"):
            walk.row(conn, a, kind="test_other")
        assert walk.kind_of(walk.row(conn, b)) is other
    finally:
        walk.unregister("test_other")


def test_register_refuses_another_kind_under_a_name_already_registered(test_kind):
    assert walk.register(test_kind) is test_kind                      # the same object again: nothing new
    with pytest.raises(ValueError, match="test_list"):
        walk.register(_kind())
    assert walk.KINDS["test_list"] is test_kind
    with pytest.raises(ValueError, match="review"):
        walk.register(_kind("review"))
    assert walk.KINDS["review"] is review_pass.REVIEW
    walk.unregister("not_a_kind")                                     # taking away what is not there is nothing


def test_a_walk_of_a_kind_nothing_registered_cannot_be_read_and_review_is_unaffected(conn, cfg):
    pcfg, v = review_world(conn, cfg)
    wid = add_walk(conn, "from_a_newer_build", ["t:1"])
    row = walk.row(conn, wid)
    with pytest.raises(walk.UnknownKind, match="from_a_newer_build"):
        walk.read(conn, pcfg, D, row)
    with pytest.raises(LookupError):
        walk.kind_of(row)
    assert review_pass.live(conn)["id"] == v["id"] and review_pass.view(conn, pcfg, D)["cursor_key"] == v["cursor_key"]
    with pytest.raises(review_pass.NoPass, match=f"^no review {wid}$"):
        review_pass._row(conn, wid)


def test_walk_row_of_another_kind_says_that_kinds_words(conn, cfg, test_kind):
    pcfg, v = review_world(conn, cfg)
    with pytest.raises(walk.NoWalk, match=f"^no test walk {v['id']}$"):
        walk.row(conn, v["id"], kind="test_list")
    with pytest.raises(walk.NoWalk, match="^no walk 9999$"):
        walk.row(conn, 9999)
    with pytest.raises(walk.NoWalk, match="^no walk 9999$"):
        walk.row(conn, 9999, kind="not_registered")
    assert walk.row(conn, v["id"])["kind"] == "review" and walk.row(conn, v["id"], kind="review")["id"] == v["id"]


# --- the reads ------------------------------------------------------------------------------------------------

def test_walk_live_reads_through_its_index(conn, cfg, monkeypatch):
    got = []
    real = walk.rows
    monkeypatch.setattr(walk, "rows", lambda c, sql, params=(): got.append((sql, params)) or real(c, sql, params))
    walk.live(conn, "review")
    walk.live(conn, "test_list", session_id=7)
    assert len(got) == 2
    for sql, params in got:
        plan = " ".join(r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + sql, params).fetchall())
        assert "idx_walk_live" in plan, plan


def test_live_is_per_kind_and_session(conn, cfg, test_kind):
    mk(conn, 1)
    r = add_walk(conn, "review", ["t:1"])
    t = add_walk(conn, "test_list", ["t:1"], session_id=7)
    assert walk.live(conn, "review")["id"] == r and review_pass.live(conn)["id"] == r
    assert walk.live(conn, "test_list", session_id=7)["id"] == t
    assert walk.live(conn, "test_list") is None and walk.live(conn, "review", session_id=7) is None
    conn.execute("UPDATE walks SET ended_at = '2026-11-19T09:00:00+00:00' WHERE id = ?", (t,))
    assert walk.live(conn, "test_list", session_id=7) is None


def test_a_walk_of_another_kind_is_not_reviews(conn, cfg, test_kind, tmp_path):
    p = tmp_path / "w.db"
    c = connect(p)
    init_db(c)
    mk(c, 1)
    mk(c, 2)
    wid = add_walk(c, "test_list", ["t:1", "t:2"])
    with pytest.raises(review_pass.NoPass) as e:
        review_pass._row(c, wid)
    assert str(e.value) == f"no review {wid}"
    c.close()
    client = TestClient(api.create_app(cfg, db_path=str(p)))
    r = client.post(f"/api/review/pass/{wid}/move", json={"to": "next", "from": "t:1"})
    assert r.status_code == 404 and r.json() == {"detail": f"no review {wid}"}
    r = client.post(f"/api/review/pass/{wid}/group", json={"key": "g:x", "op": "one_by_one"})
    assert r.status_code == 404 and r.json() == {"detail": f"no review {wid}"}


def test_members_arrived_and_started_at_read_the_walk(conn, cfg):
    pcfg, v = review_world(conn, cfg)
    pid, row = v["id"], review_pass.live(conn)
    g = "g:rec:of_aaa"
    assert walk.members(conn, pid, g) == [4, 5, 6] and T.group_ids(conn, g) == [4, 5, 6]
    assert walk.members(conn, pid, "t:1") == [] and walk.members(conn, pid, "g:none") == [] and walk.members(conn, 9999, g) == []
    assert T.group_ids(conn, "t:2") == [] and T.group_ids(conn, "g:none") == []
    conn.execute("UPDATE walk_items SET members_json = 'not json' WHERE walk_id = ? AND key = ?", (pid, g))
    assert walk.members(conn, pid, g) == [] and T.group_ids(conn, g) == []
    conn.execute("UPDATE walk_items SET members_json = '[4, \"5\", true, 6]' WHERE walk_id = ? AND key = ?", (pid, g))
    assert walk.members(conn, pid, g) == [4, 6]
    conn.rollback()
    front = v["cursor_key"]
    assert walk.arrived(conn, pid, front) is True
    behind = next(k for k in review_pass._read(conn, pcfg, D, row)[1].order if k != front)
    assert walk.arrived(conn, pid, behind) is False and walk.arrived(conn, pid, "t:999") is False
    assert walk.started_at(conn, pid) == row["started_at"] != "" and walk.started_at(conn, 9999) == ""
    assert review_mcp._arrived(conn, pid, front, "connector") is False          # in front, not read out by this driver
    review_pass.seen(conn, pid, "connector", said={front: {}, behind: {}})
    conn.commit()
    assert review_mcp._arrived(conn, pid, front, "connector") is True
    assert review_mcp._arrived(conn, pid, behind, "connector") is False         # read out, never in front
    assert review_mcp._arrived(conn, pid, front, "skill") is False
    w = review_mcp._waiting(conn, v)
    assert w["entries"] == 0 and w["proposals"] == 0
    tray.write(conn, [{"put": "3", "entry": {"task_id": 3, "op": "keep", "fields": {}, "label": "kept"}}], "page", "Desk")
    conn.commit()
    conn.execute("UPDATE walks SET started_at = '2000-01-01T00:00:00+00:00' WHERE id = ?", (pid,))
    assert review_mcp._waiting(conn, v)["entries"] == 0                         # staged after the pass began
    conn.execute("UPDATE walks SET started_at = '2099-01-01T00:00:00+00:00' WHERE id = ?", (pid,))
    assert review_mcp._waiting(conn, v)["entries"] == 1                         # staged before it
    conn.rollback()


def test_the_reads_run_on_a_query_only_connection(conn, cfg, tmp_path, test_kind):
    p = tmp_path / "ro.db"
    c = connect(p)
    init_db(c)
    pcfg, v = review_world(c, cfg)
    mk(c, 20)
    tw = add_walk(c, "test_list", ["t:20"], session_id=3)
    c.close()
    ro = connect(p)
    ro.execute("PRAGMA query_only = ON")
    row = walk.live(ro, "review")
    assert row["id"] == v["id"] and walk.row(ro, v["id"], kind="review")["id"] == v["id"]
    assert [r["key"] for r in walk.items(ro, v["id"])]
    src, P = walk.read(ro, pcfg, D, row)
    assert P.cursor == v["cursor_key"] and src["tasks"]
    assert walk.members(ro, v["id"], "g:rec:of_aaa") == [4, 5, 6] and walk.arrived(ro, v["id"], v["cursor_key"]) is True
    assert walk.started_at(ro, v["id"]) == row["started_at"]
    assert walk.drivers(row) == {} and walk.said_by(row, "connector") == {}
    t = walk.live(ro, "test_list", session_id=3)
    assert t["id"] == tw and walk.read(ro, pcfg, D, t)[1].order == ["t:20"]
    assert review_pass.view(ro, pcfg, D)["id"] == v["id"]
    with pytest.raises(Exception):
        ro.execute("UPDATE walks SET rev = rev + 1")                         # it really is read-only
    ro.close()



# === Task 4: the writes ============================================================================================
# Four behaviours of Review's own that neither the parity harness nor Review's existing tests pinned (found by mutation in
# Task 1's re-review): each asserts what the code did at 27a2bab, through the facade, on a real database.

def _planner_card(conn) -> int:
    from test_polish import _card
    return _card(conn, "planner")


def test_n03_dismiss_on_a_card_reached_with_back_moves_on(conn, cfg):
    """A suggestion card settled before (Create staged), reached again with Back: Dismiss there changes its decision, and a
    decision moves on (only an option that is not one stays), as Create or Dismiss on a waiting card does."""
    from test_review_pass import begin, dec, mv, tasks
    tasks(conn, 2)
    card = f"s:{_planner_card(conn)}"
    v = begin(conn, cfg)
    assert [r["key"] for r in v["list"]] == ["t:1", "t:2", card]
    dec(conn, cfg, "t:1", "keep")
    dec(conn, cfg, "t:2", "keep")
    out, v = dec(conn, cfg, card, "create")
    assert out["advanced"] is True and v["state"] == "end"
    _, v = mv(conn, cfg, "back")
    assert v["cursor_key"] == card and v["current"]["state"] == "decided"
    mk(conn, 3)                                                       # something undecided after the card when Dismiss is pressed
    out, v = dec(conn, cfg, card, "dismiss")
    assert out["advanced"] is True and v["cursor_key"] == "t:3" and v["state"] == "item"


def test_n04_accepting_a_drop_proposal_on_a_task_reached_with_back_moves_on(conn, cfg):
    """A task with the planner's drop proposal, settled before (Keep staged) and reached again with Back: accepting the
    proposal is a decision (an accepted done or drop), so the cursor moves on."""
    from test_review_pass import begin, dec, mv, tasks
    tasks(conn, 3)
    eid = conn.execute("INSERT INTO evidence (task_id, kind, ref, label, excerpt, at) VALUES (1, 'proposal', ?, 'drop it', 'Nobody needs it.', ?)",
                       (json.dumps({"op": "drop", "task_id": 1, "fields": {}}), "2026-11-18T10:00:00+00:00")).lastrowid
    conn.commit()
    v = begin(conn, cfg)
    assert v["cursor_key"] == "t:1" and f"accept:{eid}" in [o["id"] for o in v["current"]["options"]]
    out, v = dec(conn, cfg, "t:1", "keep")
    assert out["advanced"] is True and v["cursor_key"] == "t:2"
    _, v = mv(conn, cfg, "back")
    assert v["cursor_key"] == "t:1" and v["current"]["state"] == "decided"
    out, v = dec(conn, cfg, "t:1", f"accept:{eid}")
    assert out["advanced"] is True and v["cursor_key"] == "t:2"


def test_n01_seen_without_said_refreshes_the_drivers_look_time(conn, cfg):
    """`seen` with no `said` still writes the driver's `at` (what the page's "Through Claude" line measures from) and keeps
    what it said before; the pass's rev does not move."""
    from test_review_pass import begin, tasks
    tasks(conn, 2)
    v = begin(conn, cfg)
    review_pass.seen(conn, v["id"], "connector", said={"t:1": {}})
    conn.commit()
    d = json.loads(conn.execute("SELECT drivers_json FROM walks WHERE id = ?", (v["id"],)).fetchone()[0])
    d["connector"]["at"] = "2000-01-01T00:00:00+00:00"
    conn.execute("UPDATE walks SET drivers_json = ? WHERE id = ?", (json.dumps(d), v["id"]))
    conn.commit()
    rev = conn.execute("SELECT rev FROM walks WHERE id = ?", (v["id"],)).fetchone()[0]
    review_pass.seen(conn, v["id"], "connector")
    conn.commit()
    row = review_pass.live(conn)
    got = walk.drivers(row)["connector"]
    assert got["at"] != "2000-01-01T00:00:00+00:00" and got["at"] > "2026" and got["said"] == {"t:1": {}}
    assert row["rev"] == rev


def test_n09_after_apply_on_another_days_pass_does_not_end_it(conn, cfg):
    """`after_apply` with cfg and today on a live pass of another day, everything in it decided: it is not ended (applied
    or otherwise) and, with nothing to note, its rev stays; on the pass's own day the same call ends it `applied`."""
    from datetime import timedelta
    from test_review_pass import begin, dec, tasks
    tasks(conn, 2)
    v = begin(conn, cfg)
    dec(conn, cfg, "t:1", "keep")
    dec(conn, cfg, "t:2", "keep")
    rev = conn.execute("SELECT rev FROM walks WHERE id = ?", (v["id"],)).fetchone()[0]
    review_pass.after_apply(conn, ["t:1", "t:2"], None, cfg=cfg, today=D + timedelta(days=1))
    conn.commit()
    assert tuple(conn.execute("SELECT ended_at, end_why, rev FROM walks WHERE id = ?", (v["id"],)).fetchone()) == (None, None, rev)
    review_pass.after_apply(conn, ["t:1", "t:2"], None, cfg=cfg, today=D)
    conn.commit()
    assert conn.execute("SELECT end_why FROM walks WHERE id = ?", (v["id"],)).fetchone()[0] == "applied"


# --- the writes: the lock, no commit, compare-and-set ------------------------------------------------------------------



class _Log:
    """A connection that writes down every statement it runs (and raises on the one `boom` matches)."""

    def __init__(self, conn, boom=None):
        object.__setattr__(self, "_c", conn)
        object.__setattr__(self, "log", [])
        object.__setattr__(self, "_boom", boom)

    def __getattr__(self, name):
        return getattr(self._c, name)

    def __setattr__(self, name, value):
        setattr(self._c, name, value)

    def _see(self, sql):
        self.log.append(sql)
        if self._boom is not None and self._boom(sql):
            raise RuntimeError("boom")

    def execute(self, sql, params=()):
        self._see(sql)
        return self._c.execute(sql, params)

    def executemany(self, sql, seq):
        self._see(sql)
        return self._c.executemany(sql, seq)


def _review_writes(pcfg, pid, front):
    """Every walk write once, on Review's walk, as (name, call(conn))."""
    return [("begin", lambda c: walk.begin(c, pcfg, D, "review", by=BY)),
            ("begin fresh", lambda c: walk.begin(c, pcfg, D, "review", by=BY, fresh=True)),
            ("move", lambda c: walk.move(c, pcfg, D, pid, "next", from_key=front, by=BY, kind="review")),
            ("decide", lambda c: walk.decide(c, pcfg, D, pid, front, "keep", origin="page", by=BY, kind="review")),
            ("regroup", lambda c: walk.regroup(c, pcfg, D, pid, "g:rec:of_aaa", "take_out", task_id=5, by=BY, kind="review")),
            ("end", lambda c: walk.end(c, pid, "finished", kind="review")),
            ("end any kind", lambda c: walk.end(c, pid, "finished")),
            ("after_apply", lambda c: walk.after_apply(c, [front], 1, cfg=pcfg, today=D, kinds=("review",))),
            ("after_apply every kind", lambda c: walk.after_apply(c, [front], 1, cfg=pcfg, today=D)),
            ("seen", lambda c: walk.seen(c, pid, "connector", said={front: {}}, kind="review")),
            ("persist", lambda c: walk.persist(c, pcfg, D, walk.row(getattr(c, "_c", c), pid), by=BY))]   # the row: the caller's read


def test_every_walk_write_takes_the_write_lock_first_and_never_commits(conn, cfg, monkeypatch):
    pcfg, v = review_world(conn, cfg)
    real = walk.begin_write
    for name, call in _review_writes(pcfg, v["id"], v["cursor_key"]):
        assert not conn.in_transaction
        c = _Log(conn)
        monkeypatch.setattr(walk, "begin_write", lambda x, _c=c: _c.log.append("<begin_write>") or real(x))
        call(c)
        assert conn.in_transaction, name                                          # nothing committed: the caller does
        log = c.log
        assert "<begin_write>" in log and log[log.index("<begin_write>") + 1] == "BEGIN IMMEDIATE", (name, log[:3])
        on_walks = [i for i, s in enumerate(log) if re.search(r"\bwalks\b", s)]
        assert on_walks and log.index("<begin_write>") < on_walks[0], (name, log[:5])
        conn.rollback()
        monkeypatch.undo()
    k = walk.register(dataclasses.replace(_kind("test_first"), on_open=None))
    try:
        mk(conn, 30)
        conn.commit()
        c = _Log(conn)
        monkeypatch.setattr(walk, "begin_write", lambda x, _c=c: _c.log.append("<begin_write>") or real(x))
        walk.begin(c, cfg, D, k.name, by=BY, session_id=4, keys=["t:30"])
        assert conn.in_transaction and c.log.index("<begin_write>") < min(i for i, s in enumerate(c.log) if re.search(r"\bwalks\b", s))
        conn.rollback()
    finally:
        walk.unregister("test_first")


@pytest.mark.parametrize("name", [n for n, _ in _review_writes({}, 0, "t:1")])
def test_a_write_that_fails_part_way_leaves_nothing_after_the_callers_rollback(conn, cfg, name):
    """Each write raising at its last statement (after its arrivals, stamps, item rows and tray rows were written): the
    caller's rollback leaves every table as it was, so nothing was committed half-way, and no second BEGIN was taken."""
    pcfg, v = review_world(conn, cfg)
    call = dict(_review_writes(pcfg, v["id"], v["cursor_key"]))[name]
    before = R.raw_snapshot(conn)
    probe = _Log(conn)
    call(probe)                                                       # which statement comes last
    writes = [s for s in probe.log if s.lstrip().upper().startswith(("UPDATE", "INSERT", "DELETE"))]
    conn.rollback()
    if not writes:                                                    # a resume that finds nothing new writes nothing at all
        assert name == "persist" and R.raw_snapshot(conn) == before
        return
    last = writes[-1]
    boom = _Log(conn, boom=lambda s: s == last)
    with pytest.raises(RuntimeError, match="boom"):
        call(boom)
    assert boom.log.count("BEGIN IMMEDIATE") == 1 and conn.in_transaction
    conn.rollback()
    assert R.raw_snapshot(conn) == before


def test_a_stale_rev_writes_nothing(conn, cfg, tmp_path, monkeypatch):
    """Two writers read the walk at rev r; the first's move commits; the second, whose write read the row at r, finds its
    compare-and-set lost: Stale in Review's words, and after its rollback the walk, its items and the tray are as the first
    left them."""
    p = tmp_path / "two.db"
    c1 = connect(p)
    init_db(c1)
    pcfg, v = review_world(c1, cfg)
    c2 = connect(p)
    stale = walk.row(c2, v["id"], kind="review")                     # what the second read at rev r
    out = review_pass.move(c1, pcfg, D, v["id"], "next", from_key=v["cursor_key"], by="page · Phone")
    c1.commit()
    assert out["moved"] is True
    after_first = R.raw_snapshot(c1)
    real = walk.row
    seen = []
    monkeypatch.setattr(walk, "row", lambda c, i, kind=None: seen.append(i) or (stale if len(seen) == 1 else real(c, i, kind=kind)))
    with pytest.raises(walk.Stale) as e:
        review_pass.decide(c2, pcfg, D, v["id"], v["cursor_key"], "keep", origin="page", by=BY)
    assert str(e.value) == "the review moved meanwhile; read it again" == review_pass.WORDS["moved_meanwhile"]
    c2.rollback()
    monkeypatch.undo()
    assert R.raw_snapshot(c2) == after_first
    c1.close()
    c2.close()


def _cursor_rev(conn, wid) -> tuple[int, int]:
    return tuple(conn.execute("SELECT cursor_rev, rev FROM walks WHERE id = ?", (wid,)).fetchone())


def test_cursor_rev_rises_only_when_the_cursor_or_the_state_changes(conn, cfg):
    pcfg, v = review_world(conn, cfg)                                 # three items per sitting
    pid = v["id"]
    c0, r0 = _cursor_rev(conn, pid)
    assert c0 == 1                                                    # the begin: empty → the first item in front

    def step(fn, bumped: bool):
        nonlocal c0, r0
        fn()
        conn.commit()
        c, r = _cursor_rev(conn, pid)
        assert c == c0 + (1 if bumped else 0), (fn, c0, c)
        c0, r0 = c, r
        return review_pass.view(conn, pcfg, D)

    front = lambda: review_pass.view(conn, pcfg, D)["cursor_key"]                               # noqa: E731
    step(lambda: review_pass.seen(conn, pid, "connector", said={front(): {}}), False)
    step(lambda: review_pass.begin_or_resume(conn, pcfg, D, by=BY), False)                     # a resume with nothing new
    step(lambda: review_pass.decide(conn, pcfg, D, pid, front(), "pin", origin="page", by=BY), False)   # stays
    v = step(lambda: review_pass.move(conn, pcfg, D, pid, "next", from_key=front(), by=BY), True)
    v = step(lambda: review_pass.move(conn, pcfg, D, pid, "goto", key=front(), by=BY), False)  # the item in front again
    assert v["checkpoint"]["looked"] == 2
    v = step(lambda: review_pass.decide(conn, pcfg, D, pid, front(), "keep", origin="page", by=BY), True)   # moves on
    assert v["checkpoint"]["looked"] == 3 and v["state"] == "item"
    k = front()
    v = step(lambda: review_pass.move(conn, pcfg, D, pid, "next", from_key=k, by=BY), True)    # the checkpoint
    assert v["state"] == "checkpoint"
    k = v["cursor_key"]
    v = step(lambda: review_pass.move(conn, pcfg, D, pid, "continue", by=BY), True)            # Keep going: same key, state item
    assert v["state"] == "item" and v["cursor_key"] == k
    out = review_pass.move(conn, pcfg, D, pid, "next", from_key="t:999", by=BY)                # moved False: nothing written
    conn.rollback()
    assert out["moved"] is False and _cursor_rev(conn, pid) == (c0, r0)
    v = step(lambda: review_pass.move(conn, pcfg, D, pid, "back", from_key=front(), by=BY), True)
    v = step(lambda: review_pass.move(conn, pcfg, D, pid, "first", by=BY), True)
    v = step(lambda: review_pass.move(conn, pcfg, D, pid, "goto", key="g:rec:of_aaa", by=BY), True)
    v = step(lambda: review_pass.decide(conn, pcfg, D, pid, "t:2", "keep", origin="page", by=BY), False)   # not in front
    v = step(lambda: review_pass.decide(conn, pcfg, D, pid, "t:2", "undecide", origin="page", by=BY), True)  # undecide: in front
    assert v["cursor_key"] == "t:2"
    v = step(lambda: review_pass.move(conn, pcfg, D, pid, "goto", key="g:rec:of_aaa", by=BY), True)
    tray.write(conn, [{"put": "1", "entry": {"task_id": 1, "op": "keep", "fields": {}, "label": "kept"}, "decides": "t:1"}], "page", "Desk")
    conn.commit()
    res = tray.apply(conn, pcfg, D, source="review", finish=True, cause={"applied_by": "page"})    # an Apply that leaves the front as it is
    assert res["batch_id"]
    c, r = _cursor_rev(conn, pid)
    assert c == c0 and r == r0 + 1 and review_pass.live(conn)["cursor_key"] == "g:rec:of_aaa"
    c0, r0 = c, r
    close = lambda *ids: [batches.apply(conn, [{"op": "done", "task_id": i, "fields": {}}], "ui", D) for i in ids]    # noqa: E731
    close(5, 6)                                                       # the group in front left with one task: it is that task
    conn.commit()
    v = step(lambda: review_pass.begin_or_resume(conn, pcfg, D, by=BY), True)
    assert v["cursor_key"] == "t:4"
    for _ in range(20):                                               # everything decided: the end
        v = review_pass.view(conn, pcfg, D)
        if v["state"] == "checkpoint":
            review_pass.move(conn, pcfg, D, pid, "continue", by=BY)
        elif v["state"] == "item":
            key = v["cursor_key"]
            review_pass.decide(conn, pcfg, D, pid, key, "create" if key.startswith("s:") else "keep_all" if key.startswith("g:") else "keep",
                               origin="page", by=BY)
        else:
            break
        conn.commit()
    assert review_pass.view(conn, pcfg, D)["state"] == "end"
    c0, r0 = _cursor_rev(conn, pid)
    R.arrive_plain(conn)                                              # an arrival with the walk at its end: it comes in front
    conn.commit()
    v = step(lambda: review_pass.begin_or_resume(conn, pcfg, D, by=BY), True)
    assert v["cursor_key"] == "t:11"
    step(lambda: review_pass.end(conn, pid, "finished"), True)        # an end is a state change (stage 2A, Task 2: _close)


def test_a_resume_that_finds_nothing_new_writes_nothing(conn, cfg):
    pcfg, v = review_world(conn, cfg)
    before = R.raw_snapshot(conn)
    review_pass.begin_or_resume(conn, pcfg, D, by="connector")
    conn.commit()
    assert R.raw_snapshot(conn) == before


# --- a walk over given keys, for a session (stage 2 starts on it) ------------------------------------------------------

def test_a_session_walk_begins_over_its_keys_and_replaces_the_sessions_last(conn, cfg, test_kind):
    pcfg, v = review_world(conn, cfg)
    conn.execute("UPDATE tasks SET last_offered_at = NULL")
    conn.commit()
    row, src = walk.begin(conn, cfg, D, "test_list", by="aloud", session_id=7, keys=["t:3", "t:1"], view={"name": "due"}, parent_id=None)
    conn.commit()
    assert row["kind"] == "test_list" and row["session_id"] == 7 and json.loads(row["view_json"]) == {"name": "due"}
    assert (row["state"], row["cursor_key"], row["looked"], row["cursor_rev"], row["rev"]) == ("item", "t:3", 1, 1, 2)
    its = walk.items(conn, row["id"])
    assert [(i["key"], i["pos"], i["kind"]) for i in its] == [("t:3", 1.0, "task"), ("t:1", 2.0, "task")]
    assert [bool(i["arrived_at"]) for i in its] == [True, False]
    assert conn.execute("SELECT COUNT(*) FROM tasks WHERE last_offered_at IS NOT NULL").fetchone()[0] == 0   # no Review stamp
    assert [e["key"] for e in src["tasks"]] == ["t:3", "t:1"]
    other, _ = walk.begin(conn, cfg, D, "test_list", by="aloud", session_id=8, keys=["t:2"])
    conn.commit()
    again, _ = walk.begin(conn, cfg, D, "test_list", by="aloud", session_id=7, keys=["t:1", "t:2"], parent_id=row["id"])
    conn.commit()
    assert tuple(conn.execute("SELECT ended_at IS NOT NULL, end_why FROM walks WHERE id = ?", (row["id"],)).fetchone()) == (1, "replaced")
    assert walk.live(conn, "test_list", session_id=7)["id"] == again["id"] and again["parent_id"] == row["id"]
    assert walk.live(conn, "test_list", session_id=8)["id"] == other["id"]
    assert review_pass.live(conn)["id"] == v["id"] and review_pass.live(conn)["ended_at"] is None
    assert [i["key"] for i in walk.items(conn, row["id"])] == ["t:3", "t:1"]          # an ended walk's rows stay


def test_more_than_max_items_or_none_is_refused(conn, cfg, test_kind):
    mk(conn, 1)
    conn.commit()
    before = R.raw_snapshot(conn)
    def caller_bug(**kw):                                             # a developer's ValueError, never Refused (a person's sentence)
        with pytest.raises(ValueError) as e:
            walk.begin(conn, cfg, D, "test_list", by="aloud", session_id=7, **kw)
        assert type(e.value) is ValueError, e.value
        return str(e.value)
    assert str(walk.MAX_ITEMS) in caller_bug(keys=[f"t:{i}" for i in range(walk.MAX_ITEMS + 1)])
    caller_bug(keys=[])
    caller_bug(keys=None)
    assert "twice" in caller_bug(keys=["t:1", "t:2", "t:1"])                  # refused, not the first kept
    assert not conn.in_transaction and R.raw_snapshot(conn) == before
    assert conn.execute("SELECT COUNT(*) FROM walks").fetchone()[0] == 0
    row, _ = walk.begin(conn, cfg, D, "test_list", by="aloud", session_id=7, keys=[f"t:{i}" for i in range(1, walk.MAX_ITEMS + 1)])
    assert len(walk.items(conn, row["id"])) == walk.MAX_ITEMS
    conn.rollback()
    with pytest.raises(ValueError):
        walk.begin(conn, cfg, D, "test_list", by="aloud", keys=["t:1"])               # a session kind needs its session
    with pytest.raises(ValueError):
        walk.begin(conn, cfg, D, "review", by="aloud", session_id=7, keys=["t:1"])    # a shared kind takes none
    with pytest.raises(walk.UnknownKind):
        walk.begin(conn, cfg, D, "not_registered", by="aloud", session_id=7, keys=["t:1"])
    assert not conn.in_transaction


def test_a_key_whose_task_does_not_exist_is_held_and_never_comes_in_front(conn, cfg, test_kind):
    mk(conn, 2)
    conn.commit()
    row, _ = walk.begin(conn, cfg, D, "test_list", by="aloud", session_id=7, keys=["t:404", "t:2"])
    conn.commit()
    assert [i["key"] for i in walk.items(conn, row["id"])] == ["t:404", "t:2"] and row["cursor_key"] == "t:2"
    _, P = walk.read(conn, cfg, D, row)
    assert P.states == {"t:404": "gone", "t:2": "waiting"}
    row, _ = walk.begin(conn, cfg, D, "test_list", by="aloud", session_id=7, keys=["t:404"])
    conn.commit()
    assert (row["state"], row["cursor_key"], row["cursor_rev"]) == ("empty", None, 0)


def test_one_live_walk_per_kind_and_session(conn, cfg, test_kind):
    mk(conn, 1)
    walk.begin(conn, cfg, D, "test_list", by="aloud", session_id=7, keys=["t:1"])
    conn.commit()
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO walks (kind, session_id, day, started_at, state) VALUES ('test_list', 7, ?, ?, 'empty')",
                     (D.isoformat(), "2026-11-19T08:00:00+00:00"))
    conn.rollback()
    conn.execute("INSERT INTO walks (kind, session_id, day, started_at, state) VALUES ('test_list', 8, ?, ?, 'empty')",
                 (D.isoformat(), "2026-11-19T08:00:00+00:00"))
    conn.rollback()


def _staging_kind(name="test_stage"):
    from factotum import review_decide
    return dataclasses.replace(_kind(name), stage=lambda conn, cfg, today, P, key, option, args, *, from_chat, origin, device: (
        review_decide.stage(conn, cfg, key, option, args, today, origin=origin, device=device, from_chat=from_chat), option))


def test_a_test_walk_never_moves_on_and_never_ends_on_an_apply(conn, cfg):
    k = walk.register(_staging_kind())
    try:
        tasks_ = [mk(conn, i) for i in (1, 2)]
        conn.commit()
        row, _ = walk.begin(conn, cfg, D, k.name, by="aloud", session_id=3, keys=["t:1", "t:2"])
        conn.commit()
        out = walk.decide(conn, cfg, D, row["id"], "t:1", "done", origin="said", by="aloud", kind=k.name)
        conn.commit()
        assert out["advanced"] is False and out["keys"] == ["1"]
        r = walk.row(conn, row["id"])
        assert (r["cursor_key"], r["state"], r["cursor_rev"]) == ("t:1", "item", row["cursor_rev"]) and r["rev"] == row["rev"] + 1
        _, P = walk.read(conn, cfg, D, r)
        assert P.states["t:1"] == "decided"
        res = tray.apply(conn, cfg, D, source="review", finish=True, cause={"applied_by": "page"})
        assert res["batch_id"] and get_task(conn, 1)["status"] == "done"
        assert walk.items(conn, row["id"])[0]["done_batch_id"] is None                # tray.apply tells Review only
        walk.after_apply(conn, {"t:1"}, res["batch_id"], cfg=cfg, today=D)            # kinds None: every live walk
        conn.commit()
        its = {i["key"]: i["done_batch_id"] for i in walk.items(conn, row["id"])}
        assert its == {"t:1": res["batch_id"], "t:2": None} and walk.row(conn, row["id"])["ended_at"] is None
        walk.decide(conn, cfg, D, row["id"], "t:2", "done", origin="said", by="aloud", kind=k.name)
        conn.commit()
        res = tray.apply(conn, cfg, D, source="review", finish=True, cause={"applied_by": "page"})
        walk.after_apply(conn, {"t:2"}, res["batch_id"], cfg=cfg, today=D, kinds=(k.name,))
        conn.commit()
        assert walk.row(conn, row["id"])["ended_at"] is None and tasks_ == [1, 2]     # nothing undecided, still live
    finally:
        walk.unregister("test_stage")


def test_a_decision_in_a_walk_whose_kind_takes_none_is_refused(conn, cfg, test_kind):
    mk(conn, 1)
    row, _ = walk.begin(conn, cfg, D, "test_list", by="aloud", session_id=3, keys=["t:1"])
    conn.commit()
    with pytest.raises(walk.Refused):
        walk.decide(conn, cfg, D, row["id"], "t:1", "done", origin="said", by="aloud")
    conn.rollback()
    assert tray.read(conn)["entries"] == []


def test_after_apply_tells_only_the_kinds_named(conn, cfg, test_kind):
    pcfg, v = review_world(conn, cfg)
    row, _ = walk.begin(conn, pcfg, D, "test_list", by="aloud", session_id=3, keys=["t:1", "t:2"])
    conn.commit()
    review_pass.decide(conn, pcfg, D, v["id"], "t:1", "keep", origin="page", by=BY)
    review_pass.decide(conn, pcfg, D, v["id"], "t:2", "keep", origin="page", by=BY)
    conn.commit()
    trev = walk.row(conn, row["id"])["rev"]
    res = tray.apply(conn, pcfg, D, source="review", finish=True, cause={"applied_by": "page"})
    assert res["batch_id"]
    rev_items = {i["key"]: i["done_batch_id"] for i in walk.items(conn, v["id"])}
    assert rev_items["t:1"] == rev_items["t:2"] == res["batch_id"]
    assert {i["key"]: i["done_batch_id"] for i in walk.items(conn, row["id"])} == {"t:1": None, "t:2": None}
    assert walk.row(conn, row["id"])["rev"] == trev
    review_pass.after_apply(conn, ["t:1", "t:2"], res["batch_id"], cfg=pcfg, today=D)
    conn.commit()
    assert {i["key"]: i["done_batch_id"] for i in walk.items(conn, row["id"])} == {"t:1": None, "t:2": None}
    walk.after_apply(conn, ["t:1"], res["batch_id"], kinds=("test_list",))
    conn.commit()
    assert {i["key"]: i["done_batch_id"] for i in walk.items(conn, row["id"])} == {"t:1": res["batch_id"], "t:2": None}
    assert walk.row(conn, row["id"])["rev"] == trev + 1


def test_every_sentence_a_walk_raises_is_its_kinds(conn, cfg, test_kind):
    for i in (1, 2):
        mk(conn, i)
    row, _ = walk.begin(conn, cfg, D, "test_list", by="aloud", session_id=3, keys=["t:1", "t:2"])
    conn.commit()
    wid = row["id"]
    with pytest.raises(walk.NoWalk, match="^no test walk 99$"):
        walk.move(conn, cfg, D, 99, "next", from_key="t:1", by="aloud", kind="test_list")
    conn.rollback()
    with pytest.raises(walk.Refused, match="^not in this test walk$"):
        walk.move(conn, cfg, D, wid, "goto", key="t:404", by="aloud", kind="test_list")
    conn.rollback()
    with pytest.raises(ValueError) as e:                              # a kind without groups: a caller's bug, no person's words
        walk.regroup(conn, cfg, D, wid, "g:x", "take_out", by="aloud", kind="test_list")
    assert type(e.value) is ValueError and "no groups" in str(e.value)
    conn.rollback()
    with pytest.raises(walk.Refused, match="^unknown driver 'connector'$"):
        walk.seen(conn, wid, "connector", kind="test_list")
    assert not conn.in_transaction
    with pytest.raises(ValueError, match="^unknown end 'applied'$"):
        walk.end(conn, wid, "applied", kind="test_list")
    assert not conn.in_transaction
    assert walk.move(conn, cfg, D + timedelta(days=3), wid, "next", from_key="t:1", by="aloud", kind="test_list")["moved"] is True
    conn.commit()                                                     # not day-bound: another day's write is a write
    walk.end(conn, wid, "finished")
    conn.commit()
    with pytest.raises(walk.Ended, match="^test walk ended$"):
        walk.move(conn, cfg, D, wid, "next", from_key="t:2", by="aloud", kind="test_list")
    conn.rollback()
    with pytest.raises(walk.NoWalk, match=f"^no review {wid}$"):                         # Review's facade on another kind's walk
        review_pass.move(conn, cfg, D, wid, "next", from_key="t:2", by=BY)
    conn.rollback()
    review_pass.end(conn, wid, "finished")                                               # another kind's walk: nothing
    assert walk.row(conn, wid)["end_why"] == "finished"
    conn.rollback()


def test_hooks_look_their_callees_up_at_call_time(conn, cfg, monkeypatch):
    pcfg = R.parity_cfg(cfg)
    R.parity_world(conn, pcfg)
    calls = []
    for mod, name in ((suggestions, "session"), (review_queue, "items")):
        real = getattr(mod, name)
        monkeypatch.setattr(mod, name, lambda *a, _r=real, _n=name, **k: calls.append(_n) or _r(*a, **k))
    review_pass.begin_or_resume(conn, pcfg, D, by=BY)                 # a begin
    assert calls[:2] == ["session", "items"], calls
    conn.commit()
    calls.clear()
    review_pass.begin_or_resume(conn, pcfg, D, by=BY)                 # a resume
    assert calls[:2] == ["session", "items"], calls
    conn.rollback()


# --- what the owner meets: two devices, a turn overtaken, an Apply that ends the walk while aloud asks ---------------

def test_two_devices_one_cursor_the_stale_next_moves_nothing(cfg, tmp_path):
    client = TestClient(api.create_app(cfg, db_path=str(tmp_path / "two.db")))
    c = client.app.state.conn
    for i in (1, 2, 3):
        mk(c, i)
    c.commit()
    p = client.post("/api/review/pass", json={"device": "Desk"}).json()["pass"]
    phone = client.post("/api/review/pass", json={"device": "Phone"}).json()["pass"]
    assert p["id"] == phone["id"] and p["cursor_key"] == phone["cursor_key"] == "t:1"
    desk = client.post(f"/api/review/pass/{p['id']}/move", json={"to": "next", "from": "t:1", "device": "Desk"})
    assert desk.status_code == 200 and desk.json()["moved"] is True and desk.json()["pass"]["cursor_key"] == "t:2"
    rev = c.execute("SELECT rev FROM walks WHERE id = ?", (p["id"],)).fetchone()[0]
    ph = client.post(f"/api/review/pass/{p['id']}/move", json={"to": "next", "from": "t:1", "device": "Phone"})
    assert ph.status_code == 200
    got = ph.json()
    assert got["moved"] is False and got["why"] == "moved" and got["by"] == "page · Desk"
    assert c.execute("SELECT rev, moved_by FROM walks WHERE id = ?", (p["id"],)).fetchone()[:] == (rev, "page · Desk")
    assert got["pass"] == desk.json()["pass"] and not c.in_transaction
    assert c.execute("SELECT passes FROM walk_items WHERE walk_id = ? AND key = 't:1'", (p["id"],)).fetchone()[0] == 1


def test_a_turn_whose_write_follows_a_move_mid_turn_is_dropped(tmp_path, cfg, monkeypatch):
    from test_aloud_turns import Aloud, world
    from factotum import review_mcp as RM
    monkeypatch.setattr(review_queue, "today", lambda cfg: D)
    monkeypatch.setattr(RM, "_local_now", lambda cfg: datetime(2026, 11, 19, 8, 30))
    p = tmp_path / "aloud.db"
    c = connect(p)
    init_db(c)
    world(c)
    for i, n in ((7, "Send the pilot date ranges"), (8, "Revise the billboard colours"), (9, "Deliver the slides")):
        new(c, i, rec="of_aaa", name=n)
    c.close()
    a = Aloud(p, cfg)
    seq, presses, front = a.open()
    assert front == "t:1"
    mover = a.conn()
    mover.execute("BEGIN IMMEDIATE")                                  # a press's move holds the write lock
    walk.move(mover, cfg, D, review_pass.live(mover)["id"], "next", from_key="t:1", by=BY, kind="review")
    got = {}
    th = threading.Thread(target=lambda: got.update(a.take(seq, presses, front, text="keep")))
    th.start()
    th.join(0.5)
    assert th.is_alive()                                              # the turn waits for the lock
    mover.commit()
    mover.close()
    th.join(10)
    assert not th.is_alive()
    assert got["how"] == "dropped" and got["what"] in ("moved", "pressed") and got["question"] is None
    assert a.entries() == [] and a.turn_row(seq)["how"] == "dropped"
    c = a.conn()                                                      # the group in front collapses to one task outside the walk
    g = next(r["key"] for r in review_pass.view(c, cfg, D)["list"] if r["key"].startswith("g:"))
    review_pass.move(c, cfg, D, review_pass.live(c)["id"], "goto", key=g, by=BY)
    c.commit()
    c.executemany("UPDATE tasks SET status = 'done' WHERE id = ?", [(8,), (9,)])
    c.commit()
    assert walk.live(c, "review")["cursor_key"] == g and T.front_seen(c, cfg, D) == "t:7"
    c.close()
    out = a.turn(text="keep", front="t:7")
    assert out["how"] == "matched" and out["what"] == "keep"
    assert [(k, m.get("decides")) for k, e, m in a.entries()] == [("7", "t:7")]


def test_an_apply_that_ends_the_walk_while_aloud_asks(tmp_path, cfg, monkeypatch):
    from test_aloud_turns import world
    from factotum import review_mcp as RM
    from factotum.aloud import session as S
    monkeypatch.setattr(review_queue, "today", lambda cfg: D)
    monkeypatch.setattr(RM, "_local_now", lambda cfg: datetime(2026, 11, 19, 8, 30))
    db = tmp_path / "ends.db"
    client = TestClient(api.create_app(cfg, db_path=str(db)))
    c = client.app.state.conn
    world(c, hard=True)                                               # a task with a firm date tomorrow, first: a close is risky
    c.commit()
    p = client.post("/api/review/pass", json={"device": "Desk"}).json()["pass"]
    assert p["cursor_key"] == "t:6"
    for k in [r["key"] for r in p["list"]]:
        if k != "t:6":
            client.post("/api/review/decide", json={"key": k, "option": "keep", "device": "Desk"})
    sid = S.start(c, "Desk")[0]["id"]
    c.commit()
    v = review_pass.view(c, cfg, D)
    assert v["counts"]["undecided"] == 1 and v["cursor_key"] == "t:6"

    def take(text, seq, showing=None):
        cc = connect(db)
        S.open_turn(cc, sid, seq, T.front_seen(cc, cfg, D), "typed")
        cc.commit()
        cc.close()
        return T.take(str(db), cfg, D, session_id=sid, seq=seq, front="t:6", presses=presses(), by="typed", text=text, showing=showing)

    presses = lambda: c.execute("SELECT presses FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()[0]     # noqa: E731
    asked = take("done", 1)
    q = S.question(c, sid)
    assert asked["how"] == "matched" and q is not None and q["args"] == {"ref": "t:6", "decision": "done"}
    assert tray.read(c)["entries"] and "6" not in [k for k, _, _ in tray.read(c)["entries"]]
    tray.write(c, [{"put": "6", "entry": {"task_id": 6, "op": "keep", "fields": {}, "label": "kept"}, "decides": "t:6"}], "page", "Desk")
    c.commit()                                                        # the last item decided on the screen (no press)
    before = presses()
    r = client.post("/api/tray/apply", json={"seen_rev": tray.rev(c)})
    assert r.status_code == 200 and r.json()["batch_id"]
    assert tuple(c.execute("SELECT ended_at IS NOT NULL, end_why FROM walks WHERE id = ?", (p["id"],)).fetchone()) == (1, "applied")
    row = c.execute("SELECT question_json, presses FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()
    assert row[0] is None and row[1] == before + 1
    lapsed = take("yes", 2, showing=q["seq"])                        # the bar still showing the old question: it lapsed
    assert lapsed["reply"] == ["That question has lapsed."] and tray.read(c)["entries"] == []
    yes = take("yes", 3)                                              # the page dropped its question with the counted press
    assert yes["reply"] == [T.SAID["nothing_asked"]] and tray.read(c)["entries"] == []
    more = take("more", 4)                                            # a command that reads the walk: the session's no_review
    assert more["reply"] == [T.SAID["no_review"]] and take("undo", 5)["reply"] == [T.SAID["no_undo"]]
    assert tray.read(c)["entries"] == []
    assert walk.live(c, "review") is None


def test_shared_means_one_walk_for_every_device_and_a_session_kind_needs_its_session(conn, cfg, test_kind):
    """A shared kind (Review) is begun with no session: one with a session_id (0 included) or keys is refused. A kind that is
    not shared is refused without a session_id, and session 0 is refused outright (`live` reads IFNULL(session_id, 0), so a
    walk of session 0 would be the shared one). Nothing is written by a refusal."""
    mk(conn, 1)
    conn.commit()
    for bad in (dict(session_id=0), dict(session_id=3), dict(keys=["t:1"])):
        with pytest.raises(ValueError):
            walk.begin(conn, cfg, D, "review", by="aloud", **bad)
    for bad in (dict(keys=["t:1"]), dict(session_id=0, keys=["t:1"]), dict(session_id=-2, keys=["t:1"]), dict(session_id=True, keys=["t:1"]),
                dict(session_id="7", keys=["t:1"])):
        with pytest.raises(ValueError):
            walk.begin(conn, cfg, D, "test_list", by="aloud", **bad)
    assert not conn.in_transaction and conn.execute("SELECT COUNT(*) FROM walks").fetchone()[0] == 0
    row, _ = walk.begin(conn, cfg, D, "test_list", by="aloud", session_id=1, keys=["t:1"])
    assert row["session_id"] == 1 and walk.live(conn, "test_list") is None
    conn.rollback()


# --- three gaps Task 3's review found in the plan's tests (each passes at 27a2bab) --------------------------------------

def test_a_group_in_front_that_empties_goes_to_the_first_undecided_after_it_not_the_last():
    k = walk.Kind(name="test_dissolve2", shared=False, day_bound=False, arrivals=False, ends=("finished",), drivers=("page",),
                  words=dict(TEST_WORDS), source=lambda *a: {"tasks": [], "cards": []}, state=lambda *a: _test_state(*a),
                  groups=walk.Groups(alike=lambda *a: {}, form=lambda cfg: False, min=2, max=8))
    src = {"tasks": [{"key": f"t:{i}", "task": {"id": i, "status": "open"}} for i in (1, 3, 4)], "cards": []}
    stored = [{"key": "t:1", "pos": 1.0, "kind": "task"}, {"key": "g:x", "pos": 2.0, "kind": "group", "members_json": "[]"},
              {"key": "t:3", "pos": 3.0, "kind": "task"}, {"key": "t:4", "pos": 4.0, "kind": "task"}]
    P = walk.plan(k, {"state": "item", "cursor_key": "g:x"}, stored, src, [], D)
    assert P.dissolved == {"g:x": None} and (P.state, P.cursor) == ("item", "t:3")


def test_a_group_in_front_whose_tasks_all_leave_it_brings_the_first_undecided_after_it(conn, cfg):
    """Through Review on a real database: the recording's group in front, two plain tasks arrived after it; its three tasks
    pinned to Top elsewhere (no longer groupable, so each leaves the group and arrives as itself right after it): the group
    is emptied, and the cursor goes to the first undecided item after where it stood (the first task that left), never back
    to the tasks before it and never to the last after it. (Its tasks closed instead leave the group in place, gone: the
    cursor stays on it.)"""
    from test_review_pass import begin, mv
    for i in (4, 5, 6):
        new(conn, i, rec=R.REC_A, name=f"Recorded task {i}")
    for i in (1, 2):
        mk(conn, i, name=f"Plain task {i}", created_at="2026-11-18T20:00:00+00:00", last_mention_at="2026-11-18")
    conn.commit()
    v = begin(conn, cfg)
    assert [r["key"] for r in v["list"]] == ["t:1", "t:2", "g:rec:of_aaa"]
    mk(conn, 7, name="Plain task 7", created_at="2026-11-18T21:00:00+00:00", last_mention_at="2026-11-18")
    mk(conn, 8, name="Plain task 8", created_at="2026-11-18T21:10:00+00:00", last_mention_at="2026-11-18")
    conn.commit()
    _, v = mv(conn, cfg, "goto", key="g:rec:of_aaa", from_key=None)
    assert v["cursor_key"] == "g:rec:of_aaa" and [r["key"] for r in v["list"]] == ["t:1", "t:2", "g:rec:of_aaa", "t:7", "t:8"]
    conn.executemany("UPDATE tasks SET top_rank = ? WHERE id = ?", [(1, 4), (2, 5), (3, 6)])
    conn.commit()
    v = review_pass.view(conn, cfg, D)
    assert v["cursor_key"] == "t:4" and [r["key"] for r in v["list"]] == ["t:1", "t:2", "t:4", "t:5", "t:6", "t:7", "t:8"]
    v = begin(conn, cfg)                                              # written by the next write, as read
    assert v["cursor_key"] == "t:4" == review_pass.live(conn)["cursor_key"]
    conn.execute("UPDATE tasks SET top_rank = NULL")
    conn.commit()
    v = begin(conn, cfg, fresh=True)
    _, v = mv(conn, cfg, "goto", key="g:rec:of_aaa", from_key=None)
    for i in (4, 5, 6):
        batches.apply(conn, [{"op": "done", "task_id": i, "fields": {}}], "ui", D)
    conn.commit()
    v = review_pass.view(conn, cfg, D)
    assert v["cursor_key"] == "g:rec:of_aaa" and v["current"]["state"] == "gone"


def test_a_kind_without_groups_never_forms_one_from_alike_arrivals():
    """A kind that takes arrivals but has no groups: three stored tasks of one recording and two more of it arriving, with
    `alike` saying all five are alike and `form` asked: nothing groups, nothing dissolves, the two arrive as themselves."""
    k = walk.Kind(name="test_nogroups", shared=False, day_bound=False, arrivals=True, ends=("finished",), drivers=("page",),
                  words=dict(TEST_WORDS), source=lambda *a: {"tasks": [], "cards": []}, state=lambda *a: _test_state(*a))
    src = {"tasks": [{"key": f"t:{i}", "task": {"id": i, "status": "open"}} for i in (4, 5, 6, 7, 8)], "cards": []}
    stored = [{"key": f"t:{i}", "pos": float(i - 3), "kind": "task"} for i in (4, 5, 6)]
    alike = {f"t:{i}": {"base": "g:rec:of_aaa", "prov": {}} for i in (4, 5, 6, 7, 8)}
    P = walk.plan(k, {"state": "item", "cursor_key": "t:4"}, stored, src, [], D, alike=alike, form=True)
    assert P.members == {} and P.member_of == {} and P.dissolved == {} and P.regrouped == {}
    assert P.order == ["t:4", "t:5", "t:6", "t:7", "t:8"] and [a[0] for a in P.arrivals] == ["t:7", "t:8"]
    assert all(P.kinds[x] == "task" for x in P.order)


def test_arrivals_with_equal_places_keep_the_sources_order():
    """The engine's tie order: arrivals whose `place` keys are equal (Review's never are: its key ends in a unique id) keep
    the order the kind's source lists them, after what the walk holds; a kind with no `place` does the same."""
    for place in (lambda e, today, cfg: (1, "same"), None):
        k = walk.Kind(name="test_ties", shared=False, day_bound=False, arrivals=True, ends=("finished",), drivers=("page",),
                      words=dict(TEST_WORDS), source=lambda *a: {"tasks": [], "cards": []}, state=lambda *a: _test_state(*a),
                      place=place)
        src = {"tasks": [{"key": f"t:{i}", "task": {"id": i, "status": "open"}} for i in (3, 1, 9, 2)], "cards": []}
        P = walk.plan(k, {"state": "empty", "cursor_key": None}, [], src, [], D)
        assert P.order == ["t:3", "t:1", "t:9", "t:2"] and P.cursor == "t:3"
        P = walk.plan(k, {"state": "item", "cursor_key": "t:9"}, [{"key": "t:9", "pos": 1.0, "kind": "task"}], src, [], D)
        assert P.order == ["t:9", "t:3", "t:1", "t:2"]


def test_every_error_a_caller_shows_says_what_the_old_pass_said(cfg, tmp_path):
    """The facade's exceptions, category and words, against the frozen pass of 00c6c5a on the old tables, through the
    parity worlds (one clock): a move on an ended pass, a decide on a key the pass does not hold, a regroup on what is not a
    group, a regroup or a move the engine does not know, a `seen` for a driver nobody names, a write on another day's pass,
    `goto` a key that is gone, a pass that does not exist; and `end` with an unknown why."""
    ops = [{"op": "begin", "fresh": False, "by": BY},
           {"op": "decide", "key": "t:999", "option": "keep", "args": {}, "note": None, "origin": "page", "by": BY},
           {"op": "decide", "key": "s:999", "option": "create", "args": {}, "note": None, "origin": "page", "by": BY},
           {"op": "regroup", "key": "t:1", "how": "take_out", "by": BY},
           {"op": "regroup", "key": "g:rec:of_aaa", "how": "explode", "by": BY},
           {"op": "regroup", "key": "g:rec:of_aaa", "how": "take_out", "task_id": 1, "by": BY},
           {"op": "move", "to": "sideways", "by": BY, "pass": "live"},
           {"op": "move", "to": "next", "by": BY, "pass": 999, "from": "t:1"},
           {"op": "seen", "driver": "nobody", "said": None, "pass": "live"},
           {"op": "seen", "driver": "connector", "said": None, "pass": 999},
           {"op": "gone", "task": 3},
           {"op": "move", "to": "goto", "by": BY, "pass": "live", "key": "t:3"},
           {"op": "move", "to": "goto", "by": BY, "pass": "live", "key": "t:404"},
           {"op": "day", "d": (D + timedelta(days=1)).isoformat()},
           {"op": "move", "to": "next", "by": BY, "pass": "live", "from": "t:2"},
           {"op": "decide", "key": "t:2", "option": "keep", "args": {}, "note": None, "origin": "page", "by": BY},
           {"op": "regroup", "key": "g:rec:of_aaa", "how": "one_by_one", "by": BY},
           {"op": "day", "d": D.isoformat()},
           {"op": "move", "to": "end", "by": BY, "pass": "live"},
           {"op": "move", "to": "next", "by": BY, "pass": 1, "from": "t:2"},
           {"op": "decide", "key": "t:2", "option": "keep", "args": {}, "note": None, "origin": "page", "by": BY}]
    errors = 0
    with R.parity_worlds(cfg, tmp_path, 0) as (old, new_, run):
        for i, op in enumerate(ops):
            _, (a, b) = run(i, op)
            assert a["result"] == b["result"], (op, a["result"], b["result"])
            errors += a["result"][0] == "error"
    assert errors >= 15
    for why in ("nope", "", None):
        with pytest.raises(ValueError) as e_old:
            R.frozen().end(None, 1, why)
        with pytest.raises(ValueError) as e_new:
            review_pass.end(None, 1, why)
        assert str(e_old.value) == str(e_new.value) == f"unknown end {why!r}"


def test_an_ended_walk_stays_as_it_ended(conn, cfg, test_kind):
    """An end is final: ending an ended walk again (through Review's facade, or by id alone) changes neither its end, its
    time nor its revision."""
    pcfg, v = review_world(conn, cfg)
    review_pass.end(conn, v["id"], "applied")
    conn.commit()
    was = tuple(conn.execute("SELECT ended_at, end_why, rev FROM walks WHERE id = ?", (v["id"],)).fetchone())
    review_pass.end(conn, v["id"], "finished")
    walk.end(conn, v["id"], "replaced")
    conn.commit()
    assert tuple(conn.execute("SELECT ended_at, end_why, rev FROM walks WHERE id = ?", (v["id"],)).fetchone()) == was
    mk(conn, 40)
    row, _ = walk.begin(conn, cfg, D, "test_list", by="aloud", session_id=2, keys=["t:40"])
    walk.end(conn, row["id"], "finished")
    conn.commit()
    was = tuple(conn.execute("SELECT ended_at, end_why, rev FROM walks WHERE id = ?", (row["id"],)).fetchone())
    walk.end(conn, row["id"], "finished")
    walk.begin(conn, cfg, D, "test_list", by="aloud", session_id=2, keys=["t:40"])          # its session's next walk
    conn.commit()
    assert tuple(conn.execute("SELECT ended_at, end_why, rev FROM walks WHERE id = ?", (row["id"],)).fetchone()) == was


# === Task 4, fix round 1 ===========================================================================================

def test_persist_reads_the_walk_inside_its_own_write_whatever_row_it_is_handed(conn, cfg):
    """The public `persist` takes the write lock and reads the walk by id inside it: a stale row handed to it (the walk at
    t:2 when the owner stands on t:9) only names the walk. An urgent task arriving is placed right after the owner's real
    cursor, no task is stamped offered that never came in front, and the save lands. (Chosen over raising Stale: the row
    read inside the lock is the walk; the caller's read is only how it says which walk.)"""
    from test_review_pass import begin, mv
    for i in range(1, 10):
        mk(conn, i, name=f"Plain task {i}", created_at="2026-11-18T20:00:00+00:00", last_mention_at="2026-11-18")
    conn.commit()
    v = begin(conn, cfg)
    _, v = mv(conn, cfg, "next")
    stale = walk.row(conn, v["id"], kind="review")                    # read at t:2
    assert stale["cursor_key"] == "t:2"
    _, v = mv(conn, cfg, "goto", key="t:9", from_key=None)
    rev = review_pass.live(conn)["rev"]
    mk(conn, 20, name="Pay the parking fine", hard=1, due=D.isoformat(), created_at="2026-11-18T21:30:00+00:00", last_mention_at="2026-11-18")
    conn.commit()
    offered = {r[0]: r[1] for r in conn.execute("SELECT id, last_offered_at FROM tasks")}
    row, src = walk.persist(conn, cfg, D, stale, by=BY)
    conn.commit()
    assert row["cursor_key"] == "t:9" and row["rev"] == rev + 1 and any(e["key"] == "t:20" for e in src["tasks"])
    order = [r["key"] for r in review_pass.view(conn, cfg, D)["list"]]
    assert order.index("t:20") == order.index("t:9") + 1               # right after the owner's cursor, not after t:2
    assert {r[0]: r[1] for r in conn.execute("SELECT id, last_offered_at FROM tasks")} == offered


def test_persist_on_an_ended_walk_or_another_days_is_refused_and_by_id_too(conn, cfg):
    from test_review_pass import begin, tasks
    tasks(conn, 2)
    v = begin(conn, cfg)
    with pytest.raises(walk.Ended, match="^this review has ended$"):
        walk.persist(conn, cfg, D + timedelta(days=1), v["id"], by=BY)
    conn.rollback()
    with pytest.raises(walk.NoWalk, match="^no walk 999$"):
        walk.persist(conn, cfg, D, 999, by=BY)
    conn.rollback()
    review_pass.end(conn, v["id"], "finished")
    conn.commit()
    with pytest.raises(walk.Ended, match="^this review has ended$"):
        walk.persist(conn, cfg, D, v["id"], by=BY)
    conn.rollback()


def test_persist_on_a_fresh_walk_does_what_a_resume_does(cfg, tmp_path, monkeypatch):
    """Two databases built alike, a pass begun on each, arrivals made (plain, urgent, a recording's group): `walk.persist` by
    id on one, Review's resume on the other. The pass, its items and the offered stamps come out the same (a resume also
    asks the day's link suggestions first, which add nothing here)."""
    out = []
    for name in ("a", "b"):
        c = connect(tmp_path / f"{name}.db")
        init_db(c)
        pcfg, v = review_world(c, cfg)
        R.arrive_plain(c)
        R.arrive_urgent(c)
        R.arrive_group(c)
        c.commit()
        if name == "a":
            walk.persist(c, pcfg, D, v["id"], by="connector")
        else:
            review_pass.begin_or_resume(c, pcfg, D, by="connector")
        c.commit()
        snap = R.norm(R.pass_tables(c))
        snap["offered"] = [tuple(r) for r in c.execute("SELECT id, last_offered_at FROM tasks ORDER BY id")]
        out.append(snap)
        c.close()
    assert out[0] == out[1] and len(out[0]["items"]) > 10


def test_a_lost_compare_and_set_in_persist_raises_stale_and_the_rollback_leaves_nothing(conn, cfg):
    """`persist` is a write like `move` and `decide`: when its compare-and-set is lost (another writer's bump right after its
    read of the walk), it raises Stale in the kind's words, and the caller's rollback takes back what it wrote before the
    save (the arrivals), as for every other write."""
    pcfg, v = review_world(conn, cfg)
    R.arrive_plain(conn)
    conn.commit()
    before = R.raw_snapshot(conn)
    proxy = R.LoseRace(conn, "walks", v["id"])
    with pytest.raises(walk.Stale, match="^the review moved meanwhile; read it again$"):
        walk.persist(proxy, pcfg, D, v["id"], by=BY)
    assert proxy.bumped and conn.in_transaction
    conn.rollback()
    assert R.raw_snapshot(conn) == before


# --- the words a kind must carry -------------------------------------------------------------------------------------

def test_the_words_the_engine_asks_for_are_the_required_ones():
    """Every key the engine reads from a kind's words (`_w(k, "…")`, `words.get("…")`, `words["…"]`) is in the required
    lists, and the engine holds no sentence of its own for any of them."""
    src = WALK_PY.read_text()
    asked = set(re.findall(r'_w\(k, "(\w+)"', src)) | set(re.findall(r'words\.get\("(\w+)"', src)) | set(re.findall(r'words\["(\w+)"\]', src))
    assert asked and asked <= set(walk.WORDS_NEEDED) | set(walk.GROUP_WORDS_NEEDED), asked
    assert set(walk.GROUP_WORDS_NEEDED) == {"not_group", "not_member"} and not hasattr(walk, "WORDS")


def test_review_carries_every_word_the_engine_can_ask_for():
    need = set(walk.WORDS_NEEDED) | set(walk.GROUP_WORDS_NEEDED)
    assert need <= set(review_pass.WORDS) and all(review_pass.WORDS[k] for k in need)
    assert review_pass.REVIEW.words is review_pass.WORDS


def test_register_refuses_a_kind_missing_a_word_it_can_be_asked_for():
    for missing in walk.WORDS_NEEDED:
        words = {k: v for k, v in TEST_WORDS.items() if k != missing}
        with pytest.raises(ValueError, match=missing):
            walk.register(_kind("test_words", words))
        assert "test_words" not in walk.KINDS
    with pytest.raises(ValueError, match="ended"):
        walk.register(_kind("test_words", dict(TEST_WORDS, ended="")))      # an empty sentence is no sentence
    plain = {k: TEST_WORDS[k] for k in walk.WORDS_NEEDED}                      # no groups: the group words are not needed
    try:
        walk.register(_kind("test_words", plain))
    finally:
        walk.unregister("test_words")
    grouped = dataclasses.replace(_kind("test_words", plain), groups=walk.Groups(alike=lambda *a: {}, form=lambda cfg: False, min=2, max=8))
    with pytest.raises(ValueError, match="not_group"):
        walk.register(grouped)
    assert "test_words" not in walk.KINDS


def test_the_test_kinds_carry_their_own_words(test_kind):
    assert set(walk.WORDS_NEEDED) <= set(test_kind.words) and test_kind.words["ended"] == "test walk ended"


# --- the ends -------------------------------------------------------------------------------------------------------

def test_ends_are_what_a_caller_may_end_with_and_the_engines_own_are_always_written(conn, cfg, test_kind):
    """`Kind.ends` lists what a caller may pass to `walk.end` for the kind; the engine's own ends (a begin's `replaced`, a
    move's `finished`, an Apply's `applied`, a day-bound walk's `another_day`) are written whatever it lists."""
    mk(conn, 1)
    row, _ = walk.begin(conn, cfg, D, "test_list", by="aloud", session_id=2, keys=["t:1"])
    with pytest.raises(ValueError, match="^unknown end 'replaced'$"):
        walk.end(conn, row["id"], "replaced", kind="test_list")
    walk.begin(conn, cfg, D, "test_list", by="aloud", session_id=2, keys=["t:1"])          # the engine ends it `replaced`
    assert walk.row(conn, row["id"])["end_why"] == "replaced" and "replaced" not in test_kind.ends
    conn.rollback()


def test_a_day_bound_session_walk_from_another_day_ends_another_day(conn, cfg):
    k = walk.register(dataclasses.replace(_kind("test_daily"), day_bound=True))
    try:
        mk(conn, 1)
        old, _ = walk.begin(conn, cfg, D - timedelta(days=1), k.name, by="aloud", session_id=2, keys=["t:1"])
        with pytest.raises(walk.Ended, match="^test walk ended$"):
            walk.move(conn, cfg, D, old["id"], "next", from_key="t:1", by="aloud", kind=k.name)
        same, _ = walk.begin(conn, cfg, D - timedelta(days=1), k.name, by="aloud", session_id=3, keys=["t:1"])
        walk.begin(conn, cfg, D - timedelta(days=1), k.name, by="aloud", session_id=3, keys=["t:1"])
        walk.begin(conn, cfg, D, k.name, by="aloud", session_id=2, keys=["t:1"])
        assert walk.row(conn, old["id"])["end_why"] == "another_day" and walk.row(conn, same["id"])["end_why"] == "replaced"
        conn.rollback()
    finally:
        walk.unregister("test_daily")


def test_end_on_a_walk_of_a_kind_nothing_registered_is_unknown_kind(conn, cfg):
    wid = add_walk(conn, "from_a_newer_build", ["t:1"])
    with pytest.raises(walk.UnknownKind, match="from_a_newer_build"):
        walk.end(conn, wid, "finished")
    conn.rollback()
    with pytest.raises(walk.UnknownKind, match="not_registered"):
        walk.end(conn, wid, "finished", kind="not_registered")
    assert not conn.in_transaction and walk.row(conn, wid)["ended_at"] is None


def test_seen_asks_the_kind_once_for_its_drivers(conn, cfg, monkeypatch, test_kind):
    mk(conn, 1)
    row, _ = walk.begin(conn, cfg, D, "test_list", by="aloud", session_id=2, keys=["t:1"])
    conn.commit()
    looked = []
    real = walk.kind_of
    monkeypatch.setattr(walk, "kind_of", lambda r: looked.append(r["id"]) or real(r))
    walk.seen(conn, row["id"], "page", kind="test_list")
    walk.seen(conn, row["id"], "page")
    assert looked == [row["id"]]                                      # with kind=: checked once, before the lock; without: once, after the read
    with pytest.raises(walk.Refused, match="^unknown driver 'aloud'$"):
        walk.seen(conn, row["id"], "aloud")
    conn.rollback()


def test_two_well_behaved_writers_never_lose_a_compare_and_set(conn, cfg, tmp_path):
    """The honest version of the stale write: with `BEGIN IMMEDIATE` first, the second writer's write waits for the first to
    commit, then reads the walk at its new rev and goes on; its compare-and-set lands. (`AND rev = ?` is the second line of
    defence, for a writer that read before taking the lock: the test above.)"""
    p = tmp_path / "honest.db"
    c1 = connect(p)
    init_db(c1)
    pcfg, v = review_world(c1, cfg)
    rev = review_pass.live(c1)["rev"]
    c1.execute("BEGIN IMMEDIATE")
    walk.move(c1, pcfg, D, v["id"], "next", from_key=v["cursor_key"], by="page · Phone", kind="review")
    got = {}

    def second():
        c2 = connect(p)
        try:
            got["out"] = review_pass.decide(c2, pcfg, D, v["id"], v["cursor_key"], "keep", origin="page", by=BY)
            c2.commit()
        except Exception as e:                                        # noqa: BLE001
            got["err"] = e
        finally:
            c2.close()
    th = threading.Thread(target=second)
    th.start()
    th.join(0.5)
    assert th.is_alive()                                              # waiting for the lock, nothing read yet
    c1.commit()
    th.join(10)
    assert "err" not in got and got["out"]["advanced"] is False       # the item it named is no longer in front: it stays
    row = review_pass.live(c1)
    assert row["rev"] == rev + 2 and row["moved_by"] == BY and row["cursor_key"] != v["cursor_key"]
    c1.close()


# --- two more behaviours of Review's that nothing pinned (each passes at 27a2bab) -----------------------------------------

def _checkpoint_world(conn, cfg):
    """Three plain tasks, then a recording's three new tasks (one group), three items per sitting: begin and Next twice reach
    the checkpoint with the cursor on the group."""
    from test_review_pass import begin, mv
    pcfg = R.parity_cfg(cfg)
    for i in (1, 2, 3):
        mk(conn, i, name=f"Plain task {i}", created_at="2026-11-18T20:00:00+00:00", last_mention_at="2026-11-18")
    for i in (4, 5, 6):
        new(conn, i, rec=R.REC_A, name=f"Recorded task {i}")
    conn.commit()
    v = begin(conn, pcfg)
    assert [r["key"] for r in v["list"]] == ["t:1", "t:2", "t:3", "g:rec:of_aaa"]
    mv(conn, pcfg, "next")
    mv(conn, pcfg, "next")
    _, v = mv(conn, pcfg, "next")
    return pcfg, v


def test_a_group_under_the_checkpoint_that_shrinks_to_one_task_keeps_the_checkpoint(conn, cfg):
    """The checkpoint is showing with the cursor on a group; two of its tasks leave it (pinned to Top elsewhere): it is its
    one task now, under the checkpoint still. No look is counted and no offered stamp written until "Keep going"."""
    from test_review_pass import begin, mv
    pcfg, v = _checkpoint_world(conn, cfg)
    assert (v["state"], v["cursor_key"], v["checkpoint"]["looked"]) == ("checkpoint", "g:rec:of_aaa", 3)
    conn.executemany("UPDATE tasks SET top_rank = ? WHERE id = ?", [(1, 5), (2, 6)])
    conn.commit()
    v = begin(conn, pcfg)                                             # a write: what the read found is persisted
    assert (v["state"], v["cursor_key"], v["checkpoint"]["looked"]) == ("checkpoint", "t:4", 3)
    assert review_pass.live(conn)["state"] == "checkpoint" and get_task(conn, 4)["last_offered_at"] is None
    _, v = mv(conn, pcfg, "continue")
    assert (v["state"], v["cursor_key"], v["checkpoint"]["looked"]) == ("item", "t:4", 1) and get_task(conn, 4)["last_offered_at"] == D.isoformat()


def test_one_by_one_on_a_group_with_an_applied_task_keeps_it_decided(conn, cfg):
    """A group one of whose tasks was decided and applied (it left Review with the group's batch): "One by one" makes its
    tasks items of their own, and the applied one stays decided (listed, counted), never gone."""
    from test_review_pass import begin, dec
    from test_review_groups import new as new_
    pcfg = R.parity_cfg(cfg)
    mk(conn, 1, name="Plain task 1", created_at="2026-11-18T20:00:00+00:00", last_mention_at="2026-11-18")
    for i in (4, 5, 6):
        new_(conn, i, rec=R.REC_A, name=f"Recorded task {i}")
    conn.commit()
    v = begin(conn, pcfg)
    dec(conn, pcfg, "t:4", "keep")
    res = tray.apply(conn, pcfg, D, source="review", finish=True, cause={"applied_by": "page"})
    assert res["batch_id"]
    v = review_pass.view(conn, pcfg, D)
    assert review_pass.live(conn)["ended_at"] is None
    g = next(r for r in v["list"] if r["key"] == "g:rec:of_aaa")
    assert {m["key"]: m["state"] for m in g["members"]} == {"t:4": "decided", "t:5": "waiting", "t:6": "waiting"}
    decided = v["counts"]["decided"]
    review_pass.regroup(conn, pcfg, D, v["id"], "g:rec:of_aaa", "one_by_one", by=BY)
    conn.commit()
    v = review_pass.view(conn, pcfg, D)
    states = {r["key"]: r["state"] for r in v["list"]}
    assert states["t:4"] == "decided" and states["t:5"] == "waiting" and states["t:6"] == "waiting"
    assert v["counts"]["decided"] == decided + 1 and next(r for r in v["list"] if r["key"] == "t:4")["applied"] is True


def test_an_undecide_sent_with_a_conversations_proposal_never_moves_the_cursor(conn, cfg):
    """From a card's conversation the option is the stored proposal's (here: Done on Task-2), whatever option the request
    names; a request that names `undecide` with it stages that Done and leaves the cursor where the owner is, as the page's
    own decision on an item not in front does."""
    from test_review_pass import begin, tasks
    from test_review_decide import _reply
    tasks(conn, 3)
    v = begin(conn, cfg)
    assert v["cursor_key"] == "t:1"
    mid = _reply(conn, "review", 2, [{"op": "done", "task_id": 2, "fields": {}, "label": "done Task-2", "evidence": [], "applied": False}])
    out = review_pass.decide(conn, cfg, D, v["id"], "t:2", "undecide", from_chat={"message_id": mid, "index": 0}, origin="page", by=BY)
    conn.commit()
    assert out["advanced"] is False and out["keys"] == ["2"]
    v = review_pass.view(conn, cfg, D)
    assert v["cursor_key"] == "t:1" and {r["key"]: r["state"] for r in v["list"]}["t:2"] == "decided"


def test_reviews_resume_under_a_lost_compare_and_set_answers_as_the_old_pass(cfg, tmp_path):
    """Review's resume keeps the old code's way with a lost compare-and-set (another writer's bump right after its first
    read of the pass table): it reads the row once inside its write, writes what it finds, drops the lost save and answers
    the View, exactly as the frozen pass of 00c6c5a does on the old tables (it does not read the row again, and does not
    raise Stale as the public `walk.persist` would)."""
    ops = [{"op": "begin", "fresh": False, "by": BY}, {"op": "arrive", "what": "plain"}, {"op": "arrive", "what": "urgent"},
           {"op": "race", "inner": {"op": "begin", "fresh": False, "by": "connector"}}, {"op": "begin", "fresh": False, "by": BY}]
    with R.parity_worlds(cfg, tmp_path, 0) as (old, new_, run):
        for i, op in enumerate(ops):
            _, (a, b) = run(i, op)
            assert R.norm(a) == R.norm(b) and a == b, (op, R._diff(a, b))
            if op["op"] == "race":
                assert a["result"][0] == "race" and a["result"][1][0] is True and a["result"][1][1][0] == "ok"


# === The whole-stage fix pass ======================================================================================

def test_persist_refuses_a_walk_of_another_kind_than_the_one_it_is_told_by_id_or_by_row(conn, cfg, test_kind):
    """`walk.persist(..., kind=...)` checks the kind of the walk it names, as `move`, `decide` and `regroup` do: a Review
    walk named with `kind="test_list"` is NoWalk in the test kind's words, whether its id or a row of it is passed, and
    nothing is written; with `kind="review"` or no kind it persists."""
    from test_review_pass import begin, tasks
    tasks(conn, 2)
    v = begin(conn, cfg)
    r = walk.row(conn, v["id"])
    rev = r["rev"]
    for named in (v["id"], r):
        with pytest.raises(walk.NoWalk, match=f"^no test walk {v['id']}$"):
            walk.persist(conn, cfg, D, named, by=BY, kind="test_list")
        conn.rollback()
        assert walk.row(conn, v["id"])["rev"] == rev
    for named, kind in ((v["id"], "review"), (r, "review"), (v["id"], None), (r, None)):
        out, _ = walk.persist(conn, cfg, D, named, by=BY, kind=kind)
        conn.commit()
        assert out["id"] == v["id"] and out["kind"] == "review"


# === The assistant, stage 2A, Task 2: the engine changes stage 2 needs (carried items 1, 3, 4, 5, 8, 9) ===============

TEST_WORDS.update(no_move="that move is not offered in this test walk", no_decisions="this test walk takes no decisions")


def _two_kept(conn, cfg):
    """Review over Task-1 and Task-2, both kept (staged): the live Review walk's row."""
    from test_review_pass import begin, tasks
    tasks(conn, 2)
    v = begin(conn, cfg)
    for key in ("t:1", "t:2"):
        review_pass.decide(conn, cfg, D, v["id"], key, "keep", origin="page", by=BY)
        conn.commit()
    return walk.row(conn, v["id"])


def _applied_untold(conn, cfg, monkeypatch) -> tuple[set, int]:
    """The tray applied as one batch with no walk told (tray._after_apply stubbed): (the item keys it decided, the batch)."""
    decided = set(tray.decided(conn))
    with monkeypatch.context() as m:
        m.setattr(tray, "_after_apply", lambda *a, **k: None)
        res = tray.apply(conn, cfg, D, source="review", finish=True, cause={"applied_by": "page"})
    assert res["batch_id"] and decided
    return decided, res["batch_id"]


def _walk_rows(conn, wid) -> tuple:
    return (tuple(conn.execute("SELECT * FROM walks WHERE id = ?", (wid,)).fetchone()),
            tuple(tuple(r) for r in conn.execute("SELECT * FROM walk_items WHERE walk_id = ? ORDER BY key", (wid,))))


def _no_savepoint(conn, name) -> bool:
    try:
        conn.execute(f"RELEASE {name}")
    except sqlite3.OperationalError as e:
        return str(e) == f"no such savepoint: {name}"
    return False


def _boom(text="Call the dentist about the crown"):
    def raise_(*a, **k):
        raise RuntimeError(text)
    return raise_


@pytest.mark.parametrize("failing_first", [False, True])
def test_after_apply_tells_every_walk_even_when_one_fails(conn, cfg, test_kind, monkeypatch, capsys, failing_first):
    """With every live walk told (kinds None), a walk whose source raises after its `done_batch_id` was written is rolled
    back to a savepoint of its own and passed over with one stderr line naming its exception's type only; Review's walk,
    before or after it, keeps its `done_batch_id` and ends `applied`. The caller's transaction and its own savepoint stand."""
    tid = add_walk(conn, "test_list", ["t:1", "t:2"], session_id=3) if failing_first else None
    rv = _two_kept(conn, cfg)
    if not failing_first:
        tid = walk.begin(conn, cfg, D, "test_list", by="aloud", session_id=3, keys=["t:1", "t:2"])[0]["id"]
        conn.commit()
    assert (tid < rv["id"]) is failing_first
    decided, b = _applied_untold(conn, cfg, monkeypatch)
    assert decided == {"t:1", "t:2"}
    before = _walk_rows(conn, tid)
    monkeypatch.setitem(globals(), "_test_source", _boom())
    capsys.readouterr()
    from factotum.db import begin_write
    begin_write(conn)                                                      # the caller's write, as tray._after_apply's
    conn.execute("SAVEPOINT caller")
    walk.after_apply(conn, decided, b, cfg=cfg, today=D)
    assert conn.in_transaction
    assert _no_savepoint(conn, f"walk_after_apply_{tid}") and _no_savepoint(conn, f"walk_after_apply_{rv['id']}")
    conn.execute("RELEASE caller")                                         # the caller's savepoint is still there
    assert conn.in_transaction
    conn.commit()
    r = walk.row(conn, rv["id"])
    assert (r["end_why"], bool(r["ended_at"])) == ("applied", True)
    assert {i["key"]: i["done_batch_id"] for i in walk.items(conn, rv["id"])} == {"t:1": b, "t:2": b}
    assert _walk_rows(conn, tid) == before and walk.row(conn, tid)["ended_at"] is None
    err = capsys.readouterr().err
    assert err == f"factotum: walk {tid} not told of batch {b}: RuntimeError\n"
    assert "dentist" not in err


def test_after_apply_passes_over_each_failing_walk_and_tells_the_rest(conn, cfg, test_kind, monkeypatch, capsys):
    """Two walks that fail (one in its source, one in its kind's `ends_after_apply`) around Review's: each rolled back to
    its own savepoint, one line each, Review told; a walk that fails AFTER writing its `done_batch_id` keeps none."""
    failing = walk.register(dataclasses.replace(_kind("test_fail_end"), source=lambda *a, _s=_test_source: _s(*a),
                                                ends_after_apply=lambda P: {}["no such key"]))
    try:
        a = add_walk(conn, "test_list", ["t:1"], session_id=3)
        rv = _two_kept(conn, cfg)
        c = walk.begin(conn, cfg, D, failing.name, by="aloud", session_id=4, keys=["t:2", "t:1"])[0]["id"]
        conn.commit()
        decided, b = _applied_untold(conn, cfg, monkeypatch)
        before = {w: _walk_rows(conn, w) for w in (a, c)}
        monkeypatch.setitem(globals(), "_test_source", _boom())
        capsys.readouterr()
        conn.execute("BEGIN IMMEDIATE")
        walk.after_apply(conn, decided, b, cfg=cfg, today=D)
        assert conn.in_transaction and all(_no_savepoint(conn, f"walk_after_apply_{w}") for w in (a, c, rv["id"]))
        conn.commit()
        assert {w: _walk_rows(conn, w) for w in (a, c)} == before                      # c wrote done_batch_id, then failed
        assert walk.row(conn, rv["id"])["end_why"] == "applied"
        assert capsys.readouterr().err == (f"factotum: walk {a} not told of batch {b}: RuntimeError\n"
                                           f"factotum: walk {c} not told of batch {b}: KeyError\n")
    finally:
        walk.unregister("test_fail_end")


def test_reviews_own_after_apply_lets_its_failure_go_to_the_caller_as_before(conn, cfg, test_kind, monkeypatch, capsys):
    """Review's own call (`review_pass.after_apply`, kinds=("review",)) tells one walk; when that walk raises, the
    exception goes to the caller exactly as before the per-walk savepoints (tray._after_apply's savepoint takes it and
    the Apply stands), with no stderr line; the walk's own writes are rolled back to its savepoint before it leaves, and
    the caller's transaction and savepoint stand. So does any call that has only one walk to tell."""
    rv = _two_kept(conn, cfg)
    decided, b = _applied_untold(conn, cfg, monkeypatch)
    before = _walk_rows(conn, rv["id"])
    monkeypatch.setattr(review_queue, "items", _boom())
    capsys.readouterr()
    for call in (lambda: review_pass.after_apply(conn, decided, b, cfg=cfg, today=D),
                 lambda: walk.after_apply(conn, decided, b, cfg=cfg, today=D, kinds=("review",)),
                 lambda: walk.after_apply(conn, decided, b, cfg=cfg, today=D)):            # Review the only live walk
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("SAVEPOINT caller")
        with pytest.raises(RuntimeError, match="dentist"):
            call()
        assert conn.in_transaction and _no_savepoint(conn, f"walk_after_apply_{rv['id']}")
        assert _walk_rows(conn, rv["id"]) == before                                   # its done_batch_id was written, then undone
        conn.execute("RELEASE caller")
        assert conn.in_transaction
        conn.rollback()
    tray._after_apply(conn, cfg, D, decided, b)                                        # the Apply's follow-up: taken, skipped
    assert conn.in_transaction
    conn.commit()
    assert _walk_rows(conn, rv["id"]) == before and capsys.readouterr().err == ""
    monkeypatch.undo()
    tray._after_apply(conn, cfg, D, decided, b)
    conn.commit()
    assert walk.row(conn, rv["id"])["end_why"] == "applied"


def test_a_move_the_kind_does_not_take_is_refused_before_any_write(conn, cfg, test_kind):
    asked = []
    k = walk.register(dataclasses.replace(_kind("test_moves"), moves=lambda r: asked.append(r["id"]) or ("goto", "end")))
    try:
        for i in (1, 2, 3):
            mk(conn, i)
        row, _ = walk.begin(conn, cfg, D, k.name, by="aloud", session_id=3, keys=["t:1", "t:2", "t:3"])
        conn.commit()
        snap = R.raw_snapshot(conn)
        for to, kw in (("next", {"from_key": "t:1"}), ("back", {"from_key": "t:1"}), ("first", {}), ("continue", {})):
            n = conn.total_changes
            with pytest.raises(walk.Refused) as e:
                walk.move(conn, cfg, D, row["id"], to, by="aloud", kind=k.name, **kw)
            assert str(e.value) == TEST_WORDS["no_move"] != TEST_WORDS["no_item"]
            assert conn.total_changes == n                                        # refused before any write, not undone after
            conn.rollback()
            assert R.raw_snapshot(conn) == snap
        assert asked == [row["id"]] * 4
        r = walk.row(conn, row["id"])
        assert (r["rev"], r["cursor_rev"], r["cursor_key"]) == (row["rev"], row["cursor_rev"], "t:1")
        assert [i["passes"] for i in walk.items(conn, row["id"])] == [0, 0, 0]
        assert walk.move(conn, cfg, D, row["id"], "goto", key="t:3", by="aloud", kind=k.name) == {"moved": True}
        conn.commit()
        assert walk.move(conn, cfg, D, row["id"], "end", by="aloud", kind=k.name)["ended"] is True
        conn.commit()
        with pytest.raises(walk.Refused, match="^unknown move 'sideways'$"):        # not a move at all: refused as before
            walk.move(conn, cfg, D, row["id"], "sideways", by="aloud", kind=k.name)
        assert not conn.in_transaction
    finally:
        walk.unregister("test_moves")


def test_the_default_moves_are_every_move_and_review_takes_them_all(conn, cfg, test_kind):
    assert test_kind.moves({}) == walk.MOVES and review_pass.REVIEW.moves({"id": 1}) == walk.MOVES
    assert review_pass.REVIEW.stage is not None and review_pass.REVIEW.undecide == "undecide"
    assert review_pass.WORDS["no_move"] == "That move is not offered here."
    assert review_pass.WORDS["no_decisions"] == "Nothing can be decided here."
    assert {"no_move", "no_decisions"} <= set(walk.WORDS_NEEDED)


def test_a_review_walk_never_says_the_two_new_refusals(conn, cfg):
    """Review takes every move and has a `stage`: no move or decision on a Review walk is refused in either sentence."""
    pcfg, v = review_world(conn, cfg)
    pid = v["id"]
    said = []
    front = lambda: review_pass.view(conn, pcfg, D)["cursor_key"]                               # noqa: E731
    for to in ("next", "back", "first", "goto", "continue", "next", "next", "next", "continue", "end"):
        try:
            review_pass.move(conn, pcfg, D, pid, to, key=front() if to == "goto" else None,
                             from_key=front() if to in ("next", "back") else None, by=BY)
            conn.commit()
        except walk.Refused as e:
            said.append(str(e))
            conn.rollback()
    review_pass.begin_or_resume(conn, pcfg, D, by=BY)
    conn.commit()
    for opt in ("keep", "undecide", "pin", "longterm", "done"):
        try:
            review_pass.decide(conn, pcfg, D, review_pass.live(conn)["id"], front(), opt, origin="page", by=BY)
            conn.commit()
        except (walk.Refused, walk.Gone, walk.Stale) as e:
            said.append(str(e))
            conn.rollback()
    assert not {review_pass.WORDS["no_move"], review_pass.WORDS["no_decisions"]} & set(said), said


def test_a_closed_walk_raises_its_cursor_revision(conn, cfg, test_kind, monkeypatch):
    """Every end the engine writes (`_close`: a caller's end with or without the kind, a move's `finished`, a begin's
    `replaced` and `another_day`, an Apply's `applied`) raises `cursor_rev` by one with `rev`, in the same UPDATE; ending
    an ended walk raises nothing."""
    rv = _two_kept(conn, cfg)                                       # Task-1 and Task-2, and Review's walk keeping both
    cr = lambda wid: _cursor_rev(conn, wid)                                                    # noqa: E731

    def ends(fn, wid, why):
        c, r = cr(wid)
        fn()
        conn.commit()
        assert cr(wid) == (c + 1, r + 1) and walk.row(conn, wid)["end_why"] == why, (why, cr(wid), (c, r))
        fn()                                                       # again on the ended walk: nothing (or Ended for a move)
        conn.commit()
        assert cr(wid) == (c + 1, r + 1)

    new_ = lambda s: walk.begin(conn, cfg, D, "test_list", by="aloud", session_id=s, keys=["t:1", "t:2"])[0]["id"]   # noqa: E731
    a = new_(3)
    conn.commit()
    ends(lambda: walk.end(conn, a, "finished", kind="test_list"), a, "finished")
    b = new_(4)
    conn.commit()
    ends(lambda: walk.end(conn, b, "finished"), b, "finished")
    c = new_(5)
    conn.commit()
    c0 = cr(c)
    walk.move(conn, cfg, D, c, "end", by="aloud", kind="test_list")
    conn.commit()
    assert cr(c) == (c0[0] + 1, c0[1] + 1)
    with pytest.raises(walk.Ended):
        walk.move(conn, cfg, D, c, "end", by="aloud", kind="test_list")
    conn.rollback()
    assert cr(c) == (c0[0] + 1, c0[1] + 1)
    d = new_(6)
    conn.commit()
    ends(lambda: new_(6), d, "replaced")
    k = walk.register(dataclasses.replace(_kind("test_daily2"), day_bound=True))
    try:
        e = walk.begin(conn, cfg, D - timedelta(days=1), k.name, by="aloud", session_id=7, keys=["t:1"])[0]["id"]
        conn.commit()
        c0 = cr(e)
        walk.begin(conn, cfg, D, k.name, by="aloud", session_id=7, keys=["t:1"])
        conn.commit()
        assert cr(e) == (c0[0] + 1, c0[1] + 1) and walk.row(conn, e)["end_why"] == "another_day"
    finally:
        walk.unregister("test_daily2")
    c0 = cr(rv["id"])
    res = tray.apply(conn, cfg, D, source="review", finish=True, cause={"applied_by": "page"})   # tells Review: it ends
    assert res["batch_id"] and walk.row(conn, rv["id"])["end_why"] == "applied"
    assert cr(rv["id"]) == (c0[0] + 1, c0[1] + 1)
    mk(conn, 3)
    v = review_pass.begin_or_resume(conn, cfg, D, by=BY)
    conn.commit()
    ends(lambda: review_pass.end(conn, v["id"], "finished"), v["id"], "finished")
    v = review_pass.begin_or_resume(conn, cfg, D, by=BY)
    conn.commit()
    ends(lambda: review_pass.begin_or_resume(conn, cfg, D, by=BY, fresh=True), v["id"], "replaced")
    v = review_pass.live(conn)
    ends(lambda: review_pass.begin_or_resume(conn, cfg, D + timedelta(days=1), by=BY), v["id"], "another_day")


def test_undecide_is_the_kinds_option(conn, cfg, test_kind):
    """The option that puts its item back in front is the kind's `undecide`: a kind with none hands `undecide` to its
    `stage` like any option and moves nothing; a kind that names another option moves on that one; Review's is
    `undecide`, unchanged."""
    staged = []

    def stage(conn, cfg, today, P, key, option, args, *, from_chat, origin, device):
        staged.append((key, option))
        return {"keys": [], "removed": [], "said": None}, option

    for i in (1, 2):
        mk(conn, i)
    for name, undecide, back in (("test_none", None, None), ("test_back", "back", "back")):
        k = walk.register(dataclasses.replace(_kind(name), stage=stage, undecide=undecide))
        try:
            row, _ = walk.begin(conn, cfg, D, k.name, by="aloud", session_id=3, keys=["t:1", "t:2"])
            conn.commit()
            assert row["cursor_key"] == "t:1"
            out = walk.decide(conn, cfg, D, row["id"], "t:2", "undecide", origin="said", by="aloud", kind=k.name)
            conn.commit()
            assert out["advanced"] is False and walk.row(conn, row["id"])["cursor_key"] == "t:1"
            assert staged[-1] == ("t:2", "undecide")
            if back:
                walk.decide(conn, cfg, D, row["id"], "t:2", back, origin="said", by="aloud", kind=k.name)
                conn.commit()
                assert walk.row(conn, row["id"])["cursor_key"] == "t:2" and staged[-1] == ("t:2", "back")
        finally:
            walk.unregister(name)
    assert test_kind.undecide is None


def test_a_kind_without_stage_says_its_own_words(conn, cfg, test_kind):
    mk(conn, 1)
    row, _ = walk.begin(conn, cfg, D, "test_list", by="aloud", session_id=3, keys=["t:1"])
    conn.commit()
    snap = R.raw_snapshot(conn)
    with pytest.raises(walk.Refused) as e:
        walk.decide(conn, cfg, D, row["id"], "t:1", "done", origin="said", by="aloud", kind="test_list")
    assert str(e.value) == TEST_WORDS["no_decisions"]
    conn.rollback()
    assert R.raw_snapshot(conn) == snap and tray.read(conn)["entries"] == []
    k = walk.register(_kind("test_other_words", dict(TEST_WORDS, no_decisions="no answers in this one")))
    try:
        r2, _ = walk.begin(conn, cfg, D, k.name, by="aloud", session_id=4, keys=["t:1"])
        with pytest.raises(walk.Refused, match="^no answers in this one$"):
            walk.decide(conn, cfg, D, r2["id"], "t:1", "done", origin="said", by="aloud")
        conn.rollback()
    finally:
        walk.unregister("test_other_words")


def test_a_kind_without_groups_or_place_never_reaches_reviews_shapes(conn, cfg, test_kind, monkeypatch):
    """A kind with neither `groups` nor `place` never reads a group's members, sorts by due, asks Review's order or
    stages anything through Review: begin, decide (refused), move and after_apply on `test_list` call none of them."""
    calls = []
    for name in ("_member_ids", "_ids", "_by_due", "_mstate", "_gstate"):
        real = getattr(walk, name)
        monkeypatch.setattr(walk, name, lambda *a, _r=real, _n=name, **k: calls.append(_n) or _r(*a, **k))
    for mod, name in ((review_queue, "order_key"), (review_queue, "items"), (review_pass, "_stage"), (review_pass, "_state")):
        real = getattr(mod, name)
        monkeypatch.setattr(mod, name, lambda *a, _r=real, _n=name, **k: calls.append(_n) or _r(*a, **k))
    for i in (1, 2, 3):
        mk(conn, i)
    row, _ = walk.begin(conn, cfg, D, "test_list", by="aloud", session_id=3, keys=["t:1", "t:2", "t:3"])
    conn.commit()
    with pytest.raises(walk.Refused):
        walk.decide(conn, cfg, D, row["id"], "t:1", "done", origin="said", by="aloud", kind="test_list")
    conn.rollback()
    for to, kw in (("next", {"from_key": "t:1"}), ("goto", {"key": "t:3"}), ("back", {"from_key": "t:3"}), ("first", {})):
        walk.move(conn, cfg, D, row["id"], to, by="aloud", kind="test_list", **kw)
        conn.commit()
    walk.after_apply(conn, {"t:1", "t:2"}, 7, cfg=cfg, today=D)
    walk.persist(conn, cfg, D, row["id"], by="aloud")
    walk.read(conn, cfg, D, walk.row(conn, row["id"]))
    conn.commit()
    assert calls == [], calls
    assert {i["key"]: i["done_batch_id"] for i in walk.items(conn, row["id"])} == {"t:1": 7, "t:2": 7, "t:3": None}


def test_every_write_reads_its_row_first_after_the_lock(conn, cfg, test_kind):
    """For move, decide, regroup, persist and end (with and without the kind; a move a kind does not take too) the first
    statement after BEGIN IMMEDIATE that names `walks` reads the walk's row by id, the row a lost compare-and-set
    (`LoseRace`) is forced on."""
    pcfg, v = review_world(conn, cfg)
    pid = v["id"]
    front = lambda: review_pass.view(conn, pcfg, D)["cursor_key"]                               # noqa: E731
    mk(conn, 12)
    k = walk.register(dataclasses.replace(_kind("test_moves2"), moves=lambda r: ("goto",)))
    try:
        sid = walk.begin(conn, pcfg, D, k.name, by="aloud", session_id=3, keys=["t:12"])[0]["id"]
        lid = walk.begin(conn, pcfg, D, "test_list", by="aloud", session_id=4, keys=["t:12"])[0]["id"]
        conn.commit()
        writes = [
            ("move next", pid, lambda: review_pass.move(conn, pcfg, D, pid, "next", from_key=front(), by=BY)),
            ("move goto", pid, lambda: review_pass.move(conn, pcfg, D, pid, "goto", key="g:rec:of_aaa", by=BY)),
            ("decide", pid, lambda: review_pass.decide(conn, pcfg, D, pid, front(), "keep", origin="page", by=BY)),
            ("regroup", pid, lambda: review_pass.regroup(conn, pcfg, D, pid, "g:rec:of_aaa", "take_out", task_id=5, by=BY)),
            ("persist", pid, lambda: walk.persist(conn, pcfg, D, pid, by=BY)),
            ("persist a row", pid, lambda: walk.persist(conn, pcfg, D, walk.row(conn, pid), by=BY, kind="review")),
            ("refused move", sid, lambda: walk.move(conn, pcfg, D, sid, "next", from_key="t:12", by="aloud", kind=k.name)),
            ("refused decision", lid, lambda: walk.decide(conn, pcfg, D, lid, "t:12", "done", origin="said", by="aloud")),
            ("end with the kind", lid, lambda: walk.end(conn, lid, "finished", kind="test_list")),
            ("end without", sid, lambda: walk.end(conn, sid, "finished")),
            ("move end", pid, lambda: review_pass.move(conn, pcfg, D, pid, "end", by=BY)),
        ]
        for what, wid, fn in writes:
            seen = []
            conn.commit()
            assert not conn.in_transaction
            conn.set_trace_callback(seen.append)
            try:
                fn()
            except walk.Refused:
                pass
            finally:
                conn.set_trace_callback(None)
            conn.commit()
            i = seen.index("BEGIN IMMEDIATE")
            first = next(s for s in seen[i + 1:] if re.search(r"\bwalks\b", s))
            assert re.fullmatch(rf"SELECT [*a-z, ]+ FROM walks WHERE id = {wid}( AND kind = '[a-z_0-9]+')?", first), (what, first)
    finally:
        walk.unregister("test_moves2")


def test_a_walk_whose_failure_ended_the_transaction_stops_the_follow_up(conn, cfg, test_kind, monkeypatch, capsys):
    """When SQLite itself ended the transaction inside a walk (nothing is left to roll back to, and the walks told before
    lost their writes with it), after_apply does not go on to the next walk: the walk's own exception goes to the caller."""
    a = add_walk(conn, "test_list", ["t:1"], session_id=3)
    rv = _two_kept(conn, cfg)
    decided, b = _applied_untold(conn, cfg, monkeypatch)

    def gone(conn_, *a_):
        conn_.rollback()
        raise RuntimeError("Call the dentist about the crown")
    monkeypatch.setitem(globals(), "_test_source", gone)
    capsys.readouterr()
    conn.execute("BEGIN IMMEDIATE")
    with pytest.raises(RuntimeError, match="dentist"):
        walk.after_apply(conn, decided, b, cfg=cfg, today=D)
    assert not conn.in_transaction and capsys.readouterr().err == ""
    assert walk.row(conn, rv["id"])["ended_at"] is None and walk.row(conn, a)["ended_at"] is None


# --- Task 2, fix round 1: a call naming several kinds always isolates; a walk of a kind nothing registered; three pins ---

@pytest.mark.parametrize("inside_reviews", [False, True])
def test_a_call_naming_several_kinds_passes_its_one_failing_walk_over(conn, cfg, test_kind, monkeypatch, capsys, inside_reviews):
    """A call that names several kinds (Task 5's `session_walks.KINDS`) isolates every walk, also when only one is live:
    the failing walk's writes are rolled back to its own savepoint, one stderr line naming its exception's type, nothing
    raised; the caller's transaction and savepoint stand. Inside Review's own savepoint (as tray._after_apply's), Review
    keeps its `done_batch_id` and its `applied` end."""
    other = walk.register(_kind("test_one"))
    try:
        rv = _two_kept(conn, cfg)
        tid = walk.begin(conn, cfg, D, "test_list", by="aloud", session_id=3, keys=["t:1", "t:2"])[0]["id"]
        conn.commit()
        decided, b = _applied_untold(conn, cfg, monkeypatch)
        before = _walk_rows(conn, tid)
        monkeypatch.setitem(globals(), "_test_source", _boom())
        capsys.readouterr()
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("SAVEPOINT after_apply")
        if inside_reviews:
            review_pass.after_apply(conn, decided, b, cfg=cfg, today=D)
        walk.after_apply(conn, decided, b, cfg=cfg, today=D, kinds=("test_list", other.name))
        assert conn.in_transaction and _no_savepoint(conn, f"walk_after_apply_{tid}")
        conn.execute("RELEASE after_apply")
        assert conn.in_transaction
        conn.commit()
        assert _walk_rows(conn, tid) == before                                     # its done_batch_id was written, then undone
        err = capsys.readouterr().err
        assert err == f"factotum: walk {tid} not told of batch {b}: RuntimeError\n" and "dentist" not in err
        r = walk.row(conn, rv["id"])
        if inside_reviews:
            assert r["end_why"] == "applied" and {i["done_batch_id"] for i in walk.items(conn, rv["id"])} == {b}
        else:
            assert r["ended_at"] is None and {i["done_batch_id"] for i in walk.items(conn, rv["id"])} == {None}
    finally:
        walk.unregister("test_one")


def test_after_apply_passes_over_a_walk_of_a_kind_nothing_registered_and_tells_the_rest(conn, cfg, test_kind, monkeypatch, capsys):
    """A live walk whose kind nothing here registered (a process that never imported `factotum.kinds`, a newer build's
    row) is passed over with the same stderr line, `UnknownKind`, and the other walks are told: also when the one walk
    left to tell is Review's (counted among the registered ones only)."""
    newer = add_walk(conn, "from_a_newer_build", ["t:1"], session_id=9)
    rv = _two_kept(conn, cfg)
    tid = walk.begin(conn, cfg, D, "test_list", by="aloud", session_id=3, keys=["t:1"])[0]["id"]
    conn.commit()
    decided, b = _applied_untold(conn, cfg, monkeypatch)
    before = _walk_rows(conn, newer)
    capsys.readouterr()
    walk.after_apply(conn, decided, b, cfg=cfg, today=D)
    conn.commit()
    assert _walk_rows(conn, newer) == before
    assert walk.row(conn, rv["id"])["end_why"] == "applied"
    assert {i["key"]: i["done_batch_id"] for i in walk.items(conn, tid)} == {"t:1": b}
    assert capsys.readouterr().err == f"factotum: walk {newer} not told of batch {b}: UnknownKind\n"


def test_end_with_a_kind_leaves_a_live_walk_of_another_kind_alone(conn, cfg, test_kind):
    """`walk.end(…, kind=…)` on the id of a LIVE walk of another kind writes nothing and that walk stays live."""
    rv = _two_kept(conn, cfg)
    tid = walk.begin(conn, cfg, D, "test_list", by="aloud", session_id=3, keys=["t:1"])[0]["id"]
    conn.commit()
    snap = R.raw_snapshot(conn)
    before = {w: _walk_rows(conn, w) for w in (rv["id"], tid)}
    walk.end(conn, rv["id"], "finished", kind="test_list")
    walk.end(conn, tid, "finished", kind="review")
    conn.commit()
    assert {w: _walk_rows(conn, w) for w in (rv["id"], tid)} == before and R.raw_snapshot(conn) == snap
    assert walk.row(conn, rv["id"])["ended_at"] is None and walk.row(conn, tid)["ended_at"] is None


def test_a_kind_whose_moves_leave_out_end_refuses_it_in_its_own_words(conn, cfg, test_kind):
    k = walk.register(dataclasses.replace(_kind("test_no_end"), moves=lambda r: ("goto",)))
    try:
        mk(conn, 1)
        row, _ = walk.begin(conn, cfg, D, k.name, by="aloud", session_id=3, keys=["t:1"])
        conn.commit()
        snap = R.raw_snapshot(conn)
        n = conn.total_changes
        with pytest.raises(walk.Refused) as e:
            walk.move(conn, cfg, D, row["id"], "end", by="aloud", kind=k.name)
        assert str(e.value) == TEST_WORDS["no_move"] and conn.total_changes == n
        conn.rollback()
        assert R.raw_snapshot(conn) == snap and walk.row(conn, row["id"])["ended_at"] is None
    finally:
        walk.unregister("test_no_end")


def test_a_walk_of_a_kind_nothing_registered_is_not_counted_as_a_walk_to_tell(conn, cfg, monkeypatch, capsys):
    """Review the only registered walk live beside one of a kind nothing registered: Review's failure still goes to the
    caller (one walk to tell), the other walk's line is written."""
    newer = add_walk(conn, "from_a_newer_build", ["t:1"], session_id=9)
    rv = _two_kept(conn, cfg)
    decided, b = _applied_untold(conn, cfg, monkeypatch)
    before = _walk_rows(conn, rv["id"])
    monkeypatch.setattr(review_queue, "items", _boom())
    capsys.readouterr()
    conn.execute("BEGIN IMMEDIATE")
    with pytest.raises(RuntimeError, match="dentist"):
        walk.after_apply(conn, decided, b, cfg=cfg, today=D)
    assert conn.in_transaction and _walk_rows(conn, rv["id"]) == before
    conn.rollback()
    assert capsys.readouterr().err == f"factotum: walk {newer} not told of batch {b}: UnknownKind\n"
