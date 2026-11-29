"""Views over the open tasks (stage 0 of the assistant): what the screen and the voice list, defined once in Python.

`overlay` and `as_applied` come first: the tray laid over the rows, the Python twin of the page's `view()` and
`overlayRel` (factotum/web/app.js at db5dfbc, frozen in tests/js/screen_db5dfbc.js and compared row for row by
tests/test_as_applied_parity.py). They read only: no write, no stamp, no commit, safe on a `query_only` connection.

`screen_lists` follows: Today's and Timeline's groups (definitions.GROUPS) over the rows as applied, the page's
`todayGroups`, `timelineGroups`, `arrangeToday` and `nestWaiting` in Python (compared by tests/test_screen_parity.py),
with S1 and S2 of the design the only differences, and PD1 of the planned day (design 2026-11-28 §5.4: Today's "Planned
today" and "Planned earlier", empty with no plans). It reads only, too."""
from __future__ import annotations

import copy
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Iterable, NamedTuple

from . import plans, tray
from .batches import NOT_CHANGES, SETTABLE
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


# What `overlay` lays over a row: the fields a batch may set (batches.SETTABLE; the cleaner refuses the rest at Apply), so a
# tray row naming `mentions`, `id` or `rel` cannot change what the lists and the scores read (Ruling 18). A `top_rank` is laid
# over only as an int (not a bool) or null: the orders compare it as a number.
LAID_OVER = frozenset(SETTABLE)
_PLAN_DAY = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)        # a staged plan's day as the page's view() reads it (JS `\d`)


def _laid(e) -> dict:
    """The fields of a tray entry `overlay` lays over a row (LAID_OVER, a `top_rank` only as an int or null)."""
    return {k: v for k, v in _fields(e).items()
            if k in LAID_OVER and (k != "top_rank" or v is None or type(v) is int)}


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
    `"<id>:edit-<f>"`, then `"<id>:top"` / `"<id>:lt"` when their op is `set`, then the plan `"<id>:plan"` (op `plan`
    only: a `day` of null takes the row's `planned` off, a `YYYY-MM-DD` string sets it, anything else leaves it; the
    planned day, stage 1, declared as P1 in tests/test_as_applied_parity.py), then the decision `"<id>"`; a merge whose
    `task_id` is the row drops it; pin_top / unpin / longterm on `:top`, `:lt` or the decision; done and drop on the
    decision. The row's `rel` takes the staged `link` / `unlink` / `merge` entries and the suggestions judged in the tray
    (an `e:<eid>` key, or `ev` on any entry); a link whose `other` is a string (a staged create's ref) is left out, and
    `needed_by` goes when `frees_open` empties and it came from `frees` or `chain`. `status_of(id)` answers for a task
    outside `rows` (the page's `isOpenTask` reads its own list first, then `neighbours`). A staged create is in no row.
    Unlike the page, only LAID_OVER fields are copied (`_laid`: what a batch may set, a `top_rank` only as an int or
    null), so no tray row can change a row's id, its mentions or its links (Ruling 18)."""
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
        return _laid(e) if e is not None and e.get("op") == "set" else {}

    out_rows = []
    for t in rows:
        tid = t["id"]
        st, due = staged.get(str(tid)), staged.get(f"{tid}:due")
        top, lt = staged.get(f"{tid}:top"), staged.get(f"{tid}:lt")
        plan = staged.get(f"{tid}{plans.SUFFIX}")
        edits = [staged[f"{tid}:edit-{f}"] for f in EDIT_FIELDS if f"{tid}:edit-{f}" in staged]
        merged = any(s.get("op") == "merge" and _is(s.get("task_id"), tid) for s in values)
        v = _fresh(t)
        rel = overlay_rel(v)                         # read from the copy, so the answer's links and suggestions are its own
        if st is None and due is None and rel is None and not merged and not edits and top is None and lt is None \
                and plan is None:
            out_rows.append(v)
            continue
        if due is not None:
            v.update(_laid(due))
        for e in edits:
            v.update(_laid(e))
        v.update(set_of(top))
        v.update(set_of(lt))
        if plan is not None and plan.get("op") == "plan":
            day = _fields(plan).get("day")
            if day is None:
                v.pop(plans.FIELD, None)
            elif isinstance(day, str) and _PLAN_DAY.fullmatch(day):
                v[plans.FIELD] = day
        if st is not None:
            v.update(_laid(st))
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


# Ruling 27 (widened, the whole-stage fix pass of the assistant's stage 2A): what the VOICE says of a task is laid over only
# by the owner's own hand. For speech (`as_applied(..., speech=True)`), the free-text fields a voice reader says as a task's
# name or a person (SPEECH_TEXT) are taken from a tray row only when its origin is the owner's hand (SPEECH_ORIGINS: a tap on
# the page, the page's carried tray, his own word matched in Python); a row of any other origin (`assistant`, the model's
# focus_edit; a connector's or a skill's; one with no origin known) keeps the stored value of those fields until Apply. The
# set named is the ALLOWED one, so a new origin is closed by default.
SPEECH_ORIGINS = ("page", "carry", "said")
SPEECH_TEXT = ("name", "waiting_on", "counterpart")


def _for_speech(item) -> tuple:
    """One tray entry, `(key, entry)` or `(key, entry, meta)`, as the voice may lay it over: unchanged when its meta's origin
    is the owner's hand, else a copy whose fields lack SPEECH_TEXT (an entry with no meta has no known origin: the same). The
    tray's own entry is never changed."""
    k, e = item[0], item[1]
    m = item[2] if len(item) > 2 else None
    origin = m.get("origin") if isinstance(m, dict) else None
    f = _fields(e)
    if origin in SPEECH_ORIGINS or not any(x in f for x in SPEECH_TEXT):
        return tuple(item)
    e = dict(e, fields={x: v for x, v in f.items() if x not in SPEECH_TEXT})
    return (k, e) + tuple(item[2:])


def as_applied(conn: sqlite3.Connection, rows: list[dict], *, entries: Iterable | None = None, speech: bool = False) -> list[dict]:
    """`overlay` over the server's tray (`tray.read`), or over `entries` when given; a task outside `rows` is asked its
    `tasks.status`. Reads only.

    `speech` (Ruling 27): the reading every VOICE reader asks for (`say_task`, `_rows_now` and so `say_page`, `run`,
    `_people`): a tray row's `name`, `waiting_on` and `counterpart` (SPEECH_TEXT) are laid over only when the row's origin is
    the owner's hand (SPEECH_ORIGINS: page, carry, said); from any other origin those three keep the stored value until
    Apply, so the model's own words are never said as a task's name or a person, nor taken by `resolve` as a person the
    tasks know. Everything else is laid over whoever staged it: a close, a merge, Pin and Long-term, a link, a due date,
    firm or soft, a Later day, a project (a configured name), an effort (a configured size) are each said only through
    `spoken`'s own words, never as the staged text. A row's `context` and `why_now` are laid over too, but no voice reader
    says them (a focus's "more" reads the stored text, `assist._ref`); a note and a reminder are not laid over at all. A
    view's membership follows the same reading (a task the model staged as waiting on someone is not in the voice's
    "waiting" view until Apply). `entries` given without meta (pairs) are of no known origin, so for speech they lose the
    three fields too. False (the default) is today's reading, every row laid over: the screen (`screen_lists`, the routes'
    lists), `still` and `changed_since` keep it."""
    if entries is None:
        entries = tray.read(conn)["entries"] if speech else [(k, e) for k, e, _ in tray.read(conn)["entries"]]
    if speech:
        entries = [_for_speech(item) for item in entries]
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
    """Every open row once, in GET /api/tasks' order, with its pending and snoozed reminders (api.py list_tasks) and its
    live plan as `planned` when it has one (`plans.open_rows`: a row without one gains no key)."""
    out = plans.open_rows(conn, ordered=True)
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
    if rule in ("planned_today", "planned_earlier"):
        return plans.group_of(t, dc, today) == rule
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


def _as_stored(key: Callable[[dict], tuple], stored: dict[int, tuple]) -> Callable[[dict], tuple]:
    """`key` read with each row's score and Top rank as STORED (before the tray was laid over), every other field as
    applied (Ruling 16): on the screen a staged effort, person, project or Pin never slides a row inside a group ordered by
    score or by Top then score, so the next tap lands where the eye is; a staged date still moves it by group and is
    placed by its new date. The named views (`run`) re-score as applied and order by that: do not make the two agree."""
    def k(t: dict) -> tuple:
        s = stored.get(t["id"])
        return key(t if s is None else dict(t, score=s[0], top_rank=s[1]))
    return k


def _grouped(rows: list[dict], tab: str, today: date, cfg: dict, stored: dict[int, tuple]) -> list[dict]:
    """The tab's groups over `rows` (already filtered), each its members in its order, as {key, title, cls, rows}.
    Membership reads the rows as applied; the order reads `stored` scores and Top ranks (`_as_stored`)."""
    from . import definitions as Df
    classes = {t["id"]: Df.due_class(t, today, cfg) for t in rows}
    out = []
    for spec in Df.GROUPS:
        if spec["tab"] != tab:
            continue
        if spec["members"] == "recent":
            members = sorted(rows, key=_as_stored(Df.orders(cfg)["added"], stored))[:Df.RECENT_CAP]      # rows made together: due, then id
        else:
            members = sorted((t for t in rows if _member(spec["members"], t, classes[t["id"]], today)),
                             key=_as_stored(Df.group_order(spec["order"], cfg), stored))
        out.append({"key": spec["key"], "title": spec["title"], "cls": spec["cls"], "rows": members})
    return out


def _today_groups(rows: list[dict], today: date, cfg: dict, stored: dict[int, tuple]) -> list[dict]:
    from . import definitions as Df
    arranged = _arrange_today(_grouped(rows, "today", today, cfg, stored), sorted(rows, key=Df.orders(cfg)["due"]))
    return [_out(g, g["nested"]) for g in arranged]


def _ids_of(gs: list[dict]) -> set[int]:
    return {i for g in gs for i in g["ids"]}


def screen_lists(conn: sqlite3.Connection, cfg: dict, *, today: date | None = None, entries: Iterable | None = None,
                 keep_rows: bool = False) -> dict:
    """Today's and Timeline's groups (definitions.GROUPS) over the open rows with the tray laid over, for both link
    filters ("all", and "ready": only rows that are `ready_now`); every group always, empty or not.

    {"day": iso, "rev": the tray revision laid over (None when `entries` is given),
     "today": {"all": [G…7], "ready": [G…7], "later_only": {"all": [ids], "ready": [ids]}},
     "timeline": {"all": [G…9], "ready": [G…9]},
     "top": [ids by top_rank], "ready": [ids of open rows that are ready_now], "open": int,
     "rows": {id: row} only with `keep_rows`},
    G = {"key", "title", "cls", "ids": drawn order, "under": ids drawn under the row above, "pulled": {"<id>": the id
    of the firm-dated task it frees}}. Every open row is read once, annotated, scored as stored, laid over (`as_applied`),
    then scored again and given its `longterm_effective` (both after the overlay, so a staged date, Long-term or link
    moves its row: membership, nesting, the pulls and the date orders follow the tray); a group ordered by score or by
    Top then score orders by the score and Top rank as STORED until Apply (Ruling 16, `_as_stored`); rows the overlay
    closes leave. Today's groups leave out Later rows and are arranged (pulls, then nesting); `later_only` is what Today
    would hold with Later rows kept, sorted. `top` is the Top list as applied (the rail shows a staged Pin at once).
    Reads only."""
    from . import definitions as Df, lifecycle, relations
    if today is None:
        today = Df.today(cfg)
    if entries is None:
        tr = tray.read(conn)
        rev, entries = tr["rev"], [(k, e) for k, e, _ in tr["entries"]]
    else:
        rev = None
    rows = relations.annotate(conn, _open_rows(conn), cfg)
    stored = {t["id"]: (relations.score_one(t, today, cfg)[0], t.get("top_rank")) for t in rows}      # what the order reads
    rows = [t for t in as_applied(conn, rows, entries=entries) if t.get("status") == "open"]
    for t in rows:
        t["score"], t["priority"], t["score_reasons"] = relations.score_one(t, today, cfg)
        t["longterm_effective"] = lifecycle.is_long_term(t, cfg)
    ready = [t for t in rows if Df.ready_now(t)]
    out: dict = {"day": today.isoformat(), "rev": rev, "today": {"later_only": {}}, "timeline": {}}
    for lv, base in (("all", rows), ("ready", ready)):
        shown = _today_groups([t for t in base if not Df.is_later(t, today)], today, cfg, stored)
        out["today"][lv] = shown
        out["today"]["later_only"][lv] = sorted(_ids_of(_today_groups(base, today, cfg, stored)) - _ids_of(shown))
        out["timeline"][lv] = [_out(g) for g in _grouped(base, "timeline", today, cfg, stored)]
    out["top"] = [t["id"] for t in sorted((t for t in rows if Df.top_rank(t) is not None), key=Df.orders(cfg)["top"])]
    out["ready"] = [t["id"] for t in ready]
    out["open"] = len(rows)
    if keep_rows:
        out["rows"] = {t["id"]: t for t in rows}
    return out


# --- the named views (stage 0, Task 5): a fixed set of questions about the task list, answered one way --------------
#
# `resolve` turns the words a person said into a view's parameters; `run` answers the view over the open rows with the
# tray laid over (as `screen_lists` reads them: annotated, laid over, re-scored); `still` reads a stored list again. All
# three read only: no write, no stamp, no commit, safe on a `query_only` connection. No Claude run, and nothing here is
# spoken (spoken.py says the words).

VIEW_CAP = 500
NAMES = ("most_important", "ready", "overdue", "due", "project", "fits", "waiting", "owed", "top", "slipped", "later",
         "freed", "added", "planned", "day", "all_open", "search", "review", "quick")
PROBLEMS = ("unknown_view", "no_window", "no_project", "which_project", "no_person", "which_person", "no_minutes", "no_words",
            "past_only", "no_list",          # past_only: a window that only looks forward, asked of a view that looks back;
                                             # no_list: `quick` asked with no list to pick from (no `within_ids`)
            "no_screen", "no_screen_day", "day_passed")   # calendar edit and Talk (2026-11-28): a screen word with no screen, no
                                             # day selected, or a day or span that has passed (`dates.screen_window`)
FREED_DAYS = 7                       # `freed`: a task whose last waited-on task closed within this many days (0 to 6 back)
LOOSE = 0.8                          # `search.closeness` a heard word needs with a word of a name, for a loose match
_SET_ASIDE = ("later", "waits_person", "waits_task")

# name → {"shape", "needs" (required params), "takes" (optional params)}. Each view's order and what it counts and
# leaves out are `_select`'s, view by view (the overdue part reads definitions.group_order("urgent") at call time).
VIEWS: dict[str, dict] = {
    "most_important": {"shape": "pick", "needs": (), "takes": ("project",)},
    "ready": {"shape": "list", "needs": (), "takes": ("project",)},
    "overdue": {"shape": "pick", "needs": (), "takes": ()},
    "due": {"shape": "list", "needs": ("window",), "takes": ()},
    "project": {"shape": "pick", "needs": ("project",), "takes": ()},
    "fits": {"shape": "pick", "needs": ("minutes",), "takes": ("project",)},
    "waiting": {"shape": "list", "needs": (), "takes": ("person",)},
    "owed": {"shape": "list", "needs": (), "takes": ("person",)},
    "top": {"shape": "list", "needs": (), "takes": ()},
    "slipped": {"shape": "list", "needs": (), "takes": ()},
    "later": {"shape": "list", "needs": (), "takes": ()},
    "freed": {"shape": "list", "needs": (), "takes": ("window",)},
    "added": {"shape": "list", "needs": (), "takes": ("window",)},
    "planned": {"shape": "list", "needs": (), "takes": ("window",)},     # the plan by voice: what is planned in a window
    "day": {"shape": "list", "needs": ("window",), "takes": ()},         # calendar edit and Talk: one day, its events then its tasks
    "all_open": {"shape": "list", "needs": (), "takes": ("project",)},
    "search": {"shape": "list", "needs": ("q",), "takes": ()},
    "review": {"shape": "review", "needs": (), "takes": ()},
    "quick": {"shape": "pick", "needs": (), "takes": ()},       # the working list by size (stage 3): needs `within_ids`
}


class Resolved(NamedTuple):
    name: str
    params: dict            # JSON-safe: project / person names, minutes, a window as {key, start, end, starts_today}, q
    said: dict              # what was matched: {"project": name, "loose": bool}, {"person": …}, {"minutes": n}, {"window": key}, {"q": …}
    candidates: list | None  # the first two, for "which one?"
    problem: str | None     # one of PROBLEMS, or None


_NUMBER_WORDS = {w: i for i, w in enumerate(
    ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen",
     "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty"])}
_NUMBER_WORDS.update({"thirty": 30, "forty": 40, "forty five": 45, "fifty": 50, "sixty": 60, "ninety": 90})
MAX_MINUTES = 480
_HALF_HOUR = ("half an hour", "half a hour", "a half hour", "half hour")
_LEADING = ("the", "a", "an", "my", "our", "your", "for", "about")          # taken off the front of a heard name
_GENERIC = ("project", "projects", "task", "tasks", "stuff", "work", "one", "ones")   # taken off its end, when the rest names something


def _norm(s) -> str:
    """Lower case; a possessive 's dropped; every character that is not a letter or a digit a space; one space between words."""
    t = str(s or "").lower().replace("\u2019", "'")
    t = re.sub(r"(?<=\w)'s\b", "", t)
    return " ".join(re.sub(r"[\W_]+", " ", t).split())


def _count(w: str, a_is_one: bool) -> int | None:
    if re.fullmatch(r"[0-9]{1,4}", w):
        return int(w)
    if a_is_one and w in ("a", "an"):
        return 1
    return _NUMBER_WORDS.get(w)


def _minutes(v) -> int | None:
    """Minutes as said: digits or a number word, with or without "minutes"; "an hour", "1 hour", "two hours", "half an
    hour", "a half hour", "an hour and a half", "two and a half hours"; 1 to MAX_MINUTES, else None."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int):
        n = v
    else:
        raw = " ".join(str(v).lower().split())
        if re.search(r"-\s*[0-9]", raw):          # a minus: not read (a fraction falls apart into two numbers below)
            return None
        t = _norm(raw)
        n = None
        if t in _HALF_HOUR:
            n = 30
        elif m := re.fullmatch(r"(.+?) (?:minutes?|mins?)", t):
            n = _count(m.group(1), True)
        elif m := re.fullmatch(r"(.+?) and a half hours?", t):
            h = _count(m.group(1), False)
            n = None if h is None else h * 60 + 30
        elif m := re.fullmatch(r"(.+?) hours?( and a half)?", t):
            h = _count(m.group(1), True)
            n = None if h is None else h * 60 + (30 if m.group(2) else 0)
        else:
            n = _count(t, False)
    return n if n is not None and 1 <= n <= MAX_MINUTES else None


def _same_word(h: str, w: str) -> bool:
    """`h` as heard is the word `w`: the same, or a plural of it ("labs", "classes"); never a short word made longer."""
    if h == w:
        return True
    if len(h) > 3 and h.endswith("s") and not h.endswith("ss"):
        return h[:-1] == w or (h.endswith("es") and h[:-2] == w)
    return False


def _variants(heard: str) -> list[list[str]]:
    """The heard words, then without the leading article or possessive, then without a trailing generic word, then
    without both; each non-empty and once. Heard words with no word in them (punctuation only) have no reading: [] (no
    match, as an unknown name; it raised IndexError before, Task 9's fix round 2)."""
    ws = _norm(heard).split()
    if not ws:
        return []
    lead = list(ws)
    while len(lead) > 1 and lead[0] in _LEADING:
        lead = lead[1:]
    out: list[list[str]] = []
    for v in (ws, lead):
        for x in (v, v[:-1] if v[-1] in _GENERIC else None):
            if x and x not in out:
                out.append(x)
    return out


def _exact(hs: list[str], text: str) -> bool:
    ws = _norm(text).split()
    return (len(hs) == len(ws) and all(_same_word(h, w) for h, w in zip(hs, ws))) or "".join(hs) == "".join(ws)


def _words_close(heard: list[str], texts: list[str]) -> bool:
    """Every heard word is the same as, a plural of, or close (`search.closeness` ≥ LOOSE) to a word of one of `texts`
    (a name and its aliases)."""
    from . import search
    ws = [w for x in texts for w in _norm(x).split()]
    return bool(heard) and all(any(_same_word(h, w) or search.closeness(h, w) >= LOOSE for w in ws) for h in heard)


def _pick(heard: str, choices: list[tuple[str, list[str]]]) -> tuple[str | None, bool, list[str]]:
    """(the one taken, loose?, candidates). Each reading of the heard words (`_variants`, fullest first) is tried for an
    exact match on a name or an alias (case, punctuation, a possessive or a plural ending never matter); the first reading
    that matches exactly decides. Else the first reading whose words are all close to the words of some names (name and
    aliases together) gives those names as candidates. One name is taken; two or more are never chosen between: they
    come back as candidates in `choices`' order (the config's order for projects, alphabetical for people)."""
    vs = _variants(heard)
    if not vs:
        return None, False, []
    for hs in vs:
        exact = [name for name, texts in choices if any(_exact(hs, x) for x in texts)]
        if exact:
            return (exact[0], False, exact) if len(exact) == 1 else (None, False, exact)
    for hs in vs:
        cands = [name for name, texts in choices if _words_close(hs, texts)]
        if cands:
            return (cands[0], True, cands) if len(cands) == 1 else (None, True, cands)
    return None, True, []


def _projects(cfg: dict) -> list[tuple[str, list[str]]]:
    from . import config as C, definitions as Df
    aliases = Df.heard_as(cfg)
    out = []
    for p in C.get(cfg, "taxonomy.projects", []) or []:
        if isinstance(p, dict) and p.get("name"):
            out.append((str(p["name"]), [str(p["name"])] + aliases.get(p["name"], [])))
    return out


def _person_of(v) -> str:
    """A person's name as said (`spoken.person`), "" for an address alone or nothing."""
    if not (isinstance(v, str) and v.strip()):
        return ""
    from . import spoken
    return spoken.person(v)


def _people(conn: sqlite3.Connection) -> list[tuple[str, list[str]]]:
    """The people named on open tasks as applied for speech (`counterpart`, `waiting_on`; Ruling 27: a person only the model
    staged is not one the tasks know), by name, never by address."""
    seen: dict[str, str] = {}
    for t in as_applied(conn, _open_rows(conn), speech=True):
        if t.get("status") != "open":
            continue
        for f in ("counterpart", "waiting_on"):
            p = _person_of(t.get(f))
            if p and _norm(p) not in seen:
                seen[_norm(p)] = p
    return [(p, [p]) for p in sorted(seen.values(), key=lambda s: (s.casefold(), s))]


BACKWARD = ("added", "freed")        # the views whose window looks back from today
_BACK_WEEK = ("this week", "the last week", "the past week", "this past week", "last seven days", "past seven days")


def _back_window(text, today: date) -> dict | None:
    """A span of days ending today, as it is said of what was added or freed: "today", "yesterday", "this week" / "the
    last week" / "the last seven days" (the seven days ending today: 0 to 6 back, as `freed` reads FREED_DAYS), "the last
    N days" (N from 1 to 31, the N ending today); None for anything else. Pure; never raises."""
    from . import dates
    if not isinstance(text, str):
        return None
    t = re.sub(r"\s+", " ", text.strip().lower()[:80].replace("-", " ")).strip().rstrip("?.!").strip()
    one = lambda key, d: {"key": key, "start": d.isoformat(), "end": d.isoformat(), "starts_today": d == today}     # noqa: E731
    if t in ("today", "tonight"):
        return one("today", today)
    if t == "yesterday":
        return one("yesterday", today - timedelta(days=1))
    t = re.sub(r"^(?:in|within|over|during) ", "", t)
    n = 7 if t in _BACK_WEEK else None
    m = re.fullmatch(r"(?:the )?(?:last|past) ([0-9]{1,2}|[a-z]+(?: [a-z]+)?) days?", t) if n is None else None
    if m:
        n = int(m.group(1)) if m.group(1).isdigit() else dates._WINDOW_NUM.get(m.group(1))
        if n is None or not 1 <= n <= 31:
            return None
    if n is None:
        return None
    if n == 1:                               # "the last one day" is today
        return one("today", today)
    return {"key": "back_week" if n == 7 else "back_days", "start": (today - timedelta(days=n - 1)).isoformat(), "end": today.isoformat(),
            "starts_today": False}


def _window_params(w) -> dict:
    return {"key": w.key, "start": w.start.isoformat(), "end": w.end.isoformat(), "starts_today": bool(w.starts_today)}


def resolve(conn: sqlite3.Connection, cfg: dict, name: str, words: dict, *, today: date | None = None, screen=None) -> Resolved:
    """The words a person said (`words`: window, project, person, minutes, q; strings or ints, never ids) → the view's
    parameters, or the problem (one of PROBLEMS). Only the parameters the view needs or takes are read; a needed one
    missing is its problem; an optional one given but not understood is its problem too (never dropped silently). A
    project or a person is taken on an exact match (normalised: lower case, `-` `/` `.` as spaces) of a configured name,
    a `heard_as` alias or a person's name, else as the one candidate whose words every heard word is close to (said
    `loose`); two or more are `which_…` with the first two. `added` and `planned` with no window are today's. A forward
    window said in the calendar's screen words ("this day", "on screen": `dates.screen_word`) is read from `screen` (the turn's
    {from, to, day}, None for none) by `dates.screen_window` before `dates.resolve_window`: a day as "on <day>" reads it, a span
    from today on; with no screen, no day selected or a day passed, its problem (`no_screen`, `no_screen_day`, `day_passed`).
    A view that looks back takes no screen word (`no_window`, as before). `day` needs a window of one day ("this day",
    "friday", "tomorrow"; a span is `no_window`). Reads only."""
    from . import dates, definitions as Df
    if name not in VIEWS:
        return Resolved(name, {}, {}, None, "unknown_view")
    spec = VIEWS[name]
    words = words if isinstance(words, dict) else {}
    params: dict = {}
    said: dict = {}

    def given(k) -> bool:
        v = words.get(k)
        return v is not None and not (isinstance(v, str) and not v.strip())

    for k in spec["needs"] + spec["takes"]:
        need = k in spec["needs"]
        if not given(k):
            if k == "window" and name in ("added", "planned"):
                w = dates.resolve_window("today", today or Df.today(cfg))
                params["window"] = _window_params(w)
                said["window"] = w.key
                continue
            if need:
                return Resolved(name, {}, {}, None, {"window": "no_window", "project": "no_project", "person": "no_person",
                                                     "minutes": "no_minutes", "q": "no_words"}[k])
            continue
        v = words[k]
        if k == "window" and name in BACKWARD:
            day = today or Df.today(cfg)
            back = _back_window(v, day)
            if back is None:
                ahead = dates.resolve_window(v, day) if isinstance(v, str) else None
                return Resolved(name, {}, {}, None, "past_only" if ahead is not None else "no_window")
            params["window"] = back
            said["window"] = back["key"]
        elif k == "window":
            day = today or Df.today(cfg)
            w = dates.screen_window(v, screen, day)
            if isinstance(w, str):
                return Resolved(name, {}, {}, None, w)
            if w is None:
                w = dates.resolve_window(v, day) if isinstance(v, str) else None
            if w is None or (name == "day" and w.start != w.end):      # `day` reads one day only: a span is no window of it
                return Resolved(name, {}, {}, None, "no_window")
            params["window"] = _window_params(w)
            said["window"] = w.key
        elif k == "minutes":
            n = _minutes(v)
            if n is None:
                return Resolved(name, {}, {}, None, "no_minutes")
            params["minutes"] = n
            said["minutes"] = n
        elif k == "q":
            q = " ".join(str(v).split())
            if not q:
                return Resolved(name, {}, {}, None, "no_words")
            params["q"] = q
            said["q"] = q
        else:                                           # project or person
            got, loose, cands = _pick(str(v), _projects(cfg) if k == "project" else _people(conn))
            if got is None:
                if len(cands) >= 2:
                    return Resolved(name, {}, {}, cands[:2], f"which_{k}")
                return Resolved(name, {}, {}, None, f"no_{k}")
            params[k] = got
            said[k] = got
            said["loose"] = loose
    return Resolved(name, params, said, None, None)


# --- run ----------------------------------------------------------------------------------------------------------

def _waits_person(t: dict) -> bool:
    w = t.get("waiting_on")
    return (isinstance(w, str) and bool(w.strip())) or t.get("legacy_status") == "Waiting"


def _stamp_key(s) -> float:
    """A stored stamp as a number to sort by (newest largest); what cannot be read sorts oldest."""
    try:
        at = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return float("-inf")
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return at.timestamp()


def _window(params: dict) -> tuple[date, date, bool] | None:
    w = params.get("window")
    if not isinstance(w, dict):
        return None
    try:
        return date.fromisoformat(str(w["start"])), date.fromisoformat(str(w["end"])), bool(w.get("starts_today"))
    except (KeyError, TypeError, ValueError):
        return None


def _select(name: str, rows: list[dict], params: dict, today: date, cfg: dict) -> tuple[list[tuple[str, list[dict]]], dict]:
    """A task view over `rows` (open, as applied): ([(part, rows in order)…], {reason: [rows]}) — what it lists, and
    what it leaves out and counts. Pure."""
    from . import definitions as Df
    O = Df.orders(cfg)
    urgent = Df.group_order("urgent", cfg)
    left: dict[str, list[dict]] = {}
    dc = {t["id"]: Df.due_class(t, today, cfg) for t in rows}

    def split(cands: list[dict]) -> list[dict]:
        keep = []
        for t in cands:
            why = Df.offered(t, today)
            if why is None:
                keep.append(t)
            else:
                left.setdefault(why, []).append(t)
        return keep

    def not_later(cands: list[dict]) -> list[dict]:
        keep = []
        for t in cands:
            (left.setdefault("later", []) if Df.is_later(t, today) else keep).append(t)
        return keep

    def slipped() -> None:
        s = sorted((t for t in rows if dc[t["id"]] == "slipped" and not Df.is_later(t, today)), key=O["slipped"])
        if s:
            left["slipped"] = s

    project = params.get("project")
    if project is not None and name in ("most_important", "ready", "project", "fits", "all_open"):
        rows = [t for t in rows if t.get("project") == project]
    person = _norm(params.get("person")) if params.get("person") else None

    if name in ("most_important", "ready", "project"):
        return [("main", split(sorted(rows, key=O["important"])))], left
    if name == "all_open":
        return [("main", sorted(rows, key=O["important"]))], left
    if name == "overdue":
        main = split(sorted((t for t in rows if dc[t["id"]] == "overdue"), key=urgent))
        slipped()
        return [("main", main)], left
    if name == "due":
        start, end, starts_today = _window(params) or (today, today, True)
        parts = []
        if starts_today:
            parts.append(("overdue", split(sorted((t for t in rows if dc[t["id"]] == "overdue"), key=urgent))))
        inside = []
        for t in rows:
            d = Df.due_day(t.get("due"), cfg)
            if d is not None and start <= d <= end and dc[t["id"]] not in ("overdue", "slipped"):
                inside.append(t)
        parts.append(("main", split(sorted(inside, key=O["due"]))))
        if starts_today:
            slipped()
        return parts, left
    if name == "fits":
        n = int(params["minutes"])
        cands = sorted(rows, key=O["important"])
        main, unsized = [], []
        for t in cands:
            f = Df.fits(t, n, cfg)
            why = Df.offered(t, today)
            if f and why is None:
                main.append(t)
            elif f and why is not None:
                left.setdefault(why, []).append(t)
            elif f is None and why is None:
                unsized.append(t)
        if unsized:
            left["unsized"] = unsized
        return [("main", main)], left
    if name == "waiting":
        cands = [t for t in rows if _waits_person(t) and (person is None or _norm(_person_of(t.get("waiting_on"))) == person)]
        return [("main", not_later(sorted(cands, key=O["waiting"])))], left
    if name == "owed":
        cands = [t for t in rows if isinstance(t.get("counterpart"), str) and t["counterpart"].strip()]
        if person is not None:
            cands = [t for t in cands if _norm(_person_of(t.get("counterpart"))) == person]
        return [("main", split(sorted(cands, key=O["important"])))], left
    if name == "top":
        return [("main", not_later(sorted((t for t in rows if Df.top_rank(t) is not None), key=O["top"])))], left
    if name == "slipped":
        return [("main", not_later(sorted((t for t in rows if dc[t["id"]] == "slipped"), key=O["slipped"])))], left
    if name == "later":
        return [("main", sorted((t for t in rows if Df.is_later(t, today)), key=O["later"]))], left
    if name == "freed":
        win = _window(params)                  # a window that looks back ("yesterday", "the last ten days"), else FREED_DAYS
        cands = []
        for t in rows:
            rel = t.get("rel") or {}
            d = Df.due_day(rel.get("freed_at"), cfg) if rel.get("freed_at") else None
            inside = d is not None and (win[0] <= d <= win[1] if win else 0 <= (today - d).days < FREED_DAYS)
            if inside and not rel.get("waits_on_open"):
                cands.append(t)
        cands.sort(key=lambda t: (-_stamp_key((t.get("rel") or {}).get("freed_at")), t["id"]))
        return [("main", not_later(cands))], left
    if name == "added":
        start, end, _ = _window(params) or (today, today, True)
        cands = [t for t in rows if (d := Df.due_day(t.get("created_at"), cfg)) is not None and start <= d <= end]
        return [("main", sorted(cands, key=O["added"]))], left
    if name == "planned":                      # the rows' plans as applied (a staged one counts); a passed plan is in no forward window
        start, end, _ = _window(params) or (today, today, True)
        cands = []
        for t in rows:
            day = t.get(plans.FIELD) if t.get("status") == "open" else None     # only an open task (as applied) is planned
            try:
                d = date.fromisoformat(day) if isinstance(day, str) and _PLAN_DAY.fullmatch(day) else None
            except ValueError:
                d = None
            if d is not None and start <= d <= end:
                cands.append(t)
        return [("main", not_later(sorted(cands, key=lambda t: (t[plans.FIELD], O["important"](t)))))], left
    if name == "day":                          # calendar edit and Talk (2026-11-28): one day's open tasks, due that day first (in
        start, _, _ = _window(params) or (today, today, True)       # due order), then planned that day and not already listed
        due = sorted((t for t in rows if Df.due_day(t.get("due"), cfg) == start), key=O["due"])
        listed = {t["id"] for t in due}
        planned = []
        for t in rows:
            day = t.get(plans.FIELD)
            if t["id"] not in listed and isinstance(day, str) and _PLAN_DAY.fullmatch(day) and day == start.isoformat():
                planned.append(t)
        planned.sort(key=O["important"])
        return [("main", not_later(due + planned))], left
    if name == "quick":                        # the rows given (a list Python holds) by size, smallest first, then importance;
        em = Df.effort_minutes(cfg)            # a size with no minutes after every timed one, the config's order between equals
        listed = list(em)
        rank = {s: (em[s] is None, em[s] or 0, listed.index(s)) for s in listed}
        sized = [t for t in rows if t.get("effort") in rank]
        unsized = [t for t in rows if t.get("effort") not in rank]          # no size, or one the config does not name
        if unsized:
            left["unsized"] = sorted(unsized, key=O["important"])
        return [("main", sorted(sized, key=lambda t: (rank[t["effort"]], O["important"](t))))], left
    raise ValueError(f"not a task view: {name}")


def _needs_check(name: str, params: dict) -> None:
    if name not in VIEWS:
        raise ValueError("unknown_view")
    if name == "due" and _window(params) is None:
        raise ValueError("no_window")
    if name == "day" and (_window(params) is None or _window(params)[0] != _window(params)[1]):
        raise ValueError("no_window")
    if name == "project" and not params.get("project"):
        raise ValueError("no_project")
    if name == "fits" and _minutes(params.get("minutes")) is None:
        raise ValueError("no_minutes")
    if name == "search" and not " ".join(str(params.get("q") or "").split()):
        raise ValueError("no_words")


def _next_size(rows: list[dict], params: dict, today: date, cfg: dict) -> dict | None:
    """When nothing fits: the next size up from the largest that fits (the configured sizes ordered by their minutes, a
    size with no minutes last, the config's order between equals, so a config listing its sizes out of order still
    steps up), with how many offered open rows (of the project, when one is named) have it; None when there is no such
    size or none has it."""
    from . import definitions as Df
    em = Df.effort_minutes(cfg)
    listed = list(em)
    order = sorted(listed, key=lambda s: (em[s] is None, em[s] or 0, listed.index(s)))
    sizes = Df.sizes_for(int(params["minutes"]), cfg)
    if not sizes:
        return None
    largest = max(sizes, key=lambda s: (em[s] or 0, order.index(s)))
    i = order.index(largest) + 1
    if i >= len(order):
        return None
    size = order[i]
    project = params.get("project")
    n = sum(1 for t in rows if t.get("effort") == size and Df.offered(t, today) is None
            and (project is None or t.get("project") == project))
    return {"size": size, "count": n} if n else None


def _names(conn: sqlite3.Connection, ids: set[int], known: dict[int, dict]) -> dict[int, str]:
    out = {i: known[i].get("name") for i in ids if i in known}
    rest = sorted(i for i in ids if i not in known)
    if rest:
        for r in conn.execute(f"SELECT id, name FROM tasks WHERE id IN ({','.join('?' * len(rest))})", rest):
            out[r[0]] = r[1]
    return out


def run(conn: sqlite3.Connection, cfg: dict, name: str, params: dict, *, today: date | None = None,
        within_ids: list[int] | None = None, entries: Iterable | None = None, keep_rows: bool = False) -> dict:
    """One named view now: {"view", "params", "said", "today": iso, "tray_rev" (None when `entries` is given), "keys":
    ["t:<id>"…] at most VIEW_CAP (the review view: its own keys), "parts": [{"part": "overdue" | "main", "keys"}],
    "reasons": {key: definitions.reason(...)}, "left_out": {reason: [ids]} (only the non-empty), "total" (every key
    before the cut), "cut", "next_size": {"size", "count"} | None, and with `keep_rows` "rows": {id: row} (the keys' and
    the left-out rows, as applied) and "names": {id: name} (every id a key, a reason or a left-out list names)}; the view
    `day` also "events" (`_day_events`: that day's calendar events, others' words).

    The open rows are read once, annotated, laid over with the tray (or `entries`) as the voice reads it (`as_applied`'s
    `speech`, Ruling 27: every caller of `run` says what it answers), and every open row re-scored, as `screen_lists`
    does; a staged create is in no view. `left_out["staged"]` holds rows open in the database that the tray closes and
    that the view would have listed or set aside. `within_ids` keeps only those task ids (for a list
    Python already holds; never from a model; `quick` needs it). Raises ValueError(problem) for an unknown view, a missing
    parameter or `quick` with no `within_ids` (`no_list`).
    Reads only."""
    from . import definitions as Df, lifecycle, relations
    params = dict(params or {})
    _needs_check(name, params)
    if name == "quick" and within_ids is None:
        raise ValueError("no_list")
    if today is None:
        today = Df.today(cfg)
    if entries is None:
        tr = tray.read(conn)
        rev, entries = tr["rev"], list(tr["entries"])          # with their meta: the speech reading needs each row's origin
    else:
        rev, entries = None, list(entries)
    keep = None if within_ids is None else {i for i in within_ids if type(i) is int}
    said = {k: params[k] for k in ("project", "person", "minutes", "q") if params.get(k) is not None}
    if isinstance(params.get("window"), dict):
        said["window"] = params["window"].get("key")
    out: dict = {"view": name, "params": params, "said": said, "today": today.isoformat(), "tray_rev": rev}

    if name == "review":
        from . import review_queue
        its = review_queue.items(conn, cfg, today)
        keys = [e["key"] for e in sorted(its["tasks"] + its["cards"], key=lambda e: review_queue.order_key(e, today, cfg))]
        if keep is not None:
            keys = [k for k in keys if k.startswith("t:") and int(k[2:]) in keep]
        out.update(keys=keys[:VIEW_CAP], parts=[{"part": "main", "keys": keys[:VIEW_CAP]}], reasons={}, left_out={},
                   total=len(keys), cut=max(0, len(keys) - VIEW_CAP), next_size=None)
        if keep_rows:
            out.update(rows={}, names={})
        return out

    db_rows = relations.annotate(conn, _open_rows(conn), cfg)
    applied = as_applied(conn, db_rows, entries=entries, speech=True)     # every caller says it (Ruling 27)
    every = {t["id"]: t for t in applied}
    closed = {t["id"] for t in applied if t.get("status") != "open"}
    rows = [t for t in applied if t.get("status") == "open"]
    for t in rows:
        t["score"], t["priority"], t["score_reasons"] = relations.score_one(t, today, cfg)
        t["longterm_effective"] = lifecycle.is_long_term(t, cfg)
    top_pos = Df.top_places(rows, cfg)      # the rail's numbers: Later rows keep their place
    if keep is not None:
        rows = [t for t in rows if t["id"] in keep]

    left: dict[str, list[int]] = {}
    next_size = None
    if name == "search":
        from . import search
        hits, offset = [], 0
        while True:
            res = search.run(conn, cfg, today, q=params["q"], mode="fuzzy", status=["open"], limit=VIEW_CAP, offset=offset)
            hits += [r["id"] for r in res["results"]]
            offset += len(res["results"])
            if not res["more"] or not res["results"]:
                break
        open_ids = {t["id"] for t in rows}
        staged = [i for i in hits if i in closed and (keep is None or i in keep)]
        parts = [("main", [every[i] for i in hits if i in open_ids])]
        if staged:
            left["staged"] = staged
    else:
        parts, lo = _select(name, rows, params, today, cfg)
        for k, ts in lo.items():
            left[k] = [t["id"] for t in ts]
        was = [t for t in db_rows if t["id"] in closed and (keep is None or t["id"] in keep)]
        if was:
            wparts, wlo = _select(name, was, params, today, cfg)
            staged_ids = {t["id"] for _, ts in wparts for t in ts} | {t["id"] for k in _SET_ASIDE for t in wlo.get(k, [])}
            staged = [t["id"] for t in was if t["id"] in staged_ids]
            if staged:
                left["staged"] = staged
        if name == "fits" and not any(ts for _, ts in parts):
            next_size = _next_size(rows, params, today, cfg)

    every_key = [f"t:{t['id']}" for _, ts in parts for t in ts]
    keys = every_key[:VIEW_CAP]
    room, out_parts = VIEW_CAP, []
    for part, ts in parts:
        ks = [f"t:{t['id']}" for t in ts][:max(0, room)]
        room -= len(ks)
        out_parts.append({"part": part, "keys": ks})
    reasons = {k: Df.reason(every[int(k[2:])], today, cfg, None if Df.is_later(every[int(k[2:])], today) else top_pos.get(int(k[2:]))) for k in keys}
    out.update(keys=keys, parts=out_parts, reasons=reasons, left_out={k: v for k, v in left.items() if v},
               total=len(every_key), cut=len(every_key) - len(keys), next_size=next_size)
    if name == "day":
        out["events"] = _day_events(conn, cfg, _window(params)[0])
    if keep_rows:
        ids = {int(k[2:]) for k in keys} | {i for v in out["left_out"].values() for i in v}
        named = ids | {r["why_ref"] for r in reasons.values() if type(r.get("why_ref")) is int}
        out["rows"] = {i: every[i] for i in sorted(ids) if i in every}
        out["names"] = _names(conn, named, every)
    return out


EVENT_TITLE_CAP = 200                # what the view keeps of an event's title (the stored list holds it; `spoken` cuts it further)


def _day_events(conn: sqlite3.Connection, cfg: dict, d: date) -> list[dict]:
    """The view `day`'s events on `d`: [{"title" (the calendar's text, others' words, at most EVENT_TITLE_CAP characters),
    "time" ("HH:MM" its start on `d`, None for an all-day one or a later day of one that began before), "all_day"}] from the
    stored table as the Calendar tab reads it (`calendar_view.events_in`: [] when `sources.calendar.enabled` is off, an event
    he declined left out, all-day first, then by start). Reads only."""
    from . import calendar_view
    items = calendar_view.events_in(conn, cfg, d, d).get(d.isoformat()) or []
    return [{"title": str(e.get("title") or "")[:EVENT_TITLE_CAP], "time": e.get("start") if not e.get("all_day") else None,
             "all_day": bool(e.get("all_day"))} for e in items]


# --- still: a stored list, read now --------------------------------------------------------------------------------

STILL_FIELDS = ("status", "name", "due", "hard", "snoozed_until", "waiting_on", "counterpart", "project", "effort",
                "top_rank", "longterm", "context", "why_now")          # what a staged row may change on a task, compared


def _links(t: dict) -> set:
    return {(l.get("kind"), l.get("dir"), l.get("other")) for l in (t.get("rel") or {}).get("links") or []}


COMPARED = STILL_FIELDS + ("link",)          # what `changed_since(..., compared_only=True)` names, applied or staged


def changed_since(conn: sqlite3.Connection, rows: list[dict], *, since: str | None = None, since_rev: int | None = None,
                  skip: dict | None = None, compared_only: bool = False, tray_entries=None) -> tuple[dict[int, list[str]], dict[int, dict]]:
    """`still`'s reading of "changed since", for `rows` (task rows read now and annotated, `relations.annotate`):
    ({id: the fields changed since, in the order first changed}, {id: the row as it is now with the whole tray laid
    over}). `still` and a session walk's snapshot (`walk.snapshot`) both read it here.

    APPLIED (only with `since`): the fields of batches applied strictly after `since`, not undone, in the order written;
    a record beside the task (`batches.NOT_CHANGES`: a time answer, a start mark, a follow-up answer, a task's tags) is never one.
    STAGED: the tray rows written after the list (revision above `since_rev`, else `updated_at` after `since`; neither:
    none) laid over the row as the list saw it and as it is now; every field of STILL_FIELDS that differs, then "link".

    `skip` leaves out a walk's own doing (the session's record, `walk.snapshot`): {"rows": {(tray key, revision)} a row
    staged by it that is still in the tray at that revision counts as the list's own, laid over "then" as if it were there
    before; "applied": {(task id, batch id, field)} a field that very batch wrote on that task as its own}. An own change
    is matched by task, field AND batch, so a later batch that changes the same field again (someone else undoing the
    list's Pin) is a change. `compared_only` keeps the APPLIED half to COMPARED (STILL_FIELDS and "link"), as the STAGED
    half always is, so a Review Keep's `last_reviewed_at` or a completion's date alone is no change. `tray_entries`: the
    tray's (key, entry, meta) rows when the caller read them already. Reads only: one statement for the changes (with
    `since`), plus the tray's read unless given."""
    want = [r["id"] for r in rows]
    changed: dict[int, list[str]] = {i: [] for i in want}
    skip = skip or {}
    own_rows = skip.get("rows") or set()
    own_applied = skip.get("applied") or set()
    if since is not None and want:
        mark = _stamp_key(since)
        qs = ",".join("?" * len(want))
        for t, f, b, at in conn.execute(f"SELECT c.task_id, c.field, c.batch_id, b.applied_at FROM changes c JOIN batches b ON b.id = c.batch_id "
                                        f"WHERE b.undone_at IS NULL AND b.applied_at IS NOT NULL AND c.task_id IN ({qs}) ORDER BY c.id", want):
            if _stamp_key(at) > mark and f not in changed[t] and f not in NOT_CHANGES and (t, b, f) not in own_applied and (not compared_only or f in COMPARED):
                changed[t].append(f)
    tr = tray.read(conn)["entries"] if tray_entries is None else list(tray_entries)
    if since_rev is not None:
        before = lambda m: int(m.get("rev") or 0) <= since_rev          # noqa: E731
    elif since is not None:
        before = lambda m: _stamp_key(m.get("updated_at")) <= _stamp_key(since)          # noqa: E731
    else:
        before = lambda m: True          # noqa: E731
    mine = lambda k, m: (str(k), m.get("rev")) in own_rows          # noqa: E731
    then = {t["id"]: t for t in as_applied(conn, rows, entries=[(k, e) for k, e, m in tr if before(m) or mine(k, m)])}
    now = {t["id"]: t for t in as_applied(conn, rows, entries=[(k, e) for k, e, _ in tr])}
    for i, t in now.items():
        was = then[i]
        for f in STILL_FIELDS:
            if not _is(was.get(f), t.get(f)) and f not in changed[i]:
                changed[i].append(f)
        if _links(was) != _links(t) and "link" not in changed[i]:
            changed[i].append("link")
    return changed, now


def still(conn: sqlite3.Connection, cfg: dict, ids: list[int], *, since: str | None = None,
          since_rev: int | None = None) -> dict[int, dict]:
    """Each task of a list made earlier, as it is now with the tray laid over, as every view reads it:
    {id: {"status", "name" (both as applied: a staged done is "done", a staged merge "dropped", a staged rename the new
    name), "merged_into": the task it was merged into (an active `same_as`, or a staged merge) or None,
    "changed": the fields changed since the list was made, in the order first changed}}.

    "Since" is told two ways. What was APPLIED since is the fields of batches applied strictly after `since` (an ISO
    stamp, read as an instant), not undone. What was STAGED since is a tray row written after the list: one whose
    revision is above `since_rev` (the `tray_rev` the view answered with; the tray's honest clock), or, when no
    `since_rev` is given, whose `updated_at` is after `since`. Those rows are laid over the task as the list saw it and
    as it is now, and every field that differs is named (STILL_FIELDS, and "link" when its links differ), so a task
    staged done, dropped, merged, set for Later, re-dated, renamed or made to wait reads as changed exactly as if the
    change had been applied. With neither `since` nor `since_rev`, `changed` is []. A tray row taken back after the
    list was made is not seen (the tray keeps no history), and an Apply after the list of rows staged before it counts
    as changed. A task the database does not hold is {"status": None, "name": None, "merged_into": None, "changed": []}.
    Reads only."""
    want = list(dict.fromkeys(i for i in (ids or []) if type(i) is int))
    out = {i: {"status": None, "name": None, "merged_into": None, "changed": []} for i in want}
    if not want:
        return out
    from . import relations
    qs = ",".join("?" * len(want))
    rows = relations.annotate(conn, [dict(r) for r in conn.execute(f"SELECT * FROM tasks WHERE id IN ({qs}) ORDER BY id", want)], cfg)
    for r in conn.execute(f"SELECT src, dst FROM relations WHERE kind = 'same_as' AND removed_at IS NULL AND src IN ({qs}) ORDER BY id", want):
        out[r[0]]["merged_into"] = r[1]
    tr = tray.read(conn)["entries"]
    changed, now = changed_since(conn, rows, since=since, since_rev=since_rev, tray_entries=tr)
    for k, e, _ in tr:
        if isinstance(e, dict) and e.get("op") == "merge" and type(e.get("task_id")) is int and e["task_id"] in out:
            into = _fields(e).get("into")
            if type(into) is int:
                out[e["task_id"]]["merged_into"] = into
    for i, t in now.items():
        out[i].update(status=t.get("status"), name=t.get("name"), changed=changed[i])
    return out


# --- what the voice says of one task and of a page of a session's walk (the assistant, stage 2, design §5.8, §5.9) ----

def _rows_now(conn: sqlite3.Connection, cfg: dict, ids) -> dict[int, dict]:
    """The tasks `ids` names, open or not, annotated and as applied for speech (the tray laid over as `as_applied`'s `speech`
    reads it, Ruling 27), by id: what is said of them now. One read of the rows (plus `annotate`'s and the tray's)."""
    from . import relations
    want = sorted({i for i in ids if type(i) is int})
    if not want:
        return {}
    base = plans.attach(conn, [dict(r, reminders=[]) for r in conn.execute(f"SELECT * FROM tasks WHERE id IN ({','.join('?' * len(want))})", want)])
    return {t["id"]: t for t in as_applied(conn, relations.annotate(conn, base, cfg), speech=True)}


def say_task(conn: sqlite3.Connection, cfg: dict, task_id: int, *, today: date | None = None) -> dict:
    """One task's line as the voice says it (`spoken.task_line`: its short name, the date fact, at most one why), read now
    with the tray laid over as the voice reads it (`as_applied`'s `speech`, Ruling 27): {"say", "from_others"} (`say` ""
    for a task that does not exist). The why is `run`'s: the open rows re-scored as applied and the Top list's places over
    them (`definitions.top_places`), none for a Later task. A closed task (it may be in focus: it keeps its place in a list) is said as it is. Never a task number. Reads
    only."""
    from . import definitions as Df, lifecycle, relations, spoken
    if type(task_id) is not int:
        return {"say": "", "from_others": []}
    today = today or Df.today(cfg)
    base = _open_rows(conn)
    if not any(t["id"] == task_id for t in base):
        base += [dict(r, reminders=[]) for r in conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,))]
    applied = as_applied(conn, relations.annotate(conn, base, cfg), speech=True)
    every = {t["id"]: t for t in applied}
    t = every.get(task_id)
    if t is None:
        return {"say": "", "from_others": []}
    rows = [x for x in applied if x.get("status") == "open"]
    for x in rows:
        x["score"], x["priority"], x["score_reasons"] = relations.score_one(x, today, cfg)
        x["longterm_effective"] = lifecycle.is_long_term(x, cfg)
    top = Df.top_places(rows, cfg)
    reason = Df.reason(t, today, cfg, None if Df.is_later(t, today) else top.get(task_id))
    ref = reason.get("why_ref")
    names = _names(conn, {ref} if type(ref) is int else set(), every)
    say, marks = spoken._line(t, reason, today, names, None)
    return {"say": say, "from_others": [m for m in spoken._MARKS if m in marks]}


def say_page(conn: sqlite3.Connection, cfg: dict, snapshot: dict, *, start: int = 0, n: int = 3,
             today: date | None = None) -> dict:
    """A page of a session's list walk as the voice says it (`spoken.view_words`) over the walk's stored view (`view_json`,
    as `walk.snapshot` hands it back: the view's answer, its shape, what it left out) and its keys in their stored order,
    with the tasks read now (`_rows_now`): {"say", "keys_said" (the walk's keys whose names were said, in order),
    "next_start" (where "more" reads on), "from_others"}. `start` 0 is the first page (a pick's line, or a list's head
    and three names), and above it "more" (the next `n` names, `n` being `spoken.LIST_NAMES`, the only page view words
    say). A task said on this page that was closed outside the tray since the list was made (the snapshot's `closed`)
    keeps its place and its name, and is followed by the design's sentence for it (§5.9, `assist.SAID`): "The second
    one, X, was closed since.", or "The second one was merged into Y." with the survivor's name read now (W8: never
    replaced). ValueError for a walk with no stored view (a `one`) or a page size other than LIST_NAMES. Reads only."""
    from . import dates, definitions as Df, spoken
    from .aloud import assist                      # its SAID holds the session's own sentences (it imports this module)
    if n != spoken.LIST_NAMES:
        raise ValueError(f"a page says {spoken.LIST_NAMES} names")
    view = (snapshot or {}).get("view")
    if not isinstance(view, dict) or view.get("view") not in VIEWS:
        raise ValueError("a walk with no stored view has no page")
    today = today or Df.today(cfg)
    items = list((snapshot or {}).get("items") or [])
    keys = [it["key"] for it in items]
    result = dict(view, keys=keys)
    tid = lambda k: int(k[2:]) if isinstance(k, str) and k.startswith("t:") and k[2:].isdigit() else None   # noqa: E731
    ids = {tid(k) for k in keys} | {i for v in (view.get("left_out") or {}).values() if isinstance(v, list) for i in v}
    refs = {r.get("why_ref") for r in (view.get("reasons") or {}).values() if isinstance(r, dict)}
    rows = _rows_now(conn, cfg, ids)
    names = _names(conn, {i for i in refs if type(i) is int}, rows)
    w = spoken.view_words(result, rows, today, names, start=start, shape=view.get("shape"), tz=Df.owner_zone(cfg))
    state = {it["key"]: it.get("state") for it in items}
    extra, marks = [], set(w["from_others"])
    for k in w["keys_said"]:
        if state.get(k) != "closed" or tid(k) is None:
            continue
        nth = dates.ordinal_words(keys.index(k) + 1)
        into = conn.execute("SELECT dst FROM relations WHERE kind = 'same_as' AND removed_at IS NULL AND src = ? ORDER BY id DESC LIMIT 1",
                            (tid(k),)).fetchone()
        if into is not None:
            other = _rows_now(conn, cfg, [into[0]]).get(into[0])
            extra.append(assist.SAID["merged_into"].format(nth=nth, name=spoken._task_name(other or {}, {})))
        else:
            t = rows.get(tid(k)) or {}
            extra.append(assist.SAID["closed_since"].format(nth=nth, name=spoken._task_name(t, {})) if t.get("name")
                         else assist.SAID["gone_place"].format(nth=nth))
        marks.add("names")
    return {"say": " ".join([w["say"]] + extra).strip(), "keys_said": list(w["keys_said"]), "next_start": w["next_start"],
            "from_others": [m for m in spoken._MARKS if m in marks]}
