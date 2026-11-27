"""Task stats 1s, Task 2: the engine (factotum/stats.py) on the made-up world of tests/stats_world.py. Every expected figure is
counted by hand from the world's docstring; the comment beside it names the tasks."""
import json
import math
import re
import sqlite3
from datetime import date
from pathlib import Path

import pytest

import stats_world as W
from factotum import batches, definitions, stats
from factotum.db import upsert_task

MONTH = {"period": "this_month"}


@pytest.fixture
def world(conn, cfg):
    return W.build(conn, cfg)


def panel(conn, cfg, name, **params):
    return stats.run(conn, cfg, dict(MONTH, panels=[name], **params), W.TODAY)["panels"][name]


def _canvas_item(conn, cfg, tid, due, done_day):
    """One more Canvas item handed in and closed by the sweep on its due day."""
    upsert_task(conn, dict(id=tid, name=f"Quiz {tid}", source="Canvas", project=W.CANVAS, due=due, hard=1, status="open", mentions=1,
                           created_at=W.at("2026-11-02"), edited_at=W.at("2026-11-02"), source_key=f"canvas:assignment:{tid}"))
    conn.execute("INSERT INTO canvas_states (task_id, state, submitted, seen_at) VALUES (?, 'submitted', 1, ?)", (tid, W.at(done_day)))
    conn.commit()
    W._act(conn, cfg, [{"op": "done", "task_id": tid}], "canvas", done_day)


def test_flow_counts_each_close_once(conn, cfg, world):
    p = panel(conn, cfg, "flow")
    f = p["figures"]
    # came: the 41 counted tasks made in November (51 less the 8 imported, p_dup merged away and m_undo taken back)
    assert (f["came"], f["finished"], f["dropped"], f["let_go"], f["open_now"]) == (41, 22, 3, 2, 13)
    assert f["overdue"] == 3                                  # p_heard, p_later, c_open (m_past's row now says 11-30)
    # the changeover closes (imp_change_done, imp_change_drop) and the two sorted by the import are marks, never in a week
    assert p["marks"] == {"import_sorted": 2, "changeover": 2, "day": "2026-11-01"}
    assert "changeover" in p["notes"] and "import_sorted" in p["notes"]
    assert sum(w["finished"] for w in p["weeks"]) == 22 and sum(w["dropped"] for w in p["weeks"]) == 3
    assert [w["start"] for w in p["weeks"]] == ["2026-10-26", "2026-11-02", "2026-11-09", "2026-11-16", "2026-11-23"]
    assert [w["part"] for w in p["weeks"]] == [True, False, False, False, True]
    # m_reopen was done on 11-06, reopened, done again on 11-12: counted once, in the week of its last close (11-09), so the
    # week of 11-02 holds m_report alone; 11-09: c_on, m_step1, m_xs1, m_xs2, m_reopen, c_within, p_large1, m_large2, m_tstep2
    assert [w["finished"] for w in p["weeks"]] == [0, 1, 9, 11, 1]
    fx = stats.facts(stats.read(conn, cfg), cfg, W.TODAY)
    assert not fx[world["p_dup"]]["counted"] and not fx[world["m_undo"]]["counted"]
    assert not fx[world["p_dup"]]["dropped"] and fx[world["m_reopen"]]["close_day"] == date(2026, 11, 12)
    # all time: the changeover closes count in the totals (imp_done, imp_canvas, imp_change_done finished; imp_drop, imp_change_drop dropped)
    a = panel(conn, cfg, "flow", period="all")["figures"]
    assert (a["finished"], a["dropped"]) == (25, 5) and a["open_start"] is None


def test_open_at_the_start_is_exact_only_from_a_snapshot(conn, cfg, world):
    p = panel(conn, cfg, "flow", split="project")
    assert p["figures"]["open_start"] == {"n": 5, "day": "2026-10-31", "exact": False} and "approximate" in p["notes"]
    conn.execute("INSERT INTO stats_days (day, taken_at, defs_version, zone, config_fp, config_json) VALUES ('2026-10-31', ?, 2, 'x', 'x', '{}')",
                 (W.at("2026-10-31"),))
    conn.execute("INSERT INTO stats_day_counts (day, scope_kind, scope, counts_json) VALUES ('2026-10-31', 'all', 'all', ?)", (json.dumps({"open": 7}),))
    conn.execute("INSERT INTO stats_day_counts (day, scope_kind, scope, counts_json) VALUES ('2026-10-31', 'project', 'Project A', ?)",
                 (json.dumps({"open": 3}),))
    conn.commit()
    p = panel(conn, cfg, "flow", split="project")
    assert p["figures"]["open_start"] == {"n": 7, "day": "2026-10-31", "exact": True} and "approximate" not in p["notes"]
    rows = {r["key"]: r["open_start"] for r in p["split_rows"]}
    assert rows["Project A"] == {"n": 3, "day": "2026-10-31", "exact": True}
    assert rows["Project B"] == {"n": 0, "day": "2026-10-31", "exact": True}      # the day exists, its row does not: zero


def test_follow_through_is_two_figures(conn, cfg, world):
    p = panel(conn, cfg, "follow")
    o, w = p["outside"], p["own"]
    # outside: c_on on time, c_within, c_late (5 days), c_zero missed, c_excused set aside, c_nostate how unknown, c_open overdue
    assert (o["came"], o["on_time"], o["within_day"], o["late"], o["missed"], o["aside"], o["done_how_unknown"], o["open_overdue"]) == (7, 1, 1, 1, 1, 1, 1, 1)
    assert (o["resolved"], o["late_days_max"], o["pct"], o["since"]) == (5, 5, None, None)
    # his own: p_firm and m_ontime on time, p_keep within a day (a Keep), m_move late 3, m_drop set aside, m_lapse lapsed, m_past overdue
    assert (w["came"], w["on_time"], w["within_day"], w["late"], w["aside"], w["lapsed"], w["open_overdue"]) == (7, 2, 1, 1, 1, 1, 1)
    assert (w["resolved"], w["late_days_max"], w["pct"], w["since"]) == (6, 3, None, "2026-11-01")
    assert p["base"] is None and p["notes"] == []                    # each class carries its own notes
    assert o["notes"] == ["how_unknown", "below_floor"] and w["notes"] == ["below_floor"]
    assert (o["open"], w["open"]) == (1, 1)
    assert p["moved"] == {"ahead": 1, "after": 1}            # m_move moved ahead of time; m_past moved after it passed
    assert p["heard"] == 2                                   # p_heard never touched; p_later only set aside for later
    assert p["undated"] == {"done": 13, "dropped": 1, "let_go": 1, "open": 5}
    assert p["why"] == {"not_needed": 0, "someone_else": 0, "no_time": 1, "decided_against": 0, "not_real": 1, "unsure": 0, "unanswered": 1}
    for i, day in enumerate(("2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06", "2026-11-07", "2026-11-08", "2026-11-09")):
        _canvas_item(conn, cfg, 300 + i, day, day)
    p = panel(conn, cfg, "follow")
    o, w = p["outside"], p["own"]
    assert (o["came"], o["on_time"], o["resolved"], o["pct"]) == (14, 8, 12, 67)      # 8 of 12, a whole percent
    assert w["pct"] is None and w["resolved"] == 6

    def ints(v):
        if isinstance(v, dict):
            for x in v.values():
                yield from ints(x)
        elif isinstance(v, list):
            for x in v:
                yield from ints(x)
        elif isinstance(v, int) and not isinstance(v, bool):
            yield v
    together = {o["came"] + w["came"], o["resolved"] + w["resolved"], o["on_time"] + w["on_time"]}
    assert not together & set(ints({k: v for k, v in p.items() if k not in ("outside", "own")}))
    assert not set(stats.OUTSIDE_CLASS) & set(stats.OWN_CLASS)


def test_where_it_went_counts_large_tasks_beside(conn, cfg, world):
    p = panel(conn, cfg, "where")
    # four L answers: the five L tasks finished in November are counted beside, none in the hours or the rows' shares
    assert (p["large"], p["base"], p["needed"], p["answers_given"]) == (5, 10, 5, 7)
    assert p["hours"] == {"lo": 10, "hi": 30, "at_least": False, "form": "about"}   # XS 3 x 5-30 min, S 5 x 30-120, M 270-720 + 120-360
    assert "large_beside" in p["notes"] and "below_large_only" in p["notes"]
    assert sum(r["large"] for r in p["rows"]) == 5 and sum(r["tasks"] for r in p["rows"]) == 10
    assert p["sizes"] == {"XS": 3, "S": 5, "M": 2, "L": 5, "none": 6}   # m_trip (M, with steps) adds no size
    old = upsert_task(conn, dict(id=400, name="Clear the loft", effort="L", status="done", completed_at="2026-10-30", mentions=1,
                                 source="Manual", created_at=W.at("2026-10-02"), edited_at=W.at("2026-10-02")))
    W._act(conn, cfg, [{"op": "time_answer", "task_id": old, "fields": {"bucket": "few_days", "how": "later"}}], "ui", "2026-11-23")
    p = panel(conn, cfg, "where")
    assert p["large"] == 0 and p["base"] == 15 and "large_beside" not in p["notes"]
    # the four answered L tasks count their own answers; m_large5 L's own five answers (no starting value), in log minutes
    lo = [540, 1800, 270, 540, 540]
    hi = [2400, 7200, 720, 2400, 2400]
    pooled = (round(math.exp(sum(map(math.log, lo)) / 5)), round(math.exp(sum(map(math.log, hi)) / 5)))
    assert pooled == (598, 2350)
    assert p["hours"] == {"lo": definitions.round_hours((555 + 540 + 1800 + 270 + 540 + 598) / 60),
                          "hi": definitions.round_hours((1770 + 2400 + 7200 + 720 + 2400 + 2350) / 60), "at_least": True, "form": "about"}
    assert p["hours"]["lo"] == 70 and p["hours"]["hi"] == 300 and "at_least" in p["notes"]


def test_days_keep_open_tasks_in(conn, cfg, world):
    p = panel(conn, cfg, "days", period="all")
    # XS: m_xs1, m_xs2, m_xs3 closed after 1, 2 and 9 days, m_xs4 open; imp_change_done (a changeover close) left out
    assert p["sizes"]["XS"] == {"n": 4, "median": 2, "p80": None}
    assert p["left_out"] == 1 and "no_close_day" in p["notes"]


def test_each_part_keeps_its_own_since(conn, cfg, world):
    r = panel(conn, cfg, "rhythm")
    s = r["sittings"]
    assert s["since"] == "2026-11-12" and s["n"] == 2 and s["median_looked"] == 6
    assert [w["start"] for w in s["weeks"]] == ["2026-11-09", "2026-11-16", "2026-11-23"]     # nothing drawn before the first walk
    assert r["voice"] == {"since": "2026-11-20", "review": 1, "talk": 1}
    assert r["applies"] == {"since": "2026-11-14", "by_voice": 1, "by_hand": 1, "all": 2}
    assert r["followups"] == {"since": "2026-11-02", "made": 7, "answered": 4, "unsure": 1, "passed": 1, "waiting": 1}
    m = panel(conn, cfg, "multi")
    assert m["since"] == "2026-11-04" and (m["tasks"], m["reached"], m["marked"], m["steps_closed"], m["steps_total"]) == (2, 1, 1, 3, 4)
    assert [x["id"] for x in m["rows"]] == [world["m_goal"], world["m_trip"]]           # open first
    assert m["longterm_alone"] == [{"id": world["m_alone"], "name": "Learn the language"}]


def test_normalise_never_raises(cfg):
    today = W.TODAY
    default = stats.normalise(None, today, cfg)
    assert default == {"period": "this_month", "from": None, "to": None, "compare": False, "split": "none", "panels": list(stats.PANELS), "figure": None}
    for junk in ({"period": 3, "from": [], "to": {}, "compare": "yes", "split": None, "panels": "flow", "figure": 7}, [], "x", 5,
                 {"period": "custom", "from": "2026-13-40", "to": "not a day", "panels": [None, 3, "nope"]}, {object(): 1}):
        n = stats.normalise(junk, today, cfg)
        assert n["split"] == "none" and n["panels"] == list(stats.PANELS) and n["figure"] is None and n["compare"] is False
        assert n["period"] in definitions.PERIODS
    n = stats.normalise({"period": "custom", "from": "2026-11-03", "to": "2026-11-09", "split": "skill", "panels": ["days", "flow", "x"],
                         "figure": "meetings", "compare": True}, today, cfg)
    assert n == {"period": "custom", "from": "2026-11-03", "to": "2026-11-09", "compare": True, "split": "skill", "panels": ["flow", "days"],
                 "figure": "meetings"}


def test_a_tag_split_is_kept_with_tags_missing(conn, cfg, world):
    out = stats.run(conn, cfg, dict(MONTH, split="skill"), W.TODAY)
    assert out["params"]["split"] == "skill"
    for name in stats.SPLIT_PANELS:
        assert "tags_missing" in out["panels"][name]["notes"]


def test_time_waiting_lists_finished_work_without_an_answer(conn, cfg, world):
    t = stats.time_waiting(conn, cfg, MONTH, W.TODAY)
    listed = {r["id"] for r in t["waiting"] + t["answered"]}
    for key in ("c_zero", "m_trip", "m_bike", "c_excused", "p_dup"):     # a zero, a task with steps, a drop, excused, merged away
        assert world[key] not in listed
    answered = {r["id"]: r["bucket"] for r in t["answered"]}
    assert answered[world["m_reopen"]] == "unsure"
    assert (t["total_waiting"], t["total_answered"]) == (13, 8)
    assert t["waiting"][0]["id"] == world["m_large5"]                 # the largest size first
    assert stats.time_waiting(conn, cfg, MONTH, W.TODAY, cap=2)["waiting"] == t["waiting"][:2]


def test_the_engine_writes_nothing(conn, cfg, world, tmp_path):
    seen = []
    conn.set_trace_callback(seen.append)
    before = conn.total_changes
    stats.run(conn, cfg, {"period": "all", "compare": True, "split": "source"}, W.TODAY)
    conn.set_trace_callback(None)
    assert conn.total_changes == before and conn.execute("PRAGMA query_only").fetchone()[0] == 0
    assert len(seen) <= 24 and not [s for s in seen if re.match(r"\s*(INSERT|UPDATE|DELETE|REPLACE|CREATE|DROP|ALTER)", s, re.I)]
    conn.close()
    ro = sqlite3.connect(f"file:{tmp_path / 't.db'}?mode=rw", uri=True)
    ro.row_factory = sqlite3.Row
    ro.execute("PRAGMA query_only = ON")
    out = stats.run(ro, cfg, MONTH, W.TODAY)
    assert out["panels"]["flow"]["figures"]["came"] == 41 and out["coverage"]["history_since"] == "2026-11-01"
    src = (Path(stats.__file__)).read_text()
    for pat in (r"\bINSERT\b", r"\bUPDATE\b", r"\bDELETE\b", r"\.commit\(", r"\bviews\.", r"\btray\.", r"relations\.scored", r"waiting_all"):
        assert not re.search(pat, src), pat


def test_the_live_records_are_task_records_own(conn, cfg, world):
    from factotum import task_records
    rec = stats.read(conn, cfg)
    took = {r["task_id"]: r["bucket"] for r in rec.time if r["kind"] == "took"}
    why = {r["task_id"]: r["answer"] for r in rec.answers if r["kind"] == "dropped"}
    for tid in world.values():
        t, a = task_records.live(conn, "task_time", tid, "took"), task_records.live(conn, "task_answers", tid, "dropped")
        assert took.get(tid) == (t["bucket"] if t else None) and why.get(tid) == (a["answer"] if a else None)
    assert len(took) == 8 and len(why) == 2


def test_the_other_panels_by_hand(conn, cfg, world):
    out = stats.run(conn, cfg, MONTH, W.TODAY)["panels"]
    rows = {r["key"]: r for r in out["sources"]["rows"]}
    assert {k: (r["tasks"], r["finished"], r["dropped"], r["let_go"], r["open"], r["other"], r["not_real"]) for k, r in rows.items()} == {
        "hand": (25, 15, 2, 2, 6, 0, 0), "canvas": (8, 4, 0, 0, 2, 2, 0), "recording": (8, 3, 1, 0, 4, 0, 1)}
    assert out["sources"]["recordings"] == {"count": 2, "tasks": 8, "median": 3, "most": 5, "most_finished": 2}
    assert out["sources"]["not_real"] == 1
    p = out["people"]
    assert (p["owe"], p["owed"]) == (2, {"tasks": 3, "finished": 3, "dropped": 0, "open": 0})
    assert [(r["name"], r["tasks"]) for r in p["rows"]] == [("Person A", 2), ("Person B", 1)]
    c = out["claude"]
    assert (c["rows"]["mail"]["dismissed"], c["rows"]["planner"]["accepted"], c["rows"]["recording"]["undone"]) == (1, 1, 1)
    assert (c["rows"]["ripple"]["offered"], c["rows"]["filing"]["offered"], c["offered"], c["accepted"]) == (1, 1, 5, 1)
    assert c["assistant"]["egress_total"] == 0
    e = out["estimates"]["sizes"]
    assert [(e[s]["lo_bucket"], e[s]["hi_bucket"]) for s in ("S", "M", "L")] == [("hour", "hour"), ("few_hours", "day"), ("day", "few_days")]
    assert [e[s]["meant"] for s in ("XS", "S", "M", "L")] == ["under_30", "hour", "few_hours", None]   # 15, 60, 240 minutes; L has none
    assert out["estimates"]["longest"] == {"id": world["m_large2"], "bucket": "week_plus", "elapsed": 12}
    q = out["curio"]
    assert q["longest_lived"] == {"id": world["c_late"], "days": 23}
    assert q["fastest_firm"] == {"id": world["m_ontime"], "days": 13}
    assert q["most_mentioned"] == {"id": world["p_keep"], "n": 2}
    # judged by the day and finished this month: outside c_on, c_within, c_late (none on its day; c_nostate is how unknown);
    # his own p_firm, m_ontime (on its day), p_keep, m_move. Never one figure for both.
    assert q["same_day"] == {"outside": {"n": 0, "of": 3}, "own": {"n": 1, "of": 4}}
    # his own closes this month by local hour: 12:00 holds ten (m_report, m_bike, the three XS, p_large1, p_firm, m_move,
    # m_ontime, p_keep), 13:00 five, 14:00 three, 15:00 four
    assert out["rhythm"]["closes"]["busiest"] == {"h1": 12, "h2": 13, "n": 10}


def test_an_act_after_a_reopen_counts_before_the_judged_close(conn, cfg, world):
    tid = W._task(conn, 500, "Hang the poster", source="Plaud", project="Project A", due="2026-11-20", hard=1,
                  created_at=W.at("2026-11-02"), source_key="plaud:rec_c:500")
    conn.commit()
    W._act(conn, cfg, [{"op": "done", "task_id": tid}], "planner", "2026-11-05")     # closed by an automation
    W._act(conn, cfg, [{"op": "reopen", "task_id": tid}], "ui", "2026-11-06")
    W._act(conn, cfg, [{"op": "keep", "task_id": tid}], "review", "2026-11-07")
    W._act(conn, cfg, [{"op": "done", "task_id": tid}], "ui", "2026-11-20")
    f = stats.facts(stats.read(conn, cfg), cfg, W.TODAY)[tid]
    assert (f["commitment"], f["outcome"]) == ("accepted", "on_time")


def test_an_imported_tasks_acts_count_after_the_changeover(conn, cfg, world):
    for tid, name, source in ((501, "Fix the gate", "Manual"), (502, "Read the manual", "Plaud")):
        W._task(conn, tid, name, source=source, created_at=W.at("2026-10-03"))
        conn.execute("INSERT INTO links (task_id, kind, ref, created_at) VALUES (?, 'notion_page', ?, ?)", (tid, f"{tid:032x}", W.at("2026-10-03")))
    conn.commit()
    W._act(conn, cfg, [{"op": "set", "task_id": 501, "fields": {"due": "2026-11-24", "hard": 1}}], "ui", "2026-11-15")
    W._act(conn, cfg, [{"op": "keep", "task_id": 502}], "review", "2026-11-10")
    fx = stats.facts(stats.read(conn, cfg), cfg, W.TODAY)
    assert fx[501]["imported"] and (fx[501]["commitment"], fx[501]["outcome"]) == ("own", "open_overdue")
    assert fx[502]["imported"] and fx[502]["commitment"] == "undated"
    assert fx[world["imp_open"]]["commitment"] is None        # its Keep was on the changeover day: not known as his
