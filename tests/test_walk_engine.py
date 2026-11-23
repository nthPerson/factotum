"""The walk engine (the assistant, stage 1, Task 3): `factotum/walk.py` holds the kind, the plan of states and the reads;
Review's pass is its first kind (`review_pass.REVIEW`) behind the same facade. A test-only kind, `test_list` (not shared,
not day-bound, no arrivals, no groups, no checkpoint), proves that a later stage's kinds fit before they exist."""
import ast
import json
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

