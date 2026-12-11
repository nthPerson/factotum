"""The one live Review aloud session (design 2026-11-20-review-aloud §5): which device is reading Review aloud now, when it
was last active, and how many items it has read out. One live row per database (`idx_aloud_live`): a second start ends
the live one, `taken_over` while it was fresh, `idle` once it had been quiet for STALE_S, and inserts its own in the same
transaction. A session quiet for STALE_S is over for `live` and `touch` though its row is ended only by the next start,
`stop` or `end_live`.

`said` records, for the driver `aloud`, that an item was read out (its `say` heard to the end, or cut short by a press on
that very card: the page reports either once), with the suggested answer it carried, through the same
`review_pass.seen` the Claude-app tools use.

Stage 3 (listening) keeps on the row what a spoken turn needs: `turn_seq`, the newest turn opened (`open_turn`; a turn
row in `aloud_turns` each, closed by `close_turn`), `presses`, counted by the decision and move routes (`pressed`), so a
turn the owner tapped past is dropped by `guard` inside the review tool's own write, and `question_json`, the one pending
yes / no question (`question`), which a press clears.

Nothing here commits or rolls back: the caller (a route) does both (`said` through the `write` it is given). Every write
starts with `db.begin_write` and reads after it (`pressed` writes inside a write the route began); `live`, `ready`,
`front_of`, `guard` and `question` only read."""
from __future__ import annotations

import contextlib
import json
import sqlite3
import sys
from datetime import date, datetime, timezone

from .. import config as C, review_mcp, review_pass, speech, walk
from .. import kinds  # noqa: F401  (registers every walk kind: review, list, one)
from ..db import begin_write, connect, now_iso, rows
from . import focus

STALE_S = 1800
PAGE_WHY = ("stopped", "left", "closed")                 # what a page may say when it stops (idle and the rest are the server's)
ENDS = PAGE_WHY + ("idle", "taken_over", "restart")      # every end_why the table holds
DEVICE_CAP = 80
OFF = "Review aloud is off: switch it on in Settings → Review."
LISTEN_OFF = "Listening is off: switch it on in Settings → Review."
CONFIRM_KEY = "state.review.confirm.aloud"        # the aloud context's confirm_key: its one question's token row in settings
QUESTION_S = review_mcp.CONFIRM_S                 # a question stands as long as its token counts (600 s)
BY = ("voice", "typed", "tap")
MODES = ("review", "assist")                      # a session's mode (the assistant, stage 2): aloud_sessions.mode
HEARD_CAP = 300
SAID_CAP = 600                                    # aloud_turns.said: what Claude's reply said, kept at most this long
ASKED_S = 120                                     # Claude's own question (`mark_asked`) is answered by a yes for this long, no longer
CLAUDE_COLS = ("claude_seq = NULL, claude_presses = NULL, claude_front = NULL, claude_asked = NULL, claude_nonce = NULL, "
               "claude_focus = NULL, claude_viewed = NULL")    # every Claude column, cleared when a session ends
KEEP = object()                                   # close_turn's default: the session's question left as it is
PRESS_READ = "SELECT * FROM aloud_sessions WHERE ended_at IS NULL LIMIT 1"   # idx_aloud_live holds at most the one open row
SAID = {"paused": "Review aloud paused. Tap Resume to go on.",
        "sample": "This is how Review aloud will read your tasks. Keep it, mark it done, or later?",
        "finished": "Everything is applied. Review aloud has stopped."}      # the page, when an Apply has ended the pass


class NotLive(Exception):
    """The session named is not the live one. `why`: the row's end_why, "idle" when it went quiet, "unknown" when there
    is no such row; `live`: `live(conn)`, the session that is (or None)."""

    def __init__(self, why: str, live: dict | None):
        super().__init__(f"Review aloud session not live: {why}")
        self.why = why
        self.live = live


class Dropped(Exception):
    """A turn the owner has gone past (`guard`): `why` is old, newer, pressed, moved or ended; `late` when the turn came back
    after turns.SAY_LATE_S (its guard); `unheard` (Assist mode, `need_heard`) when the focus's line was not heard yet."""

    def __init__(self, why: str):
        super().__init__(f"Review aloud turn dropped: {why}")
        self.why = why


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


# What of a session row may leave the server (a route's answer): a fixed ALLOWLIST, never a denylist, so a column added
# later stays on the server unless it is named here. The page reads `id` (the start's `session`, `live`, `/pass/now`'s
# `aloud`, a 409's `live`) and `device` ("Review aloud moved to …"); the rest are plainly harmless identity fields. Never a
# nonce, a question with its single-use token, the open Claude turn, the page token's hash, the focus or a record.
PUBLIC = ("id", "device", "started_at", "ended_at", "pass_id", "mode")


def public(row: dict | None) -> dict | None:
    """The part of a session row (or of `live`'s answer) a route may send: its PUBLIC keys that it holds; None for None.
    `start` and `live` keep answering their Python callers in full; only the routes project."""
    if row is None:
        return None
    return {k: row[k] for k in PUBLIC if k in row}


def live(conn: sqlite3.Connection) -> dict | None:
    """{"id", "device", "started_at"} of the live session, or None (none, or the open one has been quiet for STALE_S).
    Reads only."""
    row = _open_row(conn)
    if row is None or _stale(row):
        return None
    return {"id": row["id"], "device": row["device"], "started_at": row["started_at"]}


def _end(conn: sqlite3.Connection, session_id: int, why: str, *, walks_open=None, assist_ok=None) -> bool:
    """End the open row `session_id` with `why` inside the caller's write; True when it was open. When the row's
    `walks_open` is 1 (Assist mode made walks), its walks end `session_ended` in the same transaction (`_end_walks`, in a
    savepoint: a failure there never keeps the session from ending); a row with `walks_open` 0 calls no function of `walk`. `walks_open`: the value from a row the caller read inside this
    write (start's), so a Review-only end runs exactly today's statements; None reads it. A session that may leave Review
    (`assist_ok` 1, read with `walks_open` when either is None) has its web lookup still asking for a yes lapsed with it
    (stage 4): his yes can no longer come, so nothing is left waiting ten minutes on an ended session."""
    cur = conn.execute(f"UPDATE aloud_sessions SET ended_at = ?, end_why = ?, {CLAUDE_COLS} WHERE id = ? AND ended_at IS NULL",
                       (now_iso(), why, session_id))
    ended = cur.rowcount == 1
    if ended:
        if walks_open is None or assist_ok is None:
            r = conn.execute("SELECT walks_open, assist_ok FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone()
            walks_open, assist_ok = (r[0], r[1]) if r else (0, 0)
        if assist_ok:
            conn.execute("UPDATE lookups SET state = 'lapsed', ended_at = ? WHERE session_id = ? AND state = 'asking'",
                         (now_iso(), session_id))
        if walks_open:
            _end_walks(conn, session_id)
    return ended


def _end_walks(conn: sqlite3.Connection, session_id: int) -> None:
    """`focus.end_walks` inside a savepoint of its own: a failure there (a kind whose ends lack `session_ended`, a database
    fault) is rolled back to it, leaves `walks_open` 1 for the next start-up sweep (`end_live`) to try again, and is said in
    ONE stderr line naming the exception's type only (its text could hold a task's); the session's own end stands."""
    conn.execute("SAVEPOINT aloud_end_walks")
    try:
        focus.end_walks(conn, session_id)
    except Exception as e:
        if not conn.in_transaction:                    # SQLite ended the transaction itself: nothing left to undo to
            raise
        conn.execute("ROLLBACK TO aloud_end_walks")
        conn.execute("RELEASE aloud_end_walks")
        print(f"factotum: the walks of Review aloud session {int(session_id)} not ended: {type(e).__name__}", file=sys.stderr)
        return
    conn.execute("RELEASE aloud_end_walks")


def start(conn: sqlite3.Connection, device: str | None, *, mode: str | None = None,
          page_token_hash: str | None = None) -> tuple[dict, dict | None]:
    """A new live session on `device` (a short label from the page) reading the live pass: (the new session's row,
    {"id", "device"} of the one taken over or None). The open row is ended first, `taken_over` when it was fresh and
    `idle` when it had gone quiet (then nothing was taken over), in the one transaction that inserts the new row.
    `mode` None (a page before the assistant's stage 2): today's start exactly, the new columns at their defaults (mode
    'review', assist_ok 0: Review only for the session's life). `mode` one of MODES (a stage-2 page, the command line):
    the session starts in that mode with assist_ok 1, and `page_token_hash` is kept. ValueError for any other mode,
    before anything is written."""
    if mode is not None and mode not in MODES:
        raise ValueError(f"unknown mode {str(mode)[:20]!r}")
    device = (str(device).strip()[:DEVICE_CAP].strip() or None) if device is not None else None
    begin_write(conn)
    took = None
    old = _open_row(conn)
    if old is not None:
        if _stale(old):
            _end(conn, old["id"], "idle", walks_open=old.get("walks_open"), assist_ok=old.get("assist_ok"))
        else:
            _end(conn, old["id"], "taken_over", walks_open=old.get("walks_open"), assist_ok=old.get("assist_ok"))
            took = {"id": old["id"], "device": old["device"]}
    conn.execute("DELETE FROM settings WHERE key = ?", (CONFIRM_KEY,))      # no question of the new session names an old token
    p = review_pass.live(conn)
    at = now_iso()
    if mode is None:
        cur = conn.execute("INSERT INTO aloud_sessions (started_at, device, pass_id, last_at) VALUES (?, ?, ?, ?)",
                           (at, device, p["id"] if p else None, at))
    else:
        cur = conn.execute("INSERT INTO aloud_sessions (started_at, device, pass_id, last_at, mode, assist_ok, page_token_hash) "
                           "VALUES (?, ?, ?, ?, ?, 1, ?)", (at, device, p["id"] if p else None, at, mode, page_token_hash))
    return rows(conn, "SELECT * FROM aloud_sessions WHERE id = ?", (cur.lastrowid,))[0], took


def stop(conn: sqlite3.Connection, session_id: int, why: str) -> bool:
    """End this session with `why` (one of ENDS; a page says one of PAGE_WHY): True when it was open, a quiet one
    included; False when it had ended already or does not exist."""
    if why not in ENDS:
        raise ValueError(f"unknown end {str(why)[:20]!r}")
    begin_write(conn)
    ended = _end(conn, session_id, why)
    if ended:
        conn.execute("DELETE FROM settings WHERE key = ?", (CONFIRM_KEY,))  # its question went with it: so does the token
    return ended


def _live_one(conn: sqlite3.Connection, session_id: int) -> dict:
    """Raise NotLive unless `session_id` is the live session; else its row as read (the reply route reads `assist_ok` from it,
    so its liveness check stays one statement)."""
    r = rows(conn, "SELECT * FROM aloud_sessions WHERE id = ?", (session_id,))
    if not r:
        raise NotLive("unknown", live(conn))
    if r[0]["ended_at"]:
        raise NotLive(r[0]["end_why"] or "unknown", live(conn))
    if _stale(r[0]):
        raise NotLive("idle", live(conn))
    return r[0]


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
        return read_out(conn, today, session_id, key, e)


def read_out(conn: sqlite3.Connection, today: date, session_id: int, key: str, e: dict) -> bool:
    """`said`'s record, inside a write the caller began (`e` is the item's entry, built before that write): NotLive when the
    session is not live; False, with nothing written, when the live pass of `today` is gone; else `key` is recorded as read
    for the driver `aloud` with the suggested answer `e` carries and counted once per session: True. No commit. A typed
    sentence handed to Claude records the item on the screen here (`turns.hand_off`), inside its one guarded write."""
    _live_one(conn, session_id)
    p = review_pass.live(conn)
    if p is None or p["day"] != today.isoformat():
        return False                                          # the pass ended between the two writes
    review_pass.seen(conn, p["id"], "aloud", said=review_mcp._said_recs(e))
    first = conn.execute("INSERT OR IGNORE INTO aloud_read (session_id, key, at) VALUES (?, ?, ?)",
                         (session_id, key, now_iso())).rowcount == 1
    if first:
        conn.execute("UPDATE aloud_sessions SET items_read = items_read + 1 WHERE id = ?", (session_id,))
    return True


def end_live(conn: sqlite3.Connection, why: str) -> int:
    """End the open session, stale or not (the service starting again: `restart`). The number of rows ended, 0 or 1. Then
    the start-up orphans: every session that has ended (this one or one before, a process that died between) and still
    has `walks_open` 1 gets its walks ended `session_ended` (`_end_walks`: a failure is one stderr line and leaves that
    session's `walks_open` 1 for the next start, never failing this one), in this transaction; one statement finds them,
    and with none (always, for Review-only sessions) no function of `walk` is called."""
    if why not in ENDS:
        raise ValueError(f"unknown end {str(why)[:20]!r}")
    begin_write(conn)
    n = conn.execute(f"UPDATE aloud_sessions SET ended_at = ?, end_why = ?, {CLAUDE_COLS} WHERE ended_at IS NULL", (now_iso(), why)).rowcount
    conn.execute("DELETE FROM settings WHERE key = ?", (CONFIRM_KEY,))
    for (sid,) in conn.execute("SELECT id FROM aloud_sessions WHERE walks_open = 1 AND ended_at IS NOT NULL ORDER BY id").fetchall():
        _end_walks(conn, sid)
    return n


# --- stage 3: turns, presses and the question (Review aloud, listening) -------------------------------------------

NAMED_CLEAR_MS = 3000      # the app's own voice (2026-12-11): a spoken sentence names a task by number after others' words only
                           # when it began at least this long after the app's last clip of the session ended


def clear_of_app(by: str, after_ms, fresh: bool) -> int:
    """1 when a turn's sentence is beyond doubt the owner's and not the app's own voice heard back, else 0 (fail closed):
    TYPED; or spoken when nothing of the app's was playing as it began and the app's last clip ended at least NAMED_CLEAR_MS
    before (`after_ms`, the page's time from the end of its last clip to the start of the speech: a whole number, sent only
    when a clip has ended and none has begun since), or spoken in a session where the app has played nothing yet (`fresh`,
    with no `after_ms`). Timing that is missing in a session that has played something, or not a whole number, is not clear.
    A tap is no sentence: 0."""
    if by == "typed":
        return 1
    if by != "voice":
        return 0
    if after_ms is None:
        return 1 if fresh is True else 0
    return 1 if type(after_ms) is int and after_ms >= NAMED_CLEAR_MS else 0


def open_turn(conn: sqlite3.Connection, session_id: int, seq: int, front: str | None, by: str,
              audio_ms: int | None = None, *, seen: dict | None = None, after_ms: int | None = None) -> dict | None:
    """A turn begins: the owner said (`voice`), typed or tapped something while `front` was drawn. NotLive as `touch`;
    None, with nothing written, when `seq` is not newer than the session's `turn_seq` (a retry, or a turn overtaken
    before it reached the server); else the session's last_at moves, `turn_seq` becomes `seq`, the turn's row is
    inserted (`hearing`) and the answer is {"presses": the session's press count now}, which the turn hands to `guard`.
    `seen` (a dict the say route passes): filled with the session's `mode` and `assist_ok` from the same read, on both
    answers, so the route learns them with no statement more. For a session that may leave Review (`assist_ok`) the row
    also holds `clear_of_app` (`clear_of_app`, from `by`, the page's `after_ms` and, from the same read, whether the app
    can have played anything in this session yet: a session in Assist mode with no earlier turn, no walk and no item read
    has played nothing); a Review-only session's row leaves it NULL."""
    if by not in BY:
        raise ValueError(f"unknown by {str(by)[:20]!r}")
    if type(seq) is not int:
        raise ValueError("seq is a whole number")
    begin_write(conn)
    _live_one(conn, session_id)
    r = conn.execute("SELECT turn_seq, presses, mode, assist_ok, walk_id, list_walk_id, pending_walk_id, items_read, "
                     "EXISTS (SELECT 1 FROM aloud_turns t WHERE t.session_id = aloud_sessions.id) FROM aloud_sessions WHERE id = ?",
                     (session_id,)).fetchone()
    if seen is not None:
        seen.update(mode=r[2], assist_ok=bool(r[3]))
    if seq <= r[0]:
        return None
    at = now_iso()
    conn.execute("UPDATE aloud_sessions SET last_at = ?, turn_seq = ? WHERE id = ?", (at, seq, session_id))
    row = (session_id, seq, at, None if front is None else str(front)[:200], by, audio_ms)
    if r[3]:                                      # a session that may leave Review: whether the sentence is beyond doubt his
        fresh = r[2] == "assist" and r[4] is None and r[5] is None and r[6] is None and not r[7] and not r[8]
        conn.execute("INSERT INTO aloud_turns (session_id, seq, at, front, by, how, audio_ms, clear_of_app) "
                     "VALUES (?, ?, ?, ?, ?, 'hearing', ?, ?)", row + (clear_of_app(by, after_ms, fresh),))
    else:                                         # a Review-only session: the row as before
        conn.execute("INSERT INTO aloud_turns (session_id, seq, at, front, by, how, audio_ms) VALUES (?, ?, ?, ?, ?, 'hearing', ?)", row)
    return {"presses": r[1]}


def front_of(conn: sqlite3.Connection) -> str:
    """What the live pass has in front, as the page names it (`rp.drawing`): "checkpoint:<cursor>" at the checkpoint,
    the cursor's key on an item, else the pass's state (end, empty), and "none" with no live pass. Reads only.

    This is the STORED cursor (`review_pass.now`: the row as written), which may lag the View until the next pass write:
    the item at the cursor gone (closed by a recording) or a group collapsed ("the cursor follows") are seen by `_plan`,
    not written. `guard` therefore asks it first (cheap) and, when it differs from a turn's front, asks `seen_front`, the
    front as the View would draw it now, which a later task supplies from the code that builds the View."""
    n = review_pass.now(conn)
    if n["pass_id"] is None:
        return "none"
    if n["cursor_key"] and n["state"] == "checkpoint":
        return f"checkpoint:{n['cursor_key']}"
    if n["cursor_key"] and n["state"] == "item":
        return n["cursor_key"]
    return n["state"] or "none"


def guard(w: sqlite3.Connection, session_id: int, seq: int, presses: int, front: str | None, *, seen_front=None,
          token: str | None = None, need_heard: bool = False) -> None:
    """Inside a review tool's write (right after its BEGIN IMMEDIATE, on its writer): raise Dropped unless this turn may
    still act. `ended` when the session is not live; `newer` when a later turn was opened; `pressed` when a decision or
    move route counted a press since the turn opened (`presses` is what `open_turn` answered); `moved` when `front` is
    given and the pass has something else in front now: first the stored front (`front_of`); when that differs and
    `seen_front` is given (a callable of no arguments answering the front as the View would draw it now, in `front_of`'s
    format), it is called once and the turn is dropped only when that differs too. `seen_front` is never called when the
    stored front agrees, when `front` is None or after an earlier check dropped the turn, and what it raises propagates
    (the caller's write rolls back). Reads only: never begins, commits or rolls back.

    `token` None is Review mode: the guard above, word for word, and `need_heard` adds nothing (Review's read-out rule is
    `review_pass.said_by`, the review tools' own check); but a session whose `mode` is `assist` (read from the row in hand,
    no statement more) is dropped `moved` after `pressed`: a caller in Assist mode that forgot its token fails closed, never
    falls back to Review's front. `token` given is Assist mode (`focus.token`, the focus the turn
    named): `ended`, `newer` and `pressed` as above, in that order (a tap that moves the focus is a press too: `pressed`
    wins); then `moved` when the session is not in Assist mode, its current walk (`walk_id`, read now, inside this write)
    is missing or has ended (whatever its revision says), or that walk's token is not `token`, or `front` is given and
    the walk's cursor is not `front`: first the stored cursor (`walk.front`), then, when that differs and `seen_front` is
    given, the cursor as the plan draws it (`seen_front()`, e.g. `walk.front_seen`); then `unheard` when `need_heard` and
    the session's `focus_heard` is not `token` (W2: a spoken change waits until the focus's line was heard)."""
    if token is None:
        r = rows(w, "SELECT * FROM aloud_sessions WHERE id = ?", (session_id,))
        if not r or r[0]["ended_at"] or _stale(r[0]):
            raise Dropped("ended")
        if r[0]["turn_seq"] != seq:
            raise Dropped("newer")
        if r[0]["presses"] != presses:
            raise Dropped("pressed")
        if r[0]["mode"] == "assist":                    # Assist mode with no token: a caller forgot it; fail closed
            raise Dropped("moved")
        if front is not None and front_of(w) != front:
            if seen_front is None or seen_front() != front:
                raise Dropped("moved")
        return
    r = rows(w, "SELECT * FROM aloud_sessions WHERE id = ?", (session_id,))
    if not r or r[0]["ended_at"] or _stale(r[0]):
        raise Dropped("ended")
    s = r[0]
    if s["turn_seq"] != seq:
        raise Dropped("newer")
    if s["presses"] != presses:
        raise Dropped("pressed")
    wr = rows(w, "SELECT id, cursor_rev, ended_at FROM walks WHERE id = ?", (s["walk_id"],)) if s["walk_id"] is not None else []
    if s["mode"] != "assist" or not wr or wr[0]["ended_at"] or focus.token(wr[0]) != token:
        raise Dropped("moved")
    if front is not None and walk.front(w, wr[0]["id"]) != front:
        if seen_front is None or seen_front() != front:
            raise Dropped("moved")
    if need_heard and s["focus_heard"] != token:
        raise Dropped("unheard")


def pressed(conn: sqlite3.Connection) -> None:
    """The owner's hand on a Review control (a decision, a move, a regroup, the tray's Apply; any device): inside the
    route's own write, under the lock it holds and before its commit. With a live session: its `presses` + 1 (a turn in
    flight is then dropped by `guard`), its question, what Claude's last reply asked (`claude_asked`) and the card just said
    (`card_said_json`: "accept" and "discard" act only on a card nothing was tapped after, stage 3) cleared and the
    aloud confirm token deleted. With none: one indexed
    read and nothing written. With no transaction open it does nothing at all (a SAVEPOINT would start one and its
    RELEASE commit it: the hook adds no transaction of its own). Never raises: a failure is undone to the savepoint taken
    here and said on stderr, so the route's own work stands."""
    if not conn.in_transaction:
        return
    try:
        r = rows(conn, PRESS_READ)
        row = r[0] if r else None
        if row is None or _stale(row):
            return
    except Exception as e:                                      # noqa: BLE001: a press never fails its route
        print(f"factotum: Review aloud press not counted: {e}", file=sys.stderr)
        return
    try:
        conn.execute("SAVEPOINT aloud_press")
    except Exception as e:                                      # noqa: BLE001
        print(f"factotum: Review aloud press not counted: {e}", file=sys.stderr)
        return
    try:
        conn.execute("UPDATE aloud_sessions SET presses = presses + 1, question_json = NULL, claude_asked = NULL, card_said_json = NULL "
                     "WHERE id = ?", (row["id"],))
        conn.execute("DELETE FROM settings WHERE key = ?", (CONFIRM_KEY,))
    except Exception as e:                                      # noqa: BLE001
        try:
            conn.execute("ROLLBACK TO aloud_press")
        except Exception:                                       # noqa: BLE001
            pass
        print(f"factotum: Review aloud press not counted: {e}", file=sys.stderr)
    finally:
        try:
            conn.execute("RELEASE aloud_press")
        except Exception:                                       # noqa: BLE001
            pass


def _age_s(at) -> float | None:
    try:
        t = datetime.fromisoformat(str(at).replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - t).total_seconds()


def question(conn: sqlite3.Connection, session_id: int) -> dict | None:
    """The session's pending yes / no question: {seq, kind (decide | apply | heard), front, args, token, ask, at}; None
    when there is none, it cannot be read, or it was asked QUESTION_S or more ago (or reads more than
    review_mcp.CLOCK_SLACK_S in the future). Reads only."""
    r = conn.execute("SELECT question_json FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone()
    if r is None or r[0] is None:
        return None
    try:
        q = json.loads(r[0])
    except ValueError:
        return None
    if not isinstance(q, dict):
        return None
    age = _age_s(q.get("at"))
    if age is None or not -review_mcp.CLOCK_SLACK_S <= age < QUESTION_S:     # a stamp a little ahead: a clock that stepped
        return None
    return q


def _drop_token(w: sqlite3.Connection, token) -> None:
    """Delete the CONFIRM_KEY row only when its stored token is `token` (read as review_mcp._confirm_take reads it):
    a question with no token, an absent or unreadable row, or another question's token deletes nothing. No commit."""
    if not isinstance(token, str) or not token:
        return
    r = w.execute("SELECT value_json FROM settings WHERE key = ?", (CONFIRM_KEY,)).fetchone()
    try:
        q = json.loads(r[0]) if r else None
    except ValueError:
        q = None
    if isinstance(q, dict) and q.get("token") == token:
        w.execute("DELETE FROM settings WHERE key = ?", (CONFIRM_KEY,))


def close_turn(w: sqlite3.Connection, session_id: int, seq: int, *, how: str, what: str | None = None,
               heard: str | None = None, logprob=None, speech_ms=None, hear_ms=None, act_ms=None, question=KEEP,
               presses: int | None = None) -> bool:
    """A turn ends. Its row is always updated, ended session or not (the record): `how`, `what`, and `heard` (at most
    HEARD_CAP characters) and the timings where given. `question` KEEP leaves the session's question. None clears it
    while the session is live and this is still its newest turn (`turn_seq` == `seq`). A dict is stored (`seq` and
    `at` filled in when missing) only while the session is live, `turn_seq` == `seq` and, when `presses` is given (what
    `open_turn` answered), no press has been counted since: a tap that cleared the question while the turn was asking
    must not see it come back. A dict not stored deletes the CONFIRM_KEY row in the same write when that row holds this
    question's own token (it must not outlive the question; a newer turn's token, or none, is left alone: fix round 2)
    and the answer is False; otherwise True (stored, or nothing to store). No commit."""
    begin_write(w)
    w.execute("UPDATE aloud_turns SET how = ?, what = ?, heard = COALESCE(?, heard), logprob = COALESCE(?, logprob), "
              "speech_ms = COALESCE(?, speech_ms), hear_ms = COALESCE(?, hear_ms), act_ms = COALESCE(?, act_ms) "
              "WHERE session_id = ? AND seq = ?",
              (how, what, None if heard is None else str(heard)[:HEARD_CAP], logprob, speech_ms, hear_ms, act_ms, session_id, seq))
    if question is KEEP:
        return True
    r = rows(w, "SELECT * FROM aloud_sessions WHERE id = ?", (session_id,))
    newest = bool(r) and not r[0]["ended_at"] and not _stale(r[0]) and r[0]["turn_seq"] == seq
    if question is None:
        if newest:
            w.execute("UPDATE aloud_sessions SET question_json = NULL WHERE id = ?", (session_id,))
        return True
    if not newest or (presses is not None and r[0]["presses"] != presses):
        _drop_token(w, question.get("token"))
        return False
    q = dict(question)
    q.setdefault("seq", seq)
    q.setdefault("at", now_iso())
    w.execute("UPDATE aloud_sessions SET question_json = ? WHERE id = ?", (json.dumps(q), session_id))
    return True


# --- stage 4: the open Claude turn (sentences) --------------------------------------------------------------------
# The kept-open Claude process lives for the whole session, but the turn it answers changes with every sentence, and the
# MCP child it starts is a process of its own with its own connections. So the open turn is on this row: the child learns
# the session once and reads the rest from here at every write (`assistant_guard`); no value of a turn is passed to it.

def open_claude(w: sqlite3.Connection, session_id: int, seq: int, presses: int, front: str, *, focus: str | None = None) -> None:
    """A Claude turn opens: inside a write the caller began and guarded. `claude_seq`, `claude_presses`, `claude_front` and
    `claude_focus` are set and `claude_asked` is cleared (whatever the last reply asked is over). `focus`: the focus token
    the turn is about in Assist mode (`assistant_guard` then holds every write of the turn to it); None (Review mode)
    writes NULL, so a turn never carries an earlier turn's focus. ValueError for a focus that is not a non-empty string.
    No commit."""
    if focus is not None and not (isinstance(focus, str) and focus):
        raise ValueError("a focus token is a non-empty string")
    w.execute("UPDATE aloud_sessions SET claude_seq = ?, claude_presses = ?, claude_front = ?, claude_focus = ?, claude_asked = NULL "
              "WHERE id = ? AND ended_at IS NULL", (seq, presses, front, focus, session_id))


def claude_turn(conn: sqlite3.Connection, session_id: int) -> dict | None:
    """{seq, presses, front} of the open Claude turn, or None. Reads only."""
    r = conn.execute("SELECT claude_seq, claude_presses, claude_front FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone()
    if r is None or r[0] is None:
        return None
    return {"seq": r[0], "presses": r[1], "front": r[2]}


def close_claude(w: sqlite3.Connection, session_id: int, seq: int) -> None:
    """The Claude turn `seq` ends: its columns (`claude_seq`, `claude_presses`, `claude_front`, and the per-turn
    `claude_focus` and `claude_viewed`) are cleared only while it is still the open one; a closed turn holds no focus, so
    no later turn's write can pass on it. `claude_asked` and `claude_nonce` stay (they outlive a turn). Begins its own
    write; the caller commits."""
    begin_write(w)
    w.execute("UPDATE aloud_sessions SET claude_seq = NULL, claude_presses = NULL, claude_front = NULL, claude_focus = NULL, "
              "claude_viewed = NULL WHERE id = ? AND claude_seq = ?", (session_id, seq))


_ANY = object()


def set_nonce_for(db: str, session_id: int, nonce: str, *, expect=_ANY) -> bool:
    """A kept-open process is about to start for the session (Ruling 28): its nonce goes on the row, on a writer of its own,
    committed before the process exists. False when the session has ended (nothing should start for it). `expect` (the warm
    start, stage 5): written only while the row still holds that nonce (None for none), so a warm start that lands late never
    replaces the nonce of a process a turn started meanwhile."""
    w = connect(db)
    try:
        begin_write(w)
        sql, args = "UPDATE aloud_sessions SET claude_nonce = ? WHERE id = ? AND ended_at IS NULL", [str(nonce), session_id]
        if expect is not _ANY:
            sql, args = sql + " AND claude_nonce IS ?", args + [expect]
        n = w.execute(sql, args).rowcount
        w.commit()
        return n == 1
    except BaseException:
        with contextlib.suppress(Exception):
            w.rollback()
        raise
    finally:
        with contextlib.suppress(Exception):
            w.close()


def assistant_guard(w: sqlite3.Connection, session_id: int, *, front_bound: bool, seen_front=None, nonce: str | None = None,
                    need_heard: bool = False) -> None:
    """`guard` for the open Claude turn, inside a write another module began: Dropped("stale") when `nonce` (the MCP child's,
    read once at its start) is not the row's `claude_nonce` (the newest process the assistant started: Ruling 28, so a child of
    an older process writes nothing even if a kill missed it) or either is missing or empty, Dropped("closed") when no Claude turn is open, else `guard` with
    that turn's seq, presses and (when `front_bound`) front, then Dropped("asking") when a question was stored for this very
    turn (a tool asked the owner: nothing more is staged or moved in it; Ruling 17). Reads only.

    The turn's focus (`claude_focus`, set by `open_claude(focus=…)` in Assist mode) is passed to `guard` as its `token`,
    with `need_heard`: a turn whose focus moved (a tap, or the model itself bringing another task into focus in this turn:
    W11) writes nothing. With no `claude_focus` the guard is today's and `need_heard` adds nothing; in a session whose mode
    is `assist` that is `moved` (fail closed: a turn opened in Assist mode without `focus=` writes nothing)."""
    r = w.execute("SELECT claude_nonce, claude_focus FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone()
    if r is None or not r[0] or not nonce or r[0] != nonce:      # M2: a missing or empty nonce on either side is refused
        raise Dropped("stale")
    t = claude_turn(w, session_id)
    if t is None:
        raise Dropped("closed")
    if r[1]:
        guard(w, session_id, t["seq"], t["presses"], t["front"] if front_bound else None, seen_front=seen_front, token=r[1],
              need_heard=need_heard)
    else:
        guard(w, session_id, t["seq"], t["presses"], t["front"] if front_bound else None, seen_front=seen_front)
    if _asked_this_turn(w, session_id, t["seq"]):
        raise Dropped("asking")                       # Ruling 17: once this turn asked the owner, it writes nothing more


def named_guard(w: sqlite3.Connection, session_id: int, *, nonce: str | None) -> None:
    """The guard of Assist mode's changes on named tasks (`mcp_server.assistant_edit`, calendar edit and Talk 2026-11-28),
    inside its write: Dropped("stale") for a nonce that is not the row's (as `assistant_guard`), "closed" with no Claude turn
    open, "ended" for a session not live, "newer" when a later turn was opened, "pressed" for a press since the turn opened,
    "moved" when the session is not in Assist mode or was started for Review only, "asking" once this turn asked the owner.
    It never reads the focus: the tasks need not be heard and the focus may have moved (design §5.5). Reads only."""
    r = w.execute("SELECT claude_nonce FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone()
    if r is None or not r[0] or not nonce or r[0] != nonce:
        raise Dropped("stale")
    t = claude_turn(w, session_id)
    if t is None:
        raise Dropped("closed")
    s = rows(w, "SELECT * FROM aloud_sessions WHERE id = ?", (session_id,))
    if not s or s[0]["ended_at"] or _stale(s[0]):
        raise Dropped("ended")
    s = s[0]
    if s["turn_seq"] != t["seq"]:
        raise Dropped("newer")
    if s["presses"] != t["presses"]:
        raise Dropped("pressed")
    if s["mode"] != "assist" or not s["assist_ok"]:
        raise Dropped("moved")
    if _asked_this_turn(w, session_id, t["seq"]):
        raise Dropped("asking")


def _asked_this_turn(w: sqlite3.Connection, session_id: int, seq: int) -> bool:
    """The session row holds a question stored for the Claude turn `seq` (its `seq` is that turn's), whatever its age."""
    r = w.execute("SELECT question_json FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone()
    try:
        q = json.loads(r[0]) if r is not None and r[0] else None
    except ValueError:
        return False
    return isinstance(q, dict) and q.get("seq") == seq


ASK_KINDS = ("decide", "apply", "heard", "day")           # the kinds `turns.take` answers (turns.KINDS; a test holds the two equal)


def _ask_problem(question) -> str | None:
    """Why `turns.take` could not answer `question`, as a short reason, or None. The shape `turns._valid_question` requires,
    less the seq (`ask` fills it): turns imports this module, so the check is kept here and a test compares the two."""
    if not isinstance(question, dict) or question.get("kind") not in ASK_KINDS:
        return "an unknown kind"
    kind = question["kind"]
    if kind in ("decide", "apply") and not (isinstance(question.get("token"), str) and question["token"]):
        return "no token"
    if kind == "decide" and not (isinstance(question.get("args"), dict) and isinstance(question["args"].get("ref"), str)):
        return "no ref in args"
    if kind == "heard":
        from . import turns                                   # a call-time import: turns imports this module
        if turns._match_of(question.get("match")) is None:
            return "no match"
    if kind == "day" and not (isinstance(question.get("ask"), str) and isinstance(question.get("front"), str)):
        return "no ask or front"
    return None


def ask(w: sqlite3.Connection, session_id: int, seq: int, question: dict) -> None:
    """Inside a guarded write: the session's pending question is `question` with `seq` and `at` filled in. ValueError, with
    nothing written, when no yes could answer it (`_ask_problem`). Writes only; no begin, commit or rollback."""
    bad = _ask_problem(question)
    if bad:
        raise ValueError(f"a question no answer could take: {bad}")
    q = dict(question)
    q["seq"] = seq
    q["at"] = now_iso()
    w.execute("UPDATE aloud_sessions SET question_json = ? WHERE id = ? AND ended_at IS NULL", (json.dumps(q), session_id))


def mark_asked(w: sqlite3.Connection, session_id: int, front: str | None) -> None:
    """Claude's own reply ended on a question about `front` (an item key, never text), or None for no question. Stored as
    {"front", "at"} so `asked_on` can give it an age; a press clears it (`pressed`). Begins its own write; the caller
    commits."""
    begin_write(w)
    v = None if front is None else json.dumps({"front": str(front), "at": now_iso()})
    w.execute("UPDATE aloud_sessions SET claude_asked = ? WHERE id = ? AND ended_at IS NULL", (v, session_id))


def asked_on(conn: sqlite3.Connection, session_id: int) -> str | None:
    """The front Claude's last reply asked about while that question is fresh (asked under ASKED_S ago, or stamped at most
    review_mcp.CLOCK_SLACK_S ahead: a clock that stepped), else None; a value that is not {"front", "at"} (a plain string
    an earlier build wrote) is None. Reads only."""
    r = conn.execute("SELECT claude_asked FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone()
    if r is None or not isinstance(r[0], str):
        return None
    try:
        v = json.loads(r[0])
    except ValueError:
        return None
    if not isinstance(v, dict) or not isinstance(v.get("front"), str) or not v["front"]:
        return None
    age = _age_s(v.get("at"))
    if age is None or not -review_mcp.CLOCK_SLACK_S <= age < ASKED_S:
        return None
    return v["front"]


def read_record(conn: sqlite3.Connection, session_id: int, upto: int | None = None) -> list[dict]:
    """What the session's model was handed of text others wrote (`assistant_read`, written by `mcp_server`'s wrapper), in
    the order it was handed: [{id, seq, kind, label, ref, at}]; with `upto`, only the rows of Claude turns up to that seq
    (and those read with no turn open). A hand-off's mark is built from it (design §5.7). Reads only."""
    sql, args = "SELECT id, seq, kind, label, ref, at FROM assistant_read WHERE session_id = ?", [session_id]
    if upto is not None:
        if type(upto) is not int:
            raise ValueError("upto is a turn's seq")
        sql += " AND (seq IS NULL OR seq <= ?)"
        args.append(upto)
    return rows(conn, sql + " ORDER BY id", tuple(args))
