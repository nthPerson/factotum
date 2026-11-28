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
    assert "Effort: up to 10 hours, estimated from task sizes, not yet checked against your answers." in mine
    own = _section(t, "### Your own commitments")
    assert own == ["1 came due: 1 on time, 0 within a day, 0 late, 0 missed, 0 set aside, 0 let lapse; 0 outside the rate. "
                   "Since November 2026."]
    multi = _section(t, "### Multi-step work")
    assert multi == [
        f"- {HL}, within about a week; recorded in November 2026; kinds: Writing words; skills: Python.",
        "- Multi-step work finished in November 2026, 3 steps, with 1 steps left open, across about 2 weeks; recorded in November 2026.",
        "- A long-term goal reached in November 2026, 1 steps, across about 2 weeks; recorded in November 2026.",
        "- Multi-step work in progress, 1 of 2 steps closed, across about 3 weeks; recorded in November 2026.",
    ], multi
    other = _section(t, "## Other work")
    assert other == ["Tasks finished: 2", "Effort: under 10 hours, estimated from task sizes, not yet checked against your answers."]
    method = _section(t, "## How these numbers are made")
    assert method[:3] == ["- " + SR.WORDS["m_exact"], "- " + SR.WORDS["m_left_out"], "- " + SR.WORDS["m_unnamed"]]
    assert method[-1] == "- Records before November 2026 were imported from your Notion task list. Their finish dates are Notion's and were not checked."
    assert t.count(HL) == 1 and "### Highlights" not in t                  # the goal's highlight stands as its line, once
    # one week: g4's open line (a step done 11-20), b1 only for Birch, no reached goal, no imported note's era change
    w = SR.export(conn, hcfg, TODAY, "2026-11-19", "2026-11-25")
    assert w.state == "ok" and w.frm == "2026-11-19" and w.to == "2026-11-25"
    assert w.text.split("\n")[4] == "Covers 2026-11-19 to 2026-11-25."
    assert _section(w.text, "### Multi-step work") == [
        "- Multi-step work in progress, 1 of 2 steps closed, across about 3 weeks; recorded in November 2026."]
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
