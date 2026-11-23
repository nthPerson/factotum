"""The parity proof for moving Review's pass onto the walk (the assistant, stage 1), written on 00c6c5a before the move.

The frozen copy of review_pass and its two tables are 00c6c5a's (tests/frozen/); the golden file (tests/golden/
review_walk.json) holds every answer of a fixed script made end to end on 00c6c5a: the page's routes, the seven review
tools as the connector and the skill, typed Review aloud turns, each step with the tables it left; the differential drives
the frozen pass on the old tables and today's pass on today's tables with the same seeded operations and compares every
answer, read and table. The helpers are in tests/review_parity.py. The frozen files and the golden file are never edited:
the golden file is recorded only on 00c6c5a (FACTOTUM_RECORD_GOLDEN=1, see `record_golden`)."""
import json
import os
import shutil
import subprocess
import sys
import textwrap

import pytest
from fastapi.testclient import TestClient

import factotum
from factotum import api, review_pass, tray
from factotum.aloud import assistant as A, session as S, turns as T
from factotum.db import connect, init_db

import review_parity as R
from review_parity import (BASE, D, FROZEN_PY, FROZEN_RAW_PY, FROZEN_SQL, RAW_READS, RAW_SOURCES, REQUIRED, frozen_raw, live_functions, tripwired, as_old, diff_run, frozen, golden_script, load_golden,
                           make_old_db, pass_tables, parity_world, parity_worlds, record_golden, strays)

ROOT = R.HERE.parent


def _git(*args) -> str | None:
    if shutil.which("git") is None:
        return None
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


# --- the frozen copies ------------------------------------------------------------------------------------------------

def test_the_frozen_copies_are_00c6c5a():
    py, db = _git("show", f"{BASE}:factotum/review_pass.py"), _git("show", f"{BASE}:factotum/db.py")
    if py is None or db is None:
        pytest.skip(f"git or {BASE} is not available here")
    head, rest = FROZEN_PY.read_text(encoding="utf-8").split("\n", 1)
    assert head.startswith("# Review's pass as it was at 00c6c5a") and "Frozen: never edited." in head
    assert rest == py
    assert FROZEN_SQL.read_text(encoding="utf-8") == "".join(db.splitlines(keepends=True)[169:195])
    assert FROZEN_SQL.read_text().startswith("CREATE TABLE IF NOT EXISTS review_passes") and FROZEN_SQL.read_text().rstrip().endswith(");")
    raw = FROZEN_RAW_PY.read_text(encoding="utf-8")
    assert raw.startswith("# The three reads of Review's pass tables outside review_pass, as they were at 00c6c5a") and "Frozen: never edited" in raw
    for mod, name in RAW_READS:
        src = _git("show", f"{BASE}:{RAW_SOURCES[mod]}")
        assert src is not None and _function(raw, name) == _function(src, name), name
    assert set(frozen_raw().FROZEN) == {n for _, n in RAW_READS}


def _function(src: str, name: str) -> str:
    """The text of the top-level `def name(` block of `src`, up to the next top-level line, trailing blank lines left out."""
    lines = src.splitlines(keepends=True)
    i = next(k for k, line in enumerate(lines) if line.startswith(f"def {name}("))
    j = i + 1
    while j < len(lines) and (not lines[j].strip() or lines[j][0] in " \t"):
        j += 1
    while not lines[j - 1].strip():
        j -= 1
    return "".join(lines[i:j])


def test_the_frozen_module_is_loaded_once_under_its_own_name_and_registers_nothing():
    """frozen() is one module object, `factotum.review_pass_00c6c5a`, whose relative imports reach today's package; loading
    it (in a fresh interpreter, before anything else loaded it) changes no name in any other loaded factotum module."""
    m = frozen()
    assert m is frozen() and m.__name__ == "factotum.review_pass_00c6c5a" and sys.modules[m.__name__] is m
    assert m is not review_pass and m.tray is tray and m.review_queue is sys.modules["factotum.review_queue"]
    assert m.NoPass is not review_pass.NoPass and m.Refused is review_pass.Refused
    code = textwrap.dedent("""
        import sys, json
        sys.path[:0] = ["tests", "."]
        import factotum.api, factotum.review_mcp, factotum.aloud.turns, factotum.aloud.assistant, factotum.mcp_server
        def names():
            return {n: {k: id(v) for k, v in vars(m).items()} for n, m in list(sys.modules.items()) if m and (n == "factotum" or n.startswith("factotum."))}
        before = names()
        import review_parity
        mid = names()
        review_parity.frozen()
        after = names()
        changed = [f"{n}.{k}" for n in mid for k in set(mid[n]) | set(after.get(n, {})) if mid[n].get(k) != after.get(n, {}).get(k)]
        print(json.dumps({"changed": changed, "new": sorted(set(after) - set(mid))}))
    """)
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, env=dict(os.environ, PYTHONPATH="."))
    assert r.returncode == 0, r.stderr[-2000:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out == {"changed": [], "new": ["factotum.review_pass_00c6c5a"]}


def test_as_old_points_every_caller_at_the_frozen_pass_and_puts_them_back(monkeypatch):
    real, old, raw = review_pass, frozen(), frozen_raw()
    RM = sys.modules["factotum.review_mcp"]
    callers = (api, RM, S, T, A)
    live = {n: sys.modules[m].__dict__[n] for m, n in RAW_READS}
    monkeypatch.setattr(T, "the_pass_by_another_name", real, raising=False)      # an alias under another name, a function's too
    monkeypatch.setattr(T, "live_by_another_name", real.live, raising=False)
    monkeypatch.setattr(RM, "arrived_by_another_name", live["_arrived"], raising=False)
    assert set(strays(real, raw=True)) >= {"factotum.aloud.turns.the_pass_by_another_name", "factotum.aloud.turns.live_by_another_name",
                                           "factotum.review_mcp.arrived_by_another_name", "factotum.review_mcp._arrived"}
    before = {m.__name__: dict(vars(m)) for m in R._factotum_modules()}
    with as_old(old):
        assert strays(real, raw=True) == []
        assert all(c.review_pass is old for c in callers) and factotum.review_pass is old and sys.modules["factotum.review_pass"] is old
        from factotum import review_pass as seen_by_tray              # what tray._after_apply's `from . import review_pass` reads
        assert seen_by_tray is old
        assert T.the_pass_by_another_name is old and T.live_by_another_name is old.live and RM.arrived_by_another_name is raw._arrived
        assert RM._waiting is raw._waiting and RM._arrived is raw._arrived and T.group_ids is raw.group_ids
    with pytest.raises(KeyError):                                       # restored exactly when the body raises too
        with as_old(old):
            raise KeyError("x")
    after = {m.__name__: dict(vars(m)) for m in R._factotum_modules()}
    assert {n: {k: id(v) for k, v in d.items()} for n, d in before.items()} == {n: {k: id(v) for k, v in after[n].items()} for n in before}
    assert all(c.review_pass is real for c in callers) and factotum.review_pass is real and sys.modules["factotum.review_pass"] is real
    assert RM._waiting is live["_waiting"] and RM._arrived is live["_arrived"] and T.group_ids is live["group_ids"]


def test_the_tripwire_trips_through_any_name_and_puts_every_function_back():
    fns = live_functions()
    assert review_pass.view in fns and all(f in fns for f in R.LIVE_RAW.values())
    codes = [f.__code__ for f in fns]
    R.TRIPPED.clear()
    with tripwired(fns):
        alias = review_pass.live
        with pytest.raises(AssertionError, match="was reached under as_old"):
            alias(None)
        with pytest.raises(AssertionError):
            T.group_ids(None, "g:x")
        assert R.TRIPPED == ["factotum.review_pass.live", "factotum.aloud.turns.group_ids"]
    assert [f.__code__ for f in fns] == codes
    R.TRIPPED.clear()


def test_old_tables_are_00c6c5a_s_and_pass_tables_reads_them(tmp_path):
    c = make_old_db(tmp_path / "old.db")
    assert c.execute("PRAGMA user_version").fetchone()[0] == 2
    have = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'index')")}
    assert {"review_passes", "review_pass_items", "idx_review_pass_live"} <= have and not {"walks", "walk_items", "idx_walk_live"} & have
    assert pass_tables(c) == {"passes": [], "items": []}


# --- the golden recording --------------------------------------------------------------------------------------------

def test_review_walk_answers_as_recorded_at_00c6c5a(tmp_path, cfg, monkeypatch):
    if os.environ.get("FACTOTUM_RECORD_GOLDEN") == "1":
        with monkeypatch.context() as mp:
            record_golden(tmp_path, cfg, mp)
    steps, _ = golden_script(tmp_path, cfg, monkeypatch)
    golden = load_golden()                                             # header first: recorded_at == "00c6c5a"
    assert golden["recorded_at"] == R.GOLDEN_TREE
    assert len(steps) == golden["steps"] == len(golden["lines"])
    for got, want in zip(steps, golden["lines"]):
        got = json.loads(R.dump_step(got))                             # as the file holds it (tuples are lists)
        assert got == want, f"step {want['n']} {want['call']}"         # the first difference, by step


def test_the_golden_script_covers_every_move_option_tool_and_turn(tmp_path, cfg, monkeypatch):
    assert REQUIRED <= golden_script(tmp_path, cfg, monkeypatch)[1]


def test_the_golden_script_on_the_frozen_pass_and_old_tables_answers_as_recorded_and_never_reaches_the_live_module(tmp_path, cfg, monkeypatch):
    """The proof that `as_old` misses no caller: the whole script run with every caller pointed at the frozen pass, on a
    database as 00c6c5a left it, answers exactly as the golden file, while every function of the module `factotum.review_pass`
    trips when called, and the frozen pass is reached from the page's routes, the review tools, Review aloud's session and
    turns, and the tray's Apply."""
    old, raw = frozen(), frozen_raw()
    reached, raw_reached = set(), set()
    R.TRIPPED.clear()
    with monkeypatch.context() as mp:
        for name, fn in list(vars(old).items()):
            if callable(fn) and getattr(fn, "__module__", None) == old.__name__ and not isinstance(fn, type):
                def counted(*a, __fn=fn, **k):
                    reached.add(sys._getframe(1).f_globals.get("__name__"))
                    return __fn(*a, **k)
                mp.setattr(old, name, counted)
        for name in raw.FROZEN:
            def counted_raw(*a, __fn=getattr(raw, name), __n=name, **k):
                raw_reached.add(__n)
                return __fn(*a, **k)
            mp.setattr(raw, name, counted_raw)
        with tripwired(live_functions()):                               # the live pass, factotum.walk once it exists, the live raw reads
            steps, labels = golden_script(tmp_path, cfg, mp, old=True)
    assert R.TRIPPED == []
    assert {"factotum.api", "factotum.review_mcp", "factotum.aloud.session", "factotum.aloud.turns", "factotum.tray"} <= reached
    assert raw_reached == set(raw.FROZEN)
    golden = load_golden()
    assert len(steps) == golden["steps"] and REQUIRED <= labels
    for got, want in zip(steps, golden["lines"]):
        assert json.loads(R.dump_step(got)) == want, f"step {want['n']} {want['call']}"


def test_the_parity_world_holds_no_timed_later_of_its_day(conn, cfg):
    parity_world(conn, cfg)
    assert not [r for r in conn.execute("SELECT snoozed_until FROM tasks") if r[0] and "T" in r[0] and r[0][:10] == D.isoformat()]


# --- the differential ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("seed", range(int(os.environ.get("FACTOTUM_PARITY_SEEDS", "12"))))
def test_the_walk_answers_as_the_frozen_pass(seed, cfg, tmp_path):
    assert diff_run(seed, cfg, tmp_path) == []


READS = ("view", "now", "now_more", "entry", "front_seen")


def _count(w, what: str) -> int:
    n = [0]
    w.conn.set_trace_callback(lambda s: n.__setitem__(0, n[0] + 1))
    try:
        with w.on():
            m = w.mod
            if what == "view":
                m.view(w.conn, w.cfg, w.today)
            elif what == "now":
                m.now(w.conn)
            elif what == "now_more":
                m.now_more(w.conn)
            elif what == "entry":
                v = m.view(w.conn, w.cfg, w.today)
                n[0] = 0
                m.entry(w.conn, w.cfg, w.today, (v or {}).get("cursor_key") or "t:1")
            else:
                T.front_seen(w.conn, w.cfg, w.today)
    finally:
        w.conn.set_trace_callback(None)
        w.conn.rollback()
    return n[0]


def test_a_read_runs_no_more_statements_than_the_frozen_pass(cfg, tmp_path):
    with parity_worlds(cfg, tmp_path, 3) as (old, new, run):
        for i in range(10):
            run(i)
        assert old.mod.live(old.conn) is not None
        for what in READS:
            o, n = _count(old, what), _count(new, what)
            assert 0 < n <= o, f"{what}: {n} statements, the frozen pass ran {o}"


def test_a_read_never_writes(cfg, tmp_path):
    p = tmp_path / "r.db"
    c = connect(p)
    init_db(c)
    pcfg = R.parity_cfg(cfg)
    parity_world(c, pcfg)
    review_pass.begin_or_resume(c, pcfg, D, by="page · Desk")
    c.commit()
    c.close()
    ro = connect(p)
    ro.execute("PRAGMA query_only = ON")
    with pytest.MonkeyPatch.context() as mp:
        R.freeze(mp, {"d": D})
        assert review_pass.view(ro, pcfg, D)["cursor_key"] == "t:2"
        assert review_pass.now(ro)["cursor_key"] == "t:2" and set(review_pass.now_more(ro)) == {"speaking_at", "last_apply"}
        assert review_pass.entry(ro, pcfg, D, "g:rec:of_aaa")["kind"] == "group" and review_pass.live(ro)["day"] == D.isoformat()
        assert T.front_seen(ro, pcfg, D) == "t:2"
        client = TestClient(api.create_app(pcfg, db_path=str(p)))
        client.app.state.conn.execute("PRAGMA query_only = ON")
        for url in ("/api/review/pass", "/api/review/pass/now", "/api/review", "/api/review/count"):
            r = client.get(url)
            assert r.status_code == 200, (url, r.text[:300])
        assert client.get("/api/review/pass").json()["pass"]["cursor_key"] == "t:2"
    ro.close()


def test_a_lost_compare_and_set_is_refused_alike_and_says_so(cfg, tmp_path):
    """Another device's write lands between a write's read of the pass and its save (LoseRace): Next and Back move nothing
    (`moved: false`), a decision and a regroup are refused as stale with the same words, in both worlds, and the tables
    and every read stay alike."""
    with parity_worlds(cfg, tmp_path, 5) as (old, new, run):
        run(0, {"op": "begin", "fresh": False, "by": "page · Desk"})
        i = 1
        for inner in ({"op": "move", "to": "next", "by": "page · Desk", "pass": "live", "from": "t:2"},
                      {"op": "decide", "key": "t:2", "option": "keep", "args": {}, "note": None, "origin": "page", "by": "page · Desk"},
                      {"op": "move", "to": "next", "by": "page · Desk", "pass": "live", "from": "t:2"},
                      {"op": "move", "to": "back", "by": "page · Desk", "pass": "live", "from": "t:7"},
                      {"op": "decide", "key": "g:rec:of_aaa", "option": "keep_all", "args": {}, "note": None, "origin": "page", "by": "page · Desk"},
                      {"op": "regroup", "key": "g:rec:of_aaa", "how": "take_out", "task_id": 6, "by": "page · Desk"}):
            op, got = run(i, {"op": "race", "inner": inner})
            i += 1
            assert R._diff(R.norm(got[0]), R.norm(got[1])) == [] and R._diff(got[0], got[1]) == [], inner
            status, (bumped, (st, val)) = got[0]["result"]
            assert status == "race" and bumped is True, inner
            if inner["op"] == "move":
                assert st == "ok" and val["moved"] is False and val["why"] == "moved", val
            else:
                assert st == "error" and val == ["stale", "the review moved meanwhile; read it again"], val
            run(i, inner)                                               # the same write without the race lands
            i += 1


def test_a_returned_pass_row_is_compared_on_the_old_columns_only():
    """A pass row a function returns (`live`) is compared under OLD_PASS_COLS: a column the new table adds is not a
    difference; an old column changed or missing is. The same for an item row, `walk_id` read as `pass_id`."""
    old = {c: i for i, c in enumerate(R.OLD_PASS_COLS)}
    wider = dict(old, kind="review", session_id=None, parent_id=None, view_json=None, stepping=0, cursor_rev=3)
    assert R._diff(R.pass_row(old), R.pass_row(wider)) == []
    changed = dict(wider, rev=99)
    missing = {k: v for k, v in wider.items() if k != "drivers_json"}
    assert R._diff(R.pass_row(old), R.pass_row(changed)) == [".rev: old 8 new 99"]
    assert R._diff(R.pass_row(old), R.pass_row(missing)) == ['.drivers_json: old 11 new "<missing>"']
    item = {c: i for i, c in enumerate(R.OLD_ITEM_COLS)}
    walk_item = dict({("walk_id" if k == "pass_id" else k): v for k, v in item.items()}, read_at=None)
    assert R._diff(R.item_row(item), R.item_row(walk_item)) == []
    assert R._diff(R.item_row(item), R.item_row(dict(walk_item, pos=0.5))) != []
    assert R._diff(R.item_row(item), R.item_row({k: v for k, v in walk_item.items() if k != "walk_id"})) != []
    assert R.pass_row(None) is None and R.item_row(None) is None
