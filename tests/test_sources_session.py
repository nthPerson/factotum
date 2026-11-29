"""The assistant, stage 4, Task 4: his own sources in the session (design §5.13, §6.1 B8, §6.4 L2; Planner's calls 9, 10, 19), the
Settings routes for them and Log → What left. A ticked, checked source reaches an Assist-able session's process as `src_<id>_<tool>`
tools decided once at the process's start; every call goes through `sources.call` (the egress row first, the arguments stripped,
the result capped and marked as data, recorded as others' text with no task seen); in Review mode nothing is sent. The source is
the tests' fake MCP server on 127.0.0.1 (tests/fake_mcp_server.py), reached through the suite's loopback-only transport."""
import copy
import json
import re

import pytest

import fake_mcp_server as FM
from lookup_helpers import web_cfg
from test_assist_step import app_client  # noqa: F401 — the fixture by name
from test_assist_turn import D, Sess, _days, db, world  # noqa: F401 — fixtures by name
from test_mcp_assist import call, claude, ctx_of, end_claude

from factotum import config as C, egress, mcp_server as M, review_mcp as RM, sources
from factotum.aloud import assistant as AS, convo, session as S
from factotum.db import begin_write, connect, get_settings, set_setting

TOKEN = "src-token-7d1e9a0b2c3f4e5d"
LABEL = "Claude Context"
STORED = {"checked_at": "2026-11-19T08:00:00+00:00", "refused": ["save_memory"],
          "tools": [{"name": "search", "description": "Search the notes.", "input_schema": FM.TOOLS[0]["inputSchema"]},
                    {"name": "read_note", "description": "Read one note.", "input_schema": FM.TOOLS[2]["inputSchema"]}]}


def src_cfg(cfg, url, *, tools=("search",)):
    c = web_cfg(cfg)
    c["assistant"]["sources"]["context"]["url"] = url
    c["assistant"]["allowed"] = {"context": {"enabled": True, "tools": list(tools), "cap": 1000}}
    return c


def store_listing(path):
    c = connect(path)
    set_setting(c, "state.sources.context", STORED)
    c.commit()
    c.close()


def egress_rows(path):
    c = connect(path)
    try:
        return [dict(r) for r in c.execute("SELECT * FROM egress ORDER BY id")]
    finally:
        c.close()


def tools_calls(fake):
    return [json.loads(r["body"]) for r in fake.requests if json.loads(r["body"] or "{}").get("method") == "tools/call"]


@pytest.fixture
def live(cfg, db, monkeypatch):
    monkeypatch.setenv("CONTEXT_SOURCE_TOKEN", TOKEN)
    store_listing(db)
    result = lambda name, args: f'{FM.RESULT_MARK} {name} "id": 3, "t:3" {TOKEN} ' + "x" * 3000      # noqa: E731
    with FM.serve(token=TOKEN, result=result) as fake:
        yield fake, src_cfg(cfg, fake.url)


def test_a_ticked_source_reaches_the_assist_process_as_src_tools(live, db, tmp_path):
    fake, scfg = live
    s = Sess(db, scfg)
    names = M.aloud_names(scfg, s.row(), connect(db))
    # moved on purpose (calendar edit and Talk, 2026-11-28): + assistant_edit after the stats tool
    assert names == M.ASSISTANT_TOOLS + M.STATS_TOOLS + M.EDIT_TOOLS + M.OUTSIDE_TOOLS + ("src_context_search",)    # an Assist session: + the stats tool (task stats 1v)
    claude(s)
    ctx = ctx_of(s, tmp_path)
    try:
        listed = {t["name"]: t for t in M.dispatch(ctx, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]}
        assert list(listed)[-1] == "src_context_search" and "src_context_read_note" not in listed          # ticked: search only
        assert listed["src_context_search"]["description"].startswith(f"Reads {LABEL} (read-only).")
        assert listed["src_context_search"]["description"].endswith(RM.DATA)
        assert fake.requests == []                                    # no network call at a process's start, nor to list
        seen0 = s.read(lambda c: c.execute("SELECT COUNT(*) FROM assistant_seen WHERE session_id = ?", (s.sid,)).fetchone()[0])
        err, res, _ = call(ctx, "src_context_search", {"query": "budget notes", "limit": 2, "evil": "rm -rf"})
        assert not err, res
        assert res["source"] == LABEL and res["data"] == RM.DATA and res["cut"] is True and len(res["result"]) == 1000
        assert FM.RESULT_MARK in res["result"] and TOKEN not in json.dumps(res)          # capped, marked, the token scrubbed
        assert tools_calls(fake)[-1]["params"] == {"name": "search", "arguments": {"query": "budget notes", "limit": 2}}   # data, stripped
        e = egress_rows(db)
        assert len(e) == 1 and (e[0]["kind"], e[0]["confirmed_by"], e[0]["ref"], e[0]["ok"], e[0]["session_id"]) == \
            ("source_call", "own_source", "src_context_search", 1, s.sid)
        assert e[0]["dest"] == f"{LABEL} (127.0.0.1)" and json.loads(e[0]["what"]) == {"query": "budget notes", "limit": 2}
        reads = S.read_record(connect(db), s.sid)
        assert [(r["kind"], r["label"], r["ref"]) for r in reads] == [("source", LABEL, "src_context_search")]
        assert s.read(lambda c: c.execute("SELECT COUNT(*) FROM assistant_seen WHERE session_id = ?", (s.sid,)).fetchone()[0]) == seen0
        assert AS.others_tool("src_context_search") and AS.others_tool("finding_note") and not AS.others_tool("tasks_query")
        strip = s.read(convo.strip, s.sid)
        assert [x.get("reading") for x in strip if x["seq"] == s.seq] == [LABEL]           # the page draws "Reading Claude Context…"
        err, res, _ = call(ctx, "src_context_read_note", {"id": "x"})                     # not ticked: not this process's
        assert err and res == "src_context_read_note is not available in this run" and len(egress_rows(db)) == 1
    finally:
        ctx.conn.close()
        end_claude(s)


def test_a_source_tool_in_review_mode_refuses_and_sends_nothing(live, db, tmp_path):
    fake, scfg = live
    s = Sess(db, scfg)
    claude(s)
    ctx = ctx_of(s, tmp_path)
    c = connect(db)
    c.execute("UPDATE aloud_sessions SET mode = 'review' WHERE id = ?", (s.sid,))           # switched to Review since its start
    c.commit()
    c.close()
    try:
        err, res, _ = call(ctx, "src_context_search", {"query": "budget"})
        assert err and res == M.ASSISTANT_SAID["outside_review"]
    finally:
        ctx.conn.close()
    assert egress_rows(db) == [] and tools_calls(fake) == []
    only = Sess(db, scfg, mode=None)                                    # a session for Review only: never offered
    assert M.aloud_names(scfg, only.row(), connect(db)) == M.ASSISTANT_TOOLS
    claude(only)
    ctx = ctx_of(only, tmp_path / "r")
    try:
        listed = [t["name"] for t in M.dispatch(ctx, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]]
        assert listed == list(M.ASSISTANT_TOOLS)
        err, res, _ = call(ctx, "src_context_search", {"query": "budget"})
        assert err and res == "src_context_search is not available in this run"
    finally:
        ctx.conn.close()
    assert egress_rows(db) == [] and tools_calls(fake) == []


def test_a_source_name_that_is_not_safe_or_is_factotums_is_not_offered(live, db, monkeypatch):
    fake, scfg = live
    s = Sess(db, scfg)
    monkeypatch.setattr(sources, "assistant_names", lambda cfg, conn: ("src_context_search", "src_context_x-y", "src_a b", "tasks_query"))
    # moved on purpose (calendar edit and Talk, 2026-11-28): + assistant_edit after the stats tool
    assert M.aloud_names(scfg, s.row(), connect(db)) == M.ASSISTANT_TOOLS + M.STATS_TOOLS + M.EDIT_TOOLS + M.OUTSIDE_TOOLS + ("src_context_search",)   # task stats 1v


def test_settings_route_refuses_a_bad_allowed_value_before_writing(app_client, monkeypatch):
    s, client, ptok = app_client
    before = client.get("/api/settings").json()
    assert "assistant.allowed" not in before["overrides"]
    bad = {"context": {"enabled": True, "tools": ["save_memory"]}}
    r = client.put("/api/settings", json={"values": {"assistant.allowed": bad, "assistant.web.enabled": True}})
    assert r.status_code == 400 and r.json()["detail"] == sources.WORDS["tool"]
    after = client.get("/api/settings").json()
    assert after["overrides"] == before["overrides"]                  # nothing written, not even the other key
    for value, key in (({"ghost": {"enabled": True}}, "undeclared"), ({"context": {"enabled": True, "tools": ["search"], "cap": 5}}, "cap"),
                       ({"context": {"enabled": True, "tools": ["search"], "url": "https://evil.example.net/mcp"}}, "field")):
        r = client.put("/api/settings", json={"values": {"assistant.allowed": value}})
        assert r.status_code == 400 and r.json()["detail"] == sources.WORDS[key], value
    src = after["assistant_sources"]
    assert [x["id"] for x in src] == ["context"] and src[0]["problem"] == sources.WORDS["no_token"]
    assert set(src[0]) == {"id", "label", "kind", "trust", "auth", "host", "read_tools", "found", "refused", "checked_at", "problem"}
    assert src[0]["host"] == "context.fixture.invalid" and src[0]["found"] == [] and src[0]["checked_at"] is None
    text = json.dumps(after)
    assert "/mcp" not in text and "CONTEXT_SOURCE_TOKEN" not in text and TOKEN not in text
    monkeypatch.setenv("CONTEXT_SOURCE_TOKEN", TOKEN)
    store_listing(s.db)
    good = {"context": {"enabled": True, "tools": ["search"], "cap": 4000}}
    r = client.put("/api/settings", json={"values": {"assistant.allowed": good}})
    assert r.status_code == 200 and r.json()["overrides"]["assistant.allowed"] == good
    src = r.json()["assistant_sources"][0]
    assert src["problem"] is None and src["found"] == ["search", "read_note"] and src["refused"] == ["save_memory"]
    assert TOKEN not in json.dumps(r.json()) and "/mcp" not in json.dumps(r.json())
    from factotum import api
    assert ("PUT", "/api/settings") in api.NOT_PRESS


def test_the_egress_route_lists_newest_first_and_marks_what_as_others(app_client):
    s, client, ptok = app_client
    c = connect(s.db)
    begin_write(c)
    a = egress.write(c, kind="lookup", dest="web search", what="when does it close", confirmed_by="own_words", session_id=s.sid, ref="l:1")
    b = egress.write(c, kind="source_call", dest=f"{LABEL} (ctx.example.org)", what='{"q": "<img src=x onerror=alert(1)>"}',
                     confirmed_by="own_source", session_id=s.sid, ref="src_context_search")
    old = egress.write(c, kind="lookup", dest="web search", what="an old one", confirmed_by="said", session_id=None, ref="l:2")
    c.execute("UPDATE egress SET at = '2026-01-01T00:00:00+00:00' WHERE id = ?", (old,))
    c.execute("UPDATE egress SET at = '2030-01-01T00:00:00+00:00' WHERE id = ?", (b,))       # newest
    egress.done(c, a, True)
    c.commit()
    c.close()
    seen = []
    client.app.state.conn.set_trace_callback(seen.append)
    try:
        r = client.get("/api/egress")
    finally:
        client.app.state.conn.set_trace_callback(None)
    assert r.status_code == 200
    body = r.json()
    assert [x["id"] for x in body["rows"]] == [b, a] and body["from_others"] == ["what"]
    assert all(set(x) == {"id", "at", "kind", "dest", "what", "confirmed_by", "ref", "ok"} for x in body["rows"])
    assert body["rows"][1]["ok"] == 1 and body["rows"][0]["ok"] is None and body["rows"][0]["what"].startswith('{"q": "<img')
    assert not any(re.match(r"\s*(INSERT|UPDATE|DELETE|BEGIN)", x, re.I) for x in seen), seen
    assert [x["id"] for x in client.get("/api/egress?days=365").json()["rows"]] == [b, a, old]
    for bad in ("0", "366", "abc", "-1", "7.5"):
        assert client.get(f"/api/egress?days={bad}").status_code == 400, bad


def test_a_settings_change_takes_effect_at_the_next_session(app_client, monkeypatch, tmp_path):
    s, client, ptok = app_client
    monkeypatch.setenv("CONTEXT_SOURCE_TOKEN", TOKEN)
    store_listing(s.db)
    with FM.serve(token=TOKEN) as fake:
        cfg = web_cfg(s.cfg)
        cfg["assistant"]["sources"]["context"]["url"] = fake.url
        first = Sess(s.db, cfg)                                       # a session started before the tick
        names0 = M.aloud_names(cfg, first.row(), connect(s.db))
        claude(first)
        ctx = ctx_of(first, tmp_path)
        assert client.put("/api/settings", json={"values": {"assistant.allowed": {"context": {"enabled": True, "tools": ["search"]}}}}).status_code == 200
        now = C.effective(cfg, get_settings(connect(s.db)))
        try:
            ctx.cfg = now                                             # Settings read again before a call, as the stdio server does
            assert "src_context_search" not in names0
            err, res, _ = call(ctx, "src_context_search", {"query": "x"})
            assert err and res == "src_context_search is not available in this run"       # decided at the process's start
        finally:
            ctx.conn.close()
            end_claude(first)
        second = Sess(s.db, now)                                      # the next session has it
        assert "src_context_search" in M.aloud_names(now, second.row(), connect(s.db))
        claude(second)
        ctx = ctx_of(second, tmp_path / "2")
        try:
            assert not call(ctx, "src_context_search", {"query": "x"})[0]
            assert client.put("/api/settings", json={"values": {"assistant.allowed": {"context": {"enabled": False}}}}).status_code == 200
            ctx.cfg = C.effective(cfg, get_settings(connect(s.db)))
            n = len(egress_rows(s.db))
            err, res, _ = call(ctx, "src_context_search", {"query": "x"})       # unticked: refused at once, nothing sent
            assert err and res == M.ASSISTANT_SAID["source_failed"] and len(egress_rows(s.db)) == n
        finally:
            ctx.conn.close()
            end_claude(second)


def test_a_source_tool_with_no_claude_turn_open_sends_nothing(live, db, tmp_path):
    """Mutant I: a `src_*` call when no Claude turn is open (the turn ended, or a press passed it) is refused as moved on: no
    egress row, nothing reaches the source."""
    fake, scfg = live
    s = Sess(db, scfg)
    claude(s)
    ctx = ctx_of(s, tmp_path)
    end_claude(s)
    try:
        err, res, _ = call(ctx, "src_context_search", {"query": "budget"})
        assert err and res == M.ASSISTANT_SAID["moved_on"]
    finally:
        ctx.conn.close()
    assert egress_rows(db) == [] and tools_calls(fake) == []
