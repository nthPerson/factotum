"""The two walks a voice session owns (the assistant, stage 2, design §5.2): `list`, the tasks of an answer in the order
they were said ("what's due this week": "the second one" is the task read second), and `one`, a single task in focus
(a tapped task, an opened one, one named). Both are kinds of the walk engine (`factotum/walk.py`), registered here at
import (every entry point imports `factotum/kinds.py`, which imports this module).

Neither kind has arrivals, groups, a checkpoint, an offered stamp or a day: the keys given at the begin are the walk, in
that order, for its whole life, and a new walk's first key is in front whatever its state (`first_in_front`). Their
states read the one tray like Review: a task decided in the tray is decided in every walk that holds it (design §5.2).
An item is `decided` when a tray row decides it or this walk's Apply did (its `done_batch_id` names a batch not undone,
so a task set for Later in a list stays decided after the Apply, and reads undecided again after an Undo of it);
`closed` when its task is not open (or does not exist) and this walk did not close it: it keeps its place and its
number; else `passed` or `waiting` from its own row.

Only Review reviews (Owner, D15): a decision here goes through `review_decide` with `reviews=False` (a Later sets only
`snoozed_until`, no evidence is judged, Keep and Review's answers are refused) and never moves the cursor (the focus
stays on the task he just changed). `reopen` (a closed task found) and `undecide` on a closed task stage here, through
the same tray. A conversation's proposal decides only on Review: refused."""
from __future__ import annotations

import sqlite3
from datetime import date

from . import review_decide, tray, walk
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
    "reopened": "reopened",                       # the tray row's label: the page's own word for a staged reopen
}

# An option of these walks as the rule's option and the arguments it adds: Pin and Long-term are set, never toggled.
_AS_RULE = {"pin": ("pin", {"on": True}), "unpin": ("pin", {"on": False}),
            "longterm": ("longterm", {"on": True}), "not_longterm": ("longterm", {"on": False})}

_SOURCE_SQL = ("SELECT i.key AS w_key, b.id AS w_live, b.applied_at AS w_applied, t.* FROM walk_items i"
               " LEFT JOIN tasks t ON t.id = CAST(substr(i.key, 3) AS INTEGER) AND i.key = 't:' || t.id"
               " LEFT JOIN batches b ON b.id = i.done_batch_id AND b.undone_at IS NULL AND b.applied_at IS NOT NULL"
               " WHERE i.walk_id = ? ORDER BY i.pos, i.key")


def source(conn: sqlite3.Connection, cfg: dict, today: date, row: dict) -> dict:
    """{"tasks": [{key, task, applied, applied_at}], "cards": []}: the walk's stored keys with their tasks, open or not,
    in ONE statement whatever the number of keys (each task found by its id, the rowid, from the key; a key that is not
    `t:<id>` as written, or whose task does not exist, has no entry and reads `closed`). `applied`: the item's
    `done_batch_id` names a batch that was applied and not undone (`applied_at` its stamp). Reads only."""
    cur = conn.execute(_SOURCE_SQL, (row["id"],))
    names = [d[0] for d in cur.description]
    out = []
    for r in cur.fetchall():
        task = dict(zip(names[3:], r[3:]))
        if task.get("id") is None:
            continue
        out.append({"key": r[0], "task": task, "applied": r[1] is not None, "applied_at": r[2]})
    return {"tasks": out, "cards": []}


def state(key: str, stored: dict | None, entry: dict | None, deciding: dict, keys: set, evs: set) -> str:
    """decided (a tray row decides it, or this walk's Apply did and that batch is not undone), closed (no task, or its
    task is not open and this walk did not close it), else passed (Next left it: stage 3) or waiting."""
    if key in deciding:
        return "decided"
    if entry is None:
        return "closed"
    if entry.get("applied"):
        return "decided"
    if (entry.get("task") or {}).get("status") != "open":
        return "closed"
    return "passed" if stored and stored.get("passes") else "waiting"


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
    removed, said}, the option). Raises Refused (not offered, not held, from a conversation, reopen of an open task),
    Gone and the tray's ValueError."""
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
    if option == "undecide" and task.get("status") != "open":       # the rule loads open tasks only: its undecide on the task as it is
        p = review_decide.plan(conn, cfg, {"key": key, "task": task}, "undecide", {}, tray.read(conn), today, reviews=False)
        if p.dels:
            tray.write(conn, [{"del": k} for k in p.dels], origin, device)
        return {"keys": [], "removed": list(p.dels), "said": p.said}, option
    name, extra = _AS_RULE.get(option, (option, {}))
    return review_decide.stage(conn, cfg, key, name, dict(args, **extra), today, origin=origin, device=device,
                               reviews=False), option


def _kind(name: str, moves) -> walk.Kind:
    return walk.Kind(name=name, shared=False, day_bound=False, arrivals=False, ends=ENDS, drivers=DRIVERS, words=WORDS,
                     source=lambda conn, cfg, today, row: source(conn, cfg, today, row),
                     state=lambda key, stored, entry, deciding, keys, evs: state(key, stored, entry, deciding, keys, evs),
                     stage=lambda *a, **k: stage(*a, **k),
                     moves=moves, undecide="undecide", first_in_front=True)


# A list moves only by place ("the second one") and ends; stepping (stage 3) adds next, back, first and continue.
LIST = walk.register(_kind("list", lambda row: ("goto", "end")))
# A walk of one never moves: a new focus is a new walk; it ends.
ONE = walk.register(_kind("one", lambda row: ("end",)))
