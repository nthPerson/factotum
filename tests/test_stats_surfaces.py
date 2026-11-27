"""Task stats 1s, Task 4: the surfaces on the server. The Stats tab's routes, "Read what Canvas still knows" as a request the
scheduler serves, the tool `tasks_stats`, `python -m factotum stats`, and the question box as a chat turn of origin `stats` whose
reply is withheld when it holds a figure the stats did not give. The world is tests/stats_world.py's; the owner's day is fixed."""
import json
import re
import sqlite3
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import stats_world as W
from conftest import FIXTURE
from factotum import api, chat, mcp_server, reminders, stats, stats_words
from factotum.api import NOT_PRESS
from factotum.claude.runner import RunResult
from factotum.db import connect, get_settings, rows, set_setting
from factotum.scheduler import Scheduler

NOW = datetime(2026, 11, 26, 9, 0)
SETS = ({"period": "this_month"}, {"period": "all", "split": "project"},
        {"period": "custom", "from": "2026-11-02", "to": "2026-11-20", "compare": True})


@pytest.fixture
def fixed_day(monkeypatch):
    monkeypatch.setattr(reminders, "local_now", lambda c: NOW)


@pytest.fixture
def world(conn, cfg, fixed_day):
    return W.build(conn, cfg)


def _query(p: dict) -> dict:
    return {k: ("true" if v is True else v) for k, v in p.items()}


def _tool(db, cfg, args):
    c = connect(db)
    try:
        return mcp_server.tasks_stats(mcp_server.Context(c, cfg, today=W.TODAY), args)
    finally:
        c.close()


def _cli(monkeypatch, capsys, db, *argv):
    from factotum import __main__ as M
    monkeypatch.setenv("FACTOTUM_DB", str(db))
    monkeypatch.setenv("FACTOTUM_CONFIG", str(FIXTURE))
    code = M.main(["stats", *argv])
    out = capsys.readouterr()
    return code, out.out, out.err


def _argv(p: dict) -> list[str]:
    out = []
    if p["period"] != "custom":
        out += ["--period", p["period"]]
    for k in ("from", "to", "split"):
        if p.get(k):
            out += [f"--{k}", p[k]]
    return out + (["--compare"] if p.get("compare") else [])


def _plain(v):
    return json.loads(json.dumps(v, default=str))


def test_the_route_the_tool_and_the_command_give_one_answer(conn, cfg, world, tmp_path, monkeypatch, capsys):
    db = tmp_path / "t.db"
    client = TestClient(api.create_app(cfg, db_path=str(db)))
    for p in SETS:
        route = client.get("/api/stats/panels", params=_query(p)).json()
        tool = _tool(db, cfg, p)
        code, out, _ = _cli(monkeypatch, capsys, db, *_argv(p), "--json")
        assert code == 0 and tool["cut"] == 0, p
        cli = json.loads(out)
        assert route["params"] == _plain(tool["params"]) == cli["params"], p
        assert route["panels"] == _plain(tool["panels"]) == cli["panels"], p
        assert route["words"] == _plain(stats_words.page({k: v for k, v in route.items() if k != "words"}, W.TODAY)), p
        assert tool["request"] == stats_words.request(stats.run(conn, cfg, p, W.TODAY), W.TODAY)
    said = _tool(db, cfg, dict(SETS[0], figure="follow_through"))["said"]
    assert said == stats_words.answer(stats.run(conn, cfg, SETS[0], W.TODAY), "follow_through", W.TODAY)
    code, out, _ = _cli(monkeypatch, capsys, db, "--figure", "follow_through")
    assert code == 0 and out.strip() == said["text"]


def test_get_api_stats_keeps_its_shape_and_the_new_routes_answer(conn, cfg, world, tmp_path):
    app = api.create_app(cfg, db_path=str(tmp_path / "t.db"))
    client = TestClient(app)
    before = app.state.conn.total_changes
    assert set(client.get("/api/stats").json()) == {"by_status", "cost_7d_usd"}
    r = client.get("/api/stats/panels")
    assert r.status_code == 200 and set(r.json()["panels"]) == set(stats.PANELS) and r.json()["words"]["request"]
    g = client.get("/api/stats/panels", params={"period": "nonsense", "from": "x", "compare": "maybe", "split": "colour", "panels": "nope,,"})
    assert g.status_code == 200 and g.json()["params"] == stats.normalise({}, W.TODAY, cfg)
    one = client.get("/api/stats/panels", params={"panels": "flow,people"}).json()
    assert list(one["panels"]) == ["flow", "people"] and list(one["words"]["panels"]) == ["flow", "people"]
    w = client.get("/api/stats/time/waiting", params={"period": "this_month"})
    assert w.status_code == 200 and w.json()["head"] == stats_words.list_head(w.json()["total_waiting"])
    assert client.get("/api/stats/time/waiting", params={"period": "custom", "from": "2026-01-01", "to": "2026-01-02"}).json()["head"] \
        == stats_words.list_head(0)
    assert app.state.conn.total_changes == before                 # the reads wrote nothing on the shared connection
    assert app.state.conn.execute("PRAGMA query_only").fetchone()[0] == 0


class _Canvas:
    def __init__(self, db, fail=False):
        self.db, self.fail, self.calls = db, fail, []

    def sweep_job(self, conn, cfg, now):
        return None

    def states_job(self, conn, cfg, now, days_back):
        c = connect(self.db)                                     # what another connection sees while the read runs
        self.calls.append({"days": days_back, "request": get_settings(c).get("state.stats.canvas_read")})
        c.close()
        if self.fail:
            raise RuntimeError("Canvas said no")
        return "Canvas states kept for 3 tasks; 1 read once more; 0 left for the next read"


def test_the_canvas_tap_only_asks_the_scheduler(cfg, tmp_path, monkeypatch, fixed_day):
    db = str(tmp_path / "a.db")
    app = api.create_app(cfg, db_path=db)
    client = TestClient(app)
    ask = lambda n=30: client.post("/api/stats/canvas/states", json={"days_back": n})   # noqa: E731
    r = ask()
    assert r.status_code == 409 and "no scheduler" in r.json()["detail"]
    woke = []
    app.state.scheduler = SimpleNamespace(wake=lambda: woke.append(1))
    assert ask().json()["detail"] == "Canvas is not set up here: no Canvas token." and not woke
    monkeypatch.setenv("CANVAS_TOKEN", "x")
    assert ask(0).status_code == 400 and ask(731).json()["detail"] == "days_back is a whole number of days from 1 to 730."
    r = ask(100)
    assert r.status_code == 200 and r.json() == {"asked": True} and woke == [1]
    assert get_settings(app.state.conn)["state.stats.canvas_read"] == {"requested": "2026-11-26T09:00", "days_back": 100}
    assert ask().json()["detail"] == "A read is already asked for." and woke == [1]
    sc = client.get("/api/settings").json()["stats_canvas"]
    assert sc == {"scheduler": True, "token": True, "requested": "2026-11-26T09:00", "last": None}
    assert NOT_PRESS[("POST", "/api/stats/canvas/states")].startswith("It asks the scheduler")

    canvas = _Canvas(db)
    sch = Scheduler(cfg, connect(db), canvas=canvas)
    sch.tick(datetime(2026, 11, 26, 9, 1))
    assert [c["days"] for c in canvas.calls] == [100]
    assert canvas.calls[0]["request"] == {"last_asked": "2026-11-26T09:00"}          # cleared and committed before the read
    run = rows(sch.conn, "SELECT ok, summary FROM runs WHERE kind = 'canvas_states'")
    assert run == [{"ok": 1, "summary": "Canvas states kept for 3 tasks; 1 read once more; 0 left for the next read"}]
    sch.tick(datetime(2026, 11, 26, 9, 2))
    assert len(canvas.calls) == 1                                                       # asked once, read once
    last = client.get("/api/settings").json()["stats_canvas"]
    assert last["requested"] is None and last["last"]["ok"] is True and last["last"]["line"].startswith("Canvas states kept")

    bad = _Canvas(db, fail=True)
    sch = Scheduler(cfg, connect(db), canvas=bad)
    assert ask(30).status_code == 200
    sch.tick(datetime(2026, 11, 26, 9, 3))
    assert [c["days"] for c in bad.calls] == [30] and bad.calls[0]["request"] == {"last_asked": "2026-11-26T09:00"}
    assert get_settings(sch.conn)["state.stats.canvas_read"] == {"last_asked": "2026-11-26T09:00"}
    last = client.get("/api/settings").json()["stats_canvas"]["last"]
    assert last["ok"] is False and last["line"] is None                                 # never the error's text

    set_setting(sch.conn, "state.stats.canvas_read", {"requested": "2026-11-25T09:00", "days_back": 30})
    sch.conn.commit()
    sch.tick(datetime(2026, 11, 26, 9, 4))
    assert len(bad.calls) == 1 and get_settings(sch.conn)["state.stats.canvas_read"] == {"last_asked": "2026-11-25T09:00"}


def _goals(conn, cfg, n):
    """`n` goals, each with one step, made on 11-05: a long multi-step list."""
    made = W._act(conn, cfg, [{"op": "create", "fields": {"name": f"Goal number {i} with a name long enough to weigh something", "ref": f"g{i}"}}
                              for i in range(n)] + [{"op": "create", "fields": {"name": f"Step of goal {i}", "ref": f"s{i}"}} for i in range(n)],
                  "ui", "2026-11-05")["created"]
    W._act(conn, cfg, [{"op": "link", "task_id": made[n + i], "fields": {"kind": "part_of", "other": made[i]}} for i in range(n)], "ui", "2026-11-06")


def test_the_tool_fits_its_budget_and_marks_names_as_data(conn, cfg, tmp_path, fixed_day):
    _goals(conn, cfg, 300)
    out = _tool(tmp_path / "t.db", cfg, {"period": "this_month", "figure": "goals"})
    assert len(json.dumps(out, ensure_ascii=False, default=str)) <= mcp_server.TOOL_BUDGET
    assert out["cut"] > 0 and out["data"] == mcp_server.STATS_DATA_NOTE
    full = stats.run(conn, cfg, {"period": "this_month", "figure": "goals"}, W.TODAY)
    assert len(full["panels"]["multi"]["rows"]) == 300 and out["panels"]["multi"]["base"] == full["panels"]["multi"]["base"]
    assert out["said"] == stats_words.answer(full, "goals", W.TODAY)                   # said is never cut
    assert out["panels"]["flow"]["figures"] == full["panels"]["flow"]["figures"]       # a figure is never cut
    t = next(t for t in mcp_server.TOOLS if t["name"] == "tasks_stats")
    assert "mcp__factotum__tasks_stats" in chat.allowed_tools() and chat.FRIENDLY["tasks_stats"] == "Reading the stats"
    assert not t["skill_only"] and not t["assistant_only"] and t["annotations"] == mcp_server.READ_ONLY
    assert "tasks_stats" not in mcp_server.ASSISTANT_TOOLS and len(mcp_server.ASSISTANT_TOOLS) == 31
    aloud = SimpleNamespace(allowed=None, source="assistant", may_apply=lambda: False)
    assert not mcp_server._offered(aloud, t)
    c = connect(tmp_path / "t.db")                                                     # a query_only connection stays so
    ctx = mcp_server.Context(c, cfg, today=W.TODAY, run_dir=tmp_path / "run")
    mcp_server.tasks_stats(ctx, {"panels": ["flow"]})
    assert c.execute("PRAGMA query_only").fetchone()[0] == 1
    rec = mcp_server.stats_calls(tmp_path / "run")
    assert len(rec) == 1 and rec[0]["said"] is None and "300" in rec[0]["numbers"]
    c.close()


# --- the question box: a chat turn of origin `stats`, its reply checked against what the tool returned

def _box(cfg, tmp_path, monkeypatch, reply, records, proposals=()):
    monkeypatch.setattr(chat, "RUNS_DIR", tmp_path / "runs")

    def run(cfg_, kind, prompt, **kw):
        run.prompts.append(prompt)
        for r in records:                                    # the tool's own record, as the MCP child writes it
            with open(kw["workdir"] / "stats.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(r) + "\n")
        data = {"reply_md": reply, "proposals": list(proposals)}
        return RunResult(True, data, json.dumps(data), 0.05, 1000, session_id="S1")
    run.prompts = []
    app = api.create_app(cfg, db_path=str(tmp_path / "t.db"), chat_runner=run)
    return app, TestClient(app), run


def _turn(client, origin="stats"):
    with client.stream("POST", "/api/chat/turn", json={"origin": origin, "text": "How did November go?", "stats": {"period": "this_month"},
                                                       "search": {"q": ""}}) as r:
        ev = [json.loads(l[5:]) for l in r.iter_lines() if l.startswith("data:")]
    return next(e for e in ev if e["type"] in ("done", "error"))["result"]


SAID = "November first to November twenty-sixth. Forty-one came in."


def test_a_box_reply_with_an_unbacked_figure_is_withheld(conn, cfg, world, tmp_path, monkeypatch):
    pin = {"op": "pin_top", "task_id": world["m_report"], "label": "pin it"}
    cases = [  # (reply, the tool's records, what is stored)
        ("You finished 47 tasks.", [{"numbers": ["22", "41"], "said": SAID}], f"{SAID}\n\n{chat.STATS_WITHHELD}"),
        ("14 of 19 on time.", [{"numbers": ["14", "19"], "said": None}], None),
        ("From 1 to 26 November 2026.", [], None),                                   # the days from the place note
        ("Task-388 took longest.", [{"numbers": ["388"], "said": None}], None),
        ("You finished 47 tasks.", [], chat.STATS_WITHHELD_BARE),
        ("You finished 47 tasks.", [{"numbers": ["22"], "said": None}], chat.STATS_WITHHELD_BARE),   # no call had a figure
    ]
    for reply, records, stored in cases:
        app, client, run = _box(cfg, tmp_path, monkeypatch, reply, records, [pin])
        res = _turn(client)
        assert res["ok"], res
        assert res["withheld"] is (stored is not None), reply
        assert res["reply_md"] == (stored or reply), reply
        assert len(res["proposals"]) == (0 if stored else 1), reply                 # a withheld reply's proposals go with it
        msg = rows(app.state.conn, "SELECT text FROM chat_messages WHERE id = ?", (res["message_id"],))[0]
        assert msg["text"] == (stored or reply)
        assert chat.STATS_NOTE in run.prompts[-1] and chat.PLACE_TEXT["stats"] in run.prompts[-1]
    note = next(l for l in run.prompts[-1].splitlines() if l.startswith(chat.STATS_NOTE))
    assert json.loads(note[len(chat.STATS_NOTE):])["params"]["period"] == "this_month"
    # a thread of origin `search` is never checked
    app, client, run = _box(cfg, tmp_path, monkeypatch, "You finished 47 tasks.", [])
    res = _turn(client, origin="search")
    assert res["ok"] and res["withheld"] is False and res["reply_md"] == "You finished 47 tasks."


def test_figures_unbacked_reads_days_years_and_ids_as_figures():
    note = chat.STATS_NOTE + '{"request": "1 November 2026 to 26 November 2026", "params": {"from": "2026-11-01"}}'
    have = set(re.findall(r"\d+(?:\.\d+)?", note))
    assert chat.figures_unbacked("From 01 to 26 November 2026, Task-388.", have | {"388"}) == []
    assert chat.figures_unbacked("1.50 hours and 1,234 tasks", {"1.5", "1234"}) == []
    assert chat.figures_unbacked("You finished 47 tasks, 5 of 9", {"5", "9"}) == ["47"]


def test_the_command_reads_only_and_never_migrates(conn, cfg, world, tmp_path, monkeypatch, capsys):
    code, _, err = _cli(monkeypatch, capsys, tmp_path / "none.db")
    assert code == 2 and "stats: no database at" in err and not (tmp_path / "none.db").exists()
    assert _cli(monkeypatch, capsys, tmp_path / "t.db", "--from", "2026-11-01")[0] == 2
    code, _, err = _cli(monkeypatch, capsys, tmp_path / "t.db", "--from", "2026-11-01", "--to", "yesterday")
    assert code == 2 and err.strip() == "stats: --from and --to are days (YYYY-MM-DD) and go together"
    copy = tmp_path / "copy.db"
    dst = sqlite3.connect(copy)
    conn.backup(dst)
    dst.close()

    def shape(p):
        c = sqlite3.connect(p)
        try:
            return c.execute("PRAGMA user_version").fetchone()[0], sorted(r[0] for r in c.execute("SELECT name FROM sqlite_master"))
        finally:
            c.close()
    before = shape(copy)
    code, out, _ = _cli(monkeypatch, capsys, copy)
    assert code == 0 and shape(copy) == before
    lines = out.splitlines()
    w = stats_words.page(stats.run(conn, cfg, {}, W.TODAY), W.TODAY)
    assert lines[0] == w["request"] and lines[1] == f"Flow · {w['panels']['flow']['head']}" and lines[2].startswith("  ")
    code, out, _ = _cli(monkeypatch, capsys, copy, "--figure", "follow_through")
    assert code == 0 and out.strip() == stats_words.answer(stats.run(conn, cfg, {}, W.TODAY), "follow_through", W.TODAY)["text"]
    old = tmp_path / "old.db"
    dst = sqlite3.connect(old)
    conn.backup(dst)
    dst.execute("DROP TABLE recordings")
    dst.commit()
    dst.close()
    code, out, _ = _cli(monkeypatch, capsys, old)
    assert code == 1 and out.startswith("stats reads only and this database is older than this code")


def test_serve_no_claude_starts_no_claude(monkeypatch, tmp_path):
    """1v fix pass (L6): `serve --no-claude` sets the in-memory config's `claude.binary` to a path that cannot exist before the
    app is built, so a Claude start of that process fails as binary not found, whatever PATH says; the file is untouched.
    The app and the server are stand-ins: nothing listens, nothing is started."""
    import subprocess

    import uvicorn

    from factotum import __main__ as M
    from factotum.claude import runner
    monkeypatch.setenv("FACTOTUM_DB", str(tmp_path / "serve.db"))
    monkeypatch.setenv("FACTOTUM_CONFIG", str(FIXTURE))
    seen = {}
    monkeypatch.setattr(api, "create_app", lambda cfg: seen.setdefault("cfg", cfg) and SimpleNamespace(state=SimpleNamespace()))
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: seen.setdefault("ran", True))
    M.main(["serve", "--no-scheduler", "--no-claude", "--port", "8799"])
    assert seen.get("ran") and M.NO_CLAUDE not in FIXTURE.read_text(encoding="utf-8")
    tried = []

    def spy(cmd, **kw):
        tried.append(cmd[0])
        return subprocess.run(cmd, **kw)
    res = runner.run(seen["cfg"], "check", "Reply with {}.", exec_=spy)
    assert not res.ok and res.error.startswith("claude binary not found") and tried == [M.NO_CLAUDE]
