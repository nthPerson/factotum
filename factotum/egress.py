"""What left the machine (the assistant, stage 4; design §5.15, §6.4): one `egress` row per request that leaves, written
BEFORE it is sent (`ok` NULL), then marked 1 or 0 by `done`. A failed write sends nothing: the sender writes, commits, and only
then sends. A row says what kind of request, where to (a fixed name, or a source's label and host), what was sent (at most
300 characters on one line: a lookup's question or a call's arguments as JSON), on whose say, from which session and with
which reference. Never a secret, never an answer.

No function here commits: the caller's write (`write` and `done` take the write lock themselves, `db.begin_write`)."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from .db import begin_write, now_iso
from .prompts import one_line

KINDS = ("lookup", "source_call", "handoff", "publish")     # publish: task stats 2, the public bundle into his folder or a zip
CONFIRMED = ("own_words", "said", "tap", "own_source", "page_tap")
WHAT_MAX = 300
DEST_MAX = 200
REF_MAX = 120
ROWS_MAX = 500
KEEP_DAYS = 365
LIVE_LOOKUPS = ("asking", "queued", "running")     # a lookup in one of these states is never pruned


def write(w: sqlite3.Connection, *, kind: str, dest: str, what, confirmed_by: str, session_id: int | None = None,
          ref: str | None = None) -> int:
    """One row, `ok` NULL, inside the caller's write (begun here when none is open). Returns its id. Does not commit."""
    if kind not in KINDS:
        raise ValueError(f"egress kind {kind!r}")
    if confirmed_by not in CONFIRMED:
        raise ValueError(f"egress confirmed_by {confirmed_by!r}")
    begin_write(w)
    cur = w.execute("INSERT INTO egress (at, kind, dest, what, confirmed_by, session_id, ref, ok) VALUES (?, ?, ?, ?, ?, ?, ?, NULL)",
                    (now_iso(), kind, one_line(dest)[:DEST_MAX], one_line(what)[:WHAT_MAX], confirmed_by,
                     session_id if type(session_id) is int else None, one_line(ref)[:REF_MAX] if ref is not None else None))
    return int(cur.lastrowid)


def done(w: sqlite3.Connection, egress_id: int, ok: bool) -> None:
    """Mark what became of the request. Does not commit."""
    begin_write(w)
    w.execute("UPDATE egress SET ok = ? WHERE id = ?", (1 if ok else 0, int(egress_id)))


def _cutoff(now: datetime | None, days: int) -> str:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return (now.astimezone(timezone.utc) - timedelta(days=days)).replace(microsecond=0).isoformat()


def rows(conn: sqlite3.Connection, *, days: int, now: datetime | None = None) -> list[dict]:
    """The rows of the last `days` days, newest first, at most ROWS_MAX. Reads only."""
    cut = _cutoff(now, int(days))
    return [dict(r) for r in conn.execute("SELECT id, at, kind, dest, what, confirmed_by, session_id, ref, ok FROM egress WHERE at >= ? "
                                          "ORDER BY at DESC, id DESC LIMIT ?", (cut, ROWS_MAX))]


def calls_this_session(conn: sqlite3.Connection, session_id: int) -> int:
    """How many source calls this session has recorded (sent or not yet known)."""
    return int(conn.execute("SELECT COUNT(*) FROM egress WHERE kind = 'source_call' AND session_id = ?", (session_id,)).fetchone()[0])


def prune(w: sqlite3.Connection, *, now: datetime | None = None, keep_days: int = KEEP_DAYS) -> int:
    """Delete the rows older than `keep_days`; the number deleted. Does not commit."""
    begin_write(w)
    return w.execute("DELETE FROM egress WHERE at < ?", (_cutoff(now, int(keep_days)),)).rowcount


def prune_lookups(w: sqlite3.Connection, *, now: datetime | None = None, keep_days: int = KEEP_DAYS) -> int:
    """Delete the lookups asked more than `keep_days` ago that are no longer asking, queued or running (their card, if
    any, is pruned with the other cards; `card_id` left dangling reads as gone). Does not commit."""
    begin_write(w)
    marks = ",".join("?" * len(LIVE_LOOKUPS))
    return w.execute(f"DELETE FROM lookups WHERE asked_at < ? AND state NOT IN ({marks})", (_cutoff(now, int(keep_days)), *LIVE_LOOKUPS)).rowcount
