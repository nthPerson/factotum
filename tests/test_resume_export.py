"""Task stats stage 3, Task 2: the resume export's text (`factotum/stats_resume.py`), on a small hand-made world whose figures
were checked by hand (made-up names only), and the export's own rules: nothing set says so, the span rule, the words, and
that it reads only and stands apart from the public bundle."""
import ast
import re
from pathlib import Path

import pytest

import stats_world as W
import tags_world as TW
from factotum import stats_resume as SR
from factotum.db import add_link

ROOT = Path(__file__).resolve().parent.parent
TODAY = W.TODAY
ALDER, BIRCH = "Alder plot", "Birch plot"                 # internal names: never in the text
LABEL, DESC = "Seed Ledger", "Records of the seed trials"
HL = "Planted the first trial beds"
HIGHLIGHT_ROW = ("INSERT INTO highlights (task_id, state, draft, text, public_at, resume_at, rev) "
                 "VALUES (?, 'approved', NULL, ?, NULL, ?, 1)")


def hand_cfg(cfg) -> dict:
    """The fixture's config, tagged as tags_world tags it, with two made-up projects: Alder (resume: detail, named "Seed
    Ledger") and Birch (resume: aggregate). No `public:` line anywhere."""
    c = TW.tag_cfg(cfg)
    c["taxonomy"]["projects"] = list(c["taxonomy"].get("projects") or []) + [
        {"name": ALDER, "area": "Work", "weight": "high", "resume": "detail", "resume_name": LABEL, "resume_description": DESC},
        {"name": BIRCH, "area": "Work", "weight": "medium", "resume": "aggregate"}]
    return c


def hand_world(conn, cfg) -> dict:
    """One imported task (a Notion link, before any batch), then: g1 (Alder) with a step in Alder and one in Birch, both done,
    reached 11-10, with a resume highlight; g2 (Alder) with three steps, two done, reached 11-14; g3 (Alder, long-term) with
    one step, reached 11-18; g4 (Alder) open, one of two steps done 11-20; b1 (Birch) done 11-21; d1 (Alder) a firm date he
    set (11-24), done on 11-23. Tags: s1a writing + python, b1 writing + sql."""
    ids = {"imp": W._task(conn, 1, "Old bed plan", source="Manual", project=ALDER, effort="S", status="done",
                          created_at=W.at("2026-10-01"), completed_at="2026-10-13")}
    add_link(conn, 1, "notion_page", f"{1:032x}", "Notion task row")
    conn.commit()
    W._act(conn, cfg, [{"op": "keep", "task_id": 1}], "ui", "2026-11-01", hh=16)

    def make(day, key, project, effort="S", **f):
        ids[key] = W._act(conn, cfg, [{"op": "create", "fields": dict(name=f"Made-up {key}", project=project, effort=effort, **f)}],
                          "ui", day)["created"][0]

    def link(day, steps, goal):
        W._act(conn, cfg, [{"op": "link", "task_id": ids[s], "fields": {"kind": "part_of", "other": ids[goal]}} for s in steps],
               "ui", day, hh=21)

    def done(day, key):
        W._act(conn, cfg, [{"op": "done", "task_id": ids[key]}], "ui", day, hh=22)

    make("2026-11-02", "g1", ALDER, "M")
    make("2026-11-02", "s1a", ALDER)
    make("2026-11-02", "s1b", BIRCH)
    link("2026-11-02", ("s1a", "s1b"), "g1")
    make("2026-11-03", "g2", ALDER, "M")
    for k in ("s2a", "s2b", "s2c"):
        make("2026-11-03", k, ALDER, "XS")
    link("2026-11-03", ("s2a", "s2b", "s2c"), "g2")
    make("2026-11-04", "g3", ALDER, "M", longterm=1)
    make("2026-11-04", "s3a", ALDER)
    link("2026-11-04", ("s3a",), "g3")
    make("2026-11-05", "g4", ALDER, "M")
    make("2026-11-05", "s4a", ALDER)
    make("2026-11-05", "s4b", ALDER)
    link("2026-11-05", ("s4a", "s4b"), "g4")
    make("2026-11-10", "d1", ALDER, due="2026-11-24", hard=1)
    make("2026-11-11", "b1", BIRCH)
    for day, key in (("2026-11-05", "s1a"), ("2026-11-06", "s1b"), ("2026-11-10", "g1"), ("2026-11-12", "s2a"),
                     ("2026-11-13", "s2b"), ("2026-11-14", "g2"), ("2026-11-15", "s3a"), ("2026-11-18", "g3"),
                     ("2026-11-20", "s4a"), ("2026-11-21", "b1"), ("2026-11-23", "d1")):
        done(day, key)
    TW._tag(conn, ids, "2026-11-25", [("s1a", {"type": ["writing"], "skill": ["python"]}), ("b1", {"type": ["writing"], "skill": ["sql"]})])
    conn.execute(HIGHLIGHT_ROW, (ids["g1"], HL, W.at("2026-11-25")))
    conn.commit()
    return ids


@pytest.fixture
def hcfg(cfg):
    return hand_cfg(cfg)


@pytest.fixture
def hand(conn, hcfg):
    return hand_world(conn, hcfg)


def _section(text: str, head: str) -> list[str]:
    lines = text.split("\n")
    i = lines.index(head)
    out = []
    for ln in lines[i + 1:]:
        if ln.startswith("## ") or (ln.startswith("### ") and head.startswith("### ")):
            break
        if ln:
            out.append(ln)
    return out


def test_the_text_reads_as_the_design_says(conn, hcfg, hand):
    e = SR.export(conn, hcfg, TODAY)
    assert e.state == "ok" and not e.reasons and e.frm is None and e.to == "2026-11-26", e.reasons
    t = e.text
    lines = t.split("\n")
    assert lines[0] == "Private. Built by Factotum from your own task records on 2026-11-26. Check it before pasting it anywhere."
    assert lines[2] == "# Resume context" and lines[4] == "Covers 2026-10-01 to 2026-11-26."
    heads = [ln for ln in lines if ln.startswith("## ")]
    assert heads == ["## All the work counted here", f"## {LABEL}", "## Other work", "## How these numbers are made"]
    assert ALDER not in t and BIRCH not in t and "Made-up" not in t and "seed-ledger" not in t
    # All the work: 12 finished (Alder 10 with the imported one, Birch 2), kinds and skills with their unnamed part
    assert _section(t, "## All the work counted here")[0] == "Tasks finished: 12, 2 of them in work not named here"
    assert _section(t, "### Kinds of work") == ["- Writing words: 2, 1 of them in work not named here"]
    assert _section(t, "### Skills") == ["- Databases: 1, 1 of them in work not named here", "- Python: 1"]
    mine = _section(t, f"## {LABEL}")
    assert mine[0] == DESC and mine[1] == "Active from October 2026 to November 2026."
    assert "Tasks finished: 10" in mine and "Kinds of work: Writing words 1 of 1 (100%)." in mine and "Skills: Python 1." in mine
    # the fix pass moved these four pins on purpose: the effort line says its base (item 1), a highlighted goal keeps its month
    # and steps (item 4), an open line has no span (item 8), and 1 reads "1 step" (item 10)
    assert ("Effort: up to 10 hours for 7 of the 10 tasks finished, estimated from task sizes, not yet checked against your "
            "answers; the other 3 are not in the hours (no size, no close day of their own, or counted through their steps).") in mine
    own = _section(t, "### Your own commitments")
    assert own == ["1 came due: 1 on time, 0 within a day, 0 late, 0 missed, 0 set aside, 0 let lapse; 0 outside the rate. "
                   "Since November 2026."]
    multi = _section(t, "### Multi-step work")
    assert multi == [
        f"- {HL}; finished in November 2026, 2 steps, within about a week; recorded in November 2026; kinds: Writing words; "
        "skills: Python.",
        "- Multi-step work finished in November 2026, 3 steps, with 1 step left open, across about 2 weeks; recorded in November 2026.",
        "- A long-term goal reached in November 2026, 1 step, across about 2 weeks; recorded in November 2026.",
        "- Multi-step work in progress, 1 of 2 steps closed; recorded in November 2026.",
    ], multi
    other = _section(t, "## Other work")
    assert other == ["Tasks finished: 2", "Effort: under 10 hours for all 2 tasks finished, estimated from task sizes, not yet "
                                          "checked against your answers."]
    method = _section(t, "## How these numbers are made")
    assert method[:3] == ["- " + SR.WORDS["m_exact"], "- " + SR.WORDS["m_left_out"], "- " + SR.WORDS["m_unnamed"]]
    assert method[-1] == "- Records before November 2026 were imported from your Notion task list. Their finish dates are Notion's and were not checked."
    assert t.count(HL) == 1 and "### Highlights" not in t                  # the goal's highlight stands as its line, once
    # one week: g4's open line (a step done 11-20), b1 only for Birch, no reached goal, no imported note's era change
    w = SR.export(conn, hcfg, TODAY, "2026-11-19", "2026-11-25")
    assert w.state == "ok" and w.frm == "2026-11-19" and w.to == "2026-11-25"
    assert w.text.split("\n")[4] == "Covers 2026-11-19 to 2026-11-25."
    assert _section(w.text, "### Multi-step work") == [
        "- Multi-step work in progress, 1 of 2 steps closed; recorded in November 2026."]
    assert _section(w.text, "## All the work counted here")[0] == "Tasks finished: 3, 1 of them in work not named here"
    assert _section(w.text, "### Your own commitments") == [
        "1 came due: 1 on time, 0 within a day, 0 late, 0 missed, 0 set aside, 0 let lapse; 0 outside the rate."]   # no "Since"
    assert HL not in w.text                                                   # its anchor closed before the span


def test_nothing_set_says_so_and_builds_nothing(conn, cfg, monkeypatch):
    """His config's shape tonight: no `resume:` line anywhere. One sentence, nothing read or built."""
    W.build(conn, cfg)
    monkeypatch.setattr(SR, "inputs", lambda *a, **k: pytest.fail("nothing may be read"))
    e = SR.export(conn, cfg, TODAY)
    assert (e.state, e.text, e.reasons, e.conflicts, e.cut) == ("nothing_visible", SR.WORDS["nothing"], [], [], 0)
    assert SR.WORDS["nothing"].startswith("No project is set for the resume yet.")


def test_the_span_rule():
    assert SR.span(None, None) == (None, None) == SR.span("", " ")
    assert SR.span("2026-11-01", "2026-11-01") == ("2026-11-01", "2026-11-01")              # one day alone
    for frm, to in (("2026-11-01", None), (None, "2026-11-01"), ("2026-11-31", "2026-12-01"), ("yesterday", "2026-11-01"),
                    ("2026-11-02", "2026-11-01"), ("2026-1-01", "2026-11-01")):
        with pytest.raises(ValueError) as e:
            SR.span(frm, to)
        assert str(e.value) == SR.WORDS["bad_span"], (frm, to)


FORBIDDEN = re.compile(r"worked|logged|spent|weekend|day off|working week|blocked|dependenc|verified|accurate", re.I)
RANKING = re.compile(r"\b(best|worst|top|rank|ranked|ranking|score|better|worse|leader)\b", re.I)


def test_the_words_pass_the_forbidden_list():
    for k, v in SR.WORDS.items():
        low = v.replace("marked as being worked on", "")              # the one allowed phrase, taken out first
        assert not FORBIDDEN.search(low) and not RANKING.search(v), k
    assert SR.WORDS["first"] == "Private. Built by Factotum from your own task records on {day}. Check it before pasting it anywhere."
    assert SR.WORDS["refused_tool"] == ("The resume settings in the config file need putting right before this can be built; the "
                                        "Stats tab's Resume context says what.")
    for k in ("covers", "all_head", "finished", "not_named", "multi_done", "goal_done", "multi_open", "goal_open", "from_answers",
              "from_sizes", "large", "meetings", "came", "imported_outside", "other_work", "method", "m_imported", "nothing",
              "walk_failed", "name_hidden", "project_hidden", "free_hidden", "bad_span", "cut"):
        assert k in SR.WORDS


def _imports(path: Path) -> set[str]:
    out = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom):
            out |= {f"{node.module or ''}.{a.name}".lstrip(".") for a in node.names} | {node.module or ""}
        elif isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
    return out


def test_stats_public_never_imports_stats_resume_and_the_export_writes_nothing():
    assert not any("stats_resume" in n for n in _imports(ROOT / "factotum" / "stats_public.py"))
    src = (ROOT / "factotum" / "stats_resume.py").read_text(encoding="utf-8")
    for bad in ("open(", "os.", "Path.write", ".write_text", ".write_bytes", "commit(", "INSERT", "UPDATE ", "DELETE", "set_setting",
                "log_run", "egress"):
        assert bad not in src, bad
    assert "stats_resume" not in (ROOT / "factotum" / "stats_publish.py").read_text(encoding="utf-8")


def test_his_words_cannot_change_the_documents_structure(conn, hcfg, hand):
    """A description or highlight holding a line break, a leading `#`, a list mark, a Markdown link, a tag or a fence is written
    as one escaped line: the headings stay the export's own and the walk still passes."""
    assert SR.md("# Big\n[x](http://example.invalid) <i>t</i>") == "\\# Big \\[x\\](http://example.invalid) \\<i\\>t\\</i\\>"
    assert SR.md("1. first") == "1\\. first" and SR.md("- item") == "\\- item" and SR.md("```") == "\\`\\`\\`"
    assert SR.md("===") == "\\===" and SR.md("a b\r\nc") == "a b c"
    hcfg["taxonomy"]["projects"][-2]["resume_description"] = "1. Beds [see](http://example.invalid) <b>x</b> # end"
    conn.execute(HIGHLIGHT_ROW, (hand["d1"], "Done early\n## Not a heading\n```", W.at("2026-11-25")))
    conn.commit()
    e = SR.export(conn, hcfg, TODAY)
    assert e.state == "ok", e.reasons
    lines = e.text.split("\n")
    assert [ln for ln in lines if ln.startswith("#")] == [
        "# Resume context", "## All the work counted here", "### Kinds of work", "### Skills", f"## {LABEL}",
        "### Your own commitments", "### Multi-step work", "### Highlights", "## Other work", "## How these numbers are made"]
    assert "1\\. Beds \\[see\\](http://example.invalid) \\<b\\>x\\</b\\> \\# end" in lines
    assert "- Done early \\#\\# Not a heading \\`\\`\\`" in lines


# ---- the fix pass (2026-11-27) -----------------------------------------------------------------------------------------------

CEDAR, CEDAR_LABEL = "Cedar plot", "Cedar Notes"            # made up: a detail project whose finished work is all outside the hours


def _done(conn, cfg, project, n, day, effort=None, bucket=None) -> list[int]:
    """`n` made-up tasks of `project` (no size unless `effort`), made 11-01 and done on `day`, each answered `bucket` if given."""
    fields = lambda i: dict(name=f"Made-up extra {project} {i}", project=project, **({"effort": effort} if effort else {}))
    ids = W._act(conn, cfg, [{"op": "create", "fields": fields(i)} for i in range(n)], "ui", "2026-11-01")["created"]
    W._act(conn, cfg, [{"op": "done", "task_id": t} for t in ids], "ui", day, hh=22)
    if bucket:
        W._act(conn, cfg, [{"op": "time_answer", "task_id": t, "fields": {"bucket": bucket, "how": "later"}} for t in ids], "ui", day, hh=23)
    return ids


def _effort_of(text: str, head: str) -> str:
    return next(ln for ln in _section(text, head) if ln.startswith("Effort:"))


def test_the_effort_line_says_its_base(conn, hcfg, hand):
    """Item 1 (§16.7, nothing left out silently): the reviewer's case. Seed Ledger's 10 finished tasks, 7 of them in the hours
    (its three goals are counted through their steps); then 20 more finished with no size: the hours are the same, the line
    now says they are for 7 of the 30 and that 23 are not in them, so "Tasks finished: 30" beside it cannot read as 30 tasks
    in those hours. The engine's counts (resume only) add up to the finished count, row by row and in all. A detail project
    whose finished tasks are all outside the hours says so and gives no hours; Other work the same."""
    from factotum import stats
    before = _effort_of(SR.export(conn, hcfg, TODAY).text, f"## {LABEL}")
    assert before.startswith("Effort: up to 10 hours for 7 of the 10 tasks finished, ") and "; the other 3 are not in the hours" in before
    _done(conn, hcfg, ALDER, 20, "2026-11-24")
    t = SR.export(conn, hcfg, TODAY).text
    mine = _section(t, f"## {LABEL}")
    after = _effort_of(t, f"## {LABEL}")
    assert "Tasks finished: 30" in mine and after != before
    assert after == ("Effort: up to 10 hours for 7 of the 30 tasks finished, estimated from task sizes, not yet checked against "
                     "your answers; the other 23 are not in the hours (no size, no close day of their own, or counted through "
                     "their steps).")
    res = stats.compute(stats.select(stats.read(conn, hcfg), hcfg, "resume"), hcfg, {"period": "all"}, TODAY, audience="resume")
    where, months = res["panels"]["where"], res["panels"]["months"]
    for r in where["rows"]:
        assert r["finished"] == r["in_hours"] + r["large"] + r["not_in_hours"] == months["projects"][r["key"]]["finished"], r
        assert r["in_hours"] == r["tasks"]
    assert (where["finished"], where["in_hours"], where["not_in_hours"]) == (32, 9, 23)
    assert where["finished"] == res["panels"]["flow"]["figures"]["finished"] == where["in_hours"] + where["large"] + where["not_in_hours"]
    # a detail project with nothing in the hours; Other work with nothing in the hours (a span holding one unsized task of Birch)
    hcfg["taxonomy"]["projects"].append({"name": CEDAR, "area": "Work", "weight": "low", "resume": "detail", "resume_name": CEDAR_LABEL})
    _done(conn, hcfg, CEDAR, 2, "2026-11-24")
    t = SR.export(conn, hcfg, TODAY).text
    cedar = _section(t, f"## {CEDAR_LABEL}")
    assert cedar[1:3] == ["Tasks finished: 2", "Effort: not estimated; the 2 tasks finished are not in the hours (no size, no close day "
                                              "of their own, or counted through their steps)."], cedar
    assert not any("hours for" in ln for ln in cedar)
    _done(conn, hcfg, BIRCH, 1, "2026-11-25")
    one = SR.export(conn, hcfg, TODAY, "2026-11-25", "2026-11-25").text
    assert _section(one, "## Other work") == ["Tasks finished: 1", "Effort: not estimated; the 1 task finished is not in the hours "
                                                                   "(no size, no close day of its own, or counted through its steps)."]


def test_the_answers_are_counted_once_in_the_method_notes(conn, hcfg, hand):
    """Item 2: Seed Ledger has 30 S and 10 M answers in the span; Other work holds one unanswered S task. Each project's line
    says "estimated from your answers" with no number (the panel's 40 is not Other work's); the number is said once, in the
    method notes."""
    _done(conn, hcfg, ALDER, 30, "2026-11-25", "S", "hour")
    _done(conn, hcfg, ALDER, 10, "2026-11-25", "M", "few_hours")
    _done(conn, hcfg, BIRCH, 1, "2026-11-25", "S")
    t = SR.export(conn, hcfg, TODAY, "2026-11-24", "2026-11-25").text
    mine, other = _effort_of(t, f"## {LABEL}"), _effort_of(t, "## Other work")
    assert mine.startswith("Effort: about ") and mine.endswith(" hours for all 40 tasks finished, estimated from your answers."), mine
    assert other == "Effort: under 10 hours for the 1 task finished, estimated from your answers.", other
    assert "- Effort ranges are estimated from your answers on 40 tasks." in _section(t, "## How these numbers are made")
    assert t.count("answers on") == 1 and "answers on" not in mine + other
    assert "answers on" not in SR.export(conn, hcfg, TODAY).text           # all time: XS is not checked, so no answers are said


def test_a_highlighted_goal_keeps_its_month_and_steps(conn, hcfg, hand):
    """Items 4 and 8: a reached goal with a resume highlight says his words as he ended them, then the month reached and its
    steps, then the tails; a long-term one says so; an open line has no span (pinned in the first test too)."""
    conn.execute("UPDATE highlights SET text = ? WHERE task_id = ?", (HL + ".", hand["g1"]))
    conn.execute(HIGHLIGHT_ROW, (hand["g3"], "Kept the long trial going", W.at("2026-11-25")))
    conn.commit()
    multi = _section(SR.export(conn, hcfg, TODAY).text, "### Multi-step work")
    assert multi[0] == (f"- {HL}. Finished in November 2026, 2 steps, within about a week; recorded in November 2026; kinds: "
                        "Writing words; skills: Python.")
    assert "- Kept the long trial going; a long-term goal reached in November 2026, 1 step, across about 2 weeks; recorded in November 2026." in multi
    assert multi[-1] == "- Multi-step work in progress, 1 of 2 steps closed; recorded in November 2026."


def test_a_count_of_one_reads_right():
    """Item 10: every counted noun the text can hold reads right at 1, through one helper and paired words."""
    assert [SR._count(n, w) for n, w in ((1, "step"), (2, "step"), (1, "task"), (1, "hour"), (1, "week"), (1, "day"), (0, "day"))] == \
        ["1 step", "2 steps", "1 task", "1 hour", "1 week", "1 day", "0 days"]
    line = {"kind": "multi_done", "month": "2026-11", "steps": 1, "closed": 0, "left_open": 1, "weeks": 2, "recorded": None,
            "kinds": [], "skills": []}
    assert SR._multi_text(line) == "- Multi-step work finished in November 2026, 1 step, with 1 step left open, across about 2 weeks."
    assert SR._multi_text(dict(line, kind="multi_open", left_open=0, weeks=None)) == "- Multi-step work in progress, 0 of 1 step closed."
    e = {"form": "up_to", "lo": 0, "hi": 12, "at_least": False, "how": "from_sizes", "large": 1, "finished": 3, "in_hours": 1, "rest": 1}
    assert SR._effort_line(e) == ("Effort: up to 12 hours for 1 of the 3 tasks finished, estimated from task sizes, not yet checked "
                                  "against your answers; plus 1 large task, a few days to several weeks; the other 1 is not in the "
                                  "hours (no size, no close day of its own, or counted through its steps).")
    assert SR._effort_line(dict(e, form=None, finished=2)) == ("Effort: a large task, a few days to several weeks, for 1 of the 2 "
                                                               "tasks finished; the other 1 is not in the hours (no size, no close "
                                                               "day of its own, or counted through its steps).")
    own = SR._class_lines([{"cls": "own", "came": 1, "rate_out": 0, "on_time": 0, "within_day": 0, "late": 1, "missed": 0,
                            "aside": 0, "dropped_after": 0, "lapsed": 0, "usual": 1}], None, 0)
    assert own[2].endswith("; 0 outside the rate. Late ones were usually a day late.")
    said = SR._class_lines([], None, 1)
    assert said[2] == "Before that, 1 outside deadline closed as recorded by the tools of the time."
    text = SR.render({"day": "2026-11-26", "from": "2026-11-01", "to": "2026-11-26", "cut": 1, "answers": 1,
                      "all": {"finished": 1, "other": 0, "kinds": [], "skills": [], "signals": []}, "projects": [], "other": None,
                      "imported": None})
    assert "1 row was left out to keep this short; the Stats tab's Resume context has it." in text
    assert "- Effort ranges are estimated from your answers on 1 task." in text
    for k, v in SR.WORDS.items():                          # no fixed word holds a figure 1 beside a plural noun
        assert not re.search(r"\b1 (steps|tasks|hours|weeks|days|rows|deadlines|projects)\b", v), k



def test_the_imported_line_under_its_own_heading_is_all_fixed_words():
    """A project with imported outside deadlines and no lived one writes the imported sentence at a line's start, stripped:
    the walk must still account for every word of it (the export refused itself on real data, 2026-11-27)."""
    for n in (1, 3):
        text = "\n".join(SR._class_lines([], None, n))
        assert "Before that" in text
        assert SR.walk(text, [], [], {}) == []
