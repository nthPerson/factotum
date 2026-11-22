"""A restart in the middle of a Review aloud session (part 5, task 7): run by hand, never by a test.

    python tools/aloud_restart.py --copy-of DB --port 8751 [--real-claude] [--early] [--out DIR] [--config PATH]
                                  [--app-root DIR] [--mic-wav WAV] [--playwright DIR] [--chromium PATH] [--node PATH]

It proves on a database COPY that a service restart in the middle of a session, even in the middle of a spoken reply, loses
nothing and leaves no process behind. Each round makes its own copy of DB (SQLite's backup API, the source opened read-only)
and starts a second server on it (`python -m factotum serve --port PORT --no-scheduler`, in a session of its own, its PID
recorded); Review aloud, listening and sentences are switched on in the copy's Settings. tools/aloud_restart.mjs drives
Chromium at 390×844 with a fake microphone (MIC, by default a silent WAV made under --out) on the Review tab.

Two rounds with a fake Claude: a config COPY under --out whose `claude.binary` is a shim running tests/fake_claude.py in its
`serve_mcp` mode (the MCP server of the run started as its child), with a reply that says one sentence, waits 20 s and says
another. Review aloud is started, the item read, a sentence typed; when the bar says Answering, the server's descendants are
recorded (`ps -o pid,pgid,ppid,args`: the shim, its MCP child, the reading voice and the ear) with the copy's tray and pass
rows, and the server is killed: round 1 with SIGTERM (its shutdown runs; at most 20 s, as the unit's TimeoutStopSec), round 2
with SIGKILL (nothing of it runs). 10 s after it ended, every recorded process still alive is listed (and then ended by its
PID). The server is started again: within 6 s the bar must read "Review aloud stopped. Tap to start again.", the tray and
pass rows must equal the recorded ones and the session row's end_why be `restart`; Start again must read an item. Then the
session is stopped, the browser closed, and the second server's descendants recorded and ended with SIGTERM.

`--early`: a third round, SIGKILL one second after Start is pressed, while the workers are still loading (what the end of
stdin cannot end; the parent watch does); it fails unless a voice or an ear worker was recorded under the server before the
kill (looked for up to 4 s more), so it never passes on an empty list. A round that stops early records the server's
descendants before it kills the server, so the end's check sees what that leaves. The config copy is created 0600. `--real-claude` (a paid check; no turn is written, and the warm start writes no `runs` row; not measured to be free: at
most a fraction of a cent): one
round on the owner's config as it is (the real `claude`), sentences on: the session is started, the warm start awaited (the
`claude` process and its MCP child among the descendants) and the server killed with SIGKILL before any turn; the copy's
`runs` rows written meanwhile are printed. `--app-root`: run the server from another checkout (to measure the code before a
change); tests/fake_claude.py and the driver are always this checkout's.

A table of pass / fail per check; exit 1 on any fail, 2 when a round could not be made. Its last check is that nothing it
recorded is alive, PORT is free and the GPU holds none of its processes (nvidia-smi). It never prints the config's contents,
never touches the live database but to read it once per round, makes no Claude run but the real-claude round's warm start,
and ends everything it started on any exit (Ctrl-C and SIGTERM too), each by its PID."""
from __future__ import annotations

import argparse
import json
import os
import queue
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import wave
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

LOST = "Review aloud stopped. Tap to start again."
SENTENCE = "where did this one come from"       # typed: no answer the matcher takes, so it goes to Claude
REPLY = ["That item comes from your course reading. ", "It has no date on it yet."]
STOP_WAIT_S = 20                                 # a SIGTERM'd server must end within this (the unit's TimeoutStopSec)
AFTER_S = 10                                     # after the server ended, how long its children may take to go
LOST_MS = 6000                                   # after the new server is up, the bar must say the session stopped within this
ROWS = ("tray", "tray_rev", "review_passes", "review_pass_items")


def now() -> str:
    return datetime.now().strftime("%H:%M:%S")


# --- processes: recorded by PID with their start time, so a reused PID is never taken for ours --------------------------

def _stat(pid: int):
    try:
        with open(f"/proc/{pid}/stat") as f:
            rest = f.read().rsplit(")", 1)[1].split()
        return rest[0], int(rest[19])                 # state, starttime
    except (OSError, IndexError, ValueError):
        return None, None


def table() -> list[dict]:
    out = subprocess.run(["ps", "-e", "-o", "pid=,pgid=,ppid=,args="], capture_output=True, text=True, timeout=10).stdout
    rows = []
    for line in out.splitlines():
        parts = line.split(None, 3)
        if len(parts) >= 3:
            rows.append({"pid": int(parts[0]), "pgid": int(parts[1]), "ppid": int(parts[2]), "args": parts[3] if len(parts) > 3 else ""})
    return rows


def kind(args: str) -> str:
    if "fake_claude.py" in args or "--input-format stream-json" in args:
        return "claude"
    if "factotum mcp" in args:
        return "mcp"
    if "worker.py" in args and "--engine kokoro" in args:
        return "voice"
    if "worker.py" in args and "--engine whisper" in args:
        return "ear"
    return "other"


class Procs:
    """Every process the tool started or found under one it started: pid -> {role, kind, args, start}."""

    def __init__(self):
        self.rec: dict[int, dict] = {}

    def add(self, pid: int, role: str, args: str = "") -> None:
        st, start = _stat(pid)
        if st is not None and pid not in self.rec:
            self.rec[pid] = {"role": role, "kind": kind(args) if args else role, "args": args[:160], "start": start}

    def alive(self, pid: int) -> bool:
        st, start = _stat(pid)
        r = self.rec.get(pid)
        return st is not None and st != "Z" and (r is None or start == r["start"])

    def tree(self, root: int, role: str) -> list[dict]:
        """The descendants of `root` now, recorded."""
        rows = table()
        kids: dict[int, list] = {}
        for r in rows:
            kids.setdefault(r["ppid"], []).append(r)
        found, todo = [], [root]
        while todo:
            for r in kids.get(todo.pop(), []):
                found.append(r)
                todo.append(r["pid"])
        for r in found:
            self.add(r["pid"], role, r["args"])
            r["kind"] = kind(r["args"])
        return found

    def end(self, pid: int, sig=signal.SIGKILL) -> None:
        if self.alive(pid):
            try:
                os.kill(pid, sig)
            except ProcessLookupError:
                pass

    def living(self, pids) -> list[int]:
        return [p for p in pids if self.alive(p)]


def wait_gone(procs: Procs, pids, within: float) -> list[int]:
    end = time.monotonic() + within
    while time.monotonic() < end:
        if not procs.living(pids):
            return []
        time.sleep(0.1)
    return procs.living(pids)


# --- the copy, the config, the server ------------------------------------------------------------------------------

def copy_db(src: str, dst: Path) -> None:
    for suffix in ("", "-wal", "-shm"):
        Path(str(dst) + suffix).unlink(missing_ok=True)
    s = sqlite3.connect(f"file:{Path(src).resolve()}?mode=ro", uri=True)
    d = sqlite3.connect(str(dst))
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()


def fake_config(owner_cfg: Path, out: Path, python: str) -> Path:
    """A copy of the owner's config with only claude.binary changed (a shim running the fake in serve_mcp mode). Never printed."""
    script = out / "fake-claude.json"
    init = {"mcp_servers": [{"name": "factotum", "status": "connected"}], "tools": ["mcp__factotum__review_status"]}
    delta = lambda t: {"type": "stream_event", "event": {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": t}}}
    result = {"type": "result", "subtype": "success", "is_error": False, "result": "".join(REPLY), "num_turns": 1, "duration_ms": 20500,
              "duration_api_ms": 20000, "total_cost_usd": 0.0, "usage": {"input_tokens": 0, "cache_read_input_tokens": 0,
                                                                       "cache_creation_input_tokens": 0, "output_tokens": 0}}
    events = [{"type": "stream_event", "event": {"type": "message_start", "message": {"id": "m1"}}}, delta(REPLY[0]), {"sleep": 20},
              delta(REPLY[1]), result]
    script.write_text(json.dumps({"mode": "serve_mcp", "init": init, "turns": [{"events": events}] * 4}))
    shim = out / "fake-claude.sh"
    shim.write_text(f"#!/bin/sh\nFAKE_CLAUDE_SCRIPT='{script}'\nexport FAKE_CLAUDE_SCRIPT\n"
                    f"exec '{python}' '{ROOT / 'tests' / 'fake_claude.py'}' \"$@\"\n")
    shim.chmod(0o755)
    with open(owner_cfg, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    cfg.setdefault("claude", {})["binary"] = str(shim)
    path = out / "factotum.fake-claude.yaml"
    path.unlink(missing_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)     # 0600 from its first byte: it holds the owner's config
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(yaml.safe_dump(cfg, sort_keys=False))
    return path


def silent_wav(path: Path, seconds: float = 4.0) -> Path:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes(b"\0\0" * int(48000 * seconds))
    return path


class Server:
    def __init__(self, a, db: Path, cfg: Path, log: Path, procs: Procs, role: str):
        self.base = f"http://127.0.0.1:{a.port}"
        env = dict(os.environ, FACTOTUM_DB=str(db), FACTOTUM_CONFIG=str(cfg), PYTHONUNBUFFERED="1")
        env.pop("FACTOTUM_RUN_DIR", None)
        self.logf = open(log, "a")
        self.p = subprocess.Popen([a.python, "-m", "factotum", "serve", "--port", str(a.port), "--no-scheduler"], cwd=str(a.app_root),
                                  stdin=subprocess.DEVNULL, stdout=self.logf, stderr=subprocess.STDOUT, env=env, start_new_session=True)
        procs.add(self.p.pid, role, "factotum serve")
        self.pid = self.p.pid

    def ready(self, within: float = 90) -> bool:
        end = time.monotonic() + within
        while time.monotonic() < end:
            if self.p.poll() is not None:
                return False
            try:
                with urllib.request.urlopen(self.base + "/api/aloud", timeout=2) as r:
                    if r.status == 200:
                        return True
            except (urllib.error.URLError, OSError):
                pass
            time.sleep(0.25)
        return False

    def get(self, path: str) -> dict:
        with urllib.request.urlopen(self.base + path, timeout=15) as r:
            return json.loads(r.read())

    def put(self, path: str, body: dict) -> dict:
        rq = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), method="PUT",
                                    headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(rq, timeout=15) as r:
            return json.loads(r.read())

    def kill(self, sig) -> None:
        try:
            os.kill(self.pid, sig)
        except ProcessLookupError:
            pass

    def wait(self, within: float) -> bool:
        try:
            self.p.wait(timeout=within)
            return True
        except subprocess.TimeoutExpired:
            return False

    def close_log(self) -> None:
        self.logf.close()


class Driver:
    """tools/aloud_restart.mjs, one command at a time."""

    def __init__(self, a, base: str, wav: Path, shots: Path, log: Path, procs: Procs):
        node = a.node or shutil.which("node")
        if not node:
            raise RuntimeError("no node program (give --node)")
        cmd = [node, str(ROOT / "tools" / "aloud_restart.mjs"), "--base", base, "--wav", str(wav), "--shots", str(shots)]
        if a.playwright:
            cmd += ["--playwright", a.playwright]
        if a.chromium:
            cmd += ["--chromium", a.chromium]
        self.errf = open(log, "a")
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.errf, text=True, start_new_session=True)
        procs.add(self.p.pid, "driver", "node aloud_restart.mjs")
        self.pid = self.p.pid
        self.q: queue.Queue = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        for line in self.p.stdout:
            self.q.put(line)
        self.q.put(None)

    def cmd(self, c: dict, within: float = 180) -> dict:
        self.p.stdin.write(json.dumps(c) + "\n")
        self.p.stdin.flush()
        try:
            line = self.q.get(timeout=within)
        except queue.Empty:
            return {"ok": False, "error": "no answer from the browser"}
        if line is None:
            return {"ok": False, "error": "the browser driver ended"}
        return json.loads(line)

    def close(self, procs: Procs) -> None:
        if self.p.poll() is None:
            try:
                self.cmd({"cmd": "close"}, within=20)
            except (OSError, ValueError):
                pass
            try:
                self.p.wait(timeout=15)
            except subprocess.TimeoutExpired:
                pass
        if self.p.poll() is None:
            try:
                os.killpg(self.pid, signal.SIGKILL)       # the driver's group: node and its browser
            except ProcessLookupError:
                pass
            self.p.wait(timeout=5)
        self.errf.close()


# --- rows ----------------------------------------------------------------------------------------------------------

def snapshot(db: Path) -> dict:
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        out = {}
        for t in ROWS:
            try:
                out[t] = [list(r) for r in c.execute(f"SELECT * FROM {t} ORDER BY 1, 2")]
            except sqlite3.OperationalError:
                out[t] = None
        return out
    finally:
        c.close()


def one(db: Path, sql: str, args=()):
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        return c.execute(sql, args).fetchall()
    finally:
        c.close()


RUN_COLS = "id, kind, cost_usd, input_tokens, cache_read_tokens, cache_write_tokens, output_tokens, duration_ms"


# --- one round -----------------------------------------------------------------------------------------------------

class Round:
    def __init__(self, name: str):
        self.name, self.checks, self.notes = name, [], []

    def check(self, what: str, ok: bool, detail: str = "") -> bool:
        self.checks.append((what, bool(ok), detail))
        print(f"  {now()} {'pass' if ok else 'FAIL'}  {what}{(': ' + detail) if detail else ''}", flush=True)
        return ok

    def note(self, s: str) -> None:
        self.notes.append(s)
        print(f"  {now()} {s}", flush=True)


def describe(rows: list[dict]) -> str:
    return ", ".join(f"{r['kind']} {r['pid']}" for r in rows) or "none"


def run_round(a, n: int, how: str, out: Path, procs: Procs, owner_cfg: Path, wav: Path, real: bool = False, early: bool = False) -> Round:
    sig = signal.SIGTERM if how == "SIGTERM" else signal.SIGKILL
    label = "real claude" if real else ("early" if early else "fake claude")
    r = Round(f"round {n}: {how}, {label}")
    print(f"{now()} {r.name}", flush=True)
    d = out / f"round{n}"
    d.mkdir(parents=True, exist_ok=True)
    db = d / "copy.db"
    copy_db(a.copy_of, db)
    cfg = owner_cfg if real else fake_config(owner_cfg, d, a.python)
    runs_before = one(db, "SELECT COALESCE(MAX(id), 0) FROM runs")[0][0]
    srv = Server(a, db, cfg, d / "server-1.log", procs, "server")
    drv = None
    srv2 = None
    try:
        if not r.check("the server started", srv.ready()):
            return r
        srv.put("/api/settings", {"values": {"review.aloud.enabled": True, "review.aloud.listen": True, "review.aloud.sentences": True}})
        info = srv.get("/api/aloud")
        r.check("Review aloud ready, listening and sentences on", info.get("ready") and info.get("listen") and info.get("sentences")
                and not info.get("sentences_why"), f"why={info.get('why')!r} listen_why={info.get('listen_why')!r} sentences_why={info.get('sentences_why')!r}")
        (d / "shots").mkdir(exist_ok=True)
        drv = Driver(a, srv.base, wav, d / "shots", d / "driver.log", procs)
        o = drv.cmd({"cmd": "open"})
        if not r.check("the Review tab drew the Review aloud button", o.get("ok"), (o.get("bar") or {}).get("text", "") or o.get("error", "")):
            return r
        if early:
            drv.cmd({"cmd": "start", "nowait": True})                    # pressed; nothing waited for
            time.sleep(1.0)
            kids = procs.tree(srv.pid, "child of server 1")
            r.note(f"one second after Start: {describe(kids)}")
            end = time.monotonic() + 4
            while not {"voice", "ear"} & {k["kind"] for k in kids} and time.monotonic() < end:
                time.sleep(0.1)                                          # killed as soon as one is there, still loading
                kids = procs.tree(srv.pid, "child of server 1")
            r.check("a voice or an ear worker was recorded before the kill", bool({"voice", "ear"} & {k["kind"] for k in kids}),
                    describe(kids) or "nothing under the server")
        else:
            o = drv.cmd({"cmd": "start"})
            r.check("Start read the item and listens", o.get("ok"), f"{o.get('ms')} ms; bar: {(o.get('bar') or {}).get('text', '')[:80]}")
            if real:
                end, kids = time.monotonic() + 60, []
                while time.monotonic() < end:
                    kids = procs.tree(srv.pid, "child of server 1")
                    if {"claude", "mcp"} <= {k["kind"] for k in kids}:
                        break
                    time.sleep(0.5)
                r.check("the warm start: a claude process and its MCP child", {"claude", "mcp"} <= {k["kind"] for k in kids}, describe(kids))
            else:
                o = drv.cmd({"cmd": "type", "text": SENTENCE})
                r.check("a typed sentence: the bar says Answering", o.get("ok"), f"{o.get('ms')} ms; bar: {(o.get('bar') or {}).get('text', '')[:80]}")
                drv.cmd({"cmd": "shot", "name": "answering"})
            kids = procs.tree(srv.pid, "child of server 1")
            for _ in range(10):
                if {"claude", "mcp", "voice", "ear"} <= {k["kind"] for k in kids}:
                    break
                time.sleep(0.3)
                kids = procs.tree(srv.pid, "child of server 1")
            r.check("recorded: claude, its MCP child, the voice and the ear", {"claude", "mcp", "voice", "ear"} <= {k["kind"] for k in kids})
        (d / "ps-before-kill.txt").write_text("\n".join(f"{k['pid']} {k['pgid']} {k['ppid']} {k['args'][:200]}" for k in kids) + "\n")
        r.note("descendants: " + describe(kids))
        before = snapshot(db)
        live = one(db, "SELECT id FROM aloud_sessions WHERE ended_at IS NULL")
        sid = live[0][0] if live else None
        r.note(f"live session {sid}; killing server {srv.pid} with {how}")
        t0 = time.monotonic()
        srv.kill(sig)
        ended = srv.wait(STOP_WAIT_S)
        r.check(f"the server ended within {STOP_WAIT_S} s", ended, f"{time.monotonic() - t0:.1f} s")
        if not ended:
            srv.kill(signal.SIGKILL)
            srv.wait(5)
        t_end = time.monotonic()
        srv.close_log()
        pids = [k["pid"] for k in kids]
        gone_at = {}
        while time.monotonic() - t_end < AFTER_S:
            for p in pids:
                if p not in gone_at and not procs.alive(p):
                    gone_at[p] = time.monotonic() - t_end
            time.sleep(0.1)
        left = procs.living(pids)
        r.note("gone after the server ended: " + ", ".join(f"{next(k['kind'] for k in kids if k['pid'] == p)} {p} at {s:.1f} s"
                                                        for p, s in sorted(gone_at.items(), key=lambda x: x[1])))
        r.check(f"nothing of server 1 alive {AFTER_S} s after it ended", not left,
                ", ".join(f"{next(k['kind'] for k in kids if k['pid'] == p)} {p}" for p in left))
        if real:
            for k in ("claude", "mcp"):
                mine = [x["pid"] for x in kids if x["kind"] == k]
                r.check(f"the real {k} process was gone within {AFTER_S} s", bool(mine) and not procs.living(mine),
                        ", ".join(f"{p}: " + ("ALIVE, ended by PID" if p in left else f"gone after {gone_at.get(p, 0):.1f} s") for p in mine)
                        or "none was recorded")
        for p in left:
            procs.end(p)
        if wait_gone(procs, left, 5):
            r.check("survivors ended by PID", False, str(procs.living(left)))
        srv2 = Server(a, db, cfg, d / "server-2.log", procs, "server")
        if not r.check("the server started again", srv2.ready()):
            return r
        o = drv.cmd({"cmd": "lost", "ms": LOST_MS})
        r.check(f"within {LOST_MS // 1000} s the bar says “{LOST}”", o.get("ok") and o.get("lost") == LOST and o.get("start_again"),
                f"{o.get('ms')} ms; bar: {(o.get('bar') or {}).get('text', '')[:90]}")
        drv.cmd({"cmd": "shot", "name": "stopped"})
        after = snapshot(db)
        r.check("the tray and the pass rows are as recorded", after == before,
                "" if after == before else "differ in " + ", ".join(t for t in ROWS if after.get(t) != before.get(t)))
        why = one(db, "SELECT end_why FROM aloud_sessions WHERE id = ?", (sid,)) if sid else []
        r.check("the session row's end_why is restart", bool(why) and why[0][0] == "restart", str(why[0][0]) if why else "no session")
        o = drv.cmd({"cmd": "again"})
        r.check("Start again reads an item", o.get("ok") and 200 in (o.get("speak") or []), f"{o.get('ms')} ms; speak {o.get('speak')}")
        drv.cmd({"cmd": "shot", "name": "started-again"})
        drv.cmd({"cmd": "stop"})
        drv.close(procs)
        drv = None
        kids2 = procs.tree(srv2.pid, "child of server 2")
        r.note("server 2's descendants: " + describe(kids2))
        srv2.kill(signal.SIGTERM)
        ended = srv2.wait(STOP_WAIT_S)
        r.check(f"server 2 ended on SIGTERM within {STOP_WAIT_S} s", ended)
        if not ended:
            srv2.kill(signal.SIGKILL)
            srv2.wait(5)
        left2 = wait_gone(procs, [k["pid"] for k in kids2], AFTER_S)
        r.check(f"nothing of server 2 alive {AFTER_S} s after it ended", not left2, str(left2))
        for p in left2:
            procs.end(p)
        rows = one(db, f"SELECT {RUN_COLS} FROM runs WHERE id > ? ORDER BY id", (runs_before,))
        r.note(f"runs rows written in this round ({RUN_COLS}): {rows if rows else 'none'}")
        if real:
            spent = sum(x[2] or 0 for x in rows)
            r.check("the paid check stayed under its ceiling ($0.05; not measured to be free: at most a fraction of a cent)", spent <= 0.05, f"${spent:.4f}")
        return r
    finally:
        if drv is not None:
            drv.close(procs)
        for i, s in enumerate((srv, srv2), 1):
            if s is not None and s.p.poll() is None:
                procs.tree(s.pid, f"child of server {i}")                # recorded first, so the end's check sees what it leaves
                s.kill(signal.SIGKILL)
                s.wait(5)
            if s is not None and not s.logf.closed:
                s.close_log()


# --- the end ------------------------------------------------------------------------------------------------------

def port_free(port: int) -> bool:
    s = socket.socket()
    s.settimeout(1)
    try:
        s.connect(("127.0.0.1", port))
        return False
    except OSError:
        return True
    finally:
        s.close()


def gpu_pids() -> tuple[set[int], str]:
    try:
        out = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv"], capture_output=True, text=True,
                             timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired) as e:
        return set(), f"nvidia-smi not run: {e}"
    pids = set()
    for line in out.splitlines()[1:]:
        head = line.split(",")[0].strip()
        if head.isdigit():
            pids.add(int(head))
    return pids, f"{len(out.splitlines()) - 1} compute app(s) listed"


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="aloud_restart.py", description=__doc__.split("\n\n")[0])
    p.add_argument("--copy-of", required=True, help="the database to copy (opened read-only)")
    p.add_argument("--port", type=int, default=8751)
    p.add_argument("--real-claude", action="store_true")
    p.add_argument("--early", action="store_true")
    p.add_argument("--out", default="")
    p.add_argument("--config", default=os.environ.get("FACTOTUM_CONFIG") or str(ROOT / "config" / "factotum.yaml"))
    p.add_argument("--app-root", default=str(ROOT))
    p.add_argument("--python", default=sys.executable)
    p.add_argument("--mic-wav", default="")
    p.add_argument("--playwright", default=os.environ.get("PLAYWRIGHT_CORE", ""))
    p.add_argument("--chromium", default=os.environ.get("CHROMIUM", ""))
    p.add_argument("--node", default="")
    a = p.parse_args(argv)
    owner_cfg = Path(a.config)
    if not owner_cfg.is_file():
        print(f"aloud_restart: no config at {owner_cfg} (give --config)", file=sys.stderr)
        return 2
    if not port_free(a.port):
        print(f"aloud_restart: port {a.port} is in use", file=sys.stderr)
        return 2
    out = Path(a.out) if a.out else Path(tempfile.mkdtemp(prefix="aloud-restart-"))
    out.mkdir(parents=True, exist_ok=True)
    wav = Path(a.mic_wav) if a.mic_wav else silent_wav(out / "silence.wav")
    procs = Procs()

    def on_term(*_):
        raise SystemExit(143)
    signal.signal(signal.SIGTERM, on_term)
    rounds: list[Round] = []
    code = 0
    try:
        if a.real_claude:
            rounds.append(run_round(a, 1, "SIGKILL", out, procs, owner_cfg, wav, real=True))
        else:
            rounds.append(run_round(a, 1, "SIGTERM", out, procs, owner_cfg, wav))
            rounds.append(run_round(a, 2, "SIGKILL", out, procs, owner_cfg, wav))
            if a.early:
                rounds.append(run_round(a, 3, "SIGKILL", out, procs, owner_cfg, wav, early=True))
    except Exception as e:  # noqa: BLE001 - the table and the clean-up still come
        print(f"aloud_restart: a round could not be made: {type(e).__name__}: {e}", file=sys.stderr)
        code = 2
    finally:
        left = procs.living(list(procs.rec))
        for pid in left:
            procs.end(pid)
        wait_gone(procs, left, 5)
        end = Round("the end")
        alive = procs.living(list(procs.rec))
        end.check("nothing the tool recorded is alive", not alive,
                  (f"{len(procs.rec)} recorded" + (f"; ended at the end: {left}" if left else "")) if not alive else str(alive))
        end.check(f"port {a.port} is free", port_free(a.port))
        gpu, said = gpu_pids()
        end.check("the GPU holds none of its processes", not (gpu & set(procs.rec)), said)
        rounds.append(end)
        (out / "recorded.json").write_text(json.dumps({str(k): v for k, v in procs.rec.items()}, indent=1))
    print()
    print("| round | check | result | detail |\n|---|---|---|---|")
    for rd in rounds:
        for what, ok, detail in rd.checks:
            print(f"| {rd.name} | {what} | {'pass' if ok else 'FAIL'} | {str(detail).replace('|', '/')[:140]} |")
    failed = any(not ok for rd in rounds for _, ok, _ in rd.checks)
    print(f"\noutput under {out}")
    return code or (1 if failed else 0)


if __name__ == "__main__":
    sys.exit(main())
