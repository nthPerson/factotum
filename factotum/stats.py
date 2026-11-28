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

from . import definitions as D, followups, tags as TG, visibility as V
from .batches import PLAN_FIELD, TAG_FIELD
from . import kinds  # noqa: F401  (the Rhythm panel reads the walks table by its kind in SQL: every such module loads the registry)

PANELS = ("flow", "follow", "where", "kinds", "signals", "multi", "sources", "days", "rhythm", "people", "claude", "estimates", "curio")
SPLITS = ("none", "project", "area", "source", "type", "skill", "signal")    # 1b added the three tag splits
TAG_SPLITS = ("type", "skill", "signal")                # the tag lists a split may name; `tags_missing` while no counted task has it set
SPLIT_PANELS = ("flow", "follow", "where", "days")
FIGURES = ("flow", "finished", "follow_through", "went_past", "effort", "meetings", "kinds", "skills", "signals", "goals",
           "sources", "turnaround", "reviews", "people", "estimates", "proposed")   # the tool's `figure` (spec §9.1.2), set once
FLOOR = 10                                              # a rate only over at least this many resolved
OPEN_AFTER_DAYS = 14
NOTES = ("estimate", "not_yet_checked", "checked", "large_beside", "below_large_only", "at_least", "no_close_day", "changeover",
         "how_unknown", "drop_day_unknown", "import_sorted", "below_floor", "imported_days", "approximate", "part_weeks",
         "tags_missing", "several_each")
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
# Task stats 1b: the signals counted from the record (design §4.6), in this order; computed on read, never stored
COUNTED_SIGNALS = ("c_outside", "c_own", "c_waiting", "c_step", "c_by_hand", "c_delivered", "c_short")
DELIVERABLE = "deliverable"                             # a model-read signal never a row or a split key of its own (§4.6)
LEAD_TYPES = ("leading", "teaching", "presenting", "planning")     # the Signals panel's `lead_share`
BY_HAND_GROUPS = ("hand", "chat", "claude")
SHORT_NOTICE_DAYS = 2
UNTAGGED = "(untagged)"                                 # a split key: the task's list was never set ("(none)": set, and empty)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# Stage 2, the public audience: the panels a public compute gives, whatever was asked (`months` is no private panel)
PUBLIC_PANELS = ("flow", "follow", "where", "kinds", "signals", "multi", "months")
# Stage 3, the resume audience: the same panels, split by project (its five additions are computed under it alone)
RESUME_PANELS = PUBLIC_PANELS
AUDIENCES = ("private", "public", "resume")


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
    tags: list = field(default_factory=list)            # live task_tags rows (task stats 1b): their batch not undone
    tags_added: object = None                           # the settings row state.tags.added's value (the lists he accepted)
    audience: str = "private"                           # stage 2: "public" (or "resume") only on a record `select` made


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
    Twenty-one SELECTs (and the PRAGMAs around them), whatever the number of tasks (1b added the live tags and the lists he
    accepted). Writes nothing."""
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
        fields_of: dict[int, set] = {}
        for c in rec.changes:
            fields_of.setdefault(c["batch_id"], set()).add(c["field"])
        for b in rec.batches:                                # the planned day (C9): a batch that only planned is no Apply of the list
            b["plan_only"] = fields_of.get(b["id"]) == {PLAN_FIELD}     # (Rhythm's `applies`, a private panel; `select` keeps no such key)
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
        # task stats 1b: a task_tags row is live only while its batch is not undone (an older build's undo leaves the row)
        rec.tags = _select(conn, "SELECT t.task_id, t.list, t.key FROM task_tags t JOIN batches b ON b.id = t.batch_id "
                                 "WHERE b.undone_at IS NULL ORDER BY t.rowid")
        added = _select(conn, f"SELECT value_json FROM settings WHERE key = '{TG.ADDED_KEY}'")
        rec.tags_added = _json(added[0]["value_json"], None) if added else None
        return rec
    finally:
        if not was:
            conn.execute("PRAGMA query_only = OFF")


# ---- the public audience: select (task stats stage 2) -----------------------------------------------------------------------
# What `select` does to each table of the Record (the security core of stage 2, design §11.1 and §11.2 step 1): a task of a
# project `none` for the audience is gone with every row that names it; a kept task's project is its public key (a detail
# slug or visibility.OTHER); every free-text value is blanked; a code, a day, a number and an id are kept, each checked for
# its shape (a value of the wrong shape is None). A column `facts` / `compute` reads for no number is blanked or its rows
# emptied. The table is in tests/test_public_select.py's docstring and the stage's report.

KEPT_CHANGE_FIELDS = D.TAKING_ON + ("status", "effort", "project", "tags", "time", "answer", "snoozed_until", "completed_at")
NO_VALUE_FIELDS = ("created", "reminder")      # kept rows whose values hold text (a create's name and people, a reminder's label)
OTHER_SOURCE = "(other)"                       # a task source the figures read nothing from (§4.1's table and the outside ones)
_CODE_RE = re.compile(r"[A-Za-z0-9_-]{1,40}")                 # a status, a size, a closer, a kind, a bucket, an answer, a key
_STAMP_RE = re.compile(r"[0-9][0-9TZ:.+ -]{0,39}")            # a day or an instant: digits and their punctuation only
CAUSE_KEYS = ("applied_by", "by", "staged_by", "card")         # what `definitions.owner_batch`, `by_voice` and the panels read


def _code(v):
    return v if isinstance(v, str) and _CODE_RE.fullmatch(v) else None


def _stamp(v):
    return v if isinstance(v, str) and _STAMP_RE.fullmatch(v) else None


def _number(v):
    return v if isinstance(v, (int, float)) or v is None else None


def _scalar(v):
    """A kept change value: a number, a code or a stamp; a dict or list of them (a record's {kind, bucket, how}); else None."""
    if v is None or isinstance(v, (bool, int, float)):
        return v
    if isinstance(v, str):
        return v if (_CODE_RE.fullmatch(v) or _STAMP_RE.fullmatch(v)) else None
    if isinstance(v, dict):
        return {k: _scalar(x) for k, x in v.items() if isinstance(k, str) and _CODE_RE.fullmatch(k)}
    if isinstance(v, (list, tuple)):
        return [_scalar(x) for x in v]
    return None


def _cause(c):
    """A batch's cause cut to the keys the figures read: codes, and `staged_by`'s {origin: count}."""
    if not isinstance(c, dict):
        return None
    out: dict = {}
    for k in ("applied_by", "by"):
        if k in c:
            out[k] = _code(c[k])
    if isinstance(c.get("staged_by"), dict):
        out["staged_by"] = {k: v for k, v in c["staged_by"].items() if isinstance(k, str) and _CODE_RE.fullmatch(k)
                            and isinstance(v, int)}
    if c.get("card") is not None:
        out["card"] = True
    return out


def _source(s, known: frozenset, outside_groups: frozenset):
    """A task's source as the figures read it: one of `definitions.SOURCE_GROUPS`' names or an outside source, kept; any
    other is OTHER_SOURCE (its group is read by nothing); None stays None."""
    if not isinstance(s, str):
        return None
    if s.strip() in known or D.source_group(s) in outside_groups:
        return s
    return OTHER_SOURCE


def _change_value(field_: str, v, key_of):
    if field_ in NO_VALUE_FIELDS or field_ not in KEPT_CHANGE_FIELDS:
        return None
    if field_ == "project":
        return key_of(v)
    if field_ == TAG_FIELD:
        if not isinstance(v, dict):
            return None
        return {lst: [k for k in ks if isinstance(k, str) and TG.KEY_RE.fullmatch(k)] if isinstance(ks, list) else None
                for lst, ks in v.items() if lst in TG.LISTS}
    return _scalar(v)


def select(rec: Record, cfg, audience: str) -> Record:
    """A NEW Record for `audience` ("public" or "resume", each read from its own settings), the input untouched: only the
    tasks whose project is `detail` or `aggregate` for the audience, each project mapped to its key for that audience (a
    slug or `other`), every free-text value blanked, and every row of another table that names a task gone unless that task
    is kept (a relation unless both ends are). `compute(..., audience=...)` takes only a record made here for the same
    audience."""
    if audience not in V.AUDIENCES:
        raise ValueError(f"no such audience: {audience!r}")
    wrong = V.problems(cfg, audience)
    if wrong:                                           # fail closed for any caller: the build says the same first
        raise ValueError(wrong[0])
    keys = {name: V.public_key(cfg, audience, name) for name in V.of(cfg, audience)}

    def key_of(project):
        return keys.get(project) if isinstance(project, str) else None

    known = frozenset(D.SOURCE_GROUPS)
    outside_groups = frozenset(D.source_group(s) for s in D.outside_sources(cfg))
    out = Record(audience=audience)
    kept: set[int] = set()
    for t in rec.tasks:
        k = key_of(t.get("project"))
        if k is None:
            continue
        kept.add(t["id"])
        out.tasks.append({
            "id": t["id"], "name": "", "project": k, "area": None, "status": _code(t["status"]),
            "longterm": _number(t["longterm"]), "due": _stamp(t["due"]), "hard": _number(t["hard"]), "effort": _code(t["effort"]),
            "source": _source(t["source"], known, outside_groups),
            "counterpart": "x" if (t.get("counterpart") or "").strip() else None,
            "waiting_on": "x" if (t.get("waiting_on") or "").strip() else None,
            "created_at": _stamp(t["created_at"]), "completed_at": _stamp(t["completed_at"]), "closed_by": _code(t["closed_by"])})
    for b in rec.batches:
        out.batches.append({"id": b["id"], "created_at": _stamp(b["created_at"]), "applied_at": _stamp(b["applied_at"]),
                            "undone_at": _stamp(b["undone_at"]), "source": _code(b["source"]), "cause": _cause(b["cause"])})
    cause_of = {b["id"]: b["cause"] for b in out.batches}
    for c in rec.changes:
        if c["task_id"] not in kept:
            continue
        out.changes.append({"id": c["id"], "batch_id": c["batch_id"], "task_id": c["task_id"], "field": c["field"],
                            "old": _change_value(c["field"], c["old"], key_of), "new": _change_value(c["field"], c["new"], key_of),
                            "at": _stamp(c["at"]), "source": _code(c["source"]), "cause": cause_of.get(c["batch_id"]),
                            "void": c["void"]})
    # A relation is kept when both ends are. One exception, so a hidden task moves no figure: a kept task merged into a hidden
    # one (an ACTIVE `same_as` whose `src` is kept: `facts` reads its `src` as merged away and never counts it) keeps that
    # relation with `dst` None. Dropping it would count the merged task; dropping the task too would lose the goal it is a
    # step of its `has_steps`. A chain needs nothing more: each kept `src` keeps its own relation.
    out.relations = [{"id": r["id"], "src": r["src"], "dst": r["dst"] if r["dst"] in kept else None, "kind": _code(r["kind"]),
                      "created_at": _stamp(r["created_at"]), "removed_at": _stamp(r["removed_at"])}
                     for r in rec.relations if r["src"] in kept and (r["dst"] in kept or (r["kind"] == "same_as" and r["removed_at"] is None))]
    # A recording's ref, a link's ref and a mention's ref are someone else's ids: each becomes an ordinal, the same one
    # wherever the same ref stands (Where it went's meetings and the Sources panel group by it); a recording only while a
    # kept task is linked to it (a hidden project's meeting is no hour of the public page).
    refs: dict[str, str] = {}

    def ref_of(r):
        if not isinstance(r, str) or not r:
            return ""
        return refs.setdefault(r, f"r{len(refs) + 1}")

    out.links = [{"task_id": l["task_id"], "kind": _code(l["kind"]), "ref": ref_of(l["ref"])} for l in rec.links if l["task_id"] in kept]
    # `facts` reads "the install has an imported era" from any `notion_page` link; when every one sits on a hidden task, the
    # fact is carried by one link of no task, so a kept task made before the history stays imported as it is privately
    if any(l["kind"] == "notion_page" for l in rec.links) and not any(l["kind"] == "notion_page" for l in out.links):
        out.links.append({"task_id": None, "kind": "notion_page", "ref": ""})
    linked = {l["ref"] for l in rec.links if l["task_id"] in kept and l["kind"] == "plaud_note"}
    out.recordings = [{"ref": ref_of(r["ref"]), "start_utc": _stamp(r["start_utc"]), "duration_s": _number(r["duration_s"]),
                       "seen_at": _stamp(r["seen_at"])} for r in rec.recordings if r["ref"] in linked]
    out.mentions = [{"task_id": m["task_id"], "source_kind": _code(m["source_kind"]), "source_ref": ref_of(m["source_ref"]),
                     "at": _stamp(m["at"])} for m in rec.mentions if m["task_id"] in kept]
    out.canvas = [{"task_id": c["task_id"], "state": None, **{k: _number(c[k]) for k in ("excused", "graded", "submitted",
                   "marked_complete", "late", "missing", "zero_unsubmitted")},
                   "submitted_seen": _stamp(c["submitted_seen"]), "graded_seen": _stamp(c["graded_seen"])}
                  for c in rec.canvas if c["task_id"] in kept]
    out.time = [{"task_id": r["task_id"], "kind": _code(r["kind"]), "bucket": _code(r["bucket"]), "lo_min": _number(r["lo_min"]),
                 "hi_min": _number(r["hi_min"]), "at": _stamp(r["at"])} for r in rec.time if r["task_id"] in kept]
    out.answers = [{"task_id": r["task_id"], "kind": _code(r["kind"]), "answer": _code(r["answer"]), "at": _stamp(r["at"])}
                   for r in rec.answers if r["task_id"] in kept]
    out.followups = [{"kind": _code(r["kind"]), "task_id": r["task_id"], "made_at": _stamp(r["made_at"])}
                     for r in rec.followups if r["task_id"] in kept]
    out.tags = [{"task_id": r["task_id"], "list": _code(r["list"]), "key": r["key"] if isinstance(r["key"], str)
                 and TG.KEY_RE.fullmatch(r["key"]) else None} for r in rec.tags if r["task_id"] in kept]
    # evidence, runs, sessions, walks, handoffs, requests, cards_activity, counts and days stay empty: no public panel reads
    # them, and the snapshot's days and counts were taken over every project (a public Flow rebuilds "open at the start")
    if isinstance(rec.tags_added, dict):                # the lists he accepted: keys and his names, never a description
        out.tags_added = {lst: [{k: e[k] for k in ("key", "name", "public_name") if k in e} for e in v if isinstance(e, dict)]
                          for lst, v in rec.tags_added.items() if lst in TG.CONFIG_LIST.values() and isinstance(v, list)}
    return out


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


def _keys(f: dict, split: str) -> list[str]:
    """The split keys a task counts under: one for project, area, source and type; every key for skill and signal (signal:
    the model-read ones but `deliverable`). A tag list set and empty is "(none)"; a list never set is "(untagged)", so an
    untagged task is never under a key of the list."""
    if split == "project":
        return [f["project"] or "(none)"]
    if split == "area":
        return [f["area"] or "(none)"]
    if split in TAG_SPLITS:
        ks = f["tags"][split]
        if ks is None:
            return [UNTAGGED]
        ks = [k for k in ks if not (split == "signal" and k == DELIVERABLE)]
        return (ks[:1] if split == "type" else ks) or ["(none)"]
    return [f["group"] or "(none)"]


def _groups(fs: list, split: str) -> tuple[dict[str, list], bool]:
    """({key: tasks}, whether a task counts under more than one key: the note `several_each`)."""
    groups: dict[str, list] = {}
    several = False
    for f in fs:
        ks = _keys(f, split)
        several = several or len(ks) > 1
        for k in ks:
            groups.setdefault(k, []).append(f)
    return groups, several


def _tag_lists(rec: Record, cfg) -> dict[str, list]:
    """The effective tag lists (`tags.lists_from`: the file's, plus what he accepted, less retired keys), from the one read."""
    return TG.lists_from(cfg, rec.tags_added)


def _task_tags(rec: Record, cfg) -> dict[int, dict[str, tuple | None]]:
    """{task id: {list: keys | None}}: None while the list was never SET (no `tags` change of a batch not undone names it, as
    `tags.state` reads it); else the live keys, a retired key counted under its replacement, a key in no effective list
    left out, each once, in the order written."""
    eff = {lst: {e.key for e in es} for lst, es in _tag_lists(rec, cfg).items()}
    gone = TG.retired(cfg)
    set_: dict[int, set] = {}
    for c in rec.changes:
        if c["field"] == TAG_FIELD and not c["void"] and isinstance(c["new"], dict):
            set_.setdefault(c["task_id"], set()).update(k for k in c["new"] if k in TG.LISTS)
    live: dict[tuple[int, str], list[str]] = {}
    for r in rec.tags:
        live.setdefault((r["task_id"], r["list"]), []).append(r["key"])
    out: dict[int, dict] = {}
    for tid, lists in set_.items():
        per = {}
        for lst in TG.LISTS:
            if lst not in lists:
                per[lst] = None
                continue
            keys: list[str] = []
            for k in live.get((tid, lst), []):
                seen = set()
                while (lst, k) in gone and k not in seen:          # a chain of retirements, never a loop
                    seen.add(k)
                    k = gone[(lst, k)]
                if k in eff[lst] and k not in keys:
                    keys.append(k)
            per[lst] = tuple(keys)
        out[tid] = per
    return out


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
    step_made: dict[int, list] = {}                     # a step's active part_of links: the owner's days they were made (1b)
    for r in rec.relations:
        if r["kind"] == "part_of" and r["removed_at"] is None:
            steps_of.setdefault(r["dst"], []).append(r["src"])
            goal_of.setdefault(r["src"], r["dst"])
            step_made.setdefault(r["src"], []).append(_day(r["created_at"], cfg))
    tag_of = _task_tags(rec, cfg)
    untagged = {lst: None for lst in TG.LISTS}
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
        tg = tag_of.get(tid, untagged)
        finished = counted and D.finished(t, cv, by_hand=by_hand)
        outcome = D.outcome(t, **kw) if dated else None
        signals = []                                    # §4.6, counted from the record (1b)
        if commitment == "outside":
            signals.append("c_outside")
        if commitment in ("own", "accepted", "undated"):
            signals.append("c_own")
        if (t["counterpart"] or "").strip():
            signals.append("c_waiting")
        made, closed_on = step_made.get(tid, []), cday or (_day(t["completed_at"], cfg) if status in CLOSED else None)
        if made and (status not in CLOSED or any(d is not None and closed_on is not None and d <= closed_on for d in made)):
            signals.append("c_step")                    # an active part_of from it, made before it closed (an open task: any)
        if group in BY_HAND_GROUPS:
            signals.append("c_by_hand")
        if finished and DELIVERABLE in (tg["signal"] or ()):
            signals.append("c_delivered")
        # a dated COMMITMENT finished on time (§4.6): a date he only heard is no commitment (§4.1), so it is never short notice
        if commitment in ("outside", "own", "accepted") and outcome == "on_time" and firm and counted_day is not None \
                and learned is not None and counted_day <= learned + timedelta(days=SHORT_NOTICE_DAYS):
            signals.append("c_short")
        out[tid] = {
            "id": tid, "name": t["name"], "status": status, "closed_by": t["closed_by"], "effort": t["effort"], "size": _size(t),
            "project": t["project"], "area": t["area"], "source": t["source"], "longterm": bool(t["longterm"]),
            "counterpart": t["counterpart"], "waiting_on": t["waiting_on"],
            "overdue": status == "open" and D.due_class(t, today, cfg) == "overdue",
            "counted": counted, "imported": imported, "sorted_by_import": t["closed_by"] == "import",
            "changeover": changeover, "close_day": cday, "raw_close_day": _day(t["completed_at"], cfg) if status in CLOSED else None,
            "group": group, "learned_on": learned, "created_day": created_day, "start_day": start,
            "finished": finished,
            "dropped": counted and status == "dropped" and t["closed_by"] not in NOT_A_DROP,
            "let_go": counted and status in ("faded", "lapsed") and t["closed_by"] == D.LIFECYCLE_CLOSER,
            "due": dc, "commitment": commitment,
            "outcome": outcome,
            "days_late": D.days_late(t, **kw) if dated else None,
            "has_steps": tid in steps_of, "steps": list(steps_of.get(tid, [])), "goal_of": goal_of.get(tid),
            "answer": answer, "drop_reason": dropped_why.get(tid), "not_real": dropped_why.get(tid) == "not_real",
            "elapsed": D.elapsed_days(start, cday), "by_hand_close": by_hand, "canvas": cv,
            "tags": dict(tg), "counted_signals": tuple(signals),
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

    def __init__(self, rec: Record, fx: dict, cfg, params: dict, today: date, public: bool = False, audience: str = "private"):
        self.rec, self.fx, self.cfg, self.params, self.today = rec, fx, cfg, params, today
        # stage 3: "resume" only on a record selected for it; its five additions are computed only when it is set
        self.audience = audience if audience in ("public", "resume") else ("public" if public else "private")
        self.resume = self.audience == "resume"
        self.public = self.audience != "private"        # stage 2: the public additions, under either selected audience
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
        self.lists = _tag_lists(rec, cfg)
        # a tag list is "set" somewhere when a counted task has it set (empty or not); until then nothing is split by it
        self.tags_set = {lst: any(f["tags"][lst] is not None for f in self.counted) for lst in TG.LISTS}

    def split_on(self, panel: str) -> bool:
        """Whether the panel is split: a split it takes, and for a tag split, a list some counted task has set (with none, the
        panel is as it was, carrying `tags_missing`)."""
        return panel in SPLIT_PANELS and self.split in SPLITS[1:] and (self.split not in TAG_SPLITS or self.tags_set[self.split])


def _panel(era: str, since, base, notes=(), **rest) -> dict:
    out = {"era": era, "since": _iso(since), "base": base, "notes": [n for n in NOTES if n in set(notes)]}
    out.update(rest)
    return out


def _tag_note(x: _Ctx, panel: str, notes: list, several: bool = False) -> None:
    """A tag split's notes: `tags_missing` only while no counted task has that list set; `several_each` when a task counts
    under more than one key of the split (skill, signal)."""
    if panel in SPLIT_PANELS and x.split in TAG_SPLITS and not x.tags_set[x.split]:
        notes.append("tags_missing")
    if several and x.split_on(panel):
        notes.append("several_each")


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
    several = False
    if x.split_on("flow"):
        groups, several = _groups(fs, x.split)
        scope_kind = x.split if x.split in ("project", "area") else None
        rows = []
        for k in sorted(groups):
            r = _flow_figures(x, groups[k], x.rng, (scope_kind, k) if scope_kind else None)
            r.update(key=k, open_now=sum(1 for f in groups[k] if f["status"] == "open"), overdue=sum(1 for f in groups[k] if f["overdue"]))
            rows.append(r)
        out["split_rows"] = rows
    _tag_note(x, "flow", out["notes"], several)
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
    several = False
    if x.split_on("follow"):
        groups, several = _groups(fs, x.split)
        out["split_rows"] = [_follow_row(k, _class_figures(groups[k], OUTSIDE_CLASS, x.rng, None),
                                         _class_figures(groups[k], OWN_CLASS, x.rng, x.hist)) for k in sorted(groups)]
    _tag_note(x, "follow", out["notes"], several)
    if x.public:                                        # stage 2: the lived era of the public page (D17), public only
        out["lived"] = _lived(x, fs)
    if x.resume:                                        # stage 3 (4): the lived era per project key, resume only
        by: dict[str, list] = {}
        for f in fs:
            by.setdefault(f["project"] or "(none)", []).append(f)
        out["lived_rows"] = {k: _lived(x, by[k]) for k in sorted(by)}
    return out


def _median_days(days: list) -> int | None:
    """The median of whole days, rounded half up to a whole day; None for none."""
    if not days:
        return None
    s = sorted(days)
    m = s[len(s) // 2] if len(s) % 2 else (s[len(s) // 2 - 1] + s[len(s) // 2]) / 2
    return int(math.floor(m + 0.5))


def _lived(x: _Ctx, fs: list) -> dict:
    """Follow-through of the lived era (public only, design §16.3, D17): the two classes over the counted tasks that are NOT
    imported, whose due day that counts falls in the period from the history start on; each class with `late_days_median`,
    the usual days late of its late items (whole days, the median; None with none)."""
    starts = [d for d in (x.rng[0], x.hist) if d is not None]
    rng = (max(starts) if starts else None, x.rng[1])
    lived = [f for f in fs if not f["imported"]]
    out = {"since": _iso(x.hist)}
    for key, classes, since in (("outside", OUTSIDE_CLASS, None), ("own", OWN_CLASS, x.hist)):
        c = _class_figures(lived, classes, rng, since)
        c["late_days_median"] = _median_days([f["days_late"] for f in lived if f["commitment"] in classes and not f["not_real"]
                                              and _within(f["due"]["day"], rng) and f["outcome"] == "late"
                                              and isinstance(f["days_late"], int)])
        out[key] = c
    return out


# Where it went -------------------------------------------------------------------------------------------------------------

def _answered(f: dict) -> bool:
    a = f["answer"]
    return bool(a) and a["bucket"] in D.TIME_BUCKETS and isinstance(a["lo"], int) and isinstance(a["hi"], int)


def _one_type(f: dict) -> bool:
    """The task has exactly one kind of work (a type set, and not empty): the kind cell can hold it."""
    t = f["tags"]["type"]
    return t is not None and len(t) == 1


def _mid(iv) -> float:
    """The geometric middle of an interval, as a share is summed."""
    return math.sqrt(max(1, iv[0]) * max(1, iv[1]))


def _share(part: float, total: float) -> int | None:
    return int(math.floor(100 * part / total + 0.5)) if total else None


def _floor(x: _Ctx) -> int:
    """The answers a size (and a kind or project cell) needs: the private floor, or under the resume audience its own (§4.5.2)."""
    return D.min_answers(x.cfg)["resume" if x.resume else "private"]


def _size_checked(x: _Ctx, by_size: dict, floor: int):
    """Whether a size is "checked" (its figure rests on his answers): `floor` answers of that size; under the resume
    audience also `min_answers["resume_total"]` live answers in all (§4.5.2: "10 for each size used and 30 in all"). The
    one test `_estimator`, `_effort_items` (L beside or in the hours) and `_where` (the label) read."""
    if not x.resume:
        return lambda s: len(by_size.get(s, [])) >= floor
    total = sum(len(v) for v in by_size.values()) >= D.min_answers(x.cfg)["resume_total"]
    return lambda s: total and len(by_size.get(s, [])) >= floor


def _estimator(x: _Ctx):
    """(interval of a task or None, the answers each size rests on). Answers are every live one on finished work without steps."""
    floor, k = _floor(x), D.pool_k(x.cfg)
    pool = [f for f in x.counted if f["finished"] and not f["has_steps"] and _answered(f)]
    by_size: dict[str, list] = {}
    by_cell: dict[tuple, list] = {}
    by_kind: dict[tuple, list] = {}
    for f in pool:
        by_size.setdefault(f["size"], []).append(f)
        by_cell.setdefault((f["size"], f["project"] or "(none)"), []).append(f)
        if _one_type(f):
            by_kind.setdefault((f["size"], f["tags"]["type"][0]), []).append(f)
    ok = _size_checked(x, by_size, floor)

    def size_est(size: str):
        got = by_size.get(size, [])
        start = D.start_interval(size, x.cfg)
        if not ok(size):
            return start, False                            # below the floor: the starting value (L: none)
        return D.pooled([(f["answer"]["lo"], f["answer"]["hi"]) for f in got], start, k), True

    def interval(f: dict):
        """(lo, hi, how) for a finished task: its own answer; else its kind cell (its size within its one type, 1b), else its
        project cell, each only at the floor of answers and pooled toward the size; else its size; else the starting value."""
        if _answered(f):
            return f["answer"]["lo"], f["answer"]["hi"], "own"
        est, checked = size_est(f["size"])
        kind = by_kind.get((f["size"], f["tags"]["type"][0]), []) if _one_type(f) else []
        cell = by_cell.get((f["size"], f["project"] or "(none)"), [])
        if checked and len(kind) >= floor:
            est = D.pooled([(g["answer"]["lo"], g["answer"]["hi"]) for g in kind], est, k)
        elif checked and len(cell) >= floor:
            est = D.pooled([(g["answer"]["lo"], g["answer"]["hi"]) for g in cell], est, k)
        if est is None:
            return None
        return est[0], est[1], "pooled" if checked else "start"

    return interval, by_size, floor


def _effort_items(x: _Ctx):
    """(in_hours, large, interval, rest): the finished work of the period without steps, as Where it went counts it (1b
    factored it out so Kinds and Signals share its intervals): `in_hours` [(task, (lo, hi, how))], `large` the large tasks
    counted beside the hours (L below its floor), `interval` the estimator, `rest` {by_size, floor, sizes, unsized,
    large_counted}."""
    interval, by_size, floor = _estimator(x)
    large_counted = _size_checked(x, by_size, floor)("L")      # L joins the hours only at its floor (the resume's too)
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
    return in_hours, large, interval, {"by_size": by_size, "floor": floor, "sizes": sizes, "unsized": unsized,
                                       "large_counted": large_counted}


def _where(x: _Ctx) -> dict:
    in_hours, large, interval, rest = _effort_items(x)
    by_size, floor, sizes, unsized, large_counted = rest["by_size"], rest["floor"], rest["sizes"], rest["unsized"], rest["large_counted"]
    ok = _size_checked(x, by_size, floor)
    used_sizes = {f["size"] for f, _ in in_hours}
    answers_used = 0
    for s in used_sizes:
        n = len(by_size.get(s, []))
        answers_used += n if ok(s) else sum(1 for f, iv in in_hours if f["size"] == s and iv[2] == "own")
    at_least = any(f["answer"] and f["answer"]["bucket"] == "week_plus" for f, iv in in_hours if iv[2] == "own") or \
        any(any(g["answer"]["bucket"] == "week_plus" for g in by_size.get(f["size"], [])) for f, iv in in_hours if iv[2] == "pooled")
    lo = sum(iv[0] for _, iv in in_hours)
    hi = sum(iv[1] for _, iv in in_hours)
    # "checked" only once a size used in the hours has reached the floor; a task's own answer still gives its own interval
    # the resume (§4.5.2: "10 answers for EACH size used and 30 in all") says "checked" only when every REAL size used is (an
    # answered task with no size counts its own answer and is no size to check; none used reads "start"; fix round 1)
    if x.resume:
        real = [s for s in used_sizes if s in SIZES]
        label = "checked" if real and all(ok(s) for s in real) else "start"
    else:
        label = "checked" if any(ok(s) for s in used_sizes) else "start"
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
    several = False
    for f, iv in in_hours:
        ks = _keys(f, split)
        several = several or len(ks) > 1
        for k in ks:
            mids[k] = mids.get(k, 0.0) + _mid(iv)
            tasks_by[k] = tasks_by.get(k, 0) + 1
    for f in large:
        ks = _keys(f, split)
        several = several or len(ks) > 1
        for k in ks:
            large_by[k] = large_by.get(k, 0) + 1
    # one key a task: the sum of the rows, as before 1b; several (skill, signal): each task once, so a row's share is of the whole
    total = sum(_mid(iv) for _, iv in in_hours) if several else sum(mids.values())
    keys = sorted(set(mids) | set(large_by), key=lambda k: (-mids.get(k, 0.0), k))
    rows = [{"key": k, "share": (_share(mids[k], total) if k in mids else None),
             "tasks": tasks_by.get(k, 0), "large": large_by.get(k, 0)} for k in keys]
    if x.resume:                                        # stage 3 (2): each project's own hour range, by the panel's own rule
        for r in rows:
            mine = [(f, iv) for f, iv in in_hours if r["key"] in _keys(f, split)]
            r_lo = D.round_hours(sum(iv[0] for _, iv in mine) / 60) if mine else None
            r_hi = D.round_hours(sum(iv[1] for _, iv in mine) / 60) if mine else None
            r.update(lo=r_lo, hi=r_hi, form=None if not mine else "under_10" if r_hi < 10 else "up_to" if r_lo == 0 else "about",
                     at_least=any(_week_plus(f, iv, by_size) for f, iv in mine))
        base = _hours_base(x, split, rows, in_hours, large)
    out = _panel("all", None, len(in_hours), notes, label=label, answers_used=answers_used,
                 answers_given=sum(len(v) for v in by_size.values()), needed=floor, large=len(large), unsized=unsized,
                 large_counted=large_counted, large_in_hours=large_in_hours,
                 hours={"lo": lo_h, "hi": hi_h, "at_least": at_least, "form": form} if in_hours else None,
                 rows=rows, sizes=sizes, meetings=_meetings(x), claude_code=_claude_code(x))
    if x.resume:                                        # stage 3 (1): the resume's floors, said (needed is its per-size floor)
        out["needed_total"] = D.min_answers(x.cfg)["resume_total"]
        out.update(base)                                # stage 3 fix pass (1): the hours' base, said beside them
    _tag_note(x, "where", out["notes"], several)
    return out


def _hours_base(x: _Ctx, split: str, rows: list, in_hours: list, large: list) -> dict:
    """Resume only (stage 3 fix pass, item 1; §16.7, nothing left out silently): the base of the hours. Each row (each key)
    gains `finished` (its finished tasks, counted as Flow and `months.projects` count them), `in_hours` (those in the hours,
    its `tasks`) and `not_in_hours` (neither in the hours nor counted beside them as large: no size, no close day of their
    own, or counted through their steps); a key whose finished tasks are all outside the hours gets a row of its own (no
    hours, `share` None). Returns the panel's same three totals. Rows are changed in place."""
    all_time = x.rng[0] is None
    fin: dict[str, int] = {}
    for f in x.counted:
        if f["finished"] and (_within(f["close_day"], x.rng) or (all_time and f["changeover"])):
            for k in _keys(f, split):
                fin[k] = fin.get(k, 0) + 1
    have = {r["key"] for r in rows}
    rows += [{"key": k, "share": None, "tasks": 0, "large": 0, "lo": None, "hi": None, "form": None, "at_least": False}
             for k in sorted(set(fin) - have)]
    for r in rows:
        r["finished"] = fin.get(r["key"], 0)
        r["in_hours"] = r["tasks"]
        r["not_in_hours"] = max(0, r["finished"] - r["tasks"] - r["large"])
    total = sum(fin.values())
    return {"finished": total, "in_hours": len(in_hours), "not_in_hours": max(0, total - len(in_hours) - len(large))}


def _week_plus(f: dict, iv, by_size: dict) -> bool:
    """Whether one task's interval in the hours is open at the top (a "week or more" answer behind it), as the panel's
    `at_least` reads it: its own answer, or one of its size's answers when its interval is pooled."""
    if iv[2] == "own":
        return bool(f["answer"]) and f["answer"]["bucket"] == "week_plus"
    return iv[2] == "pooled" and any(g["answer"]["bucket"] == "week_plus" for g in by_size.get(f["size"], []))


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


# Kinds and skills, Signals (task stats 1b) --------------------------------------------------------------------------------

def _closed_in(x: _Ctx) -> list:
    """The two tag panels' population: counted tasks closed (finished or dropped) in the period."""
    return [f for f in x.counted if (f["finished"] or f["dropped"]) and _within(f["close_day"], x.rng)]


def _effort_shares(in_hours: list, members, key_of) -> tuple[dict[str, int | None], int]:
    """({key: share of estimated effort}, how many tasks the shares rest on): over the tasks of `in_hours` that `members`
    keeps, each task once in the whole and under every key `key_of` gives; every share None under FLOOR tasks."""
    mine = [(f, iv) for f, iv in in_hours if members(f)]
    total = sum(_mid(iv) for _, iv in mine)
    by: dict[str, float] = {}
    for f, iv in mine:
        for k in key_of(f):
            by[k] = by.get(k, 0.0) + _mid(iv)
    if len(mine) < FLOOR:
        return {k: None for k in by}, len(mine)
    return {k: _share(v, total) for k, v in by.items()}, len(mine)


def _type_key(f: dict) -> str:
    return f["tags"]["type"][0] if f["tags"]["type"] else "(none)"


def _kinds(x: _Ctx) -> dict:
    """Kinds and skills: the panel as the Stats tab has it (`_kinds_of`), and under the public audience only its two
    additions (stage 2): `finished_or_worked` (`_public_tags`) and `type_grid`, {project key: {type key: finished}} over the
    finished tasks with a kind closed in the period."""
    out = _kinds_of(x)
    if x.public:
        fin = [f for f in _closed_in(x) if f["tags"]["type"] is not None and f["finished"]]
        grid: dict[str, dict[str, int]] = {}
        for f in fin:
            cell = grid.setdefault(f["project"] or "(none)", {})
            cell[_type_key(f)] = cell.get(_type_key(f), 0) + 1
        out["type_grid"] = {p: dict(sorted(c.items())) for p, c in sorted(grid.items())}
        out["finished_or_worked"] = _public_tags(x, ("type", "skill"))
    return out


def _kinds_of(x: _Ctx) -> dict:
    """Kinds and skills (design §9): of the counted tasks closed in the period, those whose kind of work is set (`tagged`),
    by type (finished, dropped, share of finished tasks and of estimated effort, large tasks beside); the skills of the
    finished ones (with the first and last close day of a finished task with that skill over the whole record, and its
    three most frequent projects in the period); a skill-by-project grid. An untagged task is under no key; a type set
    empty is "(none)". With no task of either list set anywhere, `tags_missing` and no rows."""
    closed = _closed_in(x)
    typed = [f for f in closed if f["tags"]["type"] is not None]
    skilled = [f for f in closed if f["tags"]["skill"] is not None]
    fin = [f for f in typed if f["finished"]]
    fin_sk = [f for f in skilled if f["finished"]]
    tagged = {"n": len(typed), "of": len(closed)}
    skill_tagged = {"n": len(skilled), "of": len(closed)}
    if not (x.tags_set["type"] or x.tags_set["skill"]):
        return _panel("all", None, 0, ["tags_missing"], tagged=tagged, skill_tagged=skill_tagged, named=0, types=[], skills=[],
                      grid={"projects": [], "rows": []}, effort_base=0, skill_effort_base=0)
    in_hours, large, _, _ = _effort_items(x)
    t_share, t_base = _effort_shares(in_hours, lambda f: f["tags"]["type"] is not None, lambda f: [_type_key(f)])
    rows: dict[str, dict] = {}
    for f in typed:
        r = rows.setdefault(_type_key(f), {"key": _type_key(f), "finished": 0, "dropped": 0})
        r["finished"] += f["finished"]
        r["dropped"] += f["dropped"]
    large_by: dict[str, int] = {}
    for f in large:
        if f["tags"]["type"] is not None:
            large_by[_type_key(f)] = large_by.get(_type_key(f), 0) + 1
    types = []
    for r in sorted(rows.values(), key=lambda r: (-r["finished"], -r["dropped"], r["key"])):
        types.append(dict(r, share_tasks=_share(r["finished"], len(fin)) if len(fin) >= FLOOR else None,
                          share_effort=t_share.get(r["key"]), large=large_by.get(r["key"], 0)))
    s_share, s_base = _effort_shares(in_hours, lambda f: f["tags"]["skill"] is not None, lambda f: list(f["tags"]["skill"] or ()))
    span: dict[str, list] = {}                          # over the whole record: the close days of finished tasks with the skill
    for f in x.counted:
        if f["finished"] and f["close_day"] is not None:
            for k in f["tags"]["skill"] or ():
                span.setdefault(k, []).append(f["close_day"])
    per: dict[str, dict] = {}
    for f in fin_sk:
        for k in f["tags"]["skill"]:
            r = per.setdefault(k, {"key": k, "finished": 0, "by_project": {}})
            r["finished"] += 1
            p = f["project"] or "(none)"
            r["by_project"][p] = r["by_project"].get(p, 0) + 1
    skills = []
    for r in sorted(per.values(), key=lambda r: (-r["finished"], r["key"])):
        bp = r["by_project"]
        skills.append({"key": r["key"], "finished": r["finished"], "share_effort": s_share.get(r["key"]),
                       "first": _iso(min(span[r["key"]])), "last": _iso(max(span[r["key"]])),
                       "projects": [p for p, _ in sorted(bp.items(), key=lambda kv: (-kv[1], kv[0]))[:3]]})
    col: dict[str, int] = {}
    for r in per.values():
        for p, n in r["by_project"].items():
            col[p] = col.get(p, 0) + n
    grid = {"projects": [p for p, _ in sorted(col.items(), key=lambda kv: (-kv[1], kv[0]))],
            "rows": [{"key": s["key"], "cells": dict(sorted(per[s["key"]]["by_project"].items()))} for s in skills]}
    notes = ["estimate"] if any(t["share_effort"] is not None for t in types) or any(s["share_effort"] is not None for s in skills) else []
    if len(fin) < FLOOR:
        notes.append("below_floor")
    if any(len(f["tags"]["skill"]) > 1 for f in fin_sk):
        notes.append("several_each")
    return _panel("all", None, len(fin), notes, tagged=tagged, skill_tagged=skill_tagged,
                  named=sum(1 for f in fin if f["tags"]["type"]), types=types, skills=skills, grid=grid,
                  effort_base=t_base, skill_effort_base=s_base)


def _signals(x: _Ctx) -> dict:
    """Signals: the panel as the Stats tab has it (`_signals_of`), and under the public audience only (stage 2) its
    `finished_or_worked` (`_public_tags`)."""
    out = _signals_of(x)
    if x.public:
        out["finished_or_worked"] = _public_tags(x, ("signal",))
    return out


def _signals_of(x: _Ctx) -> dict:
    """Signals (design §4.6 and §9): of the counted tasks closed in the period, those whose signals are set (`tagged`); of
    the finished ones, each model-read signal of the list but `deliverable` (most finished first, a signal with none left
    out) and then the seven counted from the record (always, in COUNTED_SIGNALS order): finished tasks and share of estimated
    effort; and `lead_share`, the share of estimated effort of finished tasks typed leading, teaching, presenting or
    planning among finished tasks with a type (None under FLOOR). With no task's signals set anywhere, `tags_missing`."""
    closed = _closed_in(x)
    sig = [f for f in closed if f["tags"]["signal"] is not None]
    fin = [f for f in sig if f["finished"]]
    tagged = {"n": len(sig), "of": len(closed)}
    if not x.tags_set["signal"]:
        return _panel("all", None, 0, ["tags_missing"], tagged=tagged, rows=[], lead_share=None, effort_base=0, lead_base=0)
    in_hours, _, _, _ = _effort_items(x)

    def keys_of(f):                                     # (kind, key): a configured key may never pass for a counted one
        return [("model", k) for k in f["tags"]["signal"] or () if k != DELIVERABLE] + [("counted", k) for k in f["counted_signals"]]
    share, base = _effort_shares(in_hours, lambda f: f["tags"]["signal"] is not None, keys_of)
    count: dict[tuple, int] = {}
    for f in fin:
        for k in keys_of(f):
            count[k] = count.get(k, 0) + 1
    order = [e.key for e in x.lists["signal"] if e.key != DELIVERABLE]
    model = sorted((k for k in order if count.get(("model", k))), key=lambda k: (-count[("model", k)], order.index(k)))
    rows = [{"key": k, "kind": "model", "finished": count[("model", k)], "share_effort": share.get(("model", k))} for k in model] + \
        [{"key": k, "kind": "counted", "finished": count.get(("counted", k), 0), "share_effort": share.get(("counted", k))}
         for k in COUNTED_SIGNALS]
    typed = [(f, iv) for f, iv in in_hours if f["tags"]["type"]]
    lead_total = sum(_mid(iv) for _, iv in typed)
    lead = sum(_mid(iv) for f, iv in typed if f["tags"]["type"][0] in LEAD_TYPES)
    notes = ["estimate"] if any(r["share_effort"] is not None for r in rows) else []
    if len(fin) < FLOOR:
        notes.append("below_floor")
    if any(len(keys_of(f)) > 1 for f in fin):
        notes.append("several_each")
    return _panel("all", None, len(fin), notes, tagged=tagged, rows=rows,
                  lead_share=_share(lead, lead_total) if len(typed) >= FLOOR else None, effort_base=base, lead_base=len(typed))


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
        if x.public:                                    # stage 2: its public key and the kinds and skills of it and its steps
            rows[-1].update(project=f["project"] or "(none)",
                            types=sorted({k for g in [f] + steps for k in (g["tags"]["type"] or ())}),
                            skills=sorted({k for g in [f] + steps for k in (g["tags"]["skill"] or ())}))
        reached += _within(reached_on, x.rng)
        closed_in += sum(1 for s in steps if s["status"] != "open" and _within(s["close_day"], x.rng))
        total += len(steps)
    rows.sort(key=lambda r: (not r["open"], r["reached_on"] or "", r["id"]))
    for r in rows:
        del r["open"]
    alone = [{"id": f["id"], "name": f["name"]} for f in x.counted if f["longterm"] and not f["has_steps"] and f["status"] == "open"]
    out = _panel("lived", since, len(rows), (), rows=rows, tasks=len(rows), reached=reached, marked=sum(1 for r in rows if r["longterm"]),
                 steps_closed=closed_in, steps_total=total, longterm_alone=alone)
    if x.public:                                        # stage 2: long-term goals without steps, open or reached, with their key
        out["longterm_goals"] = [
            {"id": f["id"], "project": f["project"] or "(none)", "recorded_on": _iso(f["created_day"]),
             "reached_on": _iso(f["close_day"]) if f["status"] == "done" else None, "open": f["status"] == "open",
             "types": sorted(f["tags"]["type"] or ()), "skills": sorted(f["tags"]["skill"] or ())}
            for f in x.counted if f["longterm"] and not f["has_steps"] and (f["status"] in ("open", "done"))]
    return out


# The public audience (task stats stage 2): months, and "finished or worked on" ---------------------------------------------

def _month(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def _months(x: _Ctx) -> dict:
    """Finished work by month (design §13.2 `months`, §16.2), public only: the counted finished tasks by the month of their
    close day inside the period, every month from the first that holds one to the period's last, a month with none as 0.
    A changeover close (`changeover`) and a finished task with no close day (`no_close_day`, known only for All time) are
    counted apart and in no row. `imported_until`: the month of the newest close day of an imported task in a row (the
    boundary the page marks), else None."""
    all_time = x.rng[0] is None
    by: dict[str, int] = {}
    changeover = no_day = 0
    last_imported = None
    for f in x.counted:
        if not f["finished"]:
            continue
        if f["changeover"]:
            changeover += all_time or _within(f["raw_close_day"], x.rng)
            continue
        if f["close_day"] is None:
            no_day += all_time
            continue
        if not _within(f["close_day"], x.rng):
            continue
        m = _month(f["close_day"])
        by[m] = by.get(m, 0) + 1
        if f["imported"] and (last_imported is None or f["close_day"] > last_imported):
            last_imported = f["close_day"]
    rows = []
    if by:
        y, mo = map(int, min(by).split("-"))
        end = _month(x.rng[1])
        while f"{y:04d}-{mo:02d}" <= end:
            rows.append({"month": f"{y:04d}-{mo:02d}", "finished": by.get(f"{y:04d}-{mo:02d}", 0)})
            y, mo = (y + 1, 1) if mo == 12 else (y, mo + 1)
    notes = (["changeover"] if changeover else []) + (["no_close_day"] if no_day else []) + (["imported_days"] if last_imported else [])
    out = _panel("all", None, sum(by.values()), notes, rows=rows, imported_until=_month(last_imported) if last_imported else None,
                 changeover=changeover, no_close_day=no_day, projects=_months_by_project(x))
    if x.resume:                                        # stage 3 (3): the months each project key was active in the span
        out["active"] = _active(x)
    return out


def _active(x: _Ctx) -> dict[str, list[str]]:
    """{project key: [first month, last month]} ("YYYY-MM"), resume only (§15 "the months it was active", ruling a3): over
    the days IN THE SPAN on which a counted task of the key was finished (its close day) or worked on (`_worked_days`: a
    start mark, or one of its steps finished); a key with no such day is absent."""
    worked = _worked_days(x)
    days: dict[str, list] = {}
    for f in x.counted:
        mine = ([f["close_day"]] if f["finished"] and f["close_day"] is not None else []) + list(worked.get(f["id"], ()))
        mine = [d for d in mine if _within(d, x.rng)]
        if mine:
            days.setdefault(f["project"] or "(none)", []).extend(mine)
    return {k: [_month(min(v)), _month(max(v))] for k, v in sorted(days.items())}


def _months_by_project(x: _Ctx) -> dict:
    """Per project key (a slug or `other`): `finished`, counted as Flow counts finished work (a close day in the period, and
    in All time a changeover close too), and `rows`, its finished tasks by month as the panel's rows (from its first month
    with one to the period's last)."""
    all_time = x.rng[0] is None
    out: dict[str, dict] = {}
    for f in x.counted:
        if not f["finished"]:
            continue
        k = f["project"] or "(none)"
        p = out.setdefault(k, {"finished": 0, "by": {}})
        p["finished"] += _within(f["close_day"], x.rng) or (all_time and f["changeover"])
        if not f["changeover"] and f["close_day"] is not None and _within(f["close_day"], x.rng):
            m = _month(f["close_day"])
            p["by"][m] = p["by"].get(m, 0) + 1
    end = _month(x.rng[1])
    for p in out.values():
        rows, by = [], p.pop("by")
        if by:
            y, mo = map(int, min(by).split("-"))
            while f"{y:04d}-{mo:02d}" <= end:
                rows.append({"month": f"{y:04d}-{mo:02d}", "finished": by.get(f"{y:04d}-{mo:02d}", 0)})
                y, mo = (y + 1, 1) if mo == 12 else (y, mo + 1)
        p["rows"] = rows
    return {k: out[k] for k in sorted(out)}


def _worked_days(x: _Ctx) -> dict[int, list]:
    """{task id: the owner's days it was worked on}: the day of a live start mark (`task_time` kind `start`), and the close
    day of each of its counted steps that is finished (§11.5, §15)."""
    out: dict[int, list] = {}
    for r in x.rec.time:
        d = _day(r["at"], x.cfg) if r["kind"] == "start" else None
        if d is not None:
            out.setdefault(r["task_id"], []).append(d)
    for f in x.counted:
        for s in f["steps"]:
            g = x.fx.get(s)
            if g and g["counted"] and g["finished"] and g["close_day"] is not None:
                out.setdefault(f["id"], []).append(g["close_day"])
    return out


def _finished_or_worked(x: _Ctx) -> list:
    """The public reading of kinds, skills and signals (§11.5 "Finished or worked on", the export's rule): in a bounded period
    the counted tasks finished in it or worked on in it; in All time those finished, or open and worked on."""
    worked = _worked_days(x)
    all_time = x.rng[0] is None
    out = []
    for f in x.counted:
        fin = f["finished"] and (all_time or _within(f["close_day"], x.rng))
        on = any(_within(d, x.rng) for d in worked.get(f["id"], ()))
        if fin or (on and (not all_time or f["status"] == "open")):
            out.append(f)
    return out


def _public_tags(x: _Ctx, lists: tuple) -> dict:
    """`finished_or_worked` of a tag panel: of `_finished_or_worked`, `n`; and per list (`types`, `skills`, `signals`) the tasks
    whose list is set, under each key they carry (a type set empty is "(none)"; for signals the model-read keys but
    `deliverable`, then the counted ones, as `_signals_of` keys them), each row {key, tasks, projects: {project key: tasks}}
    (so a key none of whose tasks is in a detail project can be told), most tasks first."""
    pop = _finished_or_worked(x)
    out: dict = {"n": len(pop)}
    for lst in lists:
        rows: dict[tuple, dict] = {}
        tagged = [f for f in pop if f["tags"][lst] is not None]
        for f in tagged:
            if lst == "type":
                ks = [("", _type_key(f))]
            elif lst == "skill":
                ks = [("", k) for k in f["tags"]["skill"]]
            else:
                ks = [("model", k) for k in f["tags"]["signal"] if k != DELIVERABLE] + [("counted", k) for k in f["counted_signals"]]
            for kind, k in ks:
                r = rows.setdefault((kind, k), dict({"key": k, "tasks": 0, "projects": {}}, **({"kind": kind} if kind else {})))
                r["tasks"] += 1
                p = f["project"] or "(none)"
                r["projects"][p] = r["projects"].get(p, 0) + 1
        name = {"type": "types", "skill": "skills", "signal": "signals"}[lst]
        out[name] = sorted(({**r, "projects": dict(sorted(r["projects"].items()))} for r in rows.values()),
                           key=lambda r: (r.get("kind") == "counted", -r["tasks"], r["key"]))
        out[name + "_tagged"] = len(tagged)
        if x.resume:                                    # stage 3 (5): per project key, its tasks with the list set (a share's base)
            by: dict[str, int] = {}
            for f in tagged:
                by[f["project"] or "(none)"] = by.get(f["project"] or "(none)", 0) + 1
            out.setdefault("tagged_by_project", {})[name] = dict(sorted(by.items()))
    return out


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
    several = False
    if x.split_on("days"):
        groups, several = _groups(fs, x.split)
        out["split_rows"] = []
        for k in sorted(groups):
            g = _days_of(x, groups[k])
            out["split_rows"].append({"key": k, "sizes": g["sizes"], "open_after": g["open_after"], "left_out": g["left_out"]})
    _tag_note(x, "days", out["notes"], several)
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
    # a plan-only Apply is no Apply of the task list (the planned day, C9: `read` marks it `plan_only`)
    carry = [b for b in x.rec.batches if b["undone_at"] is None and isinstance(b["cause"], dict) and "applied_by" in b["cause"]
             and D.owner_batch(b["source"], b["cause"])[0] and not b.get("plan_only")]
    applies = {"since": _iso(min((d for d in (_day(b["created_at"], cfg) for b in carry) if d), default=None)), "by_voice": 0, "by_hand": 0}
    for b in carry:
        if _within(_day(b["created_at"], cfg), x.rng):
            applies["by_voice" if D.by_voice(b["cause"]) else "by_hand"] += 1
    applies["all"] = applies["by_voice"] + applies["by_hand"]
    keep = followups.keep_days(cfg)
    took = {r["task_id"]: r["bucket"] for r in x.rec.time if r["kind"] == "took"}
    why = {r["task_id"]: r["answer"] for r in x.rec.answers if r["kind"] == "dropped"}
    tag = {r["task_id"]: r["answer"] for r in x.rec.answers if r["kind"] == "tag"}          # 1t: right / not_right answered, unsure not sure
    fu_days = [_day(r["made_at"], cfg) for r in x.rec.followups]
    fu = {"since": _iso(min((d for d in fu_days if d), default=None)), "made": 0, "answered": 0, "unsure": 0, "passed": 0, "waiting": 0}
    for r, d in zip(x.rec.followups, fu_days):
        if not _within(d, x.rng):
            continue
        fu["made"] += 1
        got = {"took": took, "dropped": why, "tag": tag}.get(r["kind"], {}).get(r["task_id"])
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
    for c in x.rec.changes:                          # a tag written is not the task touched (1b: a backfill tags hundreds at once),
        if not c["void"] and c["field"] not in (TAG_FIELD, PLAN_FIELD) and _within(_day(c["at"], x.cfg), x.rng):   # nor a plan (C9)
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
    for c in x.rec.changes:                          # tags have their own panels: a tagging run's rows are no proposals (1b); a plan
        if c["void"] or c["field"] in (TAG_FIELD, PLAN_FIELD) or not _within(_day(c["at"], cfg), x.rng):   # is no change (C9)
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


PANEL_FNS = {"flow": _flow, "follow": _follow, "where": _where, "kinds": _kinds, "signals": _signals, "multi": _multi,
             "sources": _sources, "days": _days,
             "rhythm": _rhythm, "people": _people, "claude": _claude, "estimates": _estimates, "curio": _curio,
             "months": _months}         # stage 2: `months` is in no private list (PANELS), so only a public compute asks for it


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
    """Every asked panel's figures for the period: numbers, days and ids, never a sentence. Three audiences: "private" (the
    Stats tab, the box, the voice, the command); since stage 2, "public", and since stage 3, "resume", each accepted only on
    a record `select` made for that audience (else ValueError("select the record first")). Public: PUBLIC_PANELS, split none
    whatever was asked. Resume: RESUME_PANELS, split project (so Flow, Follow-through and Where it went give a row per key),
    any period. Only under either are `months` and the stage 2 additions to Kinds, Signals, Follow-through and Multi-step
    work computed (`_Ctx.public`), and only under the resume its floors and its five additions (`_Ctx.resume`: per-key hour
    ranges in `where.rows`, `months.active`, `follow.lived_rows`, `finished_or_worked.tagged_by_project`; and since the fix
    pass the hours' base, `_hours_base`), so every private and every public answer is what it was."""
    if audience not in AUDIENCES:
        raise ValueError(f"no such audience here: {audience!r}")
    if audience != "private" and rec.audience != audience:
        raise ValueError("select the record first")
    params = normalise(params, today, cfg)
    if audience == "public":
        params["panels"], params["split"] = list(PUBLIC_PANELS), "none"
    elif audience == "resume":
        params["panels"], params["split"] = list(RESUME_PANELS), "project"
    fx = facts(rec, cfg, today)
    _clamp(params, fx, today, cfg)
    x = _Ctx(rec, fx, cfg, params, today, audience=audience)
    created = [f["created_day"] for f in fx.values() if f["created_day"]]
    snaps = sorted(x.snap_days)
    return {"params": params,
            "range": {"from": _iso(x.rng[0]), "to": _iso(x.rng[1]),
                      "before": [_iso(x.before[0]), _iso(x.before[1])] if params["compare"] and x.before else None},
            "coverage": {"from": _iso(min(created)) if created else None, "to": _iso(today), "earliest": _iso(_earliest(fx)),
                         "history_since": _iso(x.hist),
                         "imported": any(f["imported"] for f in fx.values()), "snapshot_since": snaps[0] if snaps else None},
            # 1b: the effective lists' names (the page and the words name a key; `stats_words` stays pure) and whether a counted
            # task has each list set anywhere in the record (until then a tag figure or split is "once your tasks are tagged")
            "tag_names": {lst: {e.key: e.name for e in es} for lst, es in x.lists.items()},
            "tags_set": dict(x.tags_set),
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
