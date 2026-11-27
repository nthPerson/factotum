"""Task stats, stage 1s: the engine of the Stats tab (design §8). It reads, never writes: `read` takes everything the figures
need in a fixed number of statements on a connection it holds `query_only` for the read, `facts` turns each task into its
facts through `definitions.py` only, and `compute` works every figure of every panel out in Python for a period: a count
with its base and what could not be judged, never a sentence (the words are `stats_words`', stage 1s Task 3).

Two rules hold everywhere in this file: the two follow-through classes (outside deadlines, his own commitments) are worked
out and returned apart and no function here adds one to the other; and a rate is given only over at least FLOOR resolved
items. Every day is the owner's (`definitions.owner_day`, `due_day`, `close_day`, `period_range`).

The nightly snapshot that writes the record (`snapshot`) stays in `stats_snapshot.py` (stage 1a's call 17)."""
from __future__ import annotations

import json
import math
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from . import definitions as D, followups
from . import kinds  # noqa: F401  (the Rhythm panel reads the walks table by its kind in SQL: every such module loads the registry)

PANELS = ("flow", "follow", "where", "multi", "sources", "days", "rhythm", "people", "claude", "estimates", "curio")
SPLITS = ("none", "project", "area", "source")          # 1b adds type, skill, signal
TAG_SPLITS = ("type", "skill", "signal")                # kept by `normalise` and answered with `tags_missing` until 1b
SPLIT_PANELS = ("flow", "follow", "where", "days")
FIGURES = ("flow", "finished", "follow_through", "went_past", "effort", "meetings", "kinds", "skills", "signals", "goals",
           "sources", "turnaround", "reviews", "people", "estimates", "proposed")   # the tool's `figure` (spec §9.1.2), set once
FLOOR = 10                                              # a rate only over at least this many resolved
OPEN_AFTER_DAYS = 14
NOTES = ("estimate", "not_yet_checked", "checked", "large_beside", "below_large_only", "at_least", "no_close_day", "changeover",
         "how_unknown", "drop_day_unknown", "import_sorted", "below_floor", "imported_days", "approximate", "part_weeks",
         "tags_missing")
SIZES = ("XS", "S", "M", "L")
NO_SIZE = "none"
CLOSED = ("done", "dropped", "faded", "lapsed")
NOT_A_DROP = ("merge", "undo", "import")                # a `dropped` row closed so is no drop of his
# What Claude proposed: how an evidence row's origin is told, from its writers. `proposal` rows: `ripple.py` writes account
# 'ripple'; `mail_triage.py` writes a card whose ref holds the mail ("mail"); `planner.py` writes neither. `link_suggestion`
# rows carry their detector in ref.signal ('recording' from `sync_file.py`); `filing` rows are `filing.py`'s. `mail_new` is the
# sweep's input to mail triage, never offered to the owner, so it is not counted (its card is).
PROPOSAL_KINDS = ("mail", "planner", "recording", "ripple", "links", "filing", "other")
EVIDENCE_READ = ("proposal", "link_suggestion", "filing")
HANDOFF_COUNTS = ("drafted", "copied", "sent", "finished", "failed", "stopped", "lost")
REQUEST_COUNTS = ("approved", "refused", "lapsed", "machine_refused")
REQUEST_NOT_MACHINE = ("approved", "refused", "lapsed", "unknown")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


@dataclass
class Record:
    """Every row the figures read, each table a list of dicts, read once by `read`."""
    tasks: list = field(default_factory=list)
    changes: list = field(default_factory=list)
    batches: list = field(default_factory=list)
    relations: list = field(default_factory=list)
    links: list = field(default_factory=list)
    canvas: list = field(default_factory=list)
    time: list = field(default_factory=list)
    answers: list = field(default_factory=list)
    followups: list = field(default_factory=list)
    recordings: list = field(default_factory=list)
    mentions: list = field(default_factory=list)
    evidence: list = field(default_factory=list)
    runs: list = field(default_factory=list)
    sessions: list = field(default_factory=list)
    walks: list = field(default_factory=list)
    handoffs: list = field(default_factory=list)
    requests: list = field(default_factory=list)
    cards_activity: list = field(default_factory=list)
    days: list = field(default_factory=list)
    counts: list = field(default_factory=list)


# ---- reading ----------------------------------------------------------------------------------------------------------------

def _select(conn, sql: str) -> list[dict]:
    """One statement's rows as dicts, whatever the connection's row factory. A table an older copy lacks reads as no rows; a
    missing column is an error (a misspelt or renamed column must never read as an empty table)."""
    try:
        cur = conn.execute(sql)
    except sqlite3.OperationalError as e:
        if "no such table" in str(e):
            return []
        raise
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def _json(v, default=None):
    if v is None:
        return default
    try:
        return json.loads(v)
    except (TypeError, ValueError):
        return default


def read(conn, cfg) -> Record:
    """One pass over the database, every table whole, on the connection held `query_only` for the read (as it was after).
    Nineteen SELECTs (and the PRAGMAs around them), whatever the number of tasks. Writes nothing."""
    was = conn.execute("PRAGMA query_only").fetchone()[0]
    if not was:
        conn.execute("PRAGMA query_only = ON")
    try:
        rec = Record()
        rec.tasks = _select(conn, "SELECT id, name, project, area, status, longterm, due, hard, effort, source, counterpart, waiting_on, "
                             "created_at, completed_at, closed_by FROM tasks ORDER BY id")
        rec.batches = _select(conn, "SELECT id, created_at, applied_at, undone_at, source, cause_json FROM batches ORDER BY id")
        for b in rec.batches:
            b["cause"] = _json(b.pop("cause_json"), None)
            b["cause"] = b["cause"] if isinstance(b["cause"], dict) else None
        by_id = {b["id"]: b for b in rec.batches}
        for c in _select(conn, "SELECT id, batch_id, task_id, field, old, new FROM changes ORDER BY id"):
            b = by_id.get(c["batch_id"])
            c["old"], c["new"] = _json(c["old"]), _json(c["new"])        # decoded once, here
            c["at"] = b["created_at"] if b else None
            c["source"] = b["source"] if b else None
            c["cause"] = b["cause"] if b else None
            c["void"] = b is None or b["undone_at"] is not None
            rec.changes.append(c)
        rec.relations = _select(conn, "SELECT id, src, dst, kind, created_at, removed_at FROM relations ORDER BY id")
        rec.links = _select(conn, "SELECT task_id, kind, ref FROM links WHERE kind IN ('notion_page', 'plaud_note', 'mail_thread', 'canvas') ORDER BY id")
        rec.canvas = _select(conn, "SELECT task_id, state, excused, graded, submitted, marked_complete, late, missing, submitted_seen, "
                              "graded_seen, zero_unsubmitted FROM canvas_states")
        # live records, as task_records.live reads them: not removed, and their batch not undone
        rec.time = _select(conn, "SELECT t.task_id, t.kind, t.bucket, t.lo_min, t.hi_min, t.at FROM task_time t JOIN batches b ON b.id = t.batch_id "
                            "WHERE t.removed_batch_id IS NULL AND b.undone_at IS NULL ORDER BY t.id")
        rec.answers = _select(conn, "SELECT a.task_id, a.kind, a.answer, a.at FROM task_answers a JOIN batches b ON b.id = a.batch_id "
                               "WHERE a.removed_batch_id IS NULL AND b.undone_at IS NULL ORDER BY a.id")
        rec.followups = _select(conn, "SELECT kind, task_id, made_at FROM followups ORDER BY id")
        rec.recordings = _select(conn, "SELECT ref, start_utc, duration_s, seen_at FROM recordings")
        rec.mentions = _select(conn, "SELECT task_id, source_kind, source_ref, at FROM mentions")
        rec.evidence = _select(conn, "SELECT id, task_id, kind, account, ref, at, judged_at, verdict FROM evidence "
                                "WHERE kind IN ('proposal', 'link_suggestion', 'filing') ORDER BY id")
        rec.runs = _select(conn, "SELECT kind, started_at, duration_ms FROM runs WHERE kind = 'handoff'")
        rec.sessions = _select(conn, "SELECT started_at, mode FROM aloud_sessions")
        rec.walks = _select(conn, "SELECT started_at, looked FROM walks WHERE kind = 'review'")
        rec.handoffs = _select(conn, "SELECT state, created_at, sent_at, copied_at FROM handoffs")
        rec.requests = _select(conn, "SELECT made_at, outcome FROM handoff_requests")
        rec.days = _select(conn, "SELECT day FROM stats_days ORDER BY day")
        for r in _select(conn, "SELECT day, scope_kind, scope, counts_json FROM stats_day_counts"):
            r["counts"] = _json(r.pop("counts_json"), {})
            r["counts"] = r["counts"] if isinstance(r["counts"], dict) else {}
            (rec.cards_activity if r["scope_kind"] == "activity" else rec.counts).append(r)
        return rec
    finally:
        if not was:
            conn.execute("PRAGMA query_only = OFF")


# ---- small helpers ----------------------------------------------------------------------------------------------------------

def _instant(stamp) -> datetime | None:
    """A stored stamp as an aware instant (no offset: UTC); a day alone or anything else is None."""
    if not isinstance(stamp, str) or len(stamp.strip()) <= 10:
        return None
    try:
        d = datetime.fromisoformat(stamp.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _local(stamp, cfg) -> datetime | None:
    """An instant in the owner's zone (for a weekday and an hour), or None."""
    d = _instant(stamp)
    return d.astimezone(D.owner_zone(cfg) or timezone.utc) if d else None


def _day(stamp, cfg) -> date | None:
    return D.owner_day(stamp, cfg)


def _iso(d) -> str | None:
    return d.isoformat() if isinstance(d, date) else None


def _within(d: date | None, rng: tuple[date | None, date]) -> bool:
    frm, to = rng
    return d is not None and (frm is None or d >= frm) and d <= to


def _pct(n: int, base: int) -> int:
    """A whole percent, halves up."""
    return (200 * n + base) // (2 * base)


def _rank(vals: list, q: float):
    """The nearest-rank q-quantile of sorted values (None when empty)."""
    if not vals:
        return None
    return vals[max(0, math.ceil(q * len(vals)) - 1)]


def _size(t: dict) -> str:
    return t["effort"] if t.get("effort") in SIZES else NO_SIZE


def _week0(d: date, ws: int) -> date:
    return d - timedelta(days=(d.weekday() - ws) % 7)


def _key(f: dict, split: str) -> str:
    if split == "project":
        return f["project"] or "(none)"
    if split == "area":
        return f["area"] or "(none)"
    return f["group"] or "(none)"


def _name_of(person) -> str | None:
    """A person as stored, but never an address: "Ann Lee <a@b.c>" is "Ann Lee", a bare address is None (drawn as someone)."""
    if not isinstance(person, str) or not person.strip():
        return None
    s = person.strip()
    if EMAIL_RE.search(s):
        s = EMAIL_RE.sub("", s.split("<")[0]).strip(" <>\"',;")
        return s or None
    return s


# ---- facts ------------------------------------------------------------------------------------------------------------------

def _owner(c: dict) -> bool:
    return D.owner_batch(c["source"], c["cause"])[0]


def _history(rec: Record, cfg) -> tuple[date | None, datetime | None]:
    """(history start: the owner's day of the first batch, the first batch's instant)."""
    firsts = [i for i in (_instant(b["created_at"]) for b in rec.batches) if i is not None]
    first = min(firsts) if firsts else None
    return (_day(first, cfg) if first else None), first


def facts(rec: Record, cfg, today: date) -> dict[int, dict]:
    """Each task's facts, through `definitions.py` only, keyed by id."""
    hist, first_at = _history(rec, cfg)
    any_notion = any(l["kind"] == "notion_page" for l in rec.links)
    notion = {l["task_id"] for l in rec.links if l["kind"] == "notion_page"}
    merged_away = {r["src"] for r in rec.relations if r["kind"] == "same_as" and r["removed_at"] is None}
    steps_of: dict[int, list[int]] = {}
    goal_of: dict[int, int] = {}
    for r in rec.relations:
        if r["kind"] == "part_of" and r["removed_at"] is None:
            steps_of.setdefault(r["dst"], []).append(r["src"])
            goal_of.setdefault(r["src"], r["dst"])
    canvas = {c["task_id"]: c for c in rec.canvas}
    took = {r["task_id"]: r for r in rec.time if r["kind"] == "took"}
    dropped_why = {r["task_id"]: r["answer"] for r in rec.answers if r["kind"] == "dropped"}
    changes: dict[int, list[dict]] = {}
    fields_of: dict[tuple[int, int], set] = {}
    for c in rec.changes:
        if c["void"]:
            continue
        changes.setdefault(c["task_id"], []).append(c)
        fields_of.setdefault((c["batch_id"], c["task_id"]), set()).add(c["field"])
    outside = D.outside_sources(cfg)
    out: dict[int, dict] = {}
    for t in rec.tasks:
        tid = t["id"]
        ch = changes.get(tid, [])
        created_at = _instant(t["created_at"])
        imported = tid in notion or (any_notion and created_at is not None and first_at is not None and created_at < first_at)
        cv = canvas.get(tid)
        changeover = D.changeover(t, cfg, imported=imported, history_start=hist)
        cday = D.close_day(t, cfg, imported=imported, history_start=hist) if t["status"] in CLOSED else None
        group = D.source_group(t["source"])
        # "Before any close" is before the close that is judged: the task's final non-void close (the design judges a reopened
        # task on its final close), never that close's own rows. An open task has no judged close: every act counts.
        close_id = None
        if t["status"] in CLOSED:
            close_id = next((c["id"] for c in reversed(ch) if c["field"] == "status" and c["new"] in CLOSED), None)
        before = [c for c in ch if close_id is None or c["id"] < close_id]
        if close_id is None and t["status"] in CLOSED:      # closed outside a batch: an act counts only by its close day
            raw = _day(t["completed_at"], cfg)
            before = [c for c in ch if raw is None or (_day(c["at"], cfg) or raw) <= raw]
        if imported:            # before the changeover nothing he did is known; an owner act after it counts as for any task
            before = [c for c in before if hist is not None and (_day(c["at"], cfg) or hist) > hist + timedelta(days=1)]
        owner_acts = [c for c in before if _owner(c)]
        created_by_owner = any(c["field"] == "created" for c in owner_acts)
        dc = D.due_that_counts(t["due"], t["hard"], [{"at": c["at"], "field": c["field"], "old": c["old"], "new": c["new"]}
                                                     for c in ch if c["field"] in ("due", "hard")], cfg, imported)
        firm = bool(dc["hard"]) and dc["day"] is not None
        counted_day = dc["day"]
        taking = [c for c in owner_acts
                  if D.taking_on(c["field"], c["new"], beside=frozenset(fields_of[(c["batch_id"], tid)] - {c["field"]}), source=c["source"])]
        took_any = bool(taking)
        took_by_due = any((_day(c["at"], cfg) or date.max) <= counted_day for c in taking) if counted_day else took_any
        dating = [_day(c["at"], cfg) for c in owner_acts
                  if c["field"] in ("due", "hard") and D.taking_on(c["field"], c["new"], beside=frozenset(fields_of[(c["batch_id"], tid)] - {c["field"]}), source=c["source"])]
        made_by_owner = created_by_owner if imported else ((t["source"] or "").strip() in ("Manual", "Chat", "Assistant") or created_by_owner)
        dated_by_owner = D.owner_dated([d for d in dating if d is not None], counted_day) if counted_day else False
        counted = tid not in merged_away and t["closed_by"] != "undo"
        commitment = D.commitment(group=t["source"], firm=firm, outside=outside, made_by_owner=made_by_owner,
                                  taking_on_before=took_by_due if firm else took_any, dated_by_owner=dated_by_owner) if counted else None
        by_hand = t["closed_by"] in D.OWNER_CLOSERS
        dated = commitment in ("outside", "own", "accepted", "heard")
        kw = dict(due_day=counted_day, close_day=cday, today=today, cfg=cfg, canvas=cv, by_hand=by_hand, imported_close_known=True)
        a = took.get(tid)
        answer = None
        if a and a["bucket"] in D.TIME_BUCKETS:
            answer = {"bucket": a["bucket"], "lo": a["lo_min"], "hi": a["hi_min"]}
        elif a and a["bucket"] == D.TIME_UNSURE:
            answer = {"bucket": D.TIME_UNSURE, "lo": None, "hi": None}
        learned = D.learned_on(t, cfg, created_by_owner=created_by_owner)
        created_day = _day(t["created_at"], cfg)
        start = learned or created_day
        status = t["status"]
        out[tid] = {
            "id": tid, "name": t["name"], "status": status, "closed_by": t["closed_by"], "effort": t["effort"], "size": _size(t),
            "project": t["project"], "area": t["area"], "source": t["source"], "longterm": bool(t["longterm"]),
            "counterpart": t["counterpart"], "waiting_on": t["waiting_on"],
            "overdue": status == "open" and D.due_class(t, today, cfg) == "overdue",
            "counted": counted, "imported": imported, "sorted_by_import": t["closed_by"] == "import",
            "changeover": changeover, "close_day": cday, "raw_close_day": _day(t["completed_at"], cfg) if status in CLOSED else None,
            "group": group, "learned_on": learned, "created_day": created_day, "start_day": start,
            "finished": counted and D.finished(t, cv, by_hand=by_hand),
            "dropped": counted and status == "dropped" and t["closed_by"] not in NOT_A_DROP,
            "let_go": counted and status in ("faded", "lapsed") and t["closed_by"] == D.LIFECYCLE_CLOSER,
            "due": dc, "commitment": commitment,
            "outcome": D.outcome(t, **kw) if dated else None,
            "days_late": D.days_late(t, **kw) if dated else None,
            "has_steps": tid in steps_of, "steps": list(steps_of.get(tid, [])), "goal_of": goal_of.get(tid),
            "answer": answer, "drop_reason": dropped_why.get(tid), "not_real": dropped_why.get(tid) == "not_real",
            "elapsed": D.elapsed_days(start, cday), "by_hand_close": by_hand, "canvas": cv,
        }
    return out


# ---- parameters -------------------------------------------------------------------------------------------------------------

def _iso_day(v) -> date | None:
    if isinstance(v, date) and not isinstance(v, datetime):
        return v
    if isinstance(v, str) and len(v.strip()) == 10:
        try:
            return date.fromisoformat(v.strip())
        except ValueError:
            return None
    return None


def normalise(params: dict | None, today: date, cfg) -> dict:
    """{period, from, to, compare, split, panels, figure}: a bad value is the default; never raises."""
    out = {"period": "this_month", "from": None, "to": None, "compare": False, "split": "none", "panels": list(PANELS), "figure": None}
    try:
        p = params if isinstance(params, dict) else {}
        if isinstance(p.get("period"), str) and p["period"] in D.PERIODS:
            out["period"] = p["period"]
        if out["period"] == "custom":
            frm, to = _iso_day(p.get("from")), _iso_day(p.get("to"))
            out["from"], out["to"] = _iso(frm), _iso(to)
        out["compare"] = p.get("compare") is True
        if isinstance(p.get("split"), str) and p["split"] in SPLITS + TAG_SPLITS:
            out["split"] = p["split"]
        panels = p.get("panels")
        if isinstance(panels, (list, tuple)):
            want = {x for x in panels if isinstance(x, str)}
            chosen = [x for x in PANELS if x in want]
            if chosen:
                out["panels"] = chosen
        if isinstance(p.get("figure"), str) and p["figure"] in FIGURES:
            out["figure"] = p["figure"]
    except Exception:                                       # noqa: BLE001: whatever came in, the defaults go out
        return {"period": "this_month", "from": None, "to": None, "compare": False, "split": "none", "panels": list(PANELS), "figure": None}
    return out


# ---- the panels -------------------------------------------------------------------------------------------------------------

class _Ctx:
    """What every panel reads: the record, the facts, the period, its day ranges and the history start."""

    def __init__(self, rec: Record, fx: dict, cfg, params: dict, today: date):
        self.rec, self.fx, self.cfg, self.params, self.today = rec, fx, cfg, params, today
        frm = _iso_day(params.get("from")) if params["period"] == "custom" else None
        to = _iso_day(params.get("to")) if params["period"] == "custom" else None
        self.rng = D.period_range(params["period"], today, cfg, frm, to)
        self.before = D.before_range(*self.rng)
        self.hist, _ = _history(rec, cfg)
        self.split = params["split"]
        self.ws = D.week_start(cfg)
        self.counted = [f for f in fx.values() if f["counted"]]
        self.snap_days = {r["day"] for r in rec.days}
        self.snap = {(r["day"], r["scope_kind"], r["scope"]): r["counts"] for r in rec.counts}

    def split_on(self, panel: str) -> bool:
        return panel in SPLIT_PANELS and self.split in SPLITS[1:]


def _panel(era: str, since, base, notes=(), **rest) -> dict:
    out = {"era": era, "since": _iso(since), "base": base, "notes": [n for n in NOTES if n in set(notes)]}
    out.update(rest)
    return out


def _tag_note(x: _Ctx, panel: str, notes: list) -> None:
    if panel in SPLIT_PANELS and x.split in TAG_SPLITS:
        notes.append("tags_missing")


# Flow ----------------------------------------------------------------------------------------------------------------------

def _flow_counts(fs: list, rng, all_time: bool) -> dict:
    c = {"came": 0, "finished": 0, "dropped": 0, "let_go": 0}
    for f in fs:
        c["came"] += _within(f["created_day"], rng)
        c["finished"] += f["finished"] and (_within(f["close_day"], rng) or (all_time and f["changeover"]))
        c["dropped"] += f["dropped"] and (_within(f["close_day"], rng) or (all_time and f["changeover"]))
        c["let_go"] += f["let_go"] and _within(f["close_day"], rng)
    return c


def _open_at(x: _Ctx, fs: list, day: date, scope: tuple[str, str] | None) -> dict:
    """Open at the end of `day`: from the snapshot of that day (a missing scope row inside a day that exists is zero), else
    rebuilt from the tasks (created on or before, not closed by then) and marked not exact."""
    if scope is not None and day.isoformat() in x.snap_days:
        c = x.snap.get((day.isoformat(),) + scope) or {}
        n = c.get("open", 0)
        return {"n": n if isinstance(n, int) and not isinstance(n, bool) else 0, "day": day.isoformat(), "exact": True}
    n = sum(1 for f in fs if f["created_day"] is not None and f["created_day"] <= day
            and (f["status"] == "open" or (f["raw_close_day"] is not None and f["raw_close_day"] > day)))
    return {"n": n, "day": day.isoformat(), "exact": False}


def _weeks(x: _Ctx, fs: list, rng) -> list[dict]:
    frm, to = rng
    if frm is None:
        days = [f["created_day"] for f in fs if f["created_day"] is not None]
        if not days:
            return []
        frm = min(days)
    out, w = [], _week0(frm, x.ws)
    while w <= to:
        end = w + timedelta(days=6)
        lo, hi = max(w, frm), min(end, to)
        c = _flow_counts(fs, (lo, hi), False)
        out.append({"start": w.isoformat(), "part": w < frm or end > to, "came": c["came"], "finished": c["finished"], "dropped": c["dropped"]})
        w += timedelta(days=7)
    return out


def _flow_figures(x: _Ctx, fs: list, rng, scope) -> dict:
    fig = _flow_counts(fs, rng, rng[0] is None)
    fig["open_start"] = _open_at(x, fs, rng[0] - timedelta(days=1), scope) if rng[0] is not None else None
    return fig


def _flow(x: _Ctx) -> dict:
    fs, notes = x.counted, ["part_weeks"]
    fig = _flow_figures(x, fs, x.rng, ("all", "all"))
    fig["open_now"] = sum(1 for f in fs if f["status"] == "open")
    fig["overdue"] = sum(1 for f in fs if f["overdue"])
    if fig["open_start"] and not fig["open_start"]["exact"]:
        notes.append("approximate")
    weeks = _weeks(x, fs, x.rng)
    if not any(w["part"] for w in weeks):
        notes.remove("part_weeks")
    ages = {"week": 0, "month": 0, "quarter": 0, "older": 0, "multi": 0, "longterm": 0}
    for f in fs:
        if f["status"] != "open" or f["created_day"] is None:
            continue
        if f["has_steps"] or f["longterm"]:
            ages["multi"] += f["has_steps"]
            ages["longterm"] += f["longterm"]
            continue
        age = (x.today - f["created_day"]).days
        ages["week" if age <= 7 else "month" if age <= 31 else "quarter" if age <= 92 else "older"] += 1
    sorted_n = sum(1 for f in fs if f["sorted_by_import"] and _within(f["raw_close_day"], x.rng))
    change_n = sum(1 for f in fs if f["changeover"] and not f["sorted_by_import"] and _within(f["raw_close_day"], x.rng))
    marks = {"import_sorted": sorted_n, "changeover": change_n, "day": _iso(x.hist)} if sorted_n or change_n else None
    if sorted_n:
        notes.append("import_sorted")
    if change_n:
        notes.append("changeover")
    touched = {f["id"] for f in fs if _within(f["created_day"], x.rng)
               or ((f["finished"] or f["dropped"] or f["let_go"]) and _within(f["close_day"], x.rng))}
    out = _panel("all", None, len(touched), notes, figures=fig, weeks=weeks, ages=ages, marks=marks, before=None, split_rows=None)
    if x.params["compare"] and x.before:
        out["before"] = {"figures": _flow_figures(x, fs, x.before, ("all", "all")), "weeks": _weeks(x, fs, x.before)}
    if x.split_on("flow"):
        groups: dict[str, list] = {}
        for f in fs:
            groups.setdefault(_key(f, x.split), []).append(f)
        scope_kind = x.split if x.split in ("project", "area") else None
        rows = []
        for k in sorted(groups):
            r = _flow_figures(x, groups[k], x.rng, (scope_kind, k) if scope_kind else None)
            r.update(key=k, open_now=sum(1 for f in groups[k] if f["status"] == "open"), overdue=sum(1 for f in groups[k] if f["overdue"]))
            rows.append(r)
        out["split_rows"] = rows
    _tag_note(x, "flow", out["notes"])
    return out


# Follow-through ------------------------------------------------------------------------------------------------------------

OUTSIDE_CLASS = ("outside",)
OWN_CLASS = ("own", "accepted")


def _class_figures(fs: list, classes: tuple, rng, since) -> dict:
    """One class's figures over the dated commitments of `classes` whose due day that counts falls in `rng`. Never two classes
    at once: the caller asks for each class apart."""
    items = [f for f in fs if f["commitment"] in classes and not f["not_real"] and _within(f["due"]["day"], rng)]
    out = {"since": _iso(since), "came": len(items), **{o: 0 for o in D.OUTCOMES}, "not_judged": 0}
    late = []
    for f in items:
        if f["outcome"] in D.OUTCOMES:
            out[f["outcome"]] += 1
        else:
            out["not_judged"] += 1
        if f["days_late"] is not None:
            late.append(f["days_late"])
    out["resolved"] = sum(out[o] for o in D.RESOLVED)
    out["late_days_max"] = max(late) if late else None
    out["pct"] = _pct(out["on_time"], out["resolved"]) if out["resolved"] >= FLOOR else None
    out["imported"] = sum(1 for f in items if f["imported"] and f["outcome"] in D.RESOLVED)
    out["changeover"] = sum(1 for f in items if f["changeover"])
    out["open"] = out["open_ahead"] + out["open_overdue"]
    out["moved"] = {"ahead": sum(1 for f in items if f["due"]["moved_ahead"]), "after": sum(1 for f in items if f["due"]["moved_after"])}
    notes: list[str] = []
    _class_notes(out, notes)
    out["notes"] = [n for n in NOTES if n in set(notes)]
    return out


def _class_notes(c: dict, notes: list) -> None:
    if c["resolved"] < FLOOR:
        notes.append("below_floor")
    if c["imported"]:
        notes.append("imported_days")
    if c["done_how_unknown"]:
        notes.append("how_unknown")
    if c["done_day_unknown"]:
        notes.append("no_close_day")
    if c["dropped_day_unknown"]:
        notes.append("drop_day_unknown")
    if c["changeover"]:
        notes.append("changeover")


def _follow_row(key, outside: dict, own: dict) -> dict:
    """One split row of the follow panel, with its two ordering keys (stats by voice, 1v fix pass; never said): `past`, what
    went past its day (late, missed and dropped after the day, over both classes), and `due`, what came due over both. The
    voice orders `went_past` rows by `past` and `follow_through` rows by `due`; the classes stay apart in every sentence."""
    return {"key": key, "outside": outside, "own": own,
            "past": sum(c["late"] + c["missed"] + c["dropped_after"] for c in (outside, own)),
            "due": outside["came"] + own["came"]}


def _follow(x: _Ctx) -> dict:
    fs, notes = x.counted, []
    outside = _class_figures(fs, OUTSIDE_CLASS, x.rng, None)
    own = _class_figures(fs, OWN_CLASS, x.rng, x.hist)
    undated = {"done": 0, "dropped": 0, "let_go": 0, "open": 0}
    for f in fs:
        if f["commitment"] != "undated" or f["not_real"]:
            continue
        undated["done"] += f["status"] == "done" and _within(f["close_day"], x.rng)
        undated["dropped"] += f["dropped"] and _within(f["close_day"], x.rng)
        undated["let_go"] += f["let_go"] and _within(f["close_day"], x.rng)
        undated["open"] += f["status"] == "open"
    heard = sum(1 for f in fs if f["commitment"] == "heard" and not f["not_real"] and _within(f["due"]["day"], x.rng))
    why = {k: 0 for k in D.DROP_REASONS + ("unsure", "unanswered")}
    for f in fs:
        if f["dropped"] and _within(f["close_day"], x.rng):
            why[f["drop_reason"] if f["drop_reason"] in why and f["drop_reason"] != "unanswered" else "unanswered"] += 1
    out = _panel("all", None, None, notes, outside=outside, own=own, undated=undated, moved=own["moved"], heard=heard, why=why,
                 before=None, split_rows=None)
    if x.params["compare"] and x.before:
        out["before"] = {"outside": _class_figures(fs, OUTSIDE_CLASS, x.before, None), "own": _class_figures(fs, OWN_CLASS, x.before, x.hist)}
    if x.split_on("follow"):
        groups: dict[str, list] = {}
        for f in fs:
            groups.setdefault(_key(f, x.split), []).append(f)
        out["split_rows"] = [_follow_row(k, _class_figures(groups[k], OUTSIDE_CLASS, x.rng, None),
                                         _class_figures(groups[k], OWN_CLASS, x.rng, x.hist)) for k in sorted(groups)]
    _tag_note(x, "follow", out["notes"])
    return out


# Where it went -------------------------------------------------------------------------------------------------------------

def _answered(f: dict) -> bool:
    a = f["answer"]
    return bool(a) and a["bucket"] in D.TIME_BUCKETS and isinstance(a["lo"], int) and isinstance(a["hi"], int)


def _estimator(x: _Ctx):
    """(interval of a task or None, the answers each size rests on). Answers are every live one on finished work without steps."""
    floor, k = D.min_answers(x.cfg)["private"], D.pool_k(x.cfg)
    pool = [f for f in x.counted if f["finished"] and not f["has_steps"] and _answered(f)]
    by_size: dict[str, list] = {}
    by_cell: dict[tuple, list] = {}
    for f in pool:
        by_size.setdefault(f["size"], []).append(f)
        by_cell.setdefault((f["size"], f["project"] or "(none)"), []).append(f)

    def size_est(size: str):
        got = by_size.get(size, [])
        start = D.start_interval(size, x.cfg)
        if len(got) < floor:
            return start, False                            # below the floor: the starting value (L: none)
        return D.pooled([(f["answer"]["lo"], f["answer"]["hi"]) for f in got], start, k), True

    def interval(f: dict):
        """(lo, hi, how) for a finished task: its own answer; else its project cell, its size, the starting value."""
        if _answered(f):
            return f["answer"]["lo"], f["answer"]["hi"], "own"
        est, checked = size_est(f["size"])
        cell = by_cell.get((f["size"], f["project"] or "(none)"), [])
        if checked and len(cell) >= floor:
            est = D.pooled([(g["answer"]["lo"], g["answer"]["hi"]) for g in cell], est, k)
        if est is None:
            return None
        return est[0], est[1], "pooled" if checked else "start"

    return interval, by_size, floor


def _where(x: _Ctx) -> dict:
    interval, by_size, floor = _estimator(x)
    large_counted = len(by_size.get("L", [])) >= floor
    items = [f for f in x.counted if f["finished"] and not f["has_steps"] and _within(f["close_day"], x.rng)]
    sizes = {s: 0 for s in SIZES + (NO_SIZE,)}
    in_hours, large, unsized = [], [], 0
    for f in items:
        sizes[f["size"]] += 1
        if f["size"] == "L" and not large_counted:
            large.append(f)
            continue
        iv = interval(f)
        if iv is None:
            unsized += 1
            continue
        in_hours.append((f, iv))
    used_sizes = {f["size"] for f, _ in in_hours}
    answers_used = 0
    for s in used_sizes:
        n = len(by_size.get(s, []))
        answers_used += n if n >= floor else sum(1 for f, iv in in_hours if f["size"] == s and iv[2] == "own")
    at_least = any(f["answer"] and f["answer"]["bucket"] == "week_plus" for f, iv in in_hours if iv[2] == "own") or \
        any(any(g["answer"]["bucket"] == "week_plus" for g in by_size.get(f["size"], [])) for f, iv in in_hours if iv[2] == "pooled")
    lo = sum(iv[0] for _, iv in in_hours)
    hi = sum(iv[1] for _, iv in in_hours)
    # "checked" only once a size used in the hours has reached the floor; a task's own answer still gives its own interval
    label = "checked" if any(len(by_size.get(s, [])) >= floor for s in used_sizes) else "start"
    large_in_hours = sum(1 for f, _ in in_hours if f["size"] == "L")
    lo_h, hi_h = D.round_hours(lo / 60), D.round_hours(hi / 60)
    form = "under_10" if hi_h < 10 else "up_to" if lo_h == 0 else "about"     # which words the rounded bounds take
    notes = ["estimate", label if label == "checked" else "not_yet_checked"]
    if large:
        notes += ["large_beside", "below_large_only"]
    if at_least:
        notes.append("at_least")
    split = x.split if x.split_on("where") else "project"
    mids: dict[str, float] = {}
    tasks_by: dict[str, int] = {}
    large_by: dict[str, int] = {}
    for f, iv in in_hours:
        k = _key(f, split)
        mids[k] = mids.get(k, 0.0) + math.sqrt(max(1, iv[0]) * max(1, iv[1]))
        tasks_by[k] = tasks_by.get(k, 0) + 1
    for f in large:
        k = _key(f, split)
        large_by[k] = large_by.get(k, 0) + 1
    total = sum(mids.values())
    keys = sorted(set(mids) | set(large_by), key=lambda k: (-mids.get(k, 0.0), k))
    rows = [{"key": k, "share": (int(math.floor(100 * mids[k] / total + 0.5)) if total and k in mids else None),
             "tasks": tasks_by.get(k, 0), "large": large_by.get(k, 0)} for k in keys]
    out = _panel("all", None, len(in_hours), notes, label=label, answers_used=answers_used,
                 answers_given=sum(len(v) for v in by_size.values()), needed=floor, large=len(large), unsized=unsized,
                 large_counted=large_counted, large_in_hours=large_in_hours,
                 hours={"lo": lo_h, "hi": hi_h, "at_least": at_least, "form": form} if in_hours else None,
                 rows=rows, sizes=sizes, meetings=_meetings(x), claude_code=_claude_code(x))
    _tag_note(x, "where", out["notes"])
    return out


def _meetings(x: _Ctx) -> dict:
    tasks_of: dict[str, list] = {}
    for l in x.rec.links:
        if l["kind"] == "plaud_note":
            f = x.fx.get(l["task_id"])
            if f and f["counted"]:
                tasks_of.setdefault(l["ref"], []).append(f)
    starts = [d for d in (_day(r["start_utc"] or r["seen_at"], x.cfg) for r in x.rec.recordings) if d is not None]
    total, by_project, known = 0, {}, 0
    for r in x.rec.recordings:
        if not _within(_day(r["start_utc"] or r["seen_at"], x.cfg), x.rng) or not isinstance(r["duration_s"], int):
            continue
        total += r["duration_s"]
        known += 1
        for p in sorted({f["project"] or "(none)" for f in tasks_of.get(r["ref"], [])}):
            by_project[p] = by_project.get(p, 0) + r["duration_s"]
    return {"since": _iso(min(starts)) if starts else None, "hours": round(total / 3600, 1), "recordings": known,
            "rows": [{"key": k, "hours": round(v / 3600, 1)} for k, v in sorted(by_project.items(), key=lambda kv: (-kv[1], kv[0]))]}


def _claude_code(x: _Ctx) -> dict:
    runs = [r for r in x.rec.runs if r["kind"] == "handoff" and _within(_day(r["started_at"], x.cfg), x.rng)]
    ms = sum(r["duration_ms"] for r in runs if isinstance(r["duration_ms"], int))
    return {"runs": len(runs), "hours": round(ms / 3_600_000, 1)}


# Multi-step work -----------------------------------------------------------------------------------------------------------

def _multi(x: _Ctx) -> dict:
    rels = [r for r in x.rec.relations if r["kind"] == "part_of"]
    since = min((d for d in (_day(r["created_at"], x.cfg) for r in rels) if d), default=None)
    linked: dict[int, list] = {}
    for r in rels:
        if r["removed_at"] is None:
            linked.setdefault(r["dst"], []).append(r)
    rows, reached, closed_in, total = [], 0, 0, 0
    for f in x.counted:
        if not f["has_steps"]:
            continue
        steps = [x.fx[s] for s in f["steps"] if s in x.fx and x.fx[s]["counted"]]
        firsts = [d for d in [_day(r["created_at"], x.cfg) for r in linked.get(f["id"], [])] + [s["created_day"] for s in steps] if d]
        first = min(firsts) if firsts else None
        reached_on = f["close_day"] if f["status"] == "done" else None
        end = f["close_day"] if f["status"] != "open" else x.today
        rows.append({"id": f["id"], "name": f["name"], "steps": len(steps), "closed": sum(1 for s in steps if s["status"] != "open"),
                     "reached_on": _iso(reached_on), "recorded_on": _iso(f["created_day"]), "first_step_on": _iso(first),
                     "span_days": D.elapsed_days(first, end), "at_least": f["status"] == "open", "longterm": f["longterm"],
                     "open": f["status"] == "open"})
        reached += _within(reached_on, x.rng)
        closed_in += sum(1 for s in steps if s["status"] != "open" and _within(s["close_day"], x.rng))
        total += len(steps)
    rows.sort(key=lambda r: (not r["open"], r["reached_on"] or "", r["id"]))
    for r in rows:
        del r["open"]
    alone = [{"id": f["id"], "name": f["name"]} for f in x.counted if f["longterm"] and not f["has_steps"] and f["status"] == "open"]
    return _panel("lived", since, len(rows), (), rows=rows, tasks=len(rows), reached=reached, marked=sum(1 for r in rows if r["longterm"]),
                  steps_closed=closed_in, steps_total=total, longterm_alone=alone)


# Sources -------------------------------------------------------------------------------------------------------------------

def _sources(x: _Ctx) -> dict:
    made = [f for f in x.counted if _within(f["created_day"], x.rng)]
    rows: dict[str, dict] = {}
    for f in made:
        r = rows.setdefault(f["group"] or "(none)", {"key": f["group"] or "(none)", "tasks": 0, "finished": 0, "dropped": 0, "let_go": 0,
                                                    "open": 0, "other": 0, "not_real": 0})
        r["tasks"] += 1
        state = "finished" if f["finished"] else "dropped" if f["dropped"] else "let_go" if f["let_go"] else \
            "open" if f["status"] == "open" else "other"
        r[state] += 1
        r["not_real"] += f["not_real"]
    per_rec: dict[str, list] = {}
    made_ids = {f["id"] for f in made}
    for l in x.rec.links:
        if l["kind"] == "plaud_note" and l["task_id"] in made_ids:
            per_rec.setdefault(l["ref"], []).append(x.fx[l["task_id"]])
    sizes = sorted(len(v) for v in per_rec.values())
    most_ref = min(per_rec, key=lambda r: (-len(per_rec[r]), r)) if per_rec else None
    recs = {"count": len(per_rec), "tasks": sum(sizes), "median": _rank(sizes, 0.5),
            "most": len(per_rec[most_ref]) if most_ref else None,
            "most_finished": sum(1 for f in per_rec[most_ref] if f["finished"]) if most_ref else None}
    return _panel("all", None, len(made), (), rows=sorted(rows.values(), key=lambda r: (-r["tasks"], r["key"])), recordings=recs,
                  not_real=sum(r["not_real"] for r in rows.values()))


# Days from asked to finished -----------------------------------------------------------------------------------------------

def _days_of(x: _Ctx, fs: list) -> dict:
    """Per size: median and 80th percentile by nearest rank of elapsed days, open tasks kept in as never finished (a rank on
    one is None); the share still open after OPEN_AFTER_DAYS; closes with no day left out and counted."""
    keep, left_out = [], 0
    for f in fs:
        if f["status"] == "open":
            keep.append((f, None))
        elif f["finished"]:
            if f["close_day"] is None:
                left_out += 1
            else:
                keep.append((f, f["elapsed"]))
    sizes = {}
    for s in SIZES + (NO_SIZE,):
        vals = sorted((v for f, v in keep if f["size"] == s), key=lambda v: (v is None, v or 0))
        sizes[s] = {"n": len(vals), "median": _rank(vals, 0.5), "p80": _rank(vals, 0.8)}
    cut = x.today - timedelta(days=OPEN_AFTER_DAYS)
    old = [(f, v) for f, v in keep if f["start_day"] is not None and f["start_day"] <= cut]
    still = sum(1 for f, v in old if v is None or v > OPEN_AFTER_DAYS)
    return {"sizes": sizes, "open_after": {"days": OPEN_AFTER_DAYS, "n": still, "of": len(old)}, "left_out": left_out, "n": len(keep)}


def _days(x: _Ctx) -> dict:
    fs = [f for f in x.counted if _within(f["start_day"], x.rng)]
    d = _days_of(x, fs)
    notes = ["no_close_day"] if d["left_out"] else []
    out = _panel("all", None, d["n"], notes, sizes=d["sizes"], open_after=d["open_after"], left_out=d["left_out"], split_rows=None)
    if x.split_on("days"):
        groups: dict[str, list] = {}
        for f in fs:
            groups.setdefault(_key(f, x.split), []).append(f)
        out["split_rows"] = []
        for k in sorted(groups):
            g = _days_of(x, groups[k])
            out["split_rows"].append({"key": k, "sizes": g["sizes"], "open_after": g["open_after"], "left_out": g["left_out"]})
    _tag_note(x, "days", out["notes"])
    return out


# Rhythm --------------------------------------------------------------------------------------------------------------------

def _clip(x: _Ctx, since: date | None) -> tuple[date | None, date]:
    frm, to = x.rng
    if since is None:
        return frm, to
    return (since if frm is None or since > frm else frm), to


def _rhythm(x: _Ctx) -> dict:
    cfg = x.cfg
    closes = {"since": _iso(x.hist), "weekdays": [0] * 7, "hours": [0] * 24, "n": 0, "busiest": None}
    his_hours = [0] * 24
    merged = {(c["batch_id"], c["task_id"]) for c in x.rec.changes if c["field"] == "closed_by" and c["new"] in ("merge", "undo")}
    for c in x.rec.changes:
        if c["void"] or c["field"] != "status" or c["new"] not in ("done", "dropped") or (c["batch_id"], c["task_id"]) in merged:
            continue
        at = _local(c["at"], cfg)
        if at is None or not _within(at.date(), x.rng):
            continue
        closes["weekdays"][at.weekday()] += 1
        closes["hours"][at.hour] += 1
        closes["n"] += 1
        if D.owner_batch(c["source"], c["cause"])[0]:
            his_hours[at.hour] += 1
    if sum(his_hours) >= FLOOR:               # the busiest hour of his own closes, the earliest on a tie
        h = max(range(24), key=lambda i: (his_hours[i], -i))
        closes["busiest"] = {"h1": h, "h2": h + 1, "n": his_hours[h]}
    rec_days = [d for d in (_local(r["start_utc"], cfg) for r in x.rec.recordings) if d]
    recordings = {"since": _iso(min(d.date() for d in rec_days)) if rec_days else None, "weekdays": [0] * 7, "n": 0}
    for d in rec_days:
        if _within(d.date(), x.rng):
            recordings["weekdays"][d.weekday()] += 1
            recordings["n"] += 1
    walk_days = [(_day(w["started_at"], cfg), w["looked"]) for w in x.rec.walks]
    walk_days = [(d, n) for d, n in walk_days if d is not None]
    s_since = min((d for d, _ in walk_days), default=None)
    sittings = {"since": _iso(s_since), "n": 0, "per_week": None, "median_looked": None, "weeks": []}
    if s_since is not None:
        rng = _clip(x, s_since)
        inside = [(d, n) for d, n in walk_days if _within(d, rng)]
        sittings["n"] = len(inside)
        looked = sorted(n for _, n in inside if isinstance(n, int))
        sittings["median_looked"] = _rank(looked, 0.5)
        w = _week0(rng[0], x.ws)
        while w <= rng[1]:
            sittings["weeks"].append({"start": w.isoformat(), "n": sum(1 for d, _ in inside if w <= d <= w + timedelta(days=6))})
            w += timedelta(days=7)
        span = (rng[1] - rng[0]).days + 1
        sittings["per_week"] = round(len(inside) * 7 / span, 1) if span > 0 else None
    sess = [(_day(s["started_at"], cfg), s["mode"]) for s in x.rec.sessions]
    sess = [(d, m) for d, m in sess if d is not None]
    voice = {"since": _iso(min((d for d, _ in sess), default=None)), "review": 0, "talk": 0}
    for d, m in sess:
        if _within(d, x.rng):
            voice["talk" if m == "assist" else "review"] += 1
    carry = [b for b in x.rec.batches if b["undone_at"] is None and isinstance(b["cause"], dict) and "applied_by" in b["cause"]
             and D.owner_batch(b["source"], b["cause"])[0]]
    applies = {"since": _iso(min((d for d in (_day(b["created_at"], cfg) for b in carry) if d), default=None)), "by_voice": 0, "by_hand": 0}
    for b in carry:
        if _within(_day(b["created_at"], cfg), x.rng):
            applies["by_voice" if D.by_voice(b["cause"]) else "by_hand"] += 1
    applies["all"] = applies["by_voice"] + applies["by_hand"]
    keep = followups.keep_days(cfg)
    took = {r["task_id"]: r["bucket"] for r in x.rec.time if r["kind"] == "took"}
    why = {r["task_id"]: r["answer"] for r in x.rec.answers if r["kind"] == "dropped"}
    fu_days = [_day(r["made_at"], cfg) for r in x.rec.followups]
    fu = {"since": _iso(min((d for d in fu_days if d), default=None)), "made": 0, "answered": 0, "unsure": 0, "passed": 0, "waiting": 0}
    for r, d in zip(x.rec.followups, fu_days):
        if not _within(d, x.rng):
            continue
        fu["made"] += 1
        got = (took if r["kind"] == "took" else why).get(r["task_id"])
        if got == "unsure":
            fu["unsure"] += 1
        elif got is not None:
            fu["answered"] += 1
        elif d is not None and (x.today - d).days > keep:
            fu["passed"] += 1
        else:
            fu["waiting"] += 1
    return _panel("lived", x.hist, closes["n"], (), closes=closes, recordings=recordings, sittings=sittings, voice=voice,
                  applies=applies, followups=fu)


# People --------------------------------------------------------------------------------------------------------------------

def _people(x: _Ctx) -> dict:
    touched_days: dict[int, bool] = {}
    for c in x.rec.changes:
        if not c["void"] and _within(_day(c["at"], x.cfg), x.rng):
            touched_days[c["task_id"]] = True
    touched = [f for f in x.counted if touched_days.get(f["id"]) or _within(f["created_day"], x.rng) or _within(f["close_day"], x.rng)]
    first_seen: dict[str, date] = {}
    for f in x.counted:
        p = (f["counterpart"] or "").strip()
        if p and f["created_day"] and (p not in first_seen or f["created_day"] < first_seen[p]):
            first_seen[p] = f["created_day"]
    owe = {(f["counterpart"] or "").strip() for f in touched} - {""}
    owed = [f for f in touched if (f["counterpart"] or "").strip()]
    per: dict[str, dict] = {}
    for f in owed:
        p = f["counterpart"].strip()
        r = per.setdefault(p, {"name": _name_of(p), "tasks": 0, "finished": 0, "open": 0})
        r["tasks"] += 1
        r["finished"] += f["finished"]
        r["open"] += f["status"] == "open"
    rows = sorted(per.items(), key=lambda kv: (-kv[1]["tasks"], kv[0]))[:4]
    waits: dict[str, dict] = {}                     # stats by voice (1v): the people he waits on most, for at most two names aloud
    for f in touched:
        p = (f["waiting_on"] or "").strip()
        if p:
            who = _name_of(p)                       # one row a name ("Ann <a@b.c>" and "Ann" are one); an address alone its own
            r = waits.setdefault(who or p, {"name": who, "tasks": 0, "open": 0})
            r["tasks"] += 1
            r["open"] += f["status"] == "open"
    wait_rows = sorted(waits.items(), key=lambda kv: (-kv[1]["tasks"], kv[0]))[:4]
    return _panel("all", None, len(owed), (), owe=len(owe), owe_new=sum(1 for p in owe if _within(first_seen.get(p), x.rng)),
                  wait_on=len(waits),                # one a name, as `wait_rows` (1v fix pass: the two counts agree)
                  owed={"tasks": len(owed), "finished": sum(1 for f in owed if f["finished"]), "dropped": sum(1 for f in owed if f["dropped"]),
                        "open": sum(1 for f in owed if f["status"] == "open")},
                  rows=[r for _, r in rows], wait_rows=[r for _, r in wait_rows])


# What Claude proposed ------------------------------------------------------------------------------------------------------

def proposal_kind(e: dict) -> str:
    """Which kind of offer an evidence row is (PROPOSAL_KINDS), from what its writer put in it."""
    ref = _json(e.get("ref"), None)
    if e["kind"] == "filing":
        return "filing"
    if e["kind"] == "link_suggestion":
        return "recording" if isinstance(ref, dict) and ref.get("signal") == "recording" else "links"
    if e["kind"] == "proposal":
        if e.get("account") == "ripple":
            return "ripple"
        if not isinstance(ref, dict):
            return "other"
        return "mail" if "mail" in ref else "planner"
    return "other"


def _claude(x: _Ctx) -> dict:
    cfg = x.cfg
    undone_ids = set()
    for c in x.rec.changes:
        if c["void"] and c["field"] == "evidence" and isinstance(c["new"], dict) and c["new"].get("verdict") == "applied":
            undone_ids.add(c["new"].get("evidence_id"))
    rows = {k: {"offered": 0, "accepted": 0, "dismissed": 0, "undone": 0} for k in PROPOSAL_KINDS}
    for e in x.rec.evidence:
        if not _within(_day(e["at"], cfg), x.rng):
            continue
        r = rows[proposal_kind(e)]
        r["offered"] += 1
        r["accepted"] += e["verdict"] == "applied"
        r["dismissed"] += e["verdict"] == "dismissed"
        r["undone"] += e["verdict"] != "applied" and e["id"] in undone_ids
    changes_by: dict[str, int] = {}
    for c in x.rec.changes:
        if c["void"] or not _within(_day(c["at"], cfg), x.rng):
            continue
        his = D.owner_batch(c["source"], c["cause"])[0]
        k = ("own_voice" if D.by_voice(c["cause"]) else "own_hand") if his else (D.source_group(c["source"]) or "(none)")
        changes_by[k] = changes_by.get(k, 0) + 1
    act = [r for r in x.rec.cards_activity if _within(_iso_day(r["day"]), x.rng)]
    cards = {"made": 0, "accepted": 0, "discarded": 0, "expired": 0}
    lookups = {"asked": 0, "asked_first": 0, "sent": 0, "ended": {}}
    egress: dict[str, int] = {}
    for r in act:
        c = r["counts"]
        cd = c.get("cards") if isinstance(c.get("cards"), dict) else {}
        made = cd.get("made") if isinstance(cd.get("made"), dict) else {}
        cards["made"] += sum(v for v in made.values() if isinstance(v, int))
        for k in ("accepted", "discarded", "expired"):
            cards[k] += cd.get(k, 0) if isinstance(cd.get(k), int) else 0
        lk = c.get("lookups") if isinstance(c.get("lookups"), dict) else {}
        for k in ("asked", "asked_first", "sent"):
            lookups[k] += lk.get(k, 0) if isinstance(lk.get(k), int) else 0
        for k, v in (lk.get("ended") or {}).items() if isinstance(lk.get("ended"), dict) else ():
            if isinstance(v, int):
                lookups["ended"][k] = lookups["ended"].get(k, 0) + v
        eg = c.get("egress") if isinstance(c.get("egress"), dict) else {}
        for k, v in (eg.get("kind") or {}).items() if isinstance(eg.get("kind"), dict) else ():
            if isinstance(v, int):
                egress[k] = egress.get(k, 0) + v
    staged = 0
    for b in x.rec.batches:
        if b["undone_at"] is None and _within(_day(b["created_at"], cfg), x.rng) and isinstance(b["cause"], dict):
            sb = b["cause"].get("staged_by")
            if isinstance(sb, dict) and isinstance(sb.get("assistant"), int):
                staged += sb["assistant"]
    hand = {k: 0 for k in HANDOFF_COUNTS}
    for h in x.rec.handoffs:
        hand["drafted"] += _within(_day(h["created_at"], cfg), x.rng)
        hand["copied"] += _within(_day(h["copied_at"], cfg), x.rng)
        hand["sent"] += _within(_day(h["sent_at"], cfg), x.rng)
        if h["state"] in ("finished", "failed", "stopped", "lost") and _within(_day(h["created_at"], cfg), x.rng):
            hand[h["state"]] += 1
    req = {k: 0 for k in REQUEST_COUNTS}
    for r in x.rec.requests:
        if not _within(_day(r["made_at"], cfg), x.rng) or not r["outcome"]:
            continue
        if r["outcome"] in REQUEST_COUNTS:
            req[r["outcome"]] += 1
        elif r["outcome"] not in REQUEST_NOT_MACHINE:
            req["machine_refused"] += 1
    a_since = min((d for d in (_iso_day(r["day"]) for r in x.rec.cards_activity) if d), default=None)
    assistant = {"since": _iso(a_since), "cards": cards, "lookups": lookups, "egress": egress, "egress_total": sum(egress.values()),
                 "staged_applied": staged,
                 "handoffs": hand, "requests": req}
    offered = sum(r["offered"] for r in rows.values())
    return _panel("lived", x.hist, offered, (), rows=rows, offered=offered, accepted=sum(r["accepted"] for r in rows.values()),
                  changes_by=changes_by, assistant=assistant)


# Your estimates ------------------------------------------------------------------------------------------------------------

def _estimates(x: _Ctx) -> dict:
    pool = [f for f in x.counted if f["finished"] and not f["has_steps"] and _answered(f)]
    order = {b: i for i, b in enumerate(D.TIME_BUCKETS)}
    floor = D.min_answers(x.cfg)["private"]
    bounds = D.time_bounds(x.cfg)
    sizes = {}
    for s in SIZES:
        bs = sorted((f["answer"]["bucket"] for f in pool if f["size"] == s), key=order.get)
        start = D.start_interval(s, x.cfg)        # what the capture prompt means by the size, as an answer's key (L: none)
        meant = next((b for b in D.TIME_BUCKETS if start is not None and bounds[b] == start), None)
        sizes[s] = {"n": len(bs), "lo_bucket": _rank(bs, 0.25), "hi_bucket": _rank(bs, 0.75), "meant": meant}
    longest = None
    if pool:
        g = min(pool, key=lambda f: (-order[f["answer"]["bucket"]], -(f["elapsed"] if f["elapsed"] is not None else -1), f["id"]))
        longest = {"id": g["id"], "bucket": g["answer"]["bucket"], "elapsed": g["elapsed"]}
    days = [d for d in (_day(r["at"], x.cfg) for r in x.rec.time if r["kind"] == "took") if d]
    return _panel("lived", min(days) if days else None, len(pool), (), answers=len(pool), sizes=sizes,
                  large={"n": sizes["L"]["n"], "needed": floor}, longest=longest)


# Curiosities ---------------------------------------------------------------------------------------------------------------

def _curio(x: _Ctx) -> dict:
    done = [f for f in x.counted if f["finished"] and _within(f["close_day"], x.rng)]
    lived = [f for f in done if f["elapsed"] is not None]
    longest = min(lived, key=lambda f: (-f["elapsed"], f["id"])) if lived else None
    firm = [f for f in done if f["commitment"] in ("outside", "own", "accepted") and f["learned_on"] is not None]
    fast = min(firm, key=lambda f: ((f["close_day"] - f["learned_on"]).days, f["id"])) if firm else None
    recs: dict[int, set] = {}
    for m in x.rec.mentions:
        if m["source_kind"] == "plaud" and m["source_ref"] and _within(_day(m["at"], x.cfg), x.rng) and m["task_id"] in x.fx \
                and x.fx[m["task_id"]]["counted"]:
            recs.setdefault(m["task_id"], set()).add(m["source_ref"])
    mm = min(recs, key=lambda i: (-len(recs[i]), i)) if recs else None
    srcs = _sources(x)["recordings"]
    by_day = ("on_time", "within_day", "late")       # outcomes judged by the day; each class apart, a date only heard in neither
    same = {}
    for name, classes in (("outside", OUTSIDE_CLASS), ("own", OWN_CLASS)):
        judged = [f for f in done if f["commitment"] in classes and f["outcome"] in by_day]
        same[name] = {"n": sum(1 for f in judged if f["close_day"] == f["due"]["day"]), "of": len(judged)}
    order = {b: i for i, b in enumerate(D.TIME_BUCKETS)}
    answered = [f for f in done if _answered(f)]
    la = min(answered, key=lambda f: (-order[f["answer"]["bucket"]], f["id"])) if answered else None
    return _panel("all", None, len(done), (),
                  longest_lived={"id": longest["id"], "days": longest["elapsed"]} if longest else None,
                  fastest_firm={"id": fast["id"], "days": max(0, (fast["close_day"] - fast["learned_on"]).days)} if fast else None,
                  most_mentioned={"id": mm, "n": len(recs[mm])} if mm is not None and len(recs[mm]) >= 2 else None,
                  recording_most={"tasks": srcs["most"], "finished": srcs["most_finished"]} if srcs["most"] else None,
                  same_day=same,
                  longest_answered={"id": la["id"], "bucket": la["answer"]["bucket"]} if la else None)


PANEL_FNS = {"flow": _flow, "follow": _follow, "where": _where, "multi": _multi, "sources": _sources, "days": _days,
             "rhythm": _rhythm, "people": _people, "claude": _claude, "estimates": _estimates, "curio": _curio}


# ---- compute and run --------------------------------------------------------------------------------------------------------

def _earliest(fx: dict) -> date | None:
    """The earliest day the data holds: the earliest of the tasks' created, due and closed days (None with no data)."""
    days = [d for f in fx.values() for d in (f["created_day"], f["due"]["day"], f["raw_close_day"]) if isinstance(d, date)]
    return min(days) if days else None


def _clamp(params: dict, fx: dict, today: date, cfg) -> None:
    """A custom period's `from` starts no earlier than the earliest day the data holds (`_earliest`, from the one read), and a
    custom period with no `from` starts there; the day is written back into `params`, so every caller says the day the
    figures cover. With no data at all, the period's last day."""
    if params["period"] != "custom":
        return
    frm, to = D.period_range("custom", today, cfg, _iso_day(params.get("from")), _iso_day(params.get("to")))
    earliest = _earliest(fx) or to
    if frm is None or frm < earliest:
        params["from"], params["to"] = _iso(min(earliest, to)), _iso(to)     # `to` as read, so a reversed pair stays in order

def compute(rec: Record, cfg, params: dict, today: date, audience: str = "private") -> dict:
    """Every asked panel's figures for the period: numbers, days and ids, never a sentence. Only the private audience exists
    in this stage."""
    if audience != "private":
        raise ValueError("only the private audience exists in stage 1s")
    params = normalise(params, today, cfg)
    fx = facts(rec, cfg, today)
    _clamp(params, fx, today, cfg)
    x = _Ctx(rec, fx, cfg, params, today)
    created = [f["created_day"] for f in fx.values() if f["created_day"]]
    snaps = sorted(x.snap_days)
    return {"params": params,
            "range": {"from": _iso(x.rng[0]), "to": _iso(x.rng[1]),
                      "before": [_iso(x.before[0]), _iso(x.before[1])] if params["compare"] and x.before else None},
            "coverage": {"from": _iso(min(created)) if created else None, "to": _iso(today), "earliest": _iso(_earliest(fx)),
                         "history_since": _iso(x.hist),
                         "imported": any(f["imported"] for f in fx.values()), "snapshot_since": snaps[0] if snaps else None},
            "panels": {p: PANEL_FNS[p](x) for p in params["panels"]}}


def run(conn, cfg, params: dict | None, today: date) -> dict:
    """read + normalise + compute: what every caller calls."""
    return compute(read(conn, cfg), cfg, normalise(params, today, cfg), today)


def time_waiting(conn, cfg, params: dict | None, today: date, cap: int = 50) -> dict:
    """"How long did these take?": finished work closed in the period (all time: every one), no task with steps and no Canvas
    zero, as `waiting` (no live answer) and `answered` (with its bucket, "Not sure" included), largest size first, then the
    newest close; at most `cap` of each, with the totals."""
    rec = read(conn, cfg)
    p = normalise(params, today, cfg)
    fx = facts(rec, cfg, today)
    names = {t["id"]: t["name"] for t in rec.tasks}
    frm = _iso_day(p.get("from")) if p["period"] == "custom" else None
    to = _iso_day(p.get("to")) if p["period"] == "custom" else None
    rng = D.period_range(p["period"], today, cfg, frm, to)
    rank = {"L": 0, "M": 1, "S": 2, "XS": 3, NO_SIZE: 4}
    waiting, answered = [], []
    for f in fx.values():
        if not f["counted"] or not f["finished"] or f["has_steps"]:
            continue
        if not (_within(f["close_day"], rng) or (rng[0] is None and f["close_day"] is None)):
            continue
        row = {"id": f["id"], "name": names.get(f["id"]), "effort": f["effort"], "project": f["project"], "closed_on": _iso(f["close_day"])}
        if f["answer"]:
            answered.append(dict(row, bucket=f["answer"]["bucket"]))
        else:
            waiting.append(row)
    key = lambda r: (rank.get(r["effort"] if r["effort"] in SIZES else NO_SIZE), -(date.fromisoformat(r["closed_on"]).toordinal() if r["closed_on"] else 0), r["id"])
    waiting.sort(key=key)
    answered.sort(key=key)
    return {"waiting": waiting[:cap], "answered": answered[:cap], "total_waiting": len(waiting), "total_answered": len(answered)}
