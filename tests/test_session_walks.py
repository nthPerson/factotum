"""The assistant, stage 2A, Task 3: a voice session's two walks, `list` (the tasks of an answer, in the order said) and
`one` (a task in focus), on the walk engine (`factotum/session_walks.py`); every kind registered through
`factotum/kinds.py`; the session readers (`walk.end_session`, `of_session`, `front`, `front_seen`, `snapshot`,
`mark_read`); `review_decide`'s `reviews=False` (only Review reviews); and a Pin beside a text Top rank."""
import ast
import dataclasses
import importlib
import json
import os
import re
import sqlite3
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from stage4_helpers import mk
from test_review_decide import _cases, _world

import review_parity as RP
from factotum import batches, kinds, review_decide as RD, review_mcp, review_pass, session_walks as S, spoken, tray, walk
from factotum.db import connect, get_task, now_iso

TODAY = date(2026, 11, 19)                     # a Thursday
ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "factotum"
BY = "aloud"
START = "2026-11-19T08:00:00+00:00"            # a walk's started_at, set back so a batch "since" is a later second


def begin(conn, cfg, kind, keys, sid=7, view=None):
    r, _ = walk.begin(conn, cfg, TODAY, kind, by=BY, session_id=sid, keys=keys, view=view)
    conn.execute("UPDATE walks SET started_at = ? WHERE id = ?", (START, r["id"]))
    conn.commit()
    return r["id"]


def tasks(conn, n=3):
    for i in range(1, n + 1):
        mk(conn, i, name=f"Task number {i}")


def states(conn, cfg, wid):
    _, P = walk.read(conn, cfg, TODAY, walk.row(conn, wid))
    return [P.states[k] for k in P.order]


def put(conn, key, entry, decides, origin="page"):
    tray.write(conn, [{"put": key, "entry": entry, "decides": decides}], origin)
    conn.commit()


def apply_all(conn, cfg):
    """The tray applied, then the session walks told (what Task 5 wires into tray._after_apply)."""
    decided = {m["decides"] for _, _, m in tray.read(conn)["entries"] if m["decides"]}
    res = tray.apply(conn, cfg, TODAY, cause={"applied_by": "page"})
    walk.after_apply(conn, decided, res["batch_id"], kinds=S.KINDS)
    conn.commit()
    return res


def decide(conn, cfg, wid, key, option, **kw):
    out = walk.decide(conn, cfg, TODAY, wid, key, option, origin="said", by=BY, **kw)
    conn.commit()
    return out


def rows_of(conn):
    return {k: (e, m["decides"]) for k, e, m in tray.read(conn)["entries"]}


# --- registration (carried item 6) ------------------------------------------------------------------------------

ENTRY_MODULES = ("factotum.kinds", "factotum.api", "factotum.mcp_server", "factotum.aloud.session", "factotum.aloud.turns",
                 "factotum.aloud.assistant", "factotum.__main__")
PROBE = ("import importlib, json, sys; importlib.import_module(sys.argv[1]); w = sys.modules['factotum.walk']; "
         "k = sys.modules.get('factotum.kinds'); print(json.dumps([sorted(w.KINDS), k.loaded() if k else None]))")


def _fresh(*argv):
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    out = subprocess.run([sys.executable, "-c", *argv], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-2000:]
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_kinds_registers_all_three_in_a_fresh_interpreter():
    got = _fresh("import factotum.kinds, factotum.walk as w, json; print(json.dumps(sorted(w.KINDS)))")
    assert got == ["list", "one", "review"]
    for m in ENTRY_MODULES:                           # each entry imported ALONE: kinds was loaded by it, not by the probe
        assert _fresh(PROBE, m) == [["list", "one", "review"], ["review", "list", "one"]], m
    assert _fresh(PROBE, "factotum.walk") == [[], None]          # the engine alone registers nothing (the reason for kinds)


def test_importing_kinds_again_or_after_review_pass_or_the_frozen_pass_is_safe():
    got = _fresh("import json, factotum.review_pass, factotum.walk as w; import importlib, factotum.kinds as k; importlib.reload(k); "
                 "importlib.reload(k); print(json.dumps([k.loaded(), w.KINDS['review'] is factotum.review_pass.REVIEW]))")
    assert got == [["review", "list", "one"], True]
    before = dict(walk.KINDS)
    RP.frozen()                                       # the parity harness's frozen pass predates the engine: it registers nothing
    importlib.reload(kinds)
    assert walk.KINDS == before and kinds.loaded() == ("review", "list", "one")
    with pytest.raises(ValueError, match="registered already"):          # a second copy of a kind under its name is refused
        walk.register(dataclasses.replace(S.LIST))
    assert walk.KINDS["list"] is S.LIST


def test_loaded_names_only_this_modules_own_kinds(monkeypatch):
    monkeypatch.setitem(walk.KINDS, "list", dataclasses.replace(S.LIST))      # another object under the name: not ours
    assert kinds.loaded() == ("review", "one")
    monkeypatch.delitem(walk.KINDS, "one")
    assert kinds.loaded() == ("review",)


def _top_imports(path: Path) -> set[str]:
    """The factotum modules a module imports when it is imported (its top-level statements, inside if / try too, never
    inside a function), as dotted names, with every parent package of each."""
    parts = list(path.relative_to(ROOT).with_suffix("").parts)
    pkg = parts[:-1]                                  # a module's package; for an __init__.py, the package itself
    out: set[str] = set()

    def visit(body):
        for n in body:
            if isinstance(n, ast.Import):
                out.update(a.name for a in n.names if a.name.startswith("factotum"))
            elif isinstance(n, ast.ImportFrom):
                base = n.module or ""
                if n.level:
                    base = ".".join(pkg[:len(pkg) - (n.level - 1)] + ([n.module] if n.module else []))
                if not base.startswith("factotum"):
                    continue
                out.add(base)
                for a in n.names:
                    if (PKG.parent / Path(*f"{base}.{a.name}".split("."))).with_suffix(".py").exists() or \
                            (PKG.parent / Path(*f"{base}.{a.name}".split(".")) / "__init__.py").exists():
                        out.add(f"{base}.{a.name}")
            elif isinstance(n, (ast.If, ast.Try)):
                visit(n.body)
                visit(getattr(n, "orelse", []))
                for h in getattr(n, "handlers", []):
                    visit(h.body)
                visit(getattr(n, "finalbody", []))
    visit(ast.parse(path.read_text()).body)
    full = set()
    for m in out:
        parts = m.split(".")
        full.update(".".join(parts[:i]) for i in range(1, len(parts) + 1))
    return full


def _needs_the_registry() -> set[str]:
    """The public functions of walk.py that look a kind up (they read KINDS or call kind_of, or call one that does):
    each can raise UnknownKind for a row of a kind nothing registered."""
    tree = ast.parse((PKG / "walk.py").read_text())
    fns = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    calls = {name: {c.func.id for c in ast.walk(f) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)} for name, f in fns.items()}
    direct = {name for name, f in fns.items() if any(isinstance(x, ast.Name) and x.id == "KINDS" for x in ast.walk(f))}
    need = set(direct) | {"kind_of"}
    while True:
        more = {name for name, cs in calls.items() if cs & need} - need
        if not more:
            break
        need |= more
    return {n for n in need if not n.startswith("_")}


def test_every_module_that_reads_a_walk_by_its_kind_imports_kinds():
    """How it decides: a module counts when its source calls one of walk.py's public functions that look a kind up
    (`_needs_the_registry`, read from walk.py's own code: read, begin, move, decide, front_seen, snapshot, …), or reads
    the `walks` table itself in SQL. Such a module must import `factotum.kinds` when it is imported, directly or through
    the top-level imports of a module it imports (the graph of top-level imports, followed to the end). Exempt, each for
    a reason: walk.py (the engine: it cannot import its kinds), review_pass.py and session_walks.py (they define and
    register the kinds they read, and kinds.py imports them), kinds.py itself, and db.py (the migration's copy needs no
    kind, and every module imports db). The three raw reads that need no kind (`members`, `arrived`, `started_at`) do not
    count, so review_mcp needs nothing."""
    need = _needs_the_registry()
    assert {"read", "begin", "move", "decide", "front_seen", "snapshot", "end_session", "persist", "after_apply"} <= need
    assert not {"members", "arrived", "started_at", "front", "of_session", "mark_read", "items", "live"} & need
    exempt = {"factotum.walk", "factotum.review_pass", "factotum.session_walks", "factotum.kinds", "factotum.db"}
    graph, src = {}, {}
    for p in PKG.rglob("*.py"):
        m = ".".join(p.relative_to(ROOT).with_suffix("").parts)
        m = m[: -len(".__init__")] if m.endswith(".__init__") else m
        graph[m], src[m] = _top_imports(p), p.read_text()
    call = re.compile(r"\bwalk\.(" + "|".join(sorted(need)) + r")\(")
    sql = re.compile(r"\b(?:FROM|JOIN|UPDATE|INTO)\s+walks\b", re.I)
    users = sorted(m for m in graph if m not in exempt and (call.search(src[m]) or sql.search(src[m])))

    def reaches(m):
        seen, todo = set(), [m]
        while todo:
            x = todo.pop()
            if x == "factotum.kinds":
                return True
            if x in seen:
                continue
            seen.add(x)
            todo += list(graph.get(x, ()))
        return False
    assert not [m for m in users if not reaches(m)]
    for m in ("factotum.api", "factotum.mcp_server", "factotum.aloud.session", "factotum.aloud.turns",
              "factotum.aloud.assistant", "factotum.__main__"):
        assert "factotum.kinds" in graph[m], m                       # each entry point names it itself
    assert not [m for m in graph if "factotum.kinds" in graph[m] and m in ("factotum.review_pass", "factotum.session_walks", "factotum.walk")]


# --- the two kinds as registered --------------------------------------------------------------------------------

def test_the_two_kinds_are_registered_as_the_brief_says():
    assert S.KINDS == ("list", "one")
    assert S.OFFERS == ("done", "drop", "later", "reopen", "pin", "unpin", "longterm", "not_longterm", "undecide")
    for K, name in ((S.LIST, "list"), (S.ONE, "one")):
        assert walk.KINDS[name] is K and K.name == name
        assert (K.shared, K.day_bound, K.arrivals, K.groups, K.place, K.on_open, K.on_arrive) == (False, False, False, None, None, None, None)
        assert K.ends == ("replaced", "finished", "session_ended") and K.drivers == ("aloud", "page")
        assert K.cap({}) == (review_pass._cap({}) if K is S.LIST else None) and K.steps is False and K.undecide == "undecide" \
            and K.first_in_front is True                  # a list's checkpoint: Review's (stage 3)
        assert K.moves_on({}, "t:1", "done") is False and K.ends_after_apply(None) is False
        assert set(walk.WORDS_NEEDED) <= set(K.words) and K.words is S.WORDS
    assert S.LIST.moves({}) == ("goto", "end") and S.ONE.moves({}) == ("end",)
    assert review_pass.REVIEW.first_in_front is False


def test_every_word_is_plain_and_said_as_written():
    for k, v in list(S.WORDS.items()) + [("review_decide.ONLY_REVIEW", RD.ONLY_REVIEW)]:
        assert v and not spoken.FORBIDDEN.search(v), k
        assert review_mcp.speakable(v) == v, k


# --- order, place and number ------------------------------------------------------------------------------------

def test_a_list_keeps_its_order_and_a_closed_task_its_place_and_number(conn, cfg):
    tasks(conn)
    wid = begin(conn, cfg, "list", ["t:3", "t:1", "t:2"])
    batches.apply(conn, [{"op": "done", "task_id": 1}], "ui", TODAY)
    snap = walk.snapshot(conn, cfg, TODAY, wid)
    assert [(i["key"], i["n"], i["task_id"], i["state"]) for i in snap["items"]] == \
        [("t:3", 1, 3, "waiting"), ("t:1", 2, 1, "closed"), ("t:2", 3, 2, "waiting")]
    batches.apply(conn, [{"op": "drop", "task_id": 3}], "ui", TODAY)       # the first closes too: nothing renumbers
    snap = walk.snapshot(conn, cfg, TODAY, wid)
    assert [(i["key"], i["n"], i["state"]) for i in snap["items"]] == [("t:3", 1, "closed"), ("t:1", 2, "closed"), ("t:2", 3, "waiting")]
    assert [i["pos"] for i in walk.items(conn, wid)] == [1.0, 2.0, 3.0]
    walk.move(conn, cfg, TODAY, wid, "goto", key="t:1", by=BY)               # "the second one" is still the task read second
    conn.commit()
    assert walk.front(conn, wid) == "t:1" and walk.snapshot(conn, cfg, TODAY, wid)["cursor_key"] == "t:1"
    assert snap["counts"] == {"total": 3, "read": 0, "waiting": 1, "passed": 0, "decided": 0, "closed": 2, "left": 1}


def test_a_new_walks_first_key_is_in_front_whatever_its_state(conn, cfg):
    tasks(conn)
    batches.apply(conn, [{"op": "done", "task_id": 1}], "ui", TODAY)
    put(conn, "2", {"task_id": 2, "op": "keep", "fields": {}, "label": "kept"}, "t:2")
    lw = begin(conn, cfg, "list", ["t:1", "t:2", "t:3"])
    assert walk.front(conn, lw) == "t:1" and walk.front_seen(conn, cfg, TODAY, lw) == "t:1"
    ow = begin(conn, cfg, "one", ["t:2"])
    assert walk.front(conn, ow) == "t:2" and states(conn, cfg, ow) == ["decided"]
    assert walk.row(conn, ow)["looked"] == 1 and walk.items(conn, ow)[0]["arrived_at"]


def test_a_missing_task_is_closed_never_an_error(conn, cfg):
    tasks(conn, 1)
    wid = begin(conn, cfg, "list", ["t:1", "t:999", "t:007", "x:1", "t:01"])
    assert states(conn, cfg, wid) == ["waiting", "closed", "closed", "closed", "closed"]
    snap = walk.snapshot(conn, cfg, TODAY, wid)
    assert [(i["key"], i["task_id"], i["state"], i["changed"]) for i in snap["items"]] == \
        [("t:1", 1, "waiting", False), ("t:999", 999, "closed", False), ("t:007", None, "closed", False), ("x:1", None, "closed", False),
         ("t:01", None, "closed", False)]                                           # "t:01" is not Task-1's key: never its task
    for k in ("t:999", "t:007", "x:1", "t:01"):
        with pytest.raises(RD.Gone):
            walk.decide(conn, cfg, TODAY, wid, k, "done", origin="said", by=BY)
        conn.rollback()


# --- the states: one truth table -------------------------------------------------------------------------------

def _truth_world(conn, cfg):
    """Six tasks as the list sees them: open, done, dropped, merged into another (Task-9, outside the list), set for
    Later elsewhere, and one that does not exist; and two batches, one live and one undone."""
    for i in (1, 2, 3, 4, 5, 9, 20, 21):
        mk(conn, i, name=f"Task number {i}")
    batches.apply(conn, [{"op": "done", "task_id": 2}], "ui", TODAY)
    batches.apply(conn, [{"op": "drop", "task_id": 3}], "ui", TODAY)
    assert batches.apply(conn, [{"op": "merge", "task_id": 4, "fields": {"into": 9}}], "ui", TODAY)["applied"]
    batches.apply(conn, [{"op": "set", "task_id": 5, "fields": {"snoozed_until": "2026-12-01"}}], "ui", TODAY)
    live = batches.apply(conn, [{"op": "set", "task_id": 20, "fields": {"name": "Renamed twenty"}}], "ui", TODAY)["batch_id"]
    undone = batches.apply(conn, [{"op": "set", "task_id": 21, "fields": {"name": "Renamed twenty-one"}}], "ui", TODAY)["batch_id"]
    batches.undo(conn, undone)
    conn.commit()
    assert get_task(conn, 4)["status"] == "dropped" and get_task(conn, 5)["status"] == "open"
    return {"none": None, "live": live, "undone": undone}


COLUMNS = ("open", "done", "dropped", "merged", "later", "missing")
KEYS = ("t:1", "t:2", "t:3", "t:4", "t:5", "t:99")
# (tray row decides it, done_batch_id, passed) -> the state of each column, written out
TRUTH = {}
for _tr in (False, True):
    for _b in ("none", "live", "undone"):
        for _p in (False, True):
            if _tr:
                row = ("decided",) * 6
            elif _b == "live":
                row = ("decided",) * 5 + ("closed",)
            else:
                u = "passed" if _p else "waiting"
                row = (u, "closed", "closed", "closed", u, "closed")
            TRUTH[(_tr, _b, _p)] = row
TRUTH_EXPLICIT = {      # the same table, row by row, as a reader checks it
    (False, "none", False): ("waiting", "closed", "closed", "closed", "waiting", "closed"),
    (False, "none", True): ("passed", "closed", "closed", "closed", "passed", "closed"),
    (False, "live", False): ("decided", "decided", "decided", "decided", "decided", "closed"),
    (False, "live", True): ("decided", "decided", "decided", "decided", "decided", "closed"),
    (False, "undone", False): ("waiting", "closed", "closed", "closed", "waiting", "closed"),
    (False, "undone", True): ("passed", "closed", "closed", "closed", "passed", "closed"),
    (True, "none", False): ("decided",) * 6, (True, "none", True): ("decided",) * 6,
    (True, "live", False): ("decided",) * 6, (True, "live", True): ("decided",) * 6,
    (True, "undone", False): ("decided",) * 6, (True, "undone", True): ("decided",) * 6,
}


def test_the_truth_table_is_written_out_twice_alike():
    assert TRUTH == TRUTH_EXPLICIT


@pytest.mark.parametrize("row", sorted(TRUTH_EXPLICIT), ids=lambda r: f"tray={r[0]}-batch={r[1]}-passed={r[2]}")
def test_each_row_of_the_truth_table(conn, cfg, row):
    in_tray, batch, passed = row
    B = _truth_world(conn, cfg)
    wid = begin(conn, cfg, "list", list(KEYS))
    conn.execute("UPDATE walk_items SET done_batch_id = ?, passes = ? WHERE walk_id = ?", (B[batch], 1 if passed else 0, wid))
    if in_tray:
        for k in KEYS:
            tid = int(k[2:])
            put(conn, str(tid), {"task_id": tid, "op": "keep", "fields": {}, "label": "kept"}, k)
    conn.commit()
    assert dict(zip(COLUMNS, states(conn, cfg, wid))) == dict(zip(COLUMNS, TRUTH_EXPLICIT[row]))
    assert [i["state"] for i in walk.snapshot(conn, cfg, TODAY, wid)["items"]] == list(TRUTH_EXPLICIT[row])


def test_a_later_in_a_list_stays_decided_after_the_apply_and_waits_again_after_its_undo(conn, cfg):
    tasks(conn)
    wid = begin(conn, cfg, "list", ["t:1", "t:2"])
    out = decide(conn, cfg, wid, "t:1", "later", args={"until": "2026-11-23"})
    assert out["advanced"] is False and walk.front(conn, wid) == "t:1"                # the focus stays on the task he changed
    res = apply_all(conn, cfg)
    assert get_task(conn, 1)["snoozed_until"] == "2026-11-23"
    assert walk.items(conn, wid)[0]["done_batch_id"] == res["batch_id"] and states(conn, cfg, wid) == ["decided", "waiting"]
    batches.undo(conn, res["batch_id"])
    conn.commit()
    assert states(conn, cfg, wid) == ["waiting", "waiting"]
    decide(conn, cfg, wid, "t:2", "done")
    res = apply_all(conn, cfg)
    assert states(conn, cfg, wid) == ["waiting", "decided"]                         # done by this walk: decided, not closed
    batches.undo(conn, res["batch_id"])
    conn.commit()
    assert states(conn, cfg, wid) == ["waiting", "waiting"]


def test_one_tray_for_every_walk(conn, cfg):
    import test_walk_engine as WE
    pcfg, v = WE.review_world(conn, cfg)
    row = review_pass.live(conn)
    _, P = review_pass._read(conn, pcfg, RP.D, row)
    t2 = next(k for k in P.order if k.startswith("t:") and P.states[k] == "waiting" and k not in P.member_of)
    t3 = next(k for k in P.order if k.startswith("t:") and P.states[k] == "waiting" and k not in P.member_of and k != t2)
    wid, _ = walk.begin(conn, pcfg, RP.D, "list", by=BY, session_id=7, keys=[t2, t3])
    conn.commit()
    wid = wid["id"]
    RD.stage(conn, pcfg, t2, "keep", {}, RP.D, origin="page")                       # a Keep on Review's item ...
    conn.commit()
    assert states(conn, pcfg, wid)[:1] == ["decided"]                               # ... is decided in the list
    walk.decide(conn, pcfg, RP.D, wid, t3, "done", origin="said", by=BY)            # a Done in the list ...
    conn.commit()
    _, P = review_pass._read(conn, pcfg, RP.D, review_pass.live(conn))
    assert P.states[t3] == "decided" and P.states[t2] == "decided"                  # ... is decided on Review
    assert walk.row(conn, row["id"])["cursor_key"] == row["cursor_key"]             # and Review's cursor did not move


# --- moves -------------------------------------------------------------------------------------------------------

def test_a_list_and_a_one_take_only_their_moves(conn, cfg):
    tasks(conn)
    lw = begin(conn, cfg, "list", ["t:1", "t:2", "t:3"])
    ow = begin(conn, cfg, "one", ["t:3"])
    for to in ("next", "back", "first", "continue"):
        before = (walk.row(conn, lw)["rev"], conn.total_changes)
        with pytest.raises(walk.Refused) as e:
            walk.move(conn, cfg, TODAY, lw, to, from_key="t:1", by=BY)
        conn.rollback()
        assert str(e.value) == S.WORDS["no_move"] and (walk.row(conn, lw)["rev"], conn.total_changes) == before
    assert walk.move(conn, cfg, TODAY, lw, "goto", key="t:2", by=BY) == {"moved": True}
    conn.commit()
    assert walk.front(conn, lw) == "t:2"
    for to in ("goto", "next", "back", "first", "continue"):
        with pytest.raises(walk.Refused, match=re.escape(S.WORDS["no_move"])):
            walk.move(conn, cfg, TODAY, ow, to, key="t:3", from_key="t:3", by=BY)
        conn.rollback()
    assert walk.move(conn, cfg, TODAY, ow, "end", by=BY) == {"moved": True, "ended": True}
    conn.commit()
    assert walk.row(conn, ow)["end_why"] == "finished" and walk.front(conn, ow) == "none"
    assert walk.row(conn, lw)["ended_at"] is None                                   # the list was not touched


# --- decisions ---------------------------------------------------------------------------------------------------

def test_a_later_in_a_list_stamps_no_review_and_keep_is_refused(conn, cfg):
    F = _world(conn)                                                                # Task-1 with pending evidence of every kind
    wid = begin(conn, cfg, "list", ["t:1", "t:2"])
    out = decide(conn, cfg, wid, "t:1", "later", args={"until": "2026-11-23"})
    assert out["keys"] == ["1"] and out["advanced"] is False
    assert rows_of(conn) == {"1": ({"task_id": 1, "op": "set", "fields": {"snoozed_until": "2026-11-23"}, "label": "later · back 2026-11-23"}, "t:1")}
    assert not [k for k in rows_of(conn) if k.startswith("e:")] and F["thr"]          # no evidence judged
    with pytest.raises(walk.Refused, match=re.escape(S.WORDS["not_offered"])):
        walk.decide(conn, cfg, TODAY, wid, "t:2", "keep", origin="said", by=BY)
    conn.rollback()
    with pytest.raises(RD.Refused, match="not offered"):                            # and the rule refuses it too
        RD.stage(conn, cfg, "t:2", "keep", {}, TODAY, origin="said", reviews=False)
    conn.rollback()
    RD.stage(conn, cfg, "t:2", "later", {"until": "2026-11-23"}, TODAY, origin="page")          # Review's Later, for contrast
    conn.commit()
    assert rows_of(conn)["2"][0]["fields"] == {"snoozed_until": "2026-11-23", "last_reviewed_at": "2026-11-19"}


def test_what_a_list_decision_stages(conn, cfg):
    tasks(conn, 4)
    conn.execute("UPDATE tasks SET top_rank = 3, longterm = 1 WHERE id = 2")
    conn.commit()
    batches.apply(conn, [{"op": "done", "task_id": 4}], "ui", TODAY)
    wid = begin(conn, cfg, "list", ["t:1", "t:2", "t:3", "t:4"])
    decide(conn, cfg, wid, "t:1", "done", note="Sent it")
    decide(conn, cfg, wid, "t:3", "pin")
    decide(conn, cfg, wid, "t:2", "unpin")
    decide(conn, cfg, wid, "t:2", "not_longterm")
    decide(conn, cfg, wid, "t:3", "longterm")
    decide(conn, cfg, wid, "t:4", "reopen")
    R = rows_of(conn)
    assert R["1"] == ({"task_id": 1, "op": "done", "fields": {"outcome": "Sent it"}, "label": "done · “Sent it”"}, "t:1")
    assert R["3:top"] == ({"task_id": 3, "op": "pin_top", "fields": {}, "label": "pinned"}, None)
    assert R["2:top"] == ({"task_id": 2, "op": "unpin", "fields": {}, "label": "unpinned"}, None)
    assert R["2:lt"] == ({"task_id": 2, "op": "set", "fields": {"longterm": 0}, "label": "not long-term"}, None)
    assert R["3:lt"] == ({"task_id": 3, "op": "set", "fields": {"longterm": 1}, "label": "long-term"}, None)
    assert R["4"] == ({"task_id": 4, "op": "reopen", "fields": {}, "label": "reopened"}, "t:4")
    decide(conn, cfg, wid, "t:3", "pin")                                            # set, never toggled: a second Pin stays a Pin
    assert rows_of(conn)["3:top"][0]["op"] == "pin_top"
    assert states(conn, cfg, wid) == ["decided", "waiting", "waiting", "decided"]
    assert walk.front(conn, wid) == "t:1"                                           # no decision moved the cursor
    decide(conn, cfg, wid, "t:4", "undecide")                                       # a closed task's staged reopen taken back
    assert "4" not in rows_of(conn) and states(conn, cfg, wid)[3] == "closed"
    assert walk.front(conn, wid) == "t:4"                                           # undecide puts its item in front
    decide(conn, cfg, wid, "t:1", "undecide")
    assert "1" not in rows_of(conn) and walk.front(conn, wid) == "t:1"


def test_a_reopen_replaces_an_earlier_decision_of_the_task(conn, cfg):
    tasks(conn, 2)
    RD.stage(conn, cfg, "t:2", "keep", {"note": "Ask Max"}, TODAY, origin="page")      # a Keep with a note, staged on Review ...
    conn.commit()
    assert {k for k, (_, d) in rows_of(conn).items() if d == "t:2"} == {"2", "2:note"}
    batches.apply(conn, [{"op": "done", "task_id": 2}], "ui", TODAY)               # ... then the task closed elsewhere
    wid = begin(conn, cfg, "list", ["t:1", "t:2"])
    out = decide(conn, cfg, wid, "t:2", "reopen")
    assert out["keys"] == ["2"] and out["removed"] == ["2:note"]
    assert rows_of(conn) == {"2": ({"task_id": 2, "op": "reopen", "fields": {}, "label": "reopened"}, "t:2")}


def test_what_a_list_refuses(conn, cfg):
    tasks(conn, 4)
    mk(conn, 8, name="Not in the list")
    batches.apply(conn, [{"op": "done", "task_id": 3}], "ui", TODAY)
    assert batches.apply(conn, [{"op": "merge", "task_id": 4, "fields": {"into": 8}}], "ui", TODAY)["applied"]
    wid = begin(conn, cfg, "list", ["t:1", "t:2", "t:3", "t:4"])
    other = begin(conn, cfg, "list", ["t:1"], sid=8)
    seen = walk.row(conn, other)
    mine = (walk.row(conn, wid)["rev"], walk.row(conn, wid)["cursor_rev"], walk.front(conn, wid))
    for key, option, kw, exc, words in (
            ("t:8", "done", {}, walk.Refused, S.WORDS["no_item"]),
            ("t:1", "keep", {}, walk.Refused, S.WORDS["not_offered"]),
            ("t:1", "rec", {}, walk.Refused, S.WORDS["not_offered"]),
            ("t:1", "keep_all", {}, walk.Refused, S.WORDS["not_offered"]),
            ("t:1", "accept:1", {}, walk.Refused, S.WORDS["not_offered"]),
            ("t:1", "due", {"args": {"due": "2026-11-25"}}, walk.Refused, S.WORDS["not_offered"]),
            ("t:1", "done", {"from_chat": {"message_id": 1, "index": 0}}, walk.Refused, S.WORDS["no_chat"]),
            ("t:1", "reopen", {}, walk.Refused, S.WORDS["not_closed"]),
            ("t:3", "done", {}, walk.Gone, S.WORDS["closed"]),                       # a closed task: Gone (hard case 4), in words
            ("t:3", "pin", {}, walk.Gone, S.WORDS["closed"]),                        # without a task's number
            ("t:3", "not_longterm", {}, walk.Gone, S.WORDS["closed"]),
            ("t:4", "drop", {}, walk.Gone, S.WORDS["merged"]),
            ("t:4", "later", {"args": {"until": "2026-11-23"}}, walk.Gone, S.WORDS["merged"]),
            ("t:2", "undecide", {}, walk.Refused, S.WORDS["nothing_staged"]),        # "undo that" with no decision staged:
            ("t:3", "undecide", {}, walk.Refused, S.WORDS["nothing_staged"])):       # nothing written, the focus where it was
        before = conn.total_changes
        with pytest.raises(exc) as e:
            walk.decide(conn, cfg, TODAY, wid, key, option, origin="said", by=BY, **kw)
        conn.rollback()
        assert conn.total_changes == before and tray.read(conn)["entries"] == []
        assert str(e.value) == words and not re.search(r"[0-9]", words)
        assert (walk.row(conn, wid)["rev"], walk.row(conn, wid)["cursor_rev"], walk.front(conn, wid)) == mine
    assert walk.row(conn, other) == seen                                            # another session's walk untouched throughout
    ow = begin(conn, cfg, "one", ["t:2"])
    out = decide(conn, cfg, ow, "t:2", "drop")
    assert out["advanced"] is False and walk.front(conn, ow) == "t:2" and walk.row(conn, other) == seen


@pytest.mark.parametrize("case", _cases(), ids=[c[0] for c in _cases()])
def test_reviews_false_option_by_option(conn, cfg, case):
    """Every row of review_decide's own table with reviews=False: a decision (done, drop, later) stages Review's rows
    without its judges and, for a Later, without last_reviewed_at; Pin, Long-term, due and remind stage what they stage
    on Review; Keep, Review's answers to evidence and suggested links, and every option on a card are refused."""
    name, key, option, args, want, said = case
    F = _world(conn)
    key, option = key.format(**F), option.format(**F)
    item = RD.load_item(conn, cfg, TODAY, key)
    on = RD.plan(conn, cfg, item, option, args, {"rev": 0, "entries": []}, TODAY)
    assert [(k, e, d) for k, e, d in on.puts] == want(F)                            # reviews=True: today's, unchanged
    base = option.split(":")[0]
    if key.startswith("s:") or base in ("keep", "accept", "dismiss", "follow", "not_about", "link", "step", "waits", "same", "merge", "not_related"):
        with pytest.raises(RD.Refused, match="is not offered on this item"):
            RD.plan(conn, cfg, item, option, args, {"rev": 0, "entries": []}, TODAY, reviews=False)
        return
    off = RD.plan(conn, cfg, item, option, args, {"rev": 0, "entries": []}, TODAY, reviews=False)
    expect = []
    for k, e, d in want(F):
        if k.startswith("e:"):
            continue                                                                # no evidence judged
        if base == "later" and k == "1":
            e = dict(e, fields={"snoozed_until": e["fields"]["snoozed_until"]})     # no last_reviewed_at
        expect.append((k, e, d))
    assert off.puts == expect and off.dels == [] and off.said == said
    if base in ("pin", "longterm", "due", "remind"):
        assert off.puts == on.puts


def test_reviews_false_refuses_a_conversations_proposal_and_undecides_as_review(conn, cfg):
    F = _world(conn)
    item = RD.load_item(conn, cfg, TODAY, "t:1")
    for args in ({"until": "2026-11-23", "prop": "5-0"}, {"until": "2026-11-23", "prop": "5-0", "also": {"name": "x"}}):
        with pytest.raises(RD.Refused, match=re.escape(RD.ONLY_REVIEW)):
            RD.plan(conn, cfg, item, "later", args, {"rev": 0, "entries": []}, TODAY, reviews=False)
    with pytest.raises(RD.Refused, match=re.escape(RD.ONLY_REVIEW)):
        RD.stage(conn, cfg, "t:1", "done", {}, TODAY, origin="said", from_chat={"message_id": 1, "index": 0}, reviews=False)
    conn.rollback()
    tr = {"rev": 1, "entries": [["1", {"task_id": 1, "op": "done", "fields": {}, "label": "done"}, {"decides": "t:1"}]]}
    on, off = (RD.plan(conn, cfg, item, "undecide", None, tr, TODAY, reviews=r) for r in (True, False))
    assert (on.puts, on.dels) == (off.puts, off.dels) == ([], ["1"])
    assert F


# --- the session readers -------------------------------------------------------------------------------------------

def test_end_session_ends_only_that_sessions_walks(conn, cfg):
    tasks(conn)
    review_pass.begin_or_resume(conn, cfg, TODAY, by="page · Desk")
    conn.commit()
    rv = review_pass.live(conn)
    a = begin(conn, cfg, "list", ["t:1", "t:2"], sid=7)
    b = begin(conn, cfg, "one", ["t:3"], sid=7)
    c = begin(conn, cfg, "list", ["t:2"], sid=8)
    before = {w: walk.row(conn, w) for w in (a, b, c, rv["id"])}
    assert walk.end_session(conn, 7) == 2
    conn.commit()
    for w in (a, b):
        r = walk.row(conn, w)
        assert r["end_why"] == "session_ended" and r["ended_at"]
        assert (r["rev"], r["cursor_rev"]) == (before[w]["rev"] + 1, before[w]["cursor_rev"] + 1)
    assert walk.row(conn, c) == before[c] and walk.row(conn, rv["id"]) == before[rv["id"]]
    t = conn.total_changes
    assert walk.end_session(conn, 7) == 0 and walk.end_session(conn, 99) == 0 and conn.total_changes == t
    conn.commit()
    assert [w["id"] for w in walk.of_session(conn, 7)] == [a, b] and [w["id"] for w in walk.of_session(conn, 8)] == [c]
    assert walk.of_session(conn, 99) == []
    for bad in (0, None, -1, "7", True):
        with pytest.raises(ValueError):
            walk.end_session(conn, bad)
    with pytest.raises(ValueError, match="unknown end"):
        walk.end_session(conn, 8, "applied")
    conn.rollback()
    assert walk.row(conn, c)["ended_at"] is None
    assert walk.end_session(conn, 8, "replaced") == 1
    conn.commit()
    assert walk.row(conn, c)["end_why"] == "replaced" and walk.row(conn, rv["id"])["ended_at"] is None


def test_snapshot_marks_read_and_changed(conn, cfg):
    tasks(conn, 4)
    put(conn, "1:due", {"task_id": 1, "op": "set", "fields": {"due": "2026-11-28"}, "label": "due Sat Nov 28"}, None)   # staged before the view
    wid = begin(conn, cfg, "list", ["t:1", "t:2", "t:3", "t:4"], view={"name": "due", "params": {}, "tray_rev": tray.rev(conn)})
    other = begin(conn, cfg, "list", ["t:1"], sid=8)
    walk.mark_read(conn, wid, ["t:1", "t:9", 5])
    conn.commit()
    assert walk.items(conn, other)[0]["read_at"] is None                            # another walk's row of the same task: not read
    first = walk.items(conn, wid)[0]["read_at"]
    batches.apply(conn, [{"op": "set", "task_id": 2, "fields": {"name": "Renamed two"}}], "ui", TODAY)       # applied after the start
    put(conn, "4:due", {"task_id": 4, "op": "set", "fields": {"due": "2026-11-30"}, "label": "due Mon Nov 30"}, None)   # staged after the view
    snap = walk.snapshot(conn, cfg, TODAY, wid)
    assert [(i["key"], i["read"], i["changed"]) for i in snap["items"]] == \
        [("t:1", True, False), ("t:2", False, True), ("t:3", False, False), ("t:4", False, True)]
    assert snap["counts"]["read"] == 1 and snap["view"] == {"name": "due", "params": {}, "tray_rev": 1}
    conn.execute("UPDATE walk_items SET read_at = '2026-11-19T07:00:00+00:00' WHERE walk_id = ? AND key = 't:1'", (wid,))
    walk.mark_read(conn, wid, "t:1")                                                # an earlier read stays as it was
    walk.mark_read(conn, wid, ("t:3",))
    conn.commit()
    assert [i["read_at"] for i in walk.items(conn, wid)][:3] == ["2026-11-19T07:00:00+00:00", None, walk.items(conn, wid)[2]["read_at"]]
    assert walk.items(conn, wid)[2]["read_at"] and first
    decide(conn, cfg, wid, "t:3", "later", args={"until": "2026-11-23"})            # this walk's own Apply is not "changed"
    conn.execute("DELETE FROM tray WHERE key IN ('4:due', '1:due')")
    conn.commit()
    res = apply_all(conn, cfg)
    conn.execute("UPDATE batches SET applied_at = '2026-11-19T09:00:00+00:00' WHERE id = ?", (res["batch_id"],))
    conn.commit()
    snap = walk.snapshot(conn, cfg, TODAY, wid)
    assert [(i["key"], i["state"], i["changed"]) for i in snap["items"]][2] == ("t:3", "decided", False)
    batches.apply(conn, [{"op": "set", "task_id": 3, "fields": {"name": "Renamed three"}}], "ui", TODAY)   # someone else's, after it
    assert walk.snapshot(conn, cfg, TODAY, wid)["items"][2]["changed"] is True
    walk.end_session(conn, 7)
    conn.commit()
    ended = walk.snapshot(conn, cfg, TODAY, wid)                                    # the list as it was, once ended
    assert ended["ended"] is True and ended["end_why"] == "session_ended" and len(ended["items"]) == 4
    assert (ended["state"], ended["cursor_key"]) == (walk.row(conn, wid)["state"], None)        # no cursor once ended, as front says
    conn.execute("UPDATE walks SET state = 'end', cursor_key = NULL WHERE id = ?", (wid,))     # an ended walk: its state as stored,
    assert walk.snapshot(conn, cfg, TODAY, wid)["state"] == "end"                              # never as a live plan would draw it
    conn.rollback()
    assert [i["n"] for i in ended["items"]] == [1, 2, 3, 4]
    assert set(ended) == {"id", "kind", "rev", "cursor_rev", "state", "cursor_key", "ended", "end_why", "stepping", "view", "counts", "items"}
    assert all(set(i) == {"key", "n", "task_id", "state", "changed", "read"} for i in ended["items"])
    with pytest.raises(ValueError):
        walk.snapshot(conn, cfg, TODAY, review_pass.begin_or_resume(conn, cfg, TODAY, by="page · Desk")["id"])
    conn.rollback()
    with pytest.raises(walk.NoWalk):
        walk.snapshot(conn, cfg, TODAY, 12345)


def test_front_and_front_seen_agree_on_a_session_walk(conn, cfg):
    tasks(conn)
    wid = begin(conn, cfg, "list", ["t:1", "t:2", "t:3"])
    assert walk.front(conn, wid) == walk.front_seen(conn, cfg, TODAY, wid) == "t:1"
    walk.move(conn, cfg, TODAY, wid, "goto", key="t:3", by=BY)
    conn.commit()
    assert walk.front(conn, wid) == walk.front_seen(conn, cfg, TODAY, wid) == "t:3"
    batches.apply(conn, [{"op": "done", "task_id": 3}], "ui", TODAY)               # closed in front: it stays in front
    assert walk.front(conn, wid) == walk.front_seen(conn, cfg, TODAY, wid) == "t:3"
    ow = begin(conn, cfg, "one", ["t:2"])
    assert walk.front(conn, ow) == walk.front_seen(conn, cfg, TODAY, ow) == "t:2"
    walk.end_session(conn, 7)
    conn.commit()
    assert walk.front(conn, wid) == walk.front_seen(conn, cfg, TODAY, wid) == "none"
    assert walk.front(conn, 4242) == walk.front_seen(conn, cfg, TODAY, 4242) == "none"
    conn.execute("UPDATE walks SET state = 'checkpoint', ended_at = NULL WHERE id = ?", (wid,))   # the stored format, every state
    assert walk.front(conn, wid) == "checkpoint:t:3"
    conn.execute("UPDATE walks SET state = 'end', cursor_key = NULL WHERE id = ?", (wid,))
    assert walk.front(conn, wid) == "end"                                           # stored; the plan draws the first undecided
    snap = walk.snapshot(conn, cfg, TODAY, wid)
    assert walk.front_seen(conn, cfg, TODAY, wid) == "t:1" and (snap["state"], snap["cursor_key"]) == ("item", "t:1")
    conn.rollback()


def test_the_readers_run_on_a_query_only_connection(conn, cfg, tmp_path):
    tasks(conn)
    wid = begin(conn, cfg, "list", ["t:1", "t:2", "t:3"], view={"name": "due", "tray_rev": 0})
    ow = begin(conn, cfg, "one", ["t:2"])
    walk.mark_read(conn, wid, ["t:1"])
    conn.commit()
    ro = connect(tmp_path / "t.db")
    ro.execute("PRAGMA query_only = ON")
    before = conn.total_changes
    assert walk.snapshot(ro, cfg, TODAY, wid) == walk.snapshot(conn, cfg, TODAY, wid)
    assert walk.front(ro, wid) == walk.front_seen(ro, cfg, TODAY, wid) == "t:1"
    assert [w["id"] for w in walk.of_session(ro, 7)] == [wid, ow]
    assert S.source(ro, cfg, TODAY, walk.row(ro, wid))["tasks"][0]["key"] == "t:1"
    with pytest.raises(sqlite3.OperationalError):
        walk.mark_read(ro, wid, ["t:2"])
    ro.rollback()
    with pytest.raises(sqlite3.OperationalError):
        walk.end_session(ro, 7)
    ro.rollback()
    assert conn.total_changes == before and not ro.in_transaction


def _count(conn, fn):
    n = []
    conn.set_trace_callback(n.append)
    try:
        fn()
    finally:
        conn.set_trace_callback(None)
    return len(n)


@pytest.mark.parametrize("what", ["source", "snapshot"])
def test_reading_a_list_costs_the_same_for_3_60_and_500_items(conn, cfg, what):
    for i in range(1, 501):
        mk(conn, i, name=f"Task number {i}")
    batches.apply(conn, [{"op": "done", "task_id": 2}], "ui", TODAY)
    counts = {}
    for sid, n in ((1, 3), (2, 60), (3, 500)):
        wid = begin(conn, cfg, "list", [f"t:{i}" for i in range(1, n + 1)], sid=sid, view={"tray_rev": 0})
        r = walk.row(conn, wid)
        fn = (lambda: S.source(conn, cfg, TODAY, r)) if what == "source" else (lambda: walk.snapshot(conn, cfg, TODAY, wid))
        counts[n] = _count(conn, fn)
        if what == "snapshot":
            assert len(walk.snapshot(conn, cfg, TODAY, wid)["items"]) == n
        else:
            assert len(S.source(conn, cfg, TODAY, r)["tasks"]) == n
    assert counts[3] == counts[60] == counts[500], counts
    assert counts[3] == (1 if what == "source" else SNAPSHOT_STATEMENTS), counts


SNAPSHOT_STATEMENTS = 13            # measured: the row, its items, the source, the tray (read once since Task 5's commit A, was
                                    # twice), the session's own records (one statement, Ruling 6), the changes, the tasks with their links


def test_a_snapshot_costs_the_same_after_many_applies_of_its_own(conn, cfg):
    tasks(conn, 6)
    wid = begin(conn, cfg, "list", [f"t:{i}" for i in range(1, 7)], view={"tray_rev": 0})
    for i in range(1, 6):
        decide(conn, cfg, wid, f"t:{i}", "pin")
        apply_all(conn, cfg)
        _stamp_last_batch(conn, f"2026-11-19T1{i}:00:00+00:00")
    assert not any(i["changed"] for i in walk.snapshot(conn, cfg, TODAY, wid)["items"])
    assert _count(conn, lambda: walk.snapshot(conn, cfg, TODAY, wid)) == SNAPSHOT_STATEMENTS


def test_the_source_finds_each_task_by_its_id():
    c = sqlite3.connect(":memory:")
    from factotum.db import SCHEMA
    c.executescript(SCHEMA)
    plan = " ".join(r[3] for r in c.execute("EXPLAIN QUERY PLAN " + S._SOURCE_SQL, (1,)))
    assert re.search(r"SEARCH t USING INTEGER PRIMARY KEY", plan), plan
    assert re.search(r"SEARCH b USING INTEGER PRIMARY KEY", plan), plan
    assert "SCAN t" not in plan, plan


# --- a Pin beside a text Top rank (carried item 14, its one part taken) ----------------------------------------------

def test_a_fractional_top_rank_is_not_a_rank_as_the_top_list_reads_it(conn, cfg):
    """A hand-edited 2.5 is not a rank where the Top list is read (`definitions.top_rank`: an int only), so the next Pin
    does not count it, as a text rank is not counted: it goes after the largest integer rank, or first when there is none."""
    from factotum import definitions
    tasks(conn, 4)
    conn.execute("UPDATE tasks SET top_rank = 2.5 WHERE id = 1")
    conn.commit()
    assert definitions.top_rank(get_task(conn, 1)) is None
    batches.apply(conn, [{"op": "pin_top", "task_id": 2}], "ui", TODAY)
    assert get_task(conn, 2)["top_rank"] == 1
    conn.execute("UPDATE tasks SET top_rank = 4 WHERE id = 3")
    conn.commit()
    batches.apply(conn, [{"op": "pin_top", "task_id": 4}], "ui", TODAY)
    assert get_task(conn, 4)["top_rank"] == 5


def test_a_text_top_rank_never_fails_a_pin(conn, cfg):
    tasks(conn, 4)
    conn.execute("UPDATE tasks SET top_rank = 'x' WHERE id = 1")
    conn.execute("UPDATE tasks SET top_rank = 4 WHERE id = 3")
    conn.execute("UPDATE tasks SET top_rank = '12th' WHERE id = 4")                 # text that starts as a number: not counted either
    assert [r[0] for r in conn.execute("SELECT typeof(top_rank) FROM tasks WHERE id IN (1, 3, 4) ORDER BY id")] == ["text", "integer", "text"]
    conn.commit()
    res = batches.apply(conn, [{"op": "pin_top", "task_id": 2}], "ui", TODAY)
    assert res["applied"] == 1 and not res["skipped"]
    assert get_task(conn, 2)["top_rank"] == 5
    conn.execute("UPDATE tasks SET top_rank = NULL WHERE id IN (3, 2)")
    conn.commit()
    batches.apply(conn, [{"op": "pin_top", "task_id": 2}], "ui", TODAY)
    assert get_task(conn, 2)["top_rank"] == 1                                       # only text ranks: the first number


# --- fix round 1: the walk's own doing, the ends, the gaps -------------------------------------------------------

def _changed(conn, cfg, wid):
    return {i["key"]: i["changed"] for i in walk.snapshot(conn, cfg, TODAY, wid)["items"]}


def _stamp_last_batch(conn, at):
    """The newest batch's applied_at set to `at` (a later second than the list's start, whatever the clock)."""
    conn.execute("UPDATE batches SET applied_at = ? WHERE id = (SELECT MAX(id) FROM batches)", (at,))
    conn.commit()


def test_changed_leaves_out_the_lists_own_doing(conn, cfg):
    """`changed` is true only for a change that is not this walk's own: its own Pin, Long-term, Done (staged, applied,
    undone) never; someone else's rename (applied in its own batch, or staged elsewhere and applied in the same batch as the
    list's own change), a row staged from another place, or an own row someone else replaced, always."""
    tasks(conn, 6)
    wid = begin(conn, cfg, "list", ["t:1", "t:2", "t:3", "t:4", "t:5", "t:6"], view={"name": "due", "tray_rev": tray.rev(conn)})
    decide(conn, cfg, wid, "t:2", "pin")
    decide(conn, cfg, wid, "t:3", "longterm")
    decide(conn, cfg, wid, "t:4", "done")
    decide(conn, cfg, wid, "t:6", "done")
    assert set(k for k, v in _changed(conn, cfg, wid).items() if v) == set()           # the list's own rows, while staged
    put(conn, "5:due", {"task_id": 5, "op": "set", "fields": {"due": "2026-11-30"}, "label": "due Mon Nov 30"}, None)   # another place
    put(conn, "6", {"task_id": 6, "op": "drop", "fields": {}, "label": "dropped"}, "t:6")                              # replaces the list's
    batches.apply(conn, [{"op": "set", "task_id": 3, "fields": {"name": "Renamed three"}}], "ui", TODAY)              # before the own Apply
    _stamp_last_batch(conn, "2026-11-19T09:00:00+00:00")
    put(conn, "3:name", {"task_id": 3, "op": "set", "fields": {"context": "Someone else's words"}, "label": "text rewritten"}, None)
    put(conn, "rel:1:waits_on:5", {"task_id": 1, "op": "link", "fields": {"kind": "waits_on", "other": 5}, "label": "now waits on Task-5"}, None)
    assert _changed(conn, cfg, wid)["t:1"] is True                                     # a link staged elsewhere is a change too
    conn.execute("DELETE FROM tray WHERE key = 'rel:1:waits_on:5'")
    conn.commit()
    assert _changed(conn, cfg, wid) == {"t:1": False, "t:2": False, "t:3": True, "t:4": False, "t:5": True, "t:6": True}
    res = apply_all(conn, cfg)                                                         # the own rows and the others' in one batch
    _stamp_last_batch(conn, "2026-11-19T10:00:00+00:00")
    assert get_task(conn, 2)["top_rank"] and get_task(conn, 3)["longterm"] == 1 and get_task(conn, 4)["status"] == "done"
    assert get_task(conn, 6)["status"] == "dropped"
    assert _changed(conn, cfg, wid) == {"t:1": False, "t:2": False, "t:3": True, "t:4": False, "t:5": True, "t:6": True}
    batches.undo(conn, res["batch_id"])                                               # the Apply undone: as it was
    conn.commit()
    got = _changed(conn, cfg, wid)
    assert (got["t:2"], got["t:4"], got["t:3"]) == (False, False, True)                # t:3 keeps the earlier rename's batch
    batches.apply(conn, [{"op": "set", "task_id": 2, "fields": {"name": "Renamed two"}}], "ui", TODAY)               # someone else, after
    _stamp_last_batch(conn, "2026-11-19T11:00:00+00:00")
    assert _changed(conn, cfg, wid)["t:2"] is True


def test_the_own_record_lives_on_the_walk_row_and_follows_take_backs(conn, cfg):
    tasks(conn, 2)
    wid = begin(conn, cfg, "list", ["t:1", "t:2"])
    decide(conn, cfg, wid, "t:1", "done")
    own = json.loads(walk.row(conn, wid)["own_json"])
    assert list(own) == ["t:1"] and list(own["t:1"]["rows"]) == ["1"] and own["t:1"]["applied"] == []
    assert own["t:1"]["rows"]["1"][0] == tray.rev(conn) and "status" in own["t:1"]["rows"]["1"][1]
    decide(conn, cfg, wid, "t:1", "undecide")
    assert json.loads(walk.row(conn, wid)["own_json"])["t:1"]["rows"] == {}
    review_pass.begin_or_resume(conn, cfg, TODAY, by="page · Desk")                    # Review's walk keeps no record
    conn.commit()
    RD.stage(conn, cfg, "t:2", "keep", {}, TODAY, origin="page")
    conn.commit()
    assert review_pass.live(conn)["own_json"] is None


def test_a_task_this_walk_closed_and_someone_reopened_waits_again(conn, cfg):
    tasks(conn, 3)
    wid = begin(conn, cfg, "list", ["t:1", "t:2", "t:3"])
    decide(conn, cfg, wid, "t:1", "done")
    decide(conn, cfg, wid, "t:2", "later", args={"until": "2026-11-23"})
    apply_all(conn, cfg)
    assert states(conn, cfg, wid) == ["decided", "decided", "waiting"]
    batches.apply(conn, [{"op": "reopen", "task_id": 1}], "ui", TODAY)              # reopened elsewhere, directly
    assert states(conn, cfg, wid) == ["waiting", "decided", "waiting"]               # it needs a decision again; the Later stands
    put(conn, "3", {"task_id": 3, "op": "done", "fields": {}, "label": "done"}, "t:3")   # a Done on Today, through the tray ...
    apply_all(conn, cfg)
    assert states(conn, cfg, wid)[2] == "decided"                                    # ... reads decided: applied while the list lived
    batches.apply(conn, [{"op": "drop", "task_id": 2}], "ui", TODAY)               # closed outside the tray, after a Later here
    assert states(conn, cfg, wid)[1] == "decided"


def test_mark_read_takes_one_key_given_as_a_string(conn, cfg):
    for i in (1, 5, 51):
        mk(conn, i, name=f"Task number {i}")
    wid = begin(conn, cfg, "list", ["t:5", "t:51", "t:1"])
    conn.execute("INSERT INTO walk_items (walk_id, key, pos, kind, added_at) VALUES (?, 't', 9, 'task', ?)", (wid, START))
    conn.commit()
    walk.mark_read(conn, wid, "t:5")
    conn.commit()
    assert {i["key"]: bool(i["read_at"]) for i in walk.items(conn, wid)} == {"t:5": True, "t:51": False, "t:1": False, "t": False}


def test_end_session_writes_inside_the_callers_write_or_takes_the_lock_itself(conn, cfg, tmp_path):
    tasks(conn, 2)
    a = begin(conn, cfg, "list", ["t:1", "t:2"])
    conn.execute("BEGIN IMMEDIATE")                                                   # a caller's write, half done
    conn.execute("UPDATE tasks SET name = 'Half done' WHERE id = 1")
    assert walk.end_session(conn, 7) == 1 and conn.in_transaction                    # inside it: no commit of its own
    conn.rollback()
    assert walk.row(conn, a)["ended_at"] is None and get_task(conn, 1)["name"] == "Task number 1"
    other = connect(tmp_path / "t.db")
    other.execute("BEGIN IMMEDIATE")                                                  # another writer holds the lock
    conn.execute("PRAGMA busy_timeout = 50")
    t = conn.total_changes
    with pytest.raises(sqlite3.OperationalError, match="locked"):
        walk.end_session(conn, 7)                                                     # outside any write: it takes the lock first
    assert conn.total_changes == t and not conn.in_transaction
    other.rollback()
    assert walk.end_session(conn, 7) == 1 and conn.in_transaction
    conn.commit()
    assert walk.row(conn, a)["end_why"] == "session_ended"


def test_a_change_undone_since_is_no_change(conn, cfg):
    tasks(conn, 2)
    wid = begin(conn, cfg, "list", ["t:1", "t:2"])
    b = batches.apply(conn, [{"op": "set", "task_id": 1, "fields": {"name": "Renamed one"}}], "ui", TODAY)["batch_id"]
    _stamp_last_batch(conn, "2026-11-19T09:00:00+00:00")
    assert _changed(conn, cfg, wid) == {"t:1": True, "t:2": False}
    batches.undo(conn, b)                                                             # someone else's change, taken back
    conn.commit()
    assert _changed(conn, cfg, wid) == {"t:1": False, "t:2": False}


def test_a_change_from_before_the_list_is_no_change(conn, cfg):
    tasks(conn, 2)
    wid = begin(conn, cfg, "list", ["t:1", "t:2"])
    batches.apply(conn, [{"op": "set", "task_id": 2, "fields": {"name": "Renamed two"}}], "ui", TODAY)
    _stamp_last_batch(conn, "2026-11-19T07:00:00+00:00")                               # applied before the list began (08:00)
    assert _changed(conn, cfg, wid) == {"t:1": False, "t:2": False}


def test_an_own_pin_stays_own_whatever_rank_the_apply_gives(conn, cfg):
    tasks(conn, 3)
    wid = begin(conn, cfg, "list", ["t:1", "t:2"])
    decide(conn, cfg, wid, "t:2", "pin")                                              # staged when the next rank was 1
    batches.apply(conn, [{"op": "pin_top", "task_id": 3}], "ui", TODAY)              # someone takes rank 1 meanwhile
    apply_all(conn, cfg)
    _stamp_last_batch(conn, "2026-11-19T09:00:00+00:00")
    assert get_task(conn, 2)["top_rank"] == 2
    assert _changed(conn, cfg, wid) == {"t:1": False, "t:2": False}


def test_undo_takes_back_a_decision_only(conn, cfg):
    tasks(conn, 2)
    wid = begin(conn, cfg, "list", ["t:1", "t:2"])
    decide(conn, cfg, wid, "t:2", "pin")                                              # staged beside: not a decision
    before = (walk.row(conn, wid)["cursor_rev"], walk.front(conn, wid), rows_of(conn))
    with pytest.raises(walk.Refused, match=re.escape(S.WORDS["nothing_staged"])):
        walk.decide(conn, cfg, TODAY, wid, "t:2", "undecide", origin="said", by=BY)
    conn.rollback()
    assert (walk.row(conn, wid)["cursor_rev"], walk.front(conn, wid), rows_of(conn)) == before


def test_an_own_row_someone_replaced_is_theirs_from_the_next_apply_on(conn, cfg):
    tasks(conn, 3)
    wid = begin(conn, cfg, "list", ["t:1", "t:2"])
    decide(conn, cfg, wid, "t:2", "pin")
    put(conn, "2:top", {"task_id": 2, "op": "pin_top", "fields": {}, "label": "pinned on the desk"}, None)   # replaced elsewhere
    put(conn, "3", {"task_id": 3, "op": "done", "fields": {}, "label": "done"}, "t:3")
    res = tray.apply(conn, cfg, TODAY, keys=["3"], cause={"applied_by": "page"})        # an Apply that does not take it ...
    walk.after_apply(conn, {"t:3"}, res["batch_id"], kinds=S.KINDS)
    conn.commit()
    assert "2:top" not in json.loads(walk.row(conn, wid)["own_json"])["t:2"]["rows"]   # ... still drops it from the record
    apply_all(conn, cfg)
    _stamp_last_batch(conn, "2026-11-19T09:00:00+00:00")
    assert _changed(conn, cfg, wid)["t:2"] is True


def test_a_long_note_with_a_decision_is_the_lists_own_too(conn, cfg):
    tasks(conn, 2)
    wid = begin(conn, cfg, "list", ["t:1", "t:2"])
    decide(conn, cfg, wid, "t:1", "done", note="x" * 301)                            # the note goes to the task's text
    assert set(rows_of(conn)) == {"1", "1:note"}
    apply_all(conn, cfg)
    _stamp_last_batch(conn, "2026-11-19T09:00:00+00:00")
    assert "x" * 301 in get_task(conn, 1)["context"]
    assert _changed(conn, cfg, wid) == {"t:1": False, "t:2": False}


# --- Task 5, commit A: the own record in its own column, the session's union, `changed_since` shared with `still` ----------

def test_the_own_record_is_its_own_column_and_drivers_hold_drivers_only(conn, cfg):
    """Item 1: `own_json` holds the record, `drivers_json` no reserved key; `seen` on a session walk keeps the record (N08)."""
    tasks(conn, 3)
    wid = begin(conn, cfg, "list", ["t:1", "t:2", "t:3"], view={"tray_rev": tray.rev(conn)})
    decide(conn, cfg, wid, "t:2", "pin")
    walk.seen(conn, wid, "aloud", said={"t:1": {}})
    conn.commit()
    r = walk.row(conn, wid)
    assert set(walk.drivers(r)) == {"aloud"} and "_own" not in (r["drivers_json"] or "")
    assert list(json.loads(r["own_json"])) == ["t:2"]
    apply_all(conn, cfg)
    _stamp_last_batch(conn, "2026-11-19T09:00:00+00:00")
    walk.seen(conn, wid, "page")
    conn.commit()
    assert json.loads(walk.row(conn, wid)["own_json"])["t:2"]["applied"]              # the Apply recorded, and seen kept it
    assert _changed(conn, cfg, wid) == {"t:1": False, "t:2": False, "t:3": False}


def test_writing_the_own_record_alone_never_moves_the_focus_token(conn, cfg):
    """Item 1: a decide that moves nothing writes the record with its save (rev + 1, no cursor_rev), and an Apply that
    only brings the record up to date writes neither rev nor cursor_rev."""
    tasks(conn, 3)
    wid = begin(conn, cfg, "list", ["t:1", "t:2", "t:3"])
    r0 = walk.row(conn, wid)
    decide(conn, cfg, wid, "t:2", "pin")                                              # the cursor stays on t:1
    r1 = walk.row(conn, wid)
    assert r1["own_json"] and r1["cursor_rev"] == r0["cursor_rev"] and r1["cursor_key"] == "t:1"
    apply_all(conn, cfg)                                                              # a Pin decides nothing: no item gets the batch
    r2 = walk.row(conn, wid)
    assert r2["own_json"] != r1["own_json"] and json.loads(r2["own_json"])["t:2"]["rows"] == {}
    assert (r2["rev"], r2["cursor_rev"]) == (r1["rev"], r1["cursor_rev"])


def test_a_review_keep_applied_on_a_list_task_is_no_change(conn, cfg):
    """Item 2: the APPLIED half compares STILL_FIELDS and links only, as the STAGED half does; `views.still` still names
    every field (its answer is unchanged)."""
    from factotum import views
    tasks(conn, 2)
    wid = begin(conn, cfg, "list", ["t:1", "t:2"], view={"tray_rev": tray.rev(conn)})
    RD.stage(conn, cfg, "t:2", "keep", {}, TODAY, origin="page")
    conn.commit()
    assert _changed(conn, cfg, wid)["t:2"] is False
    apply_all(conn, cfg)
    _stamp_last_batch(conn, "2026-11-19T09:00:00+00:00")
    assert get_task(conn, 2)["last_reviewed_at"]
    assert "last_reviewed_at" in views.still(conn, cfg, [2], since=START)[2]["changed"]
    assert _changed(conn, cfg, wid) == {"t:1": False, "t:2": False}
    batches.apply(conn, [{"op": "set", "task_id": 2, "fields": {"project": "Research"}}], "ui", TODAY)   # a compared field: a change
    _stamp_last_batch(conn, "2026-11-19T10:00:00+00:00")
    assert _changed(conn, cfg, wid)["t:2"] is True


def _one(conn, cfg, tid, sid=7):
    return begin(conn, cfg, "one", [f"t:{tid}"], sid=sid)


def test_the_sessions_walks_leave_out_one_anothers_own_doing(conn, cfg):
    """Item 3 (Ruling 6): a Pin made through the session's `one` is his own in his working list, staged and applied,
    also once that `one` has ended; the same Pin staged from the page, or by another session's walk, is a change."""
    tasks(conn, 4)
    lst = begin(conn, cfg, "list", ["t:1", "t:2", "t:3", "t:4"], view={"tray_rev": tray.rev(conn)})
    one = _one(conn, cfg, 2)
    decide(conn, cfg, one, "t:2", "pin")
    assert _changed(conn, cfg, lst)["t:2"] is False                                   # staged through the session's one
    _one(conn, cfg, 3)                                                                 # the owner taps elsewhere: that one ends
    assert walk.row(conn, one)["end_why"] == "replaced"
    other = begin(conn, cfg, "one", ["t:4"], sid=8)                                     # another session's walk
    decide(conn, cfg, other, "t:4", "longterm")
    put(conn, "1:top", {"task_id": 1, "op": "pin_top", "fields": {}, "label": "pinned"}, None)   # the page, someone else
    assert _changed(conn, cfg, lst) == {"t:1": True, "t:2": False, "t:3": False, "t:4": True}
    apply_all(conn, cfg)
    _stamp_last_batch(conn, "2026-11-19T09:00:00+00:00")
    assert get_task(conn, 2)["top_rank"] and get_task(conn, 4)["longterm"] == 1
    assert json.loads(walk.row(conn, one)["own_json"])["t:2"]["applied"]              # the ended one's record told of the Apply
    assert _changed(conn, cfg, lst) == {"t:1": True, "t:2": False, "t:3": False, "t:4": True}


def test_an_own_change_is_matched_by_its_batch_too(conn, cfg):
    """Item 5 (N05): someone else changing again a field the list changed and applied is a change."""
    tasks(conn, 2)
    wid = begin(conn, cfg, "list", ["t:1", "t:2"])
    decide(conn, cfg, wid, "t:2", "pin")
    apply_all(conn, cfg)
    _stamp_last_batch(conn, "2026-11-19T09:00:00+00:00")
    assert _changed(conn, cfg, wid)["t:2"] is False
    batches.apply(conn, [{"op": "unpin", "task_id": 2}], "ui", TODAY)
    _stamp_last_batch(conn, "2026-11-19T10:00:00+00:00")
    assert _changed(conn, cfg, wid)["t:2"] is True


def test_with_no_own_doing_the_snapshot_and_still_agree(conn, cfg):
    """Item 4: one reading of "changed since". On generated tasks with applied changes (some undone, one before the list)
    and staged rows of every field, the snapshot's `changed` is exactly the tasks `views.still` names a compared field of."""
    import random
    from factotum import views
    rnd = random.Random(5)
    n = 60
    tasks(conn, n)
    wid = begin(conn, cfg, "list", [f"t:{i}" for i in range(1, n + 1)], view={"tray_rev": tray.rev(conn)})
    sets = [{"name": "Renamed"}, {"due": "2026-11-30"}, {"due": None}, {"hard": 1, "due": "2026-11-28"}, {"snoozed_until": "2026-11-25"},
            {"waiting_on": "Someone"}, {"counterpart": "Somebody"}, {"project": "Research"}, {"effort": "S"}, {"context": "Words"},
            {"why_now": "Because"}]
    ops = [{"op": "done"}, {"op": "drop"}, {"op": "pin_top"}, {"op": "longterm"}, {"op": "reopen"}]
    for i in rnd.sample(range(1, n + 1), 24):
        ch = dict(rnd.choice(sets + ops), task_id=i)
        if "op" not in ch:
            ch = {"op": "set", "task_id": i, "fields": {k: v for k, v in ch.items() if k != "task_id"}}
        res = batches.apply(conn, [ch], "ui", TODAY)
        _stamp_last_batch(conn, rnd.choice(["2026-11-19T07:00:00+00:00", "2026-11-19T09:00:00+00:00"]))
        if rnd.random() < 0.2 and res.get("batch_id"):
            batches.undo(conn, res["batch_id"])
            conn.commit()
    RD.stage(conn, cfg, "t:3", "keep", {}, TODAY, origin="page")                    # a Keep: last_reviewed_at only
    conn.commit()
    staged = rnd.sample(range(1, n + 1), 26)
    for j, i in enumerate(staged):
        kind = j % 9
        if kind == 0:
            put(conn, f"{i}:due", {"task_id": i, "op": "set", "fields": {"due": "2026-12-02"}, "label": "due"}, None)
        elif kind == 1:
            put(conn, f"{i}:edit-name", {"task_id": i, "op": "set", "fields": {"name": "Staged name"}, "label": "renamed"}, None)
        elif kind == 2:
            put(conn, str(i), {"task_id": i, "op": "done", "fields": {}, "label": "done"}, f"t:{i}")
        elif kind == 3:
            put(conn, str(i), {"task_id": i, "op": "drop", "fields": {}, "label": "dropped"}, f"t:{i}")
        elif kind == 4:
            put(conn, f"{i}:top", {"task_id": i, "op": "pin_top", "fields": {}, "label": "pinned"}, None)
        elif kind == 5:
            put(conn, f"{i}:lt", {"task_id": i, "op": "longterm", "fields": {}, "label": "long-term"}, None)
        elif kind == 6:
            other = i % n + 1
            put(conn, f"rel:{i}:waits_on:{other}", {"task_id": i, "op": "link", "fields": {"kind": "waits_on", "other": other}, "label": "waits"}, None)
        elif kind == 7:
            put(conn, str(i), {"task_id": i, "op": "set", "fields": {"snoozed_until": "2026-11-27"}, "label": "later"}, f"t:{i}")
        else:
            put(conn, f"{i}:edit-context", {"task_id": i, "op": "set", "fields": {"context": "Staged words"}, "label": "text"}, None)
    view = json.loads(walk.row(conn, wid)["view_json"])
    still = views.still(conn, cfg, list(range(1, n + 1)), since=START, since_rev=view["tray_rev"])
    want = {i for i, v in still.items() if set(v["changed"]) & set(views.COMPARED)}
    got = {int(k[2:]) for k, v in _changed(conn, cfg, wid).items() if v}
    assert got == want and 15 < len(got) < n
    assert any(set(v["changed"]) - set(views.COMPARED) for v in still.values())    # fields outside COMPARED were written too


def test_a_snapshot_costs_the_same_whatever_the_sessions_walks_hold(conn, cfg):
    """Item 3's cost: the session's records are one statement, whatever the number of its walks and their Applies."""
    tasks(conn, 6)
    wid = begin(conn, cfg, "list", [f"t:{i}" for i in range(1, 7)], view={"tray_rev": 0})
    base = _count(conn, lambda: walk.snapshot(conn, cfg, TODAY, wid))
    for i in range(1, 6):
        o = _one(conn, cfg, i)
        decide(conn, cfg, o, f"t:{i}", "longterm")
        apply_all(conn, cfg)
        _stamp_last_batch(conn, f"2026-11-19T1{i}:00:00+00:00")
    assert len(walk.of_session(conn, 7)) == 6
    assert not any(_changed(conn, cfg, wid).values())
    assert _count(conn, lambda: walk.snapshot(conn, cfg, TODAY, wid)) == base == SNAPSHOT_STATEMENTS


# --- the assistant, stage 2A, Task 7's fix round: a session's own rows staged outside `decide` (walk.note_own) ----------

def test_note_own_records_rows_staged_outside_decide_without_a_move(conn, cfg):
    """`note_own`: rows the session staged on an item outside `decide` (the editor's keys, a due date) join the walk's own
    record at their tray revision, so `changed` stays False for the owner's own change while staged, and a row another place
    later writes under the same key reads changed; `rev` and `cursor_rev` stay (no move: a focus token never changes for
    it); a taken-back row leaves the record; the snapshot's cost is unchanged."""
    tasks(conn, 2)
    wid = begin(conn, cfg, "list", ["t:1", "t:2"], view={"name": "due", "tray_rev": tray.rev(conn)})
    before = walk.row(conn, wid)
    put(conn, "1:edit-hard", {"task_id": 1, "op": "set", "fields": {"hard": 1}, "label": "a firm date"}, None, origin="said")
    put(conn, "1:due", {"task_id": 1, "op": "set", "fields": {"due": "2026-11-20"}, "label": "due Fri Nov 20"}, None, origin="said")
    assert _changed(conn, cfg, wid)["t:1"] is True                                  # not noted: read as someone else's
    with pytest.raises(ValueError):                                                  # outside a write: refused, nothing written
        walk.note_own(conn, wid, "t:1", ["1:edit-hard", "1:due"])
    assert not conn.in_transaction and walk.row(conn, wid)["own_json"] is None
    from factotum.db import begin_write
    begin_write(conn)
    assert walk.note_own(conn, wid, "t:1", ["1:edit-hard", "1:due"]) is True
    conn.commit()
    after = walk.row(conn, wid)
    assert (after["rev"], after["cursor_rev"]) == (before["rev"], before["cursor_rev"])
    own = json.loads(after["own_json"])["t:1"]["rows"]
    assert set(own) == {"1:edit-hard", "1:due"} and own["1:due"][0] == tray.rev(conn)
    assert _changed(conn, cfg, wid)["t:1"] is False
    assert _count(conn, lambda: walk.snapshot(conn, cfg, TODAY, wid)) == SNAPSHOT_STATEMENTS
    put(conn, "1:due", {"task_id": 1, "op": "set", "fields": {"due": "2026-11-25"}, "label": "due Wed Nov 25"}, None)   # another device
    assert _changed(conn, cfg, wid)["t:1"] is True
    begin_write(conn)
    walk.note_own(conn, wid, "t:1", [], removed=["1:edit-hard", "1:due"])
    conn.commit()
    assert json.loads(walk.row(conn, wid)["own_json"])["t:1"]["rows"] == {}


def test_note_own_leaves_reviews_walk_and_an_ended_walk_alone(conn, cfg):
    tasks(conn, 2)
    review_pass.begin_or_resume(conn, cfg, TODAY, by="page · Desk")
    conn.commit()
    rid = review_pass.live(conn)["id"]
    put(conn, "1:edit-hard", {"task_id": 1, "op": "set", "fields": {"hard": 1}, "label": "a firm date"}, None, origin="said")
    from factotum.db import begin_write
    begin_write(conn)
    assert walk.note_own(conn, rid, "t:1", ["1:edit-hard"]) is False
    conn.commit()
    assert review_pass.live(conn)["own_json"] is None
    wid = begin(conn, cfg, "list", ["t:1", "t:2"])
    walk.end(conn, wid, "replaced", kind="list")
    conn.commit()
    begin_write(conn)
    assert walk.note_own(conn, wid, "t:1", ["1:edit-hard"]) is False and walk.note_own(conn, 9999, "t:1", []) is False
    conn.commit()
    assert walk.row(conn, wid)["own_json"] is None


# --- stepping (the assistant, stage 3, Task 1) ---------------------------------------------------------------------

def test_a_list_steps_once_asked_and_a_one_never(conn, cfg):
    """A list takes next, back, first and continue only while it steps, decides onward then, and has Review's "Items per
    sitting" as its checkpoint; a one never steps. Its snapshot says whether it steps."""
    assert S.LIST.moves({"stepping": 0}) == ("goto", "end") and S.LIST.moves({}) == ("goto", "end")
    assert S.LIST.moves({"stepping": 1}) == ("goto", "end", "next", "back", "first", "continue")
    assert S.LIST.steps_when({"stepping": 1}) is True and S.LIST.steps_when({"stepping": 0}) is False and S.ONE.steps_when is None
    assert S.LIST.cap(cfg) == review_pass._cap(cfg) and S.ONE.cap(cfg) is None and S.LIST.steps is False
    tasks(conn)
    lw = begin(conn, cfg, "list", ["t:1", "t:2", "t:3"])
    assert walk.snapshot(conn, cfg, TODAY, lw)["stepping"] is False
    walk.step(conn, cfg, TODAY, lw, by=BY)
    conn.commit()
    assert walk.snapshot(conn, cfg, TODAY, lw)["stepping"] is True
    assert walk.move(conn, cfg, TODAY, lw, "next", from_key="t:1", by=BY) == {"moved": True}
    conn.commit()
    assert decide(conn, cfg, lw, "t:2", "done")["advanced"] is True and walk.front(conn, lw) == "t:3"
    ow = begin(conn, cfg, "one", ["t:3"], sid=8)
    with pytest.raises(ValueError):
        walk.step(conn, cfg, TODAY, ow, by=BY)
    assert walk.row(conn, ow)["stepping"] == 0
