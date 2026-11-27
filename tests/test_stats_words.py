"""Task stats 1s, Task 3: the sentence builder (factotum/stats_words.py) on the made-up world of tests/stats_world.py."""
import re
import time
from datetime import date
from pathlib import Path

import pytest

import stats_world as W
from factotum import definitions, spoken, stats, stats_words as SW
from factotum.db import add_link, upsert_task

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
    # 89, and ten from the stage's fix pass (I1, I3, M3, M5); 1v added twenty-four `st_v_` (tests/test_stats_voice_words.py),
    # and its fix pass three more (st_v_past_none, st_v_same_span, st_v_before_records) and its follow-up three (st_v_in_all,
    # st_v_out_vs_kept, st_v_own_vs_kept): moved on purpose. Stage 1b (Task 4) added thirteen for kinds, skills and signals
    # (st_tagged, st_kinds, st_kinds_one, st_kinds_none, st_kinds_effort, st_skills, st_skills_one, st_skills_none, st_signals,
    # st_signals_one, st_signals_none, st_several_each, st_dropped_by_kind; tests/test_stats_tags_words.py): moved on purpose;
    # its fix pass (F4) said one count of one list a sentence: st_tagged became st_tagged_kind, st_tagged_skills and
    # st_tagged_signals, two more (fifteen)
    assert '"st_' not in base and len(ST) == 99 + 30 + 15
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
            assert a["say"][0] == SW.said_span(r, TODAY)          # 1v: aloud the span is `said_span`'s (it was `_span`'s)
            assert not any(n in a["text"] for n in names if len(n) > 12), fig
            assert ("More on the Stats tab." in a["text"]) == (a["say"][-1] == SW.T["st_more"])
    # something shed: a split by project over the follow-through classes is longer than sixty words. Moved on purpose by 1v's
    # fix pass (L4): asked by project, the rows are the answer (the most due first); the two totals are shed first
    r = run(conn, cfg, split="project")
    a = SW.answer(r, "follow_through", TODAY, split="project")
    assert a["text"].endswith("More on the Stats tab.")
    assert a["say"][1].startswith("Made-up one oh one. Outside deadlines") and a["say"][2].startswith("Project B. ")
    assert "Under ten resolved" not in a["say"][1] and not any(s.startswith("Your own commitments") for s in a["say"])


def test_digits_on_the_page_words_aloud(conn, cfg, world):
    r = run(conn, cfg)
    page = SW.page(r, TODAY)
    assert page["list"] is None and page["request"].startswith("1 November 2026 to 26 November 2026.")
    assert page["panels"]["flow"]["head"] == "41 came in, 22 finished, 3 dropped and 2 let go."
    # Task 5's fix round: the follow panel says how many of its last lines are the lesser facts the page folds (dates moved, dates heard,
    # undated commitments, why dropped: four on the world), and those are its last lines
    fl = page["panels"]["follow"]
    assert fl["lesser"] == 4 and fl["lines"][-4].startswith("1 date moved") and fl["lines"][-1].startswith("Why dropped")
    # 1v moved this pin on purpose: the spoken span is said from the resolved dates (`said_span`), the page keeps `_span`'s
    assert SW.answer(r, "flow", TODAY)["say"][:2] == ["So far this month.",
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
    assert f("st_heard", False, n=2) == "2 firm dates came from a recording, a sweep or the import and were never taken on, so they are not commitments."
    assert f("st_heard_one", True, n=1) == "One firm date came from a recording, a sweep or the import and was never taken on, so it is not a commitment."
    assert f("st_sources_rec", False, r=1, n=1, m=1, x=1, f=1).startswith("1 recording made 1 task,")
    assert SW._bucket_range("hour", "hour", "S", 1, False) == "Small tasks, 1 answer, all “about an hour”."
    assert SW._bucket_range("hour", "day", "S", 2, False).startswith("Small tasks, 2 answers,")


# ---- the stage's fix pass (stage-fix-brief.md): one test an item ----------------------------------------------------------------

def test_i1_where_says_where_its_hours_come_from(conn, cfg, world):
    # (c) three answers of their own in November, but no size used has five: not "checked"
    p = run(conn, cfg)["panels"]["where"]
    assert (p["label"], p["answers_used"], p["large_counted"], p["large_in_hours"]) == ("start", 3, False, 0)
    assert "not_yet_checked" in p["notes"] and "checked" not in p["notes"]
    # the effort figure aloud always says its hours with their label; the order is what sixty words may drop
    said = SW.answer(run(conn, cfg), "effort", TODAY)["text"]
    assert "About ten to thirty hours over the tasks below large" in said and "Estimated from task sizes" in said
    # (a), (b) last month: one small task, its hours estimated from sizes and under ten, never "0 to 0" nor "large tasks included"
    last = run(conn, cfg, period="last_month")
    lines = SW.page(last, TODAY)["panels"]["where"]["lines"]
    assert last["panels"]["where"]["hours"]["form"] == "under_10" and "Under 10 hours, estimated from task sizes." in lines
    assert not any("0 to 0" in s or "large tasks included" in s for s in lines)
    assert "Under ten hours, estimated from task sizes." in SW.answer(last, "effort", TODAY)["say"]
    h = lambda say=False, **k: SW._hours(dict({"notes": [], "large": 0, "label": "checked", "large_in_hours": 0}, **k), say)   # noqa: E731
    assert h(hours={"lo": 10, "hi": 30, "form": "about"}) == "About 10 to 30 hours, from your answers."
    assert h(hours={"lo": 0, "hi": 20, "form": "up_to"}, large_in_hours=2) == "Up to about 20 hours, large tasks included, from your answers."
    assert h(True, hours={"lo": 0, "hi": 0, "form": "under_10"}, label="start") == "Under ten hours, estimated from task sizes."
    assert h(hours={"lo": 0, "hi": 20, "form": "up_to"}, large=3, notes=["large_beside"]).startswith("Up to about 20 hours over the tasks below large, plus 3 large")
    # (d) a fifth large answer: large tasks go into the hours, and the base no longer says "below large"
    old = upsert_task(conn, dict(id=400, name="Clear the loft", effort="L", status="done", completed_at="2026-10-30", mentions=1,
                                 source="Manual", created_at=W.at("2026-10-02"), edited_at=W.at("2026-10-02")))
    W._act(conn, cfg, [{"op": "time_answer", "task_id": old, "fields": {"bucket": "few_days", "how": "later"}}], "ui", "2026-11-23")
    p = run(conn, cfg)["panels"]["where"]
    assert (p["label"], p["large_counted"], p["large_in_hours"]) == ("checked", True, 5)
    assert "Among the 15 finished tasks with a size." in SW.page(run(conn, cfg), TODAY)["panels"]["where"]["lines"]


def test_i2_not_judged_is_said_so_the_parts_add_up(conn, cfg, world):
    # an imported Canvas item with a firm date that the import sorted to lapsed: in "came due", judged as nothing
    upsert_task(conn, dict(id=500, name="Old quiz", source="Canvas", project=W.CANVAS, due="2026-10-16", hard=1, status="lapsed",
                           closed_by="import", mentions=1, created_at=W.at("2026-10-02"), edited_at=W.at("2026-10-02"), completed_at="2026-11-01"))
    add_link(conn, 500, "notion_page", f"{500:032x}", "Notion task row")
    conn.commit()
    r = run(conn, cfg, period="all")
    o = r["panels"]["follow"]["outside"]
    assert (o["came"], o["not_judged"]) == (9, 1)
    line = next(s for s in SW.page(r, TODAY)["panels"]["follow"]["lines"] if s.startswith("Not in the rate"))
    assert line == "Not in the rate, 2 finished with how unknown, 1 still open, 1 not judged, the outcome unknown."
    said = sum(int(n) for n in re.findall(r"\b(\d+) ", line)) + o["resolved"]
    assert said == o["came"]


def test_i3_dates_never_taken_on_say_where_they_came_from(conn, cfg, world):
    lines = SW.page(run(conn, cfg), TODAY)["panels"]["follow"]["lines"]
    assert "2 firm dates came from a recording, a sweep or the import and were never taken on, so they are not commitments." in lines
    assert not any("heard in a recording" in s for s in lines)


def test_i4_a_class_kept_after_the_period_says_so(conn, cfg, world):
    r = run(conn, cfg, period="last_month")
    lines = SW.page(r, TODAY)["panels"]["follow"]["lines"]
    assert "Not enough records yet. Kept since 1 November 2026." in lines and SW.T["st_none_own"] not in lines
    said = SW.answer(r, "follow_through", TODAY)["say"]
    assert "Not enough records yet. Kept since November first." in said and SW.T["st_none_own"] not in said


def test_m1_m2_a_far_back_or_missing_from_is_the_earliest_day(conn, cfg, world):
    t0 = time.perf_counter()
    stats.run(conn, cfg, {"period": "all"}, TODAY)
    whole = time.perf_counter() - t0
    for frm in ("0001-01-01", "0202-11-01", None):
        t0 = time.perf_counter()
        r = stats.run(conn, cfg, {"period": "custom", "from": frm, "compare": True}, TODAY)
        assert time.perf_counter() - t0 < 5 * whole + 0.5
        assert r["params"]["from"] == r["range"]["from"] == "2026-10-01"            # imp_canvas, created 1 October
        assert SW.page(r, TODAY)["request"].startswith("1 October 2026 to 26 November 2026.")
    assert definitions.before_range(date(1, 1, 1), date(1, 1, 1)) is None


def test_m3_no_sentence_about_zero_hours(conn, cfg, world):
    last = run(conn, cfg, period="last_month")
    assert last["panels"]["where"]["meetings"]["recordings"] == 0 and run(conn, cfg)["panels"]["where"]["meetings"]["recordings"] == 2
    assert not any(s.startswith("Recorded meetings") for s in SW.page(last, TODAY)["panels"]["where"]["lines"])
    assert SW._claude_code({"claude_code": {"runs": 2, "hours": 0.0}}, False) == "Claude Code ran on your tasks in 2 hand-offs."
    assert SW._claude_code({"claude_code": {"runs": 1, "hours": 0.0}}, True) == "Claude Code ran on your tasks in one hand-off."


def test_m4_follow_ups_are_made_and_run_out(conn, cfg, world):
    lines = SW.page(run(conn, cfg), TODAY)["panels"]["rhythm"]["lines"]
    assert "Follow-up questions on Review, 7 made, 4 answered, 1 not sure, 1 ran out and 1 waiting." in lines


def test_m5_a_week_with_no_review_sitting_says_so(conn, cfg, world):
    said = SW.answer(run(conn, cfg, period="this_week"), "reviews", TODAY)["say"]
    assert said[1] == "No Review sitting in this period."
