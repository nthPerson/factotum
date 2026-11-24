"""`factotum/sources.py`: which of the owner's own sources and tools may be called (`allowed_problem`, `on`, fail closed), what is
offered to the session (`listing`, from what `source-check` stored), and a call (`call`: the session's cap, the arguments
stripped to the schema, the `egress` row written and committed BEFORE the request, the result cut to its cap and marked as
data, the token read from the environment and never in any string that leaves). Every request goes to an
`httpx.MockTransport`; nothing reaches a network."""
import copy
import json

import httpx
import pytest

from factotum import config as C, egress, sources
from factotum.db import connect, set_setting
from factotum.mcp_http import SourceError

TOKEN = "ctx-token-5ac9e0b1d2f3a4b5"
LABEL = "Claude Context"


def W(key, **kw):
    return sources.WORDS[key].format(**kw) if kw else sources.WORDS[key]


@pytest.fixture
def scfg(cfg):
    c = copy.deepcopy(cfg)
    assert c["assistant"]["sources"]["context"]["label"] == LABEL
    return c


def _with(cfg, **decl):
    c = copy.deepcopy(cfg)
    c["assistant"]["sources"]["context"].update(decl)
    return c


def _allowed(cfg, value):
    c = copy.deepcopy(cfg)
    c["assistant"]["allowed"] = value
    return c


GOOD = {"context": {"enabled": True, "tools": ["search", "read_note"], "cap": 5000}}


def test_allowed_problem_refuses_every_listed_case(scfg):
    assert sources.allowed_problem(scfg, GOOD) is None
    assert sources.allowed_problem(scfg, {}) is None
    assert sources.allowed_problem(scfg, {"context": {"enabled": False}}) is None
    assert sources.allowed_problem(scfg, {"context": {"enabled": True, "tools": ["search"]}}) is None    # cap left to its default
    cases = [
        ({"ghost": {"enabled": True, "tools": []}}, W("undeclared")),
        ({"context": {"enabled": True, "tools": ["save_memory"]}}, W("tool")),
        ({"context": {"enabled": True, "tools": ["search", 3]}}, W("tool")),
        ({"context": {"enabled": True, "tools": ["search"], "cap": 999}}, W("cap")),
        ({"context": {"enabled": True, "tools": ["search"], "cap": 20001}}, W("cap")),
        ({"context": {"enabled": True, "tools": ["search"], "cap": True}}, W("cap")),
        ({"context": {"enabled": True, "tools": ["search"], "cap": 5000.0}}, W("cap")),
        ({"context": {"enabled": True, "tools": ["search"], "label": "x"}}, W("field")),
        ({"context": {"enabled": "yes", "tools": ["search"]}}, W("field")),
        ({"context": {"enabled": True, "tools": "search"}}, W("field")),
        ({"context": ["search"]}, W("field")),
        ([{"context": {}}], W("shape")),
        ("context", W("shape")),
        (None, W("shape")),
    ]
    for value, words in cases:
        assert sources.allowed_problem(scfg, value) == words, value
    for decl, key in (({"kind": "skill"}, "skill"), ({"kind": "other"}, "skill"), ({"trust": "third_party"}, "third_party"),
                      ({"auth": "oauth"}, "oauth"), ({"auth": "basic"}, "oauth"), ({"url": "http://ctx.example.org/mcp"}, "url"),
                      ({"token_env": ""}, "no_token"), ({"token_env": "lower case"}, "no_token")):
        assert sources.allowed_problem(_with(scfg, **decl), GOOD) == W(key), decl
    assert W("oauth") == "That source needs a sign-in step, which Factotum does not offer. Give it a read-only token instead."


def test_settings_can_never_add_a_url_a_secret_or_a_write_tool(scfg):
    for value in ({"context": {"enabled": True, "tools": ["save_memory"], "url": "https://evil.example.net/mcp"}},
                  {"context": {"enabled": True, "tools": ["search"], "token": "x"}},
                  {"context": {"enabled": True, "tools": ["search"], "read_tools": ["save_memory"]}},
                  {"context": {"enabled": True, "tools": ["save_memory"]}}):
        assert sources.allowed_problem(scfg, value), value
    assert "assistant.sources" not in C.SETTINGS_KEYS and not any(k.startswith("assistant.sources") for k in C.SETTINGS_KEYS)
    e = C.effective(scfg, {"assistant.sources": {"context": {"url": "https://evil.example.net/mcp"}}, "assistant.sources.context.url": "x"})
    assert e["assistant"]["sources"] == scfg["assistant"]["sources"]           # a settings row can never name a source


def test_on_drops_a_refused_entry_whatever_the_settings_table_holds(scfg, conn, monkeypatch):
    from factotum.db import get_settings
    set_setting(conn, "assistant.allowed", {"context": {"enabled": True, "tools": ["search", "save_memory"], "cap": 5}, "ghost": {"enabled": True}})
    conn.commit()
    e = C.effective(scfg, get_settings(conn))
    assert sources.on(e) == {}                                                 # a value written straight into settings
    good = _allowed(scfg, GOOD)
    assert sources.on(good) == {}                                              # no token in the environment
    monkeypatch.setenv("CONTEXT_SOURCE_TOKEN", TOKEN)
    assert sources.on(e) == {}                                                 # with the token there too
    for bad in ({"enabled": True, "tools": ["search"], "cap": 999}, {"enabled": True, "tools": ["search"], "url": "https://x.example.org/m"}):
        assert sources.on(_allowed(scfg, {"context": bad})) == {}, bad
    assert sources.on(good) == {"context": {"label": LABEL, "tools": ["read_note", "search"], "cap": 5000}}
    assert sources.on(_allowed(scfg, {"context": {"enabled": True, "tools": ["search"]}}))["context"]["cap"] == sources.DEFAULT_CAP
    for decl in ({"kind": "skill"}, {"trust": "third_party"}, {"auth": "oauth"}, {"url": "http://10.0.0.4/mcp"}):
        assert sources.on(_with(good, **decl)) == {}, decl
    assert sources.on(_allowed(scfg, {"context": {"enabled": False, "tools": ["search"]}})) == {}
    assert sources.on(_allowed(scfg, {"context": {"tools": ["search"]}})) == {}             # not ticked
    assert sources.on(_allowed(scfg, [1])) == {} and sources.on(_allowed(scfg, "x")) == {}
    none = _allowed(_with(scfg, auth="none", url="http://127.0.0.1:5/mcp"), GOOD)
    monkeypatch.delenv("CONTEXT_SOURCE_TOKEN")
    assert sources.on(none)["context"]["tools"] == ["read_note", "search"]   # auth none needs no token
    nodecl = copy.deepcopy(good)
    del nodecl["assistant"]["sources"]
    assert sources.on(nodecl) == {} and sources.declared(nodecl) == {}


def _stored(conn, tools=None, refused=("save_memory",)):
    tools = tools if tools is not None else [
        {"name": "search", "description": "Search the notes.", "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
        {"name": "read_note", "description": "Read one.", "input_schema": {"type": "object", "properties": {"id": {"type": "string"}}}},
        {"name": "recent_activity", "description": "Lately.", "input_schema": {"type": "object", "properties": {}}},
    ]
    set_setting(conn, "state.sources.context", {"checked_at": "2026-11-24T10:00:00+00:00", "tools": tools, "refused": list(refused)})
    conn.commit()


def test_listing_offers_only_found_ticked_read_tools(scfg, conn, monkeypatch):
    from factotum import review_mcp
    monkeypatch.setenv("CONTEXT_SOURCE_TOKEN", TOKEN)
    on = _allowed(scfg, {"context": {"enabled": True, "tools": ["search", "read_note", "recent_activity"], "cap": 5000}})
    assert sources.listing(conn, on) == [] and sources.assistant_names(on, conn) == ()       # never checked: nothing
    deep = {"type": "object", "properties": {"a": {"type": "object", "properties": {"b": {"type": "string"}}}}}          # depth 5
    big = {"type": "object", "properties": {f"p{i}": {"type": "string", "description": "x" * 40} for i in range(120)}}  # over 4 KB
    _stored(conn, [
        {"name": "search", "description": "S" * 1000, "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
        {"name": "read_note", "description": "Read.", "input_schema": deep},
        {"name": "recent_activity", "description": "Lately.", "input_schema": big},
        {"name": "list_projects", "description": "Projects.", "input_schema": {"type": "object", "properties": {}}},
    ])
    got = sources.listing(conn, on)
    assert [t["name"] for t in got] == ["src_context_search"]
    t = got[0]
    assert t["inputSchema"] == {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"], "additionalProperties": False}
    assert t["description"] == f"Reads {LABEL} (read-only). " + "S" * sources.DESC_MAX + " " + review_mcp.DATA
    assert sources.assistant_names(on, conn) == ("src_context_search",)
    _stored(conn, refused=("search", "save_memory"))
    assert [t["name"] for t in sources.listing(conn, on)] == ["src_context_read_note", "src_context_recent_activity"]   # refused at the check
    assert sources.listing(conn, _allowed(scfg, {"context": {"enabled": True, "tools": ["read_note"]}}))[0]["name"] == "src_context_read_note"
    for bad in ({"type": "object", "properties": {"q": {"$ref": "#/x"}}}, {"type": "string"}, ["x"], None,
                {"type": "object", "properties": {"q": {"type": "string"}}, "$defs": {}}, {"type": "object", "properties": []}):
        _stored(conn, [{"name": "search", "description": "S", "input_schema": bad}])
        assert sources.listing(conn, on) == [], bad
    set_setting(conn, "state.sources.context", "garbage"); conn.commit()
    assert sources.listing(conn, on) == []
    monkeypatch.delenv("CONTEXT_SOURCE_TOKEN")
    _stored(conn)
    assert sources.listing(conn, on) == []                                    # not on without its token


def _transport(result=lambda args: "the text", record=None, check=None):
    seen = []

    def handle(req):
        msg = json.loads(req.content)
        seen.append(msg)
        if "id" not in msg:
            return httpx.Response(202)
        if msg["method"] == "initialize":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": msg["id"], "result": {}}, headers={"Mcp-Session-Id": "s"})
        if msg["method"] == "tools/list":
            import fake_mcp_server as F
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": msg["id"], "result": {"tools": F.TOOLS}})
        if check:
            check(msg)
        r = result(msg["params"]["arguments"])
        res = r if isinstance(r, dict) else {"content": [{"type": "text", "text": r}]}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": msg["id"], "result": res})
    return httpx.MockTransport(handle), seen


@pytest.fixture
def live(scfg, conn, tmp_path, monkeypatch):
    monkeypatch.setenv("CONTEXT_SOURCE_TOKEN", TOKEN)
    _stored(conn)
    path = tmp_path / "t.db"
    return _allowed(scfg, {"context": {"enabled": True, "tools": ["search", "read_note"], "cap": 1000}}), path


def _rows(path):
    c = connect(path)
    try:
        return [dict(r) for r in c.execute("SELECT * FROM egress ORDER BY id")]
    finally:
        c.close()


def test_a_call_writes_its_egress_row_before_the_request(live, monkeypatch):
    cfg, path = live
    looked = []

    def check(msg):
        rows = _rows(path)                                                   # another connection: the row is committed
        looked.append(rows)
        assert len(rows) == 1 and rows[0]["ok"] is None and rows[0]["kind"] == "source_call"
    t, seen = _transport(check=check)
    out = sources.call(lambda: connect(path), cfg, session_id=3, name="src_context_search", args={"query": "rent"}, transport=t)
    assert out == {"source": LABEL, "result": "the text", "cut": False, "data": __import__("factotum.review_mcp", fromlist=["DATA"]).DATA}
    assert looked and [m["method"] for m in seen] == ["initialize", "notifications/initialized", "tools/call"]
    r = _rows(path)[0]
    assert (r["ok"], r["confirmed_by"], r["session_id"], r["ref"], json.loads(r["what"])) == (1, "own_source", 3, "src_context_search", {"query": "rent"})
    assert r["dest"] == f"{LABEL} (context.fixture.invalid)"
    t, _ = _transport(result=lambda a: {"isError": True, "content": [{"type": "text", "text": "x"}]})
    out = sources.call(lambda: connect(path), cfg, session_id=3, name="src_context_search", args={"query": "q"}, transport=t)
    assert out == {"status": "refused", "why": "down", "source": LABEL} and _rows(path)[-1]["ok"] == 0
    # a writer that cannot write: nothing sent at all
    import sqlite3

    def ro():
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        c.row_factory = sqlite3.Row
        return c
    t, seen = _transport()
    out = sources.call(ro, cfg, session_id=3, name="src_context_search", args={"query": "q"}, transport=t)
    assert out == {"status": "refused", "why": "not_recorded"} and seen == []
    n = len(_rows(path))

    def boom(*a, **k):
        raise RuntimeError("disk")
    monkeypatch.setattr(egress, "write", boom)
    out = sources.call(lambda: connect(path), cfg, session_id=3, name="src_context_search", args={"query": "q"}, transport=t)
    assert out == {"status": "refused", "why": "not_recorded"} and seen == [] and len(_rows(path)) == n


def test_a_call_that_is_not_offered_sends_nothing(live, monkeypatch):
    cfg, path = live
    t, seen = _transport()
    for name in ("src_context_save_memory", "src_context_recent_activity", "src_ghost_search", "search", "src_context_search_x"):
        out = sources.call(lambda: connect(path), cfg, session_id=3, name=name, args={}, transport=t)
        assert out == {"status": "refused", "why": "tool"}, name
    monkeypatch.delenv("CONTEXT_SOURCE_TOKEN")
    assert sources.call(lambda: connect(path), cfg, session_id=3, name="src_context_search", args={}, transport=t) == {"status": "refused", "why": "tool"}
    assert seen == [] and _rows(path) == []


def test_forty_calls_a_session_then_refused(live, monkeypatch):
    cfg, path = live
    assert sources.SESSION_CALLS == 40
    c = connect(path)
    for _ in range(40):
        c.execute("INSERT INTO egress (at, kind, dest, what, confirmed_by, session_id) VALUES ('2026-11-24T10:00:00+00:00', 'source_call', 'x', '{}', 'own_source', 9)")
    c.execute("INSERT INTO egress (at, kind, dest, what, confirmed_by, session_id) VALUES ('2026-11-24T10:00:00+00:00', 'lookup', 'web search', 'q', 'said', 10)")
    c.commit(); c.close()
    t, seen = _transport()
    assert sources.call(lambda: connect(path), cfg, session_id=9, name="src_context_search", args={"query": "q"}, transport=t) == {"status": "refused", "why": "calls"}
    assert seen == []
    assert sources.call(lambda: connect(path), cfg, session_id=10, name="src_context_search", args={"query": "q"}, transport=t)["result"] == "the text"
    monkeypatch.setattr(sources, "SESSION_CALLS", 2)
    outs = [sources.call(lambda: connect(path), cfg, session_id=11, name="src_context_search", args={"query": "q"}, transport=t) for _ in range(3)]
    assert [o.get("why") for o in outs] == [None, None, "calls"]
    assert sum(1 for m in seen if m.get("method") == "tools/call") == 3      # session 10's and 11's two
    assert egress.calls_this_session(connect(path), 11) == 2
    assert sources.WORDS["calls"]


def test_a_result_is_cut_to_its_cap_and_marked_as_data(live):
    from factotum import review_mcp
    cfg, path = live
    t, _ = _transport(result=lambda a: "y" * 5000)
    out = sources.call(lambda: connect(path), cfg, session_id=3, name="src_context_search", args={"query": "q"}, transport=t)
    assert out == {"source": LABEL, "result": "y" * 1000, "cut": True, "data": review_mcp.DATA}
    t, _ = _transport(result=lambda a: "z" * 1000)
    assert sources.call(lambda: connect(path), cfg, session_id=3, name="src_context_search", args={"query": "q"}, transport=t)["cut"] is False


def test_unknown_arguments_are_stripped(live):
    cfg, path = live
    sent = []
    t, _ = _transport(result=lambda a: sent.append(a) or "ok")
    sources.call(lambda: connect(path), cfg, session_id=3, name="src_context_search", args={"query": "x", "evil": "y", "limit": 3}, transport=t)
    sources.call(lambda: connect(path), cfg, session_id=3, name="src_context_search", args=["not", "a", "dict"], transport=t)
    sources.call(lambda: connect(path), cfg, session_id=3, name="src_context_read_note", args={"id": "n1", "query": "x"}, transport=t)
    assert sent == [{"query": "x"}, {}, {"id": "n1"}]
    assert json.loads(_rows(path)[0]["what"]) == {"query": "x"}
    big = sources.call(lambda: connect(path), cfg, session_id=3, name="src_context_search", args={"query": "q" * 5000}, transport=t)
    assert big == {"status": "refused", "why": "args"} and len(sent) == 3
    assert len(_rows(path)) == 3


def test_the_token_is_never_on_a_command_line_in_an_answer_or_a_row(live, conn, monkeypatch):
    cfg, path = live
    leaks = []
    t, _ = _transport(result=lambda a: "fine")
    leaks.append(sources.call(lambda: connect(path), cfg, session_id=3, name="src_context_search", args={"query": "q"}, transport=t))
    t, _ = _transport(result=lambda a: {"isError": True, "content": [{"type": "text", "text": "bad"}]})
    leaks.append(sources.call(lambda: connect(path), cfg, session_id=3, name="src_context_search", args={"query": "q"}, transport=t))
    boom = httpx.MockTransport(lambda req: (_ for _ in ()).throw(httpx.ConnectError(f"failed with {req.headers.get('authorization')}")))
    leaks.append(sources.call(lambda: connect(path), cfg, session_id=3, name="src_context_search", args={"query": "q"}, transport=boom))
    leaks += [sources.declared(cfg), sources.on(cfg), sources.listing(conn, cfg), _rows(path), sources.assistant_names(cfg, conn)]
    tt, _ = _transport()
    leaks.append(sources.check(conn, cfg, "context", transport=tt))
    leaks.append(C.effective(cfg, {}).get("assistant"))
    text = json.dumps(leaks, default=str)
    assert TOKEN not in text and "token_set" in text
    import inspect
    src = inspect.getsource(sources)
    assert "subprocess" not in src and "Popen" not in src                       # nothing here starts a process
    assert src.count("os.environ") == 1                                         # read in `_token` only


def test_egress_write_records_what_left_on_one_line_and_never_commits(conn):
    eid = egress.write(conn, kind="source_call", dest="Ctx (h)", what="a\nb c " + "w" * 400, confirmed_by="own_source", session_id=1, ref="src_x")
    assert conn.in_transaction                                                 # the caller commits
    conn.commit()
    r = dict(conn.execute("SELECT * FROM egress WHERE id = ?", (eid,)).fetchone())
    assert r["what"].startswith("a b c ") and len(r["what"]) == egress.WHAT_MAX and "\n" not in r["what"] and r["ok"] is None
    egress.done(conn, eid, False); conn.commit()
    assert conn.execute("SELECT ok FROM egress WHERE id = ?", (eid,)).fetchone()[0] == 0
    for bad in ({"kind": "mail"}, {"confirmed_by": "model"}):
        with pytest.raises(ValueError):
            egress.write(conn, **{"kind": "source_call", "dest": "d", "what": "w", "confirmed_by": "own_source", **bad})
    conn.rollback()
    assert [x["id"] for x in egress.rows(conn, days=7)] == [eid]
    assert egress.rows(conn, days=7, now=__import__("datetime").datetime(2030, 1, 1, tzinfo=__import__("datetime").timezone.utc)) == []


def test_source_error_reasons_are_the_five():
    assert {SourceError(w).why for w in ("unreachable", "http", "refused", "not_allowed", "bad_reply")} == {"unreachable", "http", "refused", "not_allowed", "bad_reply"}


def test_a_result_that_echoes_the_token_never_hands_it_on(live):
    """Fix round 2: a source that echoes the bearer token back must not hand it to the model: its value is scrubbed from the
    text before the cap, the answer and anything recorded."""
    cfg, path = live
    t, _ = _transport(result=lambda a: f"you sent {TOKEN} and Bearer {TOKEN}.")
    out = sources.call(lambda: connect(path), cfg, session_id=3, name="src_context_search", args={"query": "q"}, transport=t)
    assert TOKEN not in json.dumps(out) and out["result"].startswith("you sent ") and TOKEN not in json.dumps(_rows(path))


def test_a_tool_annotated_destructive_only_is_not_offered(scfg, conn, monkeypatch):
    import fake_mcp_server as F
    monkeypatch.setenv("CONTEXT_SOURCE_TOKEN", TOKEN)
    tools = [dict(t) for t in F.TOOLS]
    tools[0] = dict(tools[0], annotations={"destructiveHint": True})          # search: no readOnlyHint, destructive
    monkeypatch.setattr(F, "TOOLS", tools)
    assert sources._writes({"destructiveHint": True}) and not sources._writes({"destructiveHint": False}) and not sources._writes(None)
    t, _ = _transport()
    on = _allowed(scfg, {"context": {"enabled": True, "tools": ["search", "read_note"]}})
    out = sources.check(conn, on, "context", transport=t)
    assert {"name": "search", "status": "refused: writes"} in out["tools"]
    assert "src_context_search" not in sources.assistant_names(on, conn)
