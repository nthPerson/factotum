"""One set of definitions every surface reads: the owner's day, overdue and slipped, what a view leaves out, the effort
minutes, a task's reason codes and the sort orders. Pure: no connection, no file or network, and no clock but the one
in `today(cfg)`. Lifecycle and reminders are imported where used (they import a good deal)."""
from __future__ import annotations

import hashlib
import math
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Callable
from zoneinfo import ZoneInfo

from . import config as C, dates as _dates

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
        "planned": lambda t: (t.get("planned") or "", ds(t), t["id"]),       # oldest plan first
    }


# With no zone: a due with an offset sorts by its written clock. Kept for the tests of dates and times with no offset; a
# list the owner sees or hears is ordered with `orders(cfg)`, never with this table.
ORDERS: dict[str, Callable[[dict], tuple]] = orders(None)


# The screen's groups (Today's and Timeline's sections) as data, in drawing order. "members" names a rule
# `views.screen_lists` applies; "order" is a key of ORDERS, except "urgent", which is ORDERS[URGENT_ORDER] read at call
# time (a module attribute), so one assignment, or a monkeypatch, switches S2 everywhere. "planned_today" and
# "planned_earlier" (the planned day, stage 1, design 2026-11-28 §5.4) are `plans.group_of`'s: a row under Overdue or Due
# today is not repeated there, and a Later row is in neither (Today leaves Later rows out).
GROUPS = (
    {"key": "today:overdue", "tab": "today", "title": "Overdue · hard deadlines", "cls": "crit", "members": "overdue", "order": "urgent"},
    {"key": "today:today", "tab": "today", "title": "Due today", "cls": "warn", "members": "today", "order": "urgent"},
    {"key": "today:planned", "tab": "today", "title": "Planned today", "cls": "", "members": "planned_today", "order": "important"},
    {"key": "today:planned_earlier", "tab": "today", "title": "Planned earlier", "cls": "", "members": "planned_earlier", "order": "planned"},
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
STATS_VERSION = 4                       # bumped when a definition the stats read changes meaning; the snapshot records it (2: stage 1s; 3: "checked" only once a size used has five answers; 4: the effort estimate pools by size within a kind)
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
FOLLOWUPS_TAG_SHARE, FOLLOWUPS_TAG_PER_WEEK = 2, 6     # file-only review.followups.tag_share / .tag_per_week (0 = none), stage 1t
TAG_PROVEN, TAG_NEWEST, TAG_RIGHT = 5, 20, 0.8          # a tag is proven at 5 counted answers; weak under 80 % right in the newest 20 (§4.8.12, §11.4's bar)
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


def time_option_facts(cfg) -> dict[str, dict]:
    """What a time follow-up's spoken option carries for the matcher's reader of a spoken length (2026-11-27): for each
    answer, `minutes` [lo, hi] (`time_bounds`, the bounds an Apply stores), `day_minutes` (a day said, "two days", as the
    geometric middle of the working day) and `week_days`. Pure."""
    lo, hi, w = working_day(cfg)
    day = round((lo * hi) ** 0.5)
    return {k: {"minutes": [a, z], "day_minutes": day, "week_days": w} for k, (a, z) in time_bounds(cfg).items()}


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


# ---- task stats, stage 1s: the rules every figure of the Stats tab rests on (design §4.1 to §4.7) --------------------------
# Pure, as the rest of this file: facts that need the database (which batches touched a task, its Canvas state, its links)
# are read by the engine and passed in. Values of `changes` rows are passed DECODED (the JSON `old` / `new` as Python values).
# "ntfy" stays: the source a notification's Done / Snooze writes (reminders.SOURCE), on old rows and new, since ntfy was removed.
OWNER_BATCHES = ("ui", "review", "command", "chat", "ntfy")      # design §4.1
VIA_CLAUDE = ("connector", "skill")
SOURCE_GROUPS = {"Plaud": "recording", "Canvas": "canvas", "Email": "mail", "Mail": "mail", "Manual": "hand", "Chat": "chat",
                 "Claude": "claude", "Assistant": "claude", "Calendar": "calendar", "Planner": "planner"}   # anything else: itself, lower case
LEARNED_GROUPS = ("recording", "hand", "chat", "claude")         # "Learned on" is the creation day for these
TAKING_ON = ("created", "top_rank", "due", "hard", "last_reviewed_at", "reminder", "longterm")
OWNER_ACTS = TAKING_ON + ("snoozed_until", "name", "context", "effort", "counterpart", "waiting_on", "link", "thread")
OUTSIDE_SOURCES = ("Canvas",)                                     # file-only stats.outside_sources
WEEK_STARTS = "monday"                                            # file-only stats.week_starts
MIN_ANSWERS = {"private": 5, "resume": 10, "resume_total": 30}    # file-only stats.time.min_answers
POOL_K = 3                                                        # file-only stats.time.pool_k
SPANS: list = []                                                  # file-only stats.spans: the owner's named spans (stats by voice)
OWNER_CLOSERS = OWNER_BATCHES + VIA_CLAUDE                        # a close by his own hand (closed_by defaults to the batch source)
LIFECYCLE_CLOSER = "automation"
PERIODS = ("this_week", "last_week", "this_month", "last_month", "last_12_months", "all", "custom")
OUTCOMES = ("on_time", "within_day", "late", "missed", "aside", "dropped_after", "lapsed",
            "done_day_unknown", "done_how_unknown", "dropped_day_unknown", "open_ahead", "open_overdue")
RESOLVED = ("on_time", "within_day", "late", "missed", "aside", "dropped_after", "lapsed")
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MODEL_STAGERS = ("assistant", "connector", "skill")               # a `cause.staged_by` origin that means a model worded some of it


def owner_day(stamp, cfg) -> date | None:
    """The owner's day of an instant: converted to `owner_zone(cfg)` (UTC when there is none, as `today` reads it), then its
    date. Takes `YYYY-MM-DDTHH:MM:SSZ`, one with an offset, and a naive one (read as UTC); a date alone is that date; a
    datetime is taken as it is (naive: UTC). Anything else is None. Never compares text; never raises."""
    if isinstance(stamp, datetime):
        at = stamp
    elif isinstance(stamp, str) and stamp.strip():
        s = stamp.strip()
        try:
            if len(s) == 10:
                return date.fromisoformat(s)
            at = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except (ValueError, OverflowError):
            return None
    else:
        return None
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    try:
        return at.astimezone(owner_zone(cfg) or timezone.utc).date()
    except (ValueError, OverflowError):
        return None


def source_group(source) -> str:
    """A task's source as a group (§4.1): one table; anything else is itself in lower case ("" for none)."""
    s = source.strip() if isinstance(source, str) else ""
    return SOURCE_GROUPS.get(s, s.lower())


def owner_batch(source, cause: dict | None) -> tuple[bool, bool]:
    """(his, via a model) for a batch (§4.1 "Owner batch"): his when its source is an owner batch or a Claude conversation he
    was in; via a model for those (`connector`, `skill`) and for one of his whose `cause.staged_by` names a model's origin,
    whose `cause.applied_by` is one (a Review Apply carried out through the Claude app), or whose cause names a card.
    Never his: planner, plaud, canvas, ripple, automation, tagging, anything else."""
    if source in VIA_CLAUDE:
        return True, True
    if source not in OWNER_BATCHES:
        return False, False
    c = cause if isinstance(cause, dict) else {}
    staged = c.get("staged_by")
    via = ((isinstance(staged, dict) and any(k in staged for k in MODEL_STAGERS)) or c.get("applied_by") in MODEL_STAGERS
           or c.get("card") is not None)
    return True, bool(via)


def by_voice(cause: dict | None) -> bool:
    """An owner batch said aloud: its cause has `applied_by: "said"` or `by: "said"` (§4.1). Read from the cause only."""
    return isinstance(cause, dict) and (cause.get("applied_by") == "said" or cause.get("by") == "said")


# "ntfy" is reminders.SOURCE, kept after ntfy was removed (2026-12-11) so old rows and new read the same.
NOT_TAKING_ON_REMINDER = ("ntfy",)      # a notification's Snooze (the only reminder that source writes) snoozes, it takes nothing on


def taking_on(field, new, *, beside=frozenset(), source=None) -> bool:
    """Whether a change (one of an owner batch, not void: the caller's filter) takes the task on (§4.1): its field in
    TAKING_ON; `top_rank` only to a rank, `hard` and `longterm` only to 1, `due` only to a date; `last_reviewed_at` not
    when the same batch also set `snoozed_until` on the task (a Later writes both: `beside` is the set of the OTHER fields
    that batch changed on that task); `reminder` not from a batch of source `ntfy`. A rename, a note or a Later never is."""
    if field not in TAKING_ON:
        return False
    if field == "top_rank":
        return top_rank({"top_rank": new}) is not None
    if field in ("hard", "longterm"):
        return not isinstance(new, str) and new == 1
    if field == "due":
        return due_day(new, None) is not None
    if field == "last_reviewed_at":
        return "snoozed_until" not in (beside or ())
    if field == "reminder":
        return source not in NOT_TAKING_ON_REMINDER
    return True


def owner_dated(act_days, counted_day) -> bool:
    """Rule (b)'s dating, bounded by the due day as (c) is: True only when at least one of the owner batches' dating acts
    (the owner's days of their changes of `due` or `hard` before any close) is on or before the day of the due that counts;
    with no counted day, False. Its result is `commitment`'s `dated_by_owner`."""
    if counted_day is None:
        return False
    return any(isinstance(a, date) and not isinstance(a, datetime) and a <= counted_day for a in (act_days or ()))


def _key_of(cfg, key):
    return C.get(cfg, key, None) if isinstance(cfg, dict) else None


def outside_sources(cfg) -> tuple[str, ...]:
    """The file-only `stats.outside_sources`: a list of source names (an empty list means none); anything else the default."""
    v = _key_of(cfg, "stats.outside_sources")
    if isinstance(v, (list, tuple)) and all(isinstance(x, str) and x.strip() for x in v):
        return tuple(x.strip() for x in v)
    return OUTSIDE_SOURCES


def week_start(cfg) -> int:
    """0 Monday .. 6 Sunday, from the file-only `stats.week_starts`; anything else is Monday."""
    v = _key_of(cfg, "stats.week_starts")
    v = v.strip().lower() if isinstance(v, str) else ""
    return WEEKDAYS.index(v) if v in WEEKDAYS else WEEKDAYS.index(WEEK_STARTS)


def min_answers(cfg) -> dict[str, int]:
    """The file-only `stats.time.min_answers`, each of its three floors a whole number from 1 to 1000, else its default."""
    v = _key_of(cfg, "stats.time.min_answers")
    v = v if isinstance(v, dict) else {}
    return {k: (v[k] if _int(v.get(k)) and 1 <= v[k] <= 1000 else dflt) for k, dflt in MIN_ANSWERS.items()}


def pool_k(cfg) -> int:
    """The file-only `stats.time.pool_k`: pretend answers a cell is pooled toward its parent with, 0 to 100, else 3."""
    v = _key_of(cfg, "stats.time.pool_k")
    return v if _int(v) and 0 <= v <= 100 else POOL_K


def _span_day(v) -> date | None:
    if isinstance(v, datetime):
        return None
    if isinstance(v, date):
        return v
    if isinstance(v, str) and len(v.strip()) == 10:
        try:
            return date.fromisoformat(v.strip())
        except ValueError:
            return None
    return None


def named_spans(cfg) -> tuple:
    """The file-only `stats.spans` as `dates.NamedSpan`s: each entry {name, heard_as: [..], start: YYYY-MM-DD, end: YYYY-MM-DD}
    gives (its keys, start, end), the keys being the name and each heard_as as `dates.span_key` reads them. An entry that is not
    a mapping, whose name has no letter, whose day is not a day or whose start is after its end is skipped; a key two entries
    share is dropped from both (it names neither), and an entry left with no key is skipped."""
    v = _key_of(cfg, "stats.spans")
    entries = []
    for e in v if isinstance(v, list) else []:
        if not isinstance(e, dict) or not isinstance(e.get("name"), str) or not any(c.isalpha() for c in e["name"]):
            continue
        heard = e.get("heard_as", [])
        if heard is None:
            heard = []
        if not isinstance(heard, list):
            continue
        start, end = _span_day(e.get("start")), _span_day(e.get("end"))
        if start is None or end is None or start > end:
            continue
        keys = {_dates.span_key(e["name"])} | {_dates.span_key(h) for h in heard if isinstance(h, str) and any(c.isalpha() for c in h)}
        entries.append(({k for k in keys if k}, start, end))
    seen: dict[str, int] = {}
    for keys, _, _ in entries:
        for k in keys:
            seen[k] = seen.get(k, 0) + 1
    out = []
    for keys, start, end in entries:
        own = frozenset(k for k in keys if seen[k] == 1)
        if own:
            out.append((own, start, end))
    return tuple(out)


def period_range(period: str, today: date, cfg, frm: date | None = None, to: date | None = None) -> tuple[date | None, date]:
    """A period as a closed range of the owner's days (§4.7). This week: the week's first day (`week_start`) to today; last
    week: the seven days before it; this month: the 1st to today; last month: the whole calendar month; the last 12 months:
    365 days ending today; all time: (None, today); custom: `frm` to `to` (no `to`: today; no `frm`: from the start),
    swapped if reversed, `to` cut at today (and `frm` with it when it lies after). An unknown id is this month."""
    week0 = today - timedelta(days=(today.weekday() - week_start(cfg)) % 7)
    if period == "this_week":
        return week0, today
    if period == "last_week":
        return week0 - timedelta(days=7), week0 - timedelta(days=1)
    if period == "last_month":
        end = today.replace(day=1) - timedelta(days=1)
        return end.replace(day=1), end
    if period == "last_12_months":
        return today - timedelta(days=364), today
    if period == "all":
        return None, today
    if period == "custom":
        a, b = frm, to or today
        if a is not None and a > b:
            a, b = b, a
        b = min(b, today)
        if a is not None and a > b:
            a = b
        return a, b
    return today.replace(day=1), today


def before_range(frm: date | None, to: date) -> tuple[date, date] | None:
    """The period before: the same length, ending the day before `frm`. None for all time, and None when the period before
    cannot be a date (it would start before the year 1)."""
    if frm is None:
        return None
    try:
        end = frm - timedelta(days=1)
        return end - timedelta(days=(to - frm).days), end
    except OverflowError:
        return None


def due_that_counts(row_due, row_hard, due_changes: list[dict], cfg, imported: bool) -> dict:
    """The due a dated commitment is judged on (§4.3). `due_changes`: the task's non-void `due` and `hard` changes in time
    order, each {"at": instant, "field": "due" | "hard", "old", "new"} (values decoded). Start from the `old` of the first
    change of each field, else the row's value; walk them: a change made on or before the current due's day (the owner's
    day of `at` against `due_day(current)`) replaces it, and a move to another day counts in `moved_ahead`; one made after
    that day replaces nothing and sets `moved_after`, unless the firm flag in force then was not 1 (a soft date that
    passed was no deadline: the change replaces it, counted as neither move). Changes with the same `at` (one batch) are
    each judged on the due and flag in force before that batch. Days are compared, never spellings. A due removed ahead of time
    leaves the task undated (`removed_ahead`); a later date set on an undated task is its due again. A change whose time or
    value cannot be read moves nothing. The firm flag in force comes from the same walk. Imported: the row's values."""
    out = {"day": None, "hard": False, "moved_ahead": 0, "moved_after": False, "removed_ahead": False}
    if imported:
        out.update(day=due_day(row_due, cfg), hard=not isinstance(row_hard, str) and row_hard == 1)
        return out
    ch = [c for c in (due_changes or []) if isinstance(c, dict) and c.get("field") in ("due", "hard")]
    first = {f: next((c for c in ch if c["field"] == f), None) for f in ("due", "hard")}
    cur = due_day(first["due"]["old"], cfg) if first["due"] else due_day(row_due, cfg)
    hard = first["hard"]["old"] if first["hard"] else row_hard
    removed = False
    stamp, cur0, hard0 = object(), cur, hard
    for c in ch:
        at = owner_day(c.get("at"), cfg)
        if at is None:
            continue
        if c.get("at") != stamp:            # one batch's changes share their instant: each is judged on the state before it
            stamp, cur0, hard0 = c.get("at"), cur, hard
        ahead = cur0 is None or at <= cur0
        soft = isinstance(hard0, str) or hard0 != 1      # a soft date that passed was no deadline: a later change replaces it
        if c["field"] == "hard":
            if ahead or soft:
                hard = c.get("new")
            continue
        new = c.get("new")
        gone = new is None or (isinstance(new, str) and not new.strip())
        nd = None if gone else due_day(new, cfg)
        if not gone and nd is None:
            continue
        if nd == cur:
            continue
        if not ahead and not soft:
            out["moved_after"] = True
        elif gone:
            cur, removed = None, ahead
        else:
            if ahead and cur is not None:
                out["moved_ahead"] += 1
            cur, removed = nd, False
    out.update(day=cur, hard=not isinstance(hard, str) and hard == 1, removed_ahead=removed and cur is None)
    return out


def _outside(group, outside) -> bool:
    g = source_group(group)
    return any(source_group(s) == g for s in (outside or ()) if isinstance(s, str))


def commitment(*, group, firm, outside: tuple, made_by_owner, taking_on_before, dated_by_owner: bool = False) -> str | None:
    """A task's class (§4.2). `group`: its source or source group; `firm`: the firm flag in force and a due that counts;
    `outside`: the configured outside sources (`outside_sources(cfg)`); `made_by_owner`: he made it (source Manual, Chat or
    Assistant, or a non-void `created` change in an owner batch); `dated_by_owner`: the result of `owner_dated` (an owner
    batch set its due or its firm flag before any close, on or before the day of the due that counts);
    `taking_on_before`: a taking-on act (`taking_on`) by an owner batch before any close and, for a
    firm date, before the end of the due day that counts. An imported task passes False for all three.
    -> "outside" | "own" | "accepted" | "heard" with a firm date; "undated" | None (no commitment) without one."""
    if firm:
        if _outside(group, outside):
            return "outside"
        if made_by_owner or dated_by_owner:
            return "own"
        return "accepted" if taking_on_before else "heard"
    return "undated" if (taking_on_before or made_by_owner) else None


def _handed_in(state: dict) -> bool:
    return bool(state.get("submitted") or state.get("submitted_seen") or state.get("marked_complete"))


def _by_day(close_day, due_day) -> tuple[str, int | None]:
    if close_day is None:
        return "done_day_unknown", None
    n = (close_day - due_day).days
    return ("on_time", None) if n <= 0 else ("within_day", None) if n == 1 else ("late", n)


def _canvas(state, close_day, due_day, by_hand) -> tuple[str | None, int | None]:
    if by_hand:
        return None, None
    if not isinstance(state, dict):
        return "done_how_unknown", None
    if state.get("excused"):
        return "aside", None
    if _handed_in(state):
        return _by_day(close_day, due_day)
    if state.get("graded"):
        if state.get("zero_unsubmitted") == 1:
            return "missed", None
        if state.get("late"):
            return "late", None
        if close_day is not None and close_day <= due_day:
            return "on_time", None
        return "done_day_unknown", None
    return "done_how_unknown", None


def canvas_outcome(state: dict | None, *, close_day, due_day, by_hand: bool) -> str | None:
    """A finished Canvas item's outcome by the Canvas rules of §4.3, in their order: closed by his own hand: None (judge it
    by its close day); no state kept: done_how_unknown; excused: aside; handed in or ticked off: by its close day; graded
    with nothing handed in: missed when it is an automatic zero, late when Canvas marks it late, on time when the close day
    is on or before the due day, else done_day_unknown. A state that is none of these: done_how_unknown."""
    return _canvas(state, close_day, due_day, by_hand)[0]


def _judge(task, due_day, close_day, today, canvas, by_hand) -> tuple[str | None, int | None]:
    status, closer = task.get("status"), task.get("closed_by")
    if closer in NOT_ASKED_CLOSERS or due_day is None:
        return None, None
    is_canvas = canvas is not None or source_group(task.get("source")) == "canvas"
    if is_canvas and not by_hand and isinstance(canvas, dict) and canvas.get("excused"):
        return "aside", None
    if status == "done":
        if is_canvas and not by_hand:
            return _canvas(canvas, close_day, due_day, by_hand)
        return _by_day(close_day, due_day)
    if status == "dropped":
        if close_day is None:
            return "dropped_day_unknown", None
        return ("aside", None) if close_day <= due_day else ("dropped_after", None)
    if status in ("lapsed", "faded"):
        return ("lapsed", None) if closer == LIFECYCLE_CLOSER else (None, None)
    if status == "open":
        return ("open_overdue" if due_class({"due": due_day.isoformat(), "hard": 1}, today) == "overdue" else "open_ahead"), None
    return None, None


def outcome(task: dict, *, due_day, close_day, today, cfg, canvas: dict | None, by_hand: bool, imported_close_known: bool) -> str | None:
    """A dated commitment's outcome on its final state (§4.3), one of OUTCOMES, or None for what is no outcome: a close by a
    merge or an undo (never a drop: not a counted task), a let-go not made by the lifecycle (the import's sorting), a task
    with no due that counts. `due_day`: the day of the due that counts; `close_day`: its close day, None for none and for a
    changeover close (`close_day`). Days only are compared. A Canvas item (`canvas` its state row, None when none was kept)
    goes by `canvas_outcome` unless he closed it himself (`by_hand`: `closed_by` in OWNER_CLOSERS); excused is set aside
    whatever its status says. `imported_close_known`: an imported close is judged by its recorded day (the design's "in
    both eras"), so it changes nothing today; it is where one branch would go if imported closes are to stay out of the
    on-time figure (the plan's "Open for the lead" 1). `cfg` is kept for that and for a reading of the owner's day."""
    return _judge(task, due_day, close_day, today, canvas, by_hand)[0]


def days_late(task: dict, *, due_day, close_day, today, cfg, canvas: dict | None, by_hand: bool, imported_close_known: bool) -> int | None:
    """How many days late a `late` outcome is (the close day less the due day), None for any other outcome and for a Canvas
    item graded with no hand-in that Canvas marks late (its day is the grader's: late, days unknown). Same arguments as
    `outcome`."""
    o, n = _judge(task, due_day, close_day, today, canvas, by_hand)
    return n if o == "late" else None


def finished(task: dict, canvas: dict | None, *, by_hand: bool = False) -> bool:
    """Finished work (§4.1), agreeing with `outcome`: done, and, unless he closed it by his own hand (`by_hand`, as for
    `outcome`), not a Canvas item Canvas excused (set aside, not done) nor an automatic zero (`zero_unsubmitted` 1 with
    nothing handed in). Whether it is a counted task is the caller's."""
    if task.get("status") != "done":
        return False
    if by_hand or not isinstance(canvas, dict):
        return True
    return not (canvas.get("excused") or (canvas.get("zero_unsubmitted") == 1 and not _handed_in(canvas)))


def changeover(task: dict, cfg, *, imported: bool, history_start: date | None) -> bool:
    """A changeover close (§4.1): an imported task closed on the history start day or the day after."""
    day = owner_day(task.get("completed_at"), cfg)
    return bool(imported and history_start and day and history_start <= day <= history_start + timedelta(days=1))


def close_day(task: dict, cfg, *, imported: bool, history_start: date | None) -> date | None:
    """A closed task's close day (`completed_at`, a day), None when it has none and, for every purpose, for a changeover
    close."""
    if changeover(task, cfg, imported=imported, history_start=history_start):
        return None
    return owner_day(task.get("completed_at"), cfg)


def learned_on(task: dict, cfg, *, created_by_owner: bool) -> date | None:
    """The owner's day he can be said to have learned of the task (§4.1): its creation day for the groups in LEARNED_GROUPS
    and for a task an owner batch created; else unknown (a system's creation time is not his)."""
    if source_group(task.get("source")) in LEARNED_GROUPS or created_by_owner:
        return owner_day(task.get("created_at"), cfg)
    return None


def elapsed_days(start: date | None, close_day: date | None) -> int | None:
    """Calendar days from `start` to the close day (§4.5.5), never negative; None when either is unknown."""
    if start is None or close_day is None:
        return None
    return max(0, (close_day - start).days)


def start_interval(size, cfg) -> tuple[int, int] | None:
    """The answer interval (`time_bounds`, first in TIME_BUCKETS order) that holds the size's starting minutes
    (`effort_minutes`); L, which has none, and an unknown size: None."""
    m = effort_minutes(cfg).get(size) if isinstance(size, str) else None
    if m is None:
        return None
    bounds = time_bounds(cfg)
    for b in TIME_BUCKETS:
        lo, hi = bounds[b]
        if lo <= m <= hi:
            return lo, hi
    return None


def pooled(answers: list[tuple[int, int]], parent: tuple[int, int] | None, k: int) -> tuple[int, int] | None:
    """A cell's estimate (§4.5.2): its answers pooled toward the parent's interval with `k` pretend answers, in log
    minutes, the lower and upper bounds apart: exp((sum ln a + k ln parent) / (n + k)), rounded to whole minutes. With no
    parent (L) the answers alone; with neither, None. Whether a cell has enough answers to be shown is the caller's."""
    k = k if _int(k) and k > 0 and parent is not None else 0
    n = len(answers or [])
    if n + k == 0:
        return None

    def mean(i: int) -> int:
        total = sum(math.log(max(1, a[i])) for a in answers) + (k * math.log(max(1, parent[i])) if k else 0.0)
        return round(math.exp(total / (n + k)))

    return mean(0), mean(1)


def round_hours(h: float) -> int:
    """An hour figure as said: to the nearest 10 under 100, to the nearest 50 from 100 (halves up)."""
    step = 10 if h < 100 else 50
    return int(math.floor(h / step + 0.5)) * step


def origin(task: dict, links: list[dict]) -> str:
    """Where a task came from, to keep one author's tasks together (§4.1): its first `plaud_note` link
    ("plaud_note:<ref>"), else its first `mail_thread` ("mail_thread:<ref>"), else a Canvas item's course, the project its
    course maps to ("canvas:<project>"), else the task itself ("t<id>"). `links` in the order they were made."""
    for kind in ("plaud_note", "mail_thread"):
        ref = next((l.get("ref") for l in (links or []) if isinstance(l, dict) and l.get("kind") == kind and l.get("ref")), None)
        if ref:
            return f"{kind}:{ref}"
    if source_group(task.get("source")) == "canvas" and task.get("project"):
        return f"canvas:{task['project']}"
    return f"t{task.get('id')}"
