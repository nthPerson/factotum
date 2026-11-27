"""Task stats 1s, Task 3: the sentence builder (factotum/stats_words.py) on the made-up world of tests/stats_world.py."""
import re
from datetime import date
from pathlib import Path

import pytest

import stats_world as W
from factotum import spoken, stats, stats_words as SW

ROOT = Path(__file__).resolve().parent.parent
TODAY = W.TODAY
ST = {k: v for k, v in spoken.TEMPLATES.items() if k.startswith("st_")}
FORBIDDEN = re.compile(r"worked|logged|spent|weekend|day off|working week|blocked|dependenc", re.I)


@pytest.fixture
def world(conn, cfg):
    return W.build(conn, cfg)


def run(conn, cfg, **params):
    return stats.run(conn, cfg, dict({"period": "this_month"}, **params), TODAY)


def test_the_new_templates_pass_the_spoken_checks():
    old = (ROOT / "factotum/spoken.py").read_text(encoding="utf-8")
    import subprocess
    base = subprocess.run(["git", "show", "a9f92f6:factotum/spoken.py"], cwd=ROOT, capture_output=True, text=True).stdout
    assert '"st_' not in base and len(ST) == 89
    for k, v in ST.items():
        assert not re.search(r"[:;—–\"“”]| - ", v), k
        assert not spoken.FORBIDDEN.search(v) and not FORBIDDEN.search(v) and "percent" not in v.lower(), k
        assert not re.search(r"[0-9]", re.sub(r"\{\w+\}", "", v)), k


def test_every_stats_word_passes_the_forbidden_lists(conn, cfg, world):
    words = list(SW.SOURCE_WORDS.values()) + [SW.NONE_WORD, SW.NO_PROJECT]
    for w in words:
        assert not FORBIDDEN.search(w) and not re.search(r"[:;\"]", w), w
    for p in ({}, {"period": "all"}):
        out = SW.page(run(conn, cfg, **p), TODAY)
        for panel in out["panels"].values():
            for s in [panel["head"], *panel["lines"]]:
                assert not FORBIDDEN.search(s), s


def test_no_sentence_adds_the_two_classes(conn, cfg, world):
    r = run(conn, cfg)
    f = r["panels"]["follow"]
    o, w = f["outside"], f["own"]
    assert o["resolved"] != w["resolved"]
    lines = SW.page(r, TODAY)["panels"]["follow"]["lines"]
    text = " ".join(lines)
    assert "Outside deadlines, 7 came due." in text and "Your own commitments, 7 came due." in text
    for s in lines:
        assert not re.search(rf"\b{o['came'] + w['came']} came|\b{o['resolved'] + w['resolved']} of", s)
    assert SW.T["st_never_added"] in lines
    src = (ROOT / "factotum/stats_words.py").read_text(encoding="utf-8")
    assert not re.search(r"outside\W[^\n]*\+[^\n]*\bown\b|\bown\b[^\n]*\+[^\n]*outside", src.replace('"outside"', "").replace('"own"', ""))
    assert "[\"outside\"][\"came\"] +" not in src and "['outside']['came'] +" not in src


FIGS = ("flow", "finished", "follow_through", "went_past", "effort", "meetings", "goals", "sources", "turnaround", "reviews", "people",
        "estimates", "proposed")


def test_aloud_holds_no_digit_but_a_year_and_no_task_name(conn, cfg, world):
    names = [r[0] for r in conn.execute("SELECT name FROM tasks")]
    for params, split in (({}, "none"), ({"split": "project"}, "project"), ({"period": "all"}, "none")):
        r = run(conn, cfg, **params)
        for fig in FIGS:
            a = SW.answer(r, fig, TODAY, split=split)
            if a["refused"]:
                assert a["refused"] == "split" and a["text"] == "", (fig, split)
                continue
            assert a["say"] and a["text"] == " ".join(a["say"])
            assert not re.search(r"\b(?!(?:19|20)\d\d\b)\d+", a["text"]), (fig, a["text"])
            assert len(a["text"].split()) <= SW.MAX_WORDS, (fig, a["text"])
            assert a["say"][0] == SW._span(r, TODAY, True)
            assert not any(n in a["text"] for n in names if len(n) > 12), fig
            assert ("More on the Stats tab." in a["text"]) == (a["say"][-1] == SW.T["st_more"])
    # something shed: a split by project over the follow-through classes is longer than sixty words
    r = run(conn, cfg, split="project")
    a = SW.answer(r, "follow_through", TODAY, split="project")
    assert a["text"].endswith("More on the Stats tab.") or len(a["say"]) == 3
    assert a["say"][1].startswith("Outside deadlines") and a["say"][2].startswith("Your own commitments")


def test_digits_on_the_page_words_aloud(conn, cfg, world):
    r = run(conn, cfg)
    page = SW.page(r, TODAY)
    assert page["list"] is None and page["request"].startswith("1 November 2026 to 26 November 2026.")
    assert page["panels"]["flow"]["head"] == "41 came in, 22 finished, 3 dropped and 2 let go."
    # Task 5's fix round: the follow panel says how many of its last lines are the lesser facts the page folds (dates moved, dates heard,
    # undated commitments, why dropped: four on the world), and those are its last lines
    fl = page["panels"]["follow"]
    assert fl["lesser"] == 4 and fl["lines"][-4].startswith("1 date moved") and fl["lines"][-1].startswith("Why dropped")
    assert SW.answer(r, "flow", TODAY)["say"][:2] == ["November first to November twenty-sixth.",
                                                       "Forty-one came in, twenty-two finished, three dropped and two let go."]
    assert SW.num(5, False) == "5" and SW.num(5, True) == "five" and SW.day(date(2026, 11, 1), TODAY, False) == "1 November 2026"
    assert SW.day(date(2027, 3, 1), TODAY, True) == "March first, 2027"


def test_unknowns_are_said_never_rounded(conn, cfg, world):
    r = run(conn, cfg)
    f = r["panels"]["follow"]
    assert f["outside"]["pct"] is None and f["own"]["pct"] is None
    lines = " ".join(SW.page(r, TODAY)["panels"]["follow"]["lines"])
    assert "Under ten resolved, so counts only, no rate." in lines
    not_in = [s for s in SW.page(r, TODAY)["panels"]["follow"]["lines"] if s.startswith("Not in the rate")]
    assert any("finished with how unknown" in s for s in not_in)
    assert "how unknown" not in SW._class_rate(f["outside"], False)
    # a class with a rate says it without the counts-only sentence
    c = dict(f["outside"], pct=70, resolved=12, on_time=8, within_day=2, notes=[])
    assert SW._class_rate(c, False) == "8 of 12 on time, and 2 within a day."
    # a panel before its since: the day, not a number
    early = stats.run(conn, cfg, {"period": "custom", "from": "2026-09-01", "to": "2026-09-30", "panels": ["rhythm", "estimates"]}, TODAY)
    out = SW.page(early, TODAY)["panels"]
    assert out["rhythm"]["none"].startswith("Not enough records yet. Kept since ") and out["rhythm"]["lines"] == []


def test_the_tag_figures_wait_for_tags(conn, cfg, world):
    r = run(conn, cfg)
    for fig in ("kinds", "skills", "signals"):
        a = SW.answer(r, fig, TODAY)
        assert a["refused"] == "tags_missing" and a["say"] == [SW.T["st_tags_later"]]
    a = SW.answer(r, "flow", TODAY, split="skill")
    assert a["refused"] == "tags_missing" and not re.search(r"\d", a["text"])


def test_parts_leave_out_zero_and_unbacked_finds_new_numbers():
    assert SW.parts("st_rest", False, late=2, missed=0, aside=1, after=0, lapsed=0) == "2 late, 1 set aside ahead of time."
    assert SW.parts("st_rest", False, late=0, missed=0, aside=0, after=0, lapsed=0) == ""
    assert SW.parts("st_why", False, not_needed=1, someone_else=0, no_time=2, decided_against=0, unsure=0, unanswered=3) == \
        "Why dropped, by your answers, 1 not needed any more, 2 no time for it, and 3 not answered."
    assert SW.unbacked("14 of 19, in 2026, 7.5 hours", {"14", "19", "2026"}) == ["7.5"]
    assert SW.list_head(3).startswith("3 finished tasks") and SW.list_head(0) == SW.T["st_list_none"]


def test_fix_round_lines_and_no_arithmetic(conn, cfg, world):
    r = stats.run(conn, cfg, {"period": "this_month", "panels": ["rhythm", "curio", "flow", "estimates"]}, TODAY)
    out = SW.page(r, TODAY)["panels"]
    assert "Outside deadlines finished on the very day, 0 of 3." in out["curio"]["lines"]
    assert "Your own commitments finished on the very day, 1 of 4." in out["curio"]["lines"]
    assert "Most between 12 PM and 1 PM, 10 closes." in out["rhythm"]["lines"]
    assert any("open now, 3 of them overdue" in s for s in out["flow"]["lines"])
    assert any(s.startswith("The capture prompt means") for s in out["estimates"]["lines"])
    assert SW.fill("st_late_days", False, n=1) == "The latest was 1 day late."
    assert SW.fill("st_late_days", True, n=1) == "The latest was one day late."
    assert SW._clock(12, True) == "noon" and SW._clock(13, True) == "one PM" and SW._clock(24, False) == "12 AM"
    assert "sum(" not in re.sub(r"sum\(_words", "", (ROOT / "factotum/stats_words.py").read_text(encoding="utf-8"))


def test_a_count_of_one_takes_the_singular_noun_and_verb():
    f = SW.fill
    assert f("st_flow_apart", False, multi=1, longterm=2) == "Apart from these, 1 task with steps and 2 long-term goals, under Multi-step work."
    assert f("st_flow_apart", True, multi=2, longterm=1).startswith("Apart from these, two tasks with steps and one long-term goal,")
    assert f("st_moved", False, ahead=1, after=1) == "1 date moved ahead of time, 1 moved after they passed."
    assert f("st_voice", False, review=1, talk=2, day="x") == "1 Review aloud session and 2 Talk sessions since x."
    assert f("st_voice", True, review=1, talk=1, day="x") == "One Review aloud session and one Talk session since x."
    assert f("st_flow_marks", False, day="d", sorted=1, changeover=2).startswith("On d, 1 task was sorted by the import and 2 were closed")
    assert f("st_flow_marks", False, day="d", sorted=2, changeover=1).startswith("On d, 2 tasks were sorted by the import and 1 was closed")
    assert f("st_heard", False, n=1) == "1 date was heard in a recording and never taken on, so they are not commitments."
    assert f("st_sources_rec", False, r=1, n=1, m=1, x=1, f=1).startswith("1 recording made 1 task,")
    assert SW._bucket_range("hour", "hour", "S", 1, False) == "Small tasks, 1 answer, all “about an hour”."
    assert SW._bucket_range("hour", "day", "S", 2, False).startswith("Small tasks, 2 answers,")
