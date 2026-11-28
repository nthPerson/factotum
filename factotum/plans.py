"""The planned day (stage 1, design 2026-11-28 §5): one optional day per task on which the owner means to work on it, kept in
`task_plans` beside the task (C1) and written only by `batches`' `plan` op (`_plan_write`) and its undo (`_undo_plan`). This
module reads only; it imports `db` and `definitions` and never `batches`.

A plan is live while the batch that wrote its row is not undone (an older build's undo marks the batch and leaves the row).
Only an OPEN task is read as planned (C8: a closed task keeps its row as a record, and a reopen brings it back). A row with a
live plan carries one more key, FIELD; a row without one carries no such key, so every reader of a database with no plans
answers exactly as before. Readers call these as module attributes (`plans.attach(...)`), so one monkeypatch reaches every
call. A plan is never read by `definitions.due_class`, by scoring, or by anything that says a date has passed: the word for a
passed plan is "planned earlier"."""
from __future__ import annotations

import json
import re
from datetime import date, timedelta

from . import definitions
from .db import rows

FIELD = "planned"                  # changes.field of the op, and the row key
SUFFIX = ":plan"                   # the tray key is f"{task_id}{SUFFIX}"
MAX_AHEAD = 366                    # days after today a plan may be
PAST = "A plan is for today or a later day."
FAR = "A plan is at most a year ahead."
SHAPE = "a plan's day is a date written YYYY-MM-DD, or null to clear it"
CLOSED = "Task-{tid} is {status}; a plan is for an open task"
WORDS = {"past": PAST, "far": FAR}                 # the page's PLAN_WORD.past / .far are held equal to these (Task 5)

_DAY_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
# The live day of the task `t` (a correlated subquery): its row, its batch not undone (no batch row reads as live).
_LIVE = ("SELECT p.day FROM task_plans p LEFT JOIN batches b ON b.id = p.batch_id "
         "WHERE p.task_id = {t} AND b.undone_at IS NULL")
_KEY = "__plan"


def problem(day, today: date) -> str | None:
    """Why `day` cannot be planned on `today` (C5), or None: SHAPE for anything that is not a `YYYY-MM-DD` string that
    `date.fromisoformat` reads (None included: a clear is the caller's to tell apart first), PAST before today, FAR more than
    MAX_AHEAD days after it."""
    if not isinstance(day, str) or not _DAY_RE.fullmatch(day):
        return SHAPE
    try:
        d = date.fromisoformat(day)
    except ValueError:
        return SHAPE
    if d < today:
        return PAST
    if d > today + timedelta(days=MAX_AHEAD):
        return FAR
    return None


def live_day(conn, task_id: int) -> str | None:
    """The task's live plan whatever its status (a merge and the op's own write read it), or None."""
    r = conn.execute(_LIVE.format(t="?"), (task_id,)).fetchone()
    return r[0] if r else None


def of(conn, ids=None) -> dict[int, str]:
    """{task id: day} of the live plans of OPEN tasks, `ids` (any iterable of ids) or every one. One SELECT."""
    sql = ("SELECT p.task_id, p.day FROM task_plans p JOIN tasks t ON t.id = p.task_id LEFT JOIN batches b ON b.id = p.batch_id "
           "WHERE t.status = 'open' AND b.undone_at IS NULL")
    args: tuple = ()
    if ids is not None:
        sql += " AND p.task_id IN (SELECT value FROM json_each(?))"
        args = (json.dumps(sorted({int(i) for i in ids})),)
    return {r[0]: r[1] for r in conn.execute(sql + " ORDER BY p.task_id", args)}


def attach(conn, rows_: list[dict]) -> list[dict]:
    """In place: each row whose `status` is open and that has a live plan gains row[FIELD]; no other row gains a key. One
    SELECT (none when no row is open). Returns `rows_`."""
    want = sorted({int(r["id"]) for r in rows_ if r.get("status") == "open"})
    if not want:
        return rows_
    got = {r[0]: r[1] for r in conn.execute(
        "SELECT p.task_id, p.day FROM task_plans p LEFT JOIN batches b ON b.id = p.batch_id "
        "WHERE b.undone_at IS NULL AND p.task_id IN (SELECT value FROM json_each(?))", (json.dumps(want),))}
    for r in rows_:
        if r.get("status") == "open" and int(r["id"]) in got:
            r[FIELD] = got[int(r["id"])]
    return rows_


def open_rows(conn, task_id: int | None = None, ordered: bool = False) -> list[dict]:
    """What `SELECT * FROM tasks WHERE status = 'open'` (with `task_id`: `AND id = ?`; with `ordered`: `ORDER BY
    COALESCE(due, '9999'), id`) gives, each row carrying FIELD only when it has a live plan, in ONE statement (Review's
    statement counts stay: the plan read is folded into the read it already made)."""
    sql = f'SELECT t.*, ({_LIVE.format(t="t.id")}) AS "{_KEY}" FROM tasks t WHERE t.status = \'open\''
    args: tuple = ()
    if task_id is not None:
        sql += " AND t.id = ?"
        args = (task_id,)
    if ordered:
        sql += " ORDER BY COALESCE(t.due, '9999'), t.id"
    out = rows(conn, sql, args)
    for r in out:
        day = r.pop(_KEY)
        if day is not None:
            r[FIELD] = day
    return out


def group_of(t: dict, dc: str, today: date) -> str | None:
    """Today's plan group of an open row: "planned_today" (its plan is today), "planned_earlier" (a day before today), or None
    (not open, no plan, a later plan, or `dc` (definitions.due_class) is "overdue" or "today": a row under Overdue or Due
    today is not repeated)."""
    day = t.get(FIELD)
    if t.get("status") != "open" or not isinstance(day, str) or dc in ("overdue", "today"):
        return None
    if day == today.isoformat():
        return "planned_today"
    if day < today.isoformat():
        return "planned_earlier"
    return None


def not_on_a_day(t: dict, today: date) -> bool:
    """Open, no plan, and not set for Later (`definitions.is_later`): stage 2's "Not on a day yet"."""
    return t.get("status") == "open" and FIELD not in t and not definitions.is_later(t, today)
