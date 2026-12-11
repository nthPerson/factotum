"""A Claude run in flight, written down before its process starts (`runs_open`), so a run the service's end cut short still
leaves a `runs` row (the open points F5 and HIGHLIGHTS: a run killed by a restart wrote no row, so the day's bounds, worked out
from `runs`, never counted it).

    mark_into(path)          the service names its database once at start (`serve`); no other process marks
    opened(kind, budget, model, session=None) -> id | None     before the child starts; its own short write, committed
    attach(res, mark)        a runner or reader result: its `usage` carries the mark, so `db.log_run` deletes it in the SAME
                             commit as the run's row; no process ran (or Claude cannot run here): the mark is dropped at once
    close(conn, mark)        the delete in the caller's transaction (`db.log_run` does it for a usage that carries a mark)
    drop(mark)               no row will be written for it (no process ran, the caller's own error)
    settle(conn) -> int      at service start: every mark of a process that no longer lives becomes ONE failed `runs` row

A mark written while a caller holds SQLite's write lock on another connection waits `busy` seconds and is then given up (the
run goes ahead unmarked, said on stderr): a mark never stops a run. A mark's process is the one that wrote it: its pid, the boot
id and the process's start time (`/proc/<pid>/stat`), so a pid used again after a restart or a reboot is not taken for it.
"""
from __future__ import annotations

import os
import sqlite3
import sys
from dataclasses import replace
from pathlib import Path

# The restart row's words (shown in the Log). It counts in the money bounds as the run's budget: the row reports no cost
# (cost 0, tokens NULL, `claude` 1), which highlights' day, the lookups' bounds (`outside.counted_usd`) and a voice session's
# budget (`assistant.counted_usd`) already count as unknown, and tagging's day counts by its `restart` prefix.
PREFIX = "restart"
WORDS = {
    "error": "restart: the service was ended while this {kind} run was in flight (it started {at}); what it cost is not known "
             "(it was allowed {budget})",
    "summary": "ended by a restart",
}
BUSY_S = 5.0

_PATH: str | None = None


def mark_into(path) -> None:
    """The database this process marks its runs in (the service's, at start); None stops marking."""
    global _PATH
    _PATH = str(path) if path is not None else None


def runs_kind(kind: str) -> str:
    """The `runs` kind a runner kind is logged under (`sync_file` → `sync-file`, `chat_turn` → `chat-turn`)."""
    return str(kind).replace("_", "-")


def boot_id() -> str | None:
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip() or None
    except OSError:
        return None


def proc_start(pid: int) -> str | None:
    """The process's start time in clock ticks after boot (field 22 of /proc/<pid>/stat), or None (no such process, no /proc)."""
    try:
        stat = Path(f"/proc/{int(pid)}/stat").read_text()
    except (OSError, ValueError):
        return None
    try:
        return stat[stat.rindex(")") + 2:].split()[19]
    except (ValueError, IndexError):
        return None


def alive(pid, boot: str | None, start: str | None) -> bool:
    """Whether the process that wrote a mark still runs: the same boot, the pid there, started when the mark says."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    now_boot = boot_id()
    if boot and now_boot and boot != now_boot:
        return False
    if Path("/proc").is_dir() and now_boot is not None:
        now_start = proc_start(pid)
        if now_start is None:
            return False
        return start is None or now_start == start
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _num(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and f not in (float("inf"), float("-inf")) else None


def _write(sql: str, args: tuple) -> int | None:
    c = sqlite3.connect(_PATH, timeout=BUSY_S)
    try:
        cur = c.execute(sql, args)
        c.commit()
        return int(cur.lastrowid) if cur.lastrowid is not None else None
    finally:
        c.close()


def opened(kind: str, budget, model, session: str | None = None) -> int | None:
    """Write the mark of a run about to start and commit it; its id, or None when this process does not mark (or the write
    failed: the run goes ahead, said on stderr)."""
    if _PATH is None:
        return None
    pid = os.getpid()
    try:
        from ..db import now_iso
        return _write("INSERT INTO runs_open (kind, started_at, budget_usd, model, session, pid, boot_id, proc_start) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                      (runs_kind(kind), now_iso(), _num(budget), None if model is None else str(model), session, pid, boot_id(), proc_start(pid)))
    except Exception as e:                                     # noqa: BLE001: a mark never stops a run
        print(f"factotum: a {kind} run starts without its mark ({type(e).__name__}: {e})", file=sys.stderr)
        return None


def drop(mark: int | None) -> None:
    """Remove a mark no row will follow (its own short write)."""
    if mark is None or _PATH is None:
        return
    try:
        _write("DELETE FROM runs_open WHERE id = ? AND pid = ?", (int(mark), os.getpid()))
    except Exception as e:                                     # noqa: BLE001
        print(f"factotum: a run's mark {mark} could not be removed ({type(e).__name__}: {e})", file=sys.stderr)


def close(conn, mark: int | None) -> None:
    """Remove a mark inside the caller's transaction, with the run's row (the caller commits)."""
    if mark is None:
        return
    try:
        conn.execute("DELETE FROM runs_open WHERE id = ? AND pid = ?", (int(mark), os.getpid()))
    except sqlite3.OperationalError:
        pass                                                   # a database without the table: nothing was marked in it


def attach(res, mark: int | None):
    """A runner (or reader) result with its mark: carried on `res.usage`, so the caller's `log_run` removes it in the commit
    that writes the row. No process ran (`usage` None), or Claude cannot run here (a missing program, a dead login: such a
    run's row is logged once a day at most): the mark is dropped now."""
    if mark is None:
        return res
    from . import runner
    if res.usage is None or runner.unavailable(res):
        drop(mark)
        return res
    res.usage = replace(res.usage, mark=mark)
    return res


def settle(conn) -> int:
    """At service start: each mark whose process no longer lives becomes one `runs` row (not ok, the restart's words, the mark's
    kind, start, model and session, no cost reported) and is removed, in one write under SQLite's write lock, so a second start
    finds it gone. A mark of a living process (this one, another) is left alone. Commits; returns the rows written."""
    from ..db import begin_write, log_run
    from .runner import usage_of
    have = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'runs_open'").fetchone()
    if not have:
        return 0
    begin_write(conn)
    n = 0
    try:
        for r in conn.execute("SELECT id, kind, started_at, budget_usd, model, session, pid, boot_id, proc_start FROM runs_open ORDER BY id").fetchall():
            mid, kind, at, budget, model, session, pid, boot, start = tuple(r)
            if alive(pid, boot, start):
                continue
            b = _num(budget)
            log_run(conn, kind, 0, ok=False, summary=WORDS["summary"], started_at=at, usage=usage_of(None, model), session=session, claude=True,
                    error=WORDS["error"].format(kind=kind, at=at, budget="unknown" if b is None else f"${b:.2f}"))
            conn.execute("DELETE FROM runs_open WHERE id = ?", (mid,))
            n += 1
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return n
