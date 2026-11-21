"""The one live Review aloud session (design 2026-11-20-review-aloud §5): which device is reading Review aloud now, when it
was last active, and how many items it has read out. One live row per database (`idx_aloud_live`): a second start ends
the live one, `taken_over` while it was fresh, `idle` once it had been quiet for STALE_S, and inserts its own in the same
transaction. A session quiet for STALE_S is over for `live` and `touch` though its row is ended only by the next start,
`stop` or `end_live`.

`said` records, for the driver `aloud`, that an item was read out (its `say` heard to the end, or cut short by a press on
that very card: the page reports either once), with the suggested answer it carried, through the same
`review_pass.seen` the Claude-app tools use.

Nothing here commits or rolls back: the caller (a route) does both (`said` through the `write` it is given). Every write
starts with `db.begin_write` and reads after it; `live` and `ready` only read."""
from __future__ import annotations

import contextlib
import sqlite3
from datetime import date, datetime, timezone

from .. import config as C, review_mcp, review_pass, speech
from ..db import begin_write, now_iso, rows

STALE_S = 1800
PAGE_WHY = ("stopped", "left", "closed")                 # what a page may say when it stops (idle and the rest are the server's)
ENDS = PAGE_WHY + ("idle", "taken_over", "restart")      # every end_why the table holds
DEVICE_CAP = 80
OFF = "Review aloud is off: switch it on in Settings → Review."
LISTEN_OFF = "Listening is off: switch it on in Settings → Review."
SAID = {"paused": "Review aloud paused. Tap Resume to go on.",
        "sample": "This is how Review aloud will read your tasks. Keep it, mark it done, or later?"}


class NotLive(Exception):
    """The session named is not the live one. `why`: the row's end_why, "idle" when it went quiet, "unknown" when there
    is no such row; `live`: `live(conn)`, the session that is (or None)."""

    def __init__(self, why: str, live: dict | None):
        super().__init__(f"Review aloud session not live: {why}")
        self.why = why
        self.live = live


def ready(cfg: dict) -> str | None:
    """None when Review aloud can run, else one sentence: off first, then what speech is missing. Reads only."""
    if C.value(cfg, "review.aloud.enabled") is not True:
        return OFF
    return speech.ready(cfg)


def listen_ready(cfg: dict) -> str | None:
    """None when Review aloud can listen, else one sentence: what `ready` says, then listening off, then the ear's model missing."""
    return ready(cfg) or (LISTEN_OFF if C.value(cfg, "review.aloud.listen") is not True else None) or speech.ear_ready(cfg)


def _stale(row: dict) -> bool:
    """Quiet for STALE_S or more (an unreadable stamp counts as quiet)."""
    try:
        at = datetime.fromisoformat(row["last_at"])
    except (TypeError, ValueError):
        return True
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - at).total_seconds() >= STALE_S


def _open_row(conn: sqlite3.Connection) -> dict | None:
    """The row not yet ended, stale or not."""
    r = rows(conn, "SELECT * FROM aloud_sessions WHERE ended_at IS NULL ORDER BY id DESC LIMIT 1")
    return r[0] if r else None


def live(conn: sqlite3.Connection) -> dict | None:
    """{"id", "device", "started_at"} of the live session, or None (none, or the open one has been quiet for STALE_S).
    Reads only."""
    row = _open_row(conn)
    if row is None or _stale(row):
        return None
    return {"id": row["id"], "device": row["device"], "started_at": row["started_at"]}


def _end(conn: sqlite3.Connection, session_id: int, why: str) -> bool:
    cur = conn.execute("UPDATE aloud_sessions SET ended_at = ?, end_why = ? WHERE id = ? AND ended_at IS NULL",
                       (now_iso(), why, session_id))
    return cur.rowcount == 1


def start(conn: sqlite3.Connection, device: str | None) -> tuple[dict, dict | None]:
    """A new live session on `device` (a short label from the page) reading the live pass: (the new session's row,
    {"id", "device"} of the one taken over or None). The open row is ended first, `taken_over` when it was fresh and
    `idle` when it had gone quiet (then nothing was taken over), in the one transaction that inserts the new row."""
    device = (str(device).strip()[:DEVICE_CAP].strip() or None) if device is not None else None
    begin_write(conn)
    took = None
    old = _open_row(conn)
    if old is not None:
        if _stale(old):
            _end(conn, old["id"], "idle")
        else:
            _end(conn, old["id"], "taken_over")
            took = {"id": old["id"], "device": old["device"]}
    p = review_pass.live(conn)
    at = now_iso()
    cur = conn.execute("INSERT INTO aloud_sessions (started_at, device, pass_id, last_at) VALUES (?, ?, ?, ?)",
                       (at, device, p["id"] if p else None, at))
    return rows(conn, "SELECT * FROM aloud_sessions WHERE id = ?", (cur.lastrowid,))[0], took


def stop(conn: sqlite3.Connection, session_id: int, why: str) -> bool:
    """End this session with `why` (one of ENDS; a page says one of PAGE_WHY): True when it was open, a quiet one
    included; False when it had ended already or does not exist."""
    if why not in ENDS:
        raise ValueError(f"unknown end {str(why)[:20]!r}")
    begin_write(conn)
    return _end(conn, session_id, why)


def _live_one(conn: sqlite3.Connection, session_id: int) -> None:
    """Raise NotLive unless `session_id` is the live session."""
    r = rows(conn, "SELECT * FROM aloud_sessions WHERE id = ?", (session_id,))
    if not r:
        raise NotLive("unknown", live(conn))
    if r[0]["ended_at"]:
        raise NotLive(r[0]["end_why"] or "unknown", live(conn))
    if _stale(r[0]):
        raise NotLive("idle", live(conn))


def touch(conn: sqlite3.Connection, session_id: int) -> None:
    """The session did something (a start, a speak, a said): move its last_at. NotLive when it is not the live one."""
    begin_write(conn)
    _live_one(conn, session_id)
    conn.execute("UPDATE aloud_sessions SET last_at = ? WHERE id = ?", (now_iso(), session_id))


@contextlib.contextmanager
def _inline():
    """The default `write` of `said`: nothing of its own; the caller commits or rolls back."""
    yield


def said(conn: sqlite3.Connection, cfg: dict, today: date, session_id: int, key: str, *, write=_inline) -> bool:
    """The page read `key` out (heard to the end, or cut short by a press on that card). Touches the session (NotLive
    when it is not live), then, when the live pass of `today` holds the key, records it for the driver `aloud` with the
    suggested answer it carries (`review_mcp._said_recs`, as the review tools record theirs) and counts it in
    `items_read` once per session (`aloud_read`): True. False, with nothing recorded, when the pass does not hold it. An
    item this session read already is recorded for the driver again (its answer as it is now) but not counted twice.

    Two short writes with the entry built between them, outside any transaction (2026-11-21: the page posts this at the
    press, just before the decision, and building the entry under the write lock made every decision wait behind it).
    `write` is a context manager wrapped round each write: the route's takes commit_lock, commits, and rolls back on any
    exception; the default does nothing, so a caller that passes none commits itself (and then the entry is read inside
    its transaction). A session that ended between the two writes raises NotLive in the second, as in the first."""
    with write():
        touch(conn, session_id)
    e = review_pass.entry(conn, cfg, today, key)              # reads only: the queue, the tray, the spoken sentences
    if e is None:
        return False
    with write():
        begin_write(conn)
        _live_one(conn, session_id)
        p = review_pass.live(conn)
        if p is None or p["day"] != today.isoformat():
            return False                                      # the pass ended between the two writes
        review_pass.seen(conn, p["id"], "aloud", said=review_mcp._said_recs(e))
        first = conn.execute("INSERT OR IGNORE INTO aloud_read (session_id, key, at) VALUES (?, ?, ?)",
                             (session_id, key, now_iso())).rowcount == 1
        if first:
            conn.execute("UPDATE aloud_sessions SET items_read = items_read + 1 WHERE id = ?", (session_id,))
    return True


def end_live(conn: sqlite3.Connection, why: str) -> int:
    """End the open session, stale or not (the service starting again: `restart`). The number of rows ended, 0 or 1."""
    if why not in ENDS:
        raise ValueError(f"unknown end {str(why)[:20]!r}")
    begin_write(conn)
    return conn.execute("UPDATE aloud_sessions SET ended_at = ?, end_why = ? WHERE ended_at IS NULL",
                        (now_iso(), why)).rowcount
