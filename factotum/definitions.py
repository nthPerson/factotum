"""One set of definitions every surface reads: the owner's day, overdue and slipped, what a view leaves out, the effort
minutes, a task's reason codes and the sort orders. Pure: no connection, no file or network, and no clock but the one
in `today(cfg)`. Lifecycle and reminders are imported where used (they import a good deal)."""
from __future__ import annotations

import hashlib
from datetime import date, datetime, tzinfo
from typing import Callable
from zoneinfo import ZoneInfo

from . import config as C

EFFORT_MINUTES = {"XS": 15, "S": 60, "M": 240, "L": None}          # file-only taxonomy.effort_minutes
DUE_CLASSES = ("overdue", "slipped", "today", "tomorrow", "week", "next_week", "later_dated", "undated_longterm", "undated")
LEFT_OUT = ("later", "waits_person", "waits_task")
WHYS = ("top", "manual", "needed", "frees", "owed", "quick", "start", "mentions", "weight")      # first that holds wins
URGENT_ORDER = "important"          # "due" puts the four urgent groups and the overdue view back in date order
DEFAULT_EFFORTS = ["XS", "S", "M", "L"]


def owner_zone(cfg) -> ZoneInfo | None:
    """The owner's zone (`owner.timezone`), or None when the config has none or names no zone: the one place the key is
    read for a day (`today` through `reminders.local_now`, and `due_day`). Never raises."""
    name = C.get(cfg, "owner.timezone", None) if isinstance(cfg, dict) else None
    if not isinstance(name, str) or not name.strip():
        return None
    try:
        return ZoneInfo(name.strip())
    except Exception:          # noqa: BLE001 — a misspelt or malformed name is no zone
        return None


def today(cfg: dict) -> date:
    """The date where the owner is (`owner.timezone`), never the machine's."""
    from . import reminders
    return reminders.local_now(cfg).date()


def _zone_of(where) -> tzinfo | None:
    """A config (its owner's zone), a zone itself, or None."""
    return where if isinstance(where, tzinfo) else owner_zone(where)


def _due_at(due, zone: tzinfo | None) -> tuple[date, datetime | None] | None:
    """(the day, the owner's wall clock or None for a date alone) of a stored due, or None for what is not a due. A time
    with an offset is converted to `zone` first (with no zone it stays as written); a time with none is local already."""
    if not isinstance(due, str) or not due.strip():
        return None
    s = due.strip()
    try:
        if len(s) <= 10:
            return date.fromisoformat(s), None
        at = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if at.tzinfo is not None and zone is not None:
            at = at.astimezone(zone)
    except (ValueError, OverflowError):
        return None
    at = at.replace(tzinfo=None)
    return at.date(), at


def due_day(due, cfg) -> date | None:
    """The day of a task's due: the owner's day of that instant (S6, Ruling 4). A date alone is that date; a date and a
    time with no offset is the owner's local time, its date; one with an offset is converted to `owner.timezone` first.
    `cfg` None, or no usable zone in it, keeps the written date. `cfg` may also be a zone. Pure; never raises."""
    r = _due_at(due, _zone_of(cfg))
    return None if r is None else r[0]


def due_at(due, cfg) -> datetime | None:
    """The owner's wall clock of a due, naive (a date alone is its midnight), or None. `cfg` may also be a zone."""
    r = _due_at(due, _zone_of(cfg))
    return None if r is None else (r[1] or datetime(r[0].year, r[0].month, r[0].day))


def due_local(due, cfg):
    """A due as the owner reads it: a time with an offset rewritten as the owner's wall clock (`YYYY-MM-DDTHH:MM`, so
    `dates.say_day` says the owner's day and time); anything else, or anything with no zone to convert to, as it was.
    `cfg` may also be a zone."""
    zone = _zone_of(cfg)
    r = _due_at(due, zone)
    if zone is None or r is None or r[1] is None or not isinstance(due, str) or not ("Z" in due or "+" in due[10:] or "-" in due[10:]):
        return due
    return r[1].strftime("%Y-%m-%dT%H:%M")


def due_sort(t: dict, cfg=None) -> tuple:
    """The key "by due" sorts with: the owner's day, then a date alone before a time, then the owner's wall clock, then the
    written text, so a due with an offset and a local one on the same day sort by when they fall, not by their spelling;
    no due (or one that is not a date) last. With no zone a time with an offset sorts by its written clock, as before."""
    due = t.get("due")
    r = _due_at(due, _zone_of(cfg))
    if r is None:
        return (date.max, 2, "", str(due or ""))
    d, at = r
    return (d, 0, "", str(due)) if at is None else (d, 1, at.isoformat(), str(due))


def days_to(t: dict, today: date, cfg: dict | None = None) -> int | None:
    d = due_day(t.get("due"), cfg)
    return None if d is None else (d - today).days


def due_class(t: dict, today: date, cfg: dict | None = None) -> str:
    n = days_to(t, today, cfg)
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
    n = days_to(t, today, cfg)
    due = t.get("due") or None
    if n is None:
        fact = "no_date"
    elif n < 0:
        fact = "overdue" if t.get("hard") else "slipped"
    else:
        fact = "due"
    out = {"fact": fact, "fact_day": due_local(due, cfg), "why": None, "why_n": None, "why_ref": None, "why_day": None}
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
    elif rel.get("needed_by"):                       # the owner's day of the goal's due (`relations.annotate` gives it so with
        nd = due_day(rel["needed_by"], cfg)          # `cfg`; a raw due with an offset is turned into it here), so "needed by"
        out.update(why="needed", why_ref=rel.get("needed_by_id"),     # and its past check read the owner's day
                   why_day=nd.isoformat() if nd else rel.get("needed_by"))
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


def _newest_due(t: dict, cfg) -> tuple:
    """`due_sort` turned round: the latest due first, no due last."""
    d, kind, at, text = due_sort(t, cfg)
    return (1,) if d == date.max else (0, -d.toordinal(), -kind, _desc(at), _desc(text))


def top_rank(t: dict) -> int | None:
    """A task's Top rank as the orders read it: an int other than 0 (never a bool), else None, so a rank written by hand
    as text sorts as unranked instead of failing the sort (Ruling 18)."""
    r = t.get("top_rank")
    return r if type(r) is int and r != 0 else None


def top_places(rows: list[dict], cfg: dict | None = None) -> dict[int, int]:
    """The Top rail's numbers {task id: place}, 1-based: every row `top_rank` reads as a rank, Later rows kept in their
    place (the rail draws them), in the order `orders(cfg)["top"]` gives (the rail's: by rank, equal ranks by due, then id)."""
    ranked = sorted((t for t in rows if top_rank(t) is not None), key=orders(cfg)["top"])
    return {t["id"]: n for n, t in enumerate(ranked, 1)}


def orders(cfg=None) -> dict[str, Callable[[dict], tuple]]:
    """The sort keys, "by due" read where the owner is (`due_sort` with `cfg`). Equal keys break by due, then id, where
    the screen's do (`added`, `top`): the page sorted rows read in due-then-id order with a stable sort, so a view the
    voice reads and the list the screen draws are in one order (Ruling 6). A Top rank is read through `top_rank`."""
    ds = lambda t: due_sort(t, cfg)          # noqa: E731
    rk = lambda t: (1, 0) if top_rank(t) is None else (0, top_rank(t))          # noqa: E731
    return {
        "important": lambda t: (*rk(t), -(t.get("score") or 0), ds(t), t["id"]),
        "due": lambda t: (ds(t), t["id"]),
        "score": lambda t: (-(t.get("score") or 0), t["id"]),
        "added": lambda t: (_desc(t.get("created_at")), ds(t), t["id"]),
        "slipped": lambda t: (_newest_due(t, cfg), t["id"]),
        "waiting": lambda t: (t.get("waiting_since") or t.get("created_at") or "", t["id"]),
        "later": lambda t: (t.get("snoozed_until") or "", t["id"]),
        "top": lambda t: (*rk(t), ds(t), t["id"]),      # an unranked row last
    }


# With no zone: a due with an offset sorts by its written clock. Kept for the tests of dates and times with no offset; a
# list the owner sees or hears is ordered with `orders(cfg)`, never with this table.
ORDERS: dict[str, Callable[[dict], tuple]] = orders(None)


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


def group_order(name: str, cfg=None) -> Callable[[dict], tuple]:
    """A group's sort key: orders(cfg)[name], with "urgent" read as URGENT_ORDER now."""
    return orders(cfg)[URGENT_ORDER if name == "urgent" else name]


# ---- task stats, stage 1a: the time answers and the follow-up questions -------------------------------------------------
STATS_VERSION = 1                       # bumped when a definition the stats read changes meaning; the snapshot records it
TIME_BUCKETS = ("under_30", "hour", "few_hours", "day", "few_days", "week_plus")     # task_time.bucket; never renamed
TIME_UNSURE = "unsure"
TIME_LABELS = {"under_30": "under 30 min", "hour": "about an hour", "few_hours": "a few hours", "day": "about a day",
               "few_days": "a few days", "week_plus": "a week or more", "unsure": "not sure"}
DAY_MINUTES = (360, 480)                # file-only stats.time.day_minutes: a working day, short to long
WEEK_DAYS = 5                           # file-only stats.time.week_days
ASK_SIZES = ("L", "M")                  # file-only stats.time.ask_sizes
SAMPLE_SMALL = 0.25                     # file-only stats.time.sample_small
ASK_PER_DAY = 3                         # file-only stats.time.ask_per_day: toasts a day
FOLLOWUPS_PER_SITTING, FOLLOWUPS_KEEP_DAYS, FOLLOWUPS_DELAY_MINUTES = 10, 21, 10      # file-only review.followups.*
DROP_REASONS = ("not_needed", "someone_else", "no_time", "decided_against", "not_real")       # task_answers.answer, kind dropped
DROP_LABELS = {"not_needed": "not needed any more", "someone_else": "someone else did it", "no_time": "no time for it",
               "decided_against": "decided against it", "not_real": "it wasn't a real task", "unsure": "not sure"}
NOT_ASKED_CLOSERS = ("merge", "undo")   # a close made by a merge or an undo is no finished piece of work, so no question


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def working_day(cfg) -> tuple[int, int, int]:
    """(lo, hi, week_days): a working day in minutes, short to long, and the days of a working week. A value that is not
    usable (not two whole minutes from 60 to 1440 with lo <= hi; not a whole number of days from 1 to 7) is the default."""
    lo, hi = DAY_MINUTES
    dm = C.get(cfg, "stats.time.day_minutes", None) if isinstance(cfg, dict) else None
    if isinstance(dm, (list, tuple)) and len(dm) == 2 and all(_int(x) for x in dm) and 60 <= dm[0] <= dm[1] <= 1440:
        lo, hi = dm
    wd = C.get(cfg, "stats.time.week_days", None) if isinstance(cfg, dict) else None
    w = wd if _int(wd) and 1 <= wd <= 7 else WEEK_DAYS
    return lo, hi, w


def time_bounds(cfg) -> dict[str, tuple[int, int]]:
    """Every answer's interval in minutes, from the owner's working day (spec 4.5.2)."""
    lo, hi, w = working_day(cfg)
    b = {"under_30": (5, 30), "hour": (30, 120), "few_hours": (120, 0.75 * hi), "day": (0.75 * lo, 1.5 * hi),
         "few_days": (1.5 * lo, w * hi), "week_plus": (w * lo, 3 * w * hi)}
    return {k: (round(a), round(z)) for k, (a, z) in b.items()}


def time_draw(task_id: int, share: float) -> bool:
    """The fixed draw: whether this task is among the share asked (one small task in four at 0.25). Same answer every time."""
    n = int.from_bytes(hashlib.sha256(f"took:{task_id}".encode()).digest()[:4], "big")
    return n < share * 2 ** 32


def _ask_sizes(cfg) -> tuple:
    v = C.get(cfg, "stats.time.ask_sizes", None) if isinstance(cfg, dict) else None
    if isinstance(v, (list, tuple)) and v and all(isinstance(x, str) for x in v):
        return tuple(v)
    return ASK_SIZES


def _share(cfg) -> float:
    v = C.get(cfg, "stats.time.sample_small", None) if isinstance(cfg, dict) else None
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1 else SAMPLE_SMALL


def took_eligible(task: dict, cfg: dict, *, has_steps: bool, canvas_zero: bool) -> bool:
    """Whether a finished task is asked how long it took: done, not closed by a merge or an undo, no steps of its own and
    not a Canvas item that went in with nothing, and a large or medium one always, a small, tiny or unsized one by the draw."""
    if task.get("status") != "done" or task.get("closed_by") in NOT_ASKED_CLOSERS or has_steps or canvas_zero:
        return False
    if task.get("effort") in _ask_sizes(cfg):
        return True
    return time_draw(task["id"], _share(cfg))


def dropped_eligible(task: dict, cfg: dict) -> bool:
    """Whether a dropped task is asked why: dropped (not faded or lapsed), large or medium, not closed by a merge or an undo."""
    return (task.get("status") == "dropped" and task.get("closed_by") not in NOT_ASKED_CLOSERS
            and task.get("effort") in _ask_sizes(cfg))
