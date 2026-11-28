"""Adding, editing and finding tasks by hand (stage 6): the add line's preview and its write, search. Nothing here runs Claude."""
from __future__ import annotations

import re
import contextlib
import threading
from datetime import date
from typing import Callable

from . import batches, commands, config as C

TEXT_MAX = 500


def efforts(cfg: dict) -> list[str]:
    return C.get(cfg, "taxonomy.efforts", []) or ["XS", "S", "M", "L"]


def lookup(conn) -> Callable[[int], dict | None]:
    """Task n by primary key: {id, name, status, goal}; `goal` is the id of its active part_of target."""
    def find(n: int) -> dict | None:
        r = conn.execute("SELECT id, name, status FROM tasks WHERE id = ?", (n,)).fetchone()
        if r is None:
            return None
        g = conn.execute("SELECT dst FROM relations WHERE src = ? AND kind = 'part_of' AND removed_at IS NULL LIMIT 1", (n,)).fetchone()
        return {"id": r[0], "name": r[1], "status": r[2], "goal": g[0] if g else None}
    return find


def preview(conn, cfg: dict, text: str, today: date, *, verb: bool = False) -> dict:
    """How an add line will be filed, with the tasks it names checked. Writes nothing."""
    r = commands.parse_add((text or "")[:TEXT_MAX], today, C.project_names(cfg), efforts(cfg), verb=verb, task=lookup(conn))
    if r is None:
        return {"is_add": False}
    links = []
    if r["under"] is not None:
        links.append({"kind": "part_of", "other": r["under"]})
    if r["after"] is not None:
        links.append({"kind": "waits_on", "other": r["after"]})
    fields = dict(r["fields"], **({"links": links} if links else {}))
    return dict(r, is_add=True, change={"op": "create", "fields": fields})


KEY_RE = re.compile(r"^[A-Za-z0-9_-]{6,64}$")
# `under` before `after`: `after` is checked against the goal already accepted, so a task never waits on its own goal
FIELD_KEYS = ("name", "due", "hard", "project", "effort", "context", "counterpart", "waiting_on", "under", "after")
_ADD_LOCK = threading.RLock()     # re-entrant: a voice add takes it before its own write, then calls add() (stage 3, Planner's call 17)


def _clean_fields(conn, cfg: dict, fields: dict) -> tuple[dict, list[dict]]:
    """The fields of a new task, each checked on its own: (what is kept, [{"words", "why"}] for what is not)."""
    given = {k: v for k, v in fields.items() if not (v is None or v == "" or (k == "hard" and not v))}
    out: dict = {}
    refused: list[dict] = []
    find = lookup(conn)

    def refuse(key, why):
        refused.append({"words": key, "why": why})

    for k in FIELD_KEYS:
        if k not in given:
            continue
        v = given[k]
        if k == "name":
            v = str(v).strip()
            if v:
                out["name"] = v
        elif k == "due":
            try:
                s = str(v).strip()
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
                    raise ValueError(s)
                out["due"] = date.fromisoformat(s).isoformat()
            except ValueError:
                refuse(k, f"'{v}' is not a date")
        elif k == "hard":
            if "due" in out:
                out["hard"] = 1
            else:
                refuse(k, "! needs a due date")
        elif k == "project":
            if v in C.project_names(cfg):
                out["project"] = v
            else:
                refuse(k, f"'{v}' is not a project")
        elif k == "effort":
            if v in efforts(cfg):
                out["effort"] = v
            else:
                refuse(k, f"'{v}' is not an effort ({', '.join(efforts(cfg))})")
        elif k in ("context", "counterpart", "waiting_on"):
            v = str(v).strip()
            if v:
                out[k] = v if k == "context" else v[:2000]
        elif k in ("after", "under"):
            if type(v) is not int:
                refuse(k, f"'{v}' is not a task number")
                continue
            kind = "waits_on" if k == "after" else "part_of"
            why = commands.link_refusal(kind, v, find(v), out.get("under") if kind == "waits_on" else None)
            if why:
                refuse(k, why)
            else:
                out[k] = v
    for k in given:
        if k not in FIELD_KEYS:
            refuse(k, f"{k} cannot be set on a new task")
    return out, refused


def _reminders(given) -> list[dict]:
    """A voice add's reminders, each checked as `batches` checks an `add_reminder` ({fire_at, label?, repeat?}); ValueError
    for anything else, before anything is written (inside the batch a bad one would be skipped and the task made without it)."""
    if not isinstance(given, list):
        raise ValueError("reminders must be a list")
    out = []
    for r in given:
        if not isinstance(r, dict):
            raise ValueError("a reminder must be an object with fire_at")
        rf = batches._reminder_fields({"fields": r})
        out.append({k: v for k, v in rf.items() if v is not None})
    return out


def add(conn, cfg: dict, *, text: str | None = None, fields: dict | None = None, key: str | None = None, today: date, verb: bool = False,
        lock=None, reminders: list[dict] | None = None, cause: dict | None = None) -> dict:
    """Make a task now, in one `ui` batch (Source Manual; its undo drops the row and cancels its reminders). `key` makes a repeat
    answer with the first task. `reminders` (a voice add, stage 3) ride on the create, so the task and its reminder are one batch
    and one undo; `cause` is stored on that batch. Without them the batch is exactly a typed add's."""
    if (text is None) == (fields is None):
        raise ValueError("give text or fields")
    if key is not None and not KEY_RE.match(key):
        raise ValueError("key must be 6 to 64 letters, digits, - or _")
    rems = _reminders(reminders) if reminders is not None else None
    if text is not None:
        pv = preview(conn, cfg, text, today, verb=verb)
        if not pv["is_add"]:
            raise ValueError("not an add line")
        create = dict(pv["change"]["fields"])
        parts, refused = pv["parts"], pv["refused"]
    else:
        kept, refused = _clean_fields(conn, cfg, fields)
        parts = []
        create = {k: v for k, v in kept.items() if k not in ("after", "under")}
        links = ([{"kind": "part_of", "other": kept["under"]}] if "under" in kept else []) + \
                ([{"kind": "waits_on", "other": kept["after"]}] if "after" in kept else [])
        if links:
            create["links"] = links
    name = str(create.get("name") or "").strip()
    if not name:
        raise ValueError("a task needs a name")
    if len(name) > 200:
        raise ValueError("a name is at most 200 characters")
    ch: dict = {"op": "create", "fields": create}
    plan_day = pv["plan"] if text is not None else None
    if plan_day:                      # an add with a plan: the create names itself, the plan op follows it, one batch
        create["ref"] = "new"
    if rems:
        ch["reminders"] = rems
    with _ADD_LOCK, (lock or contextlib.nullcontext()):        # `lock`: the API's commit_lock, taken after _ADD_LOCK
        if key is not None:
            old = conn.execute("SELECT id, name FROM tasks WHERE source_key = ?", (f"add:{key}",)).fetchone()
            if old:
                return {"task_id": old[0], "batch_id": None, "already": True, "name": old[1], "parts": [], "refused": [], "skipped": []}
            ch["source_key"] = f"add:{key}"
        ops = [ch] + ([{"op": "plan", "task_id": "new", "fields": {"day": plan_day}}] if plan_day else [])
        res = batches.apply(conn, ops, "ui", today, cause=cause)
    if not res.get("created"):
        raise ValueError((res["skipped"][0]["why"] if res.get("skipped") else "the task was not made"))
    return {"task_id": res["created"][0], "batch_id": res["batch_id"], "already": False, "name": name, "parts": parts, "refused": refused, "skipped": res["skipped"]}


ID_RE = re.compile(r"^(?:task[-\s]?|#)?(\d{1,7})$", re.I)
SEARCH_COLS = ("id", "name", "status", "project", "due", "completed_at", "closed_by", "outcome")


def _like(word: str) -> str:
    return "%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def search(conn, q: str, limit: int = 12) -> dict:
    """Any task, open or closed, by number or by every word of its name or project. Read-only."""
    limit = max(1, min(30, int(limit)))
    q = (q or "").strip()
    if not q:
        return {"results": [], "more": False}
    m = ID_RE.match(q)
    args: list = []
    if m:
        where, first = "CAST(id AS TEXT) LIKE ? ESCAPE '\\'", int(m.group(1))
        args.append(f"{first}%")
    else:
        words = q.split()[:6]
        where = " AND ".join("(name LIKE ? ESCAPE '\\' OR COALESCE(project, '') LIKE ? ESCAPE '\\')" for _ in words)
        args += [_like(w) for w in words for _ in (0, 1)]
        first = -1
    sql = (f"SELECT {', '.join(SEARCH_COLS)} FROM tasks WHERE {where} "
           "ORDER BY (id = ?) DESC, (status = 'open') DESC, "
           "CASE WHEN status = 'open' THEN (due IS NULL) END, CASE WHEN status = 'open' THEN due END, "
           "CASE WHEN status = 'open' THEN NULL ELSE completed_at END DESC, id DESC LIMIT ?")
    got = conn.execute(sql, (*args, first, limit + 1)).fetchall()
    results = []
    for r in got[:limit]:
        row = dict(zip(SEARCH_COLS, r))
        s = conn.execute("SELECT dst FROM relations WHERE src = ? AND kind = 'same_as' AND removed_at IS NULL LIMIT 1", (row["id"],)).fetchone()
        row["merged_into"] = s[0] if s else None
        results.append(row)
    return {"results": results, "more": len(got) > limit}
