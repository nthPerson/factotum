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


def callers(fn: str, root: Path | None = None, module: str = "outside") -> set[tuple[str, str]]:
    """(file under factotum/ (or `root`), enclosing function) of every way a module reaches `<module>.<fn>` (`outside` unless
    named; the hand-off's send uses it for `handoff`): a call or a reference through the module (`<module>.<fn>`, an alias
    from `from . import <module> as o` or `import factotum.<module> as o`), an import of the name itself (`from .<module>
    import <fn>`, with or without `as`) and every use of that name, a `getattr`, `vars` or `__dict__` on the module (it can
    reach any of them), or a bare `<fn>` inside <module>.py."""
    base = root or (ROOT / "factotum")
    found = set()
    for p in sorted(Path(base).rglob("*.py")):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        rel = str(p.relative_to(base))
        mods, names = {module}, set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                m = node.module or ""
                if m.split(".")[-1] == module:
                    names |= {a.asname or a.name for a in node.names if a.name == fn}
                else:
                    mods |= {a.asname or a.name for a in node.names if a.name == module}
            elif isinstance(node, ast.Import):
                mods |= {a.asname for a in node.names if a.name.split(".")[-1] == module and a.asname}

        def is_mod(v) -> bool:
            return (isinstance(v, ast.Name) and v.id in mods) or (isinstance(v, ast.Attribute) and v.attr == module)

        def walk(node, where):
            for ch in ast.iter_child_nodes(node):
                w = ch.name if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef)) else where
                hit = (isinstance(ch, ast.Attribute) and ch.attr == fn and is_mod(ch.value)) \
                    or (isinstance(ch, ast.Name) and ch.id in names) \
                    or (isinstance(ch, ast.ImportFrom) and (ch.module or "").split(".")[-1] == module and any(a.name == fn for a in ch.names)) \
                    or (isinstance(ch, ast.Call) and isinstance(ch.func, ast.Name) and ch.func.id in ("getattr", "vars")
                        and ch.args and is_mod(ch.args[0])) \
                    or (isinstance(ch, ast.Attribute) and ch.attr == "__dict__" and is_mod(ch.value)) \
                    or (rel == f"{module}.py" and isinstance(ch, ast.Call) and isinstance(ch.func, ast.Name) and ch.func.id == fn)
                if hit:
                    found.add((rel, w))
                walk(ch, w)
        walk(tree, "<module>")
    return found
