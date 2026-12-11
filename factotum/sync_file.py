"""One recording in, one note page and its tasks out (SPEC.md §6 "Plaud", §8.1).

    build_prompt(cfg, conn, rec, subject, received, files, today) -> str
    apply_result(conn, cfg, rec, data, today, ...)              -> summary dict   (T4)
    run(conn, cfg, subject, received, ...)                      -> summary dict   (T6)

Claude reads the two files and returns JSON; Python writes. The prompt is `prompts/sync-file.md`
with the taxonomy from config, the open rows from the store and the recording's facts filled in.
The mail subject only locates the recording; the prompt carries the title the Plaud CLI returned.
"""
from __future__ import annotations

import html
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import batches, config as C, definitions, prompts as P, relations, suggestions
from .db import now_iso, rows

PROMPT = C.ROOT / "prompts" / "sync-file.md"
RUNS_DIR = C.ROOT / "data" / "runs"
SLICE_CAP = 150
RETRY_DELAY_S = 120
CLOSED_CAP = 25          # recently finished tasks listed for reference (a link's goal or twin only)
CLOSED_DAYS = 30
MAX_LINKS = 10           # link entries read from one recording's JSON


def taxonomy_text(cfg: dict) -> str:
    tx = C.get(cfg, "taxonomy", {}) or {}
    out = ["Areas: " + ", ".join(tx.get("areas") or []), "", "Projects (name — area — what belongs here):"]
    for p in tx.get("projects") or []:
        out.append(f"- {p.get('name')} — {p.get('area')} — {p.get('description') or ''}".rstrip(" —"))
    tb = (tx.get("tie_breakers") or "").strip()
    if tb:
        out += ["", "Tie-breakers:", tb]
    for key, title in (("note_types", "Type (one):"), ("note_tags", "Tags (any):")):
        items = tx.get(key) or []
        if items:
            out += ["", title] + [f"- {i.get('name')}: {i.get('description') or ''}".rstrip(": ") for i in items]
    return "\n".join(out)


def slice_rows(conn: sqlite3.Connection, cap: int = SLICE_CAP) -> list[dict]:
    """The rows a run may reference: every open task, then recently faded or lapsed ones (a new
    mention resurrects them, SPEC.md §5), capped."""
    return rows(conn, "SELECT id, name, project, due, hard, waiting_on, top_rank, status FROM tasks "
                      "WHERE status = 'open' OR (status IN ('faded', 'lapsed') AND completed_at >= date('now', '-60 days')) "
                      "ORDER BY status = 'open' DESC, top_rank IS NULL, top_rank, score DESC, id DESC LIMIT ?", (cap,))


def flat(v) -> str:
    """One line of a row list: every run of whitespace (a newline in a name included) becomes one
    space, so a name cannot start a record of its own. Names are written by many people."""
    return " ".join(str(v if v is not None else "").split())


def open_rows_text(conn: sqlite3.Connection, cap: int = SLICE_CAP, cfg: dict | None = None) -> str:
    lines = []
    for r in slice_rows(conn, cap):
        bits = [f"Task-{r['id']}", flat(r["project"]) or "—"]
        if r["status"] != "open":
            bits.append(flat(r["status"]))
        if r["due"]:
            bits.append(f"due {flat(str(definitions.due_local(r['due'], cfg)))[:16]}" + (" hard" if r["hard"] else ""))    # the owner's clock (S6)
        if r["waiting_on"]:
            bits.append(f"waiting on {flat(r['waiting_on'])}")
        if r["top_rank"]:
            bits.append(f"top {flat(r['top_rank'])}")
        bits.append(flat(r["name"])[:90])
        lines.append(" | ".join(bits))
    return "\n".join(lines) or "(no open tasks)"


def closed_rows(conn: sqlite3.Connection, today: date, cap: int = CLOSED_CAP) -> list[dict]:
    """Tasks done or dropped in the last CLOSED_DAYS, newest first, not merged away: a recording may
    name them as the goal or the twin of a link and nothing else (design §10.2)."""
    since = (today - timedelta(days=CLOSED_DAYS)).isoformat()
    return rows(conn, "SELECT id, name, project, status, completed_at FROM tasks "
                      "WHERE status IN ('done', 'dropped') AND COALESCE(closed_by, '') <> 'merge' AND completed_at >= ? "
                      "ORDER BY completed_at DESC, id DESC LIMIT ?", (since, cap))


def closed_rows_text(conn: sqlite3.Connection, today: date) -> str:
    lines = [f"Task-{r['id']} | {flat(r['project']) or '—'} | {flat(r['status'])} {flat(str(r['completed_at'])[:10])} | {flat(r['name'])[:90]}"
             for r in closed_rows(conn, today)]
    return "\n".join(lines) or "(nothing finished lately)"


def recording(cfg: dict, d: dict, fallback_name: str = "", fallback_date: str | None = None) -> dict:
    """The rec dict from `plaud file` details. Plaud reports start_at/created_at in UTC; the prompt,
    the note page and the task dates use the owner's wall time, created_at stays UTC."""
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(str(C.get(cfg, "owner.timezone", "UTC")))
    raw = d.get("start_at") or d.get("created_at") or ""
    from . import plaud
    rec = {"id": d["id"], "name": d.get("name") or fallback_name or d["id"], "start_at": None, "start_utc": None, "date": fallback_date,
           "duration_s": plaud.duration_seconds(d.get("duration"))}
    try:
        utc = datetime.fromisoformat(str(raw)[:19]).replace(tzinfo=timezone.utc)
        local = utc.astimezone(tz)
        rec.update(start_utc=utc.isoformat(), start_at=local.strftime("%Y-%m-%dT%H:%M"), date=local.strftime("%Y-%m-%d"))
    except ValueError:
        pass
    return rec


def keep_recording(conn: sqlite3.Connection, rec: dict) -> None:
    """A recording's start and length, kept for the statistics; a stored value is not lost to a missing one. No commit."""
    from .db import now_iso
    conn.execute("INSERT INTO recordings (ref, start_utc, duration_s, seen_at) VALUES (?,?,?,?) ON CONFLICT(ref) DO UPDATE SET "
                 "start_utc = COALESCE(excluded.start_utc, start_utc), duration_s = COALESCE(excluded.duration_s, duration_s), seen_at = excluded.seen_at",
                 (rec["id"], rec.get("start_utc"), rec.get("duration_s"), now_iso()))


SEEN_TITLES_CAP = 2000     # the newest trigger_seen subjects read by spoken_for


def spoken_for(conn: sqlite3.Connection, cfg: dict, subject: str):
    """For `plaud.locate(taken=)`: a callable that says whether a recording is already spoken for, so a keyword
    fallback hit may not take it (2026-12-10: three late mails resolved to recordings other mails named). Spoken
    for: Factotum holds it (its id is a `recordings.ref` or a `plaud_note` link's ref), or its name is exactly the
    title of another mail the trigger has seen (`trigger_seen.subject` stripped by `plaud.strip_subject`, case and
    runs of spaces ignored; the mail being located is left out). Reads only."""
    from . import plaud

    def norm(text) -> str:
        return " ".join(str(text or "").split()).lower()
    own = norm(plaud.strip_subject(cfg, subject or ""))
    titles = {norm(plaud.strip_subject(cfg, r[0])) for r in
              conn.execute("SELECT subject FROM trigger_seen WHERE subject IS NOT NULL ORDER BY at DESC LIMIT ?", (SEEN_TITLES_CAP,))}
    titles -= {own, ""}

    def taken(rec) -> bool:
        if norm(rec.name) in titles:
            return True
        return conn.execute("SELECT 1 FROM recordings WHERE ref = ? UNION ALL SELECT 1 FROM links WHERE kind = 'plaud_note' AND ref = ? LIMIT 1",
                            (rec.id, rec.id)).fetchone() is not None
    return taken


def _when(rec: dict) -> str:
    v = rec.get("start_at") or rec.get("date") or ""
    try:
        d = datetime.fromisoformat(str(v)[:16]) if "T" in str(v) else date.fromisoformat(str(v)[:10])
        return d.strftime("%A %Y-%m-%d %H:%M") if isinstance(d, datetime) else d.strftime("%A %Y-%m-%d")
    except ValueError:
        return str(v)


def build_prompt(cfg: dict, conn: sqlite3.Connection, rec: dict, received: str, files, today: date) -> str:
    """The mail subject never enters the prompt: it only located the recording. The title here is
    the one the Plaud CLI returned, escaped, and the template says it is data."""
    tpl = PROMPT.read_text(encoding="utf-8")
    cap = int(C.get(cfg, "sources.plaud.extraction.max_undated_per_recording", 3))
    fill = {
        "taxonomy": taxonomy_text(cfg),
        "open_tasks": open_rows_text(conn, cfg=cfg),
        "closed_tasks": closed_rows_text(conn, today),
        "max_undated": f"{cap} undated",
        "rec_id": rec["id"],
        "rec_name": html.escape(flat(rec.get("name")), quote=False),      # one line: a title cannot start a record
        "rec_when": flat(_when(rec)),
        "received": flat(received),
        "today": today.strftime("%A %Y-%m-%d"),
        "summary_path": str(Path(files.summary)),
        "transcript_path": str(Path(files.transcript)),
    }
    return P.fill(tpl, fill)      # one pass: a task name holding "{{closed_tasks}}" stays text


# --- applying what Claude returned (SPEC.md §8.1): Python writes --------------------------------

UPDATABLE = {"name", "project", "area", "due", "due_is_datetime", "hard", "effort", "context", "counterpart", "waiting_on"}
INSTRUCTION_OPS = {"done", "defer", "drop", "waiting", "priority", "start", "top", "longterm", "remind", "correct"}
PRIORITIES = {"P0", "P1", "P2", "P3"}


def _taxonomy(cfg: dict) -> dict[str, str]:
    """project name → area, from config."""
    return {p.get("name"): p.get("area") for p in (C.get(cfg, "taxonomy.projects", []) or []) if p.get("name")}


def _clean_task_fields(cfg: dict, t: dict) -> dict:
    tax = _taxonomy(cfg)
    f = {k: t.get(k) for k in UPDATABLE if k in t}
    if "project" in f:
        if f["project"] not in tax:
            f["project"] = "Unknown" if "Unknown" in tax else None
        f["area"] = tax.get(f["project"]) or f.get("area")
    if "hard" in f:
        f["hard"] = 1 if f["hard"] else 0
    if "due" in f and f["due"]:
        f["due"] = str(f["due"])[:16]
        f["due_is_datetime"] = 1 if "T" in f["due"] else 0
        try:
            datetime.fromisoformat(f["due"])
        except ValueError:
            f.pop("due"); f.pop("due_is_datetime", None)
    elif "due" in f:
        f["due"] = None                                      # null or "" both mean "no date"
    if "effort" in f and f["effort"] not in (C.get(cfg, "taxonomy.efforts", []) or ["XS", "S", "M", "L"]):
        f.pop("effort")
    for k in ("name", "context", "counterpart", "waiting_on"):
        if k in f and f[k] is not None:
            f[k] = str(f[k]).strip()[: 80 if k == "name" else 2000] or None
    return f


def _ref_index(ref) -> int | None:
    import re
    m = re.fullmatch(r"\s*tasks\[(\d+)\]\s*", str(ref or ""))
    return int(m.group(1)) if m else None


def apply_result(conn: sqlite3.Connection, cfg: dict, rec: dict, data: dict, today: date, *, calendar=None, source: str = "plaud",
                 allowed_ids: set[int] | None = None, closed_ids: set[int] | None = None) -> dict:
    """Write what the run decided: new rows (upsert by source_key), one batch for every change to
    an existing row (updates, voice instructions, reminders, calendar links, the links the owner
    said) so the Log tab's Undo reverts the recording in one tap, mentions and links on every row
    touched. `calendar` is a callable(event) -> {"id", "link"} or None when the calendar is off.
    `closed_ids` are the recently finished tasks the prompt listed: a link's `to` and nothing else.
    Returns a summary."""
    from .db import add_link, add_mention, get_task, upsert_task
    rec_id = rec["id"]
    # Synced before: a link it stated that the owner has since removed must not come back.
    resynced = conn.execute("SELECT 1 FROM links WHERE kind = 'plaud_note' AND ref = ? LIMIT 1", (rec_id,)).fetchone() is not None
    unresolved: list[str] = [str(u) for u in (data.get("unresolved") or []) if u]
    at = str(rec.get("start_utc") or rec.get("start_at") or rec.get("date") or now_iso())
    link = f"{C.get(cfg, 'sinks.notion_notes.source_link_prefix', 'https://web.plaud.ai/file/')}{rec_id}"
    cap = int(C.get(cfg, "sources.plaud.extraction.max_undated_per_recording", 3))
    created: list[int] = []
    updated: list[int] = []
    touched: list[int] = []
    by_index: dict[int, int | None] = {}
    merged_idx: set[int] = set()       # creates that resolved to a merge survivor: they lend it no field
    changes: list[dict] = []
    undated = 0
    n = 0

    def _target(tid):
        """The row an id names, or the survivor it was merged into (design §6): an instruction, an
        update, a reminder or an event naming a merged duplicate acts on the survivor."""
        if not (isinstance(tid, (int, float, str)) and str(tid).isdigit()):
            return None
        named = int(tid)
        s = relations.survivor(conn, named)
        if allowed_ids is not None and named not in allowed_ids and s not in allowed_ids:
            return None
        return get_task(conn, s)

    def _dest(tid) -> int | None:
        """The id a reminder or an event lands on: a row this run created, else `_target`'s."""
        if not tid:
            return None
        if tid in created:
            return int(tid)
        row = _target(tid)
        return row["id"] if row else None
    for i, t in enumerate(data.get("tasks") or []):
        if not isinstance(t, dict):
            continue
        op = t.get("op") or "create"
        f = _clean_task_fields(cfg, t)
        # An empty due on an existing row means "the recording did not say", never "remove the date"
        # (the prompt writes creates as `"due": "…" | null`, and a recording synced twice comes back
        # through here): the row keeps the date it has, and the hardness that goes with that date.
        # A new row is simply undated.
        # (An update that names no due at all is untouched: "make Task-10 a hard deadline" still works.)
        keep_date = lambda fields: {k: v for k, v in fields.items() if not ("due" in fields and not fields["due"] and k in ("due", "due_is_datetime", "hard"))}  # noqa: E731
        if op == "update":
            tid = t.get("id")
            row = _target(tid)
            if not row:
                unresolved.append(f"update of unknown Task-{tid}: {t.get('name') or ''}".strip())
                by_index[i] = None
                continue
            if row["status"] in ("faded", "lapsed"):
                changes.append({"task_id": row["id"], "op": "reopen", "fields": {}})
            if keep_date(f):
                changes.append({"task_id": row["id"], "op": "set", "fields": keep_date(f)})
            updated.append(row["id"]); touched.append(row["id"]); by_index[i] = row["id"]
            continue
        n += 1
        if not f.get("name"):
            unresolved.append(f"task #{n} skipped: no name")
            by_index[i] = None
            continue
        key = str(t.get("source_key") or "")
        if not key.startswith(f"plaud:{rec_id}:"):     # only this recording's keys; anything else is the model wandering
            key = f"plaud:{rec_id}:{n}"
        existing = conn.execute("SELECT id, status, closed_by FROM tasks WHERE source_key = ?", (key,)).fetchone()
        if existing and existing[1] == "dropped" and existing[2] == "merge":
            # Merged away since: the mention, the recording link and its reminders go to the survivor,
            # and nothing else does (the run's guesses never overwrite the survivor's name or date).
            tid = relations.survivor(conn, int(existing[0]))
            touched.append(tid); by_index[i] = tid; merged_idx.add(i)
            continue
        if existing:   # the same recording synced twice: update, never a twin
            tid = int(existing[0])
            if existing[1] in ("faded", "lapsed"):
                changes.append({"task_id": tid, "op": "reopen", "fields": {}})
            changes.append({"task_id": tid, "op": "set", "fields": keep_date(f)})
            updated.append(tid); touched.append(tid); by_index[i] = tid
            continue
        if not f.get("due"):
            undated += 1
            if undated > cap:
                unresolved.append(f"over the {cap}-undated cap, not created: {f['name']}")
                by_index[i] = None
                continue
        tid = upsert_task(conn, dict(f, status="open", source="Plaud", source_key=key, source_link=link, mentions=0,
                                     created_at=at, edited_at=now_iso()))
        add_mention(conn, tid, "plaud", rec_id, at)
        add_link(conn, tid, "plaud_note", rec_id, label=str(rec.get("name") or "")[:120])
        created.append(tid); by_index[i] = tid
    applied = 0
    for ins in data.get("instructions") or []:
        if not isinstance(ins, dict):
            continue
        op, tid, fields = ins.get("op"), ins.get("task_id"), dict(ins.get("fields") or {})
        ev = str(ins.get("evidence") or "")[:300]
        row = _target(tid)
        if op not in INSTRUCTION_OPS or not row:
            unresolved.append(f"{op or 'instruction'} on Task-{tid}: {'unknown task' if not row else 'unknown op'} ({ev})")
            continue
        if row["status"] in ("faded", "lapsed") and op not in ("done", "drop"):
            changes.append({"task_id": row["id"], "op": "reopen", "fields": {}})
        if op in ("done", "drop") and row["status"] != "open":
            unresolved.append(f"{op} on Task-{row['id']}: already {row['status']} ({ev})")
            continue
        if op == "done":
            changes.append({"task_id": row["id"], "op": "done", "fields": {}})
        elif op == "drop":
            changes.append({"task_id": row["id"], "op": "drop", "fields": {"context": ((row.get("context") or "") + f"\nDropped by voice {today.isoformat()}.").strip()}})
        elif op == "defer":
            f = _clean_task_fields(cfg, {"due": fields.get("due")}) if fields.get("due") else {}
            if f.get("due"):
                changes.append({"task_id": row["id"], "op": "set", "fields": dict(f, snoozed_until=None)})
            else:
                changes.append({"task_id": row["id"], "op": "set", "fields": {"snoozed_until": (today + timedelta(days=1)).isoformat()}})
        elif op == "waiting":
            changes.append({"task_id": row["id"], "op": "set", "fields": {"waiting_on": str(fields.get("waiting_on") or "someone")[:120]}})
        elif op == "priority":
            p = str(fields.get("manual_priority") or "").upper()
            if p not in PRIORITIES:
                unresolved.append(f"priority on Task-{row['id']}: {p!r} is not P0–P3 ({ev})")
                continue
            changes.append({"task_id": row["id"], "op": "set", "fields": {"manual_priority": p}})
        elif op == "start":
            changes.append({"task_id": row["id"], "op": "set", "fields": {"context": ((row.get("context") or "") + f"\nStarted by voice {today.isoformat()}.").strip()}})
        elif op == "top":
            changes.append({"task_id": row["id"], "op": "pin_top", "fields": {}})
        elif op == "longterm":
            changes.append({"task_id": row["id"], "op": "longterm", "fields": {}})
        elif op == "remind":
            changes.append({"task_id": row["id"], "op": "add_reminder", "fields": {"fire_at": fields.get("fire_at"), "label": fields.get("label"), "repeat": fields.get("repeat")}})
        elif op == "correct":
            f = _clean_task_fields(cfg, fields)
            if not f:
                unresolved.append(f"correct on Task-{row['id']}: nothing settable in {sorted(fields)} ({ev})")
                continue
            changes.append({"task_id": row["id"], "op": "set", "fields": f})
        applied += 1
        touched.append(row["id"])
    links, link_suggestions = _links(conn, data.get("links"), by_index, _target, closed_ids or set(), resynced, changes, unresolved)
    reminders = 0
    for r in data.get("reminders") or []:
        if not isinstance(r, dict):
            continue
        tid = by_index.get(_ref_index(r.get("task_ref"))) if r.get("task_ref") else r.get("task_id")
        dest = _dest(tid)
        if not dest:
            unresolved.append(f"reminder {r.get('label') or r.get('fire_at')}: no task to attach to" + (f" (Task-{tid} is not one this run may touch)" if tid else ""))
            continue
        changes.append({"task_id": dest, "op": "add_reminder", "fields": {"fire_at": r.get("fire_at"), "label": r.get("label"), "repeat": r.get("repeat")}})
        reminders += 1
    events = 0
    for ev in data.get("calendar") or []:
        if not isinstance(ev, dict) or not ev.get("title") or not ev.get("start"):
            continue
        if calendar is None:
            unresolved.append(f"calendar is off, not created: {ev['title']} {ev['start']}")
            continue
        try:
            made = calendar(ev)
        except Exception as e:   # the recording still syncs; the event is reported, not lost silently
            unresolved.append(f"calendar error for {ev['title']}: {type(e).__name__}: {e}"[:300])
            continue
        if not made:
            continue
        events += 1
        tid = by_index.get(_ref_index(ev.get("task_ref"))) if ev.get("task_ref") else ev.get("task_id")
        dest = _dest(tid)
        if dest:
            add_link(conn, dest, "calendar", str(made.get("id")), label=str(ev["title"])[:120])
            # The event of a re-synced create that was merged away is linked to the survivor, never
            # written into its fields (design §6: nothing is copied over).
            if made.get("link") and not (ev.get("task_ref") and _ref_index(ev.get("task_ref")) in merged_idx):
                changes.append({"task_id": dest, "op": "set", "fields": {"calendar_event": made["link"]}})
    res = batches.apply(conn, changes, source, today, closed_by="voice") if changes else {"batch_id": None, "applied": 0, "skipped": []}
    for s in res["skipped"]:
        unresolved.append(f"change on Task-{s.get('task_id')} skipped: {s.get('why')}")
    for tid in dict.fromkeys(touched):
        add_mention(conn, tid, "plaud", rec_id, at)
        add_link(conn, tid, "plaud_note", rec_id, label=str(rec.get("name") or "")[:120])
    if created:
        suggestions.at_create_guarded(conn, created)
    conn.commit()
    return {"created": created, "updated": list(dict.fromkeys(updated)), "applied": applied, "reminders": reminders, "events": events,
            "links": links, "link_suggestions": link_suggestions,
            "unresolved": unresolved, "batch_id": res["batch_id"], "task_ids": list(dict.fromkeys(created + touched))}


LINK_KINDS = ("part_of", "waits_on", "same_as")
QUIET_WHY_NOT = {"suggested before", "linked before", "already linked"}   # the owner has seen this pair: say nothing


def _links(conn: sqlite3.Connection, entries, by_index: dict, target, closed_ids: set[int], resynced: bool,
           changes: list, unresolved: list) -> tuple[int, int]:
    """The run's `links` (design §10.2). A `part_of` / `waits_on` the owner stated, with the spoken
    sentence, joins the recording's batch (`changes`); anything inferred, and any `same_as` (a merge
    drops a task), is a `link_suggestion` card. An end is a task this run created ("tasks[i]"), a row
    the prompt listed, or, for `to` only, a recently finished task. Returns (stated links put in the
    batch, suggestions written); every refusal is a line in `unresolved`."""
    if not isinstance(entries, list):
        return 0, 0
    if len(entries) > MAX_LINKS:
        unresolved.append(f"{len(entries) - MAX_LINKS} links over the {MAX_LINKS} cap, not read")
    stated_n = suggested_n = 0
    seen: set[tuple] = set()

    def end(v, may_be_closed: bool) -> tuple[int | None, str]:
        i = _ref_index(v) if isinstance(v, str) else None
        if i is not None:
            tid = by_index.get(i)
            return (tid, "") if tid else (None, f"tasks[{i}] was not created")
        row = target(v)
        if row:
            return row["id"], ""
        if may_be_closed and type(v) in (int, str) and str(v).isdigit() and int(v) in closed_ids:
            return int(v), ""
        return None, f"Task-{str(v)[:20]} is not a task this recording may name"

    for e in entries[:MAX_LINKS]:
        if not isinstance(e, dict):
            continue
        kind = e.get("kind")
        label = f"link {str(e.get('from'))[:20]} → {str(e.get('to'))[:20]}"
        if kind not in LINK_KINDS:
            unresolved.append(f"{label}: kind must be part_of, waits_on or same_as")
            continue
        a, why = end(e.get("from"), False)
        b, why_b = end(e.get("to"), True) if a else (None, "")
        if not a or not b:
            unresolved.append(f"{label}: {why or why_b}")
            continue
        status = {r[0]: r[1] for r in conn.execute("SELECT id, status FROM tasks WHERE id IN (?, ?)", (a, b)).fetchall()}
        if status.get(a) != "open":
            unresolved.append(f"{label}: Task-{a} is not open")
            continue
        if kind == "waits_on" and status.get(b) in ("done", "dropped"):
            unresolved.append(f"{label}: a finished task holds nothing up (Task-{b})")
            continue
        evidence = e.get("evidence")
        stated = e.get("stated") is True and isinstance(evidence, str) and bool(evidence.strip())
        if (a, b, kind) in seen:
            continue
        seen.add((a, b, kind))
        if stated and kind != "same_as":
            if relations.find(conn, a, b, kind):
                continue
            if resynced and conn.execute("SELECT 1 FROM relations WHERE (src = ? AND dst = ?) OR (src = ? AND dst = ?) LIMIT 1", (a, b, b, a)).fetchone():
                continue
            problem = relations.link_problem(conn, "link", a, kind, b)
            if problem:
                unresolved.append(f"{label}: {problem}")
                continue
            evidence = evidence.strip()
            changes.append({"op": "link", "task_id": a, "fields": {"kind": kind, "other": b, "why": evidence[:160]},
                            "note": f"Said in the recording: “{evidence[:260]}”"})
            stated_n += 1
            continue
        reason = str(e.get("why") or evidence or "").strip()[:160]
        problem = suggestions.why_not(conn, kind, a, b)
        if problem is None and suggestions.suggest_pair(conn, kind, a, b, reason, "recording"):
            suggested_n += 1
        elif problem and problem not in QUIET_WHY_NOT:
            unresolved.append(f"{label}: {problem}")
    return stated_n, suggested_n


# --- the whole run (SPEC.md §6 "Plaud"): fetch, ask, write, log, alert ---------------------------

def _calendar_writer(cfg: dict):
    """create_event bound to the stored token, deduplicated by title and day; None when the calendar is off."""
    if not C.get(cfg, "sources.calendar.enabled", False):
        return None
    from . import gcal

    def make(ev: dict):
        token = gcal.access_token(cfg)
        day = str(ev.get("start") or "")[:10]
        d0 = datetime.fromisoformat(day)
        for e in gcal.fetch_events(cfg, token, d0, d0 + timedelta(days=1)):
            if (e.get("summary") or "").strip().lower() == str(ev.get("title") or "").strip().lower():
                return {"id": e["id"], "link": e.get("link")}      # already there: link it, do not duplicate
        return gcal.create_event(cfg, token, ev)
    return make


def _alert(conn: sqlite3.Connection, cfg: dict, device_push=None):
    """Failure alert: the app's notification (opening the Log) when a device took it, else the brief's mailbox.
    A push that raised (no key file, every device refused) falls back to the mail too."""
    from . import app_push, brief
    device_push = device_push or app_push.send_all

    def send(title: str, body: str):
        if app_push.device_count(conn):
            try:
                res = device_push(conn, cfg, {"title": title, "body": body[:1500], "path": "/log", "tag": "sync",
                                              "actions": [], "urgency": "high", "ttl": 86400})
            except Exception:                    # noqa: BLE001: the alert must still reach him; the mail below is its way
                res = None
            if app_push.delivered(res):
                return
        if C.get(cfg, "notify.morning_brief.to"):
            brief.smtp_mailer(cfg, C.get(cfg, "notify.morning_brief.to"), title, body, f"<pre>{html.escape(body)}</pre>")
    return send


def run(conn: sqlite3.Connection, cfg: dict, *, subject: str | None, received: str | None, plaud_id: str | None = None, dry_run: bool = False,
        today: date | None = None, runner=None, plaud_run=None, notes=None, calendar="auto", alert=None, sleep=None, retry_delay_s: int | None = None,
        refuse_spoken_for: bool = False) -> dict:
    """Sync one recording. Locates it from the mail subject (or takes `plaud_id`), pulls the two
    files, runs Claude once (one retry on any failure), applies the JSON, writes the note page,
    logs the run. A failure alerts and writes nothing. Returns {"ok", "rec", "summary", …}.
    `refuse_spoken_for` (the trigger's path): the subject's keyword fallback may not take a recording
    `spoken_for` names; the hand-run `sync-file --subject` passes nothing and is as before."""
    import subprocess
    import time as _time
    from . import plaud
    from .claude import runner as _runner
    from .db import add_link, log_run
    today = today or date.today()
    runner = runner or _runner.run
    plaud_run = plaud_run or subprocess.run
    sleep = sleep or _time.sleep
    alert = alert or _alert(conn, cfg)
    delay = RETRY_DELAY_S if retry_delay_s is None else retry_delay_s
    started = _time.monotonic()
    label = subject or plaud_id or "?"

    def fail(why: str, cost: float = 0.0) -> dict:
        log_run(conn, "sync-file", int((_time.monotonic() - started) * 1000), ok=False, summary=label[:200], error=why[:1000], cost_usd=cost)
        conn.commit()
        alert(f"Plaud sync failed: {label[:80]}", f"{why}\n\nRe-run: python -m factotum sync-file {plaud_id or '<id>'}")
        return {"ok": False, "error": why, "rec": None}
    try:
        if plaud_id:
            rec = recording(cfg, plaud.details(cfg, plaud_id, run_=plaud_run))
        else:
            found = plaud.locate(cfg, subject or "", (received or today.isoformat())[:10], run_=plaud_run,
                                 taken=spoken_for(conn, cfg, subject or "") if refuse_spoken_for else None)
            if not found:
                return fail(f"no Plaud recording matches the subject within a day of the mail: {subject!r}")
            rec = recording(cfg, plaud.details(cfg, found.id, run_=plaud_run), found.name, found.date)
        if not dry_run:                             # kept as soon as the details are known, before the files are fetched
            try:
                keep_recording(conn, rec)
                conn.commit()
            except sqlite3.Error:
                conn.rollback()
        workdir = Path(RUNS_DIR) / rec["id"]
        files = plaud.fetch_files(cfg, rec["id"], workdir, run_=plaud_run)
    except plaud.PlaudError as e:
        return fail(f"plaud: {e}")
    allowed = {r["id"] for r in slice_rows(conn)}
    closed = {r["id"] for r in closed_rows(conn, today)}
    prompt = build_prompt(cfg, conn, rec, received or "", files, today)
    (workdir / "prompt.md").write_text(prompt, encoding="utf-8")
    cost = 0.0
    res = None
    for attempt in (1, 2):
        res = runner(cfg, "sync_file", prompt, allowed_tools=["Read"], workdir=workdir)
        cost += res.cost_usd
        (workdir / f"result-{attempt}.txt").write_text(res.result_text or "", encoding="utf-8")
        if res.ok and isinstance(res.data, dict) and isinstance(res.data.get("tasks", []), list):
            break
        why = res.error or "unexpected JSON shape"
        log_run(conn, "sync-file", res.duration_ms, ok=False, summary=f"attempt {attempt}: {label[:160]}", error=why[:1000], cost_usd=res.cost_usd, usage=res.usage)
        conn.commit()
        if attempt == 1 and not res.auth_failed:
            sleep(delay)
            continue
        return fail(("auth: " if res.auth_failed else "") + why, 0.0)
    data = res.data
    if dry_run:
        log_run(conn, "sync-file", res.duration_ms, ok=True, summary=f"dry run: {rec['name'][:120]} → {len(data.get('tasks') or [])} tasks, {len(data.get('instructions') or [])} instructions", cost_usd=res.cost_usd, usage=res.usage)
        conn.commit()
        return {"ok": True, "rec": rec, "data": data, "prompt": prompt, "cost_usd": cost}
    cal = _calendar_writer(cfg) if calendar == "auto" else calendar
    summary = apply_result(conn, cfg, rec, data, today, calendar=cal, allowed_ids=allowed, closed_ids=closed)
    note_url = None
    note_err = None
    if C.value(cfg, "sinks.notion_notes.enabled"):
        notes = notes or (lambda cfg, rec, note, transcript, **kw: __import__("factotum.notion_notes", fromlist=["upsert"]).upsert(cfg, rec, note, transcript, **kw))
        page_ids = [r["notion_page_id"] for r in rows(conn, f"SELECT notion_page_id FROM tasks WHERE id IN ({','.join('?' * len(summary['task_ids']))}) AND notion_page_id IS NOT NULL", tuple(summary["task_ids"]))] if summary["task_ids"] else []
        extra = []
        applied_lines = [f"{i.get('op')} Task-{i.get('task_id')}: {i.get('evidence') or ''}"[:200] for i in (data.get("instructions") or []) if isinstance(i, dict)]
        if applied_lines:
            extra.append(("Instructions applied", applied_lines))
        if summary["unresolved"]:
            extra.append(("Unresolved", summary["unresolved"]))
        try:
            note_url = notes(cfg, rec, data.get("note") or {}, files.transcript.read_text(encoding="utf-8", errors="replace"), task_page_ids=page_ids, extra_sections=extra)
            for tid in summary["task_ids"]:
                add_link(conn, tid, "note_page", note_url, label=str(rec.get("name") or "")[:120])
            conn.commit()
        except Exception as e:   # the tasks are in; the page can be re-synced
            note_err = f"note page: {type(e).__name__}: {e}"[:300]
            summary["unresolved"].append(note_err)
    line = (f"{rec['name'][:80]}: {len(summary['created'])} created, {len(summary['updated'])} updated, {summary['applied']} instructions, "
            f"{summary['reminders']} reminders, {summary['events']} events, {len(summary['unresolved'])} unresolved"
            + (f" · links: {summary['links']} said, {summary['link_suggestions']} suggested" if summary["links"] or summary["link_suggestions"] else "")
            + (f"; note: {note_url}" if note_url else "") + (f"; batch {summary['batch_id']}" if summary["batch_id"] else ""))
    # this attempt's cost and tokens only: a failed first attempt has its own row already, and the two
    # summed here were counted twice in every total (the returned cost_usd is still the whole recording's)
    log_run(conn, "sync-file", int((_time.monotonic() - started) * 1000), ok=True, summary=line[:1000], error=note_err, cost_usd=res.cost_usd, usage=res.usage)
    conn.commit()
    return {"ok": True, "rec": rec, "summary": summary, "note_url": note_url, "cost_usd": cost, "line": line}
