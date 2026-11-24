"""Helpers for the stage 4 lookup tests (Task 3): a session with web lookups on, the model's `lookup_request` as the aloud
MCP child answers it, the stand-in reader (tests/fake_reader.py) started with a script written beside its settings file,
and a resolver that answers every name with public addresses. No `claude`, no network."""
import ast
import copy
import json
import threading
import time
from pathlib import Path

import fake_reader as FR
from test_mcp_assist import call, claude, ctx_of, end_claude

from factotum import config as C, outside
from factotum.db import begin_write, connect

PUB = [(2, 1, 6, "", ("93.184.215.14", 0))]


def pub(host, port, *a, **k):
    return PUB


ANSWER = {"findings": [{"claim": "Registration closes on January twelfth.", "url": "https://example.org/register", "date": "2027-01-12",
                        "confidence": "high", "others_disagree": False}], "answered": True}


def good_events(answer=ANSWER):
    """A fetch of the page the answer cites, then the answer."""
    return [FR.tool_use("WebFetch", {"url": "https://example.org/register", "prompt": "when"}, "t1"),
            FR.tool_result("t1", "Registration closes on 12 January."), FR.result(json.dumps(answer))]


def web_cfg(cfg, *, fetch=True, **more):
    c = copy.deepcopy(cfg)
    C.set_(c, "assistant.web.enabled", True)
    C.set_(c, "assistant.web.fetch", fetch)
    for k, v in more.items():
        C.set_(c, k.replace("__", "."), v)
    return c


class Reader:
    """`popen_` for the worker: writes `script` (or `script(n)` for the n-th start) beside the settings file, records each
    start (its argv and when), then starts the stand-in."""

    def __init__(self, script):
        self.script = script
        self.starts: list[dict] = []
        self.procs: list = []
        self.lock = threading.Lock()

    def __call__(self, cmd, **kw):
        settings = Path(cmd[cmd.index("--settings") + 1])
        with self.lock:
            n = len(self.starts)
            s = self.script(n) if callable(self.script) else self.script
            self.starts.append({"argv": list(cmd), "at": time.monotonic(), "run_dir": str(settings.parent)})
        (settings.parent / "fake-reader.json").write_text(json.dumps(s))
        p = FR.popen(cmd, **kw)
        self.procs.append(p)
        return p


def ask(s, tmp_path, heard, question, about="none"):
    """One model turn whose heard text is `heard` (as the turn stored it) calling lookup_request; (seq, err, res)."""
    seq = claude(s)
    c = s.c()
    c.execute("UPDATE aloud_turns SET heard = ? WHERE session_id = ? AND seq = ?", (heard, s.sid, seq))
    c.commit()
    c.close()
    ctx = ctx_of(s, tmp_path)
    try:
        err, res, _ = call(ctx, "lookup_request", {"question": question, "about": about})
    finally:
        ctx.conn.close()
    end_claude(s)
    return seq, err, res


def lookup(s, lid):
    return s.read(lambda c: (lambda r: dict(r) if r else None)(c.execute("SELECT * FROM lookups WHERE id = ?", (lid,)).fetchone()))


def lookups(s):
    return s.read(lambda c: [dict(r) for r in c.execute("SELECT * FROM lookups ORDER BY id")])


def egress_rows(s):
    return s.read(lambda c: [dict(r) for r in c.execute("SELECT * FROM egress ORDER BY id")])


def count(s, table):
    return s.read(lambda c: c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def wait_state(db, lid, states, timeout=20):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        c = connect(db)
        try:
            r = c.execute("SELECT state FROM lookups WHERE id = ?", (lid,)).fetchone()
        finally:
            c.close()
        if r is not None and r[0] in states:
            return r[0]
        time.sleep(0.05)
    raise AssertionError(f"lookup {lid} never reached {states}")


def queue(db, question="when does the library open", *, session_id=None, own=1, confirmed_by="own_words", fetch=1, task_id=None):
    """A queued lookup written straight into the table (as `request` or `confirm` leaves one)."""
    c = connect(db)
    try:
        begin_write(c)
        lid = c.execute("INSERT INTO lookups (session_id, turn_seq, asked_at, question, qnorm, task_id, own_words, state, confirmed_by, "
                        "confirmed_at, fetch) VALUES (?, NULL, datetime('now'), ?, ?, ?, ?, 'queued', ?, ?, ?)",
                        (session_id, question, outside.qnorm(question), task_id, own, confirmed_by,
                         __import__("factotum.db", fromlist=["now_iso"]).now_iso(), fetch)).lastrowid
        c.commit()
        return lid
    finally:
        c.close()


# --- B11: every surface's tools, and every caller of the yes -----------------------------------------------------------------

NETWORK = ("mail_", "slack_", "discord_", "plaud_", "calendar_")     # tools whose function is a network client's (left to the scan)
ROOT = Path(__file__).resolve().parent.parent


def contexts(s, db, cfg, tmp_path):
    """One Context per surface that has tools: the aloud mode in Assist mode and in Review mode (each with a Claude turn
    open), the connector (apply mode, so every tool it can ever have), the skill server, and a chat turn."""
    from test_assist_turn import Sess
    from factotum import mcp_server as M
    out = []
    claude(s)
    out.append(ctx_of(s, tmp_path / "a"))
    rv = Sess(db, cfg, mode="review", review=False)
    claude(rv)
    out.append(ctx_of(rv, tmp_path / "r"))
    for source, apply_ in (("connector", True), ("skill", True)):
        out.append(M.Context(connect(db), cfg, run_dir=tmp_path / source, writer=lambda: connect(db), apply_writes=apply_, source=source))
    out.append(M.Context(connect(db), cfg, run_dir=tmp_path / "chat", source="skill"))
    return out


def callers(fn: str) -> set[tuple[str, str]]:
    """(file under factotum/, enclosing function) of every call of `outside.<fn>` (or a bare `<fn>` inside outside.py)."""
    found = set()
    for p in sorted((ROOT / "factotum").rglob("*.py")):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        rel = str(p.relative_to(ROOT / "factotum"))

        def walk(node, where):
            for ch in ast.iter_child_nodes(node):
                w = ch.name if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef)) else where
                if isinstance(ch, ast.Call):
                    f = ch.func
                    if (isinstance(f, ast.Attribute) and f.attr == fn and isinstance(f.value, ast.Name) and f.value.id == "outside") \
                            or (rel == "outside.py" and isinstance(f, ast.Name) and f.id == fn):
                        found.add((rel, where))
                walk(ch, w)
        walk(tree, "<module>")
    return found
