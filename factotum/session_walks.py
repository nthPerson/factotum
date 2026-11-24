"""The two walks a voice session owns (the assistant, stage 2, design §5.2): `list`, the tasks of an answer in the order
they were said ("what's due this week": "the second one" is the task read second), and `one`, a single task in focus
(a tapped task, an opened one, one named). Both are kinds of the walk engine (`factotum/walk.py`), registered here at
import (every entry point imports `factotum/kinds.py`, which imports this module).

Neither kind has arrivals, groups, an offered stamp or a day: the keys given at the begin are the walk, in that order,
for its whole life, and a new walk's first key is in front whatever its state (`first_in_front`). A list can step (stage
3, `walk.step`): then it moves as Review's pass does, with Review's "Items per sitting" as its checkpoint; a one never
steps. Their states read the one tray like Review: a task decided in the tray is decided in every walk that holds it
(design §5.2).
An item is `decided` when a tray row decides it, or when an Apply made while this walk lived applied a decision of it
(its `done_batch_id`, written by `walk.after_apply`, names a batch not undone), whoever staged that decision (the list,
Review, Today's Done on another device: one tray), so a task set for Later in a list stays decided after the Apply and
reads undecided again after an Undo of it; but a task such an Apply CLOSED that is open again (reopened by a direct
batch) needs a decision again and is not. `closed` when its task does not exist or is not open and no such Apply
closed it: a close outside the tray (a recording, a sweep, a direct batch, anything before the list existed); it keeps
its place and its number. Else `passed` or `waiting` from its own row.

Each walk keeps a record of its own doing (the column `walks.own_json`, through the kinds' `own` hook: the task fields a
staged row writes), and `walk.snapshot`'s `changed` leaves out the own doing of every walk of the session, live or ended
(Ruling 6), so it never reports the owner's own pin, Long-term or decision made in this list or through a `one` of the
same session as "changed since".

Only Review reviews (Owner, D15): a decision here goes through `review_decide` with `reviews=False` (a Later sets only
`snoozed_until`, no evidence is judged, Keep and Review's answers are refused) and never moves the cursor (the focus
stays on the task he just changed). `reopen` (a closed task found) and `undecide` on a closed task stage here, through
the same tray. A conversation's proposal decides only on Review: refused."""
from __future__ import annotations

import json
import sqlite3
from datetime import date

from . import batches, review_decide, review_pass, tray, walk
from .db import get_task

KINDS = ("list", "one")
OFFERS = ("done", "drop", "later", "reopen", "pin", "unpin", "longterm", "not_longterm", "undecide")
ENDS = ("replaced", "finished", "session_ended")
DRIVERS = ("aloud", "page")

Refused = review_decide.Refused
Gone = review_decide.Gone

# Every fixed word these walks give a person (the forbidden-words test reads them all; each comes back unchanged from
# review_mcp.speakable). The first six are the engine's WORDS_NEEDED.
WORDS = {
    "not_found": "That list or task is not here any more.",
    "ended": "That has ended: ask again.",
    "no_item": "That task is not one of these.",
    "moved_meanwhile": "That moved meanwhile: ask again.",
    "no_move": "That move is not offered here.",
    "no_decisions": "Nothing can be decided here.",
    "not_offered": "That is not offered here.",
    "not_closed": "That task is open already.",
    "gone": "That task is not there any more.",
    "no_chat": "A suggestion from a conversation is answered on its own card.",
    "closed": "That task is closed: reopen it first.",
    "merged": "That task was merged into another one.",
    "nothing_staged": "Nothing is decided on that task to take back.",
    "reopened": "reopened",                       # the tray row's label: the page's own word for a staged reopen
}

# An option of these walks as the rule's option and the arguments it adds: Pin and Long-term are set, never toggled.
_AS_RULE = {"pin": ("pin", {"on": True}), "unpin": ("pin", {"on": False}),
            "longterm": ("longterm", {"on": True}), "not_longterm": ("longterm", {"on": False})}

# A live batch that CLOSED the task (its status changed to a closed one) while the task is open now: reopened since.
_CLOSES = "('\"done\"', '\"dropped\"', '\"faded\"', '\"lapsed\"')"
_SOURCE_SQL = ("SELECT i.key AS w_key, b.id AS w_live, b.applied_at AS w_applied,"
               " CASE WHEN b.id IS NOT NULL AND t.status = 'open' THEN EXISTS (SELECT 1 FROM changes c WHERE c.batch_id = b.id"
               f" AND c.task_id = t.id AND c.field = 'status' AND c.new IN {_CLOSES}) ELSE 0 END AS w_reopened, t.* FROM walk_items i"
               " LEFT JOIN tasks t ON t.id = CAST(substr(i.key, 3) AS INTEGER) AND i.key = 't:' || t.id"
               " LEFT JOIN batches b ON b.id = i.done_batch_id AND b.undone_at IS NULL AND b.applied_at IS NOT NULL"
               " WHERE i.walk_id = ? ORDER BY i.pos, i.key")


def source(conn: sqlite3.Connection, cfg: dict, today: date, row: dict) -> dict:
    """{"tasks": [{key, task, applied, applied_at}], "cards": []}: the walk's stored keys with their tasks, open or not,
    in ONE statement whatever the number of keys (each task found by its id, the rowid, from the key; a key that is not
    `t:<id>` as written, or whose task does not exist, has no entry and reads `closed`). `applied`: the item's
    `done_batch_id` names a batch that was applied and not undone (`applied_at` its stamp), unless that batch closed the
    task and the task is open now (reopened since: `w_reopened`, asked only of an open task with a live batch). Reads
    only."""
    cur = conn.execute(_SOURCE_SQL, (row["id"],))
    names = [d[0] for d in cur.description]
    out = []
    for r in cur.fetchall():
        task = dict(zip(names[4:], r[4:]))
        if task.get("id") is None:
            continue
        out.append({"key": r[0], "task": task, "applied": r[1] is not None and not r[3], "applied_at": r[2]})
    return {"tasks": out, "cards": []}


def state(key: str, stored: dict | None, entry: dict | None, deciding: dict, keys: set, evs: set) -> str:
    """decided (a tray row decides it, or an Apply made while this walk lived applied a decision of it: `applied`),
    closed (no task, or its task is not open and no such Apply closed it), else passed (Next left it: stage 3) or
    waiting."""
    if key in deciding:
        return "decided"
    if entry is None:
        return "closed"
    if entry.get("applied"):
        return "decided"
    if (entry.get("task") or {}).get("status") != "open":
        return "closed"
    return "passed" if stored and stored.get("passes") else "waiting"


def writes(conn: sqlite3.Connection, entry: dict) -> dict[str, str | None]:
    """What a tray entry this walk staged writes when applied (the kinds' `own` hook): {task field: the value it writes,
    as a changes row stores it (JSON), or None where the value is the Apply's own (a completion's date and who closed it,
    a Pin's next rank)}. The batch's own reading of the op (`batches._resolve`, its date unused), a note's `context`, a
    due's companions. {} for an entry it cannot read."""
    op = entry.get("op") if isinstance(entry, dict) else None
    f = entry.get("fields") if isinstance(entry, dict) and isinstance(entry.get("fields"), dict) else {}
    if op == "add_note":
        return {"context": None}
    try:
        got = batches._resolve(conn, {"op": op, "fields": dict(f)}, date.min, "walk")
    except (ValueError, TypeError):
        return {}
    out = {k: None if k in ("completed_at", "closed_by") or (k == "top_rank" and op == "pin_top") else json.dumps(v)
           for k, v in got.items()}
    if "due" in out:
        out.update(hard=None, due_is_datetime=None)
    return out


def _decisions(conn: sqlite3.Connection, key: str) -> list[str]:
    return [k for k, _, m in tray.read(conn)["entries"] if m.get("decides") == key]


def _reopen(conn: sqlite3.Connection, key: str, tid: int, task: dict, origin: str, device: str | None) -> dict:
    """A closed task staged reopened, under its bare id (the page's row: it decides the task), replacing an earlier
    decision of it."""
    if task.get("status") == "open":
        raise Refused(WORDS["not_closed"])
    old = [k for k, _, m in tray.read(conn)["entries"] if m.get("decides") == key and k != str(tid)]
    ops = [{"del": k} for k in old] + [{"put": str(tid), "entry": {"task_id": tid, "op": "reopen", "fields": {}, "label": WORDS["reopened"]},
                                        "decides": key}]
    tray.write(conn, ops, origin, device)
    return {"keys": [str(tid)], "removed": old, "said": ""}


def stage(conn: sqlite3.Connection, cfg: dict, today: date, P: walk.Plan, key: str, option, args: dict | None, *,
          from_chat: dict | None = None, origin: str, device: str | None = None) -> tuple[dict, str]:
    """One option of OFFERS on an item this walk holds, into the tray (inside the engine's write, so no commit and no
    lock of its own): `reopen` on a closed task, `undecide` on any item (the rule's undecide: the rows deciding it go),
    the rest through `review_decide.stage(..., reviews=False)`, which refuses a closed task (Gone). Answers ({keys,
    removed, said}, the option). Raises Refused (not offered, not held, from a conversation, reopen of an open task, an
    undecide with no decision staged on the item, so `walk.decide` writes nothing and moves nothing), Gone (no task;
    a closed or merged task for anything but reopen and undecide, in WORDS with no task number) and the tray's
    ValueError."""
    if from_chat is not None:
        raise Refused(WORDS["no_chat"])
    if not isinstance(option, str) or option not in OFFERS:
        raise Refused(WORDS["not_offered"])
    if not isinstance(key, str) or key not in P.pos:
        raise Refused(WORDS["no_item"])
    tid = walk._task_id(key)
    task = get_task(conn, tid) if tid is not None else None
    if task is None:
        raise Gone(WORDS["gone"])
    args = dict(args or {})
    if option == "reopen":
        return _reopen(conn, key, tid, task, origin, device), option
    if option == "undecide" and not _decisions(conn, key):         # "undo that" with no decision staged: nothing moves
        raise Refused(WORDS["nothing_staged"])
    if option != "undecide" and task.get("status") != "open":       # the rule's Gone, in words with no task number
        merged = conn.execute("SELECT 1 FROM relations WHERE kind = 'same_as' AND removed_at IS NULL AND src = ? LIMIT 1", (tid,)).fetchone()
        raise Gone(WORDS["merged" if merged else "closed"])
    if option == "undecide" and task.get("status") != "open":       # the rule loads open tasks only: its undecide on the task as it is
        p = review_decide.plan(conn, cfg, {"key": key, "task": task}, "undecide", {}, tray.read(conn), today, reviews=False)
        if p.dels:
            tray.write(conn, [{"del": k} for k in p.dels], origin, device)
        return {"keys": [], "removed": list(p.dels), "said": p.said}, option
    name, extra = _AS_RULE.get(option, (option, {}))
    return review_decide.stage(conn, cfg, key, name, dict(args, **extra), today, origin=origin, device=device,
                               reviews=False), option


def _kind(name: str, moves, **more) -> walk.Kind:
    return walk.Kind(name=name, shared=False, day_bound=False, arrivals=False, ends=ENDS, drivers=DRIVERS, words=WORDS,
                     source=lambda conn, cfg, today, row: source(conn, cfg, today, row),
                     state=lambda key, stored, entry, deciding, keys, evs: state(key, stored, entry, deciding, keys, evs),
                     stage=lambda *a, **k: stage(*a, **k),
                     moves=moves, undecide="undecide", first_in_front=True,
                     own=lambda conn, entry: writes(conn, entry), **more)


STEP_MOVES = ("next", "back", "first", "continue")


def _stepping(row: dict) -> bool:
    return bool((row or {}).get("stepping"))


# A list moves only by place ("the second one") and ends until it is asked to step (`walk.step`, stage 3: "step through
# them"); then it takes next, back, first and continue too, a decision on the item in front moves on (`steps_when`), and
# Review's "Items per sitting" is its checkpoint (`cap`, reached only on a forward move, so only while it steps).
LIST = walk.register(_kind("list", lambda row: ("goto", "end") + (STEP_MOVES if _stepping(row) else ()),
                           steps_when=lambda row: _stepping(row), cap=lambda cfg: review_pass._cap(cfg)))
# A walk of one never moves: a new focus is a new walk; it ends. It never steps.
ONE = walk.register(_kind("one", lambda row: ("end",)))
