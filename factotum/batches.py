"""Batches: the one write path. UI, commands, review, Chat proposals and automations all call
apply(). Every batch records old values and can be undone once (SPEC.md §2, §4)."""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import date, datetime

from . import definitions, plans
from . import relations as R
from .db import get_task, now_iso, upsert_task

# Fields a change may set directly. Everything else is derived or owned by an automation.
SETTABLE = {
    "name", "project", "area", "due", "due_is_datetime", "hard", "effort", "context", "counterpart",
    "waiting_on", "manual_priority", "snoozed_until", "top_rank", "longterm", "legacy_status",
    "last_reviewed_at", "why_now", "calendar_event", "outcome",
}
OPS = {"set", "done", "drop", "reopen", "pin_top", "unpin", "keep", "longterm", "fade", "lapse", "add_reminder", "judge_evidence",
       "create", "watch_sent", "unwatch_sent", "link", "unlink", "add_note", "merge", "follow_thread"}
# Task stats 1a: records beside a task (task_records.py), not task state. Each writes one `changes` row of a RECORD_FIELDS
# field and no `tasks` column (edited_at included): no ripple, no mirror, no "changed since" for either reader. Reached only
# from the page's two task routes and, later, Review's follow-ups; never in a connector's, chat's or the planner's op sets.
RECORD_OPS = frozenset({"time_answer", "start_mark", "followup_answer"})
OPS |= RECORD_OPS
RECORD_FIELDS = ("time", "answer")      # changes.field of a record op: never a task field, never "changed since"
TIME_HOWS = ("close", "review", "later")
ANSWER_HOWS = ("review", "later", "check")
ANSWER_KINDS = {"dropped": definitions.DROP_REASONS + ("unsure",)}
# Check tags (1b) and the tag question (1t) share this record (D30): a followup_answer of kind tag also takes fields.detail
# (a dict, at most DETAIL_MAX bytes as JSON) into task_answers.detail_json; no other kind takes one.
ANSWER_KINDS["tag"] = ("right", "not_right", "unsure")
DETAIL_MAX = 4096
NO_BOUNDS = "a time answer needs the caller's bounds"
# Task stats 1b: a task's tags (tags.py reads them). The `tag` op writes `task_tags` rows and one `changes` row of field
# TAG_FIELD, and no `tasks` column (edited_at included): no ripple, no mirror, no "changed since" for either reader. Not
# SETTABLE, not CREATABLE, not RECORD_OPS (the tray's record rule must not catch it), in no connector's, chat's or the
# planner's op set. The keys it may write come from its caller (`tag_keys`, tags.keys): without them it is skipped whole.
OPS |= {"tag"}
TAG_FIELD = "tags"
# The planned day (stage 1, design 2026-11-28 §5.2): a task's planned day (plans.py reads it). The `plan` op writes the
# `task_plans` row (`_plan_write`, with `_undo_plan` the only writers of that table) and one `changes` row of field PLAN_FIELD,
# and no `tasks` column (edited_at included): no ripple, no mirror, no "changed since" for either reader, not counted by
# Stats (C9). Not SETTABLE, not CREATABLE, not RECORD_OPS. C5 (today to a year ahead) is checked here, where every caller
# passes; undo and a merge's carry restore or move what was, and are not checked.
OPS |= {"plan"}
PLAN_FIELD = plans.FIELD
NOT_CHANGES = RECORD_FIELDS + (TAG_FIELD, PLAN_FIELD)   # never "changed since": views.changed_since reads it; assist.changed_since's
                                                        # SQL lists the same four (a test holds the two equal)
PLAN_CHANGED = "Task-{tid}: its plan was changed after this batch; left as it is"
NO_PLAN_TASK = "a plan needs task_id: a task id, or the ref of a create earlier in this batch"
TAG_LISTS = ("type", "skill", "signal")      # equal to tags.LISTS (a test); batches imports nothing of tags
TAG_WORDS = {"type": "kind of work", "skill": "skills", "signal": "signals"}
NO_TAG_KEYS = "a tag needs the caller's lists"
TAG_SHAPE = "a tag names lists (type, skill or signal), each a list of keys"
TWO_TYPES = "a task has one kind of work at most"
TAG_YOURS = "Task-{tid}: its {what} are yours now; left as they are"     # a batch not his, on a list he set since (F1)
# What a `create` may carry; score, priority, status and mentions stay derived.
CREATABLE = {"name", "project", "area", "due", "due_is_datetime", "hard", "effort", "context", "counterpart", "waiting_on", "manual_priority", "longterm", "snoozed_until"}
CREATED_SOURCE = "Claude"          # the Source of a task a connector or skill created (and the default)
REF_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,23}$")
MAX_CREATE_LINKS = 20


def created_source(batch_source: str) -> str:
    """The Source label of a task a batch creates: who made it, as the owner would say it."""
    if batch_source in ("ui", "command", "review"):
        return "Manual"
    return {"chat": "Chat", "planner": "Planner"}.get(batch_source, CREATED_SOURCE)


EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
REPEATS = {"daily", "weekdays", "weekly", "monthly"}
VERDICTS = ("applied", "dismissed", "reviewed", "staged")
UNKNOWN_UNDO = "an undo entry Factotum does not recognise was left alone"


class NoSuchBatch(KeyError):
    """undo() of a batch id that does not exist (the API answers 404)."""


class BrokenUndo(ValueError):
    """undo() of a batch whose stored undo data is not a JSON list (the API answers 400; nothing is changed)."""


def _entries(raw) -> list:
    try:
        entries = json.loads(raw or "[]")
    except ValueError:
        entries = None
    if not isinstance(entries, list):
        raise BrokenUndo("this batch's undo data cannot be read, so it cannot be undone; nothing was changed")
    return entries


def _next_top_rank(conn: sqlite3.Connection) -> int:
    # integer ranks only: a text rank (hand-edited) made int() fail and the Pin was skipped (stage 2A, carried item 14)
    r = conn.execute("SELECT COALESCE(MAX(CASE WHEN typeof(top_rank) = 'integer' THEN top_rank END), 0) FROM tasks WHERE status = 'open'").fetchone()[0]
    return int(r) + 1


def _reminder_fields(change: dict) -> dict:
    """Validate an add_reminder change → {fire_at, label, repeat}. Raises ValueError."""
    f = change.get("fields") or {}
    fire_at = f.get("fire_at")
    if not fire_at:
        raise ValueError("a reminder needs fire_at")
    try:
        datetime.fromisoformat(str(fire_at))
    except ValueError:
        raise ValueError(f"fire_at {fire_at!r} is not an ISO date-time")
    repeat = f.get("repeat") or None
    if repeat is not None and repeat not in REPEATS:
        raise ValueError(f"repeat must be one of {sorted(REPEATS)}, not {repeat!r}")
    return {"fire_at": str(fire_at), "label": (f.get("label") or None), "repeat": repeat}


def watch_fields(task: dict, to) -> dict:
    """`watch_sent`: the task closes when mail to an address is sent from now on. The mail sweep
    reads the two columns this returns; they are set by this op only (not SETTABLE), and the watched
    address never touches `counterpart`, so watching does not make anyone a contact. With `to`, that
    address alone; without, the addresses already in the task's counterpart. Raises ValueError."""
    if to:
        addr = str(to).strip().lower()
        if not EMAIL_RE.fullmatch(addr):
            raise ValueError(f"{to!r} is not an email address")
        return {"close_on_sent_since": now_iso(), "close_on_sent_to": addr}
    found = list(dict.fromkeys(e.lower() for e in EMAIL_RE.findall(str(task.get("counterpart") or ""))))
    if not found:
        raise ValueError("no address to watch: give `to`, or set the task's counterpart to an email address")
    return {"close_on_sent_since": now_iso(), "close_on_sent_to": "; ".join(found)}


def _add_reminder(cur, task_id: int, rf: dict, batch_id: int, source: str, undo: list) -> None:
    cur.execute("INSERT INTO reminders (task_id, fire_at, label, repeat, status, created_by, created_at) VALUES (?, ?, ?, ?, 'pending', ?, ?)",
                (task_id, rf["fire_at"], rf["label"], rf["repeat"], source, now_iso()))
    rid = cur.lastrowid
    cur.execute("INSERT INTO changes (batch_id, task_id, field, old, new) VALUES (?, ?, 'reminder', NULL, ?)", (batch_id, task_id, json.dumps(dict(rf, id=rid))))
    undo.append({"task_id": task_id, "reminder_id": rid})


def _create(conn, cur, ch: dict, batch_id: int, source: str, today: date, undo: list, skipped: list, created: list, refs: dict) -> int:
    """A new open task (Source by `created_source`), with its reminders and an optional sent-mail watch, as
    part of the batch: recorded as a `created` change, and undone by dropping the row (never
    deleting it: ids are forever and the mirror may already have a page). Returns what it wrote."""
    f = ch.get("fields")
    name = str(f.get("name") or "").strip() if isinstance(f, dict) else ""
    if not name:
        skipped.append({"task_id": None, "why": "a create needs fields with a name"})
        return 0
    ref = f.get("ref")
    if ref is not None:
        if not isinstance(ref, str) or not REF_RE.match(ref):
            skipped.append({"task_id": None, "why": f"{name[:40]}: ref must be a short word (letters, digits, - and _)"})
            return 0
        if ref in refs:
            skipped.append({"task_id": None, "why": f"ref {ref!r} is used twice in this batch"})
            return 0
    source_key = ch.get("source_key")                         # Python callers only (the API strips it)
    if source_key:
        existing = conn.execute("SELECT id FROM tasks WHERE source_key = ?", (source_key,)).fetchone()
        if existing:
            skipped.append({"task_id": existing["id"], "why": f"already created as Task-{existing['id']}"})
            return 0
    vals = {k: v for k, v in f.items() if k in CREATABLE}
    vals["name"] = name[:200]
    if vals.get("due"):
        vals.setdefault("due_is_datetime", 1 if "T" in str(vals["due"]) else 0)
    if "hard" in vals:
        vals["hard"] = 1 if vals["hard"] else 0
    if "longterm" in vals:
        vals["longterm"] = 1 if vals["longterm"] else 0
    to = ch.get("watch_sent_to")
    if to:
        try:
            vals.update(watch_fields(vals, to))
        except ValueError as e:
            skipped.append({"task_id": None, "why": f"{name[:40]}: watch not set: {e}"})
    now = now_iso()
    # `created_source`, `source_link` and `account`, like `source_key`, are set by Python callers only (the API strips them)
    for k in ("source_link", "account"):
        if ch.get(k):
            vals[k] = str(ch[k])
    tid = upsert_task(conn, dict(vals, status="open", source=ch.get("created_source") or created_source(source), source_key=source_key or f"batch:{batch_id}:{len(created)}", hard=vals.get("hard", 0),
                                 mentions=1, last_mention_at=today.isoformat(), created_at=now, edited_at=now))
    # `new` keeps who the create named: an address a direct batch introduced is not a contact (mcp_server.known_recipients)
    cur.execute("INSERT INTO changes (batch_id, task_id, field, old, new) VALUES (?, ?, 'created', NULL, ?)",
                (batch_id, tid, json.dumps({"name": vals["name"], "counterpart": vals.get("counterpart"), "waiting_on": vals.get("waiting_on")})))
    undo.append({"created_task_id": tid})
    created.append(tid)
    wrote = 1
    if ref:
        refs[ref] = tid
    links = f.get("links")
    if isinstance(links, list):
        if len(links) > MAX_CREATE_LINKS:
            skipped.append({"task_id": tid, "why": f"at most {MAX_CREATE_LINKS} links on a create; the rest were left out"})
        for entry in links[:MAX_CREATE_LINKS]:
            e = entry if isinstance(entry, dict) else {}
            wrote += _link_op(conn, cur, {"op": "link", "task_id": tid, "fields": {"kind": e.get("kind"), "other": e.get("other"), "why": e.get("why")}},
                              batch_id, source, undo, skipped, refs)
    for r in (ch.get("reminders") if isinstance(ch.get("reminders"), list) else []):
        try:
            _add_reminder(cur, tid, _reminder_fields({"fields": r if isinstance(r, dict) else {}}), batch_id, source, undo)
            wrote += 1
        except ValueError as e:
            skipped.append({"task_id": tid, "why": str(e)})
    return wrote


def _resolve(conn: sqlite3.Connection, change: dict, today: date, closed_by: str) -> dict:
    """Turn an op into concrete field values."""
    op = change.get("op", "set")
    fields = dict(change.get("fields") or {})
    if op not in OPS:
        raise ValueError(f"unknown op {op}")
    if op == "done":
        fields.update(status="done", completed_at=today.isoformat(), closed_by=closed_by, top_rank=None)
    elif op == "drop":
        fields.update(status="dropped", completed_at=today.isoformat(), closed_by=closed_by, top_rank=None)
    elif op in ("fade", "lapse"):
        fields.update(status="faded" if op == "fade" else "lapsed", completed_at=today.isoformat(), closed_by=closed_by, top_rank=None)
    elif op == "reopen":
        fields.update(status="open", completed_at=None, closed_by=None, outcome=None)    # how it ended is no longer true; undo restores it
    elif op == "pin_top":
        fields.setdefault("top_rank", _next_top_rank(conn))
    elif op == "unpin":
        fields["top_rank"] = None
    elif op == "keep":
        fields["last_reviewed_at"] = today.isoformat()
    elif op == "longterm":
        fields["longterm"] = 1
    if "outcome" in fields:
        fields["outcome"] = str(fields["outcome"] or "").strip()[:300] or None
    for k in list(fields):
        if k not in SETTABLE and k not in ("status", "completed_at", "closed_by"):
            raise ValueError(f"field {k} is not settable")
    return fields


def _norm_text(v) -> str:
    return " ".join(str(v or "").split())


def _same_value(cur_v, want) -> bool:
    """Undo's comparison: strings whitespace-normalised, None equal to "", anything else by ==."""
    if isinstance(cur_v, str) or isinstance(want, str):
        return _norm_text(cur_v) == _norm_text(want)
    return cur_v == want


class TooMany(Exception):
    """A batch wrote more `changes` rows than its caller allowed (`max_rows`); everything was rolled back."""
    def __init__(self, wrote: int, allowed: int):
        super().__init__(f"the batch would write {wrote} changes; {allowed} are allowed")
        self.wrote, self.allowed = wrote, allowed


def apply(conn: sqlite3.Connection, changes: list[dict], source: str, today: date | None = None, closed_by: str | None = None, cause: dict | None = None,
          max_rows: int | None = None, time_bounds: dict[str, tuple[int, int]] | None = None,
          tag_keys: dict[str, frozenset[str]] | None = None, before_commit=None) -> dict:
    """Apply a list of changes atomically; `cause` (what set the batch off) is stored as cause_json. `before_commit`
    (optional; `cards.accept`'s link from the card to its batch) is called as before_commit(cursor, batch_id or None,
    created, skipped) after the batch is written and before its commit, in the same transaction: what it writes commits with the
    batch, and an exception it raises rolls the whole batch back and is raised. `time_bounds`
    (`definitions.time_bounds(cfg)`, from the caller) gives a `time_answer` its stored interval: without it a time answer
    is skipped, so no path that does not know the owner's working day can write one. `tag_keys` (`tags.keys(cfg, conn)`,
    from the caller) is what a `tag` op may write: without it a tag op is skipped whole (NO_TAG_KEYS). With `max_rows`
    (a spoken Apply under the hourly cap of direct writes) the `changes` rows the batch really wrote are counted before
    the commit, and one row more raises TooMany with nothing written. Returns {"batch_id", "applied": n, "skipped": [...],
    (`batch_id` is None when every change was skipped: no batch row is kept for nothing)
    "created": [task ids a `create` made], "refs": {ref: task id}, "ripple_queued": [task ids this batch queued for a ripple
    (`ripple.enqueue`, sorted; never any for a ripple's own batch)]}."""
    today = today or date.today()
    closed_by = closed_by or source
    cur = conn.cursor()
    cur.execute("INSERT INTO batches (created_at, applied_at, source, cause_json) VALUES (?, ?, ?, ?)",
                (now_iso(), now_iso(), source, json.dumps(cause) if cause else None))
    batch_id = cur.lastrowid
    undo: list[dict] = []
    applied = 0
    skipped: list[dict] = []
    created: list[int] = []
    refs: dict[str, int] = {}          # a create's `ref` → its new id, for links later in the same batch
    try:
        for ch in changes:
            op = ch.get("op") if isinstance(ch, dict) else None
            before = cur.execute("SELECT COALESCE(MAX(id), 0) FROM changes").fetchone()[0]
            if op == "create":
                applied += _create(conn, cur, ch, batch_id, source, today, undo, skipped, created, refs)
            elif op in ("link", "unlink"):
                applied += _link_op(conn, cur, ch, batch_id, source, undo, skipped, refs)
            elif op == "merge":
                applied += _merge(conn, cur, ch, batch_id, source, today, undo, skipped)
            elif op == "follow_thread":
                applied += _follow_thread(conn, cur, ch, batch_id, undo, skipped, refs)
            elif op in RECORD_OPS:
                applied += _record_op(conn, cur, ch, batch_id, time_bounds, undo, skipped)
            elif op == "tag":
                applied += _tag_op(conn, cur, ch, batch_id, source, cause, tag_keys, undo, skipped)
            elif op == "plan":
                applied += _plan_op(conn, cur, ch, batch_id, today, undo, skipped, refs)
            elif _apply_one(conn, cur, ch, batch_id, source, today, closed_by, undo, skipped):
                applied += 1
            if isinstance(ch, dict) and isinstance(ch.get("reminder_status"), dict):
                _reminder_status(cur, ch, batch_id, before, undo, skipped)
            note = str(ch.get("note") or "").strip()[:300] if isinstance(ch, dict) else ""
            if note:
                cur.execute("UPDATE changes SET note = ? WHERE batch_id = ? AND id > ?", (note, batch_id, before))
        from . import ripple                                 # here, not at the top: ripple imports batches
        queued = ripple.enqueue(cur, batch_id, source)       # in this transaction, so a failure rolls it back with the batch
        if max_rows is not None:
            wrote = cur.execute("SELECT COUNT(*) FROM changes WHERE batch_id = ?", (batch_id,)).fetchone()[0]
            if wrote > max_rows:
                raise TooMany(wrote, max(0, max_rows))
    except Exception:
        conn.rollback()   # one shared connection serves every request; never leave it mid-transaction
        raise
    if not applied and not created and not undo and not queued and \
            cur.execute("SELECT 1 FROM changes WHERE batch_id = ? LIMIT 1", (batch_id,)).fetchone() is None:
        # Every change was skipped: no batch row is left (the Log shows no empty batch, a toast offers no Undo
        # for nothing). The answer has no batch, and still carries every reason.
        cur.execute("DELETE FROM batches WHERE id = ?", (batch_id,))
        batch_id = None
    else:
        cur.execute("UPDATE batches SET undo_json = ? WHERE id = ?", (json.dumps(undo), batch_id))
    if before_commit is not None:
        try:
            before_commit(cur, batch_id, list(created), list(skipped))
        except Exception:
            conn.rollback()
            raise
    conn.commit()
    if created:
        from . import suggestions          # lazy: suggestions must not be imported at the top of batches
        suggestions.after_create(conn, created, source)
    if any("outcome" in what for what in queued.values()):
        ripple.poke()                                        # an outcome ripples at once, not after the quiet period
    return {"batch_id": batch_id, "applied": applied, "skipped": skipped, "created": created, "refs": refs,
            "ripple_queued": sorted(queued)}


def _link_end(v, refs: dict) -> tuple[int | None, str | None]:
    """One end of a link as a task id: an int (never a bool: True is Task-1), a digit string, or the
    ref of a task created earlier in this batch. Returns (id, None) or (None, why or None)."""
    if type(v) is int:
        return v, None
    if isinstance(v, str) and v.strip():
        s = v.strip()
        if s.isascii() and s.isdigit():
            return int(s), None
        if s in refs:
            return refs[s], None
        return None, f"no task made in this batch has ref {v!r}"
    return None, None


def _link_op(conn, cur, ch: dict, batch_id: int, source: str, undo: list, skipped: list, refs: dict) -> bool:
    """`link` / `unlink` one `part_of` or `waits_on` relation, the rules checked on the batch's own
    cursor so links made earlier in the batch count. An unchanged link is a no-op, as an unchanged
    `set` is; anything refused is skipped with a reason."""
    f = ch.get("fields") if isinstance(ch.get("fields"), dict) else {}
    kind, other = f.get("kind"), f.get("other")
    if not kind or other is None:
        skipped.append({"task_id": ch.get("task_id"), "why": "link needs fields.kind and fields.other"})
        return False
    if kind not in R.LINK_KINDS:
        skipped.append({"task_id": ch.get("task_id"), "why": f"kind must be part_of or waits_on, not {kind!r}"})
        return False
    a, why = _link_end(ch.get("task_id"), refs)
    if a is None:
        skipped.append({"task_id": ch.get("task_id"), "why": why or "missing or invalid task_id"})
        return False
    b, why = _link_end(other, refs)
    if b is None:
        skipped.append({"task_id": a, "why": why or "link needs fields.kind and fields.other"})
        return False
    rel = R.find(cur, a, b, kind)
    if ch["op"] == "link":
        if rel:
            return False
        reason = R.check(cur, a, b, kind)
        if reason:
            skipped.append({"task_id": a, "why": reason})
            return False
        rid = R.add(cur, a, b, kind, f.get("why"), source, batch_id)
        rel = dict(cur.execute("SELECT * FROM relations WHERE id = ?", (rid,)).fetchone())
        _link_changes(cur, batch_id, rel, added=True)
        undo.append({"relation_id": rid, "undo": "remove"})
        _judge_suggestions(conn, cur, a, b, batch_id, undo, skipped)
        return True
    if not rel:
        skipped.append({"task_id": a, "why": f"Task-{a} has no {R.WORDS[kind]} link to Task-{b}"})
        return False
    R.remove(cur, rel["id"], batch_id)
    _link_changes(cur, batch_id, rel, added=False)
    undo.append({"relation_id": rel["id"], "undo": "restore"})
    return True


def _link_changes(cur, batch_id: int, rel: dict, added: bool, extra: dict[int, dict] | None = None) -> None:
    """Two `link` changes rows, one per task, each naming the other task (History and the Log read
    changes by task id); `new` when the link was added, `old` when it was removed. `extra` adds keys
    to one task's row (a merge's `moved` counts on the survivor's)."""
    names = {r["id"]: r["name"] for r in cur.execute("SELECT id, name FROM tasks WHERE id IN (?, ?)", (rel["src"], rel["dst"])).fetchall()}
    for tid, other in ((rel["src"], rel["dst"]), (rel["dst"], rel["src"])):
        v = json.dumps(dict(R.change_value(rel, tid, names.get(other)), **(extra or {}).get(tid, {})))
        cur.execute("INSERT INTO changes (batch_id, task_id, field, old, new) VALUES (?, ?, 'link', ?, ?)",
                    (batch_id, tid, None if added else v, v if added else None))
    cur.execute("UPDATE tasks SET edited_at = ? WHERE id IN (?, ?)", (now_iso(), rel["src"], rel["dst"]))


def _merge(conn, cur, ch: dict, batch_id: int, source: str, today: date, undo: list, skipped: list) -> bool:
    """`merge`: the duplicate (`task_id`) goes into the survivor (`fields.into`), all in this batch.
    Its outside links, pending reminders and task links move to the survivor (a move a link rule
    refuses stays on the duplicate and is said), the survivor takes a due date and a sent-mail watch
    only when it has none (a watch not carried is said), and nothing else is copied; no mention is written. The duplicate is closed AFTER its links
    move, so undo (newest first) reopens it before it restores a `waits_on` that points at it."""
    f = ch.get("fields") if isinstance(ch.get("fields"), dict) else {}
    goes, keep = _link_end(ch.get("task_id"), {})[0], _link_end(f.get("into"), {})[0]
    if goes is None or keep is None:
        skipped.append({"task_id": ch.get("task_id"), "why": "merge needs task_id and fields.into, two task ids"})
        return False
    if goes == keep:
        skipped.append({"task_id": goes, "why": "a task cannot be merged into itself"})
        return False
    dup, surv = get_task(conn, goes), get_task(conn, keep)
    for t, row in ((goes, dup), (keep, surv)):
        if not row:
            skipped.append({"task_id": t, "why": f"no Task-{t}"})
            return False
    if dup["status"] != "open":
        skipped.append({"task_id": goes, "why": f"Task-{goes} is not open ({dup['status']}); only an open task can be merged away"})
        return False
    reason = R.merge_target_problem(cur, keep)
    if reason:
        skipped.append({"task_id": goes, "why": reason})
        return False
    moved = {"links": 0, "reminders": 0, "tasks": 0}
    for ln in cur.execute("SELECT id, kind, ref FROM links WHERE task_id = ? ORDER BY id", (goes,)).fetchall():
        if cur.execute("SELECT 1 FROM links WHERE task_id = ? AND kind = ? AND ref = ?", (keep, ln["kind"], ln["ref"])).fetchone():
            continue                                         # the survivor has it already; this row stays where it is
        cur.execute("UPDATE links SET task_id = ? WHERE id = ?", (keep, ln["id"]))
        undo.append({"move": "link", "id": ln["id"], "from": goes, "to": keep})
        moved["links"] += 1
    for rm in cur.execute("SELECT id FROM reminders WHERE task_id = ? AND status IN ('pending', 'snoozed') ORDER BY id", (goes,)).fetchall():
        cur.execute("UPDATE reminders SET task_id = ? WHERE id = ?", (keep, rm["id"]))
        undo.append({"move": "reminder", "id": rm["id"], "from": goes, "to": keep})
        moved["reminders"] += 1
    for rel in [dict(r) for r in cur.execute("SELECT * FROM relations WHERE (src = ? OR dst = ?) AND removed_at IS NULL ORDER BY id", (goes, goes)).fetchall()]:
        if rel["kind"] == "same_as" and rel["src"] == goes:
            # Where the duplicate went before a reopen that left the row behind (data from before
            # reopen removed it): stale, since the duplicate is open. Removed here, never moved (on the
            # survivor it would say the survivor went there), so the merge below records its own.
            R.remove(cur, rel["id"], batch_id)
            _link_changes(cur, batch_id, rel, added=False)
            undo.append({"relation_id": rel["id"], "undo": "restore"})
            continue
        other = rel["dst"] if rel["src"] == goes else rel["src"]
        src, dst = (keep, rel["dst"]) if rel["src"] == goes else (rel["src"], keep)
        R.remove(cur, rel["id"], batch_id)                   # first, so the old row does not count against its own move
        readd = other != keep and not R.find(cur, src, dst, rel["kind"])
        if readd:
            reason = R.check(cur, src, dst, rel["kind"])
            if reason:
                R.restore(cur, rel["id"])
                skipped.append({"task_id": goes, "why": f"Task-{goes}'s link to Task-{other} was not moved: {reason}"})
                continue
        _link_changes(cur, batch_id, rel, added=False)
        undo.append({"relation_id": rel["id"], "undo": "restore"})
        if readd:
            rid = R.add(cur, src, dst, rel["kind"], rel["why"], source, batch_id)
            _link_changes(cur, batch_id, dict(cur.execute("SELECT * FROM relations WHERE id = ?", (rid,)).fetchone()), added=True)
            undo.append({"relation_id": rid, "undo": "remove"})
            moved["tasks"] += 1
    if dup.get("due") and not surv.get("due"):
        _write_fields(cur, surv, {"due": dup["due"], "due_is_datetime": dup.get("due_is_datetime"), "hard": dup.get("hard")}, batch_id, undo)
    gone_day = plans.live_day(cur, goes)                      # the planned day travels as the due date does (C8): to a survivor with none;
    if gone_day and not plans.live_day(cur, keep):            # the duplicate keeps its row as its record; no C5 check (it moves what was)
        _plan_write(cur, keep, gone_day, batch_id, undo)
    # A sent-mail watch moves too: the mail sweep reads watches on open tasks only, so one left on the dropped
    # duplicate would never fire. The survivor's own watch wins. Undo puts it back on the duplicate.
    watch = {}
    if dup.get("close_on_sent_since"):
        if surv.get("close_on_sent_since"):
            skipped.append({"task_id": goes, "why": f"Task-{goes}'s sent-mail watch was not carried: Task-{keep} has its own"})
        else:
            _write_fields(cur, surv, {"close_on_sent_since": dup["close_on_sent_since"], "close_on_sent_to": dup.get("close_on_sent_to")}, batch_id, undo)
            watch = {"close_on_sent_since": None, "close_on_sent_to": None}
    _write_fields(cur, dup, {"status": "dropped", "completed_at": today.isoformat(), "closed_by": "merge", "top_rank": None, **watch}, batch_id, undo)
    rid = R.add(cur, goes, keep, "same_as", f.get("why"), source, batch_id)          # any older same_as of the duplicate was removed above
    _link_changes(cur, batch_id, dict(cur.execute("SELECT * FROM relations WHERE id = ?", (rid,)).fetchone()), added=True, extra={keep: {"moved": moved}})
    undo.append({"relation_id": rid, "undo": "remove"})
    _judge_suggestions(conn, cur, goes, keep, batch_id, undo, skipped)
    return True


def _judge_suggestions(conn, cur, a: int, b: int, batch_id: int, undo: list, skipped: list) -> None:
    """The link or merge just written answers every waiting suggestion for the pair (either order,
    any kind): judged `applied` in this batch, so its undo brings the card back."""
    for s in R.pending_suggestions(cur, {a}).get(a, []):
        if s["other"] == b:
            _judge_evidence(conn, cur, {"op": "judge_evidence", "task_id": a, "fields": {"evidence_id": s["evidence_id"], "verdict": "applied"}}, batch_id, undo, skipped)


REMINDER_ACTS = ("done", "snoozed", "done_said")      # done_said: its outcome was saved (reminders.save_outcome)


def _reminder_status(cur, ch: dict, batch_id: int, before: int, undo: list, skipped: list) -> None:
    """A notification's Done or Snooze (`reminders.act`), Python callers only (the API strips the key): the
    reminder that fired is marked `done` or `snoozed` (or `done_said` with its outcome) in the same batch as the task's Done or the snooze's new
    reminder, so the batch's Undo arms it again (its buttons work again) and a snooze's new reminder is named
    as one in the Log (`snoozed` on its `reminder` change)."""
    rs = ch["reminder_status"]
    rid, status = rs.get("id"), rs.get("status")
    r = cur.execute("SELECT id, task_id, status FROM reminders WHERE id = ?", (rid,)).fetchone() if type(rid) is int else None
    if not r or status not in REMINDER_ACTS:
        skipped.append({"task_id": ch.get("task_id"), "why": "reminder_status names no reminder, or a status other than done, snoozed or done_said"})
        return
    if r["status"] == status:
        return
    cur.execute("UPDATE reminders SET status = ? WHERE id = ?", (status, rid))
    undo.append({"task_id": r["task_id"], "reminder_id": rid, "status_was": r["status"], "status_now": status})
    if status == "snoozed" and ch.get("op") == "add_reminder":
        made = cur.execute("SELECT id, new FROM changes WHERE batch_id = ? AND field = 'reminder' AND id > ? ORDER BY id DESC LIMIT 1", (batch_id, before)).fetchone()
        if made:
            cur.execute("UPDATE changes SET new = ? WHERE id = ?", (json.dumps(dict(json.loads(made["new"]), snoozed=True)), made["id"]))


def _follow_thread(conn, cur, ch: dict, batch_id: int, undo: list, skipped: list, refs: dict | None = None) -> bool:
    """`follow_thread`: an open task follows a mail thread from now on (a `mail_thread` row in
    `links`, seen up to `fields.at`, so the sweep does not call the mail the card came from "Thread
    updated"). Accepting "This mail is about Task-N. Follow its thread?" (mail_triage.py). A thread
    the task already follows is a no-op; undo deletes the row this batch inserted. `task_id` may be the
    ref of a task created earlier in the batch (a Review card's Create follows the mail it came from)."""
    f = ch.get("fields") if isinstance(ch.get("fields"), dict) else {}
    tid = _link_end(ch.get("task_id"), refs or {})[0]
    task = get_task(conn, tid) if tid is not None else None
    if not task:
        skipped.append({"task_id": ch.get("task_id"), "why": "no such task"})
        return False
    if task["status"] != "open":
        skipped.append({"task_id": tid, "why": f"Task-{tid} is not open"})
        return False
    conv = f.get("conversation_id")
    if not isinstance(conv, str) or not conv.strip():
        skipped.append({"task_id": tid, "why": "follow_thread needs fields.conversation_id"})
        return False
    if len(conv) > 300:
        skipped.append({"task_id": tid, "why": "follow_thread's conversation_id is over 300 characters"})
        return False
    if cur.execute("SELECT 1 FROM links WHERE task_id = ? AND kind = 'mail_thread' AND ref = ?", (tid, conv)).fetchone():
        return False
    subject = str(f["subject"])[:120] if f.get("subject") else None
    account = str(f["account"]) if f.get("account") else None
    cur.execute("INSERT INTO links (task_id, kind, ref, label, account, created_at, last_seen_at) VALUES (?, 'mail_thread', ?, ?, ?, ?, ?)",
                (tid, conv, subject, account, now_iso(), str(f["at"]) if f.get("at") else None))
    lid = cur.lastrowid
    cur.execute("INSERT INTO changes (batch_id, task_id, field, old, new) VALUES (?, ?, 'thread', NULL, ?)",
                (batch_id, tid, json.dumps({"conversation_id": conv, "subject": subject})))
    cur.execute("UPDATE tasks SET edited_at = ? WHERE id = ?", (now_iso(), tid))
    undo.append({"task_id": tid, "thread_link_id": lid})
    return True


def _record_op(conn, cur, ch: dict, batch_id: int, time_bounds, undo: list, skipped: list) -> bool:
    """`time_answer`, `start_mark`, `followup_answer`: one row in `task_time` or `task_answers` beside the task, whatever its
    status (a closed task takes them). The task's live row of that kind, if any, is marked removed by this batch first (and
    a row an older build's undo left unmarked with it, so the slot is free); an answer equal to the live one writes nothing.
    One `changes` row (field `time` or `answer`, `old` the replaced record or null); no `tasks` column is written."""
    from . import task_records            # lazy: task_records calls apply()
    op = ch["op"]
    tid = ch.get("task_id")
    f = ch.get("fields") if isinstance(ch.get("fields"), dict) else {}
    if type(tid) is not int or not get_task(conn, tid):
        skipped.append({"task_id": tid, "why": "no such task"})
        return False
    now = now_iso()
    if op == "time_answer":
        table, kind, field = "task_time", "took", "time"
        bucket, how = f.get("bucket"), f.get("how")
        if bucket not in definitions.TIME_BUCKETS + (definitions.TIME_UNSURE,):
            skipped.append({"task_id": tid, "why": f"{str(bucket)[:40]!r} is not a time answer"})
            return False
        if how not in TIME_HOWS:
            skipped.append({"task_id": tid, "why": f"a time answer's how is one of {', '.join(TIME_HOWS)}"})
            return False
        if bucket == definitions.TIME_UNSURE:
            lo = hi = None
        else:
            b = time_bounds.get(bucket) if isinstance(time_bounds, dict) else None
            if not (isinstance(b, (tuple, list)) and len(b) == 2 and all(type(x) is int for x in b)):
                skipped.append({"task_id": tid, "why": NO_BOUNDS})
                return False
            lo, hi = b
        live = task_records.live(conn, table, tid, kind)
        if live and live["bucket"] == bucket:
            return False
        old = {"kind": "took", "bucket": live["bucket"], "how": live["how"]} if live else None
        new = {"kind": "took", "bucket": bucket, "how": how}
        insert = ("INSERT INTO task_time (task_id, kind, bucket, lo_min, hi_min, at, how, batch_id) VALUES (?, 'took', ?, ?, ?, ?, ?, ?)",
                  (tid, bucket, lo, hi, now, how, batch_id))
    elif op == "start_mark":
        table, kind, field = "task_time", "start", "time"
        live = task_records.live(conn, table, tid, kind)
        if live:
            skipped.append({"task_id": tid, "why": f"Task-{tid} is already marked as being worked on"})
            return False
        old, new = None, {"kind": "start", "at": now}
        insert = ("INSERT INTO task_time (task_id, kind, at, batch_id) VALUES (?, 'start', ?, ?)", (tid, now, batch_id))
    else:
        table, field = "task_answers", "answer"
        kind, answer, how = f.get("kind"), f.get("answer"), f.get("how")
        if kind not in ANSWER_KINDS:
            skipped.append({"task_id": tid, "why": f"{str(kind)[:40]!r} is not a follow-up question"})
            return False
        if answer not in ANSWER_KINDS[kind]:
            skipped.append({"task_id": tid, "why": f"{str(answer)[:40]!r} is not an answer to that question"})
            return False
        if how not in ANSWER_HOWS:
            skipped.append({"task_id": tid, "why": f"a follow-up answer's how is one of {', '.join(ANSWER_HOWS)}"})
            return False
        detail, detail_json = f.get("detail"), None
        if detail is not None:                    # 1b: only a tag answer (Check tags, later the tag question) carries one
            if kind != "tag":
                skipped.append({"task_id": tid, "why": "only an answer about tags takes a detail"})
                return False
            detail_json = json.dumps(detail, ensure_ascii=False, sort_keys=True, separators=(",", ":")) if isinstance(detail, dict) else None
            if detail_json is None or len(detail_json.encode()) > DETAIL_MAX:
                skipped.append({"task_id": tid, "why": f"a tag answer's detail is an object of at most {DETAIL_MAX // 1024} KB"})
                return False
        live = task_records.live(conn, table, tid, kind)
        if live and live["answer"] == answer and live["detail_json"] == detail_json:
            return False
        old = {"kind": kind, "answer": live["answer"]} if live else None
        new = {"kind": kind, "answer": answer}
        insert = ("INSERT INTO task_answers (task_id, kind, answer, detail_json, how, at, batch_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
                  (tid, kind, answer, detail_json, how, now, batch_id))
    cur.execute(f"UPDATE {table} SET removed_batch_id = ? WHERE task_id = ? AND kind = ? AND removed_batch_id IS NULL", (batch_id, tid, kind))
    cur.execute(*insert)
    row_id = cur.lastrowid
    cur.execute("INSERT INTO changes (batch_id, task_id, field, old, new) VALUES (?, ?, ?, ?, ?)",
                (batch_id, tid, field, json.dumps(old) if old else None, json.dumps(new)))
    undo.append({"task_id": tid, "record": table, "row_id": row_id, "replaced_id": live["id"] if live else None, "batch_id": batch_id})
    return True


def _json_or_none(raw):
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return None


def _live_tags(conn, task_id: int, lst: str) -> list[dict]:
    """A task's live rows of one list (their batch not undone, as task_records.live), in the order written."""
    return [dict(r) for r in conn.execute("SELECT t.key, t.by, t.batch_id, t.at FROM task_tags t JOIN batches b ON b.id = t.batch_id "
                                          "WHERE t.task_id = ? AND t.list = ? AND b.undone_at IS NULL ORDER BY t.rowid", (task_id, lst)).fetchall()]


def _owner_lists(conn, task_id: int) -> set[str]:
    """The lists whose newest `tags` change, of a batch not undone, is an owner batch's (as tags.state reads them). ONE
    SELECT, read inside the caller's write transaction, so a run's batch sees a pick the owner applied while it ran."""
    newest: dict[str, bool] = {}
    for r in conn.execute("SELECT c.new, b.source, b.cause_json FROM changes c JOIN batches b ON b.id = c.batch_id "
                          "WHERE c.task_id = ? AND c.field = ? AND b.undone_at IS NULL ORDER BY c.id", (task_id, TAG_FIELD)).fetchall():
        new, cause = _json_or_none(r["new"]), _json_or_none(r["cause_json"])
        if not isinstance(new, dict):
            continue
        his = definitions.owner_batch(r["source"], cause if isinstance(cause, dict) else None)[0]
        for lst in TAG_LISTS:
            if lst in new:
                newest[lst] = his                             # rows come oldest first: the newest wins
    return {lst for lst, his in newest.items() if his}


def _tag_op(conn, cur, ch: dict, batch_id: int, source: str, cause, tag_keys, undo: list, skipped: list) -> bool:
    """`tag`: replace a task's set for each list `fields.lists` names (type, skill, signal), any status (a closed task
    takes tags). A key not in the caller's `tag_keys[list]` is skipped with a reason and the rest stands; a list that gave
    keys and had every one refused is not written at all (an explicitly empty list is: "nothing fits"); without
    `tag_keys` the op is skipped whole. `by` is owner for an owner batch (`definitions.owner_batch`), else model. A batch
    not his skips (TAG_YOURS) each list whose newest live change is an owner batch's (`_owner_lists`), whatever the run read
    when it started; the other lists stand. An owner
    batch writes only the lists it changes (nothing when none changes, as a field edit); any other batch always writes,
    since its row is the record that the task was looked at. Per list written: every row of the list deleted (live or
    left by an older build's undo: the key is the table's), one row per key, and for the op ONE `changes` row (field
    `tags`, `old` / `new` as {list: keys}). No `tasks` column is written. Undo restores a list list by list (_undo_entries)."""
    tid = ch.get("task_id")
    if tag_keys is None:
        skipped.append({"task_id": tid, "why": NO_TAG_KEYS})
        return False
    if type(tid) is not int or not get_task(conn, tid):
        skipped.append({"task_id": tid, "why": "no such task"})
        return False
    f = ch.get("fields") if isinstance(ch.get("fields"), dict) else {}
    named = f.get("lists")
    if (not isinstance(named, dict) or not named or any(k not in TAG_LISTS for k in named)
            or any(not isinstance(v, list) or not all(isinstance(x, str) for x in v) for v in named.values())):
        skipped.append({"task_id": tid, "why": TAG_SHAPE})
        return False
    want: dict[str, list[str]] = {}
    for lst in TAG_LISTS:
        if lst not in named:
            continue
        allowed = tag_keys.get(lst) if isinstance(tag_keys, dict) else None
        keep: list[str] = []
        for k in named[lst]:
            if not allowed or k not in allowed:
                skipped.append({"task_id": tid, "why": f"'{k[:40]}' is not in your list of {TAG_WORDS[lst]}"})
            elif k not in keep:
                keep.append(k)
        if named[lst] and not keep:                           # every key it gave was refused: the list is left as it is
            continue                                          # (an explicitly empty list is written: "nothing fits")
        want[lst] = keep
    if not want:
        return False
    if len(want.get("type", [])) > 1:
        skipped.append({"task_id": tid, "why": TWO_TYPES})
        return False
    his = definitions.owner_batch(source, cause if isinstance(cause, dict) else None)[0]
    by = "owner" if his else "model"
    if not his:                                               # a run read the lists when it started: his pick since then stays (F1)
        mine = _owner_lists(conn, tid)
        for lst in [lst for lst in want if lst in mine]:
            skipped.append({"task_id": tid, "why": TAG_YOURS.format(tid=tid, what=TAG_WORDS[lst])})
            del want[lst]
        if not want:
            return False
    olds = {lst: _live_tags(conn, tid, lst) for lst in want}
    if his:                                                   # an owner's edit writes only what it changes
        want = {lst: keys for lst, keys in want.items() if set(keys) != {r["key"] for r in olds[lst]}}
        if not want:
            return False
    now = now_iso()
    entry: dict[str, dict] = {}
    for lst, keys in want.items():
        cur.execute("DELETE FROM task_tags WHERE task_id = ? AND list = ?", (tid, lst))
        for k in keys:
            cur.execute("INSERT INTO task_tags (task_id, list, key, by, batch_id, at) VALUES (?, ?, ?, ?, ?, ?)", (tid, lst, k, by, batch_id, now))
        entry[lst] = {"old": [[r["key"], r["by"], r["batch_id"], r["at"]] for r in olds[lst]], "new": list(keys)}
    cur.execute("INSERT INTO changes (batch_id, task_id, field, old, new) VALUES (?, ?, ?, ?, ?)",
                (batch_id, tid, TAG_FIELD, json.dumps({lst: [r["key"] for r in olds[lst]] for lst in want}), json.dumps(want)))
    undo.append({"task_id": tid, "tags": entry, "batch_id": batch_id})
    return True


def _undo_tags(conn, u: dict, skipped: list) -> int:
    """Undo one `tag` entry list by list: a list whose live rows are exactly what the batch wrote, all of this batch, and
    that no later batch not undone named since, gets its old rows back as they were (by, batch id, at); any other is
    skipped and said. Returns the lists restored (each counts one); a malformed entry is UNKNOWN_UNDO."""
    tid, bid, tg = u.get("task_id"), u.get("batch_id"), u.get("tags")

    def ok_old(o) -> bool:
        return (isinstance(o, list) and len(o) == 4 and all(isinstance(x, str) for x in (o[0], o[1], o[3])) and type(o[2]) is int)
    if (type(tid) is not int or type(bid) is not int or not isinstance(tg, dict) or not tg
            or any(lst not in TAG_LISTS or not isinstance(v, dict) for lst, v in tg.items())
            or any(not isinstance(v.get("old"), list) or not all(ok_old(o) for o in v["old"])
                   or not isinstance(v.get("new"), list) or not all(isinstance(k, str) for k in v["new"]) for v in tg.values())):
        skipped.append({"task_id": tid if type(tid) is int else None, "why": UNKNOWN_UNDO})
        return 0
    later = [_json_or_none(r[0]) for r in conn.execute(
        "SELECT c.new FROM changes c JOIN batches b ON b.id = c.batch_id WHERE c.task_id = ? AND c.field = ? AND c.batch_id > ? "
        "AND b.undone_at IS NULL", (tid, TAG_FIELD, bid)).fetchall()]
    restored = 0
    for lst in TAG_LISTS:
        if lst not in tg:
            continue
        live = _live_tags(conn, tid, lst)
        if (sorted(r["key"] for r in live) != sorted(tg[lst]["new"]) or any(r["batch_id"] != bid for r in live)
                or any(isinstance(n, dict) and lst in n for n in later)):
            skipped.append({"task_id": tid, "why": f"Task-{tid}: its {TAG_WORDS[lst]} were changed after this batch; left as they are"})
            continue
        conn.execute("DELETE FROM task_tags WHERE task_id = ? AND list = ?", (tid, lst))
        for k, by, ob, at in tg[lst]["old"]:
            conn.execute("INSERT INTO task_tags (task_id, list, key, by, batch_id, at) VALUES (?, ?, ?, ?, ?, ?)", (tid, lst, k, by, ob, at))
        restored += 1
    return restored


def _plan_op(conn, cur, ch: dict, batch_id: int, today: date, undo: list, skipped: list, refs: dict) -> bool:
    """`plan`: set (`fields.day` a `YYYY-MM-DD` day) or clear (`fields.day` null) an OPEN task's planned day. The task is an id
    or the ref of a create earlier in this batch (`_link_end`). Refused with a reason, writing nothing: no task (NO_PLAN_TASK,
    or "no such task"), a task not open (plans.CLOSED), a `fields` without the key `day` or a day neither null nor a string
    (plans.SHAPE), a day `plans.problem` refuses (C5, against the batch's `today`). Then `_plan_write`."""
    raw_id = ch.get("task_id")
    tid, why = _link_end(raw_id, refs)
    if tid is None:
        skipped.append({"task_id": raw_id, "why": why or NO_PLAN_TASK})
        return False
    t = cur.execute("SELECT status FROM tasks WHERE id = ?", (tid,)).fetchone()
    if t is None:
        skipped.append({"task_id": tid, "why": "no such task"})
        return False
    if t["status"] != "open":
        skipped.append({"task_id": tid, "why": plans.CLOSED.format(tid=tid, status=t["status"])})
        return False
    f = ch.get("fields")
    if not isinstance(f, dict) or "day" not in f or not (f["day"] is None or isinstance(f["day"], str)):
        skipped.append({"task_id": tid, "why": plans.SHAPE})
        return False
    day = f["day"]
    if day is not None:
        reason = plans.problem(day, today)
        if reason:
            skipped.append({"task_id": tid, "why": reason})
            return False
    return _plan_write(cur, tid, day, batch_id, undo)


def _plan_write(cur, task_id: int, day: str | None, batch_id: int, undo: list) -> bool:
    """The one writer of a plan (the `plan` op and a merge's carry; `_undo_plan` restores). Nothing when the live day already is
    `day` (a clear of no plan included): False. Else the row is deleted (`day` None) or replaced (set_at now, this batch), ONE
    `changes` row (field PLAN_FIELD, `old` the live day and `new` the day, each as JSON or null) and the undo entry
    {"task_id", "plan": {"old": [day, set_at, batch_id] of the row as it was (live or not) or None, "new": day}, "batch_id"}.
    No `tasks` column is written (edited_at included)."""
    was = cur.execute("SELECT day, set_at, batch_id FROM task_plans WHERE task_id = ?", (task_id,)).fetchone()
    live = plans.live_day(cur, task_id)
    if live == day:
        return False
    if day is None:
        cur.execute("DELETE FROM task_plans WHERE task_id = ?", (task_id,))
    else:
        cur.execute("INSERT OR REPLACE INTO task_plans (task_id, day, set_at, batch_id) VALUES (?, ?, ?, ?)", (task_id, day, now_iso(), batch_id))
    cur.execute("INSERT INTO changes (batch_id, task_id, field, old, new) VALUES (?, ?, ?, ?, ?)",
                (batch_id, task_id, PLAN_FIELD, json.dumps(live) if live is not None else None, json.dumps(day) if day is not None else None))
    undo.append({"task_id": task_id, "plan": {"old": [was["day"], was["set_at"], was["batch_id"]] if was else None, "new": day},
                 "batch_id": batch_id})
    return True


def _undo_plan(conn, u: dict, skipped: list) -> int:
    """Undo one plan entry: only when the row is still this batch's write (`new` None and no row, or a row holding `new` whose
    batch is the entry's), else skipped with PLAN_CHANGED. Then the row as it was: deleted (`old` None) or put back with its
    day, set_at and batch id. Not checked against C5 (it restores what was: a passed plan comes back). Returns 1 when restored;
    a malformed entry is UNKNOWN_UNDO."""
    tid, bid, pl = u.get("task_id"), u.get("batch_id"), u.get("plan")
    old = pl.get("old") if isinstance(pl, dict) else None
    if (type(tid) is not int or type(bid) is not int or not isinstance(pl, dict) or "old" not in pl or "new" not in pl
            or not (pl["new"] is None or isinstance(pl["new"], str))
            or not (old is None or (isinstance(old, list) and len(old) == 3 and isinstance(old[0], str) and isinstance(old[1], str)
                                    and (old[2] is None or type(old[2]) is int)))):
        skipped.append({"task_id": tid if type(tid) is int else None, "why": UNKNOWN_UNDO})
        return 0
    now = conn.execute("SELECT day, batch_id FROM task_plans WHERE task_id = ?", (tid,)).fetchone()
    ours = now is None if pl["new"] is None else (now is not None and now["day"] == pl["new"] and now["batch_id"] == bid)
    if not ours:
        skipped.append({"task_id": tid, "why": PLAN_CHANGED.format(tid=tid)})
        return 0
    if old is None:
        conn.execute("DELETE FROM task_plans WHERE task_id = ?", (tid,))
    else:
        conn.execute("INSERT OR REPLACE INTO task_plans (task_id, day, set_at, batch_id) VALUES (?, ?, ?, ?)", (tid, old[0], old[1], old[2]))
    return 1


def _apply_one(conn, cur, ch: dict, batch_id: int, source: str, today: date, closed_by: str, undo: list, skipped: list) -> bool:
    """Apply one change; returns True when it wrote something. Anything malformed is skipped with a
    reason (a tray saved by an older UI build may lack task_id), never raised."""
    if ch.get("op") == "judge_evidence":
        return _judge_evidence(conn, cur, ch, batch_id, undo, skipped)
    try:
        task_id = int(ch.get("task_id"))
    except (TypeError, ValueError):
        skipped.append({"task_id": ch.get("task_id"), "why": "missing or invalid task_id"})
        return False
    task = get_task(conn, task_id)
    if not task:
        skipped.append({"task_id": task_id, "why": "no such task"})
        return False
    if ch.get("op") == "add_reminder":
        # A reminder is a row of its own, not a task field, so it rides beside any decision on
        # the same task (Keep, Later, even Drop) and is cancelled by the batch's undo.
        try:
            rf = _reminder_fields(ch)
        except ValueError as e:
            skipped.append({"task_id": task["id"], "why": str(e)})
            return False
        _add_reminder(cur, task["id"], rf, batch_id, source, undo)
        return True
    try:
        if ch.get("op") == "add_note":                       # appended here, so it lands after whatever the text is by now
            text = str((ch.get("fields") or {}).get("text") or "").strip()[:1000]
            if not text:
                raise ValueError("a note needs fields.text")
            old = task.get("context") or ""
            fields = {"context": (old + "\n" if old else "") + f"{today.isoformat()}: {text}"}
        elif ch.get("op") == "watch_sent":                     # the watch columns are written by these two ops only
            fields = watch_fields(task, (ch.get("fields") or {}).get("to"))
        elif ch.get("op") == "unwatch_sent":
            fields = {"close_on_sent_since": None, "close_on_sent_to": None}
        else:
            fields = _resolve(conn, ch, today, closed_by)
    except ValueError as e:
        skipped.append({"task_id": task["id"], "why": str(e)})
        return False
    if "due" in fields and not fields["due"]:
        # Removing the date: None (never ""), and what only means something beside a date goes with
        # it, so an undated row is not left "hard" or flagged as carrying a time.
        fields["due"] = None
        fields["hard"] = fields["due_is_datetime"] = 0      # even beside an explicit hard: true
    expect = ch.get("expect")
    if isinstance(expect, dict):                             # a staged edit carries the text it started from
        for k, want in expect.items():
            if k in fields and _norm_text(task.get(k)) != _norm_text(want):
                skipped.append({"task_id": task["id"], "why": f"Task-{task['id']} {k} changed since this edit was staged; not applied"})
                return False
    wrote = _write_fields(cur, task, fields, batch_id, undo)
    if wrote and ch.get("op") == "reopen" and task.get("status") != "open":
        _unmerge(cur, task["id"], batch_id, undo)
    return wrote


def _unmerge(cur, task_id: int, batch_id: int, undo: list) -> None:
    """A reopened task is a task of its own again: its `same_as` rows (where a merge or the import
    sent it) are removed in the same batch, so nothing that names it is redirected to the row it was
    merged into, and nothing reads it as merged any more. What the merge moved stays on the survivor;
    the batch's undo restores the rows."""
    for rel in [dict(r) for r in cur.execute("SELECT * FROM relations WHERE src = ? AND kind = 'same_as' AND removed_at IS NULL ORDER BY id", (task_id,)).fetchall()]:
        R.remove(cur, rel["id"], batch_id)
        _link_changes(cur, batch_id, rel, added=False)
        undo.append({"relation_id": rel["id"], "undo": "restore"})


def _write_fields(cur, task: dict, fields: dict, batch_id: int, undo: list) -> bool:
    """Diff `fields` against the task, write what differs: one changes row and one undo entry (with
    the value written, so undo can tell a later edit) per field, edited_at bumped. False when nothing differs."""
    diffs = {k: v for k, v in fields.items() if task.get(k) != v}
    if not diffs:
        if "last_reviewed_at" in fields:   # a repeat Keep the same day: no diff, but the owner has seen the neighbours again
            cur.execute("UPDATE tasks SET neighbours_seen_at = ? WHERE id = ?", (now_iso(), task["id"]))
        return False
    for k, v in diffs.items():
        cur.execute("INSERT INTO changes (batch_id, task_id, field, old, new) VALUES (?, ?, ?, ?, ?)",
                    (batch_id, task["id"], k, json.dumps(task.get(k)), json.dumps(v)))
        undo.append({"task_id": task["id"], "field": k, "old": task.get(k), "new": v})
    sets = ", ".join(f"{k} = ?" for k in diffs) + ", edited_at = ?"
    now = now_iso()
    args = tuple(diffs.values()) + (now,)
    if "last_reviewed_at" in fields:   # a Review decision: the owner has seen the neighbours (a stamp, no changes row)
        sets += ", neighbours_seen_at = ?"
        args += (now,)
    cur.execute(f"UPDATE tasks SET {sets} WHERE id = ?", args + (task["id"],))
    return True


def _judge_evidence(conn, cur, ch: dict, batch_id: int, undo: list, skipped: list) -> bool:
    """A verdict on a sweep's finding or a planner proposal (`evidence` row): dismissed, reviewed,
    applied or staged. Recorded as a change (task 0 when the evidence names no task) and reverted by
    the batch's undo, so a dismissal is never a bare judged_at mark. Judged evidence is left alone."""
    f = ch.get("fields") or {}
    try:
        eid = int(f.get("evidence_id"))
    except (TypeError, ValueError):
        skipped.append({"task_id": ch.get("task_id"), "why": "judge_evidence needs evidence_id"})
        return False
    verdict = str(f.get("verdict") or "")
    e = conn.execute("SELECT id, task_id, judged_at FROM evidence WHERE id = ?", (eid,)).fetchone()
    if not e:
        skipped.append({"task_id": ch.get("task_id"), "why": f"no such evidence {eid}"})
        return False
    if verdict not in VERDICTS:
        skipped.append({"task_id": ch.get("task_id"), "why": "verdict must be one of " + ", ".join(VERDICTS)})
        return False
    if e["judged_at"]:
        return False
    tid = int(e["task_id"] or 0)
    cur.execute("INSERT INTO changes (batch_id, task_id, field, old, new) VALUES (?, ?, 'evidence', ?, ?)",
                (batch_id, tid, json.dumps({"evidence_id": eid, "verdict": None}), json.dumps({"evidence_id": eid, "verdict": verdict})))
    cur.execute("UPDATE evidence SET judged_at = ?, verdict = ? WHERE id = ?", (now_iso(), verdict, eid))
    undo.append({"task_id": tid, "evidence_id": eid})
    return True


def undo(conn: sqlite3.Connection, batch_id: int) -> dict:
    """Undo a batch once. An entry that can no longer be undone safely (a link restore that would
    duplicate or loop, an entry it does not know) is skipped and reported, never raised. The ripples
    it caused are followed first (newest writes go first, so a field both wrote comes back whole), and
    a ripple it queued that has not run is taken out of the queue (`ripple.unqueue`), in the same
    transaction. Any error rolls back: the API shares one connection, and an open transaction holds
    the write lock. When nothing was restored and every entry was skipped as changed since, nothing is
    written and the batch is not marked undone (`undone` False in the answer; it can be undone later)."""
    b = conn.execute("SELECT * FROM batches WHERE id = ?", (batch_id,)).fetchone()
    if not b:
        raise NoSuchBatch(batch_id)
    if b["undone_at"]:
        return {"batch_id": batch_id, "restored": 0, "skipped": [], "already": True, "undone": True, "ripples_undone": [], "ripples_kept": []}
    undone: list[int] = []
    kept: list[int] = []
    entries = _entries(b["undo_json"])                           # before any write: broken data changes nothing
    try:
        if b["source"] != "ripple":                              # a ripple's own undo looks for nothing: a ripple never causes one
            _follow_ripples(conn, batch_id, undone, kept)        # before the cause's own entries: the ripple wrote after it
        restored, skipped = _undo_entries(conn, entries)
        if not restored and skipped and all(s["why"] != UNKNOWN_UNDO for s in skipped):
            # Everything it wrote was changed since: nothing is undone, its ripples included, and it stays
            # undoable (once the later change is undone, this one can be). An entry Factotum does not know
            # never becomes undoable, so a batch with one is marked as today.
            conn.rollback()
            return {"batch_id": batch_id, "restored": 0, "skipped": skipped, "already": False, "undone": False,
                    "ripples_undone": [], "ripples_kept": []}
        conn.execute("UPDATE batches SET undone_at = ? WHERE id = ?", (now_iso(), batch_id))
        from . import ripple                                     # here, not at the top: ripple imports batches
        ripple.unqueue(conn, batch_id)                           # a ripple it queued that has not run never runs for it
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"batch_id": batch_id, "restored": restored, "skipped": skipped, "already": False, "undone": True,
            "ripples_undone": sorted(undone), "ripples_kept": sorted(kept)}


def _follow_ripples(conn: sqlite3.Connection, batch_id: int, undone: list[int], kept: list[int]) -> None:
    """Undo, in the caller's transaction, every not-undone ripple batch that `batch_id` caused, whole,
    when every field it wrote still holds what it wrote; otherwise leave it whole and record on its
    cause that the cause was undone. Newest first, so a later ripple over the same text goes first.
    An undone ripple that had other causes, not undone, queues them again (`ripple.enqueue`), so the
    next run brings its neighbours up to date for what is still true."""
    again: set[int] = set()
    for r in conn.execute("SELECT id, cause_json, undo_json FROM batches WHERE source = 'ripple' AND undone_at IS NULL AND id > ? "
                          "ORDER BY id DESC", (batch_id,)).fetchall():
        try:
            cause = json.loads(r["cause_json"] or "null")
        except ValueError:
            continue
        if not isinstance(cause, dict) or not isinstance(cause.get("batches"), list) or batch_id not in cause["batches"]:
            continue
        try:
            entries = _entries(r["undo_json"])
        except BrokenUndo:                                       # a ripple that cannot be undone is kept, and says its cause went
            entries = None
        if entries is not None and _in_place(conn, entries):
            _undo_entries(conn, entries)
            conn.execute("UPDATE batches SET undone_at = ? WHERE id = ?", (now_iso(), r["id"]))
            undone.append(r["id"])
            again.update(x for x in cause["batches"] if type(x) is int and x != batch_id)
        else:
            cause.update(cause_undone_at=now_iso(), cause_undone_batch=batch_id)
            conn.execute("UPDATE batches SET cause_json = ? WHERE id = ?", (json.dumps(cause), r["id"]))
            kept.append(r["id"])
    if again:
        from . import ripple                                     # here, not at the top: ripple imports batches
        queued = {i for q in ripple.pending(conn) for i in q["batches"]}
        for o in conn.execute("SELECT id, source FROM batches WHERE id IN (SELECT value FROM json_each(?)) AND undone_at IS NULL ORDER BY id",
                              (json.dumps(sorted(again - queued)),)).fetchall():
            ripple.enqueue(conn, o["id"], o["source"])           # a cause still in force ripples again


def _in_place(conn: sqlite3.Connection, entries: list) -> bool:
    """True when every field entry that records what it wrote (`new`) still holds that value; relation,
    move, reminder, evidence and create entries do not count."""
    for u in entries:
        if isinstance(u, dict) and "field" in u and "new" in u:
            now_v = conn.execute(f"SELECT {u['field']} FROM tasks WHERE id = ?", (u["task_id"],)).fetchone()
            if now_v is not None and not _same_value(now_v[0], u["new"]):
                return False
    return True


def _undo_entries(conn: sqlite3.Connection, entries: list) -> tuple[int, list[dict]]:
    """Revert one batch's undo entries without committing. Returns (restored count, skipped list)."""
    restored = 0
    skipped: list[dict] = []
    # Newest first: a batch may set one field twice (an accepted suggestion, then the decision's
    # note), and each entry's `old` is the value just before it; forwards, the middle value would win.
    for u in reversed(entries):
        if not isinstance(u, dict):
            skipped.append({"task_id": None, "why": UNKNOWN_UNDO})
            continue
        if "relation_id" in u:
            skip = _undo_relation(conn, u)
            if skip:
                skipped.append(skip)
                continue
        elif "move" in u:                                    # a merge moved an outside link or a reminder; back unless it moved again since
            table = {"link": "links", "reminder": "reminders"}.get(u["move"])
            if table is None or not all(k in u for k in ("id", "from", "to")):
                skipped.append({"task_id": u.get("to"), "why": UNKNOWN_UNDO})
                continue
            try:
                n = conn.execute(f"UPDATE {table} SET task_id = ? WHERE id = ? AND task_id = ?", (u["from"], u["id"], u["to"])).rowcount
            except sqlite3.IntegrityError:                   # the old owner has that link again
                n = 0
            if not n:
                skipped.append({"task_id": u["to"], "why": f"Task-{u['to']}: a link or reminder moved by this merge was changed since; left as it is"})
                continue
        elif "thread_link_id" in u:                          # a followed thread; gone unless a merge moved it or it was removed since
            if not conn.execute("DELETE FROM links WHERE id = ? AND task_id = ?", (u["thread_link_id"], u.get("task_id"))).rowcount:
                skipped.append({"task_id": u.get("task_id"), "why": f"Task-{u.get('task_id')}: the thread link was moved or removed since; left as it is"})
                continue
            conn.execute("UPDATE tasks SET edited_at = ? WHERE id = ?", (now_iso(), u["task_id"]))
        elif "reminder_id" in u and "status_was" in u:        # a notification's Done or Snooze: armed again unless acted on since
            if not conn.execute("UPDATE reminders SET status = ? WHERE id = ? AND status = ?", (u["status_was"], u["reminder_id"], u.get("status_now"))).rowcount:
                skipped.append({"task_id": u.get("task_id"), "why": f"Task-{u.get('task_id')}: the reminder was changed since; left as it is"})
                continue
        elif "reminder_id" in u:
            conn.execute("UPDATE reminders SET status = 'cancelled' WHERE id = ?", (u["reminder_id"],))
        elif "evidence_id" in u:
            conn.execute("UPDATE evidence SET judged_at = NULL, verdict = NULL WHERE id = ?", (u["evidence_id"],))
        elif "created_task_id" in u:                         # a created task is dropped, not deleted — and left alone once a later decision closed it
            t = conn.execute("SELECT status FROM tasks WHERE id = ?", (u["created_task_id"],)).fetchone()
            if t and t["status"] != "open":
                skipped.append({"task_id": u["created_task_id"], "why": f"Task-{u['created_task_id']} was closed after it was created; left as it is"})
                continue
            conn.execute("UPDATE tasks SET status = 'dropped', completed_at = ?, closed_by = 'undo', top_rank = NULL, edited_at = ? WHERE id = ? AND status = 'open'",
                         (date.today().isoformat(), now_iso(), u["created_task_id"]))
        elif "record" in u:                                  # a record op's row: marked removed by this batch, never deleted; no tasks column
            table, rid, bid = u.get("record"), u.get("row_id"), u.get("batch_id")
            if table not in ("task_time", "task_answers") or type(rid) is not int or type(bid) is not int:
                skipped.append({"task_id": u.get("task_id"), "why": UNKNOWN_UNDO})
                continue
            if not conn.execute(f"UPDATE {table} SET removed_batch_id = ? WHERE id = ? AND removed_batch_id IS NULL", (bid, rid)).rowcount:
                skipped.append({"task_id": u.get("task_id"), "why": f"Task-{u.get('task_id')}: the answer was changed after this batch; left as it is"})
                continue
            if type(u.get("replaced_id")) is int:
                conn.execute(f"UPDATE {table} SET removed_batch_id = NULL WHERE id = ? AND removed_batch_id = ?", (u["replaced_id"], bid))
        elif "tags" in u:                                    # a tag op: list by list, never a tasks column (1b)
            restored += _undo_tags(conn, u, skipped)
            continue
        elif "plan" in u:                                    # a plan op or a merge's carry: the row as it was, never a tasks column
            restored += _undo_plan(conn, u, skipped)
            continue
        elif "field" in u:
            if "new" in u:                                   # entries from before this check carry no `new` and are restored unchecked
                now_v = conn.execute(f"SELECT {u['field']} FROM tasks WHERE id = ?", (u["task_id"],)).fetchone()
                if now_v is not None and not _same_value(now_v[0], u["new"]):
                    skipped.append({"task_id": u["task_id"], "why": f"Task-{u['task_id']} {u['field']} was changed after this batch; left as it is"})
                    continue
            conn.execute(f"UPDATE tasks SET {u['field']} = ?, edited_at = ? WHERE id = ?", (u["old"], now_iso(), u["task_id"]))
        else:
            skipped.append({"task_id": u.get("task_id"), "why": UNKNOWN_UNDO})
            continue
        restored += 1
    return restored, skipped


def _undo_relation(conn: sqlite3.Connection, u: dict) -> dict | None:
    """Undo one link entry: remove what the batch added, or restore what it removed unless that
    would now duplicate an active link or break a rule (a loop, a second goal). Returns the skip
    entry, or None when it was undone."""
    r = conn.execute("SELECT * FROM relations WHERE id = ?", (u["relation_id"],)).fetchone()
    if not r or u.get("undo") not in ("remove", "restore"):
        return {"task_id": u.get("task_id"), "why": UNKNOWN_UNDO}
    rel = dict(r)
    what = f"the link Task-{rel['src']} {R.WORDS.get(rel['kind'], rel['kind'])} Task-{rel['dst']}"
    if u["undo"] == "remove":
        if rel["removed_at"]:
            return {"task_id": rel["src"], "why": f"{what} was already removed"}
        R.remove(conn, rel["id"], None)
    else:
        if R.find(conn, rel["src"], rel["dst"], rel["kind"]):
            return {"task_id": rel["src"], "why": f"{what} was not restored: an identical link exists"}
        reason = R.check(conn, rel["src"], rel["dst"], rel["kind"], restoring=True)   # no closed-task rule on a restore
        if reason:
            return {"task_id": rel["src"], "why": f"{what} was not restored: {reason}"}
        R.restore(conn, rel["id"])
    conn.execute("UPDATE tasks SET edited_at = ? WHERE id IN (?, ?)", (now_iso(), rel["src"], rel["dst"]))
    return None
