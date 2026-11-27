"""Task stats, stage 1a: the follow-up rows (design §4.3, §4.5). A row in `followups` is a question owed about a closed task:
how long it took (`took`) or why it went (`dropped`). This module is the one maker of rows in that table: the scheduler's
job (`make_rows`, with the catch-up `seed` it calls) and the toast's route (`toast_offer`). Whether a row is waiting is
read, never stored (`waiting_all`). Since stage 1f the first ten waiting (`waiting`) are Review's third kind of item, read
as keys (`waiting_keys`) and entries (`items`, `item`); nothing is stamped when one is shown. The table holds no task text."""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone

from . import config as C, definitions, task_records
from .dates import parse_date
from .db import get_settings, get_task, rows, set_setting

KINDS = ("took", "dropped")                    # stage 1t adds "tag"; the file-only keys' literals are Task 1's, in definitions.py
SINCE_KEY = "state.followups.since_batch"      # the highest batch id the job has looked at; written at its first run
WHY = {"took": "close", "dropped": "drop"}
SIZE_RANK = {"L": 0, "M": 1, "S": 2, "XS": 3}  # the toast's order: the largest first, an unsized task last
_FAR = datetime.max.replace(tzinfo=timezone.utc)
# Stage 1f: Review's third kind of item, `f:<kind>:<task id>`, and the answers it offers, in the order drawn and said.
ANSWERS = {"took": definitions.TIME_BUCKETS + (definitions.TIME_UNSURE,),
           "dropped": definitions.DROP_REASONS + ("unsure",)}
KEY_RE = re.compile(r"f:(took|dropped):([1-9][0-9]{0,15})")     # stage 1t widens the kinds
SEEDED_KEY = "state.followups.seeded"          # the catch-up (spec 4.8.5), written once: {"at", "rows"}
CATCHUP_DAYS = 30                              # medium tasks closed this many days back join the catch-up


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
    One row per task and kind, ever (INSERT OR IGNORE). "N questions made", or None when nothing was made. Each run starts
    with the catch-up (`seed`) while it has not been made; on that run the line adds "; N catch-up questions made"."""
    now = _now(now_utc)
    st = get_settings(conn)
    seeded = seed(conn, cfg, now) if SEEDED_KEY not in st and _ask_on(cfg) else 0
    mark = st.get(SINCE_KEY)
    if not isinstance(mark, int) or isinstance(mark, bool):
        top = conn.execute("SELECT COALESCE(MAX(id), 0) FROM batches").fetchone()[0]
        set_setting(conn, SINCE_KEY, int(top))
        return _made_line(0, seeded)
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
    return _made_line(made, seeded)


def _made_line(made: int, seeded: int) -> str | None:
    """The job's line in the Log: "N questions made", "M catch-up questions made" on the seeding run, both joined by "; "
    when both are some; None when neither is."""
    parts = ([f"{made} questions made"] if made else []) + ([f"{seeded} catch-up questions made"] if seeded else [])
    return "; ".join(parts) or None


def seed(conn, cfg: dict, now_utc: datetime) -> int:
    """The catch-up (spec 4.8.5), called only by `make_rows`, while `SEEDED_KEY` is unset and `stats.time.ask` is on; no
    commit. `took` rows marked `catchup`, made now (so their three weeks run from the seed and they wait for the owner's
    next day), with no batch: first every finished large task that `_took_ok` passes, newest close first (no close day
    last), then the finished medium ones closed within CATCHUP_DAYS before the owner's today, newest first; inserted in
    that order, so their ids order them. Writes `SEEDED_KEY` = {"at", "rows"}; answers how many rows it made."""
    now = _now(now_utc)
    stamp = now.isoformat()
    today = _day(stamp, cfg)
    since = today - timedelta(days=CATCHUP_DAYS)

    def newest(ts):
        return sorted(ts, key=lambda t: (parse_date(t.get("completed_at")) is None, -(parse_date(t.get("completed_at")) or date.min).toordinal(), -t["id"]))

    done = rows(conn, "SELECT * FROM tasks WHERE status = 'done' AND effort IN ('L', 'M') ORDER BY id")
    large = [t for t in done if t["effort"] == "L" and _took_ok(conn, cfg, t)]
    medium = [t for t in done if t["effort"] == "M" and (parse_date(t.get("completed_at")) or date.min) >= since and _took_ok(conn, cfg, t)]
    n = 0
    for t in newest(large) + newest(medium):
        n += conn.execute("INSERT OR IGNORE INTO followups (kind, task_id, made_at, why, batch_id) VALUES ('took', ?, ?, 'catchup', NULL)",
                          (t["id"], stamp)).rowcount
    set_setting(conn, SEEDED_KEY, {"at": stamp, "rows": n})
    return n


def _still(r: dict) -> bool:
    """Whether the row's task is still in its kind's state."""
    if r["kind"] == "took":
        return r["status"] == "done" and r["zero"] != 1
    return r["status"] == "dropped" and r["closed_by"] not in definitions.NOT_ASKED_CLOSERS


_ROWS = ("SELECT f.id, f.kind, f.task_id, f.made_at, f.why, f.batch_id, f.toast_at, t.status, t.closed_by, "
         "cs.zero_unsubmitted AS zero FROM followups f JOIN tasks t ON t.id = f.task_id "
         "LEFT JOIN canvas_states cs ON cs.task_id = f.task_id")


def _asked(r: dict, cfg: dict, today: date, ask: bool, keep: int) -> bool:
    """Whether the row's question is still one that would be asked today, answered or not: its kind's switch (`took`:
    `stats.time.ask`), the owner's day of `made_at` before `today` and at most `keep` days before it, its task still in
    the kind's state."""
    if r["kind"] == "took" and not ask:
        return False
    d = _day(r["made_at"], cfg)
    return d is not None and d < today and (today - d).days <= keep and _still(r)


def still_asked(conn, cfg: dict, today: date, key) -> bool:
    """Whether the follow-up `key` ("f:took:412") is still a question that would be asked (`_asked`), whether or not it is
    among today's ten and whether or not it was answered: what `tray.changes_for` checks before it writes an answer staged
    on Review (stage 1f's fix pass). False for a key `parse_key` refuses, a task with no row of that kind, and a database
    file with no table of 1a's. Reads only."""
    p = parse_key(key)
    if p is None:
        return False
    try:
        found = rows(conn, _ROWS + " WHERE f.kind = ? AND f.task_id = ?", p)
    except sqlite3.OperationalError as e:
        if "no such table" in str(e):
            return False
        raise
    ask, keep = _ask_on(cfg), keep_days(cfg)
    return any(_asked(r, cfg, today, ask, keep) for r in found)


def waiting_all(conn, cfg: dict, today: date) -> list[dict]:
    """Every waiting row, in the one order `(catch-up last, made_at, id)`; reads only. A row waits while its kind has no live
    answer, its task is still in the kind's state, the owner's day of `made_at` is before `today` and at most
    `review.followups.keep_days` before it, and, for `took`, while `stats.time.ask` is on."""
    ask, keep = _ask_on(cfg), keep_days(cfg)
    out = []
    for r in rows(conn, _ROWS + f" WHERE f.kind IN ({','.join('?' * len(KINDS))})", KINDS):
        if not _asked(r, cfg, today, ask, keep) or task_records.answered(conn, r["task_id"], r["kind"]):
            continue
        out.append({k: r[k] for k in ("id", "kind", "task_id", "made_at", "why", "batch_id", "toast_at")})
    out.sort(key=lambda r: (r["why"] == "catchup", _at(r["made_at"]) or _FAR, r["id"]))
    return out


def waiting(conn, cfg: dict, today: date) -> list[dict]:
    """The first `review.followups.per_sitting` of `waiting_all`: Review's source in stage 1f."""
    return waiting_all(conn, cfg, today)[:per_sitting(cfg)]


# --- Review's third kind of item (stage 1f): the ten as keys and entries, read through `waiting` only -----------------

def key_of(kind: str, task_id: int) -> str:
    """A follow-up's Review key: "f:took:412"."""
    return f"f:{kind}:{task_id}"


def parse_key(key) -> tuple[str, int] | None:
    """("took", 412) for a follow-up key, None for anything else."""
    m = KEY_RE.fullmatch(key) if isinstance(key, str) else None
    return (m.group(1), int(m.group(2))) if m else None


def _ten(conn, cfg: dict, today: date) -> list[dict]:
    """`waiting`, or [] on a database file with no table of 1a's (an older file the frozen harness may build)."""
    try:
        return waiting(conn, cfg, today)
    except sqlite3.OperationalError as e:
        if "no such table" in str(e):
            return []
        raise


def waiting_keys(conn, cfg: dict, today: date) -> list[str]:
    """The keys of the ten waiting today, in their order: what every count adds. Reads only."""
    return [key_of(r["kind"], r["task_id"]) for r in _ten(conn, cfg, today)]


def _entry(r: dict, t: dict, order: int) -> dict:
    reason = f"followup_{r['kind']}"
    closed = parse_date(t.get("completed_at"))
    about = {"id": t["id"], "name": t.get("name"), "effort": t.get("effort"), "project": t.get("project"), "status": t.get("status"),
             "closed_on": closed.isoformat() if closed else None, "context": t.get("context")}
    return {"key": key_of(r["kind"], t["id"]), "followup": r["kind"], "about": about, "why": r["why"], "order": order,
            "reasons": [reason], "primary": reason, "recommendation": None, "rec_held": None, "evidence_lines": []}


def items(conn, cfg: dict, today: date) -> list[dict]:
    """Review's source of follow-ups: the ten of `waiting`, in their order, each as an entry {key, followup, about: {id,
    name, effort, project, status, closed_on, context}, why, order, reasons, primary, recommendation, rec_held,
    evidence_lines}, and no `task` key (so nothing that asks "is this a task item" takes it for one). A row whose task is
    gone is left out. Built in memory, never stored. Reads only."""
    out = []
    for i, r in enumerate(_ten(conn, cfg, today)):
        t = get_task(conn, r["task_id"])
        if t:
            out.append(_entry(r, t, i))
    return out


def item(conn, cfg: dict, today: date, key: str) -> dict | None:
    """One entry of `items`, only while its question is among the ten waiting today, else None. Reads only."""
    if parse_key(key) is None:
        return None
    return next((e for e in items(conn, cfg, today) if e["key"] == key), None)


def stage_entry(kind: str, task_id: int, answer: str) -> dict:
    """The tray entry an answer stages (Review's rule, stage 1f): a `time_answer` for `took`, a `followup_answer` for
    `dropped`, labelled with History's words."""
    if kind == "took":
        return {"task_id": task_id, "op": "time_answer", "fields": {"bucket": answer, "how": "review"},
                "label": "your time: " + definitions.TIME_LABELS[answer]}
    return {"task_id": task_id, "op": "followup_answer", "fields": {"kind": "dropped", "answer": answer, "how": "review"},
            "label": "why it went: " + definitions.DROP_LABELS[answer]}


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
