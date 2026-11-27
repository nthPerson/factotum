"""Task stats 1v, Task 1: the spoken words of stats by voice (factotum/stats_words.py): the span said from the resolved dates, a
comparison of two spans, one project's row, at most two names, and the Stats box led by Factotum's own `said`. The world is
tests/stats_world.py's; the owner's day is fixed."""
import json
import re
import subprocess
from datetime import date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import stats_world as W
from factotum import api, chat, reminders, spoken, stats, stats_words as SW
from factotum.claude.runner import RunResult
from factotum.db import rows

ROOT = Path(__file__).resolve().parent.parent
TODAY = W.TODAY
T = spoken.TEMPLATES
d = date.fromisoformat
FORBIDDEN = re.compile(r"worked|logged|spent|weekend|day off|working week|blocked|dependenc|percent", re.I)
NEW = ("st_v_today", "st_v_yesterday", "st_v_since", "st_v_since_day", "st_v_month_so_far", "st_v_month", "st_v_year_so_far",
       "st_v_year", "st_v_last_week", "st_v_against", "st_v_finished_vs", "st_v_came_vs", "st_v_dropped_vs", "st_v_out_vs",
       "st_v_own_vs", "st_v_out_vs_none", "st_v_own_vs_none", "st_v_out_vs_open", "st_v_own_vs_open", "st_v_project_none", "st_v_wait_one", "st_v_wait_two",
       "st_v_no_split", "st_v_no_compare",
       "st_v_past_none", "st_v_same_span", "st_v_before_records",         # 1v fix pass: three more, moved on purpose
       "st_v_in_all", "st_v_out_vs_kept", "st_v_own_vs_kept")             # and its follow-up: three more, moved on purpose


@pytest.fixture
def world(conn, cfg, monkeypatch):
    monkeypatch.setattr(reminders, "local_now", lambda c: datetime(2026, 11, 26, 9, 0))
    return W.build(conn, cfg)


def run(conn, cfg, **params):
    return stats.run(conn, cfg, dict({"period": "this_month"}, **params), TODAY)


def custom(conn, cfg, frm, to, **params):
    return run(conn, cfg, period="custom", **{"from": frm, "to": to}, **params)


def R(frm, to, period="custom"):
    """The parts of an engine result the span words read."""
    return {"range": {"from": frm, "to": to}, "params": {"period": period}, "coverage": {"from": "2026-10-14"}}


def test_the_spoken_lead_says_the_resolved_dates(conn, cfg, world):
    cases = [(R(None, "2026-11-26", "all"), "All time, since October fourteenth."),
             (R("2026-11-26", "2026-11-26"), "Today."),
             (R("2026-11-25", "2026-11-25"), "Yesterday."),
             (R("2026-11-20", "2026-11-20"), "November twentieth."),
             (R("2026-11-01", "2026-11-26", "this_month"), "So far this month."),
             (R("2026-01-01", "2026-11-26"), "So far this year."),
             (R("2026-10-01", "2026-10-31", "last_month"), "In October."),
             (R("2025-10-01", "2025-10-31"), "In October 2025."),
             (R("2025-01-01", "2025-12-31"), "In 2025."),
             (R("2026-11-23", "2026-11-26", "this_week"), "Since Monday."),
             (R("2026-11-10", "2026-11-26"), "Since November tenth."),
             (R("2026-11-16", "2026-11-22", "last_week"), "Last week, November sixteenth to November twenty-second."),
             (R("2026-11-09", "2026-11-15"), "November ninth to November fifteenth.")]
    for r, want in cases:
        assert SW.said_span(r, TODAY) == want, r
    # from the engine: the same dates the page words, in Factotum's words aloud; the page and `request` keep 1s's
    r = run(conn, cfg)
    assert SW.answer(r, "flow", TODAY)["say"][0] == "So far this month."
    assert SW.request(r, TODAY).startswith("1 November 2026 to 26 November 2026.")
    names = [(("2026-10-01", "2026-10-31"), {}, "October"), (("2026-11-01", "2026-11-26"), {}, "November"),
             (("2026-11-23", "2026-11-26"), {"period": "this_week"}, "this week"),
             (("2026-11-16", "2026-11-22"), {"week_start": 0}, "last week"),
             (("2026-11-16", "2026-11-22"), {}, "November sixteenth to November twenty-second"),
             (("2026-11-26", "2026-11-26"), {}, "today"), (("2026-11-25", "2026-11-25"), {}, "yesterday"),
             (("2026-01-01", "2026-11-26"), {}, "this year"), (("2025-01-01", "2025-12-31"), {}, "2025"),
             (("2025-10-01", "2025-10-31"), {}, "October 2025")]
    for (frm, to), kw, want in names:
        assert SW.span_name(d(frm), d(to), TODAY, **kw) == want, (frm, to)
    # the week before the month: on a Monday that is the 1st, this week is "this week"
    monday = d("2026-06-01")
    assert SW.span_name(monday, monday, monday, period="this_week") == "this week"
    assert SW.span_name(monday, monday, monday, week_start=0) == "this week"
    assert SW.span_name(d("2025-11-27"), TODAY, TODAY, period="last_12_months") == "the last twelve months"


def test_a_comparison_says_both_with_against(conn, cfg, world):
    nov, octo = custom(conn, cfg, "2026-11-01", "2026-11-26"), custom(conn, cfg, "2026-10-01", "2026-10-31")
    eras = {SW._era(x, TODAY, True) for x in (nov, octo)}
    for fig, n in (("flow", 5), ("finished", 4), ("follow_through", 4)):
        a = SW.answer(nov, fig, TODAY, against=octo)
        assert a["refused"] is None and a["others"] is False and a["say"][0] == "November, against October.", a
        facts = [s for s in a["say"] if s not in eras and s != T["st_more"]]
        none = (T["st_v_out_vs_none"], T["st_v_own_vs_none"], T["st_v_out_vs_open"], T["st_v_own_vs_open"])
        assert len(facts) == n - 1 and all("against" in s or s in none or "not enough records yet in one of the two" in s for s in facts), a
        assert not re.search(r"\b(more|fewer|better|worse|less)\b", " ".join(facts), re.I), a
    a = SW.answer(nov, "flow", TODAY, against=octo)["say"]
    assert a[1:4] == ["You finished twenty-two, against two.", "Forty-one came in, against eight.", "You dropped three, against one."]
    # each class beside the same class, never the two added (R8); a class with nothing resolved in one span says so
    f = SW.answer(custom(conn, cfg, "2026-11-01", "2026-11-15"), "follow_through", TODAY,
                  against=custom(conn, cfg, "2026-11-16", "2026-11-26"))["say"]
    assert f[:3] == ["November first to November fifteenth, against November sixteenth to November twenty-sixth.",
                     "Outside deadlines, one of three on time and one within a day, against zero of two and zero.",
                     "Your own commitments, zero of two on time and zero within a day, against two of four and one."]
    w = SW.answer(run(conn, cfg, period="this_week"), "flow", TODAY, against=custom(conn, cfg, "2026-11-16", "2026-11-22"), week_start=0)
    assert w["say"][:2] == ["This week, against last week.", "You finished one, against eleven."]
    # October in the world: its outside deadline came due and was finished, its outcome unknown (1v fix pass, I1: never "no
    # outcome yet"); its own commitments lie before their record began, said with the class (fix pass follow-up, moved on purpose)
    assert SW.answer(nov, "follow_through", TODAY, against=octo)["say"][1:3] == [
        "Outside deadlines, in one of the two no outcome is known for what came due.",
        "Your own commitments, not enough records yet in one of the two. Kept since November first."]
    assert T["st_v_own_vs_open"] == "Your own commitments, in one of the two no outcome is known for what came due."
    # the history note of a comparison (fix pass, L2): one span begins before the history, both end before it, neither begins before
    hist, all_imp = "History since November first, before that imported from Notion.", T["st_history_none"].format(day="November first")
    assert SW.answer(nov, "flow", TODAY, against=octo)["say"][-1] == hist
    assert SW.answer(octo, "flow", TODAY, against=custom(conn, cfg, "2026-10-01", "2026-10-15"))["say"][-1] == all_imp
    inside = SW.answer(custom(conn, cfg, "2026-11-01", "2026-11-15"), "flow", TODAY, against=custom(conn, cfg, "2026-11-16", "2026-11-26"))
    assert not any("imported" in s for s in inside["say"]), inside
    # a span wholly inside the history says no note aloud (L1); before it, or all time, it does; the page keeps its note
    week = run(conn, cfg, period="this_week")
    assert not any("imported" in s for s in SW.answer(week, "flow", TODAY)["say"]) and SW.request(week, TODAY).endswith(
        "History since 1 November 2026, before that imported from Notion.")
    assert SW.answer(octo, "flow", TODAY)["say"][-1] == all_imp and SW.answer(run(conn, cfg, period="all"), "flow", TODAY)["say"][-1] == hist
    for fig in ("went_past", "effort", "people"):
        assert SW.answer(nov, fig, TODAY, against=octo)["refused"] == "compare"


def _cls(came, resolved, on_time=0, within_day=0, since="2025-01-01"):
    return {"came": came, "resolved": resolved, "on_time": on_time, "within_day": within_day, "since": since}


def F(frm, to, outside, own, period="custom"):
    """An engine result by hand: the follow panel only, with each class's figures."""
    return {"range": {"from": frm, "to": to}, "params": {"period": period}, "coverage": {"from": "2024-01-01", "imported": False},
            "panels": {"follow": {"era": "all", "outside": outside, "own": own}}}


def test_a_follow_through_comparison_says_why_a_class_has_no_counts():
    a = F("2026-11-01", "2026-11-26", _cls(4, 3, 2, 1), _cls(5, 4, 3, 1))
    # a class due and still open on one side; nothing due in the other class on one side
    b = F("2026-10-01", "2026-10-31", _cls(2, 0), _cls(0, 0))
    assert SW.answer(a, "follow_through", TODAY, against=b)["say"][1:] == [T["st_v_out_vs_open"], T["st_v_own_vs_none"]]
    # a span before the class's record began: said with its class (fix pass follow-up, moved on purpose), before any other reading
    b = F("2026-10-01", "2026-10-31", _cls(0, 0, since="2026-11-01"), _cls(3, 2, 1, 1))
    assert SW.answer(a, "follow_through", TODAY, against=b)["say"][1:] == [
        "Outside deadlines, not enough records yet in one of the two. Kept since November first.",
        "Your own commitments, three of four on time and one within a day, against one of two and one."]
    # twelve months against the twelve before, three-digit counts in both classes: the lead stays short, sixty words at most
    y = F("2025-11-27", "2026-11-26", _cls(412, 398, 301, 47), _cls(356, 340, 277, 38), period="last_12_months")
    z = F("2024-11-27", "2025-11-26", _cls(388, 371, 290, 52), _cls(333, 319, 251, 41))
    s = SW.answer(y, "follow_through", TODAY, against=z)
    assert s["say"][0] == "The last twelve months, against November twenty-seventh, 2024 to November twenty-sixth, 2025."
    assert s["say"][1].startswith("Outside deadlines, three hundred one of three hundred ninety-eight"), s["text"]
    # held for the lead's ruling (fix round 1, item 2): this answer is 65 words, over sixty. The core (lead and both classes) is
    # never shed, and the period before is said by its days; see task-1-report.md, "Fix round 1"


def test_a_projects_row_equals_its_split_row(conn, cfg, world):
    r = run(conn, cfg, split="project")
    to = r["range"]["to"]
    for fig in SW.PROJECT_FIGURES:
        p = r["panels"][SW.FIGURE_PANELS[fig]]
        every = SW._split_rows(SW.FIGURE_PANELS[fig], fig, p, True, 99, to, TODAY)
        for row in p["split_rows"]:
            a = SW.answer(r, fig, TODAY, project=row["key"])
            assert a["refused"] is None and a["say"][0] == "So far this month.", a
            said = SW._split_row(fig, p, row["key"], True, to, TODAY)
            assert a["say"][1] == (said or T["st_v_project_none"].format(project=SW._name(row["key"], True))), (fig, row["key"])
            if said and row[{"went_past": "past", "follow_through": "due"}.get(fig, "key")]:   # fix pass: an empty row is left out
                assert said in every
    # the engine's ordering keys of a follow row (never said): what went past its day, and what came due, over both classes
    keys = {x["key"]: (x["past"], x["due"]) for x in r["panels"]["follow"]["split_rows"]}
    assert keys == {"(none)": (0, 0), "Made-up 101": (2, 7), "Project A": (0, 3), "Project B": (1, 4)}
    # "which project slipped most": the most past first, never a project with nothing late; none past is said so
    one = SW.answer(r, "went_past", TODAY, split="project", top=1)["say"]
    assert one[1].startswith("Made-up one oh one. ") and one[2].startswith("In all. Outside deadlines, seven came due.")   # follow-up 1
    gone = SW.answer(r, "went_past", TODAY, split="project")["say"]
    assert [s.split(". ")[0] for s in gone[1:3]] == ["Made-up one oh one", "Project B"] and not any(s.startswith("Project A.") for s in gone)
    week = SW.answer(run(conn, cfg, period="this_week", split="project"), "went_past", TODAY, split="project")["say"]
    assert week[-1] == "Nothing went past its day in any of them." and week[1].startswith("Outside deadlines")
    # follow_through rows: the most due first
    assert SW.answer(r, "follow_through", TODAY, split="project", top=1)["say"][1].startswith("Made-up one oh one. ")
    assert not any(s.startswith("No project.") for s in SW.answer(r, "follow_through", TODAY, split="project")["say"])   # follow-up 2
    a = SW.answer(r, "flow", TODAY, project="Project A")
    assert a["say"][1] == "Project A. Seventeen came in, eleven finished, zero dropped and zero let go."
    assert SW.answer(r, "flow", TODAY, project="Project Z")["say"][1] == "Nothing for Project Z in this period."
    assert SW.answer(r, "effort", TODAY, project="Project A")["refused"] == "project"
    assert SW.answer(run(conn, cfg), "flow", TODAY, project="Project A")["refused"] == "split"


def test_people_says_at_most_two_names_marked_as_others(conn, cfg, world):
    def waits(pairs):
        conn.execute("UPDATE tasks SET waiting_on = NULL")
        for key, who in pairs:
            conn.execute("UPDATE tasks SET waiting_on = ? WHERE id = ?", (who, world[key]))
        conn.commit()
    waits([("p_keep", "x@example.org"), ("p_firm", "x@example.org"), ("p_untouched", "x@example.org"),
           ("m_bike", "Person C <c@example.org>"), ("m_trip", " Person C "), ("m_report", "Person D")])
    r = run(conn, cfg)
    # one row a name: "Person C <c@example.org>" and "Person C" are one, their counts added in the engine
    assert [(w["name"], w["tasks"]) for w in r["panels"]["people"]["wait_rows"]] == [(None, 3), ("Person C", 2), ("Person D", 1)]
    assert r["panels"]["people"]["wait_on"] == 3                         # 1v fix pass (M5): counted by the same key, never four
    a = SW.answer(r, "people", TODAY)
    assert a["say"][2] == "You wait most on someone and Person C." and a["others"] is True
    assert "Person D" not in a["text"]
    for fig in SW.FIGURE_PANELS:
        if fig != "people":
            o = SW.answer(r, fig, TODAY)
            assert o["others"] is False and "Person C" not in o["text"], fig
    waits([("p_keep", "x@example.org")])
    a = SW.answer(run(conn, cfg), "people", TODAY)
    assert a["say"][2] == "You wait most on someone." and a["others"] is False
    waits([])
    a = SW.answer(run(conn, cfg), "people", TODAY)
    assert not any(s.startswith("You wait most") for s in a["say"]) and a["others"] is False


def test_the_new_words_pass_the_checks(conn, cfg, world):
    base = subprocess.run(["git", "show", "dbdd2b1:factotum/spoken.py"], cwd=ROOT, capture_output=True, text=True).stdout
    assert base and '"st_v_' not in base
    assert sorted(k for k in T if k.startswith("st_v_")) == sorted(NEW)
    for k in NEW:
        v = T[k]
        assert not re.search(r"[:;—–\"“”]| - ", v) and not spoken.FORBIDDEN.search(v) and not FORBIDDEN.search(v), k
        assert not re.search(r"[0-9]", re.sub(r"\{\w+\}", "", v)), k
    for w in SW.SPAN_WORDS.values():
        assert not FORBIDDEN.search(w) and not re.search(r"[0-9]", w), w
    octo = custom(conn, cfg, "2026-10-01", "2026-10-31")
    for p in ({}, {"period": "this_week"}, {"period": "all"}, {"split": "project"}):
        r = run(conn, cfg, **p)
        for fig in SW.FIGURE_PANELS:
            for against in (None, octo):
                a = SW.answer(r, fig, TODAY, split=p.get("split", "none"), against=against)
                text = a["text"]
                assert len(text.split()) <= SW.MAX_WORDS, (fig, p, text)
                assert not FORBIDDEN.search(text) and not re.search(r"[:;]", text), (fig, p, text)
                assert not re.findall(r"\d+", re.sub(r"\b(19|20)\d\d\b", "", text)), (fig, p, text)


# ---- the Stats box led by `said` -------------------------------------------------------------------------------------------

SAID = "So far this month. Forty-one came in."


def _box(cfg, tmp_path, monkeypatch, reply, records):
    monkeypatch.setattr(chat, "RUNS_DIR", tmp_path / "runs")

    def stand_in(cfg_, kind, prompt, **kw):
        for r in records:                                    # the tool's own record, as the MCP child writes it
            with open(kw["workdir"] / "stats.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(r) + "\n")
        data = {"reply_md": reply, "proposals": []}
        return RunResult(True, data, json.dumps(data), 0.05, 1000, session_id="S1")
    app = api.create_app(cfg, db_path=str(tmp_path / "t.db"), chat_runner=stand_in)
    return app, TestClient(app)


def test_the_box_is_led_by_said(conn, cfg, world, tmp_path, monkeypatch):
    cases = [  # (the model's reply, the tool's records, what is stored)
        ("You finished 22 of them.", [{"numbers": ["22", "41"], "said": SAID}], f"{SAID}\n\nYou finished 22 of them."),
        (f"{SAID} Most were small.", [{"numbers": ["41"], "said": SAID}], f"{SAID} Most were small."),
        ("You finished 22.", [{"numbers": ["22"], "said": None}], "You finished 22."),
        ("You finished 47 tasks.", [{"numbers": ["22", "41"], "said": SAID}], f"{SAID}\n\n{chat.STATS_WITHHELD}"),
    ]
    for reply, records, stored in cases:
        app, client = _box(cfg, tmp_path, monkeypatch, reply, records)
        with client.stream("POST", "/api/chat/turn", json={"origin": "stats", "text": "How did November go?",
                                                           "stats": {"period": "this_month"}, "search": {"q": ""}}) as resp:
            ev = [json.loads(line[5:]) for line in resp.iter_lines() if line.startswith("data:")]
        res = next(e for e in ev if e["type"] in ("done", "error"))["result"]
        assert res["ok"] and res["reply_md"] == stored, (reply, res)
        assert rows(app.state.conn, "SELECT text FROM chat_messages WHERE id = ?", (res["message_id"],))[0]["text"] == stored


# ---- Task 3's fix round 1: effort asked by project says the projects first; split none is as it was -------------------------

# moved on purpose by 1v's fix pass (L1): this month lies wholly inside the history, so no note is said aloud, and the order
# sentence the note's words had pushed out now fits in the sixty words (nothing shed, so no "More on the Stats tab.")
EFFORT_NONE = ("So far this month. Estimated from task sizes, not yet checked against your answers. Five answers a size are "
               "needed, you have given seven. About ten to thirty hours over the tasks below large, plus five large tasks, from "
               "a few days to several weeks each, not in the hours. Most went to Project B, then Project A.")


def test_effort_by_project_says_the_projects_first_and_split_none_is_as_it_was(conn, cfg, world):
    # split none: word for word what 1s and Task 1 said (the Stats box and `stats --figure effort`)
    assert SW.answer(run(conn, cfg), "effort", TODAY)["text"] == EFFORT_NONE
    # split project: the span, the order, the label; the hours the sixty words may drop; no split rows after it
    a = SW.answer(run(conn, cfg, split="project"), "effort", TODAY, split="project")
    p = run(conn, cfg, split="project")["panels"]["where"]
    assert a["refused"] is None and a["say"][0] == "So far this month."
    assert a["say"][1] == SW._order(p, True) and a["say"][1].startswith("Most went to ")
    assert a["say"][2] == SW._where_label(p, True)
    assert sum(len(s.split()) for s in a["say"]) <= 60
    assert not any(s.startswith(("No project.", "Project A.", "Project B.")) for s in a["say"])
