"""The Calendar tab's layout (stage 2, design 2026-11-28 §6.2, §6.4, §6.6, §6.8): what sits on each day of a span, laid out
by the server as Today's and Timeline's lists are (`views.screen_lists` is the model), for GET /api/calendar.

Reads only, on the connection it is given (the route's `query_only` one); never calls Google (events come from the table
`gcal.store` keeps); imports no Review module. One answer is one read transaction (BEGIN ... rollback), so the tray's
revision and the rows are one snapshot.

Every day is the owner's day by the definitions' helpers: a due's day `definitions.due_day`, its wall clock
`definitions.due_at`; a created or closed day through Stats' facts (`definitions.owner_day`, `definitions.close_day`); a
reminder's wall clock `definitions.due_at`; an event's stored text is already the owner's wall clock and is parsed whole.

The kinds (C2, C3, C15, C16): Due for OPEN tasks only (as applied: a staged Done or Drop keeps its items, marked `gone`);
Planned for open tasks, a passed plan marked `earlier`; Created for every task whatever its state except a create taken back
by Undo; Finished as Stats counts it, on Stats' close day; an event the owner declined is never in the answer, and with
`sources.calendar.enabled` off there is no event at all. A task's name, a why-now, a link's name, a reminder's label and an
event's title are others' text: they ride only as data in fields, never inside a sentence of this module's (WORDS)."""
from __future__ import annotations

import json
import re
from datetime import date, datetime, time, timedelta

from . import config as C
from . import definitions, plans, relations, stats, tray, views
from .db import get_settings, rows
from .gcal import KEPT_KEY

MAX_DAYS = 400
DETAILS = ("days", "counts")
HEAD_CHARS = 280
WORDS = {"dates": "from and to are days written YYYY-MM-DD, from not after to.",
         "span": "A calendar read spans at most 400 days.", "detail": "detail is days or counts."}

KINDS = ("events", "due", "planned", "finished", "created", "reminders")          # a day's lists (detail=days)
COUNTS = ("due", "hard", "planned", "created", "finished", "events")              # a day's counts (detail=counts)
STAGED_FIELDS = ("name", "project", "effort", "due", "hard")   # what a chip or a day's place reads of a task (T's staged_fields)
LINK_ORDER = ("step_of", "steps", "waits_on", "frees", "merged_into", "merged_from")
_DAY_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def span(frm, to, detail) -> tuple[date, date, str] | str:
    """(from, to, detail) of a read, or the sentence that refuses it: each of `frm`, `to` a `YYYY-MM-DD` string that
    `date.fromisoformat` reads, `frm` not after `to` (WORDS["dates"]); at most MAX_DAYS days, both ends counted
    (WORDS["span"]); `detail` None is "days", else one of DETAILS (WORDS["detail"])."""
    got = []
    for v in (frm, to):
        if not isinstance(v, str) or len(v) != 10 or not _DAY_RE.fullmatch(v):
            return WORDS["dates"]
        try:
            got.append(date.fromisoformat(v))
        except ValueError:
            return WORDS["dates"]
    a, b = got
    if a > b or b >= date.max:
        return WORDS["dates"]
    if (b - a).days + 1 > MAX_DAYS:
        return WORDS["span"]
    if detail is None:
        detail = "days"
    if detail not in DETAILS:
        return WORDS["detail"]
    return a, b, detail


def _iso(d) -> str | None:
    return d.isoformat() if isinstance(d, date) else None


def _clock(due, cfg) -> str | None:
    """A due's wall clock "HH:MM" when it holds a time (more than a day's ten characters), else None."""
    if not isinstance(due, str) or len(due.strip()) <= 10:
        return None
    at = definitions.due_at(due, cfg)
    return at.strftime("%H:%M") if at else None


def _head(text) -> str:
    """The first HEAD_CHARS characters of where a task stands, cut at the last space and ended with "…" when longer."""
    s = text.strip() if isinstance(text, str) else ""
    if len(s) <= HEAD_CHARS:
        return s
    cut = s[:HEAD_CHARS]
    sp = cut.rfind(" ")
    if sp > 0:
        cut = cut[:sp]
    return cut.rstrip() + "…"


def _kept(v) -> dict | None:
    if isinstance(v, dict) and isinstance(v.get("from"), str) and isinstance(v.get("to"), str):
        return {"from": v["from"], "to": v["to"]}
    return None


# ---- events ----------------------------------------------------------------------------------------------------------------

def _times(row: dict) -> tuple[datetime, datetime]:
    """(start, end) of a timed row, each parsed whole from its stored wall clock; an end that does not parse, or is before
    the start, is the start."""
    s = datetime.fromisoformat(row["start_at"])
    try:
        e = datetime.fromisoformat(row["end_at"])
        if e < s:
            e = s
    except (TypeError, ValueError):
        e = s
    return s, e


def _last_day(s: datetime, e: datetime) -> date:
    """The last owner day a timed event covers: its end's day, but the day before when it ends exactly at 00:00 of a later
    day (10:00 to 24:00 is one day)."""
    last = e.date()
    if last > s.date() and e.time() == time(0):
        last -= timedelta(days=1)
    return last


def event_days(row: dict, frm: date, to: date) -> list[date]:
    """The days in [frm, to] an event sits on: an all-day row every day from its start_at to its end_at (the last day it
    covers); a timed row every day from its start's day to its last day (`_last_day`), both included. A row that does not
    parse sits nowhere."""
    try:
        if row["all_day"]:
            first, last = date.fromisoformat(row["start_at"]), date.fromisoformat(row["end_at"])
        else:
            s, e = _times(row)
            first, last = s.date(), _last_day(s, e)
    except (TypeError, ValueError, KeyError):
        return []
    out, d = [], max(first, frm)
    while d <= min(last, to):
        out.append(d)
        d += timedelta(days=1)
    return out


def _event(row: dict, d: date) -> dict:
    """An event as the answer carries it on day `d`. `start` and `end` are what the hour grid draws: the wall clocks of a
    timed one on its start day ("24:00" for an end on a later day), None on a later day and for an all-day one. `part` says
    which part of the event `d` is: "whole" (an all-day one, or a timed one on one day), "start" (it runs on past
    midnight), "middle" (a whole day inside it) or "end" (its last day); `from` and `to` are that day's own wall clocks
    (the start day from its start to "24:00", a middle day "00:00" to "24:00", the end day "00:00" to its end; None for an
    all-day one); `starts` and `ends` its true start and end, "YYYY-MM-DDTHH:MM" (None for an all-day one)."""
    item = {"id": str(row["id"]), "title": row["summary"], "all_day": bool(row["all_day"]), "start": None, "end": None,
            "link": row["link"], "part": "whole", "from": None, "to": None, "starts": None, "ends": None}
    if row["all_day"]:
        return item
    s, e = _times(row)
    first, last = s.date(), _last_day(s, e)
    hm = lambda v: v.strftime("%H:%M")          # noqa: E731
    stop = "24:00" if e.date() > last else hm(e)
    part = "whole" if first == last else "start" if d == first else "end" if d == last else "middle"
    if part in ("whole", "start"):
        item["start"], item["end"] = hm(s), ("24:00" if e.date() > s.date() else hm(e))
    item["part"] = part
    item["from"] = hm(s) if part in ("whole", "start") else "00:00"
    item["to"] = stop if part in ("whole", "end") else "24:00"
    item["starts"], item["ends"] = s.strftime("%Y-%m-%dT%H:%M"), e.strftime("%Y-%m-%dT%H:%M")
    return item


def events_in(conn, cfg, frm: date, to: date) -> dict[str, list[dict]]:
    """{iso day: [event, ...]} of the kept events in [frm, to]; {} when `sources.calendar.enabled` is off. An event the
    owner declined is left out (one with no answer of his is drawn). A timed event sits on every day it covers, one item a
    day (`_event`), so a count counts it once on each. Each day's items: all-day first, then by start (a later day's,
    which has none, first), then id. One SELECT."""
    if not C.value(cfg, "sources.calendar.enabled"):
        return {}
    out: dict[str, list[dict]] = {}
    for r in rows(conn, "SELECT id, summary, start_at, end_at, all_day, self_status, link FROM calendar_events "
                        "WHERE start_at < ? AND end_at >= ?", ((to + timedelta(days=1)).isoformat(), frm.isoformat())):
        if str(r["self_status"] or "").strip().lower() == "declined":
            continue
        days = event_days(r, frm, to)
        try:
            items = [(d, _event(r, d)) for d in days]
        except (TypeError, ValueError):
            continue
        for d, item in items:
            out.setdefault(d.isoformat(), []).append(item)
    for items in out.values():
        items.sort(key=lambda e: (0 if e["all_day"] else 1, e["start"] or "", e["id"]))
    return out


# ---- what the pop-up shows of a task ----------------------------------------------------------------------------------------

def links_of(conn, rows_: list[dict]) -> dict[int, list[dict]]:
    """{task id: [link, ...]} from each annotated (and laid over) row's `rel`, in LINK_ORDER's order of kinds and the
    relations' order within one: `part_of` out is `step_of` (its place `n` among the goal's active steps by relation id,
    as `mcp_server.goal_tree` orders them, and their count `of`), `part_of` in is one `steps` entry (open, total),
    `waits_on` out `waits_on` (whether the other is open), `waits_on` in `frees`, `same_as` out / in `merged_into` /
    `merged_from`. A link the tray stages carries `"staged": True` (a staged step has no place yet: `n` and `of` null). A
    link whose other is not a task id (a staged create's ref) is left out. Names and statuses from ONE `relations.briefs`;
    the places from ONE SELECT."""
    others: set[int] = set()
    goals: set[int] = set()
    for t in rows_:
        for l in (t.get("rel") or {}).get("links") or []:
            o = l.get("other")
            if type(o) is not int:
                continue
            others.add(o)
            if l.get("kind") == "part_of" and l.get("dir") == "out":
                goals.add(o)
    names = relations.briefs(conn, others)
    place: dict[int, tuple[int, int]] = {}
    if goals:
        by_goal: dict[int, list[int]] = {}
        for r in conn.execute("SELECT id, dst FROM relations WHERE kind = 'part_of' AND removed_at IS NULL "
                              "AND dst IN (SELECT value FROM json_each(?)) ORDER BY id", (json.dumps(sorted(goals)),)):
            by_goal.setdefault(r[1], []).append(r[0])
        for ids in by_goal.values():
            for i, rid in enumerate(ids, 1):
                place[rid] = (i, len(ids))
    out: dict[int, list[dict]] = {}
    for t in rows_:
        rel = t.get("rel") or {}
        got: dict[str, list[dict]] = {k: [] for k in LINK_ORDER}
        for l in rel.get("links") or []:
            o, kind, out_ = l.get("other"), l.get("kind"), l.get("dir") == "out"
            if type(o) is not int:
                continue
            b = names.get(o) or {}
            if kind == "part_of" and out_:
                n, of = place.get(l.get("id"), (None, None)) if not l.get("staged") else (None, None)
                item = {"kind": "step_of", "other": o, "name": b.get("name"), "n": n, "of": of}
            elif kind == "part_of":
                if got["steps"]:
                    continue
                item = {"kind": "steps", "open": int(rel.get("steps_open") or 0), "total": int(rel.get("steps_total") or 0)}
            elif kind == "waits_on" and out_:
                item = {"kind": "waits_on", "other": o, "name": b.get("name"), "open": b.get("status") == "open"}
            elif kind == "waits_on":
                item = {"kind": "frees", "other": o, "name": b.get("name")}
            elif kind == "same_as":
                item = {"kind": "merged_into" if out_ else "merged_from", "other": o, "name": b.get("name")}
            else:
                continue
            if l.get("staged"):
                item["staged"] = True
            got[item["kind"]].append(item)
        out[int(t["id"])] = [x for k in LINK_ORDER for x in got[k]]
    return out


def reminders_of(conn, cfg, ids) -> dict[int, list[dict]]:
    """{task id: [{"id", "at": "YYYY-MM-DDTHH:MM" (the owner's wall clock), "label"}, ...]} of the waiting reminders
    (pending, snoozed) of `ids`, soonest first. One SELECT."""
    want = sorted({int(i) for i in ids})
    out: dict[int, list[dict]] = {}
    if not want:
        return out
    for r in conn.execute("SELECT id, task_id, fire_at, label FROM reminders WHERE status IN ('pending','snoozed') "
                          "AND task_id IN (SELECT value FROM json_each(?))", (json.dumps(want),)):
        at = definitions.due_at(r[2], cfg)
        if at is None:
            continue
        out.setdefault(r[1], []).append({"id": r[0], "at": at.strftime("%Y-%m-%dT%H:%M"), "label": r[3]})
    for lst in out.values():
        lst.sort(key=lambda x: (x["at"], x["id"]))
    return out


# ---- the answer -------------------------------------------------------------------------------------------------------------

def read(conn, cfg, frm: date, to: date, detail: str, today: date) -> dict:
    """The answer of GET /api/calendar for [frm, to] (see the route's docstring and the stage's report for its shape). One
    read transaction on `conn` (BEGIN ... rollback, when the caller has none open). Writes nothing."""
    own = not conn.in_transaction
    if own:
        conn.execute("BEGIN")
    try:
        return _read(conn, cfg, frm, to, detail, today)
    finally:
        if own:
            conn.rollback()


def _read(conn, cfg, frm: date, to: date, detail: str, today: date) -> dict:
    full = detail == "days"
    inside = lambda d: d is not None and frm <= d <= to          # noqa: E731
    tr = tray.read(conn)
    entries = [(k, e) for k, e, _ in tr["entries"]]
    staged = {str(k): (e if isinstance(e, dict) else {}) for k, e in entries}
    events_on = bool(C.value(cfg, "sources.calendar.enabled"))
    head = {"from": frm.isoformat(), "to": to.isoformat(), "today": today.isoformat(), "detail": detail, "rev": tr["rev"],
            "week_start": definitions.week_start(cfg), "events_on": events_on, "kept": _kept(get_settings(conn).get(KEPT_KEY))}

    stored = plans.open_rows(conn, ordered=True)
    if full:
        stored = relations.scored(conn, stored, today, cfg)             # annotated and scored AS STORED (Ruling 16)
    applied = views.as_applied(conn, stored, entries=entries)
    facts = stats.facts(stats.read(conn, cfg), cfg, today)
    evs = events_in(conn, cfg, frm, to) if events_on else {}
    open_now = {t["id"] for t in applied if t.get("status") == "open"}

    sf = {t["id"]: staged_fields(staged, t["id"]) for t in applied}

    def due_staged(tid: int) -> bool:
        """The due item's date or flag is the tray's: its `<id>:due` row, or any row `views.overlay` lays `due` or `hard`
        from (`<id>:edit-hard`, the decision `<id>`, a `set` under `<id>:top` / `<id>:lt`)."""
        return f"{tid}:due" in staged or "due" in sf[tid] or "hard" in sf[tid]

    due: dict[str, list[dict]] = {}
    planned: dict[str, list[tuple[dict, dict]]] = {}
    for t in applied:
        tid, gone = t["id"], t.get("status") != "open"
        dd = definitions.due_day(t.get("due"), cfg)
        if inside(dd):
            due.setdefault(dd.isoformat(), []).append({"id": tid, "time": _clock(t.get("due"), cfg), "hard": bool(t.get("hard")),
                                                       "staged": due_staged(tid), "gone": gone})
        pd = _plan_day(t.get(plans.FIELD))
        if inside(pd):
            planned.setdefault(pd.isoformat(), []).append((t, {"id": tid, "earlier": pd < today,
                                                              "staged": f"{tid}{plans.SUFFIX}" in staged, "gone": gone}))
    created: dict[str, list[int]] = {}
    finished: dict[str, list[int]] = {}
    for tid, f in facts.items():
        if f.get("closed_by") != "undo" and inside(f.get("created_day")):
            created.setdefault(f["created_day"].isoformat(), []).append(tid)
        if f.get("finished") and inside(f.get("close_day")):
            finished.setdefault(f["close_day"].isoformat(), []).append(tid)

    if not full:
        counts: dict[str, dict] = {}

        def add(d: str, k: str, n: int) -> None:
            if n:
                counts.setdefault(d, dict.fromkeys(COUNTS, 0))[k] += n
        for d, items in due.items():
            add(d, "due", len(items))
            add(d, "hard", sum(1 for i in items if i["hard"]))
        for d, items in planned.items():
            add(d, "planned", len(items))
        for d, ids in created.items():
            add(d, "created", len(ids))
        for d, ids in finished.items():
            add(d, "finished", len(ids))
        for d, items in evs.items():
            add(d, "events", len(items))
        return {**head, "counts": {d: counts[d] for d in sorted(counts)}}

    urgent = sorted(applied, key=definitions.group_order("urgent", cfg))
    rank = {t["id"]: i for i, t in enumerate(urgent)}
    links = links_of(conn, applied)
    rems = reminders_of(conn, cfg, [t["id"] for t in applied])
    day_rems: dict[str, list[dict]] = {}
    for tid, lst in rems.items():
        for r in lst:
            d = datetime.fromisoformat(r["at"])
            if inside(d.date()):
                day_rems.setdefault(d.date().isoformat(), []).append({"id": r["id"], "task": tid, "time": d.strftime("%H:%M")})

    days: dict[str, dict] = {}
    names = sorted(set(due) | set(planned) | set(created) | set(finished) | set(evs) | set(day_rems))
    for d in names:
        days[d] = {
            "events": evs.get(d, []),
            "due": sorted(due.get(d, []), key=lambda i: (not i["hard"], i["time"] is not None, i["time"] or "", i["id"])),
            "planned": [i for _, i in sorted(planned.get(d, []), key=lambda p: rank.get(p[0]["id"], len(rank)))],
            "finished": sorted(finished.get(d, [])),
            "created": sorted(created.get(d, []), key=lambda tid: (tid not in open_now, tid)),
            "reminders": sorted(day_rems.get(d, []), key=lambda r: (r["time"], r["id"])),
        }

    one_day = frm == to
    tasks: dict[str, dict] = {}
    for t in applied:
        tid = t["id"]
        f = facts.get(tid) or {}
        dd = definitions.due_day(t.get("due"), cfg)
        T = {"id": tid, "name": t.get("name"), "status": "open", "project": t.get("project"), "effort": t.get("effort"),
             "due_day": _iso(dd), "due_time": _clock(t.get("due"), cfg), "hard": bool(t.get("hard")),
             "created_day": _iso(f.get("created_day")), "origin": definitions.source_group(t.get("source")),
             "why_now": t.get("why_now") or None, "planned": t.get(plans.FIELD), "plan_staged": f"{tid}{plans.SUFFIX}" in staged,
             "staged_fields": sf[tid], "gone": t.get("status") != "open", "finished_day": None, "took": _took(f), "links": links.get(tid, []),
             "reminders": rems.get(tid, [])}
        if one_day:
            T["head"] = _head(t.get("context"))
        tasks[str(tid)] = T
    drawn = {tid for v in days.values() for k in ("finished", "created") for tid in v[k]}
    closed = sorted(tid for tid in drawn if str(tid) not in tasks)
    context: dict[int, str | None] = {}
    if one_day and closed:
        context = {r[0]: r[1] for r in conn.execute("SELECT id, context FROM tasks WHERE id IN (SELECT value FROM json_each(?))",
                                                    (json.dumps(closed),))}
    for tid in closed:
        f = facts[tid]
        T = {"id": tid, "name": f.get("name"), "status": f.get("status"), "project": f.get("project"), "effort": f.get("effort"),
             "due_day": None, "due_time": None, "hard": False, "created_day": _iso(f.get("created_day")), "origin": f.get("group"),
             "why_now": None, "planned": None, "plan_staged": False, "staged_fields": [], "gone": False,
             "finished_day": _iso(f.get("close_day")) if f.get("finished") else None, "took": _took(f), "links": [],
             "reminders": []}
        if one_day:
            T["head"] = _head(context.get(tid))
        tasks[str(tid)] = T

    unplanned = [t["id"] for t in urgent if plans.not_on_a_day(t, today)]
    return {**head, "days": days, "tasks": tasks, "unplanned": {"ids": unplanned, "n": len(unplanned)}}


def _plan_day(v) -> date | None:
    if not isinstance(v, str) or not _DAY_RE.fullmatch(v):
        return None
    try:
        return date.fromisoformat(v)
    except ValueError:
        return None


def _fields_of(e) -> dict:
    f = e.get("fields") if isinstance(e, dict) else None
    return f if isinstance(f, dict) else {}


def staged_fields(staged: dict, tid: int) -> list[str]:
    """Which of STAGED_FIELDS the tray lays over task `tid`, read from the same rows `views.overlay` lays fields from: the
    `<id>:due` row, each `<id>:edit-<f>` row (views.EDIT_FIELDS), a `set` under `<id>:top` or `<id>:lt`, and the decision
    `<id>` (whatever its op); in STAGED_FIELDS' order. `staged` is {key: entry} of the tray."""
    got: set = set()
    for k in (f"{tid}:due", *(f"{tid}:edit-{f}" for f in views.EDIT_FIELDS), str(tid)):
        if k in staged:
            got.update(_fields_of(staged[k]))
    for k in (f"{tid}:top", f"{tid}:lt"):
        e = staged.get(k)
        if isinstance(e, dict) and e.get("op") == "set":
            got.update(_fields_of(e))
    return [f for f in STAGED_FIELDS if f in got]


def _took(f: dict) -> str | None:
    a = f.get("answer")
    if isinstance(a, dict) and a.get("bucket") in definitions.TIME_BUCKETS:
        return definitions.TIME_LABELS[a["bucket"]]
    return None
