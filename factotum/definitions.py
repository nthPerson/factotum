"""One set of definitions every surface reads: the owner's day, overdue and slipped, what a view leaves out, the effort
minutes, a task's reason codes and the sort orders. Pure: no connection, no file or network, and no clock but the one
in `today(cfg)`. Lifecycle and reminders are imported where used (they import a good deal)."""
from __future__ import annotations

from datetime import date
from typing import Callable

from . import config as C
from .dates import parse_date

EFFORT_MINUTES = {"XS": 15, "S": 60, "M": 240, "L": None}          # file-only taxonomy.effort_minutes
DUE_CLASSES = ("overdue", "slipped", "today", "tomorrow", "week", "next_week", "later_dated", "undated_longterm", "undated")
LEFT_OUT = ("later", "waits_person", "waits_task")
WHYS = ("top", "manual", "needed", "frees", "owed", "quick", "start", "mentions", "weight")      # first that holds wins
URGENT_ORDER = "important"          # "due" puts the four urgent groups and the overdue view back in date order
DEFAULT_EFFORTS = ["XS", "S", "M", "L"]


def today(cfg: dict) -> date:
    """The date where the owner is (`owner.timezone`), never the machine's."""
    from . import reminders
    return reminders.local_now(cfg).date()


def days_to(t: dict, today: date) -> int | None:
    d = parse_date(t.get("due"))
    return None if d is None else (d - today).days


def due_class(t: dict, today: date, cfg: dict | None = None) -> str:
    n = days_to(t, today)
    if n is None:
        if cfg is not None:
            from . import lifecycle
            long_term = lifecycle.is_long_term(t, cfg)
        else:
            long_term = bool(t.get("longterm"))
        return "undated_longterm" if long_term else "undated"
    if n < 0:
        return "overdue" if t.get("hard") else "slipped"
    if n == 0:
        return "today"
    if n == 1:
        return "tomorrow"
    if n <= 7:
        return "week"
    if n <= 14:
        return "next_week"
    return "later_dated"


def is_later(t: dict, today: date) -> bool:
    """Set aside for Later: the stored value compared with today's date as text, the page's `snoozed_until > data.today`
    (Ruling 5). A date alone ends at the start of its day; a date with a time keeps the task aside through that day."""
    s = t.get("snoozed_until")
    return bool(s) and str(s) > today.isoformat()


def offered(t: dict, today: date) -> str | None:
    if is_later(t, today):
        return "later"
    w = t.get("waiting_on")
    if (isinstance(w, str) and w.strip()) or t.get("legacy_status") == "Waiting":
        return "waits_person"
    if (t.get("rel") or {}).get("waits_on_open"):
        return "waits_task"
    return None


def ready_now(t: dict) -> bool:
    waits = bool((t.get("rel") or {}).get("waits_on_open"))
    return (not waits) or bool(t.get("hard") and t.get("due"))


def _efforts(cfg: dict) -> list[str]:
    e = C.get(cfg, "taxonomy.efforts", None)
    return [str(x) for x in e] if isinstance(e, list) and e else list(DEFAULT_EFFORTS)


def effort_minutes(cfg: dict) -> dict[str, int | None]:
    conf = C.get(cfg, "taxonomy.effort_minutes", None)
    conf = conf if isinstance(conf, dict) else {}
    out: dict[str, int | None] = {}
    for size in _efforts(cfg):
        v = EFFORT_MINUTES.get(size)
        if size in conf:
            c = conf[size]
            if c is None or (type(c) is int and 1 <= c <= 10080):
                v = c
        out[size] = v
    return out


def sizes_for(minutes: int, cfg: dict) -> list[str]:
    em = effort_minutes(cfg)
    ok = [s for s, m in em.items() if m is not None and m <= minutes]
    if ok:
        return ok
    sized = [(m, s) for s, m in em.items() if m is not None]
    return [min(sized, key=lambda x: x[0])[1]] if sized else []


def fits(t: dict, minutes: int, cfg: dict) -> bool | None:
    e = t.get("effort")
    if not e:
        return None
    return e in sizes_for(minutes, cfg)


def reason(t: dict, today: date, cfg: dict, top_pos: int | None) -> dict:
    n = days_to(t, today)
    due = t.get("due") or None
    if n is None:
        fact = "no_date"
    elif n < 0:
        fact = "overdue" if t.get("hard") else "slipped"
    else:
        fact = "due"
    out = {"fact": fact, "fact_day": due, "why": None, "why_n": None, "why_ref": None, "why_day": None}
    rel = t.get("rel") or {}
    sc = C.get(cfg, "scoring", {}) or {}
    qw, sn = sc.get("quick_win", {}) or {}, sc.get("start_now", {}) or {}
    eff = t.get("effort")

    def near(c: dict, dflt: int) -> bool:
        return n is not None and 0 <= n <= c.get("within_days", dflt) and eff in (c.get("efforts") or [])

    if top_pos is not None:
        out.update(why="top", why_n=top_pos)
    elif t.get("manual_priority") in ("P0", "P1"):
        out["why"] = "manual"
    elif rel.get("needed_by"):
        out.update(why="needed", why_ref=rel.get("needed_by_id"), why_day=rel.get("needed_by"))
    elif rel.get("frees_open"):
        out.update(why="frees", why_n=len(rel["frees_open"]), why_ref=rel["frees_open"][0])
    elif t.get("counterpart"):
        out["why"] = "owed"
    elif near(qw, 3):
        out["why"] = "quick"
    elif near(sn, 7):
        out["why"] = "start"
    elif (t.get("mentions") or 0) >= 2:
        out.update(why="mentions", why_n=t["mentions"])
    elif C.project_weight(cfg, t.get("project")) == "high":
        out["why"] = "weight"
    return out


def heard_as(cfg: dict) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for p in C.get(cfg, "taxonomy.projects", []) or []:
        if not isinstance(p, dict) or not p.get("name"):
            continue
        h = p.get("heard_as")
        out[p["name"]] = [x.lower() for x in h if isinstance(x, str) and x.strip()] if isinstance(h, list) else []
    return out


def _desc(s: str | None) -> tuple:
    """A key that sorts a string newest (largest) first; a longer string with the same start is larger."""
    return tuple(-ord(c) for c in (s or "")) + (1,)


def _inv(s) -> tuple:
    return (0, _desc(s)) if s else (1, ())


# Equal keys break by due, then id, where the screen's do (`added`, `top`): the page sorted rows read in due-then-id order
# with a stable sort, so a view the voice reads and the list the screen draws are in one order (Ruling 6).
ORDERS: dict[str, Callable[[dict], tuple]] = {
    "important": lambda t: (0 if t.get("top_rank") else 1, t.get("top_rank") or 0, -(t.get("score") or 0), t.get("due") or "9999", t["id"]),
    "due": lambda t: (t.get("due") or "9999", t["id"]),
    "score": lambda t: (-(t.get("score") or 0), t["id"]),
    "added": lambda t: (_desc(t.get("created_at")), t.get("due") or "9999", t["id"]),
    "slipped": lambda t: (_inv(t.get("due")), t["id"]),
    "waiting": lambda t: (t.get("waiting_since") or t.get("created_at") or "", t["id"]),
    "later": lambda t: (t.get("snoozed_until") or "", t["id"]),
    "top": lambda t: (0 if t.get("top_rank") else 1, t.get("top_rank") or 0, t.get("due") or "9999", t["id"]),      # an unranked row last
}


# The screen's groups (Today's and Timeline's sections) as data, in drawing order. "members" names a rule
# `views.screen_lists` applies; "order" is a key of ORDERS, except "urgent", which is ORDERS[URGENT_ORDER] read at call
# time (a module attribute), so one assignment, or a monkeypatch, switches S2 everywhere.
GROUPS = (
    {"key": "today:overdue", "tab": "today", "title": "Overdue · hard deadlines", "cls": "crit", "members": "overdue", "order": "urgent"},
    {"key": "today:today", "tab": "today", "title": "Due today", "cls": "warn", "members": "today", "order": "urgent"},
    {"key": "today:tomorrow", "tab": "today", "title": "Due tomorrow", "cls": "", "members": "tomorrow", "order": "urgent"},
    {"key": "today:starting", "tab": "today", "title": "Starting soon · reminders set", "cls": "", "members": "starting", "order": "due"},
    {"key": "today:week", "tab": "today", "title": "Rest of the week", "cls": "", "members": "week", "order": "due"},
    {"key": "timeline:overdue", "tab": "timeline", "title": "Overdue", "cls": "crit", "members": "overdue", "order": "urgent"},
    {"key": "timeline:slipped", "tab": "timeline", "title": "Soft dates passed", "cls": "", "members": "slipped", "order": "slipped"},
    {"key": "timeline:today", "tab": "timeline", "title": "Today", "cls": "warn", "members": "today", "order": "due"},
    {"key": "timeline:week", "tab": "timeline", "title": "This week", "cls": "", "members": "days_1_7", "order": "due"},
    {"key": "timeline:nextweek", "tab": "timeline", "title": "Next week", "cls": "", "members": "next_week", "order": "due"},
    {"key": "timeline:later", "tab": "timeline", "title": "Later", "cls": "", "members": "later_dated", "order": "due"},
    {"key": "timeline:longterm", "tab": "timeline", "title": "Undated · long-term", "cls": "", "members": "undated_longterm", "order": "due"},
    {"key": "timeline:backlog", "tab": "timeline", "title": "Undated · backlog", "cls": "", "members": "undated", "order": "score"},
    {"key": "timeline:recent", "tab": "timeline", "title": "Recently added · newest first", "cls": "", "members": "recent", "order": "added"},
)
RECENT_CAP = 30            # Timeline's "Recently added": the newest this many open tasks


def group_order(name: str) -> Callable[[dict], tuple]:
    """A group's sort key: ORDERS[name], with "urgent" read as ORDERS[URGENT_ORDER] now."""
    return ORDERS[URGENT_ORDER if name == "urgent" else name]
