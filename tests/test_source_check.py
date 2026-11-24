"""`python -m factotum source-check ID [--db PATH]`: the one thing that fetches a source's tool listing. Against the fake MCP server
on 127.0.0.1 (never a real network): a line per declared read tool (found, missing, refused: writes, annotations: none), the
listing stored as `state.sources.<id>`, one call with its `egress` row, never the result's text and never the token."""
import json
from pathlib import Path

import pytest
import yaml

from factotum import sources
from factotum.db import connect, get_settings
from conftest import FIXTURE

import fake_mcp_server as F

TOKEN = "ctx-check-token-77aa88bb99cc"


def _config(tmp_path, monkeypatch, url, **decl):
    cfg = yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))
    src = cfg["assistant"]["sources"]["context"]
    src.update(url=url, read_tools=["search", "recent_activity", "read_note", "list_projects", "save_memory"], **decl)
    path = tmp_path / "cfg.yaml"
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    monkeypatch.setenv("FACTOTUM_CONFIG", str(path))
    return path


def _run(*argv):
    from factotum.__main__ import main
    return main(["source-check", *argv])


def test_source_check_lists_found_missing_and_refused_tools(tmp_path, monkeypatch, capsys):
    db = tmp_path / "s.db"
    with F.serve(token=TOKEN) as fake:
        _config(tmp_path, monkeypatch, fake.url)
        monkeypatch.setenv("CONTEXT_SOURCE_TOKEN", TOKEN)
        assert _run("context", "--db", str(db)) == 0
        methods = [json.loads(r["body"]).get("method") for r in fake.requests]
        calls = [json.loads(r["body"])["params"] for r in fake.requests if json.loads(r["body"]).get("method") == "tools/call"]
    out = capsys.readouterr().out
    lines = {l.split()[0]: l for l in out.splitlines() if l.startswith("  ")}
    assert "found" in lines["search"] and "annotations" not in lines["search"]
    assert "annotations: none" in lines["recent_activity"]
    assert "found" in lines["read_note"]
    assert "missing" in lines["list_projects"]
    assert "refused: writes" in lines["save_memory"]
    assert methods.count("tools/list") == 1 and calls == [{"name": "recent_activity", "arguments": {}}]   # the first read tool with no required argument
    assert "recent_activity answered" in out
    c = connect(db)
    st = get_settings(c)["state.sources.context"]
    assert [t["name"] for t in st["tools"]] == ["search", "recent_activity", "read_note"] and st["refused"] == ["save_memory"] and st["checked_at"]
    assert st["tools"][0] == {"name": "search", "description": "Search the notes.", "input_schema": F.TOOLS[0]["inputSchema"]}
    e = [dict(r) for r in c.execute("SELECT * FROM egress")]
    c.close()
    assert len(e) == 1 and (e[0]["kind"], e[0]["confirmed_by"], e[0]["session_id"], e[0]["ok"], e[0]["what"]) == ("source_call", "own_source", None, 1, "{}")
    assert e[0]["dest"] == "Claude Context (127.0.0.1)"


def test_source_check_calls_the_check_tool_and_exits_one_when_it_fails(tmp_path, monkeypatch, capsys):
    db = tmp_path / "s.db"
    with F.serve(token=TOKEN, result=lambda n, a: {"isError": True, "content": [{"type": "text", "text": F.RESULT_MARK}]}) as fake:
        _config(tmp_path, monkeypatch, fake.url, check_tool="read_note")
        monkeypatch.setenv("CONTEXT_SOURCE_TOKEN", TOKEN)
        assert _run("context", "--db", str(db)) == 1
        calls = [json.loads(r["body"])["params"]["name"] for r in fake.requests if json.loads(r["body"]).get("method") == "tools/call"]
    assert calls == ["read_note"]
    out = capsys.readouterr().out
    assert F.RESULT_MARK not in out and "read_note did not answer" in out
    with F.serve(token=TOKEN) as fake:
        _config(tmp_path, monkeypatch, fake.url, check_tool="save_memory")       # a refused tool is never called, even named
        assert _run("context", "--db", str(db)) == 1
        assert not [r for r in fake.requests if json.loads(r["body"]).get("method") == "tools/call"]
    with F.serve(token="other") as fake:
        _config(tmp_path, monkeypatch, fake.url)
        assert _run("context", "--db", str(db)) == 1                              # the listing itself failed (401)
    assert "did not answer" in capsys.readouterr().out


def test_source_check_refuses_an_oauth_source_with_its_sentence(tmp_path, monkeypatch, capsys):
    db = tmp_path / "s.db"
    with F.serve(token=TOKEN) as fake:
        _config(tmp_path, monkeypatch, fake.url, auth="oauth")
        monkeypatch.setenv("CONTEXT_SOURCE_TOKEN", TOKEN)
        assert _run("context", "--db", str(db)) == 2
        assert _run("ghost", "--db", str(db)) == 2
        _config(tmp_path, monkeypatch, fake.url, kind="skill")
        assert _run("context", "--db", str(db)) == 2
        _config(tmp_path, monkeypatch, fake.url)
        monkeypatch.delenv("CONTEXT_SOURCE_TOKEN")
        assert _run("context", "--db", str(db)) == 2
        assert fake.requests == []
    out = capsys.readouterr().out
    for key in ("oauth", "undeclared", "skill", "no_token"):
        assert sources.WORDS[key] in out, key


def test_source_check_never_prints_the_result_or_the_token(tmp_path, monkeypatch, capsys):
    db = tmp_path / "s.db"
    with F.serve(token=TOKEN, result=lambda n, a: f"{F.RESULT_MARK} {TOKEN}") as fake:
        _config(tmp_path, monkeypatch, fake.url)
        monkeypatch.setenv("CONTEXT_SOURCE_TOKEN", TOKEN)
        assert _run("context", "--db", str(db)) == 0
    cap = capsys.readouterr()
    for text in (cap.out, cap.err):
        assert TOKEN not in text and F.RESULT_MARK not in text
    c = connect(db)
    dump = json.dumps([dict(r) for r in c.execute("SELECT * FROM settings")] + [dict(r) for r in c.execute("SELECT * FROM egress")])
    c.close()
    assert TOKEN not in dump and F.RESULT_MARK not in dump
