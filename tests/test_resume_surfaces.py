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
    assert r.headers["content-disposition"] == 'attachment; filename="resume-context-2026-11-01-to-2026-11-26.md"'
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
