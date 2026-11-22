"""Views over the open tasks (stage 0 of the assistant): what the screen and the voice list, defined once in Python.

`overlay` and `as_applied` come first: the tray laid over the rows, the Python twin of the page's `view()` and
`overlayRel` (factotum/web/app.js at db5dfbc, frozen in tests/js/screen_db5dfbc.js and compared row for row by
tests/test_as_applied_parity.py). They read only: no write, no stamp, no commit, safe on a `query_only` connection."""
from __future__ import annotations

import sqlite3
from typing import Callable, Iterable

from . import tray

# --- the tray laid over (app.js view() and overlayRel, step for step) ------------------------------------------------

EDIT_FIELDS = ("name", "context", "why_now", "project", "effort", "hard", "who")      # app.js EDIT_FIELDS; "<id>:edit-<f>"
REL_OPS = ("link", "unlink", "merge")
_REL_LISTS = ("links", "waits_on_open", "frees_open", "suggestions")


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
    """A new row dict with a new `rel` and new lists in it: whatever a caller does to the answer leaves the row alone."""
    v = dict(t)
    rel = t.get("rel")
    if isinstance(rel, dict):
        v["rel"] = {k: (list(x) if k in _REL_LISTS and isinstance(x, list) else x) for k, x in rel.items()}
    return v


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
        rel = overlay_rel(t)
        v = _fresh(t)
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
