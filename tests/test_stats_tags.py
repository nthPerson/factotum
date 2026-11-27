"""Task stats 1b, Task 4: the figures of tags (factotum/stats.py) on the tagged world of tests/tags_world.py, which
`tests/stats_world.py`'s world carries untouched underneath. Every count is worked by hand from tags_world's docstring and
written beside its assertion. The two guards: an untagged task is never counted as tagged, and with no tags every figure is
as it was (the engine before this task, read from git, computes the same)."""
import importlib.util
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

import stats_world as W
import tags_world as TW
from factotum import definitions as D, stats

ROOT = Path(__file__).resolve().parent.parent
TODAY = W.TODAY
MONTH = {"period": "this_month"}
OLD_PANELS = ("flow", "follow", "where", "multi", "sources", "days", "rhythm", "people", "claude", "estimates", "curio")
# the 32 counted tasks closed (finished or dropped) in November to the 26th: stats_world's 29 finished less the 7 added is 22,
# and its 3 drops (m_bike, m_drop, p_notreal); with the 7 M tasks: 29 finished and 3 dropped, Flow's own two counts
CLOSED = 32


@pytest.fixture
def tcfg(cfg):
    return TW.tag_cfg(cfg)


@pytest.fixture
def world(conn, tcfg):
    return TW.build(conn, tcfg)


def run(conn, cfg, **params):
    return stats.run(conn, cfg, dict(MONTH, **params), TODAY)


def ids_of(world, *keys):
    return {world[k] for k in keys}


def test_an_untagged_task_is_never_counted_as_tagged(conn, tcfg, world):
    """ADVERSARIAL. m_xs2's tagging batch was undone by an older build (its rows are left, its batch marked); m_xs1's type is
    set and empty; m_report's only skill, gone_skill, is in no list; every task not named in tags_world is untagged. None of
    them is under a key of the list; "(untagged)" holds exactly the tasks whose list was never set; `tagged.n` leaves them out."""
    rec = stats.read(conn, tcfg)
    assert any(r["task_id"] == world["m_xs2"] for r in rec.tags) is False          # its rows are not live: their batch is undone
    assert conn.execute("SELECT count(*) FROM task_tags WHERE task_id = ?", (world["m_xs2"],)).fetchone()[0] == 3   # yet they are there
    fx = stats.facts(rec, tcfg, TODAY)
    assert fx[world["m_xs2"]]["tags"] == {"type": None, "skill": None, "signal": None}
    assert fx[world["m_xs1"]]["tags"]["type"] == () and fx[world["m_report"]]["tags"]["skill"] == ()
    typed = {tid for tid, f in fx.items() if f["tags"]["type"] is not None}
    # the thirteen of the docstring with a type set (m_xs2 not among them)
    assert typed == ids_of(world, "k1", "k2", "k3", "k4", "k5", "k_build", "k_write", "m_report", "m_bike", "m_drop", "m_move", "m_xs1", "p_firm")
    for split in ("type", "skill", "signal"):
        for tid, f in fx.items():
            keys = stats._keys(f, split)
            assert (keys == ["(untagged)"]) == (f["tags"][split] is None), (tid, split)
            assert "gone_skill" not in keys and "old_skill" not in keys and "deliverable" not in keys
    k = run(conn, tcfg)["panels"]["kinds"]
    assert k["tagged"] == {"n": 13, "of": CLOSED}                                   # the thirteen are all closed in November
    assert sum(t["finished"] + t["dropped"] for t in k["types"]) == 13              # each typed task under one key, none untagged
    # a flow split by type: "(untagged)" is the finished tasks with no type set, 29 less the 11 typed and finished
    flow = run(conn, tcfg, split="type")["panels"]["flow"]
    rows = {r["key"]: r for r in flow["split_rows"]}
    assert flow["figures"]["finished"] == 29 and rows["(untagged)"]["finished"] == 29 - 11
    assert rows["(none)"]["finished"] == 1 and sum(r["finished"] for r in rows.values()) == 29      # one key a task: rows add up


def test_the_kinds_panel(conn, tcfg, world):
    r = run(conn, tcfg)
    k = r["panels"]["kinds"]
    flow = r["panels"]["flow"]["figures"]
    assert k["tagged"]["of"] == flow["finished"] + flow["dropped"] == CLOSED       # the same population as Flow's two counts
    assert k["base"] == 11            # the 13 typed less the 2 dropped (m_bike, m_drop)
    assert k["named"] == 10           # less m_xs1, whose type is set and empty
    assert [(t["key"], t["finished"], t["dropped"]) for t in k["types"]] == [
        ("building", 7, 0),           # k1..k5, k_build, and p_firm: the owner's later edit (building) wins over the run's writing
        ("writing", 3, 0),            # k_write, m_report, m_move
        ("(none)", 1, 0),             # m_xs1
        ("leading", 0, 2)]            # m_bike, m_drop
    assert [t["share_tasks"] for t in k["types"]] == [64, 27, 9, 0]               # 7, 3, 1 and 0 of 11, whole percents
    assert k["types"][0]["share_effort"] > k["types"][1]["share_effort"] and k["effort_base"] == 11
    # skills: 8 closed tasks have the list set (k1..k5, k_build, k_write, m_report); python k1 k2 k3, sql k1, Statistics
    # (new_skill) k_write through the retired old_skill; m_report's gone_skill is in no list
    assert k["skill_tagged"] == {"n": 8, "of": CLOSED}
    assert [(s["key"], s["finished"], s["first"], s["last"], s["projects"]) for s in k["skills"]] == [
        ("python", 3, "2026-11-20", "2026-11-20", ["Project C"]), ("new_skill", 1, "2026-11-21", "2026-11-21", ["Project A"]),
        ("sql", 1, "2026-11-20", "2026-11-20", ["Project C"])]
    assert all(s["share_effort"] is None for s in k["skills"])                      # 8 tasks in the hours, under the floor of ten
    assert k["grid"] == {"projects": ["Project C", "Project A"],
                         "rows": [{"key": "python", "cells": {"Project C": 3}}, {"key": "new_skill", "cells": {"Project A": 1}},
                                  {"key": "sql", "cells": {"Project C": 1}}]}
    assert "several_each" in k["notes"]                                             # k1 has two skills
    assert r["tag_names"]["type"]["building"] == "Building things" and r["tags_set"] == {"type": True, "skill": True, "signal": True}


def test_the_signals_panel(conn, tcfg, world):
    s = run(conn, tcfg)["panels"]["signals"]
    assert s["tagged"] == {"n": 8, "of": CLOSED} and s["base"] == 8                # k1..k5, k_build, k_write, m_report; all finished
    rows = {r["key"]: (r["kind"], r["finished"]) for r in s["rows"]}
    assert [r["key"] for r in s["rows"]][:2] == ["decided", "led_others"]          # model-read first, most finished first
    assert rows["decided"] == ("model", 2) and rows["led_others"] == ("model", 1)  # k1 k2; k_build
    assert "deliverable" not in rows                                                # never a row of its own
    assert rows["c_delivered"] == ("counted", 2)                                    # k3 and m_report: deliverable and finished
    assert rows["c_own"] == ("counted", 8) and rows["c_by_hand"] == ("counted", 8)  # all eight made by hand, undated: his own
    assert rows["c_outside"] == rows["c_waiting"] == rows["c_step"] == rows["c_short"] == ("counted", 0)
    assert [r["key"] for r in s["rows"]][2:] == list(stats.COUNTED_SIGNALS)
    # lead_share: ten finished tasks with a type in the hours (the 11 typed and finished less m_xs1, type empty), none leading,
    # teaching, presenting or planning: a share of 0
    assert s["lead_base"] == 10 and s["lead_share"] == 0
    assert "several_each" in s["notes"]
    # the counted signals of the record, task by task
    fx = stats.facts(stats.read(conn, tcfg), tcfg, TODAY)
    assert set(fx[world["m_step1"]]["counted_signals"]) >= {"c_step", "c_by_hand"}  # a step made 11-04, done 11-10
    assert "c_outside" in fx[world["c_on"]]["counted_signals"] and "c_waiting" in fx[world["p_keep"]]["counted_signals"]
    assert "c_delivered" not in fx[world["k1"]]["counted_signals"]                  # k1 is no deliverable


def test_the_three_splits_on_the_four_panels(conn, tcfg, world):
    for split in ("type", "skill", "signal"):
        out = run(conn, tcfg, split=split)["panels"]
        for p in ("flow", "follow", "days"):
            assert out[p]["split_rows"] is not None and "tags_missing" not in out[p]["notes"], (split, p)
        assert ("several_each" in out["flow"]["notes"]) == (split == "skill"), split      # only k1 counts under two keys
    flow = {r["key"]: r["finished"] for r in run(conn, tcfg, split="skill")["panels"]["flow"]["split_rows"]}
    # k1 is under python and sql both; "(none)" is k4, k5, k_build, m_report; the rest of the 29 finished are untagged
    assert flow == {"python": 3, "sql": 1, "new_skill": 1, "(none)": 4, "(untagged)": 29 - 8}
    where = {r["key"]: r["tasks"] for r in run(conn, tcfg, split="skill")["panels"]["where"]["rows"]}
    assert where["python"] == 3 and where["sql"] == 1
    sig = {r["key"]: r["finished"] for r in run(conn, tcfg, split="signal")["panels"]["flow"]["split_rows"]}
    # deliverable is no key: k3 and m_report (deliverable only), k4, k5, k_write (set and empty) are "(none)"
    assert sig == {"decided": 2, "led_others": 1, "(none)": 5, "(untagged)": 29 - 8}


def test_a_retired_key_counts_under_its_replacement(conn, tcfg, world):
    k = run(conn, tcfg)["panels"]["kinds"]
    assert {s["key"] for s in k["skills"]} == {"python", "sql", "new_skill"}       # k_write wrote old_skill
    # without the retirement and with old_skill in his list again, the same row counts under old_skill
    c = TW.tag_cfg(tcfg)
    c["taxonomy"]["retired_tags"] = {}
    c["taxonomy"]["skills"].append({"key": "old_skill", "name": "Old statistics"})
    k2 = run(conn, c)["panels"]["kinds"]
    assert {s["key"] for s in k2["skills"]} == {"python", "sql", "old_skill"}


def test_the_kind_cell_moves_only_its_kind(conn, tcfg, world):
    assert D.STATS_VERSION == 4                                                     # 4: the effort estimate pools by size within a kind
    rec = stats.read(conn, tcfg)
    fx = stats.facts(rec, tcfg, TODAY)
    x = stats._Ctx(rec, fx, tcfg, stats.normalise(MONTH, TODAY, tcfg), TODAY)
    interval, by_size, floor = stats._estimator(x)
    k = D.pool_k(tcfg)
    answers = lambda keys: [(fx[world[n]]["answer"]["lo"], fx[world[n]]["answer"]["hi"]) for n in keys]   # noqa: E731
    # M rests on seven answers (m_ontime, m_move, k1..k5), at the floor of five, pooled toward M's starting value
    assert len(by_size["M"]) == 7 and floor == 5
    size_m = D.pooled(answers(("m_ontime", "m_move", "k1", "k2", "k3", "k4", "k5")), D.start_interval("M", tcfg), k)
    # k_build (M, building, Project A): the kind cell (M, building) holds the five answers of k1..k5, pooled toward M
    kind_m = D.pooled(answers(("k1", "k2", "k3", "k4", "k5")), size_m, k)
    assert interval(fx[world["k_build"]]) == (kind_m[0], kind_m[1], "pooled") and kind_m != size_m
    # k_write (M, writing, Project A): no kind cell at the floor and its project cell (M, Project A) holds one answer: the size
    assert interval(fx[world["k_write"]]) == (size_m[0], size_m[1], "pooled")
    # with its tags cleared, k_build is as k_write: the kind cell moved only its kind
    bare = {tid: dict(f, tags={"type": None, "skill": None, "signal": None}) for tid, f in fx.items()}
    interval0, _, _ = stats._estimator(stats._Ctx(rec, bare, tcfg, stats.normalise(MONTH, TODAY, tcfg), TODAY))
    assert interval0(bare[world["k_build"]]) == interval(fx[world["k_write"]])
    for tid, f in fx.items():                                                       # every task not of the kind with a cell: as before
        if f["finished"] and not (f["tags"]["type"] == ("building",) and f["size"] == "M"):
            assert interval(f) == interval0(bare[tid]), tid


def test_with_no_tags_the_new_panels_say_tags_missing(conn, cfg):
    W.build(conn, cfg)                                                              # stats_world holds no tag
    out = stats.run(conn, cfg, MONTH, TODAY)
    assert out["tags_set"] == {"type": False, "skill": False, "signal": False}
    for p in ("kinds", "signals"):
        assert out["panels"][p]["notes"] == ["tags_missing"], p
    assert out["panels"]["kinds"]["types"] == out["panels"]["kinds"]["skills"] == [] and out["panels"]["signals"]["rows"] == []
    for split in ("type", "skill", "signal"):
        o = stats.run(conn, cfg, dict(MONTH, split=split), TODAY)
        for p in stats.SPLIT_PANELS:
            assert "tags_missing" in o["panels"][p]["notes"], (split, p)
            assert p == "where" or o["panels"][p]["split_rows"] is None, (split, p)   # nothing is split by a list no task has


def _engine_before():
    """factotum/stats.py as Task 1 left it (90459b8), loaded beside today's."""
    src = subprocess.run(["git", "show", "90459b8:factotum/stats.py"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    name = "factotum._stats_before_1b"
    spec = importlib.util.spec_from_loader(name, loader=None)
    mod = importlib.util.module_from_spec(spec)
    mod.__package__ = "factotum"
    sys.modules[name] = mod
    exec(compile(src, "stats_before_1b.py", "exec"), mod.__dict__)
    return mod


def test_with_no_tags_every_figure_is_as_before(conn, cfg):
    W.build(conn, cfg)
    old = _engine_before()
    for p in ({}, {"period": "all"}, {"period": "last_week"}, {"compare": True}, {"split": "project"}, {"split": "area"},
              {"split": "source", "compare": True}, {"split": "type"}, {"split": "skill"}, {"split": "signal"},
              {"period": "custom", "from": "2026-11-03", "to": "2026-11-09", "split": "project"}):
        a = old.run(conn, cfg, dict(MONTH, **p), TODAY)
        b = stats.run(conn, cfg, dict(MONTH, **p), TODAY)
        assert a["params"]["split"] == b["params"]["split"] and a["range"] == b["range"] and a["coverage"] == b["coverage"], p
        for name in OLD_PANELS:
            assert a["panels"][name] == b["panels"][name], (p, name)


def test_short_notice_is_only_a_commitment(conn, cfg):
    """Fix round 1: "On short notice" is a dated COMMITMENT finished on time, due at most two days after he learned of it
    (§4.6); a date he only heard (§4.1) is none, however it ended."""
    W._act(conn, cfg, [{"op": "keep", "task_id": W._task(conn, 900, "Old row", source="Manual", created_at=W.at("2026-11-01"))}],
           "ui", "2026-11-01")                                                      # the first batch: the history starts
    own = W._act(conn, cfg, [{"op": "create", "fields": {"name": "Send the form", "due": "2026-11-12", "hard": 1}}], "ui",
                 "2026-11-10")["created"][0]                                        # made by hand on 11-10, due 11-12, firm
    heard = W._task(conn, 5000, "Book the hall", source="Plaud", due="2026-11-12", hard=1, created_at=W.at("2026-11-10"),
                    source_key="plaud:r:5000")                                      # from a recording, never taken on
    for tid in (own, heard):
        W._act(conn, cfg, [{"op": "done", "task_id": tid}], "ui", "2026-11-12")     # both closed on the due day
    fx = stats.facts(stats.read(conn, cfg), cfg, TODAY)
    assert (fx[own]["commitment"], fx[own]["outcome"]) == ("own", "on_time") and "c_short" in fx[own]["counted_signals"]
    assert (fx[heard]["commitment"], fx[heard]["outcome"]) == ("heard", "on_time") and "c_short" not in fx[heard]["counted_signals"]


def test_the_tool_cuts_skills_and_split_rows_to_its_budget(conn, tcfg, world, monkeypatch):
    """Fix round 1: with thirty skills and a split by skill, `tasks_stats` comes back under the budget, the cut counted, the
    figures and the panel heads whole (made-up rows on the tagged world's own result)."""
    from factotum import mcp_server
    real = stats.run(conn, tcfg, {"period": "all", "split": "skill"}, TODAY)
    p = real["panels"]
    sk, flow_row, follow_row, days_row = p["kinds"]["skills"][0], p["flow"]["split_rows"][0], p["follow"]["split_rows"][0], \
        p["days"]["split_rows"][0]
    keys = [f"made_up_skill_{i:02d}" for i in range(30)]
    p["kinds"]["skills"] = [dict(sk, key=k) for k in keys]
    p["kinds"]["grid"]["rows"] = [{"key": k, "cells": {f"Project {j}": j for j in range(1, 6)}} for k in keys]
    for name, row in (("flow", flow_row), ("follow", follow_row), ("days", days_row)):
        p[name]["split_rows"] = [dict(row, key=k) for k in keys]
    p["where"]["rows"] = [{"key": k, "share": 3, "tasks": 1, "large": 0} for k in keys] * 4      # the fix pass: Where it went by skill grows too
    full = len(__import__("json").dumps(real, ensure_ascii=False, default=str))
    assert full > mcp_server.TOOL_BUDGET                                             # it would never have reached Claude
    monkeypatch.setattr(mcp_server._stats, "run", lambda *a, **k: __import__("copy").deepcopy(real))
    out = mcp_server.stats_answer(conn, tcfg, {"period": "all", "split": "skill"}, TODAY)
    assert len(__import__("json").dumps(out, ensure_ascii=False, default=str)) <= mcp_server.TOOL_BUDGET
    left = {path: len(mcp_server._stats_list(out, path) or []) for path in mcp_server.STATS_LISTS}
    before = {path: len(mcp_server._stats_list(real, path) or []) for path in mcp_server.STATS_LISTS}
    assert out["cut"] > 0 and out["cut"] == sum(before.values()) - sum(left.values())
    assert left[("follow", "split_rows")] < 30                                       # the longest rows go first, from the end
    assert left[("where", "rows")] < 120                                             # STATS_LISTS holds ("where", "rows") (the fix pass)
    assert out["panels"]["follow"]["split_rows"] == real["panels"]["follow"]["split_rows"][:left[("follow", "split_rows")]]
    assert out["panels"]["flow"]["figures"] == real["panels"]["flow"]["figures"] and out["panels"]["kinds"]["base"] == p["kinds"]["base"]


def test_tags_move_no_live_figure_but_the_estimate(conn, tcfg):
    """Task 1 review's addition: a `tags` change is no task touched (People) and no proposal (What Claude proposed). The world
    before its tags and after them: every 1s panel but Where it went (the kind cell, on purpose) is as it was, in November
    and on 11-23, the day the run tagged thirteen tasks (m_move among them, owed to Person A, otherwise untouched that day)."""
    ids = W.build(conn, tcfg)
    TW.extend(conn, tcfg, ids)
    spans = (MONTH, {"period": "custom", "from": "2026-11-23", "to": "2026-11-23"}, {"period": "custom", "from": "2026-11-24", "to": "2026-11-24"})
    before = [stats.run(conn, tcfg, p, TODAY) for p in spans]
    TW.plant(conn, ids)
    after = [stats.run(conn, tcfg, p, TODAY) for p in spans]
    for p, a, b in zip(spans, before, after):
        for name in OLD_PANELS:
            if name != "where":
                assert a["panels"][name] == b["panels"][name], (p, name)
    day = after[1]["panels"]
    assert day["people"]["owe"] == 0 and day["people"]["owed"]["tasks"] == 0         # m_move's tag is not "touched"
    assert "tagging" not in day["claude"]["changes_by"] and day["claude"]["changes_by"] == {}
    # on 11-24 only the lifecycle's fade of m_fade (three changes) counts: the owner's tag edit is not his hand's change
    assert after[2]["panels"]["claude"]["changes_by"] == {"automation": 3}
