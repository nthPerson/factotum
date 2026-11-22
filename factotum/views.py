"""Views over the open tasks (stage 0 of the assistant): what the screen and the voice list, defined once in Python.

`overlay` and `as_applied` come first: the tray laid over the rows, the Python twin of the page's `view()` and
`overlayRel` (factotum/web/app.js at db5dfbc, frozen in tests/js/screen_db5dfbc.js and compared row for row by
tests/test_as_applied_parity.py). They read only: no write, no stamp, no commit, safe on a `query_only` connection.

`screen_lists` follows: Today's and Timeline's groups (definitions.GROUPS) over the rows as applied, the page's
`todayGroups`, `timelineGroups`, `arrangeToday` and `nestWaiting` in Python (compared by tests/test_screen_parity.py),
with S1 and S2 of the design the only differences. It reads only, too."""
from __future__ import annotations

import copy
import sqlite3
from datetime import date
from typing import Callable, Iterable

from . import tray
from .dates import parse_date

# --- the tray laid over (app.js view() and overlayRel, step for step) ------------------------------------------------

EDIT_FIELDS = ("name", "context", "why_now", "project", "effort", "hard", "who")      # app.js EDIT_FIELDS; "<id>:edit-<f>"
REL_OPS = ("link", "unlink", "merge")


def _is(a, b) -> bool:
    """JavaScript's `===` for the values a tray entry holds (True is not 1, 1.0 is 1)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    return type(a) is type(b) and a == b


def _fields(e) -> dict:
    f = e.get("fields") if isinstance(e, dict) else None
    return f if isinstance(f, dict) else {}


def _empty_rel() -> dict:
    """app.js emptyRel()."""
    return {"links": [], "waits_on_open": [], "frees_open": [], "goal_id": None, "steps_open": 0, "steps_total": 0,
            "needed_by": None, "needed_by_id": None, "needed_by_via": None, "changed": None, "suggestions": []}


def _fresh(t: dict) -> dict:
    """A new row dict whose lists and dicts (its `rel`, the links and suggestions in it, its reminders) are copies too:
    whatever a caller does to the answer leaves the row alone."""
    return {k: (copy.deepcopy(x) if isinstance(x, (list, dict)) else x) for k, x in t.items()}


def overlay(rows: list[dict], entries: Iterable, status_of: Callable[[int], str | None]) -> list[dict]:
    """Every row as it will be after Apply, in the same order, as new dicts (the rows are never changed): the page's
    `view()` and `overlayRel`, step for step. `entries` is the tray in its order, `[key, entry]` or `[key, entry, meta]`
    each (keys as the server keeps them: a task's bare id as digits). Fields come from `"<id>:due"`, then each
    `"<id>:edit-<f>"`, then `"<id>:top"` / `"<id>:lt"` when their op is `set`, then the decision `"<id>"`; a merge whose
    `task_id` is the row drops it; pin_top / unpin / longterm on `:top`, `:lt` or the decision; done and drop on the
    decision. The row's `rel` takes the staged `link` / `unlink` / `merge` entries and the suggestions judged in the tray
    (an `e:<eid>` key, or `ev` on any entry); a link whose `other` is a string (a staged create's ref) is left out, and
    `needed_by` goes when `frees_open` empties and it came from `frees` or `chain`. `status_of(id)` answers for a task
    outside `rows` (the page's `isOpenTask` reads its own list first, then `neighbours`). A staged create is in no row."""
    staged: dict[str, dict] = {}
    for item in entries:
        k, e = str(item[0]), item[1]
        staged[k] = e if isinstance(e, dict) else {}
    values = list(staged.values())
    by_id = {r["id"]: r for r in rows}

    def is_open_task(i) -> bool:
        r = by_id.get(i) if type(i) is int else None
        st = r.get("status") if r is not None else (status_of(i) if type(i) is int else None)
        return st == "open"

    def suggestion_staged(eid) -> bool:
        return f"e:{eid}" in staged or any(_is(s.get("ev"), eid) for s in values if "ev" in s)

    def overlay_rel(t: dict) -> dict | None:
        tid = t["id"]
        mine = [s for s in values if s.get("op") in REL_OPS and not isinstance(_fields(s).get("other"), str)
                and (_is(s.get("task_id"), tid) or _is(_fields(s).get("other"), tid) or _is(_fields(s).get("into"), tid))]
        base_rel = t.get("rel") if isinstance(t.get("rel"), dict) else None
        sugg = (base_rel or {}).get("suggestions") or []
        if not mine and not any(suggestion_staged(s.get("evidence_id")) for s in sugg):
            return None
        base = base_rel or _empty_rel()
        r = dict(base)
        r["links"] = list(base.get("links") or [])
        r["waits_on_open"] = list(base.get("waits_on_open") or [])
        r["frees_open"] = list(base.get("frees_open") or [])
        drop = lambda arr, x: [y for y in arr if not _is(y, x)]          # noqa: E731
        suggs = [s for s in sugg if not suggestion_staged(s.get("evidence_id"))]
        for s in mine:
            f = _fields(s)
            if s.get("op") == "merge":            # the pair's suggestions are settled by it; the duplicate's status is the row's
                other = f.get("into") if _is(s.get("task_id"), tid) else s.get("task_id")
                suggs = [x for x in suggs if not _is(x.get("other"), other)]
                continue
            out = _is(s.get("task_id"), tid)
            d = "out" if out else "in"
            other = f.get("other") if out else s.get("task_id")
            kind = f.get("kind")
            same = lambda l: _is(l.get("kind"), kind) and l.get("dir") == d and _is(l.get("other"), other)   # noqa: E731
            if s.get("op") == "link":
                if any(same(l) for l in r["links"]):
                    continue                          # already linked: Apply would skip it
                r["links"].append({"kind": kind, "dir": d, "other": other, "staged": True})
                if kind == "waits_on" and is_open_task(other):
                    if out:
                        r["waits_on_open"] = [other] + drop(r["waits_on_open"], other)
                    else:
                        r["frees_open"] = drop(r["frees_open"], other) + [other]
                if kind == "part_of":
                    if out:
                        r["goal_id"] = other
                    else:
                        r["steps_total"] = (r.get("steps_total") or 0) + 1
                        if is_open_task(other):
                            r["steps_open"] = (r.get("steps_open") or 0) + 1
            else:                                     # unlink
                if not any(same(l) for l in r["links"]):
                    continue
                r["links"] = [l for l in r["links"] if not same(l)]
                if kind == "waits_on":
                    if out:
                        r["waits_on_open"] = drop(r["waits_on_open"], other)
                    else:
                        r["frees_open"] = drop(r["frees_open"], other)
                if kind == "part_of":
                    if out and _is(r.get("goal_id"), other):
                        r["goal_id"] = next((l.get("other") for l in r["links"] if l.get("kind") == "part_of" and l.get("dir") == "out"), None) or None
                    if not out:
                        r["steps_total"] = max(0, (r.get("steps_total") or 0) - 1)
                        if is_open_task(other):
                            r["steps_open"] = max(0, (r.get("steps_open") or 0) - 1)
        if not r["frees_open"] and r.get("needed_by_via") in ("frees", "chain"):      # it frees nothing now
            r.update(needed_by=None, needed_by_id=None, needed_by_via=None)
        r["suggestions"] = suggs
        return r

    def set_of(e) -> dict:
        return _fields(e) if e is not None and e.get("op") == "set" else {}

    out_rows = []
    for t in rows:
        tid = t["id"]
        st, due = staged.get(str(tid)), staged.get(f"{tid}:due")
        top, lt = staged.get(f"{tid}:top"), staged.get(f"{tid}:lt")
        edits = [staged[f"{tid}:edit-{f}"] for f in EDIT_FIELDS if f"{tid}:edit-{f}" in staged]
        merged = any(s.get("op") == "merge" and _is(s.get("task_id"), tid) for s in values)
        v = _fresh(t)
        rel = overlay_rel(v)                         # read from the copy, so the answer's links and suggestions are its own
        if st is None and due is None and rel is None and not merged and not edits and top is None and lt is None:
            out_rows.append(v)
            continue
        if due is not None:
            v.update(_fields(due))
        for e in edits:
            v.update(_fields(e))
        v.update(set_of(top))
        v.update(set_of(lt))
        if st is not None:
            v.update(_fields(st))
        if rel is not None:
            v["rel"] = rel
        if merged:
            v["status"] = "dropped"                  # a staged merge: the duplicate leaves the lists
        if top is not None and top.get("op") == "pin_top":
            v["top_rank"] = v.get("top_rank") or 99
        if top is not None and top.get("op") == "unpin":
            v["top_rank"] = None
        if lt is not None and lt.get("op") == "longterm":
            v["longterm"] = 1
        if st is not None:
            op = st.get("op")
            if op == "done":
                v["status"] = "done"
            elif op == "drop":
                v["status"] = "dropped"
            elif op == "pin_top":
                v["top_rank"] = v.get("top_rank") or 99
            elif op == "unpin":
                v["top_rank"] = None
            elif op == "longterm":
                v["longterm"] = 1
        out_rows.append(v)
    return out_rows


def as_applied(conn: sqlite3.Connection, rows: list[dict], *, entries: Iterable | None = None) -> list[dict]:
    """`overlay` over the server's tray (`tray.read`), or over `entries` when given; a task outside `rows` is asked its
    `tasks.status`. Reads only."""
    if entries is None:
        entries = [(k, e) for k, e, _ in tray.read(conn)["entries"]]
    seen: dict[int, str | None] = {}

    def status_of(i: int) -> str | None:
        if i not in seen:
            r = conn.execute("SELECT status FROM tasks WHERE id = ?", (i,)).fetchone()
            seen[i] = r[0] if r else None
        return seen[i]
    return overlay(rows, entries, status_of)


# --- the screen's groups (Today's and Timeline's sections, definitions.GROUPS) ---------------------------------------

_REMINDERS_SQL = "SELECT task_id, id, fire_at, label, repeat, status FROM reminders WHERE status IN ('pending','snoozed')"


def _open_rows(conn: sqlite3.Connection) -> list[dict]:
    """Every open row once, in GET /api/tasks' order, with its pending and snoozed reminders (api.py list_tasks)."""
    out = [dict(r) for r in conn.execute("SELECT * FROM tasks WHERE status = 'open' ORDER BY COALESCE(due, '9999'), id")]
    by_r: dict[int, list] = {}
    for r in conn.execute(_REMINDERS_SQL):
        r = dict(r)
        by_r.setdefault(r["task_id"], []).append(r)
    for t in out:
        t["reminders"] = by_r.get(t["id"], [])
    return out


def _waiting(t: dict) -> bool:
    """app.js isWaiting: it waits on an open task."""
    return bool((t.get("rel") or {}).get("waits_on_open"))


def _reminded_soon(t: dict, today: date) -> bool:
    """A reminder whose day is at most one day after today, a past one included (app.js:2221)."""
    for r in t.get("reminders") or []:
        d = parse_date(str(r.get("fire_at") or "")[:10])
        if d is not None and (d - today).days <= 1:
            return True
    return False


def _member(rule: str, t: dict, dc: str, today: date) -> bool:
    if rule == "starting":
        return dc not in ("today", "tomorrow") and _reminded_soon(t, today)
    if rule == "days_1_7":
        return dc in ("tomorrow", "week")
    return dc == rule


def _nest(rows: list[dict]) -> list[tuple[dict, bool]]:
    """app.js nestWaiting: a row that waits on another row of the same group is drawn under it, (row, under) each; a
    row of a loop no root reaches is drawn where it stands, its own waiting rows under it."""
    ids = {x["id"] for x in rows}
    parent: dict[int, int] = {}
    kids: dict[int, list[dict]] = {}
    for w in rows:
        p = next((i for i in (w.get("rel") or {}).get("waits_on_open") or [] if i != w["id"] and i in ids), None)
        if p is None:
            continue
        parent[w["id"]] = p
        kids.setdefault(p, []).append(w)
    if not parent:
        return [(x, False) for x in rows]
    out: list[tuple[dict, bool]] = []
    seen: set[int] = set()

    def walk(root: dict) -> None:
        stack = [(root, False)]
        while stack:
            x, child = stack.pop()
            if x["id"] in seen:
                continue
            seen.add(x["id"])
            out.append((x, child))
            stack.extend((k, True) for k in reversed(kids.get(x["id"], [])))

    for x in rows:
        if x["id"] not in parent:
            walk(x)
    for x in rows:                                   # rows of a loop, which no root reaches
        walk(x)
    return out


def _arrange_today(groups: list[dict], rows: list[dict]) -> list[dict]:
    """app.js arrangeToday: a row that frees a firm-dated task (`needed_by` via frees or chain) is drawn just before that
    task, in its group, unless it is in that group or an earlier one already, or waits itself with a firm date of its own
    (each pull recorded in the group's `pulled`, the row's id → the task it frees); then each group is nested (`_nest`).
    `rows` are the groups' rows in `due` order; the groups' own lists are copied, never changed."""
    gs = [dict(g, rows=list(g["rows"]), pulled={}) for g in groups]
    holds = lambda g, i: any(y["id"] == i for y in g["rows"])          # noqa: E731
    for x in rows:
        r = x.get("rel") or {}
        if not r.get("needed_by") or r.get("needed_by_id") is None or r.get("needed_by_via") not in ("frees", "chain"):
            continue
        if _waiting(x) and x.get("hard") and x.get("due"):
            continue
        H = r["needed_by_id"]
        h = next((n for n, g in enumerate(gs) if holds(g, H)), -1)
        if h < 0 or any(holds(g, x["id"]) for g in gs[:h + 1]):
            continue
        for g in gs[h + 1:]:
            g["rows"] = [y for y in g["rows"] if y["id"] != x["id"]]
        at = next(n for n, y in enumerate(gs[h]["rows"]) if y["id"] == H)
        gs[h]["rows"].insert(at, x)
        gs[h]["pulled"][str(x["id"])] = H
    for g in gs:
        g["nested"] = _nest(g["rows"])
    return gs


def _out(g: dict, nested: list[tuple[dict, bool]] | None = None) -> dict:
    nested = nested if nested is not None else [(x, False) for x in g["rows"]]
    return {"key": g["key"], "title": g["title"], "cls": g["cls"], "ids": [x["id"] for x, _ in nested],
            "under": [x["id"] for x, u in nested if u], "pulled": dict(g.get("pulled") or {})}


def _grouped(rows: list[dict], tab: str, today: date, cfg: dict) -> list[dict]:
    """The tab's groups over `rows` (already filtered), each its members in its order, as {key, title, cls, rows}."""
    from . import definitions as Df
    classes = {t["id"]: Df.due_class(t, today, cfg) for t in rows}
    out = []
    for spec in Df.GROUPS:
        if spec["tab"] != tab:
            continue
        if spec["members"] == "recent":
            # newest first by created_at alone, a stable sort over the read order: rows made together (one recording's
            # tasks share a stamp) keep GET /api/tasks' order, due then id, as the page's own sort kept them
            members = sorted(rows, key=lambda t: Df.ORDERS["added"](t)[0])[:Df.RECENT_CAP]
        else:
            members = sorted((t for t in rows if _member(spec["members"], t, classes[t["id"]], today)), key=Df.group_order(spec["order"]))
        out.append({"key": spec["key"], "title": spec["title"], "cls": spec["cls"], "rows": members})
    return out


def _today_groups(rows: list[dict], today: date, cfg: dict) -> list[dict]:
    from . import definitions as Df
    arranged = _arrange_today(_grouped(rows, "today", today, cfg), sorted(rows, key=Df.ORDERS["due"]))
    return [_out(g, g["nested"]) for g in arranged]


def _ids_of(gs: list[dict]) -> set[int]:
    return {i for g in gs for i in g["ids"]}


def screen_lists(conn: sqlite3.Connection, cfg: dict, *, today: date | None = None, entries: Iterable | None = None,
                 keep_rows: bool = False) -> dict:
    """Today's and Timeline's groups (definitions.GROUPS) over the open rows with the tray laid over, for both link
    filters ("all", and "ready": only rows that are `ready_now`); every group always, empty or not.

    {"day": iso, "rev": the tray revision laid over (None when `entries` is given),
     "today": {"all": [G…5], "ready": [G…5], "later_only": {"all": [ids], "ready": [ids]}},
     "timeline": {"all": [G…9], "ready": [G…9]},
     "top": [ids by top_rank], "ready": [ids of open rows that are ready_now], "open": int,
     "rows": {id: row} only with `keep_rows`},
    G = {"key", "title", "cls", "ids": drawn order, "under": ids drawn under the row above, "pulled": {"<id>": the id
    of the firm-dated task it frees}}. Every open row is read once, annotated, laid over (`as_applied`), then scored
    and given its `longterm_effective` (both after the overlay, so a staged date, Long-term or link moves its row);
    rows the overlay closes leave. Today's groups leave out Later rows and are arranged (pulls, then nesting);
    `later_only` is what Today would hold with Later rows kept, sorted. Reads only."""
    from . import definitions as Df, lifecycle, relations
    if today is None:
        today = Df.today(cfg)
    if entries is None:
        tr = tray.read(conn)
        rev, entries = tr["rev"], [(k, e) for k, e, _ in tr["entries"]]
    else:
        rev = None
    rows = relations.annotate(conn, _open_rows(conn))
    rows = [t for t in as_applied(conn, rows, entries=entries) if t.get("status") == "open"]
    for t in rows:
        t["score"], t["priority"], t["score_reasons"] = relations.score_one(t, today, cfg)
        t["longterm_effective"] = lifecycle.is_long_term(t, cfg)
    ready = [t for t in rows if Df.ready_now(t)]
    out: dict = {"day": today.isoformat(), "rev": rev, "today": {"later_only": {}}, "timeline": {}}
    for lv, base in (("all", rows), ("ready", ready)):
        shown = _today_groups([t for t in base if not Df.is_later(t, today)], today, cfg)
        out["today"][lv] = shown
        out["today"]["later_only"][lv] = sorted(_ids_of(_today_groups(base, today, cfg)) - _ids_of(shown))
        out["timeline"][lv] = [_out(g) for g in _grouped(base, "timeline", today, cfg)]
    out["top"] = [t["id"] for t in sorted((t for t in rows if t.get("top_rank")), key=Df.ORDERS["top"])]
    out["ready"] = [t["id"] for t in ready]
    out["open"] = len(rows)
    if keep_rows:
        out["rows"] = {t["id"]: t for t in rows}
    return out
