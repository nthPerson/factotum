"""Task stats stage 3, Task 2: the export's three thin callers. The route `GET /api/stats/resume` (JSON for the page, or the
Markdown download), the read-only tool `stats_resume` (Chat, the connector, the planner skill; never the voice), and
`python -m factotum stats --resume`: one text on all three, the route's answers and statuses, where the tool is listed, that
it writes nothing and fits its budget, and that the command reads only. The world is tests/resume_world.py's (made-up names)."""
import json
import sqlite3
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import resume_world as RW
import stats_world as W
import tags_world as TW
from factotum import api, batches, chat, mcp_server as M, reminders, stats_resume as SR
from factotum.db import connect

from test_resume_scrub import Surfaces, tool_answer      # noqa: E402  (the five surfaces, one helper)

TODAY = W.TODAY
NOW = datetime(2026, 11, 26, 9, 0)


@pytest.fixture(autouse=True)
def fixed_day(monkeypatch):
    monkeypatch.setattr(reminders, "local_now", lambda c: NOW)


@pytest.fixture
def rcfg(cfg):
    return RW.resume_cfg(cfg)


@pytest.fixture
def world(conn, rcfg):
    return RW.build(conn, rcfg)


def test_the_route_the_tool_and_the_command_give_one_text(conn, rcfg, world, tmp_path, monkeypatch, capsys):
    """Class test 4: the route's text, the download's bytes, the tool's text (dispatch and /mcp) and the command's stdout are
    one text, byte for byte, for all time and for a span; the route's `from`, `to` and `file` are the export's."""
    s = Surfaces(conn, rcfg, tmp_path, monkeypatch, capsys)
    for frm, to in ((None, None), ("2026-11-20", "2026-11-26")):
        got = s.call(frm, to)
        route = json.loads(got["route"])
        e = SR.export(conn, rcfg, TODAY, frm, to)
        assert route == {"state": "ok", "from": frm, "to": to or "2026-11-26", "text": e.text, "file": SR.file_name(e)}
        tool = tool_answer(got["dispatch"])
        assert tool == tool_answer(got["mcp"]) == {"text": e.text, "from": frm, "to": to or "2026-11-26", "cut": 0}
        assert got["md"] == e.text == got["command"] and got["code"] == "0"
    assert SR.file_name(SR.export(conn, rcfg, TODAY)) == "resume-context-start-to-2026-11-26.md"


def test_the_route_answers_400_and_409_and_never_401(conn, cfg, rcfg, world, tmp_path):
    conn.commit()
    client = TestClient(api.create_app(rcfg, db_path=str(tmp_path / "t.db")))
    for q in ({"from": "2026-11-01"}, {"to": "2026-11-01"}, {"from": "2026-11-31", "to": "2026-12-01"},
              {"from": "2026-11-20", "to": "2026-11-01"}, {"from": "yesterday", "to": "2026-11-01"}):
        for fmt in ({}, {"format": "md"}):
            r = client.get("/api/stats/resume", params=dict(q, **fmt))
            assert r.status_code == 400 and r.json() == {"detail": SR.WORDS["bad_span"]}, q
    r = client.get("/api/stats/resume", params={"from": "", "to": ""})                       # blank is absent: all time
    assert r.status_code == 200 and r.json()["state"] == "ok" and r.json()["from"] is None
    nothing = TestClient(api.create_app(cfg, db_path=str(tmp_path / "t.db")))                 # no `resume:` line anywhere
    r = nothing.get("/api/stats/resume")
    assert r.status_code == 200 and r.json() == {"state": "nothing_visible", "text": SR.WORDS["nothing"]}
    r = nothing.get("/api/stats/resume", params={"format": "md"})
    assert r.status_code == 409 and r.json() == {"detail": SR.WORDS["nothing"]}
    bad = TestClient(api.create_app(RW.set_resume(rcfg, RW.B, "bogus"), db_path=str(tmp_path / "t.db")))
    r = bad.get("/api/stats/resume")
    assert r.status_code == 200 and r.json() == {"state": "refused", "reasons": ["Project B has resume: bogus; use detail, aggregate or none."],
                                                 "private": {"conflicts": []}}
    r = bad.get("/api/stats/resume", params={"format": "md"})
    assert r.status_code == 409 and r.json() == {"detail": SR.WORDS["refused_tool"]}
    assert ("GET", "/api/stats/resume") not in api.PRESS_ROUTES and not any(k[1] == "/api/stats/resume" for k in api.NOT_PRESS)


def test_the_download_is_markdown_with_its_name(conn, rcfg, world, tmp_path):
    conn.commit()
    client = TestClient(api.create_app(rcfg, db_path=str(tmp_path / "t.db")))
    r = client.get("/api/stats/resume", params={"from": "2026-11-01", "to": "2026-11-26", "format": "md"})
    assert r.status_code == 200
    assert r.headers["content-type"] == "text/markdown; charset=utf-8"
    # the fix pass (item 5) moved this pin on purpose: the name is the span the text covers ("Covers 2026-11-02 to …": the
    # world's records start on 11-02), no longer the day asked
    assert r.headers["content-disposition"] == 'attachment; filename="resume-context-2026-11-02-to-2026-11-26.md"'
    assert r.headers["cache-control"] == "no-store"
    assert r.content == SR.export(conn, rcfg, TODAY, "2026-11-01", "2026-11-26").text.encode("utf-8")


def test_the_tool_is_listed_where_the_design_says(conn, rcfg):
    t = next(t for t in M.TOOLS if t["name"] == "stats_resume")
    assert t["annotations"] == M.READ_ONLY and not t["skill_only"] and not t["assistant_only"] and not t["apply_only"]
    assert t["description"] == M.RESUME_DESC and t["inputSchema"]["required"] == []
    assert t["inputSchema"]["properties"] == {"from": {"type": "string", "description": "YYYY-MM-DD"},
                                              "to": {"type": "string", "description": "YYYY-MM-DD"}}
    names = [x["name"] for x in M.TOOLS]
    assert names.index("stats_resume") == names.index("tasks_stats") + 1                     # declared beside tasks_stats
    assert "mcp__factotum__stats_resume" in chat.allowed_tools() and chat.FRIENDLY["stats_resume"] == "Reading the resume context"
    assert "stats_resume" not in M.ASSISTANT_TOOLS and len(M.ASSISTANT_TOOLS) == 31 and M.STATS_TOOLS == ("assistant_stats",)
    for allowed in (None, set(M.ASSISTANT_TOOLS) | set(M.STATS_TOOLS) | {"stats_resume"}):     # an aloud session, either mode
        aloud = SimpleNamespace(allowed=allowed, source="assistant", may_apply=lambda: False)
        assert not M._offered(aloud, t), allowed
    c = connect(":memory:")
    ctx = M.Context(c, rcfg, today=TODAY, source="assistant", allowed=set(M.ASSISTANT_TOOLS) | {"stats_resume"})
    listed = [x["name"] for x in M.dispatch(ctx, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]]
    assert "stats_resume" not in listed
    ctx = M.Context(c, rcfg, today=TODAY, source="connector")
    assert "stats_resume" in [x["name"] for x in M.dispatch(ctx, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]]


def test_the_tool_writes_nothing(conn, rcfg, world, tmp_path):
    conn.commit()
    c = connect(tmp_path / "t.db")
    ctx = M.Context(c, rcfg, today=TODAY)
    before = c.total_changes
    counts = lambda: {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("runs", "settings", "egress", "batches")}
    was = counts()
    out = M.stats_resume_tool(ctx, {"from": "2026-11-01", "to": "2026-11-26"})
    assert set(out) == {"text", "from", "to", "cut"} and out["text"].startswith("Private.")
    assert c.execute("PRAGMA query_only").fetchone()[0] == 1 and c.total_changes == before and counts() == was
    with pytest.raises(M.ToolError) as e:
        M.stats_resume_tool(ctx, {"from": "2026-11-01"})
    assert str(e.value) == SR.WORDS["bad_span"]
    c.close()


def _skill_rows(text: str) -> int:
    """All the work's skill rows plus the items of every project's Skills line."""
    lines = text.split("\n")
    i = lines.index("### Skills")
    rows = 0
    for ln in lines[i + 2:]:
        if not ln.startswith("- "):
            break
        rows += 1
    return rows + sum(len(ln[len("Skills: "):].split(", ")) for ln in lines if ln.startswith("Skills: "))


def test_the_tool_fits_its_budget(conn, rcfg, world, monkeypatch):
    """60 skills of 40-character names, on 60 finished tasks of A: the tool's answer is under TOOL_BUDGET as it stands (the
    whole text is about a third of it, nothing cut). With the budget held below the text's size, whole skill rows are cut
    from the end of the longest list until it fits: `cut` counts them, the cut sentence says so, and every heading, total,
    commitment, multi-step line and method note stays."""
    keys = [f"made_up_skill_{i:02d}" for i in range(60)]
    cfg = dict(rcfg, taxonomy=dict(rcfg["taxonomy"], skills=rcfg["taxonomy"]["skills"] + [
        {"key": k, "name": f"Made-up skill number {i:02d} with a long name"} for i, k in enumerate(keys)]))
    assert all(len(x["name"]) == 40 for x in cfg["taxonomy"]["skills"][-60:])
    made = W._act(conn, cfg, [{"op": "create", "fields": {"name": f"Grown task {i}", "project": RW.A, "effort": "S"}}
                              for i in range(60)], "ui", "2026-11-24")["created"]
    W._act(conn, cfg, [{"op": "done", "task_id": t} for t in made], "ui", "2026-11-24", hh=21)
    tag_keys = {lst: ks | (frozenset(keys) if lst == "skill" else frozenset()) for lst, ks in TW.WRITE_KEYS.items()}
    res = batches.apply(conn, [{"op": "tag", "task_id": t, "fields": {"lists": {"skill": [keys[i]]}}} for i, t in enumerate(made)],
                        "tagging", cause={"versions": {"skill": "b" * 12}}, tag_keys=tag_keys)
    assert not res["skipped"], res["skipped"]
    conn.commit()
    full = SR.export(conn, cfg, TODAY)
    assert full.state == "ok" and full.cut == 0 and full.text.count("Made-up skill number") == 120     # All the work's and A's
    out = M.stats_resume_tool(M.Context(conn, cfg, today=TODAY), {})
    assert out["cut"] == 0 and out["text"] == full.text and len(json.dumps(out, ensure_ascii=False)) <= M.TOOL_BUDGET
    budget = len(json.dumps(out, ensure_ascii=False)) - 2000
    monkeypatch.setattr(M, "TOOL_BUDGET", budget)
    out = M.stats_resume_tool(M.Context(conn, cfg, today=TODAY), {})
    assert len(json.dumps(out, ensure_ascii=False)) <= budget and out["cut"] > 0
    assert SR.WORDS["cut"].format(n=out["cut"]) in out["text"]
    assert _skill_rows(full.text) - _skill_rows(out["text"]) == out["cut"]               # whole rows, each counted once
    keep = [ln for ln in full.text.split("\n") if ln.startswith(("#", "Tasks finished", "Effort", "- Multi", "- A long", "- Every",
                                                                     "- Projects", "- Records"))
            or " came due: " in ln]
    assert keep and all(ln in out["text"].split("\n") for ln in keep)


def test_the_tool_records_its_figures_for_the_box(conn, rcfg, world, tmp_path):
    """A chat turn's child records the digit runs of the text it returned, so a Stats-box reply that quotes them is not
    withheld (ruling a9); nothing set records the sentence's (none)."""
    conn.commit()
    c = connect(tmp_path / "t.db")
    ctx = M.Context(c, rcfg, today=TODAY, run_dir=tmp_path / "run")
    out = M.stats_resume_tool(ctx, {"from": "2026-11-20", "to": "2026-11-26"})
    rec = M.stats_calls(tmp_path / "run")
    assert len(rec) == 1 and rec[0]["said"] is None and {"2026", "11", "20", "26"} <= set(rec[0]["numbers"])
    finished = next(ln for ln in out["text"].split("\n") if ln.startswith("Tasks finished:")).split(": ")[1].split(",")[0]
    assert finished in rec[0]["numbers"]
    assert chat.figures_unbacked(f"You finished {finished} tasks in that week.", rec[0]["numbers"]) == []
    c.close()


def test_the_command_reads_only_and_never_migrates(conn, rcfg, world, tmp_path, monkeypatch, capsys):
    from factotum import __main__ as MAIN
    s = Surfaces(conn, rcfg, tmp_path, monkeypatch, capsys)

    def cli(db, *argv):
        monkeypatch.setenv("FACTOTUM_DB", str(db))
        monkeypatch.setenv("FACTOTUM_CONFIG", str(s.yaml))
        capsys.readouterr()
        code = MAIN.main(["stats", "--resume", *argv])
        out = capsys.readouterr()
        return code, out.out, out.err
    code, _, err = cli(tmp_path / "none.db")
    assert code == 2 and "stats: no database at" in err and not (tmp_path / "none.db").exists()
    for argv in (["--from", "2026-11-01"], ["--from", "2026-11-01", "--to", "yesterday"]):
        code, _, err = cli(tmp_path / "t.db", *argv)
        assert code == 2 and err.strip() == SR.WORDS["bad_span"], argv
    for argv in (["--period", "all"], ["--json"], ["--compare"], ["--split", "project"], ["--panel", "flow"],
                 ["--figure", "finished"], ["--bundle", str(tmp_path)]):
        code, _, err = cli(tmp_path / "t.db", *argv)
        assert code == 2 and err.strip() == MAIN.RESUME_ONLY, argv
    copy = tmp_path / "copy.db"
    dst = sqlite3.connect(copy)
    conn.backup(dst)
    dst.close()

    def shape(p):
        c = sqlite3.connect(p)
        try:
            return (c.execute("PRAGMA user_version").fetchone()[0], sorted(r[0] for r in c.execute("SELECT name FROM sqlite_master")),
                    c.execute("SELECT COUNT(*) FROM batches").fetchone()[0])
        finally:
            c.close()
    before = shape(copy)
    code, out, _ = cli(copy)
    assert code == 0 and shape(copy) == before and out == SR.export(conn, rcfg, TODAY).text
    old = tmp_path / "old.db"
    dst = sqlite3.connect(old)
    conn.backup(dst)
    dst.execute("DROP TABLE recordings")
    dst.commit()
    dst.close()
    code, out, _ = cli(old)
    assert code == 1 and out.startswith("stats reads only and this database is older than this code")


# ---- the fix pass (2026-11-27) -----------------------------------------------------------------------------------------------

def test_the_span_said_is_the_span_covered(conn, cfg, rcfg, world, tmp_path, monkeypatch, capsys):
    """Item 5: asked for 2025-01-01 to 2027-03-01, the text covers less; the route's and the tool's `from` / `to`, the file's
    name and the download's name are the days the text says it covers. Nothing set and refused keep the days asked; all time
    keeps `from` null."""
    import re
    s = Surfaces(conn, rcfg, tmp_path, monkeypatch, capsys)
    got = s.call("2025-01-01", "2027-03-01")
    route = json.loads(got["route"])
    frm, to = re.fullmatch(r"Covers (\S+) to (\S+)\.", route["text"].split("\n")[4]).groups()
    assert (frm, to) != ("2025-01-01", "2027-03-01") and to == "2026-11-26"
    assert (route["from"], route["to"], route["file"]) == (frm, to, f"resume-context-{frm}-to-{to}.md")
    for name in ("dispatch", "mcp"):
        t = tool_answer(got[name])
        assert (t["from"], t["to"], t["cut"]) == (frm, to, 0), name
    e = SR.export(conn, rcfg, TODAY, "2025-01-01", "2027-03-01")
    assert (e.frm, e.to) == (frm, to)
    r = s.client.get("/api/stats/resume", params={"from": "2025-01-01", "to": "2027-03-01", "format": "md"})
    assert r.headers["content-disposition"] == f'attachment; filename="resume-context-{frm}-to-{to}.md"'
    none = SR.export(conn, cfg, TODAY, "2025-01-01", "2027-03-01")
    bad = SR.export(conn, RW.set_resume(rcfg, RW.B, "bogus"), TODAY, "2025-01-01", "2027-03-01")
    assert (none.state, none.frm, none.to) == ("nothing_visible", "2025-01-01", "2027-03-01")
    assert (bad.state, bad.frm, bad.to) == ("refused", "2025-01-01", "2027-03-01")
    whole = SR.export(conn, rcfg, TODAY)
    assert whole.frm is None and whole.to == "2026-11-26"


DESC40 = ("Notes on the seed trials and their raised beds, kept week by week through the season, with every bed measured, "
          "watered and written up, so the next season starts from what this one found out")


def _wide(conn, cfg, highlights: int) -> dict:
    """The reviewer's made-up world (item 6): 40 resume-detail projects, each with a description of 180 characters and
    `highlights` resume highlights on its one finished task, which carries 5 of 200 skills (40-character names)."""
    keys = [f"made_up_skill_{i:03d}" for i in range(200)]
    desc = (DESC40 + " " * 200)[:180]
    projects = [{"name": f"Wide project {i:02d}", "area": "Work", "weight": "low", "resume": "detail",
                 "resume_name": f"Grove label {i:02d}", "resume_description": desc} for i in range(40)]
    c = dict(cfg, taxonomy=dict(cfg["taxonomy"], projects=list(cfg["taxonomy"]["projects"]) + projects,
                                skills=cfg["taxonomy"]["skills"] + [{"key": k, "name": f"Made-up skill number {i:03d} with long name"}
                                                                    for i, k in enumerate(keys)]))
    made = W._act(conn, c, [{"op": "create", "fields": {"name": f"Wide task {i}", "project": p["name"], "effort": "S"}}
                            for i, p in enumerate(projects)], "ui", "2026-11-20")["created"]
    W._act(conn, c, [{"op": "done", "task_id": t} for t in made], "ui", "2026-11-24", hh=21)
    tag_keys = {lst: ks | (frozenset(keys) if lst == "skill" else frozenset()) for lst, ks in TW.WRITE_KEYS.items()}
    res = batches.apply(conn, [{"op": "tag", "task_id": t, "fields": {"lists": {"skill": keys[5 * i:5 * i + 5]}}} for i, t in enumerate(made)],
                        "tagging", cause={"versions": {"skill": "b" * 12}}, tag_keys=tag_keys)
    assert not res["skipped"], res["skipped"]
    words = "Raised the seed beds and recorded every trial row by hand for the season notes, then wrote them up for the "
    for i, t in enumerate(made):
        for j in range(highlights):
            text = (f"{words}garden team, part {j} of bed {i:02d}, " + "with the long notes kept " * 4).strip() + "."
            conn.execute("INSERT INTO highlights (task_id, state, draft, text, public_at, resume_at, rev) VALUES (?, 'approved', NULL, ?, NULL, ?, 1)",
                         (t, text, W.at("2026-11-25")))
    conn.commit()
    return c


def _dispatch(conn, cfg) -> tuple[str, dict]:
    raw = json.dumps(M.dispatch(M.Context(conn, cfg, today=TODAY), {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                                                      "params": {"name": "stats_resume", "arguments": {}}}),
                     ensure_ascii=False)
    return raw, tool_answer(raw)                     # json.loads of the result's text: whole JSON, or this raises


def test_the_tool_always_answers_whole_json_under_its_budget(conn, rcfg, world, monkeypatch):
    """Item 6 (Task 2's review): the reviewer's two cases. 40 detail projects with a 180-character description and one
    highlight each, plus 200 skills: the text alone is over TOOL_BUDGET (about 47,000 characters); the tool leaves out whole
    rows and answers whole JSON under the budget with `cut` > 0, every heading, total, effort line and method note kept. With
    four long highlights each (about 76,000): after every row, whole lines go (multi-step lines, then highlights; the
    descriptions last, and here they all stay), or else the one too-long sentence with `cut` -1. A budget nothing fits: that
    sentence. The fitting takes well under a second of CPU (it halves; it rendered once per row before)."""
    import time
    c = _wide(conn, rcfg, 1)
    full = SR.export(conn, c, TODAY)
    assert full.state == "ok" and len(json.dumps({"text": full.text, "from": None, "to": "2026-11-26", "cut": 0}, ensure_ascii=False)) > M.TOOL_BUDGET
    spent = []
    real = SR._fit

    def timed(*a, **k):
        t0 = time.process_time()
        try:
            return real(*a, **k)
        finally:
            spent.append(time.process_time() - t0)
    monkeypatch.setattr(SR, "_fit", timed)
    raw, out = _dispatch(conn, c)
    assert not json.loads(raw)["result"]["isError"] and len(json.loads(raw)["result"]["content"][0]["text"]) <= M.TOOL_BUDGET
    assert out["cut"] > 0 and out["from"] is None and out["to"] == "2026-11-26"
    assert SR.WORDS["cut"].format(n=out["cut"]) in out["text"]
    kept = out["text"].split("\n")
    must = [ln for ln in full.text.split("\n") if ln.startswith(("# ", "## ", "Tasks finished", "Effort:", "Private.", "Covers"))
            or " came due: " in ln or ln[2:] in [SR.WORDS[k] for k in SR.METHOD]]
    assert len([ln for ln in must if ln.startswith("## ")]) == 40 + 4 and all(ln in kept for ln in must)
    assert "### Skills" not in out["text"]                                   # the rows went first
    assert spent and max(spent) < 1.0, spent
    conn.execute("PRAGMA query_only = 0")                                    # the tool's Context set it on this connection
    c4 = _wide(conn, rcfg, 3)                                                 # 40 more tasks: their projects hold four highlights each
    full4 = SR.export(conn, c4, TODAY).text
    must = [ln for ln in full4.split("\n") if ln.startswith(("# ", "## ", "Tasks finished", "Effort:", "Private.", "Covers"))
            or " came due: " in ln or ln[2:] in [SR.WORDS[k] for k in SR.METHOD]]
    raw, out = _dispatch(conn, c4)
    assert len(json.loads(raw)["result"]["content"][0]["text"]) <= M.TOOL_BUDGET
    if out["cut"] == -1:
        assert out["text"] == SR.WORDS["too_long"] and set(out) == {"text", "from", "to", "cut"}
    else:
        assert out["cut"] > 0 and all(ln in out["text"].split("\n") for ln in must)
        assert out["text"].count("Raised the seed beds") < full4.count("Raised the seed beds")     # highlights went
        assert out["text"].count(DESC40[:60]) == full4.count(DESC40[:60]) == 40                   # before any description
    assert max(spent) < 1.0, spent
    # nothing fits at all: the one sentence, whole JSON
    monkeypatch.setattr(M, "TOOL_BUDGET", 3000)
    raw, out = _dispatch(conn, c4)
    assert out == {"text": SR.WORDS["too_long"], "from": None, "to": "2026-11-26", "cut": -1}


def test_an_unexpected_error_says_the_one_sentence(conn, rcfg, world, monkeypatch, capsys):
    """Item 7: any error inside the export other than a bad span answers the one refusal sentence, never its message (a
    planted KeyError and ValueError holding a made-up project name); a bad span is still its own sentence."""
    for err in (KeyError("Made-up Hidden Grove"), ValueError("Made-up Hidden Grove")):
        def boom(*a, _e=err, **k):
            raise _e
        monkeypatch.setattr(SR, "export", boom)
        raw, out = _dispatch(conn, rcfg)
        assert out == {"refused": SR.WORDS["refused_tool"]} and "Hidden Grove" not in raw and not json.loads(raw)["result"]["isError"]
        assert "Hidden Grove" not in capsys.readouterr().err
    msg = {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "stats_resume", "arguments": {"from": "2026-11-01"}}}
    got = M.dispatch(M.Context(conn, rcfg, today=TODAY), msg)["result"]
    assert got["isError"] and got["content"][0]["text"] == SR.WORDS["bad_span"]
