"""Canvas as a source (SPEC.md §6 "Canvas"): planner items with submission state become hard-deadline
tasks; a submitted, graded, excused or ticked-off item closes its task (closed_by `canvas`); a moved
due date moves the task; a row Canvas says is open is never reopened (the user may have finished it
another way). Announcements are kept for the planner's bundle, never turned into tasks here.

    fetch(cfg, token, today)        -> {"items": [raw], "announcements": [{when, project, title, text, url}]}
    normalize(cfg, raw_items)       -> [{key, type, name, title, project, area, context, due, effort, state, dismissed, url, points}]
    sweep(conn, cfg, items, today)  -> summary | None     (one automation batch, source `canvas`)
    sweep_job(conn, cfg, now)       -> what the scheduler calls every sources.canvas.sweep_minutes
"""
from __future__ import annotations

import fnmatch
import html as _html
import json
import os
import re
import sqlite3
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import httpx

from . import batches, config as C, relations, suggestions
from .db import add_mention, now_iso, set_setting, upsert_task

CLOSED_STATES = {"submitted", "graded", "excused", "marked_complete"}
VERBS = {"quiz": "Take", "discussion_topic": "Post in", "assignment": "Submit"}
EFFORT_TYPE = {"quiz": "Quiz", "discussion_topic": "Discussion", "assignment": "Assignment"}
ANNOUNCEMENTS_KEY = "state.canvas.announcements"
FLAGS = ("excused", "graded", "submitted", "marked_complete", "late", "missing")
STATE_NOTES = {"handed_in": "Canvas: handed in", "graded_only": "Canvas: graded, nothing handed in online",
               "zero": "Canvas: graded with no credit, nothing handed in", "excused": "Canvas: excused", "ticked": "Canvas: ticked off"}
ZERO_READS = 20                         # extra reads in one ordinary fetch
ZERO_READS_WIDE = 200                   # in the wider read


def flags_of(raw_item: dict) -> dict[str, int]:
    """The six flags as Canvas gave them on a planner item, 0 or 1."""
    sub = raw_item.get("submissions") if isinstance(raw_item.get("submissions"), dict) else {}
    over = raw_item.get("planner_override") if isinstance(raw_item.get("planner_override"), dict) else {}
    out = {f: 1 if sub.get(f) else 0 for f in FLAGS if f != "marked_complete"}
    out["marked_complete"] = 1 if over.get("marked_complete") else 0
    return {f: out[f] for f in FLAGS}


def assignment_ref(raw_item: dict) -> tuple[str, str] | None:
    """(course id, assignment id) to ask Canvas about, or None. A quiz's or a topic's own id is never the assignment's."""
    ptype, p = raw_item.get("plannable_type"), raw_item.get("plannable") or {}
    course = raw_item.get("course_id")
    aid = raw_item.get("plannable_id") if ptype == "assignment" else p.get("assignment_id") if ptype in ("quiz", "discussion_topic") else None
    ok = lambda v: isinstance(v, int) and not isinstance(v, bool)
    return (str(course), str(aid)) if ok(course) and ok(aid) else None


def _num(v) -> float | None:
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def zero_reading(sub: dict | None, points) -> dict:
    """What a submission record says, as three values; the score itself never leaves this function."""
    if not isinstance(sub, dict):
        return {"handed_in": False, "excused": False, "zero": None}
    handed = bool(sub.get("submitted_at")) or sub.get("workflow_state") in ("submitted", "pending_review")
    excused = bool(sub.get("excused"))
    score = _num(sub.get("score"))
    if score is None:
        score = _num(sub.get("entered_score"))
    if score is None:
        zero = None
    elif handed or excused or score > 0:
        zero = False
    else:
        zero = True if (_num(points) or 0) > 0 and score == 0 else False
    return {"handed_in": handed, "excused": excused, "zero": zero}


def close_note(item: dict) -> str:
    if item.get("state") == "excused" or (item.get("flags") or {}).get("excused"):
        return STATE_NOTES["excused"]
    f = item.get("flags") or {}
    if f.get("submitted") or item.get("handed_in"):
        return STATE_NOTES["handed_in"]
    if f.get("marked_complete"):
        return STATE_NOTES["ticked"]
    return STATE_NOTES["zero"] if f.get("graded") and item.get("zero") == 1 else STATE_NOTES["graded_only"]


def _tz(cfg: dict) -> ZoneInfo:
    return ZoneInfo(str(C.get(cfg, "owner.timezone", "UTC")))


def _local(cfg: dict, iso: str | None) -> str | None:
    if not iso:
        return None
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(_tz(cfg)).strftime("%Y-%m-%dT%H:%M")


def strip_html(text: str) -> str:
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text or "", flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>|</p>|</div>|</li>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", _html.unescape(text)).strip()


def project_for(cfg: dict, context_name: str | None) -> str | None:
    ctx = re.sub(r"[\s_]", "", (context_name or "")).upper()
    for key, proj in (C.get(cfg, "sources.canvas.course_map", {}) or {}).items():
        if ctx.startswith(re.sub(r"[\s_]", "", str(key)).upper()):
            return str(proj)
    return None


def _skip_context(cfg: dict, *names) -> bool:
    pats = C.get(cfg, "sources.canvas.skip_context_patterns", []) or []
    return any(fnmatch.fnmatch(n or "", p) for p in pats for n in names if n)


def _skipped(cfg: dict, it: dict) -> bool:
    """What `normalize` leaves out: no title, an announcement, a skipped title prefix or course."""
    p = it.get("plannable") or {}
    title = (p.get("title") or p.get("name") or "").strip()
    skip = tuple(C.get(cfg, "sources.canvas.skip_title_prefixes", []) or [])
    return not title or str(it.get("plannable_type") or "item") == "announcement" or bool(skip and title.startswith(skip)) or _skip_context(cfg, it.get("context_name"))


def _wants_read(cfg: dict, it: dict) -> bool:
    f, ref = flags_of(it), assignment_ref(it)
    return bool(f["graded"] and not f["submitted"] and not f["excused"] and ref and not _skipped(cfg, it))


def normalize(cfg: dict, raw_items: list[dict]) -> list[dict]:
    base = str(C.get(cfg, "sources.canvas.base_url", "")).rstrip("/")
    skip = tuple(C.get(cfg, "sources.canvas.skip_title_prefixes", []) or [])
    efforts = C.get(cfg, "sources.canvas.effort_by_type", {}) or {}
    tax = {p.get("name"): p.get("area") for p in (C.get(cfg, "taxonomy.projects", []) or [])}
    out = []
    for it in raw_items:
        ptype = str(it.get("plannable_type") or "item")
        p = it.get("plannable") or {}
        title = (p.get("title") or p.get("name") or "").strip()
        if not title or ptype == "announcement" or (skip and title.startswith(skip)) or _skip_context(cfg, it.get("context_name")):
            continue
        sub = it.get("submissions") if isinstance(it.get("submissions"), dict) else {}
        over = it.get("planner_override") or {}
        state = ("excused" if sub.get("excused") else "graded" if sub.get("graded") else "submitted" if sub.get("submitted")
                 else "marked_complete" if over.get("marked_complete") else "missing" if sub.get("missing") else "open")
        url = it.get("html_url") or ""
        if url.startswith("/"):
            url = base + url
        project = project_for(cfg, it.get("context_name"))
        kind = EFFORT_TYPE.get(ptype, "Assignment")
        if re.search(r"\b(project|term paper|proposal)\b", title, re.I):
            kind = "Project"
        verb = VERBS.get(ptype, "Do")
        name = f"{verb} {project} {title}" if project else f"{verb} {title}"
        pts = p.get("points_possible")
        z = it.get("_zero") if isinstance(it.get("_zero"), dict) else {}
        out.append({"key": f"canvas:{ptype}:{p.get('id')}", "type": ptype, "name": name[:80], "title": title, "project": project or "Unknown",
                    "area": tax.get(project) or "Academics", "context": it.get("context_name") or "", "due": _local(cfg, p.get("due_at") or p.get("todo_date") or it.get("plannable_date")),
                    "effort": str(efforts.get(kind) or "M"), "state": state, "dismissed": bool(over.get("dismissed")), "url": url,
                    "points": pts if isinstance(pts, (int, float)) else None,
                    "flags": flags_of(it), "zero": {True: 1, False: 0}.get(z.get("zero")), "handed_in": bool(z.get("handed_in"))})
    return out


def record_states(conn: sqlite3.Connection, cfg: dict, items: list[dict], today: date, *, wide: bool = False) -> int:
    """One `canvas_states` row for every item that is some task's Canvas item (open or closed, a merged duplicate too).
    Flags only; no commit. Returns how many rows were written."""
    n = 0
    for it in items:
        t = conn.execute("SELECT id, status FROM tasks WHERE source_key = ?", (it["key"],)).fetchone()
        if not t:
            continue
        tid, f = t[0], dict(it.get("flags") or flags_of({}))
        old = conn.execute("SELECT * FROM canvas_states WHERE task_id = ?", (tid,)).fetchone()
        sub_now = 1 if (f["submitted"] or it.get("handed_in")) else 0
        day = today.isoformat()
        if old:
            o = dict(zip([c[0] for c in conn.execute("SELECT * FROM canvas_states LIMIT 0").description], old))
            sub_seen = o["submitted_seen"] or (day if sub_now and not o["submitted"] and not wide else None)    # a wider read did not see the moment
            grad_seen = o["graded_seen"] or (day if f["graded"] and not o["graded"] and not wide else None)
            ever = bool(o["submitted"] or o["submitted_seen"] or sub_now)
            prior = o["zero_unsubmitted"]
        else:
            watched = not wide and t[1] == "open"    # a first-seen day only from a sweep that watched the change: its task is still open
            sub_seen = day if sub_now and watched else None
            grad_seen = day if f["graded"] and watched else None
            ever, prior = bool(sub_now), None
        z = it.get("zero")
        zero = (0 if ever else 1) if z == 1 else 0 if z == 0 else prior
        if ever and zero:
            zero = 0                                # a zero with a hand-in is not a zero with nothing handed in
        conn.execute("INSERT OR REPLACE INTO canvas_states (task_id, state, excused, graded, submitted, marked_complete, late, missing, submitted_seen, graded_seen, zero_unsubmitted, seen_at)"
                     " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                     (tid, it["state"], f["excused"], f["graded"], sub_now, f["marked_complete"], f["late"], f["missing"], sub_seen, grad_seen, zero, now_iso()))
        n += 1
    return n


def sweep(conn: sqlite3.Connection, cfg: dict, items: list[dict], today: date) -> str | None:
    conn.execute("SAVEPOINT canvas_states")
    try:
        record_states(conn, cfg, items, today)
        conn.execute("RELEASE canvas_states")
    except Exception as e:                          # the state-keeping never costs the sweep; the type only, never item data
        conn.execute("ROLLBACK TO canvas_states")
        conn.execute("RELEASE canvas_states")
        print(f"canvas: states not kept ({type(e).__name__})", file=__import__("sys").stderr)
    created, changes = [], []
    closed = moved = 0
    for it in items:
        row = conn.execute("SELECT id, status, due, closed_by FROM tasks WHERE source_key = ?", (it["key"],)).fetchone()
        if row:
            tid, status, due, closed_by = row
            if status == "dropped" and closed_by == "merge":   # merged away: the close or the moved date goes to the survivor (design §6)
                s = relations.survivor(conn, tid)
                srow = conn.execute("SELECT status, due FROM tasks WHERE id = ?", (s,)).fetchone() if s != tid else None
                if srow:
                    tid, (status, due) = s, srow
            if status != "open":
                continue
            if it["state"] in CLOSED_STATES:
                changes.append({"task_id": tid, "op": "done", "fields": {}, "note": close_note(it)}); closed += 1
            elif it["due"] and not it["dismissed"] and (due or "")[:16] != it["due"]:
                changes.append({"task_id": tid, "op": "set", "fields": {"due": it["due"], "due_is_datetime": 1}}); moved += 1
            continue
        if it["dismissed"] or it["state"] in CLOSED_STATES:
            continue
        ctx = it["context"] + (f" · {it['points']:g} pts" if it["points"] is not None else "")
        tid = upsert_task(conn, {"name": it["name"], "project": it["project"], "area": it["area"], "status": "open", "hard": 1, "effort": it["effort"],
                                 "due": it["due"], "due_is_datetime": 1 if it["due"] else 0, "source": "Canvas", "source_key": it["key"], "source_link": it["url"] or None,
                                 "context": ctx, "mentions": 0, "created_at": now_iso(), "edited_at": now_iso()})
        add_mention(conn, tid, "canvas", it["key"])
        created.append(tid)
    if changes:
        batches.apply(conn, changes, "canvas", today, closed_by="canvas")
    if created:
        suggestions.at_create_guarded(conn, created)
    conn.commit()
    if not (created or changes):
        return None
    return f"created {len(created)}, closed {closed}, moved {moved}" + (": " + " ".join(f"Task-{t}" for t in created) if created else "")


def _get(client: httpx.Client, base: str, token: str, path: str, params: dict) -> list:
    """GET with Canvas's Link-header pagination."""
    url, out = f"{base}/api/v1/{path}", []
    while url:
        r = client.get(url, headers={"Authorization": f"Bearer {token}"}, params=params)
        r.raise_for_status()
        out += r.json() if isinstance(r.json(), list) else []
        m = re.search(r'<([^>]+)>;\s*rel="next"', r.headers.get("Link", ""))
        url, params = (m.group(1), None) if m else (None, None)
    return out


ZERO_READ_TIMEOUT_S = 10


def _read_zeros(cfg: dict, client: httpx.Client, base: str, token: str, items: list[dict], limit: int) -> None:
    """For a graded item with nothing handed in, ask Canvas for the submission once and keep only `_zero` on the raw item.
    Any failure leaves it unread; nothing here raises."""
    left = limit
    for it in items:
        if left <= 0:
            break
        try:
            if not _wants_read(cfg, it):
                continue
            ref = assignment_ref(it)
            left -= 1
            r = client.get(f"{base}/api/v1/courses/{ref[0]}/assignments/{ref[1]}/submissions/self", headers={"Authorization": f"Bearer {token}"}, timeout=ZERO_READ_TIMEOUT_S)
            r.raise_for_status()
            it["_zero"] = zero_reading(r.json(), (it.get("plannable") or {}).get("points_possible"))
        except (httpx.HTTPError, ValueError, TypeError, AttributeError):
            continue


def fetch(cfg: dict, token: str, today: date, transport=None, *, days_back: int | None = None, zero_reads: int = ZERO_READS) -> dict:
    from datetime import timedelta
    base = str(C.get(cfg, "sources.canvas.base_url", "")).rstrip("/")
    start = today - timedelta(days=int(days_back if days_back is not None else C.get(cfg, "sources.canvas.days_back", 7)))
    end = today + timedelta(days=int(C.get(cfg, "sources.canvas.days_ahead", 90)))
    with httpx.Client(timeout=60, transport=transport) as client:
        items = _get(client, base, token, "planner/items", {"start_date": start.isoformat() + "T00:00:00Z", "end_date": end.isoformat() + "T23:59:59Z", "per_page": 100})
        _read_zeros(cfg, client, base, token, items, zero_reads)
        anns: list[dict] = []
        try:
            courses = [c for c in _get(client, base, token, "courses", {"enrollment_state": "active", "per_page": 50})
                       if c.get("id") and not _skip_context(cfg, c.get("name"), c.get("course_code"))]
            if courses:
                raw = _get(client, base, token, "announcements", {"context_codes[]": [f"course_{c['id']}" for c in courses], "start_date": start.isoformat(), "end_date": end.isoformat(), "per_page": 50})
                names = {f"course_{c['id']}": (c.get("name") or c.get("course_code")) for c in courses}
                for a in raw:
                    ctx = names.get(a.get("context_code"), a.get("context_code"))
                    anns.append({"when": _local(cfg, a.get("posted_at")), "project": project_for(cfg, ctx) or ctx, "title": a.get("title"),
                                 "text": strip_html(a.get("message") or "")[:400], "url": a.get("html_url")})
        except httpx.HTTPError as e:   # announcements are a nicety; the items are the job
            anns.append({"when": None, "project": None, "title": f"(announcements unavailable: {e})", "text": "", "url": None})
    return {"items": items, "announcements": anns}


def sweep_job(conn: sqlite3.Connection, cfg: dict, now: datetime) -> str | None:
    token = os.environ.get("CANVAS_TOKEN")
    if not token:
        raise RuntimeError("CANVAS_TOKEN is not set (.env); turn sources.canvas off in Settings or add the token")
    data = fetch(cfg, token, now.date())
    set_setting(conn, ANNOUNCEMENTS_KEY, data["announcements"][-20:])
    return sweep(conn, cfg, normalize(cfg, data["items"]), now.date())


def states_job(conn: sqlite3.Connection, cfg: dict, now: datetime, days_back: int) -> str:
    """The wider read: Canvas states for every item in the last `days_back` days; creates, closes and moves no task."""
    token = os.environ.get("CANVAS_TOKEN")
    if not token:
        raise RuntimeError("CANVAS_TOKEN is not set (.env)")
    data = fetch(cfg, token, now.date(), days_back=days_back, zero_reads=ZERO_READS_WIDE)
    items = normalize(cfg, data["items"])
    n = record_states(conn, cfg, items, now.date(), wide=True)
    conn.commit()
    read = sum(1 for i in data["items"] if "_zero" in i)
    left = sum(1 for i in data["items"] if "_zero" not in i and _wants_read(cfg, i))
    return f"Canvas states kept for {n} tasks; {read} read once more; {left} left for the next read"
