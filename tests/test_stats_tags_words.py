"""Task stats 1b, Task 4: what the page and the voice say of kinds, skills and signals (factotum/stats_words.py), on the
tagged world of tests/tags_world.py. Every count said is a key the engine gave (R8): each sentence is checked against the
panel's own keys as well as against the words written out."""
import re
import subprocess
from pathlib import Path

import pytest

import stats_world as W
import tags_world as TW
from factotum import batches, spoken, stats, stats_voice as V, stats_words as SW

ROOT = Path(__file__).resolve().parent.parent
TODAY = W.TODAY
T = spoken.TEMPLATES
NEW = ("st_tagged_kind", "st_tagged_skills", "st_tagged_signals", "st_kinds", "st_kinds_one", "st_kinds_none", "st_kinds_effort", "st_skills", "st_skills_one", "st_skills_none",
       "st_signals", "st_signals_one", "st_signals_none", "st_several_each", "st_dropped_by_kind")
FORBIDDEN = re.compile(r"worked|logged|spent|weekend|day off|working week|blocked|dependenc|percent", re.I)


@pytest.fixture
def tcfg(cfg):
    return TW.tag_cfg(cfg)


@pytest.fixture
def world(conn, tcfg):
    return TW.build(conn, tcfg)


def run(conn, cfg, **params):
    return stats.run(conn, cfg, dict({"period": "this_month"}, **params), TODAY)


def test_kinds_skills_and_signals_are_said_with_counts(conn, tcfg, world, tmp_path):
    r = run(conn, tcfg)
    k, s = r["panels"]["kinds"], r["panels"]["signals"]
    a = SW.answer(r, "kinds", TODAY)
    assert a["refused"] is None and a["say"] == [
        "So far this month.",
        "Of the ten finished tasks with a kind, most were Building things, then Writing words.",     # named 10; building 7, writing 3
        "Most estimated effort went to Building things, then Writing words.",                       # the engine's share_effort order
        "Dropped, most often Leading, two tasks.",                                                  # leading: dropped 2
        "Thirteen of thirty-two tasks closed in this period have a kind."]                         # tagged n 13, of 32 (F4: its list named)
    assert a["say"][1] == SW.fill("st_kinds", True, n=k["named"], first="Building things", second="Writing words")
    assert a["say"][4] == SW.fill("st_tagged_kind", True, n=k["tagged"]["n"], of=k["tagged"]["of"])
    a = SW.answer(r, "skills", TODAY)
    assert a["say"] == ["So far this month.", "The skills seen most, Python in three finished tasks, then Statistics in one.",
                        "Eight of thirty-two tasks closed in this period have their skills set."]     # skill_tagged n 8 of 32 (F4)
    assert [x["finished"] for x in k["skills"]][:2] == [3, 1]
    a = SW.answer(r, "signals", TODAY)
    # fix round 1: the line ranks the signals the model read (decided 2: k1 k2; led_others 1: k_build), never the counted ones
    # (c_own and c_by_hand: 8 each) while one of those has a finished task; the counted rows stay in the panel
    assert a["say"][1] == "The signals seen most, Made a decision in two finished tasks, then Led others in one."
    rows = {x["key"]: x["finished"] for x in s["rows"]}
    assert (rows["decided"], rows["led_others"], rows["c_own"]) == (2, 1, 8)
    assert not any(w in a["text"] for w in SW.SIGNAL_WORDS.values())
    # with no model-read signal on a finished task, the counted rows are said
    only = dict(s, rows=[x for x in s["rows"] if x["kind"] == "counted"])
    assert SW._signals_line(r, only, True) == "The signals seen most, Your own commitment in eight finished tasks, then Captured by hand in eight."
    # the page, in digits
    page = SW.page(r, TODAY)["panels"]
    assert page["kinds"]["head"] == "Of the 10 finished tasks with a kind, most were Building things, then Writing words."
    assert T["st_several_each"] in page["kinds"]["lines"] and "13 of 32 tasks closed in this period have a kind." in page["kinds"]["lines"]
    assert page["signals"]["head"] == page["signals"]["lines"][0] == "The signals seen most, Made a decision in 2 finished tasks, then Led others in 1."
    # the voice reads now (no short-cut), and says what the words say
    conn.commit()
    for fig in ("kinds", "skills", "signals"):
        ask, problem = V.resolve(tcfg, TODAY, fig)
        assert problem is None
        assert V.answer(tcfg, TODAY, ask, tmp_path / "t.db")["say"] == SW.answer(r, fig, TODAY)["say"], fig


def test_the_tag_splits_are_said_by_name(conn, tcfg, world):
    r = run(conn, tcfg, split="type")
    a = SW.answer(r, "finished", TODAY, split="type")
    # most came in first: untagged 35, building 7, writing 3 (the engine's rows), named by his list and Factotum's words
    assert a["say"][2].startswith("Not tagged yet. Thirty-five came in") and a["say"][3].startswith("Building things. Seven came in")
    assert a["say"][4].startswith("Writing words. Three came in")
    t = SW.answer(r, "turnaround", TODAY, split="type")
    assert "No kind. " in t["text"]                                                # m_xs1's type is set and empty
    r = run(conn, tcfg, split="skill")
    a = SW.answer(r, "flow", TODAY, split="skill")
    assert a["say"][3].startswith("Not tagged yet. ") and a["say"][4].startswith("No skill. ")
    r = run(conn, tcfg, split="signal", period="last_week")
    a = SW.answer(r, "finished", TODAY, split="signal")
    assert not any("deliverable" in x.lower() for x in a["say"])
    # the effort order by a tag split names the keys by his list, never as projects
    r = run(conn, tcfg, split="type")
    assert SW.answer(r, "effort", TODAY, split="type")["say"][-1] == "Most went to Building things, then Writing words."
    # a configured name is others' text: cleaned as a project's is, digits said as words aloud
    assert SW._tag_name({"x": "Level 2 “support”"}, "type", "x", True) == "Level two support"


def test_nothing_tagged_still_says_tags_later(conn, cfg, tmp_path):
    ids = W.build(conn, cfg)
    r = stats.run(conn, cfg, {"period": "this_month"}, TODAY)
    for fig in ("kinds", "skills", "signals"):
        assert SW.answer(r, fig, TODAY)["say"] == [T["st_tags_later"]]
    page = SW.page(r, TODAY)["panels"]
    assert page["kinds"]["none"] == page["signals"]["none"] == T["st_tags_later"]
    # one task's kind set and nothing else: kinds answer with counts, skills, signals and a skill split still say later
    keys = {lst: frozenset(e["key"] for e in (TW.TYPES if lst == "type" else [])) for lst in ("type", "skill", "signal")}
    c = TW.tag_cfg(cfg)
    res = batches.apply(conn, [{"op": "tag", "task_id": ids["m_report"], "fields": {"lists": {"type": ["writing"]}}}], "tagging",
                        cause={"versions": {}}, tag_keys=keys)
    assert res["batch_id"] and not res["skipped"]
    conn.commit()
    r = stats.run(conn, c, {"period": "this_month"}, TODAY)
    assert r["tags_set"] == {"type": True, "skill": False, "signal": False}
    assert SW.answer(r, "kinds", TODAY)["say"][1] == "Of the one finished task with a kind, most were Writing words."
    assert SW.answer(r, "skills", TODAY)["say"] == SW.answer(r, "signals", TODAY)["say"] == [T["st_tags_later"]]
    r2 = stats.run(conn, c, {"period": "this_month", "split": "skill"}, TODAY)
    assert SW.answer(r2, "flow", TODAY, split="skill")["refused"] == "tags_missing"
    assert SW.page(r, TODAY)["panels"]["signals"]["none"] == T["st_tags_later"]
    assert SW.page(r, TODAY)["panels"]["kinds"]["none"] is None


def test_the_new_words_pass_the_checks(conn, tcfg, world):
    base = subprocess.run(["git", "show", "90459b8:factotum/spoken.py"], cwd=ROOT, capture_output=True, text=True).stdout
    assert base and not any(f'"{k}"' in base for k in NEW)                         # none of them existed before this task
    assert sum(1 for k in T if k.startswith("st_")) == 99 + 30 + 15                # the pin of tests/test_stats_words.py (F4: two more)
    for k in NEW:
        v = T[k]
        assert not re.search(r"[:;—–\"“”]| - ", v) and not spoken.FORBIDDEN.search(v) and not FORBIDDEN.search(v), k
        assert not re.search(r"[0-9]", re.sub(r"\{\w+\}", "", v)), k
    for w in list(SW.SIGNAL_WORDS.values()) + list(SW.TAG_NONE.values()) + [SW.UNTAGGED]:
        assert not FORBIDDEN.search(w) and not re.search(r"[:;\"0-9]", w), w
    names = [r[0] for r in conn.execute("SELECT name FROM tasks")]
    for params in ({}, {"period": "all"}, {"period": "last_week"}, {"split": "type"}, {"split": "skill"}, {"split": "signal"}):
        r = run(conn, tcfg, **params)
        for fig in SW.FIGURE_PANELS:
            a = SW.answer(r, fig, TODAY, split=params.get("split", "none"))
            if a["refused"]:
                assert a["refused"] == "split" and a["text"] == "", (fig, params)
                continue
            text = a["text"]
            assert len(text.split()) <= SW.MAX_WORDS, (fig, params, text)
            assert not FORBIDDEN.search(text) and not re.search(r"[:;]", text), (fig, params, text)
            assert not re.search(r"\b(?!(?:19|20)\d\d\b)\d+", text), (fig, params, text)
            assert not any(n in text for n in names if len(n) > 12), (fig, params)
        for panel in SW.page(r, TODAY)["panels"].values():
            for s in [panel["head"], *panel["lines"]]:
                assert not FORBIDDEN.search(s), s
