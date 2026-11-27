"""Task stats, stage 1a: the follow-up rows (design §4.3, §4.5). A row in `followups` is a question owed about a closed task:
how long it took (`took`) or why it went (`dropped`). This module is the one maker of rows in that table: the scheduler's
job (`make_rows`) and the toast's route (`toast_offer`). Whether a row is waiting is read, never stored (`waiting_all`); no
item is shown on Review in this stage (stage 1f reads `waiting`). The table holds no task text."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

from . import config as C, definitions, task_records
from .db import get_settings, get_task, rows, set_setting

KINDS = ("took", "dropped")                    # stage 1t adds "tag"; the file-only keys' literals are Task 1's, in definitions.py
SINCE_KEY = "state.followups.since_batch"      # the highest batch id the job has looked at; written at its first run
WHY = {"took": "close", "dropped": "drop"}
SIZE_RANK = {"L": 0, "M": 1, "S": 2, "XS": 3}  # the toast's order: the largest first, an unsized task last
_FAR = datetime.max.replace(tzinfo=timezone.utc)


def _pos_int(cfg, key: str, default: int) -> int:
    v = C.get(cfg, key, None) if isinstance(cfg, dict) else None
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else default


def per_sitting(cfg) -> int:
    return _pos_int(cfg, "review.followups.per_sitting", definitions.FOLLOWUPS_PER_SITTING)


def keep_days(cfg) -> int:
    return _pos_int(cfg, "review.followups.keep_days", definitions.FOLLOWUPS_KEEP_DAYS)


def delay_minutes(cfg) -> int:
    return _pos_int(cfg, "review.followups.delay_minutes", definitions.FOLLOWUPS_DELAY_MINUTES)


def ask_per_day(cfg) -> int:
    return _pos_int(cfg, "stats.time.ask_per_day", definitions.ASK_PER_DAY)


def _ask_on(cfg) -> bool:
    return bool(C.value(cfg, "stats.time.ask"))


def _at(stamp) -> datetime | None:
    """A stored stamp as an aware instant (one with no offset is UTC), or None for what is not one."""
    if not isinstance(stamp, str):
        return None
    try:
        d = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _day(stamp, cfg) -> date | None:
    """The owner's day of a stored stamp."""
    d = _at(stamp)
    return d.astimezone(definitions.owner_zone(cfg) or timezone.utc).date() if d else None


def _now(now_utc: datetime | None) -> datetime:
    n = now_utc or datetime.now(timezone.utc)
    return (n if n.tzinfo else n.replace(tzinfo=timezone.utc)).replace(microsecond=0)


def _has_steps(conn, task_id: int) -> bool:
    return conn.execute("SELECT 1 FROM relations WHERE dst = ? AND kind = 'part_of' AND removed_at IS NULL LIMIT 1", (task_id,)).fetchone() is not None


def _canvas_zero(conn, task_id: int) -> bool:
    r = conn.execute("SELECT zero_unsubmitted FROM canvas_states WHERE task_id = ?", (task_id,)).fetchone()
    return bool(r) and r[0] == 1


def _took_ok(conn, cfg, t: dict) -> bool:
    return definitions.took_eligible(t, cfg, has_steps=_has_steps(conn, t["id"]), canvas_zero=_canvas_zero(conn, t["id"]))


def _closed_to(conn, batch_id: int, status: str) -> list[int]:
    """The tasks this batch set to `status`, in the order it wrote them."""
    out: list[int] = []
    for r in conn.execute("SELECT task_id, new FROM changes WHERE batch_id = ? AND field = 'status' ORDER BY id", (batch_id,)):
        try:
            new = json.loads(r[1]) if r[1] is not None else None
        except (TypeError, ValueError):
            continue
        if new == status and r[0] not in out:
            out.append(r[0])
    return out


def make_rows(conn, cfg: dict, now_utc: datetime | None = None) -> str | None:
    """The scheduler's job; no commit. At its first run it marks the highest batch id there is and makes nothing. After that
    it walks the batches above the mark in id order while each was applied at least `review.followups.delay_minutes`
    before now, stops at the first that was not, passes over an undone one, and for each task such a batch closed reads the
    task as it is now: a `took` row when `stats.time.ask` is on and the task is eligible, a `dropped` row when the drop is.
    One row per task and kind, ever (INSERT OR IGNORE). "N questions made", or None when nothing was made."""
    now = _now(now_utc)
    mark = get_settings(conn).get(SINCE_KEY)
    if not isinstance(mark, int) or isinstance(mark, bool):
        top = conn.execute("SELECT COALESCE(MAX(id), 0) FROM batches").fetchone()[0]
        set_setting(conn, SINCE_KEY, int(top))
        return None
    cutoff = now - timedelta(minutes=delay_minutes(cfg))
    ask = _ask_on(cfg)
    stamp = now.isoformat()
    last, made = mark, 0
    for b in rows(conn, "SELECT id, created_at, applied_at, undone_at FROM batches WHERE id > ? ORDER BY id", (mark,)):
        when = _at(b["applied_at"]) or _at(b["created_at"])
        if when is not None and when > cutoff:
            break                                           # too young: this one and everything after it wait for a later run
        last = b["id"]
        if b["undone_at"]:
            continue
        for status, kind in (("done", "took"), ("dropped", "dropped")):
            for tid in _closed_to(conn, b["id"], status):
                t = get_task(conn, tid)
                if not t:
                    continue
                ok = (ask and _took_ok(conn, cfg, t)) if kind == "took" else definitions.dropped_eligible(t, cfg)
                if ok:
                    made += conn.execute("INSERT OR IGNORE INTO followups (kind, task_id, made_at, why, batch_id) VALUES (?, ?, ?, ?, ?)",
                                         (kind, tid, stamp, WHY[kind], b["id"])).rowcount
    if last != mark:
        set_setting(conn, SINCE_KEY, last)
    return f"{made} questions made" if made else None


def _still(r: dict) -> bool:
    """Whether the row's task is still in its kind's state."""
    if r["kind"] == "took":
        return r["status"] == "done" and r["zero"] != 1
    return r["status"] == "dropped" and r["closed_by"] not in definitions.NOT_ASKED_CLOSERS


def waiting_all(conn, cfg: dict, today: date) -> list[dict]:
    """Every waiting row, in the one order `(catch-up last, made_at, id)`; reads only. A row waits while its kind has no live
    answer, its task is still in the kind's state, the owner's day of `made_at` is before `today` and at most
    `review.followups.keep_days` before it, and, for `took`, while `stats.time.ask` is on."""
    ask, keep = _ask_on(cfg), keep_days(cfg)
    out = []
    for r in rows(conn, "SELECT f.id, f.kind, f.task_id, f.made_at, f.why, f.batch_id, f.toast_at, t.status, t.closed_by, "
                        "cs.zero_unsubmitted AS zero FROM followups f JOIN tasks t ON t.id = f.task_id "
                        f"LEFT JOIN canvas_states cs ON cs.task_id = f.task_id WHERE f.kind IN ({','.join('?' * len(KINDS))})", KINDS):
        if r["kind"] == "took" and not ask:
            continue
        d = _day(r["made_at"], cfg)
        if d is None or not (d < today and (today - d).days <= keep):
            continue
        if not _still(r) or task_records.answered(conn, r["task_id"], r["kind"]):
            continue
        out.append({k: r[k] for k in ("id", "kind", "task_id", "made_at", "why", "batch_id", "toast_at")})
    out.sort(key=lambda r: (r["why"] == "catchup", _at(r["made_at"]) or _FAR, r["id"]))
    return out


def waiting(conn, cfg: dict, today: date) -> list[dict]:
    """The first `review.followups.per_sitting` of `waiting_all`: Review's source in stage 1f."""
    return waiting_all(conn, cfg, today)[:per_sitting(cfg)]


def toast_offer(conn, cfg: dict, batch_id: int, now_utc: datetime | None = None) -> dict | None:
    """The toast's route; no commit. Which task of a `ui` batch to ask how long it took, at most `stats.time.ask_per_day`
    a day where the owner is: among the tasks this batch set to done that are still done, eligible, unanswered and never
    offered, the largest first, then the oldest. Its `took` row is made or given `toast_at`. {"task_id", "name"} or None."""
    if not _ask_on(cfg) or not isinstance(batch_id, int) or isinstance(batch_id, bool):
        return None
    b = conn.execute("SELECT source, undone_at FROM batches WHERE id = ?", (batch_id,)).fetchone()
    if b is None or b["undone_at"] or b["source"] != "ui":
        return None
    now = _now(now_utc)
    today = _day(now.isoformat(), cfg)
    shown = sum(1 for (s,) in conn.execute("SELECT toast_at FROM followups WHERE toast_at IS NOT NULL") if _day(s, cfg) == today)
    if shown >= ask_per_day(cfg):
        return None
    cands = []
    for tid in _closed_to(conn, batch_id, "done"):
        t = get_task(conn, tid)
        if not t or t["status"] != "done" or not _took_ok(conn, cfg, t) or task_records.answered(conn, tid, "took"):
            continue
        if conn.execute("SELECT 1 FROM followups WHERE kind = 'took' AND task_id = ? AND toast_at IS NOT NULL", (tid,)).fetchone():
            continue
        cands.append(t)
    if not cands:
        return None
    t = min(cands, key=lambda t: (SIZE_RANK.get(t.get("effort"), len(SIZE_RANK)), _at(t.get("created_at")) or _FAR, t["id"]))
    stamp = now.isoformat()
    conn.execute("INSERT INTO followups (kind, task_id, made_at, why, batch_id, toast_at) VALUES ('took', ?, ?, ?, ?, ?) "
                 "ON CONFLICT (kind, task_id) DO UPDATE SET toast_at = excluded.toast_at",
                 (t["id"], stamp, WHY["took"], batch_id, stamp))
    return {"task_id": t["id"], "name": t["name"]}
