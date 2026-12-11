"""The assistant, stage 5, Task 4, as hand-off approval made it: no surface but the owner's tap can send a hand-off, and only his
passkey's signature, checked by the machine, starts one (design §6.1 B1, B11; Review Focus 1; hand-off approval §2's
anti-goals). Every tool on every surface (the session's process in Assist mode with hand-offs and web lookups on, the
connector's /mcp, the stdio skill server, a chat turn) is listed and walked: none confirms, sends, approves or refuses, the four
hand-off tools exist only for the session's process, and the source is read: `handoff.request` has ONE caller (the send
route), `handoff.approve` ONE (the approve route), `take`, `confirm` and `refuse` are called only by the page's routes, the
`request` and `approve` verbs to a machine are built only in those two functions, the verbs Factotum names are the wrapper's
six, no code opens a machine's own file for writing, and nothing the session, the review tools or a chat turn runs names
any of them. Then the local route against the real wrapper (tools/factotum-handoff, version 2) with the fake `claude`, in a
temporary HOME whose file trusts the World's test key: describe, check, request, an approval signed by that key, status to
the end, and the poll's evidence row."""
import ast
import base64
import copy
import json
import re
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
SEND_WORDS = ("confirm", "send", "start", "take", "started", "request", "requested", "approve", "approved", "refuse")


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
    return any(w in name.split("_") for w in SEND_WORDS) and ("handoff" in name or name.startswith(("confirm", "send", "start", "approve",
                                                                                                    "refuse")))


# --- the tools on every surface -----------------------------------------------------------------------------------------

def test_no_tool_on_any_surface_and_no_word_can_send_a_handoff(db, cfg, tmp_path, monkeypatch):
    on = hcfg(cfg, assistant__web__enabled=True)
    s = Sess(db, on)
    claude(s)
    ctx = ctx_of(s, tmp_path)
    aloud = dispatch_list(ctx)
    ctx.conn.close()
    end_claude(s)
    # moved on purpose (calendar edit and Talk, 2026-11-28): + assistant_edit after the stats tool: 38 became 39
    assert aloud == list(M.ASSISTANT_TOOLS + M.STATS_TOOLS + M.EDIT_TOOLS + M.OUTSIDE_TOOLS + M.HANDOFF_TOOLS) and len(aloud) == 40     # moved on purpose (2026-12-11): + assistant_target, 39 became 40; 37 + the stats
    # tool of task stats 1v (an Assist session with web lookups and hand-offs on)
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
    for n in M.HANDOFF_TOOLS + ("handoff_send", "handoff_confirm", "handoff_approve", "handoff_refuse", "handoff_request"):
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
    found = {n: set() for n in ("request", "approve", "take", "confirm", "refuse")}
    verbs: dict = {}
    for p, tree in _modules():
        rel = str(p.relative_to(ROOT))
        ho = _aliases(tree, "handoff")
        hm = _aliases(tree, "handoff_machines") | ({"HM"} if rel == "factotum/handoff.py" else set())
        for name in found:
            for fn, _ in _calls(tree, ho, name):
                found[name].add((rel, fn))
        for fn, c in _calls(tree, hm, "call"):
            if len(c.args) >= 3 and isinstance(c.args[2], ast.Constant):
                verbs.setdefault(c.args[2].value, set()).add((rel, fn))
            assert not any(isinstance(a, ast.Constant) and a.value in ("start", "request", "approve") for a in c.args[3:]), (rel, fn)
        if rel == "factotum/handoff.py":                                            # inside the module: the verbs it may send
            for fn, c in _calls(tree, {"HM"}, "call"):
                if c.args and len(c.args) >= 3 and not (isinstance(c.args[2], ast.Constant)
                                                        and c.args[2].value in ("status", "stop", "request", "approve")):
                    raise AssertionError(("a verb Factotum does not send", fn))
        if rel.startswith(("factotum/aloud/", "factotum/chat")) or rel in ("factotum/mcp_server.py", "factotum/review_mcp.py"):
            text = p.read_text(encoding="utf-8")
            for word in ("handoff.start", "handoff.take", "handoff.confirm", "handoff.started", "handoff.request", "handoff.requested",
                         "handoff.approve", "handoff.approved", "handoff.refuse", "handoff_send", "handoff_approve", "handoff_refuse",
                         "H.start(", "H.take(", "H.confirm(", "H.request(", "H.approve(", "H.refuse("):
                tail = "(?![A-Za-z0-9_])" if word[-1].isalnum() or word[-1] == "_" else ""       # handoff_refused is not handoff_refuse
                assert not re.search(r"(?<![A-Za-z0-9_])" + re.escape(word) + tail, text), (rel, word)
    assert found["request"] == {("factotum/api.py", "handoff_send")}, found
    assert found["approve"] == {("factotum/api.py", "handoff_approve")}, found
    assert found["take"] == {("factotum/api.py", "handoff_send")} and found["confirm"] == {("factotum/api.py", "handoff_confirm")}, found
    assert found["refuse"] == {("factotum/api.py", "handoff_refuse")}, found
    assert verbs.get("request") == {("factotum/handoff.py", "request")} and verbs.get("approve") == {("factotum/handoff.py", "approve")}, verbs
    assert "start" not in verbs and set(verbs) <= set(HM.VERBS), verbs
    src = (PKG / "handoff_machines.py").read_text(encoding="utf-8")
    assert src.count("RUN(") == 1                                                # the one seam


SEND_FNS = {"confirm": {("api.py", "handoff_confirm")}, "take": {("api.py", "handoff_send")},
            "request": {("api.py", "handoff_send")}, "approve": {("api.py", "handoff_approve")},
            "refuse": {("api.py", "handoff_refuse")}}


def test_every_way_of_naming_the_send_reaches_only_its_route():
    """FIX 6 of the whole-stage review: the scan that follows every way a module can name a function (attribute access through
    any alias, `from … import … as`, `getattr`, `vars`, `__dict__`; `tests/lookup_helpers.callers`, now generic over the
    module) finds `handoff.confirm`, `take`, `request`, `approve` and `refuse` reached from their one route each and nowhere
    else under factotum/."""
    from lookup_helpers import callers
    for fn, want in SEND_FNS.items():
        assert callers(fn, module="handoff") == want, fn


def test_the_send_scan_follows_every_way_of_naming_a_function(tmp_path):
    """The scan above is not fooled by an imported name, an alias, a module alias, `getattr`, `vars` or `__dict__`."""
    from lookup_helpers import callers
    for fn in SEND_FNS:
        d = tmp_path / fn
        d.mkdir()
        planted = {
            "a.py": f"from .handoff import {fn} as go\n\ndef peek(w):\n    go(w)\n",
            "b.py": f"import factotum.handoff as h\n\ndef peek(w):\n    h.{fn}(w)\n",
            "c.py": "from factotum import handoff as h\n\ndef peek(w):\n    return getattr(h, 'ap' + 'prove')\n",
            "d.py": f"from . import handoff\n\ndef peek(w):\n    f = handoff.{fn}\n    return f\n",
            "e.py": f"from .handoff import {fn}\n",
            "f.py": "from . import handoff\n\ndef peek(w):\n    return vars(handoff)\n",
            "g.py": "from . import handoff as x\n\ndef peek(w):\n    return x.__dict__\n",
        }
        for name, text in planted.items():
            (d / name).write_text(text, encoding="utf-8")
        got = callers(fn, root=d, module="handoff")
        assert {f for f, _ in got} == set(planted), (fn, got)
        (d / "ok.py").write_text("from . import handoff_machines\n\ndef peek(w):\n    handoff_machines.call(w)\n", encoding="utf-8")
        assert "ok.py" not in {f for f, _ in callers(fn, root=d, module="handoff")}


WRAPPER_SRC = (ROOT / "tools" / "factotum-handoff").read_text(encoding="utf-8")
WRITERS = ("open", "write_text", "write_bytes", "mkdir", "makedirs", "chmod", "replace", "rename", "unlink", "touch", "symlink_to",
           "copyfile", "copy", "copy2", "move")


def test_no_code_of_factotums_writes_a_machines_file_and_its_verbs_are_the_wrappers_six():
    """Anti-goal 4 (hand-off approval §2): the public key a machine trusts can be neither added nor changed by Factotum. No
    module under factotum/ names the wrapper's own file (.config/factotum-handoff, its config.json) in any string, and no
    call that opens or writes a file (open, os.open, write_text, write_bytes, …) is given such a path; the verbs Factotum
    may name a machine are exactly the wrapper's six, none of which writes its file."""
    wverbs = next(ast.literal_eval(n.value) for n in ast.parse(WRAPPER_SRC).body
                  if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "VERBS")
    assert tuple(HM.VERBS) == tuple(wverbs) and len(HM.VERBS) == 6 and "start" not in HM.VERBS
    assert set(HM.ARGS) == set(HM.VERBS)
    bad = []
    for p, tree in _modules():
        rel = str(p.relative_to(ROOT))
        docs = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}   # docstrings
        for n in ast.walk(tree):                         # and the sentences a person reads (WORDS: "Open ~/.config/… there")
            if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "WORDS" for t in n.targets):
                docs |= {id(x) for x in ast.walk(n.value) if isinstance(x, ast.Constant)}
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs and (
                    "factotum-handoff/" in n.value or ".config/factotum-handoff" in n.value or n.value == ".config"):
                bad.append((rel, n.lineno, n.value[:60]))
            if isinstance(n, ast.Call):
                name = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", None)
                if name in WRITERS:
                    for a in ast.walk(n):
                        if isinstance(a, ast.Constant) and isinstance(a.value, str) and "factotum-handoff" in a.value:
                            bad.append((rel, n.lineno, name))
    assert bad == [], bad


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
        # moved on purpose (calendar edit and Talk, 2026-11-28): + assistant_edit after the stats tool
        assert allowed == ["mcp__factotum__" + n for n in M.ASSISTANT_TOOLS + M.STATS_TOOLS + M.EDIT_TOOLS + M.OUTSIDE_TOOLS + M.HANDOFF_TOOLS]   # task stats 1v
        assert cmd[cmd.index("--tools") + 1] == ""
        init = {"type": "system", "subtype": "init", "tools": allowed, "mcp_servers": [{"name": "factotum", "status": "connected"}]}
        assert runner.kept_init_ok(init, ["factotum"])                              # B1: the start check, untouched, passes it
        assert not runner.kept_init_ok(dict(init, tools=allowed + ["Bash"]), ["factotum"])
    finally:
        k.kill()
    # the base moved on purpose (task stats 1b): d053d29 added the tagging run kind's budget, timeout and model lines to runner.py's three
    # tables and nothing else (git diff b95b2db d053d29 -- factotum/claude/runner.py shows those three lines only); and again (task stats
    # 2): ffa918a added the highlight run kind's three lines and nothing else (git diff d053d29 ffa918a -- the same two files)
    # and moved on purpose again (the December backlog, a run marked before it starts, claude/marks.py): runner.py's `run` and
    # `Usage` changed, so the file is compared from its kept-open section on (kept_init_ok and KeptOpen), the tests whole
    out = subprocess.run(["git", "diff", "--stat", "ffa918a", "--", "tests/test_runner_kept.py"], cwd=ROOT,
                         capture_output=True, text=True, timeout=30)
    if out.returncode == 0:
        assert out.stdout.strip() == ""                                            # kept_init_ok's tests unedited
        old = subprocess.run(["git", "show", "ffa918a:factotum/claude/runner.py"], cwd=ROOT, capture_output=True, text=True, timeout=30)
        cut = "# --- one process kept open for a session"
        now = (ROOT / "factotum" / "claude" / "runner.py").read_text()
        assert old.returncode == 0 and cut in old.stdout and old.stdout[old.stdout.index(cut):] == now[now.index(cut):]   # kept_init_ok unedited


# --- the local route against the real wrapper ---------------------------------------------------------------------------

def test_the_local_route_against_the_real_wrapper(db, cfg, tmp_path, monkeypatch):
    """Factotum's real `call` against the real version 2 wrapper under a test HOME whose file trusts the World's test key:
    the draft, the confirm on a fresh readiness check, the take, the request (nothing starts), an approval signed by
    ANOTHER key that the machine refuses (still awaiting), then one signed by the World's key, the run by the fake `claude`
    to its end and the poll's evidence row."""
    from test_handoff_p256 import new_key
    from test_handoff_wrapper import unb64
    w = World(tmp_path)
    on = hcfg(cfg)
    m = next(x for x in on["handoff"]["machines"] if x["route"] == "local")
    m["wrapper"] = str(w.wrapper)
    key = next(f["key"] for f in on["handoff"]["folders"] if f["machine"] == m["name"])
    on["handoff"]["folders"] = [dict(f, path=str(w.repo), repo="origin") if f["machine"] == m["name"] else f      # its origin is a
                                for f in on["handoff"]["folders"]]                                               # local bare repo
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
        assert ready["ok"] is True and ready["folders"][key]["limits"]["most"] == "act" and ready["approvers"], ready
        begin_write(c)
        tok = H.confirm(c, on, hid, machine=m["name"], ready=ready, prompt_sha256=row["prompt_sha256"], **{
            "where": row["where_"], "may": row["may"], "budget_usd": row["budget_usd"], "hours": row["hours"]})["token"]
        got = H.take(c, hid, tok, by="tap", device="Desk", cfg=on)
        c.commit()
        out = H.requested(c, hid, H.request(on, got["row"]), cfg=on, request_id=got["request"])
        c.commit()
        assert out == {"state": "awaiting", "error": None, "stop": False}, out
        assert w.runs() == [] and not (w.repo / ".claude").exists()                  # a request starts nothing
        appr = H.approval_public(H.get(c, hid))
        assert appr["summary"]["path"] == str(w.repo.resolve()) and appr["summary"]["where"] == "worktree"
        assert appr["rp_id"] == "factotum.invalid"
        challenge = unb64(appr["challenge"])
        other = w.assertion(challenge, key=new_key())                                  # a key the machine's file does not hold
        out = H.approved(c, hid, H.approve(on, H.get(c, hid), other), credential_id=other["id"], request_id=got["request"])
        c.commit()
        assert out["state"] == "awaiting" and out["error"] == "not_approved" and w.runs() == []
        mine = w.assertion(challenge)
        out = H.approved(c, hid, H.approve(on, H.get(c, hid), mine), credential_id=mine["id"], request_id=got["request"])
        c.commit()
        assert out["state"] == "running", out
        end = time.monotonic() + 30
        while H.get(c, hid)["state"] not in H.ENDS and time.monotonic() < end:
            H.poll(s.db, on)
            time.sleep(0.2)
        r = H.get(c, hid)
        assert (r["state"], r["result_text"]) == ("finished", "Changed one file; the tests pass."), r
        assert r["approved_by"] == "Test phone"
        run_ = w.run_of(r["claude_session_id"])
        assert base64.b64decode(run_["stdin"]) == row["prompt"].encode("utf-8")        # what he read, byte for byte, on stdin
        assert row["prompt"] not in " ".join(run_["argv"])
        ev = dict(c.execute("SELECT * FROM evidence WHERE id = ?", (r["evidence_id"],)).fetchone())
        assert (ev["kind"], ev["task_id"], ev["ref"], ev["excerpt"]) == ("handoff_finished", 4, f"h:{hid}", "Changed one file; the tests pass.")
        assert [e["ok"] for e in map(dict, c.execute("SELECT ok FROM egress WHERE kind = 'handoff'"))] == [1]
        assert c.execute("SELECT outcome FROM handoff_requests WHERE id = ?", (got["request"],)).fetchone()[0] == "approved"
        c.close()
    finally:
        w.kill_all()
