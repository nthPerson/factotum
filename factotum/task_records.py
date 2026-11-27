"""A task's records (task stats 1a): how long a finished task took, when an open one was marked as being worked on, and a
follow-up answer (why a task was dropped). They live beside the task in `task_time` and `task_answers`, written only by
the record ops of `batches.apply` (`time_answer`, `start_mark`, `followup_answer`), each in a batch and undoable; they
are no task state. This module is the one place that reads the two tables.

A row is LIVE when `removed_batch_id IS NULL` and its batch has no `undone_at`: an undo marks the row removed by the
batch it undoes, and a build that does not know the undo entry leaves only the batch's `undone_at`, so its answer is not
counted either. `stats_snapshot` reads `took` the same way in its own SQL."""
from __future__ import annotations

import sqlite3
from datetime import date

from . import batches, definitions

TABLES = ("task_time", "task_answers")
TABLE_OF = {"took": "task_time", "start": "task_time", "dropped": "task_answers", "tag": "task_answers"}   # tag: Check tags (1b)


def live(conn: sqlite3.Connection, table: str, task_id: int, kind: str) -> dict | None:
    """The task's live row of that kind in that table, or None."""
    if table not in TABLES:
        raise ValueError(f"not a record table: {table!r}")
    r = conn.execute(f"SELECT t.* FROM {table} t JOIN batches b ON b.id = t.batch_id WHERE t.task_id = ? AND t.kind = ? "
                     "AND t.removed_batch_id IS NULL AND b.undone_at IS NULL ORDER BY t.id DESC LIMIT 1", (task_id, kind)).fetchone()
    return dict(r) if r else None


def answered(conn: sqlite3.Connection, task_id: int, kind: str) -> bool:
    """Whether the task has a live answer of that kind: `took` in task_time, `dropped` in task_answers."""
    return live(conn, TABLE_OF[kind], task_id, kind) is not None


def of_task(conn: sqlite3.Connection, task_id: int) -> dict | None:
    """{"took": {bucket, how, at} | None, "started_at": iso | None} for a task with a live time record, else None."""
    took = live(conn, "task_time", task_id, "took")
    start = live(conn, "task_time", task_id, "start")
    if not took and not start:
        return None
    return {"took": {k: took[k] for k in ("bucket", "how", "at")} if took else None, "started_at": start["at"] if start else None}


def answer(conn: sqlite3.Connection, cfg: dict, task_id: int, bucket: str, how: str, today: date) -> dict:
    """The owner's answer to how long a task took: one `ui` batch, its bounds from his working day now. apply()'s answer."""
    return batches.apply(conn, [{"op": "time_answer", "task_id": task_id, "fields": {"bucket": bucket, "how": how}}], "ui", today,
                         time_bounds=definitions.time_bounds(cfg))


def start(conn: sqlite3.Connection, cfg: dict, task_id: int, today: date) -> dict:
    """A task marked as being worked on now: one `ui` batch (skipped when a mark is live). apply()'s answer."""
    return batches.apply(conn, [{"op": "start_mark", "task_id": task_id}], "ui", today)
