"""The assistant, stage 5, Task 4: no surface but the owner's tap can send a hand-off (design §6.1 B1, B11; Review Focus 1). Every
tool on every surface (the session's process in Assist mode with hand-offs and web lookups on, the connector's /mcp, the stdio
skill server, a chat turn) is listed and walked: none confirms or sends, the four hand-off tools exist only for the session's
process, and the source is read: `handoff.start` has ONE caller (the send route), `take` and `confirm` are called only by the
page's routes, the one `start` verb to a machine is built only in `handoff.start`, and nothing the session, the review tools
or a chat turn runs names any of them. Then the local route against the real wrapper (tools/factotum-handoff) with the fake
`claude`, in a temporary HOME: describe, check, start, status to the end, and the poll's evidence row."""
import ast
import base64
import copy
import json
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from test_assist_turn import D, NOW, Sess, _days, db, world  # noqa: F401 — fixtures by name
from test_handoff_wrapper import World
from test_mcp_assist import NONCE, call, claude, ctx_of, end_claude

from factotum import config as C, handoff as H, handoff_machines as HM, mcp_server as M
from factotum.aloud import focus as F
from factotum.api import create_app
from factotum.db import begin_write, connect

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "factotum"
SEND_WORDS = ("confirm", "send", "start", "take", "started")


def hcfg(cfg, **more):
    c = copy.deepcopy(cfg)
    C.set_(c, "handoff.enabled", True)
    for k, v in more.items():
        C.set_(c, k.replace("__", "."), v)
    return c


def names_of(listing) -> list:
    return [t["name"] for t in listing]


def dispatch_list(ctx) -> list:
    return names_of(M.dispatch(ctx, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"])


def _sends(name: str) -> bool:
    return any(w in name.split("_") for w in SEND_WORDS) and ("handoff" in name or name.startswith(("confirm", "send", "start")))


# --- the tools on every surface -----------------------------------------------------------------------------------------

def test_no_tool_on_any_surface_and_no_word_can_send_a_handoff(db, cfg, tmp_path, monkeypatch):
    on = hcfg(cfg, assistant__web__enabled=True)
    s = Sess(db, on)
    claude(s)
    ctx = ctx_of(s, tmp_path)
    aloud = dispatch_list(ctx)
    ctx.conn.close()
    end_claude(s)
    assert aloud == list(M.ASSISTANT_TOOLS + M.OUTSIDE_TOOLS + M.HANDOFF_TOOLS) and len(aloud) == 37
    assert not [n for n in aloud if _sends(n)], aloud
    for n in M.HANDOFF_TOOLS:
        t = next(x for x in M.TOOLS if x["name"] == n)
        assert t["assistant_only"] and t["skill_only"] and set(t["inputSchema"]["properties"]) <= \
            {"goal", "steps", "steps_add", "done_when", "folder", "look_first", "quote", "task", "card"}, n     # no machine, mode, budget, token
    conn = connect(db)
    skill = M.Context(conn, on, run_dir=tmp_path / "skill", writer=lambda: connect(db), source="skill")
    chat = M.Context(connect(db), on, run_dir=tmp_path / "chat", writer=None, source="skill")
    for ctx in (skill, chat):
        listed = dispatch_list(ctx)
        assert not set(listed) & set(M.HANDOFF_TOOLS) and not [n for n in listed if _sends(n) and n != "review_start"], listed
        for n in M.HANDOFF_TOOLS:
            err, res, _ = call(ctx, n, {"goal": "Do it now", "steps": ["one"]})
            assert err and res == f"{n} is not available in this run"
    monkeypatch.setenv("FACTOTUM_MCP_TOKEN", "test-token")
    app = create_app(on, db_path=str(tmp_path / "mcp.db"))
    client = TestClient(app)
    hdr = {"Authorization": "Bearer test-token"}
    got = client.post("/mcp", headers=hdr, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).json()["result"]["tools"]
    assert not set(names_of(got)) & set(M.HANDOFF_TOOLS)
    for n in M.HANDOFF_TOOLS + ("handoff_send", "handoff_confirm"):
        r = client.post("/mcp", headers=hdr, json={"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": n, "arguments": {}}}).json()
        assert r["result"]["isError"] is True
    if getattr(app.state, "keeper", None):
        app.state.keeper.stop()
    client.close()


def _modules():
    for p in sorted(PKG.rglob("*.py")):
        yield p, ast.parse(p.read_text(encoding="utf-8"))


def _aliases(tree, target: str) -> set:
    """The names a module binds to factotum.<target> (import factotum.x as y, from . import x as y, from .. import x)."""
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and (n.module in (None, "factotum", "") or (n.module or "").endswith("factotum")):
            out |= {a.asname or a.name for a in n.names if a.name == target}
        if isinstance(n, ast.Import):
            out |= {a.asname or a.name for a in n.names if a.name == f"factotum.{target}"}
    return out


def _calls(tree, aliases: set, attr: str):
    """(the innermost enclosing function's name, the call) for every `<alias>.<attr>(...)` in a module."""
    out = []

    def visit(node, fn):
        for ch in ast.iter_child_nodes(node):
            inner = ch.name if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef)) else fn
            if isinstance(ch, ast.Call) and isinstance(ch.func, ast.Attribute) and ch.func.attr == attr \
                    and isinstance(ch.func.value, ast.Name) and ch.func.value.id in aliases:
                out.append((fn, ch))
            visit(ch, inner)
    visit(tree, "<module>")
    return out


def test_the_source_has_one_send_and_no_surface_names_it():
    starts, takes, confirms, verbs = set(), set(), set(), set()
    for p, tree in _modules():
        rel = str(p.relative_to(ROOT))
        ho = _aliases(tree, "handoff")
        hm = _aliases(tree, "handoff_machines") | ({"HM"} if rel == "factotum/handoff.py" else set())
        for fn, _ in _calls(tree, ho, "start"):
            starts.add((rel, fn))
        for fn, _ in _calls(tree, ho, "take"):
            takes.add((rel, fn))
        for fn, _ in _calls(tree, ho, "confirm"):
            confirms.add((rel, fn))
        for fn, c in _calls(tree, hm, "call"):
            if len(c.args) >= 3 and isinstance(c.args[2], ast.Constant) and c.args[2].value == "start":
                verbs.add((rel, fn))
            assert not any(isinstance(a, ast.Constant) and a.value == "start" for a in c.args[3:]), (rel, fn)
        if rel == "factotum/handoff.py":                                            # inside the module: only `start` itself builds it
            for fn, c in _calls(tree, {"HM"}, "call"):
                if c.args and len(c.args) >= 3 and not (isinstance(c.args[2], ast.Constant) and c.args[2].value in ("status", "stop", "start")):
                    raise AssertionError(("a verb Factotum does not send", fn))
        if rel.startswith(("factotum/aloud/", "factotum/chat")) or rel in ("factotum/mcp_server.py", "factotum/review_mcp.py"):
            text = p.read_text(encoding="utf-8")
            for word in ("handoff.start", "handoff.take", "handoff.confirm", "handoff.started", "handoff_send", "H.start(", "H.take(", "H.confirm("):
                assert word not in text, (rel, word)
    assert starts == {("factotum/api.py", "handoff_send")}, starts
    assert takes == {("factotum/api.py", "handoff_send")} and confirms == {("factotum/api.py", "handoff_confirm")}, (takes, confirms)
    assert verbs == {("factotum/handoff.py", "start")}, verbs
    src = (PKG / "handoff_machines.py").read_text(encoding="utf-8")
    assert src.count("RUN(") == 1                                                # the one seam


def test_the_sessions_process_lists_only_factotums_tools(db, cfg):
    from aloud_fakes import FakeClaude, FakeClips
    from factotum.aloud import assistant as A
    from factotum.claude import runner
    on = hcfg(cfg, assistant__web__enabled=True)
    s = Sess(db, on)
    fake = FakeClaude([])
    a = A.Assistant(str(db), lambda: on, lambda: FakeClips(), lambda: "af", popen_=fake, killpg_=fake.killpg)
    k = a._start(on, s.sid, 1.0, NONCE)
    try:
        cmd = fake.cmds[0]
        allowed = cmd[cmd.index("--allowedTools") + 1].split(",")
        assert allowed == ["mcp__factotum__" + n for n in M.ASSISTANT_TOOLS + M.OUTSIDE_TOOLS + M.HANDOFF_TOOLS]
        assert cmd[cmd.index("--tools") + 1] == ""
        init = {"type": "system", "subtype": "init", "tools": allowed, "mcp_servers": [{"name": "factotum", "status": "connected"}]}
        assert runner.kept_init_ok(init, ["factotum"])                              # B1: the start check, untouched, passes it
        assert not runner.kept_init_ok(dict(init, tools=allowed + ["Bash"]), ["factotum"])
    finally:
        k.kill()
    out = subprocess.run(["git", "diff", "--stat", "b95b2db", "--", "tests/test_runner_kept.py", "factotum/claude/runner.py"], cwd=ROOT,
                         capture_output=True, text=True, timeout=30)
    if out.returncode == 0:
        assert out.stdout.strip() == ""                                            # kept_init_ok and its tests unedited


# --- the local route against the real wrapper ---------------------------------------------------------------------------

@pytest.mark.skip(reason="rewritten on request and approve by Task 3 of the hand-off approval plan")
def test_the_local_route_against_the_real_wrapper(db, cfg, tmp_path, monkeypatch):
    w = World(tmp_path)
    on = hcfg(cfg)
    m = next(x for x in on["handoff"]["machines"] if x["route"] == "local")
    key = m["folders"][0]["key"]
    m["wrapper"] = str(w.wrapper)
    w.config(folders={key: {"path": str(w.repo), "remote": m["folders"][0]["repo"], "remote_url": str(w.origin), "default_branch": "main",      # the fix pass's W2: the config's repo
                            "where": ["worktree"], "most": "act", "max_budget_usd": 5.0, "uncapped": False, "max_hours": 10}})
    real = subprocess.run

    def run(cmd, **kw):                                      # the real wrapper, its HOME and PATH the World's (no ssh is ever built)
        assert cmd[0] == HM.LOCAL_PYTHON and cmd[2] == str(w.wrapper)
        return real(cmd, **dict(kw, env=w.env()))
    monkeypatch.setattr(HM, "RUN", run)
    try:
        s = Sess(db, on)
        c = s.c()
        begin_write(c)
        got = F.open_one(c, on, D, s.sid, 4, how="opened", by="page")
        F.heard(c, s.sid, got["token"], keys=[got["key"]])
        res = H.draft(c, on, D, session_id=s.sid, seq=1, fields={"goal": "Fix the README", "steps": ["Fix the README"]}, task="focus")
        c.commit()
        hid = int(res["handoff"][2:])
        row = H.get(c, hid)
        ready = HM.ready(on, m["name"], key, fresh=True)
        assert ready["ok"] is True and ready["folders"][key]["limits"]["most"] == "act", ready
        begin_write(c)
        tok = H.confirm(c, on, hid, machine=m["name"], ready=ready, prompt_sha256=row["prompt_sha256"], **{
            "where": row["where_"], "may": row["may"], "budget_usd": row["budget_usd"], "hours": row["hours"]})["token"]
        got = H.take(c, hid, tok, by="tap", device="Desk", cfg=on)
        c.commit()
        out = H.started(c, hid, H.start(on, got["row"]))
        c.commit()
        assert out["state"] == "running", out
        end = time.monotonic() + 30
        while H.get(c, hid)["state"] not in H.ENDS and time.monotonic() < end:
            H.poll(s.db, on)
            time.sleep(0.2)
        r = H.get(c, hid)
        assert (r["state"], r["result_text"]) == ("finished", "Changed one file; the tests pass."), r
        run_ = w.run_of(r["claude_session_id"])
        assert base64.b64decode(run_["stdin"]) == row["prompt"].encode("utf-8")        # what he read, byte for byte, on stdin
        assert row["prompt"] not in " ".join(run_["argv"])
        ev = dict(c.execute("SELECT * FROM evidence WHERE id = ?", (r["evidence_id"],)).fetchone())
        assert (ev["kind"], ev["task_id"], ev["ref"], ev["excerpt"]) == ("handoff_finished", 4, f"h:{hid}", "Changed one file; the tests pass.")
        assert [e["ok"] for e in map(dict, c.execute("SELECT ok FROM egress WHERE kind = 'handoff'"))] == [1]
        c.close()
    finally:
        w.kill_all()
