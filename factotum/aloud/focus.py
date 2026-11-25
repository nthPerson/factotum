"""Assist mode's focus (the assistant, stage 2, design §5.3, §5.4; W1, W2, W3, W8, W11): the one task that "done" or "move
it to Friday" acts on, which is the cursor of the session's CURRENT walk (`aloud_sessions.walk_id`: a `list` or a `one`,
`factotum/session_walks.py`), named by a token, `"<walk id>.<cursor_rev>"` (`token`). The engine raises `cursor_rev` exactly
when the item in front or the walk's state changes, and when the walk ends (`walk._close`), so a token names "this task in
front of this walk, as it was"; a new walk is a new id. A tap, a name, the model or a new view makes a new walk, so a new
token, and a place ("the second one") moves the working list's cursor; a decision that leaves the item in front changes
nothing. But a token can COME BACK: a token names (walk, cursor revision) and nothing else, so returning to a walk whose
cursor did not move gives the same token as before (ABA: `open_one` elsewhere or `to_review`, then `goto` to the place
the working list's cursor already holds, gives the list's old token, and `focus_heard` still matches: the same task, heard
before). A turn in flight on that token then passes the guard unless a press was counted meanwhile, so every route that
moves the focus must ALSO count a press (`session.pressed`: Task 10's rule), and then that turn is dropped `pressed`. An UNDECIDE (a take-back through `walk.decide`,
the option `undecide`) puts its item in front: taken back on an item that is not the focus, the focus MOVES to that item
and `cursor_rev` rises, so the token changes, a turn in flight that named the old token is dropped `moved` by the guard,
and that item's line must be heard before a spoken change acts on it; taken back on the item already in focus, the cursor
stays where it was and the token with it (the same task, heard as it was).

What the session row keeps (`aloud_sessions`, Task 4's columns): `mode` (`review` | `assist`), `walk_id` (the current walk,
NULL in Review mode), `list_walk_id` (the WORKING list: the one whose places the owner heard), `pending_walk_id` (a new list
not yet heard: W8, a place still means the list before), `list_prev_walk_id` (the working list before the last one),
`focus_heard` (the token whose line was heard on the listening page), `focus_how` (HOWS) and `walks_open` (1 once the session
owns walks; 0 again when they are ended). In Review mode none of this is read: `focus_heard` is neither read nor written
while the current walk is Review's (design §5.3), and a session whose `walks_open` is 0 calls no function of `walk` for a
session walk (Review's path reads its walk only through `review_pass`).

The reads (`current`, `task_id`, `read_out`) only read, and work on `PRAGMA query_only = ON`. Every write runs inside a write
the caller began (`db.begin_write`, on a connection of the caller's own): it begins, commits and rolls back nothing, and
refuses (ValueError) when no transaction is open. `open_one`, `begin_list` and `goto` refuse (ValueError: a caller's bug, a
route checks first) a session that does not exist, has ended, or started Review only (`assist_ok` 0)."""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import date

from .. import kinds  # noqa: F401  (registers every walk kind: review, list, one)
from .. import session_walks, tray, walk
from ..db import get_task, now_iso, rows

HOWS = ("view", "opened", "tap", "named", "model", "added", "choice")   # aloud_sessions.focus_how: how the focus came


def token(walk_row: dict) -> str:
    """The focus token of a walk row: its id and its cursor revision."""
    return f"{walk_row['id']}.{walk_row['cursor_rev']}"


def _session(conn: sqlite3.Connection, session_id) -> dict | None:
    r = rows(conn, "SELECT * FROM aloud_sessions WHERE id = ?", (session_id,))
    return r[0] if r else None


def _walk_row(conn: sqlite3.Connection, walk_id) -> dict | None:
    if walk_id is None:
        return None
    r = rows(conn, "SELECT * FROM walks WHERE id = ?", (walk_id,))
    return r[0] if r else None


def _ordered(conn: sqlite3.Connection, walk_id: int) -> list[str]:
    """A walk's keys in their stored order (`walk.snapshot`'s: pos, then key), so `n` is the same number everywhere."""
    return [i["key"] for i in sorted(walk.items(conn, walk_id), key=lambda x: (float(x["pos"]), x["key"]))]


def _merged_into(conn: sqlite3.Connection, task_id: int) -> int | None:
    r = conn.execute("SELECT dst FROM relations WHERE kind = 'same_as' AND removed_at IS NULL AND src = ? ORDER BY id DESC LIMIT 1",
                     (task_id,)).fetchone()
    return r[0] if r else None


def _in_write(w: sqlite3.Connection) -> None:
    if not w.in_transaction:
        raise ValueError("a focus write runs inside a write the caller began")


def _assist_session(w: sqlite3.Connection, session_id) -> dict:
    """The session a write may move the focus of: inside the caller's write; ValueError for none, an ended one, or one
    started Review only (assist_ok 0)."""
    _in_write(w)
    s = _session(w, session_id)
    if s is None or s["ended_at"]:
        raise ValueError("the focus belongs to a live session")
    if not s["assist_ok"]:
        raise ValueError("a session started for Review only has no focus")
    return s


# --- reading the focus -------------------------------------------------------------------------------------------

def current(conn: sqlite3.Connection, cfg: dict, today: date, session_id: int) -> dict | None:
    """{walk_id, kind, key, task_id, token, how, heard, n, pending} of the session's focus: the key in front of its current
    walk as the plan draws it (`walk.front_seen`), `n` its 1-based place in the walk's stored order (a `one`: 1), `heard`
    whether `focus_heard` is this token, `pending` whether the walk is the list not yet heard. None in Review mode, with no
    walks open, with nothing in front, or when the current walk has ended (a session's end ends them all). Reads only."""
    s = _session(conn, session_id)
    if s is None or s["ended_at"] or s["mode"] != "assist" or not s["walks_open"] or s["walk_id"] is None:
        return None                                      # an ended session has no focus (walks a failed end left open neither)
    r = _walk_row(conn, s["walk_id"])
    if r is None or r["ended_at"]:
        return None
    keys = _ordered(conn, r["id"])
    key = walk.front_seen(conn, cfg, today, r["id"])
    if key not in keys:                                  # end, empty, a checkpoint, none: nothing in focus
        return None
    tok = token(r)
    return {"walk_id": r["id"], "kind": r["kind"], "key": key, "task_id": walk._task_id(key), "token": tok,
            "how": s["focus_how"], "heard": s["focus_heard"] == tok, "n": keys.index(key) + 1,
            "pending": s["pending_walk_id"] == r["id"]}


def task_id(conn: sqlite3.Connection, cfg: dict, today: date, session_id: int) -> int | None:
    """The task in focus, or None. Reads only."""
    c = current(conn, cfg, today, session_id)
    return c["task_id"] if c else None


def read_out(conn: sqlite3.Connection, cfg: dict, today: date, session_id: int, task_id: int) -> bool:
    """Assist mode's "read out": the focus is that task and its line was heard (`focus_heard` is the focus token). False in
    Review mode (Review's rule is `review_pass.said_by`, design §5.3). Reads only."""
    c = current(conn, cfg, today, session_id)
    return bool(c and type(task_id) is int and c["task_id"] == task_id and c["heard"])


# --- moving the focus ----------------------------------------------------------------------------------------------

def _set(w: sqlite3.Connection, session_id: int, **cols) -> None:
    w.execute(f"UPDATE aloud_sessions SET {', '.join(f'{c} = ?' for c in cols)} WHERE id = ?", (*cols.values(), session_id))


def _end_one(w: sqlite3.Connection, session_id: int) -> None:
    one = walk.live(w, "one", session_id=session_id)
    if one is not None:
        walk.end(w, one["id"], "replaced", kind="one")


def _begin_one(w: sqlite3.Connection, cfg: dict, today: date, session_id: int, tid: int, how: str, by: str,
               parent_id: int | None = None) -> dict:
    """A walk of one on `t:<tid>` (the session's live `one` ends `replaced` inside `walk.begin`), made current. Nothing of
    another walk is copied (no drivers, no own record): `parent_id` only names where it came from."""
    _set(w, session_id, walks_open=1)                    # before the walk: a walk is never live on a session with walks_open 0
    r, _ = walk.begin(w, cfg, today, "one", by=by, session_id=session_id, keys=[f"t:{tid}"], parent_id=parent_id)
    _set(w, session_id, walk_id=r["id"], focus_how=how, mode="assist")
    return r


def open_one(w: sqlite3.Connection, cfg: dict, today: date, session_id: int, task_id: int, *, how: str, by: str) -> dict:
    """A task brought into focus by itself (a tap, an opened task, a name, the model, an add, a choice): a walk of one on it
    becomes current, the session's live `one` ending `replaced`; `focus_how` is `how`, `mode` 'assist', `walks_open` 1. A
    closed task may be focused (it keeps its place, as in a list). {status, walk_id, key, token, into}: status "ok"; "none"
    (nothing written) for a task that does not exist; "merged" (nothing written, `into` the task it went into) for one
    merged away. ValueError for a `how` not in HOWS and for a session `_assist_session` refuses."""
    if how not in HOWS:
        raise ValueError(f"unknown how {str(how)[:20]!r}")
    _assist_session(w, session_id)
    out = {"status": "none", "walk_id": None, "key": None, "token": None, "into": None}
    t = get_task(w, task_id) if type(task_id) is int else None
    if t is None:
        return out
    into = _merged_into(w, task_id) if t.get("status") != "open" else None
    if into is not None:
        return dict(out, status="merged", into=into)
    r = _begin_one(w, cfg, today, session_id, task_id, how, by)
    return dict(out, status="ok", walk_id=r["id"], key=f"t:{task_id}", token=token(r))


def _stored_view(result: dict, keys: list[str], cut: int, tray_rev: int) -> dict:
    """What a list keeps of its view (`walks.view_json`): the view's answer as `views.run` gave it, for `views.say_page`,
    without its rows and names (read again when said), its keys and parts as the walk holds them, `cut` counting the keys
    the walk could not hold too, and the tray's revision the view was built on."""
    keep = set(keys)
    seen: set[str] = set()
    parts = []
    for p in result.get("parts") or []:
        ks = []
        for k in (p.get("keys") or []) if isinstance(p, dict) else []:
            if k in keep and k not in seen:
                seen.add(k)
                ks.append(k)
        parts.append(dict(p, keys=ks))
    view = {k: v for k, v in result.items() if k not in ("rows", "names", "keys", "parts")}
    base = result.get("cut") if type(result.get("cut")) is int else 0
    view.update(keys=list(keys), parts=parts, cut=base + cut, tray_rev=tray_rev)
    return view


def begin_list(w: sqlite3.Connection, cfg: dict, today: date, session_id: int, result: dict, *, by: str) -> dict | None:
    """A view's answer as a new list (design §5.3): None and nothing written when it holds no task key (`t:<id>`). Else
    the keys, each once in the order given and at most walk.MAX_ITEMS (the first ones kept, the rest counted in the stored
    view's `cut`), as a `list` walk (the session's live list, a pending one or the working one, ends `replaced`; its places
    still resolve, `goto`), its view stored (`_stored_view`: `tray_rev` the view's, else the tray's now); the session's live
    `one` ends `replaced`; the new list is current (its first task the focus, `focus_how` 'view') and PENDING
    (`pending_walk_id`) until its first page is heard (`heard`); the working list stays. `mode` 'assist', `walks_open` 1.
    A key whose task does not exist is left out (one statement for all the keys) and counted in the stored view's and the
    answer's `missing`; a view left with none is the empty view. {walk_id, key, token, count, cut, missing}. ValueError for
    a session `_assist_session` refuses."""
    keys = list(dict.fromkeys(k for k in ((result or {}).get("keys") or []) if isinstance(k, str) and walk._task_id(k) is not None))
    if not keys:
        return None
    have = {r[0] for r in w.execute("SELECT id FROM tasks WHERE id IN (SELECT value FROM json_each(?))",
                                    (json.dumps([walk._task_id(k) for k in keys]),))}
    missing = sum(1 for k in keys if walk._task_id(k) not in have)
    keys = [k for k in keys if walk._task_id(k) in have]
    if not keys:
        return None
    _assist_session(w, session_id)
    cut = max(0, len(keys) - walk.MAX_ITEMS)
    keys = keys[:walk.MAX_ITEMS]
    rev = result.get("tray_rev") if type(result.get("tray_rev")) is int else tray.rev(w)
    _set(w, session_id, walks_open=1)
    r, _ = walk.begin(w, cfg, today, "list", by=by, session_id=session_id, keys=keys,
                      view=dict(_stored_view(result, keys, cut, rev), missing=missing))
    _end_one(w, session_id)
    _set(w, session_id, walk_id=r["id"], pending_walk_id=r["id"], focus_how="view", mode="assist")
    return {"walk_id": r["id"], "key": keys[0], "token": token(r), "count": len(keys), "cut": cut, "missing": missing}


def goto(w: sqlite3.Connection, cfg: dict, today: date, session_id: int, n: int, *, by: str) -> dict:
    """"The n-th one" (1-based, the stored order's numbers, which never move: W3, W8), resolved by Python against the list
    the owner heard: the WORKING list, or, while a new list is pending, still the working one (the list before), never the
    pending one. {status, key, name, into}: "none" (no list, or no such place) and nothing written; "closed" (its task is
    not open, or does not exist) and "merged" (`into` the task it went into) with its key and name, nothing brought into
    focus; "ok": on a live working list with nothing pending, its cursor moves there (`walk.move` goto) and it becomes
    current again (the live `one` ends `replaced`); else (a list pending, or the working list ended) the task becomes a walk
    of one (`parent_id` that list; nothing else of it copied). `focus_how` 'view'. The returned words hold no task number
    (`name` is the task's own). ValueError for a session `_assist_session` refuses or an `n` that is not an int."""
    s = _assist_session(w, session_id)
    if type(n) is not int:
        raise ValueError("a place is a whole number")
    none = {"status": "none", "key": None, "name": None, "into": None}
    src = _walk_row(w, s["list_walk_id"])
    if src is None:
        return none
    keys = _ordered(w, src["id"])
    if not 1 <= n <= len(keys):
        return none
    key = keys[n - 1]
    tid = walk._task_id(key)
    t = get_task(w, tid) if tid is not None else None
    if t is None:
        return dict(none, status="closed", key=key)
    if t.get("status") != "open":
        into = _merged_into(w, tid)
        return dict(none, status="merged" if into is not None else "closed", key=key, name=t.get("name"), into=into)
    if s["pending_walk_id"] is None and not src["ended_at"]:
        walk.move(w, cfg, today, src["id"], "goto", key=key, by=by)
        _end_one(w, session_id)
        _set(w, session_id, walk_id=src["id"], focus_how="view", mode="assist")
    else:
        _begin_one(w, cfg, today, session_id, tid, "view", by, parent_id=src["id"])
    return dict(none, status="ok", key=key, name=t.get("name"))


# --- stepping through the working list (the assistant, stage 3, design §5.5's Walk rows; Planner's calls 4, 5, 8) ----------

STEP_MOVES = ("next", "back", "continue", "first")      # what `walk_move` takes (the engine's moves of a stepping list, less goto / end)


def _stepping(r: dict | None) -> bool:
    return r is not None and r["kind"] == "list" and not r["ended_at"] and bool(r["stepping"])


def _make_current(w: sqlite3.Connection, session_id: int, walk_id: int) -> None:
    """The working list current again (a tapped task between does not end the stepping: Planner's call 5): the live `one`
    ends `replaced`, `focus_how` 'view', `mode` 'assist'."""
    _end_one(w, session_id)
    _set(w, session_id, walk_id=walk_id, focus_how="view", mode="assist")


def _where(w: sqlite3.Connection, cfg: dict, today: date, walk_id: int) -> dict:
    """{state, key, token, looked, left} of a list as it stands inside the write: `key` the task in front (None at a
    checkpoint or the end), `left` its undecided items."""
    r = _walk_row(w, walk_id)
    _, P = walk.read(w, cfg, today, r)
    state = P.state if P.state in ("item", "checkpoint", "end") else "end"
    return {"state": state, "key": P.cursor if state == "item" else None, "token": token(r), "looked": r["looked"],
            "left": len(P.undecided())}


def stepping_list(conn: sqlite3.Connection, session_id: int) -> dict | None:
    """The session's working list when it is live and stepping (whatever the current walk), as its walks row; else None.
    Reads only."""
    s = _session(conn, session_id)
    if s is None or s["ended_at"]:
        return None
    r = _walk_row(conn, s["list_walk_id"])
    return r if _stepping(r) else None


def step_list(w: sqlite3.Connection, cfg: dict, today: date, session_id: int, *, by: str) -> dict:
    """"Step through them" (Planner's call 4): the WORKING list (the one he heard, `list_walk_id`, live) starts stepping
    (`walk.step`: from its first undecided item, from the top whatever was in front) and becomes current (the live `one`
    ends `replaced`, `focus_how` 'view'). {status, walk_id, key, token, left, total}: "ok" with the first undecided task in
    front; "end" with none undecided (nothing in front); "none" and nothing written with no live working list (a list
    pending is not the working one: W8). Raises what `walk.step` raises (Ended, NoWalk, Stale: the caller rolls back).
    ValueError for a session `_assist_session` refuses. Inside the caller's write."""
    s = _assist_session(w, session_id)
    out = {"status": "none", "walk_id": None, "key": None, "token": None, "left": 0, "total": 0}
    src = _walk_row(w, s["list_walk_id"])
    if src is None or src["kind"] != "list" or src["ended_at"]:
        return out
    st = walk.step(w, cfg, today, src["id"], by=by, kind="list")
    _make_current(w, session_id, src["id"])
    r = _walk_row(w, src["id"])
    item = st["state"] == "item"
    return dict(out, status="ok" if item else "end", walk_id=src["id"], key=st["cursor_key"] if item else None, token=token(r),
                left=st["left"], total=st["total"])


def walk_move(w: sqlite3.Connection, cfg: dict, today: date, session_id: int, to: str, *, by: str) -> dict:
    """A move ("next", "back", "continue", "first") on the STEPPING working list from its own cursor, read inside this
    write (the caller's guard has held the turn to the focus it named first), whatever the current walk (Planner's call 5).
    {status, state, walk_id, key, token, came_round, left, looked}: "ok" with a task in front, "checkpoint" (Review's Items per
    sitting reached: nothing in front, "keep going" goes on), "end" (nothing undecided left); after any of these the list is
    current again (`focus_how` 'view'). "first" (back at the first) and "moved" (the cursor was not where it was read: never
    from this function's own read) move nothing and leave the session as it was; "not_stepping" with no live stepping
    working list, nothing written. ValueError for a move not in STEP_MOVES and for a session `_assist_session` refuses.
    Raises what `walk.move` raises (NoWalk, Ended, Refused). Inside the caller's write."""
    if to not in STEP_MOVES:
        raise ValueError(f"unknown move {str(to)[:20]!r}")
    s = _assist_session(w, session_id)
    out = {"status": "not_stepping", "walk_id": None, "key": None, "token": None, "came_round": False, "left": None, "looked": None}
    src = _walk_row(w, s["list_walk_id"])
    if not _stepping(src):
        return out
    _, P = walk.read(w, cfg, today, src)
    mv = walk.move(w, cfg, today, src["id"], to, from_key=P.cursor, by=by, kind="list")
    if not mv.get("moved"):
        return dict(out, status="first" if mv.get("why") == "first" else "moved", walk_id=src["id"])
    _make_current(w, session_id, src["id"])
    at = _where(w, cfg, today, src["id"])
    return dict(out, status="ok" if at["state"] == "item" else at["state"], state=at["state"], walk_id=src["id"], key=at["key"],
                token=at["token"], came_round=bool(mv.get("came_round")), left=at["left"], looked=at["looked"])


def heard(w: sqlite3.Connection, session_id: int, token_: str, *, keys=()) -> bool:
    """The listening page heard a line (the focus's, or a list's first page): `token_` is what it was told it was saying.
    When it is the CURRENT focus token (the session's current walk, live, at that cursor revision, in Assist mode)
    `focus_heard` becomes it; when it names the PENDING list at its revision, that list becomes the working list
    (`list_prev_walk_id` the old working one, `pending_walk_id` NULL), whether or not it is still current (a place said
    meanwhile made a `one`). Either way `keys` (the rows the page read out) are marked read on that walk
    (`walk.mark_read`); a key the walk does not hold is dropped silently (no error, nothing marked for it), and the pending
    list is promoted on its token alone, whatever `keys` holds (Task 7 and the heard route check the keys against the
    page that was said, if they need to). True when either happened; False, nothing written, for a stale token (the cursor moved since, the
    walk ended), another session's walk, a session that is not live or has no walks open (a Review-only session: nothing
    read). Inside the caller's write."""
    _in_write(w)
    s = _session(w, session_id)
    if s is None or s["ended_at"] or not s["walks_open"] or not isinstance(token_, str):
        return False
    wid = token_.split(".", 1)[0]
    r = _walk_row(w, int(wid)) if wid.isdigit() and len(wid) <= 18 else None
    if r is None or r["session_id"] != session_id or r["ended_at"] or token(r) != token_:
        return False
    did = False
    if s["walk_id"] == r["id"] and s["mode"] == "assist":
        _set(w, session_id, focus_heard=token_)
        did = True
    if s["pending_walk_id"] == r["id"]:
        _set(w, session_id, list_prev_walk_id=s["list_walk_id"], list_walk_id=r["id"], pending_walk_id=None)
        did = True
    if did and keys:
        walk.mark_read(w, r["id"], keys)
    return did


def to_review(w: sqlite3.Connection, session_id: int) -> None:
    """"Back to review": `mode` 'review', the live `one` ended `replaced`, `walk_id` NULL; the working list (and a pending
    one) kept, live, for when the owner comes back. A question standing on the session (an Assist change asked, an Assist
    Apply asked, a choice) goes with the mode, and the session's confirm token with it, in this same write (Task 10, item
    5a): a Review "yes" must never answer an Assist question, nor apply the tray with Review's cause and review the day.
    ValueError, nothing written, for a session `_assist_session` refuses (none, ended, Review-only). Inside the caller's
    write."""
    from . import session                                # a call-time import: session imports this module
    s = _assist_session(w, session_id)
    if s["walks_open"]:
        _end_one(w, session_id)
    _set(w, session_id, mode="review", walk_id=None, question_json=None)
    w.execute("DELETE FROM settings WHERE key = ?", (session.CONFIRM_KEY,))


def end_walks(w: sqlite3.Connection, session_id: int, why: str = "session_ended") -> int:
    """The end of a session's walks, in the same transaction as the session's end: when its `walks_open` is 1, every live
    walk of it ends `why` (`walk.end_session`) and `walks_open` becomes 0; how many ended. A session with `walks_open` 0 (a
    Review-only one, or one ended already) calls no function of `walk` and writes nothing: 0. Idempotent. Inside the
    caller's write."""
    _in_write(w)
    r = w.execute("SELECT walks_open FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone()
    if r is None or not r[0]:
        return 0
    n = walk.end_session(w, session_id, why)
    _set(w, session_id, walks_open=0)
    return n


def after_apply(conn: sqlite3.Connection, decided, batch_id, *, cfg: dict, today: date) -> None:
    """`tray._after_apply`'s follow-up for the session walks: every live walk of BOTH session kinds (`session_walks.KINDS`)
    told of the batch (`walk.after_apply`: their decided items get it, and their own records, an ended walk's of a session
    still walking too). Called by the tray only when some session has `walks_open` 1, inside its own savepoint."""
    walk.after_apply(conn, decided, batch_id, cfg=cfg, today=today, kinds=session_walks.KINDS)


# --- what the session's model was handed (the assistant, stage 2, design §5.6, §5.7; W4) --------------------------------
# `mcp_server`'s wrapper writes these after every tool an aloud session's Claude process calls and before the model sees
# the result, in one short write of its own; `assistant_focus` takes only an id this table holds for the session.

READ_KINDS = ("mail", "slack", "discord", "recording", "calendar", "task", "view", "source", "finding", "handoff")   # assistant_read.kind
                                     # (source, finding: stage 4; handoff, a hand-off's report: stage 5)
RUNS_CAP = 4000                      # handoff_brief.RUNS_PER_ROW: the run hashes one read keeps
SEEN_CAP = 200                       # the most task ids one tool result records (the first ones, in the result's order)
HOW_CAP = 60                         # assistant_seen.how: "tool:<name>"
LABEL_CAP = 120
REF_CAP = 200


def seen(w: sqlite3.Connection, session_id: int, ids, *, how: str) -> None:
    """The task ids a tool handed the session's model (`assistant_seen`), one row per (session, id): an id seen before keeps
    its first row (how and when it was first handed), so the table grows by the distinct ids of a session and no more.
    `ids`: ints (anything else is passed over), at most SEEN_CAP taken, in the order given. Inside the caller's write; no
    commit. ValueError for a session id or a `how` that is not one."""
    _in_write(w)
    if type(session_id) is not int:
        raise ValueError("a session id is a whole number")
    if not isinstance(how, str) or not how:
        raise ValueError("how is the tool that handed the ids")
    keep = list(dict.fromkeys(i for i in (ids or ()) if type(i) is int and 0 < i < 10 ** 18))[:SEEN_CAP]
    if not keep:
        return
    w.execute("INSERT INTO assistant_seen (session_id, task_id, how, at) SELECT ?, value, ?, ? FROM json_each(?) WHERE 1 "
              "ON CONFLICT (session_id, task_id) DO NOTHING", (session_id, how[:HOW_CAP], now_iso(), json.dumps(keep)))


def read(w: sqlite3.Connection, session_id: int, seq, *, kind: str, label: str, ref: str | None, runs=None) -> None:
    """Text others wrote that a tool handed the session's model (`assistant_read`): one row, a kind (READ_KINDS), a label in
    Python's words and a ref (what was read, at most REF_CAP characters), for the Claude turn `seq` (None: none open), and
    (stage 5) `runs`, the hashes of the text's eight-word runs (`handoff_brief.runs`: never the text itself), at most
    RUNS_CAP, for a hand-off's copied-line flag. The same (seq, kind, label, ref) read twice in a turn is one row. Inside the
    caller's write; no commit. ValueError for a kind not in READ_KINDS or a label that is not text."""
    _in_write(w)
    if type(session_id) is not int:
        raise ValueError("a session id is a whole number")
    if kind not in READ_KINDS:
        raise ValueError(f"unknown kind {str(kind)[:20]!r}")
    if not isinstance(label, str) or not label:
        raise ValueError("a label is text")
    seq = seq if type(seq) is int else None
    ref = str(ref)[:REF_CAP] if ref is not None else None
    label = label[:LABEL_CAP]
    if w.execute("SELECT 1 FROM assistant_read WHERE session_id = ? AND seq IS ? AND kind = ? AND label = ? AND ref IS ? LIMIT 1",
                 (session_id, seq, kind, label, ref)).fetchone():
        return
    hashes = [h for h in (runs or ()) if isinstance(h, str) and re.fullmatch(r"[0-9a-f]{16}", h)][:RUNS_CAP]
    w.execute("INSERT INTO assistant_read (session_id, seq, kind, label, ref, at, runs_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
              (session_id, seq, kind, label, ref, now_iso(), json.dumps(hashes) if hashes else None))


def seen_of(conn: sqlite3.Connection, session_id: int, ids) -> set[int]:
    """Which of `ids` the server handed this session's model (`assistant_seen`). Reads only."""
    ks = [i for i in (ids or ()) if type(i) is int]
    if type(session_id) is not int or not ks:
        return set()
    return {r[0] for r in conn.execute("SELECT task_id FROM assistant_seen WHERE session_id = ? AND task_id IN (SELECT value FROM json_each(?))",
                                       (session_id, json.dumps(ks)))}
