"""The old build against the new on two copies of one database (the assistant, stage 1, Task 6): run by hand, never by a test.

    python tools/walk_parity.py --copy-of DB [--old REV (default 00c6c5a)] [--new REV (default HEAD)] [--out DIR]
                                [--config PATH] [--port-old 8752] [--port-new 8753] [--python PATH] [--new-tree DIR]

FREE: no Claude run can happen, and what makes it so is two things: every server runs with --no-scheduler (no sweep, no
planner, no ripple, no filing, no Plaud trigger), and the tool sends only the Review reads and writes on its allowlist, none of
which runs a model (never an Apply, an add, a chat turn, a command or anything that makes a task). Each server's whole
environment is built here (PATH=/usr/bin:/bin, HOME, FACTOTUM_DB, FACTOTUM_CONFIG and nothing of the caller's); that PATH only
keeps a bare `claude` from being found, and a configuration that names `claude.binary` by an absolute path is not stopped by
it, which is why it is not what keeps the run free. Requests go through an opener with no proxy and no redirect following.

What it does, in order:
  1. `git archive` trees of --old and --new under DIR/old-tree and DIR/new-tree (the servers run frozen code, never a working
     copy). HEAD means the commit: uncommitted changes are not served.
  2. Reads DB ONCE, read-only (file:DB?mode=ro, through SQLite's backup API) into DIR/source/copy.db, and makes DIR/old/copy.db
     and DIR/new/copy.db from that file the same way, each in a folder of its own. DB must be a Factotum database at
     user_version 2 (before migration 3); it is never opened again, so it may be the live database. The read is SQLite's own:
     on a WAL database that a running service holds open only its -shm reader bookkeeping changes, and on one that nothing
     holds open the read leaves an empty -wal and a -shm beside it (as any read-only open of a WAL database does).
  3. Reads the old copy before its server starts: user_version, the rows of review_passes and review_pass_items (every column,
     with its storage type and bytes), the live pass (id, rev, state, cursor_key, looked, lap, sha256 of drivers_json), the
     sequence, and the tasks whose snoozed_until carries a time (carried item 1: counted on the owner's day once a server says
     which day that is).
  4. Serves each tree on its own copy: `python -m factotum serve --host 127.0.0.1 --port P --no-scheduler`, started from inside
     the tree (its PID recorded, output to DIR/old/server.log and DIR/new/server.log), ready when GET /api/review/count answers
     (30 s at most; the new server's first start runs migration 3).
  5. Reads the new copy after its server started, through a second read-only connection while the server runs (WAL: a reader
     sees the last committed state, migration 3 committed before the server answered, and a reader neither blocks the writer
     nor sees half a transaction): user_version 3, walks / walk_items against the old rows column by column (pass_id read as
     walk_id; the new columns at their defaults), the live walk, sqlite_sequence for walks, the old tables and index gone,
     exactly one *before-v3.db in DIR/new/backups (none when DB held no pass) that opens at version 2 with the old rows,
     integrity_check and foreign_key_check.
  6. Asks both servers the same requests in the same order (old first, then new, each body built from the old server's last
     answer): the reads GET /api/review/pass, /api/review/pass/now, /api/review, /api/review/count, /api/tray; then
     POST /api/review/pass; `next` from the front, then GET /api/review/pass/now again (the follow's read after a move: its
     rev and cursor); `back`; a `keep` on the front through /api/review/decide; `undecide`;
     `one_by_one` on the first group, if any; `first`; `end`; then the five reads again. A step with no item to act on is
     skipped on both and said. Each answer is normalised (every date-time stamp with seconds and a zone becomes "<t>", as the
     suite's tests/review_parity.norm does; the code is copied here) and compared; then, with both servers stopped, the copies'
     pass rows, tray, tasks' review columns and batches are compared the same way.
  7. Writes DIR/walk_parity.md and DIR/walk_parity.json. Their first line warns that the folder holds the owner's data and must
     never be committed or published. Ids and counts only: every difference is named by step (or table, row and column) and
     JSON path with the first 12 hex of the sha256 of each value, never the value, a name or any task text. Where the path runs
     through a list of objects that carry a `key` (or an `id`), the item's key at that index on each side is named beside it,
     and each differing step gets one line of keys: those only in the old answer, only in the new, and in both with content
     that differs (keys and ids only, a group or card key hashed as everywhere else).

Exit 0 when everything compared is equal (the report's first lines say what was and was not exercised, and the last stdout
line says how many steps ran and how many acted on an item), 1 on any difference or a count that does not match, 2 when it
could not run (a refusal, a server that did not start, a run that straddled midnight in the owner's zone: re-run; any error
before the comparison began or while writing the report). It refuses port 8750 (the live service), two equal ports, a port
already in use, an --out inside any git working tree or one that already holds files (and, with no --out, a temporary folder
that would be inside a working tree), a DB that does not exist or is not a version-2 Factotum database; each refusal before
anything is copied or started. Both servers are stopped by PID (SIGTERM, then SIGKILL after 5 s)
on every exit: normally, on an error, at exit, on Ctrl-C, SIGTERM and SIGHUP, and by the kernel if this process dies (each
server's parent-death signal).

--new-tree DIR (for proving the tool can fail, never for a verdict on a commit): serve a prepared tree (e.g. `git archive HEAD`
with one file edited) as the new build instead of archiving --new; the report then names the tree, not a commit. It must not
be inside a git working tree."""
from __future__ import annotations

import argparse
import atexit
import ctypes
import hashlib
import io
import json
import os
import re
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIVE_PORT = 8750
OLD_DEFAULT = "00c6c5a"
SERVER_PATH = "/usr/bin:/bin"                      # a server's whole PATH: no `claude` can be found there
READY_S = 30
STOP_S = 5
WARNING = ("WARNING: this folder holds data read from the owner's database (ids, counts, hashes, server logs, database copies). "
           "Never commit it, never publish it, never paste it anywhere public.")

# What the tool may ask a server, and nothing else (refused in code before any request is sent).
ALLOW = (("GET", re.compile(r"/api/review")), ("GET", re.compile(r"/api/review/count")), ("GET", re.compile(r"/api/review/pass")),
         ("GET", re.compile(r"/api/review/pass/now")), ("GET", re.compile(r"/api/tray")), ("POST", re.compile(r"/api/review/pass")),
         ("POST", re.compile(r"/api/review/pass/\d+/move")), ("POST", re.compile(r"/api/review/decide")),
         ("POST", re.compile(r"/api/review/pass/\d+/group")))
MOVES_SENT = ("next", "back", "first", "end")
OPTIONS_SENT = ("keep", "undecide")
GROUP_OPS_SENT = ("one_by_one",)

# Copied from tests/review_parity.py (never imported: this tool imports nothing from tests/ or factotum/).
ISO_DT = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})")   # a stamp: seconds and a zone, as db.now_iso writes


def norm(x) -> object:
    """Every stamp of when something happened in a string (a whole value or a part of one: an ISO-8601 date-time with seconds
    and a zone, as `db.now_iso` writes) becomes "<t>"; dicts and lists recursively; nothing else changes (a date, a
    `YYYY-MM-DDTHH:MM` reminder or a Later with a time stays as written)."""
    if isinstance(x, str):
        return ISO_DT.sub("<t>", x)
    if isinstance(x, dict):
        return {k: norm(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [norm(v) for v in x]
    return x


WALK_DEFAULTS = {"kind": ("text", "review"), "session_id": ("null", None), "parent_id": ("null", None), "view_json": ("null", None),
                 "stepping": ("integer", 0), "cursor_rev": ("integer", 0)}
ITEM_DEFAULTS = {"read_at": ("null", None)}
MISSING = "<missing>"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is answered as it came (its status is the answer), never followed past `allowed`."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


# Every request goes through this opener: no proxy (a caller's http_proxy is never used, even for 127.0.0.1), no redirect.
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


class CouldNotRun(Exception):
    """Exit 2."""


def say(msg: str) -> None:
    print(f"{datetime.now().strftime('%H:%M:%S')} {msg}", flush=True)


def refuse(msg: str) -> int:
    print(f"walk_parity: {msg}", file=sys.stderr)
    return 2


def h12(v) -> str:
    """The first 12 hex of the sha256 of a value (MISSING stays as it is): what the report shows instead of the value."""
    if v is MISSING or v == MISSING:
        return MISSING
    raw = v if isinstance(v, bytes) else json.dumps(v, sort_keys=True, ensure_ascii=False, default=str).encode()
    return hashlib.sha256(raw).hexdigest()[:12]


SAFE_KEY = re.compile(r"[ts]:\d+|\d+(?::[a-z]+(?:-a\d+)?)?")


def safe_key(k) -> str:
    """An item or tray key as the report may show it: t:<id>, s:<id> and <id>[:suffix] as they are; anything else (a group key
    may carry a course or a thread) as its kind and a hash."""
    if k is None:
        return "none"
    k = str(k)
    if SAFE_KEY.fullmatch(k):
        return k
    return (k.split(":", 1)[0] + ":#" + h12(k)) if ":" in k else "#" + h12(k)


SAFE_SEG = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,40}")


def seg(k) -> str:
    k = str(k)
    return k if SAFE_SEG.fullmatch(k) or SAFE_KEY.fullmatch(k) else "#" + h12(k)


def jdiff(a, b, path: str = "$", out: list | None = None, ann: dict | None = None) -> list:
    """[(path, old, new)] for every leaf that differs (a key on one side only is MISSING on the other; a list of another length
    is one entry at `path#len`, then the common part). `ann`, when given, gets {path of a list element: (its key or id on the old
    side, on the new side)} for every element of a list of objects that carry one (`ident`), so a difference can be named by
    the item it sits in, not only by its index."""
    out = [] if out is None else out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b), key=str):
            jdiff(a.get(k, MISSING), b.get(k, MISSING), f"{path}.{seg(k)}", out, ann)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append((f"{path}#len", len(a), len(b)))
        for i, (x, y) in enumerate(zip(a, b)):
            if ann is not None:
                kx, ky = ident(x), ident(y)
                if kx is not None or ky is not None:
                    ann[f"{path}[{i}]"] = (kx, ky)
            jdiff(x, y, f"{path}[{i}]", out, ann)
    elif type(a) is not type(b) or a != b:
        out.append((path, a, b))
    return out


def ident(x) -> str | None:
    """The item `key` (a string of the walk's shape, `<kind>:<rest>`: t:5, s:12, g:…) or else the integer `id` an object in a
    list carries, as the report may show it (`safe_key`: an item key as it is, a group or card key hashed; an id as it is);
    None for anything else. An option's `key` (its keyboard letter) and its string `id` ("keep", "rec") name no item and are
    not used. Never a name or any text."""
    if not isinstance(x, dict):
        return None
    k = x.get("key")
    if isinstance(k, str) and re.fullmatch(r"[a-z]+:\S.*", k, re.S):
        return safe_key(k)
    i = x.get("id")
    if isinstance(i, int) and not isinstance(i, bool):
        return str(i)
    return None


def keys_at(path: str, ann: dict) -> list[list[str]]:
    """[[the list element's path, its key on the old side, on the new side]] for every keyed list element `path` runs through,
    outermost first ("-" where a side has none)."""
    out = []
    for i, ch in enumerate(path):
        if ch == "]" and path[:i + 1] in ann:
            ko, kn = ann[path[:i + 1]]
            out.append([path[:i + 1], ko or "-", kn or "-"])
    return out


def keyed_diff(a, b, acc: dict | None = None) -> dict:
    """Over two answers (normalised), every list of objects that carry a key or an id, matched by that key rather than by index:
    {"only_old": keys only in the old answer's list, "only_new": only in the new's, "differ": in both with content that
    differs}, each in first-seen order, keys and ids only. Lists whose elements carry none are walked index by index."""
    acc = {"only_old": [], "only_new": [], "differ": []} if acc is None else acc

    def add(where, k):
        if k not in acc[where]:
            acc[where].append(k)

    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) & set(b), key=str):
            keyed_diff(a[k], b[k], acc)
    elif isinstance(a, list) and isinstance(b, list) and a != b:
        ia, ib = [ident(x) for x in a], [ident(y) for y in b]
        if any(k is not None for k in ia + ib):
            by_a = {k: x for k, x in zip(ia, a) if k is not None}
            by_b = {k: y for k, y in zip(ib, b) if k is not None}
            for k in by_a:
                if k not in by_b:
                    add("only_old", k)
            for k in by_b:
                if k not in by_a:
                    add("only_new", k)
            for k in by_a:
                if k in by_b and by_a[k] != by_b[k]:
                    add("differ", k)
                    keyed_diff(by_a[k], by_b[k], acc)
        else:
            for x, y in zip(a, b):
                keyed_diff(x, y, acc)
    return acc


def keyed_line(kd: dict) -> str:
    """One line of keys for a step: 'only old: t:5; only new: -; content differs: t:3, t:4'."""
    def j(xs):
        return ", ".join(xs[:30]) + (f" (+{len(xs) - 30} more)" if len(xs) > 30 else "") if xs else "-"
    return f"only old: {j(kd['only_old'])}; only new: {j(kd['only_new'])}; content differs: {j(kd['differ'])}"


# --- refusals -------------------------------------------------------------------------------------------------------------

def git_roots() -> list[Path]:
    """This checkout, the repository's main checkout and every worktree git knows of (as well as the path check in `in_tree`)."""
    roots = [ROOT]
    try:
        common = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                capture_output=True, text=True, timeout=10).stdout.strip()
        if common:
            roots.append(Path(common).resolve().parent)
        wt = subprocess.run(["git", "-C", str(ROOT), "worktree", "list", "--porcelain"], capture_output=True, text=True, timeout=10).stdout
        roots += [Path(line[9:]).resolve() for line in wt.splitlines() if line.startswith("worktree ")]
    except (OSError, subprocess.TimeoutExpired):
        pass
    return roots


def in_tree(path: Path) -> Path | None:
    """The working tree `path` is in, by its path: any of `git_roots`, or any folder at or above it that holds a `.git` entry."""
    p = path.resolve()
    for r in git_roots():
        if p == r or r in p.parents:
            return r
    for d in (p, *p.parents):
        if (d / ".git").exists():
            return d
    return None


def port_in_use(port: int) -> bool:
    s = socket.socket()
    s.settimeout(0.5)
    try:
        s.connect(("127.0.0.1", port))
        return True
    except OSError:
        pass
    finally:
        s.close()
    b = socket.socket()
    b.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)   # a socket in TIME_WAIT is not a listener (uvicorn binds the same way)
    try:
        b.bind(("127.0.0.1", port))
        return False
    except OSError:
        return True
    finally:
        b.close()


def resolve_rev(rev: str) -> str:
    r = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}"], capture_output=True, text=True, timeout=10)
    if r.returncode != 0 or not r.stdout.strip():
        raise CouldNotRun(f"{rev!r} is not a commit of this repository")
    return r.stdout.strip()


def probe(src: Path) -> sqlite3.Connection:
    """The one read-only connection to DB, checked: an SQLite database, Factotum's (a tasks table), at user_version 2."""
    c = sqlite3.connect(ro_uri(src), uri=True)
    try:
        names = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        ver = c.execute("PRAGMA user_version").fetchone()[0]
    except sqlite3.DatabaseError as e:
        c.close()
        raise CouldNotRun(f"--copy-of is not an SQLite database ({e})") from None
    if "tasks" not in names:
        c.close()
        raise CouldNotRun("--copy-of is not a Factotum database (no tasks table)")
    if ver != 2:
        c.close()
        raise CouldNotRun(f"--copy-of is at user_version {ver}: this tool compares a version-2 database (one migration 3 has not run on)")
    return c


# --- copies and reads -----------------------------------------------------------------------------------------------------

def backup(src: sqlite3.Connection, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    d = sqlite3.connect(str(dst))
    try:
        src.backup(d)
    finally:
        d.close()


def ro_uri(path: Path) -> str:
    """file:<path>?mode=ro with the path escaped (a ? or # in a folder name would otherwise end it)."""
    return Path(path).resolve().as_uri() + "?mode=ro"


def ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(ro_uri(path), uri=True)


def has(c, name: str, kind: str = "table") -> bool:
    return c.execute("SELECT 1 FROM sqlite_master WHERE type = ? AND name = ?", (kind, name)).fetchone() is not None


def columns(c, table: str) -> list[str]:
    return [r[1] for r in c.execute(f'PRAGMA table_info("{table}")')]


def exact(c, table: str, cols: list[str], keys: list[str]) -> dict:
    """{row key: {column: (storage type, hex of the bytes, value)}}: a float exactly, a NULL against '' or 0, text byte for byte."""
    sel = ", ".join(f'typeof("{x}"), hex("{x}"), "{x}"' for x in cols)
    ksel = ", ".join(f'"{k}"' for k in keys)
    out = {}
    for r in c.execute(f'SELECT {ksel}, {sel} FROM "{table}" ORDER BY {ksel}'):
        key = tuple(r[:len(keys)])
        vals = r[len(keys):]
        out[key] = {col: (vals[3 * i], vals[3 * i + 1], vals[3 * i + 2]) for i, col in enumerate(cols)}
    return out


def seq(c, name: str):
    if not has(c, "sqlite_sequence"):
        return None
    r = c.execute("SELECT seq FROM sqlite_sequence WHERE name = ?", (name,)).fetchone()
    return r[0] if r else None


def old_side(path: Path) -> dict:
    """What a version-2 copy holds of Review's passes, read with no server holding it."""
    c = ro(path)
    try:
        out = {"user_version": c.execute("PRAGMA user_version").fetchone()[0], "has_passes": has(c, "review_passes")}
        if out["has_passes"]:
            pc = columns(c, "review_passes")
            ic = columns(c, "review_pass_items") if has(c, "review_pass_items") else []
            out["pass_cols"], out["item_cols"] = pc, ic
            out["passes"] = exact(c, "review_passes", pc, ["id"])
            out["items"] = exact(c, "review_pass_items", [x for x in ic if x != "pass_id"], ["pass_id", "key"]) if ic else {}
            out["seq"] = seq(c, "review_passes")
            live = c.execute("SELECT id, rev, state, cursor_key, looked, lap, drivers_json FROM review_passes WHERE ended_at IS NULL").fetchone()
            out["live"] = live_record(live)
        else:
            out.update(pass_cols=[], item_cols=[], passes={}, items={}, seq=None, live=None)
        out["timed_later"] = [(r[0], r[1]) for r in c.execute(
            "SELECT id, snoozed_until FROM tasks WHERE status = 'open' AND snoozed_until LIKE '____-__-__T%'")]
        out["integrity"] = c.execute("PRAGMA integrity_check").fetchone()[0]
        out["fk"] = fk_counts(c)
        return out
    finally:
        c.close()


def fk_counts(c) -> dict:
    counts: dict = {}
    for r in c.execute("PRAGMA foreign_key_check"):
        counts[r[0]] = counts.get(r[0], 0) + 1
    return counts


def live_record(row) -> dict | None:
    if row is None:
        return None
    return {"id": row[0], "rev": row[1], "state": row[2], "cursor_key": safe_key(row[3]) if row[3] is not None else None, "looked": row[4],
            "lap": row[5], "drivers_json_sha256": hashlib.sha256((row[6] or "").encode()).hexdigest() if row[6] is not None else None}


# --- the servers ----------------------------------------------------------------------------------------------------------

SERVERS: list["Server"] = []


def _pdeathsig() -> None:
    """In the child before exec: SIGTERM when this tool dies, however it dies."""
    try:
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGTERM)    # PR_SET_PDEATHSIG
    except (OSError, AttributeError):
        pass


def serve_command(python: str, port: int) -> list[str]:
    """The one command line a server is started with. --no-scheduler always: with a scheduler a server reading a real
    configuration would sweep mail and send the morning brief."""
    if port == LIVE_PORT:
        raise CouldNotRun("never port 8750 (the live service)")
    cmd = [python, "-m", "factotum", "serve", "--host", "127.0.0.1", "--port", str(port), "--no-scheduler"]
    if "--no-scheduler" not in cmd or cmd.count("--port") != 1:
        raise CouldNotRun("the server command lost --no-scheduler")
    return cmd


def server_env(home: Path, db: Path, cfg: Path) -> dict:
    """A server's whole environment, built here: nothing of the caller's (no .env is read: an archived tree holds none)."""
    return {"PATH": SERVER_PATH, "HOME": str(home), "FACTOTUM_DB": str(db), "FACTOTUM_CONFIG": str(cfg),
            "PYTHONUNBUFFERED": "1", "PYTHONDONTWRITEBYTECODE": "1"}


class Server:
    def __init__(self, name: str, tree: Path, db: Path, cfg: Path, port: int, python: str, out: Path):
        self.name, self.tree, self.db, self.port = name, tree, db, port
        self.cmd = serve_command(python, port)
        self.env = server_env(out / "home", db, cfg)
        self.log = db.parent / "server.log"
        self.p: subprocess.Popen | None = None
        self.started_s: float | None = None
        self.stopped_how = ""
        self.port_free_after: bool | None = None

    def imports_from_tree(self, python: str) -> str:
        r = subprocess.run([python, "-c", "import factotum; print(factotum.__file__)"], cwd=str(self.tree), env=self.env,
                           capture_output=True, text=True, timeout=60)
        f = r.stdout.strip()
        if r.returncode != 0 or not f or self.tree.resolve() not in Path(f).resolve().parents:
            raise CouldNotRun(f"the {self.name} server would not import factotum from its tree (got {f or r.stderr.strip()[-200:]!r})")
        return f

    def start(self) -> None:
        if port_in_use(self.port):
            raise CouldNotRun(f"port {self.port} is in use")
        logf = open(self.log, "ab")
        t0 = time.monotonic()
        try:
            self.p = subprocess.Popen(self.cmd, cwd=str(self.tree), env=self.env, stdin=subprocess.DEVNULL, stdout=logf, stderr=subprocess.STDOUT,
                                      start_new_session=True, preexec_fn=_pdeathsig)
        finally:
            logf.close()
        SERVERS.append(self)
        say(f"{self.name} server started, PID {self.p.pid}, port {self.port}")
        end = t0 + READY_S
        while time.monotonic() < end:
            if self.p.poll() is not None:
                raise CouldNotRun(f"the {self.name} server ended with code {self.p.returncode} before it answered (see {self.log})")
            try:
                with OPENER.open(f"http://127.0.0.1:{self.port}/api/review/count", timeout=2) as r:
                    if r.status == 200:
                        self.started_s = round(time.monotonic() - t0, 2)
                        say(f"{self.name} server ready in {self.started_s} s")
                        return
            except (urllib.error.URLError, OSError):
                pass
            time.sleep(0.2)
        raise CouldNotRun(f"the {self.name} server did not answer within {READY_S} s (see {self.log})")

    def stop(self) -> None:
        if self.p is None:
            return
        if self.p.poll() is None:
            self.p.terminate()
            try:
                self.p.wait(STOP_S)
                self.stopped_how = "SIGTERM"
            except subprocess.TimeoutExpired:
                self.p.kill()
                self.p.wait(STOP_S)
                self.stopped_how = "SIGKILL after SIGTERM"
        elif not self.stopped_how:
            self.stopped_how = f"had ended by itself (code {self.p.returncode})"
        end = time.monotonic() + STOP_S
        while port_in_use(self.port) and time.monotonic() < end:
            time.sleep(0.1)
        self.port_free_after = not port_in_use(self.port)


def stop_all() -> None:
    for s in SERVERS:
        try:
            s.stop()
        except Exception as e:  # noqa: BLE001 - every server is still tried
            print(f"walk_parity: stopping the {s.name} server: {e}", file=sys.stderr)


def _on_signal(signum, _frame):
    raise SystemExit(128 + signum)


# --- requests -------------------------------------------------------------------------------------------------------------

def allowed(method: str, path: str, body: dict | None) -> None:
    """Refuse in code anything off the allowlist: the path, and inside the allowed writes the move, the option and the group change."""
    route = path.split("?", 1)[0]
    if not any(m == method and rx.fullmatch(route) for m, rx in ALLOW):
        raise CouldNotRun(f"refused to send {method} {route}: not on the tool's allowlist")
    body = body or {}
    if route.endswith("/move") and body.get("to") not in MOVES_SENT:
        raise CouldNotRun(f"refused to send the move {body.get('to')!r}")
    if route == "/api/review/decide" and (body.get("option") not in OPTIONS_SENT or set(body) - {"key", "option"}):
        raise CouldNotRun(f"refused to send the option {body.get('option')!r}")
    if route.endswith("/group") and body.get("op") not in GROUP_OPS_SENT:
        raise CouldNotRun(f"refused to send the group change {body.get('op')!r}")
    if route == "/api/review/pass" and method == "POST" and body.get("fresh"):
        raise CouldNotRun("refused to send a fresh begin")


def request(port: int, method: str, path: str, body: dict | None = None) -> tuple[int, object]:
    allowed(method, path, body)
    data = json.dumps(body or {}).encode() if method == "POST" else None
    rq = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with OPENER.open(rq, timeout=60) as r:
            status, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    except (urllib.error.URLError, OSError) as e:
        raise CouldNotRun(f"{method} {path} on port {port}: {e}") from None
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, {"<not json>": h12(raw)}


PASS_ID = re.compile(r"/pass/\d+/")
READS = (("GET", "/api/review/pass"), ("GET", "/api/review/pass/now"), ("GET", "/api/review"), ("GET", "/api/review/count"), ("GET", "/api/tray"))


class Script:
    """The same requests to both servers, old first; each answer normalised and compared."""

    def __init__(self, old: Server, new: Server):
        self.old, self.new = old, new
        self.steps: list[dict] = []
        self.days: set[str] = set()
        self.last_old: dict = {}

    def _days(self, ans) -> None:
        if not isinstance(ans, dict):
            return
        for v in (ans, ans.get("pass") if isinstance(ans.get("pass"), dict) else None):
            if isinstance(v, dict) and isinstance(v.get("today"), str):
                self.days.add(v["today"])

    def send(self, name: str, method: str, path_old: str, body: dict | None = None, *, item: str | None = None, path_new: str | None = None) -> dict:
        so, ao = request(self.old.port, method, path_old, body)
        sn, an = request(self.new.port, method, path_new or path_old, body)
        self._days(ao)
        self._days(an)
        na, nn = norm(ao), norm(an)
        ann: dict = {}
        diffs = jdiff(na, nn, ann=ann)
        shown_path = PASS_ID.sub("/pass/{id}/", path_old)
        step = {"n": len(self.steps) + 1, "step": name, "request": f"{method} {shown_path}",
                "body": shown_body(body), "status_old": so, "status_new": sn, "equal": so == sn and not diffs, "item": safe_key(item) if item else None,
                "differences": len(diffs) + (so != sn), "paths": ([{"path": "$status", "old": so, "new": sn}] if so != sn else [])
                + [dict({"path": p, "old": h12(a), "new": h12(b)}, **({"keys": ks} if (ks := keys_at(p, ann)) else {})) for p, a, b in diffs[:200]]}
        if diffs:
            kd = keyed_diff(na, nn)
            if any(kd.values()):
                step["keyed"] = kd
        self.steps.append(step)
        say(f"step {step['n']:2} {name:<22} {step['request']:<36} {so}/{sn} {'equal' if step['equal'] else 'DIFFERENT (' + str(step['differences']) + ')'}"
            + (f"; keys: {keyed_line(step['keyed'])}" if step.get("keyed") else ""))
        self.last_old = ao if isinstance(ao, dict) else {}
        return ao if isinstance(ao, dict) else {}

    def skip(self, name: str, why: str) -> None:
        self.steps.append({"n": len(self.steps) + 1, "step": name, "request": "-", "body": None, "status_old": None, "status_new": None,
                           "equal": True, "skipped": why, "item": None, "differences": 0, "paths": []})
        say(f"step {len(self.steps):2} {name:<22} skipped on both: {why}")

    def reads(self, when: str) -> None:
        for m, p in READS:
            self.send(f"{when} {p.rsplit('/', 1)[-1] if p != '/api/review' else 'review'}", m, p)


def shown_body(body: dict | None) -> dict | None:
    if body is None:
        return None
    return {k: (safe_key(v) if k in ("key", "from") else v) for k, v in body.items()}


def front(view: dict | None) -> str | None:
    if not isinstance(view, dict) or view.get("state") != "item":
        return None
    return view.get("cursor_key")


def options_of(view: dict | None) -> list[str]:
    cur = (view or {}).get("current") or {}
    return [o.get("id") for o in (cur.get("options") or []) if isinstance(o, dict)]


def run_script(sc: Script) -> None:
    sc.reads("read")
    begun = sc.send("begin", "POST", "/api/review/pass", {}).get("pass")
    sc.reads("after begin")                             # the follow's view of the begun pass
    if not isinstance(begun, dict) or not isinstance(begun.get("id"), int):
        for name in ("next", "after next now", "back", "keep", "undecide", "one_by_one", "first", "end"):
            sc.skip(name, "no pass was begun (the begin answered no pass)")
        return
    pid = begun["id"]
    view = begun
    path = f"/api/review/pass/{pid}/move"
    f = front(view)
    if f:
        view = sc.send("next", "POST", path, {"to": "next", "from": f}, item=f).get("pass") or view
        f2 = (view or {}).get("cursor_key")                  # wherever next left the cursor (None at the end)
        sc.send("after next now", "GET", "/api/review/pass/now")    # the follow's read after a move: a stale rev or cursor shows here
        view = sc.send("back", "POST", path, {"to": "back", "from": f2}, item=f2 or f).get("pass") or view
    else:
        sc.skip("next", f"no item in front (state {view.get('state')!r})")
        sc.skip("after next now", "next was skipped")
        sc.skip("back", "next was skipped")
    f = front(view)
    if f and "keep" in options_of(view):
        sc.send("keep", "POST", "/api/review/decide", {"key": f, "option": "keep"}, item=f)
        sc.send("undecide", "POST", "/api/review/decide", {"key": f, "option": "undecide"}, item=f)
        view = sc.last_old.get("pass") or view
    else:
        why = "no item in front" if not f else f"the item in front ({safe_key(f)}) offers no keep"
        sc.skip("keep", why)
        sc.skip("undecide", "keep was skipped")
    groups = [e.get("key") for e in (view.get("list") or []) if isinstance(e, dict) and e.get("kind") == "group"]
    if groups:
        sc.send("one_by_one", "POST", f"/api/review/pass/{pid}/group", {"key": groups[0], "op": "one_by_one"}, item=groups[0])
    else:
        sc.skip("one_by_one", "the pass holds no group")
    sc.send("first", "POST", path, {"to": "first"})
    sc.send("end", "POST", path, {"to": "end"})
    sc.reads("after end")


# --- the checks -----------------------------------------------------------------------------------------------------------

class Checks:
    def __init__(self):
        self.rows: list[dict] = []
        self.mismatches: list[dict] = []

    def check(self, what: str, ok: bool, detail: str = "") -> bool:
        self.rows.append({"check": what, "ok": bool(ok), "detail": detail})
        say(f"{'pass' if ok else 'FAIL'}  {what}{(': ' + detail) if detail else ''}")
        return bool(ok)

    def mismatch(self, where: str, table: str, row, column: str, old, new) -> None:
        self.mismatches.append({"where": where, "table": table, "row": row, "column": column, "old": h12(old), "new": h12(new)})


def rowname(key: tuple) -> str:
    return ", ".join(str(k) if isinstance(k, int) else safe_key(k) for k in key)


def compare_rows(ck: Checks, where: str, old: dict, new: dict, table: str, cols: list[str]) -> int:
    n = 0
    for key in sorted(set(old) | set(new), key=lambda k: tuple(str(x) for x in k)):
        a, b = old.get(key), new.get(key)
        if a is None or b is None:
            ck.mismatch(where, table, rowname(key), "<row>", "present" if a else MISSING, "present" if b else MISSING)
            n += 1
            continue
        for col in cols:
            x, y = a.get(col, MISSING), b.get(col, MISSING)
            if x == MISSING or y == MISSING or x[0] != y[0] or x[1] != y[1] or x[2] != y[2]:
                ck.mismatch(where, table, rowname(key), col, x, y)
                n += 1
    return n


def migration_checks(ck: Checks, out: Path, old_before: dict, new_before: dict, new_db: Path, old_after_version: int) -> dict:
    ck.check("the old copy is at user_version 2 before its server starts", old_before["user_version"] == 2, str(old_before["user_version"]))
    ck.check("the old copy is still at user_version 2 after the old server started", old_after_version == 2, str(old_after_version))
    same = (new_before["passes"] == old_before["passes"] and new_before["items"] == old_before["items"] and new_before["user_version"] == 2)
    ck.check("the new copy held the same pass rows as the old one before its server started", same)
    c = ro(new_db)
    try:
        ver = c.execute("PRAGMA user_version").fetchone()[0]
        ck.check("the new copy is at user_version 3 after the new server's first start", ver == 3, str(ver))
        gone = [n for n, k in (("review_passes", "table"), ("review_pass_items", "table"), ("idx_review_pass_live", "index")) if has(c, n, k)]
        ck.check("the old tables and index are gone", not gone, ", ".join(gone) or "")
        if not (has(c, "walks") and has(c, "walk_items")):
            ck.check("walks and walk_items exist", False)
            return {"user_version_after": ver}
        wcols, icols = columns(c, "walks"), columns(c, "walk_items")
        pc = old_before["pass_cols"]
        ic = [x for x in old_before["item_cols"] if x != "pass_id"]
        missing = [x for x in pc if x not in wcols] + [x for x in ic if x not in icols]
        ck.check("every old column has its namesake in the new tables", not missing, ", ".join(missing))
        walks = exact(c, "walks", [x for x in pc if x in wcols], ["id"])
        items = exact(c, "walk_items", [x for x in ic if x in icols], ["walk_id", "key"])
        np_, ni = len(walks), len(items)
        op, oi = len(old_before["passes"]), len(old_before["items"])
        ck.check("walks holds as many rows as review_passes held", np_ == op, f"{op} -> {np_}")
        ck.check("walk_items holds as many rows as review_pass_items held", ni == oi, f"{oi} -> {ni}")
        bad = compare_rows(ck, "migration", old_before["passes"], walks, "walks", [x for x in pc if x in wcols])
        bad += compare_rows(ck, "migration", old_before["items"], items, "walk_items", [x for x in ic if x in icols])
        ck.check("every pass and item row carried column by column (storage type, bytes, value)", bad == 0, f"{bad} mismatch(es)" if bad else "")
        dw = exact(c, "walks", [x for x in WALK_DEFAULTS if x in wcols], ["id"])
        di = exact(c, "walk_items", [x for x in ITEM_DEFAULTS if x in icols], ["walk_id", "key"])
        nd = 0
        for key, row in dw.items():
            for col, (t, v) in WALK_DEFAULTS.items():
                got = row.get(col, MISSING)
                if got == MISSING or got[0] != t or got[2] != v:
                    ck.mismatch("defaults", "walks", rowname(key), col, (t, v), got)
                    nd += 1
        for key, row in di.items():
            for col, (t, v) in ITEM_DEFAULTS.items():
                got = row.get(col, MISSING)
                if got == MISSING or got[0] != t or got[2] != v:
                    ck.mismatch("defaults", "walk_items", rowname(key), col, (t, v), got)
                    nd += 1
        ck.check("the new columns at their defaults (kind review, session_id NULL, cursor_rev 0, read_at NULL, ...)", nd == 0, f"{nd} off" if nd else "")
        live_new = live_record(c.execute("SELECT id, rev, state, cursor_key, looked, lap, drivers_json FROM walks "
                                         "WHERE ended_at IS NULL AND kind = 'review' AND session_id IS NULL").fetchone())
        ck.check("the live walk is the live pass (id, rev, state, cursor_key, looked, lap, drivers_json)", live_new == old_before["live"],
                 "none on either side" if live_new is None and old_before["live"] is None else "")
        top = max(int(old_before["seq"] or 0), max((k[0] for k in old_before["passes"]), default=0))
        s = seq(c, "walks")
        maxid = max((k[0] for k in walks), default=0)
        if top > 0:
            ck.check("sqlite_sequence for walks continues the old numbering", s == top and s >= maxid,
                     f"old sequence {old_before['seq']}, largest id {maxid}, walks {s}")
        else:
            ck.check("sqlite_sequence holds no walks row (nothing was numbered)", s is None, f"walks {s}")
        integ = c.execute("PRAGMA integrity_check").fetchone()[0]
        ck.check("integrity_check on the migrated copy", integ == "ok", "ok" if integ == "ok" else "not ok (see the copy)")
        fk_items = c.execute("PRAGMA foreign_key_check(walk_items)").fetchall()
        ck.check("foreign_key_check(walk_items) is clean", not fk_items, f"{len(fk_items)} row(s)" if fk_items else "")
        fk_now = fk_counts(c)
        others_before = {t: n for t, n in old_before["fk"].items() if t not in ("review_pass_items", "review_passes")}
        ck.check("foreign_key_check elsewhere unchanged by the migration", fk_now == others_before,
                 "clean" if not fk_now else f"{sum(fk_now.values())} row(s) in {len(fk_now)} table(s), as before" if fk_now == others_before else "changed")
        result = {"user_version_after": ver, "walks": np_, "walk_items": ni, "seq_after": s, "live_after": live_new}
    finally:
        c.close()
    backups = sorted((out / "new" / "backups").glob("*before-v3.db")) if (out / "new" / "backups").exists() else []
    if old_before["passes"]:
        ok = len(backups) == 1
        ck.check("exactly one *before-v3.db backup beside the new copy", ok, f"{len(backups)} found")
        if ok:
            b = ro(backups[0])
            try:
                bv = b.execute("PRAGMA user_version").fetchone()[0]
                same_b = has(b, "review_passes") and exact(b, "review_passes", old_before["pass_cols"], ["id"]) == old_before["passes"]
            finally:
                b.close()
            ck.check("the backup opens at user_version 2 with the old pass rows", bv == 2 and same_b, f"version {bv}")
    else:
        ck.check("no *before-v3.db backup (the database held no pass)", not backups, f"{len(backups)} found")
    old_backups = sorted((out / "old" / "backups").glob("*.db")) if (out / "old" / "backups").exists() else []
    ck.check("the old server made no backup (it migrated nothing)", not old_backups, f"{len(old_backups)} found")
    result["backups"] = [p.name for p in backups]
    return result


def storage_after(ck: Checks, old_db: Path, new_db: Path) -> int:
    """With both servers stopped: the pass rows, the tray, the tasks' review columns and the batches of the two copies,
    timestamps normalised, compared column by column."""
    def keyed(c, sql, nkeys) -> dict:
        cur = c.execute(sql)
        names = [d[0] for d in cur.description]
        return {tuple(r[:nkeys]): {n: ((type(v).__name__), norm(v)) for n, v in zip(names, r)} for r in cur}

    a, b = ro(old_db), ro(new_db)
    bad = 0
    try:
        pc = [x for x in columns(a, "review_passes") if x in columns(b, "walks")]
        ic = [x for x in columns(a, "review_pass_items") if x != "pass_id" and x in columns(b, "walk_items")]
        q = ", ".join(f'"{x}"' for x in pc)
        qi = ", ".join(f'"{x}"' for x in ic)
        pairs = [("passes", keyed(a, f"SELECT {q} FROM review_passes ORDER BY id", 1), keyed(b, f"SELECT {q} FROM walks WHERE kind = 'review' ORDER BY id", 1)),
                 ("items", keyed(a, f"SELECT pass_id, key, {qi} FROM review_pass_items ORDER BY pass_id, key", 2),
                  keyed(b, f"SELECT walk_id AS pass_id, key, {qi} FROM walk_items ORDER BY walk_id, key", 2))]
        for t in ("tray", "tray_rev"):
            if has(a, t) and has(b, t):
                tc = columns(a, t)
                tq = ", ".join(f'"{x}"' for x in tc)
                pairs.append((t, keyed(a, f'SELECT {tq} FROM "{t}" ORDER BY 1', 1), keyed(b, f'SELECT {tq} FROM "{t}" ORDER BY 1', 1)))
        tcols = [x for x in ("id", "status", "last_offered_at", "last_reviewed_at", "snoozed_until", "top_rank", "longterm") if x in columns(a, "tasks")]
        tq = ", ".join(tcols)
        pairs.append(("tasks", keyed(a, f"SELECT {tq} FROM tasks ORDER BY id", 1), keyed(b, f"SELECT {tq} FROM tasks ORDER BY id", 1)))
        pairs.append(("batches", keyed(a, "SELECT COUNT(*) AS n FROM batches", 1), keyed(b, "SELECT COUNT(*) AS n FROM batches", 1)))
        for name, x, y in pairs:
            cols = sorted({c for r in list(x.values()) + list(y.values()) for c in r})
            n = 0
            for key in sorted(set(x) | set(y), key=lambda k: tuple(str(v) for v in k)):
                r1, r2 = x.get(key), y.get(key)
                if r1 is None or r2 is None:
                    ck.mismatch("after the script", name, rowname(key), "<row>", "present" if r1 else MISSING, "present" if r2 else MISSING)
                    n += 1
                    continue
                for col in cols:
                    if r1.get(col, MISSING) != r2.get(col, MISSING):
                        ck.mismatch("after the script", name, rowname(key), col, r1.get(col, MISSING), r2.get(col, MISSING))
                        n += 1
            ck.check(f"after the script, {name} equal on both copies (timestamps normalised)", n == 0, f"{n} mismatch(es)" if n else f"{len(x)} row(s)")
            bad += n
    finally:
        a.close()
        b.close()
    return bad


# --- the report -----------------------------------------------------------------------------------------------------------

def write_report(out: Path, rep: dict) -> None:
    body = json.dumps(rep, indent=1, default=str)              # "{\n ...": the warning goes on the first line, still valid JSON
    (out / "walk_parity.json").write_text('{"warning": ' + json.dumps(WARNING) + ("," if rep else "") + body[1:] + "\n")
    L = [WARNING, "", "# walk_parity: the old build against the new on two copies", "",
         f"**Verdict: {rep['verdict']}** (exit {rep['exit']}). {rep['verdict_words']}", ""]
    ex = rep.get("exercised") or {}
    if ex:
        L += [f"Exercised: {ex.get('summary', '')}", f"Not exercised: {ex.get('not', '') or 'nothing in the script was skipped'}", ""]
    if rep.get("item1"):
        L += [f"Carried item 1: {rep['item1']}", ""]
    L += ["## Builds", "", f"- old: {rep['old']}", f"- new: {rep['new']}", f"- config: {rep['config']}", ""]
    for s in rep.get("servers", []):
        L += [f"- {s['name']} server: `{' '.join(s['cmd'])}` from `{s['tree']}`; environment {s['env_names']} with PATH={SERVER_PATH}; "
              f"PID {s['pid']}; ready in {s['started_s']} s; stopped by {s['stopped_how'] or '-'}; port {s['port']} "
              f"{'no longer listens' if s['port_free_after'] else 'STILL LISTENS' if s['port_free_after'] is False else '-'}"]
    L += [""]
    m = rep.get("migration_table")
    if m:
        L += ["## Migration (read straight from the copies)", "", "| | old copy before | new copy before | new copy after |", "|---|---|---|---|"]
        for row in m:
            L.append(f"| {row[0]} | {row[1]} | {row[2]} | {row[3]} |")
        L += [""]
    L += ["## Checks", "", "| check | result | detail |", "|---|---|---|"]
    for c in rep.get("checks", []):
        L.append(f"| {c['check']} | {'pass' if c['ok'] else 'FAIL'} | {str(c['detail']).replace('|', '/')} |")
    L += [""]
    if rep.get("mismatches"):
        L += ["## Row mismatches (hashes, never values)", "", "| where | table | row | column | old | new |", "|---|---|---|---|---|---|"]
        for x in rep["mismatches"][:300]:
            L.append(f"| {x['where']} | {x['table']} | {x['row']} | {x['column']} | {x['old']} | {x['new']} |")
        L += [""]
    if rep.get("steps"):
        L += ["## HTTP comparison (normalised answers)", "", "| # | step | request | body | status old / new | result |", "|---|---|---|---|---|---|"]
        for s in rep["steps"]:
            if s.get("skipped"):
                res = f"skipped on both: {s['skipped']}"
            elif s["equal"]:
                res = "equal"
            else:
                shown = "; ".join(f"`{p['path']}`" + (" (" + ", ".join(f"{k[1]}/{k[2]}" if k[1] != k[2] else k[1] for k in p["keys"]) + ")" if p.get("keys") else "")
                                  + f" {p['old']}/{p['new']}" for p in s["paths"][:6])
                res = (f"DIFFERENT, {s['differences']} path(s): {shown}" + (" ..." if s["differences"] > 6 else "")
                       + (f"<br>keys: {keyed_line(s['keyed'])}" if s.get("keyed") else ""))
            body = json.dumps(s["body"]) if s.get("body") else ""
            L.append(f"| {s['n']} | {s['step']} | {s['request']} | {body} | {s['status_old']} / {s['status_new']} | {res} |")
        L += [""]
    keyed = [s for s in rep.get("steps") or [] if s.get("keyed")]
    if keyed:
        L += ["## Keys that differ, per step (items matched by key, not by place in a list; keys and ids only)", ""]
        L += [f"- step {s['n']} {s['step']}: {keyed_line(s['keyed'])}" for s in keyed] + [""]
    L += ["## Timings", ""] + [f"- {k}: {v}" for k, v in (rep.get("timings") or {}).items()] + [""]
    L += ["## What this does not show", "", "It does not drive the page, the review tools or Review aloud (the suite's golden test does), "
          "it sends one fixed script, and it compares two builds on one day's queue: an equal verdict means these requests answered alike "
          "on this database today, nothing more.", ""]
    if rep.get("error"):
        L += ["## Could not run", "", rep["error"], ""]
    (out / "walk_parity.md").write_text("\n".join(L))


# --- main -----------------------------------------------------------------------------------------------------------------

def main(argv=None) -> int:
    """Exit 0 equal, 1 different, 2 could not run. An error before the comparison begins (an --out that cannot be made, say)
    or while the report is written is 2 as well, never the 1 that reads as DIFFERENT; the servers are stopped either way."""
    try:
        return _main(argv)
    except SystemExit:                                         # argparse's own exits (--help 0, a bad option 2) and the signals'
        raise
    except BaseException as e:  # noqa: BLE001 - whatever it was, the run did not compare
        stop_all()
        print(f"walk_parity: could not run: {type(e).__name__}: {e}", file=sys.stderr)
        print("walk_parity: COULD NOT RUN; exit 2", flush=True)
        return 2


def _main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="walk_parity.py", description=__doc__.split("\n\n")[0],
                                epilog="It is free: its servers run with --no-scheduler and it sends only Review's reads and writes on its "
                                       "allowlist, none of which runs a model (their PATH=/usr/bin:/bin only keeps a bare claude from being found). "
                                       "See the module's docstring for every step.")
    p.add_argument("--copy-of", required=True, help="the database to compare (read once, read-only, through the backup API; may be the live one)")
    p.add_argument("--old", default=OLD_DEFAULT, help=f"the old build's revision (default {OLD_DEFAULT}, deployed before stage 1)")
    p.add_argument("--new", default="HEAD", help="the new build's revision (default HEAD: the commit, not the working tree)")
    p.add_argument("--out", default="", help="an empty folder outside every git working tree (default: a new temporary folder)")
    p.add_argument("--config", default="", help="FACTOTUM_CONFIG for both servers (default: the new tree's tests/fixtures/factotum.fixture.yaml)")
    p.add_argument("--port-old", type=int, default=8752)
    p.add_argument("--port-new", type=int, default=8753)
    p.add_argument("--python", default=sys.executable, help="the Python that runs both servers (default: this one)")
    p.add_argument("--new-tree", default="", help="test-only: serve this prepared tree as the new build (to prove the tool can fail)")
    a = p.parse_args(argv)

    if LIVE_PORT in (a.port_old, a.port_new):
        return refuse("never port 8750 (the live service)")
    if a.port_old == a.port_new:
        return refuse("--port-old and --port-new must be two different ports")
    for port in (a.port_old, a.port_new):
        if not 1024 <= port <= 65535:
            return refuse(f"port {port} is out of range (1024 to 65535)")
    src = Path(a.copy_of)
    if not src.exists():
        return refuse(f"--copy-of {src} does not exist")
    if not src.is_file():
        return refuse(f"--copy-of {src} is not a file")
    out = Path(a.out).expanduser() if a.out else None
    if out is not None:
        hit = in_tree(out)
        if hit:
            return refuse(f"--out {out} is inside a git working tree ({hit}): its files hold the owner's data")
        if out.exists() and (not out.is_dir() or any(out.iterdir())):
            return refuse(f"--out {out} is not empty (or not a folder): give an empty or new folder")
    else:
        tmp = Path(tempfile.gettempdir())                     # where the default folder would be made, checked as a given --out is
        hit = in_tree(tmp)
        if hit:
            return refuse(f"the temporary folder {tmp} (TMPDIR) is inside a git working tree ({hit}): its files would hold the owner's "
                          "data; give --out outside every working tree")
    new_tree = Path(a.new_tree).resolve() if a.new_tree else None
    if new_tree is not None:
        hit = in_tree(new_tree)
        if hit:
            return refuse(f"--new-tree {new_tree} is inside a git working tree ({hit}): serve a frozen copy, never a working tree")
        if not (new_tree / "factotum" / "__main__.py").is_file():
            return refuse(f"--new-tree {new_tree} holds no factotum package")
    if a.config and not Path(a.config).is_file():
        return refuse(f"--config {a.config} is not a file")
    if not (Path(a.python).is_file() and os.access(a.python, os.X_OK)):
        return refuse(f"--python {a.python} is not an executable")
    if shutil.which("claude", path=SERVER_PATH):
        return refuse(f"a claude program is on {SERVER_PATH}: the servers could start a paid run; refusing")
    for port in (a.port_old, a.port_new):
        if port_in_use(port):
            return refuse(f"port {port} is in use")
    try:
        old_sha = resolve_rev(a.old)
        new_sha = None if new_tree else resolve_rev(a.new)
        source = probe(src.resolve())
    except CouldNotRun as e:
        return refuse(str(e))

    # Nothing was made before this line.
    if out is None:
        out = Path(tempfile.mkdtemp(prefix="walk-parity-"))
    else:
        out.mkdir(parents=True, exist_ok=True)
    out = out.resolve()
    print(f"walk_parity: output in {out} (it holds the owner's data: never commit or publish it)", flush=True)
    (out / "README-WARNING.txt").write_text(WARNING + "\n")
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, _on_signal)
    atexit.register(stop_all)

    rep: dict = {"verdict": "COULD NOT RUN", "exit": 2, "verdict_words": "", "started": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "old": f"{a.old} = {old_sha}", "new": f"prepared tree {new_tree} (not a commit: proves nothing about one)" if new_tree else f"{a.new} = {new_sha}",
                 "config": "", "checks": [], "mismatches": [], "steps": [], "servers": [], "timings": {}}
    ck = Checks()
    sc: Script | None = None
    t_all = time.monotonic()
    code = 2
    try:
        t0 = time.monotonic()
        try:
            backup(source, out / "source" / "copy.db")
        finally:
            source.close()                                        # the one read of DB; it is never opened again
        rep["timings"]["the source read (backup API)"] = f"{time.monotonic() - t0:.2f} s"
        s2 = sqlite3.connect(str(out / "source" / "copy.db"))
        try:
            backup(s2, out / "old" / "copy.db")
            backup(s2, out / "new" / "copy.db")
        finally:
            s2.close()
        (out / "home").mkdir(exist_ok=True)
        t0 = time.monotonic()
        old_tree = archive(old_sha, out / "old-tree")
        new_tree_used = new_tree or archive(new_sha, out / "new-tree")
        rep["timings"]["the two trees (git archive)"] = f"{time.monotonic() - t0:.2f} s"
        cfg = Path(a.config).resolve() if a.config else new_tree_used / "tests" / "fixtures" / "factotum.fixture.yaml"
        if not cfg.is_file():
            raise CouldNotRun(f"no config at {cfg}")
        rep["config"] = str(cfg)

        old_before = old_side(out / "old" / "copy.db")
        new_before = old_side(out / "new" / "copy.db")
        old = Server("old", old_tree, out / "old" / "copy.db", cfg, a.port_old, a.python, out)
        new = Server("new", new_tree_used, out / "new" / "copy.db", cfg, a.port_new, a.python, out)
        imports = {s.name: s.imports_from_tree(a.python) for s in (old, new)}
        old.start()
        old_after_version = ro_version(out / "old" / "copy.db")
        new.start()
        rep["timings"]["old server start"] = f"{old.started_s} s"
        rep["timings"]["new server start (runs migration 3)"] = f"{new.started_s} s"
        mig = migration_checks(ck, out, old_before, new_before, out / "new" / "copy.db", old_after_version)
        rep["migration_table"] = [
            ["user_version", old_before["user_version"], new_before["user_version"], mig.get("user_version_after")],
            ["passes / walks", len(old_before["passes"]), len(new_before["passes"]), mig.get("walks")],
            ["pass items / walk items", len(old_before["items"]), len(new_before["items"]), mig.get("walk_items")],
            ["sequence (review_passes / walks)", old_before["seq"], new_before["seq"], mig.get("seq_after")],
            ["live pass", json.dumps(old_before["live"]), json.dumps(new_before["live"]), json.dumps(mig.get("live_after"))],
            ["backups made", "-", "-", ", ".join(mig.get("backups") or []) or "none"]]
        rep["live_pass"] = old_before["live"]

        t0 = time.monotonic()
        sc = Script(old, new)
        run_script(sc)
        rep["timings"]["the HTTP script"] = f"{time.monotonic() - t0:.2f} s ({len(sc.steps)} steps)"
        day = sorted(sc.days)
        rep["owner_day"] = day
        n_timed = [tid for tid, s in old_before["timed_later"] if day and str(s).startswith(day[0])]
        rep["item1"] = (f"{len(n_timed)} open task(s) carry a Later with a time on the owner's day ({day[0] if day else '?'})"
                        + (f": ids {n_timed[:20]}. If --new includes carried item 1 (Task 7), Review leaves these off all day where the old "
                           "build offered them: differences on their keys are that deliberate change, and the tool does not excuse them." if n_timed else
                           ": carried item 1 cannot show here."))
        stop_all()
        for s in (old, new):
            ck.check(f"the {s.name} server stopped and port {s.port} no longer listens", bool(s.port_free_after), s.stopped_how)
        storage_after(ck, out / "old" / "copy.db", out / "new" / "copy.db")
        rep["servers"] = [{"name": s.name, "cmd": s.cmd, "tree": str(s.tree), "imports": imports[s.name], "env_names": sorted(s.env),
                           "pid": s.p.pid if s.p else None, "started_s": s.started_s, "stopped_how": s.stopped_how, "port": s.port,
                           "port_free_after": s.port_free_after} for s in (old, new)]
        if len(day) > 1:
            raise CouldNotRun(f"the run straddled midnight in the owner's zone ({len(day)} days seen): re-run")
        if not day:
            raise CouldNotRun("no server said which day Review is on")
        acted = [s for s in sc.steps if s.get("item") and not s.get("skipped")]
        skipped = [s for s in sc.steps if s.get("skipped")]
        reads = [s for s in sc.steps if s["request"].startswith("GET")]
        begun = [s for s in sc.steps if s["step"] == "begin" and not s.get("skipped")]
        rep["exercised"] = {"summary": f"{len(reads)} reads and the begin compared; {len(acted)} step(s) acted on an item in front "
                                       f"({', '.join(s['step'] for s in acted) or 'none'}); {len(sc.steps)} steps in all",
                            "not": "; ".join(f"{s['step']} ({s['skipped']})" for s in skipped), "acted": len(acted)}
        if not reads or not begun:
            raise CouldNotRun("the reads and the begin were not compared")
        different = [s for s in sc.steps if not s["equal"]]
        failed = [c for c in ck.rows if not c["ok"]]
        if different or failed:
            code = 1
            rep["verdict"], rep["verdict_words"] = "DIFFERENT", (f"{len(failed)} check(s) failed and {len(different)} step(s) answered differently "
                                                               f"({', '.join(str(s['n']) + ' ' + s['step'] for s in different[:8])}).")
        else:
            code = 0
            rep["verdict"], rep["verdict_words"] = "EQUAL", ("Every check passed and every compared answer was equal, timestamps aside. "
                                                           "Read 'Exercised' before trusting it further than that.")
    except CouldNotRun as e:
        rep["error"] = str(e)
        print(f"walk_parity: could not run: {e}", file=sys.stderr)
        code = 2
    except (KeyboardInterrupt, SystemExit) as e:
        rep["error"] = f"interrupted ({type(e).__name__})"
        print("walk_parity: interrupted; stopping the servers", file=sys.stderr)
        code = 2
    except Exception as e:  # noqa: BLE001 - the servers are stopped and the report still written
        rep["error"] = f"{type(e).__name__}: {e}"
        print(f"walk_parity: could not run: {type(e).__name__}: {e}", file=sys.stderr)
        code = 2
    finally:
        stop_all()
        rep["exit"] = code
        if code == 2:
            rep["verdict"] = "COULD NOT RUN"
            rep["verdict_words"] = rep.get("error", "")
        if sc is not None:
            rep["steps"] = sc.steps
        rep["checks"], rep["mismatches"] = ck.rows, ck.mismatches
        rep["timings"]["the whole run"] = f"{time.monotonic() - t_all:.2f} s"
        if not rep["servers"]:
            rep["servers"] = [{"name": s.name, "cmd": s.cmd, "tree": str(s.tree), "imports": "", "env_names": sorted(s.env),
                               "pid": s.p.pid if s.p else None, "started_s": s.started_s, "stopped_how": s.stopped_how, "port": s.port,
                               "port_free_after": s.port_free_after} for s in SERVERS]
        still = [s for s in SERVERS if s.p is not None and s.p.poll() is None]
        if still:
            print(f"walk_parity: STILL RUNNING: {[s.p.pid for s in still]}", file=sys.stderr)
        write_report(out, rep)
    steps = rep.get("steps") or []
    skipped = [s for s in steps if s.get("skipped")]
    acted = [s for s in steps if s.get("item") and not s.get("skipped")]
    counted = (f" ({len(steps)} steps, {len(acted)} acting on an item" + (f", {len(skipped)} skipped on both" if skipped else "") + ")") if steps else ""
    print(f"walk_parity: {rep['verdict']}{counted}; exit {code}; report {out / 'walk_parity.md'}")
    return code


def ro_version(path: Path) -> int:
    c = ro(path)
    try:
        return c.execute("PRAGMA user_version").fetchone()[0]
    finally:
        c.close()


def archive(sha: str, dest: Path) -> Path:
    """`git archive <sha>` extracted under dest (data filter: no links out of it, no device files)."""
    r = subprocess.run(["git", "-C", str(ROOT), "archive", "--format=tar", sha], capture_output=True, timeout=120)
    if r.returncode != 0:
        raise CouldNotRun(f"git archive {sha[:12]} failed: {r.stderr.decode(errors='replace')[-300:]}")
    dest.mkdir(parents=True, exist_ok=False)
    with tarfile.open(fileobj=io.BytesIO(r.stdout)) as t:
        t.extractall(dest, filter="data")
    if not (dest / "factotum" / "__main__.py").is_file():
        raise CouldNotRun(f"the archive of {sha[:12]} holds no factotum package")
    return dest.resolve()


if __name__ == "__main__":
    sys.exit(main())
