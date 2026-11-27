"""Task stats 1a, Task 1: the eight tables (additive: user_version stays 3, no backup), the nothing-added-to-tasks rule."""
import sqlite3

import pytest

from factotum import db as DB
from factotum.__main__ import _not_migrated
from factotum.db import connect, init_db

NEW = ["stats_days", "stats_day_counts", "stats_day_tasks", "canvas_states", "task_time", "followups", "task_answers", "recordings"]
COLS = {
    "stats_days": ["day", "taken_at", "build", "defs_version", "zone", "config_fp", "config_json"],
    "stats_day_counts": ["day", "scope_kind", "scope", "counts_json"],
    "stats_day_tasks": ["day", "task_id", "score", "priority", "due_class", "why", "in_review", "reasons_json", "top_place", "later"],
    "canvas_states": ["task_id", "state", "excused", "graded", "submitted", "marked_complete", "late", "missing", "submitted_seen",
                      "graded_seen", "zero_unsubmitted", "seen_at"],
    "task_time": ["id", "task_id", "kind", "bucket", "lo_min", "hi_min", "at", "how", "batch_id", "removed_batch_id"],
    "followups": ["id", "kind", "task_id", "made_at", "why", "batch_id", "asks_json", "toast_at"],
    "task_answers": ["id", "task_id", "kind", "answer", "detail_json", "how", "at", "batch_id", "removed_batch_id"],
    "recordings": ["ref", "start_utc", "duration_s", "seen_at"],
}


def _db(tmp_path):
    p = tmp_path / "f.db"
    c = connect(p)
    init_db(c)
    c.close()
    return p


def _cols(c, t):
    return [r[1] for r in c.execute(f"PRAGMA table_info({t})")]


def _drop(c):
    for t in NEW:
        c.execute(f"DROP TABLE {t}")
    c.commit()


def test_the_eight_tables_and_their_columns(tmp_path):
    c = connect(_db(tmp_path))
    for t, cols in COLS.items():
        assert _cols(c, t) == cols, t
    assert c.execute("PRAGMA user_version").fetchone()[0] == 3
    c.execute("INSERT INTO followups (kind, task_id, made_at, why) VALUES ('took', 1, 'x', 'y')")
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO followups (kind, task_id, made_at, why) VALUES ('took', 1, 'x', 'y')")
    for t, extra in (("task_time", "bucket, at, batch_id"), ("task_answers", "answer, how, at, batch_id")):
        vals = "'hour', 'x', 1" if t == "task_time" else "'no_time', 'tap', 'x', 1"
        c.execute(f"INSERT INTO {t} (task_id, kind, {extra}) VALUES (7, 'took', {vals})")
        with pytest.raises(sqlite3.IntegrityError):
            c.execute(f"INSERT INTO {t} (task_id, kind, {extra}) VALUES (7, 'took', {vals})")
        c.execute(f"UPDATE {t} SET removed_batch_id = 2")
        c.execute(f"INSERT INTO {t} (task_id, kind, {extra}) VALUES (7, 'took', {vals})")


def test_the_tables_are_additive_beside_an_older_build(tmp_path):
    p = _db(tmp_path)
    c = connect(p)
    _drop(c)
    c.execute("INSERT INTO tasks (id, name, status, created_at, edited_at) VALUES (1, 'a', 'open', '2026-01-01', '2026-01-01')")
    c.execute("INSERT INTO batches (source, created_at) VALUES ('ui', '2026-01-01')")
    c.commit()
    init_db(c)
    assert c.execute("SELECT name FROM tasks").fetchall()[0][0] == "a"
    assert c.execute("SELECT count(*) FROM batches").fetchone()[0] == 1
    assert c.execute("PRAGMA user_version").fetchone()[0] == 3
    assert not [f for f in tmp_path.rglob("*") if f.is_file() and not f.name.startswith("f.db")]


def test_not_migrated_names_nineteen(tmp_path):
    c = connect(_db(tmp_path))
    _drop(c)
    assert _not_migrated(c) == "it has no " + ", ".join(NEW)


def test_nothing_was_added_to_tasks(tmp_path):
    assert set(DB.MIGRATIONS["tasks"]) == {"last_offered_at", "mirrored_at", "close_on_sent_since", "close_on_sent_to", "outcome",
                                           "neighbours_seen_at"}
    c = connect(_db(tmp_path))
    names = list(DB.TASK_FIELDS) + _cols(c, "tasks")
    assert not [n for n in names if n != "due_is_datetime" and any(w in n for w in ("time", "took", "tag", "answer"))]
