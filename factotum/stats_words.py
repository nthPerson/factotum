"""Task stats 1s, Task 3: the sentences of the Stats tab and of the voice. Pure: it takes what `stats.compute` returned and
fixed templates (`spoken.TEMPLATES`, keys `st_…`) and gives strings. It never computes a figure beyond what a template's
slot needs (a base is always said, an unknown is said as unknown, the two follow-through classes are never in one number).
Digits on the page and in the command (`say=False`), number words aloud (`say=True`: `spoken.view_count`, `dates.ordinal_words`)."""
import re
from datetime import date, timedelta

from . import dates, definitions as D, spoken

T = spoken.TEMPLATES
FLOOR = 10                          # a rate only over this many resolved: the engine's `stats.FLOOR`, which it pins in a test
MAX_WORDS = 60                      # aloud, at most this many words
TAG_FIGURES = ("kinds", "skills", "signals")
TAG_SPLITS = ("type", "skill", "signal")
TAG_LIST = {"kinds": "type", "skills": "skill", "signals": "signal"}     # the tag list each tag figure needs set (1b)
SPLIT_FIGURES = {"flow": "flow", "finished": "flow", "follow_through": "follow", "went_past": "follow", "effort": "where",
                 "turnaround": "days"}
FIGURE_PANELS = {"flow": "flow", "finished": "flow", "follow_through": "follow", "went_past": "follow", "effort": "where",
                 "meetings": "where", "kinds": "kinds", "skills": "kinds", "signals": "signals", "goals": "multi",
                 "sources": "sources", "turnaround": "days", "reviews": "rhythm", "people": "people", "estimates": "estimates",
                 "proposed": "claude"}
# task stats 1b: the names of the signals counted from the record (§4.6), of a tag list set and empty, and of a list never set
# (words of the page and the voice; the forbidden-words test reads them). A configured key's name is the owner's (`tag_names`).
SIGNAL_WORDS = {"c_outside": "Outside deadline", "c_own": "Your own commitment", "c_waiting": "Someone was waiting",
                "c_step": "A step toward a goal", "c_by_hand": "Captured by hand", "c_delivered": "Delivered",
                "c_short": "On short notice"}
TAG_NONE = {"type": "No kind", "skill": "No skill", "signal": "No signal"}
UNTAGGED = "Not tagged yet"
SIZE_ORDER = ("XS", "S", "M", "L", "none")
# the lead-in words of a source group and of an unsized row (words of the page, not of the templates; the forbidden-words test reads them)
SOURCE_WORDS = {"hand": "By hand", "recording": "Recordings", "canvas": "Canvas", "mail": "Mail", "chat": "Chat", "claude": "Claude",
                "calendar": "Calendar", "planner": "Planner"}
NONE_WORD = "No size"
NO_PROJECT = "No project"
# stats by voice (1v): a span as a noun, for "{a}, against {b}." (words of the voice; the forbidden-words test reads them)
SPAN_WORDS = {"this_week": "this week", "last_week": "last week", "today": "today", "yesterday": "yesterday", "this_year": "this year",
              "all": "all time", "last_12_months": "the last twelve months"}
COMPARE_FIGURES = ("flow", "finished", "follow_through")          # the figures a comparison is said for (R8: totals the engine gives)
PROJECT_FIGURES = ("flow", "finished", "follow_through", "went_past", "turnaround")
SLOT = re.compile(r"\{(\w+)\}")
SEP = re.compile(r"(, and | and |, )(?=\{)")


# ---- small words ------------------------------------------------------------------------------------------------------------

def num(n, say: bool) -> str:
    """A count: digits on the page and the command, `spoken.view_count` aloud."""
    n = int(n)
    return spoken.view_count(n) if say else str(n)


def _id(n, say: bool) -> str:
    """A task's number: digits, or as it is said aloud ("four seventy-seven")."""
    return spoken.number_words(int(n)) if say else str(int(n))


def _clock(h: int, say: bool) -> str:
    """An hour of the day: "12 PM" on the page, "noon" or "one PM" aloud."""
    h = int(h) % 24
    if say:
        return {0: "midnight", 12: "noon"}.get(h) or f"{spoken.count_words(h % 12)} {'AM' if h < 12 else 'PM'}"
    return f"{h % 12 or 12} {'AM' if h < 12 else 'PM'}"


def _decimal(h, say: bool) -> str:
    """A figure with one decimal as the engine gave it ("1.5", aloud "one point five"); a whole one as a count."""
    h = round(float(h), 1)
    if h == int(h):
        return num(int(h), say)
    whole, frac = f"{h:.1f}".split(".")
    return f"{spoken.view_count(int(whole))} point {spoken.count_words(int(frac))}" if say else f"{whole}.{frac}"


def _date(v) -> date | None:
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        return None


def day(d, today: date, say: bool) -> str:
    """A day: "1 November 2026" written; aloud "November first" (the year only when it is not today's year)."""
    d = _date(d)
    if d is None:
        return ""
    if not say:
        return f"{d.day} {dates.MONTH_NAMES[d.month - 1]} {d.year}"
    return f"{dates.MONTH_NAMES[d.month - 1]} {dates.ordinal_words(d.day)}" + (f", {d.year}" if d.year != today.year else "")


def _label(bucket, say: bool) -> str:
    """An answer's words from `definitions.TIME_LABELS`: in quotation marks on the page, bare aloud."""
    words = (T.get(f"o_{bucket}") if say else None) or D.TIME_LABELS.get(bucket, str(bucket))
    return words if say else f"“{words}”"


def _name(key, say: bool = False) -> str:
    """A configured name (a project, an area) as a word: cleaned as any other text, never carrying meaning through marks."""
    k = str(key if key is not None else "")
    if k in ("", "(none)"):
        return NO_PROJECT
    s = spoken.flat(k.replace("“", " ").replace("”", " ").replace('"', " "), words=6)
    s = s.rstrip(".") or NO_PROJECT
    return re.sub(r"\d+", lambda m: spoken.number_words(int(m.group())), s) if say else s


def _tag_name(names: dict, lst: str, key, say: bool = False, counted: bool = False) -> str:
    """A tag key as a word (1b): "(none)" and "(untagged)" in Factotum's words, a counted signal by SIGNAL_WORDS, else the
    owner's configured name (`tag_names`), cleaned as any configured name is."""
    k = str(key if key is not None else "")
    if k == "(none)":
        return TAG_NONE[lst]
    if k == "(untagged)":
        return UNTAGGED
    if counted:
        return SIGNAL_WORDS.get(k, k)
    n = (names or {}).get(k) or k
    s = spoken.flat(str(n).replace("“", " ").replace("”", " ").replace('"', " "), words=6).rstrip(".") or k
    return re.sub(r"\d+", lambda m: spoken.number_words(int(m.group())), s) if say else s


def _labeler(result: dict):
    """How a split row's key is named: by the tag list's names when the result is split by a tag list that is set (the engine
    split it), else as a configured project or area (`_name`)."""
    split = (result.get("params") or {}).get("split")
    if split in TAG_SPLITS and (result.get("tags_set") or {}).get(split):
        names = (result.get("tag_names") or {}).get(split) or {}
        return lambda k, say=False: _tag_name(names, split, k, say)
    return _name


def _up(s: str) -> str:
    return s[:1].upper() + s[1:]


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _slots(slots: dict, say: bool) -> dict:
    today = slots.get("today")
    out = {}
    for k, v in slots.items():
        if k == "today":
            continue
        if isinstance(v, date):
            out[k] = day(v, today or v, say)
        elif isinstance(v, bool):
            out[k] = str(v)
        elif isinstance(v, int):
            out[k] = _id(v, say) if k == "id" else num(v, say)
        else:
            out[k] = v
    return out


SINGULAR = {"tasks": "task", "dates": "date", "answers": "answer", "sessions": "session", "sittings": "sitting", "days": "day",
            "hours": "hour", "recordings": "recording", "people": "person", "steps": "step", "closes": "close", "items": "item",
            "goals": "goal", "commitments": "commitment", "questions": "question", "lookups": "lookup", "cards": "card",
            "Applies": "Apply", "actions": "action", "weeks": "week", "hand-offs": "hand-off"}
VERBS = {"were": "was", "are": "is"}
SLOT_NOUN = re.compile(r"\{(\w+)\}((?: [^\s{}.,]+){0,2}?) (" + "|".join(SINGULAR) + r")\b( were| are)?")
SLOT_VERB = re.compile(r"\{(\w+)\} (were|are)\b")


def _one(v) -> bool:
    return (isinstance(v, int) and not isinstance(v, bool) and v == 1) or v in ("1", "one")


def _singular(tpl: str, slots: dict) -> str:
    """The template with a plural noun written singular where its own slot (up to two words before it) is exactly one, and a
    "were" or "are" after it, or directly after the slot, made "was" or "is". Decided from the template's text, never from the sentence."""
    def noun(m):
        if not _one(slots.get(m.group(1))):
            return m.group(0)
        verb = m.group(4)
        return "{%s}%s %s%s" % (m.group(1), m.group(2), SINGULAR[m.group(3)], " " + VERBS[verb.strip()] if verb else "")

    def verb(m):
        return "{%s} %s" % (m.group(1), VERBS[m.group(2)]) if _one(slots.get(m.group(1))) else m.group(0)
    return SLOT_VERB.sub(verb, SLOT_NOUN.sub(noun, tpl))


def fill(key: str, say: bool, **slots) -> str:
    """`spoken.TEMPLATES[key]` with numbers through `num` (an `id` as a task's number) and days through `day` (a `today` slot
    is the day the words are said from); a string slot is put in as it is."""
    return _up(_singular(T[key], slots).format(**_slots(slots, say)))


def parts(key: str, say: bool, **slots) -> str:
    """A template made of parts ("{late} late, {missed} missed, …"): the parts whose count is zero are left out, the words
    before the first part stay, and "" when every part is zero."""
    tpl = T[key]
    i = tpl.index("{")
    head, body = tpl[:i], tpl[i:].rstrip(".")
    pieces = SEP.split(body)
    segs, seps = pieces[0::2], pieces[1::2]
    final = seps[-1] if seps else ", "
    vals = _slots(slots, say)
    kept = []
    for seg in segs:
        names = SLOT.findall(seg)
        if all(slots.get(n) in (0, None) for n in names):
            continue
        kept.append(_singular(seg, slots).format(**vals))
    if not kept:
        return ""
    body = kept[0] if len(kept) == 1 else ", ".join(kept[:-1]) + final + kept[-1]
    return _up(head + body + ".")


# ---- the span and the era ---------------------------------------------------------------------------------------------------

def _span(result: dict, today: date, say: bool) -> str:
    rng, cov, par = result["range"], result["coverage"], result["params"]
    frm, to = _date(rng["from"]), _date(rng["to"])
    if par["period"] == "all":
        return fill("st_span_all", say, **{"from": _date(cov["from"]) or frm, "today": today})
    if frm is not None and frm == to:
        return fill("st_span_one", say, day=frm, today=today)
    return fill("st_span", say, **{"from": frm, "to": to, "today": today})


def _month_word(d: date, today: date) -> str:
    """A month's name, with its year in digits when it is not today's year ("October", "October 2025")."""
    return dates.MONTH_NAMES[d.month - 1] + (f" {d.year}" if d.year != today.year else "")


def _whole_month(frm: date, to: date) -> bool:
    return frm.day == 1 and (frm.year, frm.month) == (to.year, to.month) and (to + timedelta(days=1)).day == 1


def _whole_year(frm: date, to: date) -> bool:
    return (frm.month, frm.day, to.month, to.day) == (1, 1, 12, 31) and frm.year == to.year


def said_span(result: dict, today: date) -> str:
    """The span aloud, in Factotum's words, from the resolved dates (the engine's `range`; a clamped custom `from` is the day
    used): the first that applies of all time, one day, this month so far, this year so far, a whole month, a whole year, since a
    day under a week back, since a day, last week, else "{from} to {to}.". The page and `request` keep `_span`'s words."""
    rng, par = result["range"], result["params"]
    frm, to = _date(rng["from"]), _date(rng["to"])
    if par["period"] == "all" or frm is None or to is None:
        return _span(result, today, True)
    if frm == to:
        if frm == today:
            return T["st_v_today"]
        if frm == today - timedelta(days=1):
            return T["st_v_yesterday"]
        return fill("st_span_one", True, day=frm, today=today)
    if to == today and frm == today.replace(day=1):
        return T["st_v_month_so_far"]
    if to == today and frm == date(today.year, 1, 1):
        return T["st_v_year_so_far"]
    if _whole_month(frm, to):
        return fill("st_v_month", True, month=_month_word(frm, today))
    if _whole_year(frm, to):
        return fill("st_v_year", True, year=str(frm.year))
    if to == today and (today - frm).days < 7:
        return fill("st_v_since", True, weekday=dates.DAY_NAMES[frm.weekday()])
    if to == today:
        return fill("st_v_since_day", True, day=frm, today=today)
    if par["period"] == "last_week":
        return fill("st_v_last_week", True, **{"from": frm, "to": to, "today": today})
    return fill("st_span", True, **{"from": frm, "to": to, "today": today})


def span_name(frm: date | None, to: date, today: date, *, period: str | None = None, week_start: int | None = None) -> str:
    """A span as a noun, for "{a}, against {b}.": all time, the last twelve months, this week and last week first (SPAN_WORDS; a
    week known by `period`, or by its days when `week_start` is given), then a whole month or this month so far as the month's
    name, then today, yesterday and this year (SPAN_WORDS); a whole year is the year; else "{from} to {to}" as `day` says them."""
    frm, to = _date(frm) if frm is not None else None, _date(to)
    if frm is None or period == "all":
        return SPAN_WORDS["all"]
    week0 = today - timedelta(days=(today.weekday() - week_start) % 7) if isinstance(week_start, int) else None
    if period == "last_12_months":
        return SPAN_WORDS["last_12_months"]
    if period == "this_week" or (week0 is not None and (frm, to) == (week0, today)):
        return SPAN_WORDS["this_week"]
    if period == "last_week" or (week0 is not None and (frm, to) == (week0 - timedelta(days=7), week0 - timedelta(days=1))):
        return SPAN_WORDS["last_week"]
    if _whole_month(frm, to) or (to == today and frm == today.replace(day=1)):
        return _month_word(frm, today)
    if frm == to == today:
        return SPAN_WORDS["today"]
    if frm == to == today - timedelta(days=1):
        return SPAN_WORDS["yesterday"]
    if to == today and frm == date(today.year, 1, 1):
        return SPAN_WORDS["this_year"]
    if _whole_year(frm, to):
        return str(frm.year)
    return f"{day(frm, today, True)} to {day(to, today, True)}"


def _before(result: dict, today: date, say: bool) -> str:
    b = result["range"].get("before")
    if not b:
        return ""
    f, t = _date(b[0]), _date(b[1])
    return fill("st_span_before", say, n=(t - f).days + 1, **{"from": f, "to": t, "today": today})


def _era(result: dict, today: date, say: bool) -> str:
    cov = result["coverage"]
    since, to = _date(cov.get("history_since")), _date(result["range"]["to"])
    if not cov.get("imported") or since is None:
        return ""
    if to is not None and to < since:
        return fill("st_history_none", say, day=since, today=today)
    return fill("st_history", say, day=since, today=today)


def _begins_before(result: dict, since: date) -> bool:
    """The span begins before the history's first day (all time always does)."""
    frm = _date(result["range"].get("from"))
    return result["params"].get("period") == "all" or frm is None or frm < since


def _era_said(result: dict, today: date) -> str:
    """The era line aloud (stats by voice, 1v fix pass): said only when the span begins before the history's first day (or is
    all time); a span wholly inside the history says no note. The page and `request` keep `_era`'s."""
    since = _date(result["coverage"].get("history_since"))
    if since is None or not _begins_before(result, since):
        return ""
    return _era(result, today, True)


def _era_vs(a: dict, b: dict, today: date) -> str:
    """The era line of a comparison aloud: "All of it imported" only when BOTH spans end before the history's first day;
    "History since …" when one of them (or both) begins before it; no note when neither does."""
    cov = a["coverage"]
    since = _date(cov.get("history_since"))
    if not cov.get("imported") or since is None:
        return ""
    ends = [_date(r["range"].get("to")) for r in (a, b)]
    if all(t is not None and t < since for t in ends):
        return fill("st_history_none", True, day=since, today=today)
    if _begins_before(a, since) or _begins_before(b, since):
        return fill("st_history", True, day=since, today=today)
    return ""


def request(result: dict, today: date, say: bool = False) -> str:
    """The period in words (and the period before when compared), then the era line."""
    return " ".join(s for s in (_span(result, today, say), _before(result, today, say), _era(result, today, say)) if s)


def _none(result: dict, panel: dict, name: str, today: date, say: bool) -> str | None:
    """"Not enough records yet." where the record does not cover the period: a lived panel whose period ends before its `since`,
    and Estimates before the first answer. A tag panel no task's list is set for: "… once your tasks are tagged." (1b)."""
    if name in ("kinds", "signals") and "tags_missing" in (panel.get("notes") or []):
        return T["st_tags_later"]
    if name == "estimates":
        if not panel.get("answers"):
            return T["st_none_answers"]
        return None
    if panel.get("era") != "lived":
        return None
    since, to = _date(panel.get("since")), _date(result["range"]["to"])
    if since is None:
        since = _date(result["coverage"].get("history_since")) or today
        return fill("st_none", say, day=since, today=today) if panel.get("base") in (0, None) else None
    if to is not None and to < since:
        return fill("st_none", say, day=since, today=today)
    return None


# ---- the panels' sentences --------------------------------------------------------------------------------------------------

def _flow_line(f: dict, say: bool) -> str:
    return fill("st_flow", say, came=f["came"], finished=f["finished"], dropped=f["dropped"], let_go=f["let_go"])


def _flow(r: dict, p: dict, today: date, say: bool) -> list[str]:
    f = p["figures"]
    out = [_flow_line(f, say)]
    if f.get("overdue") is not None and f.get("open_now") is not None:
        out.append(fill("st_flow_open", say, open=f["open_now"], overdue=f["overdue"]))
    o = f.get("open_start")
    if o:
        if o.get("exact"):
            out.append(fill("st_flow_start", say, n=o["n"], day=_date(o["day"]), today=today))
        else:
            since = _date(r["coverage"].get("snapshot_since")) or today
            out.append(fill("st_flow_start_rebuilt", say, n=o["n"], day=_date(o["day"]), since=since, today=today))
    m = p.get("marks")
    if m:
        out.append(fill("st_flow_marks", say, day=_date(m["day"]), sorted=m["import_sorted"], changeover=m["changeover"], today=today))
    a = p.get("ages") or {}
    if a.get("multi") or a.get("longterm"):
        out.append(fill("st_flow_apart", say, multi=a.get("multi", 0), longterm=a.get("longterm", 0)))
    return out


def _class_head(which: str, c: dict, say: bool) -> str:
    return fill("st_out_head" if which == "outside" else "st_own_head", say, came=c["came"])


def _class_rate(c: dict, say: bool, floor_note: bool = True) -> str:
    """The class's counts; "Under ten resolved, so counts only, no rate." after them below the floor, unless `floor_note` is
    False (a split row aloud: a row says counts only anyway, 1v fix pass)."""
    if not c["resolved"]:
        return ""
    below = "below_floor" in c["notes"] if "notes" in c else c.get("pct") is None
    key = "st_rate_counts" if below and floor_note else "st_rate"
    return fill(key, say, a=c["on_time"], b=c["resolved"], c=c["within_day"])


def _class_kept(c: dict, to, today: date | None, say: bool) -> str:
    """"Not enough records yet. Kept since …" for a class whose record starts after the period's last day ("" otherwise)."""
    since, last = _date(c.get("since")), _date(to)
    return fill("st_none", say, day=since, today=today or since) if since is not None and last is not None and last < since else ""


def _class_first(which: str, c: dict, say: bool, to=None, today: date | None = None, floor_note: bool = True) -> str:
    """The class's head and its rate: one unit, with its own base. A class with nothing due says so; a class whose record
    starts after the period (`to`, the range's last day) says the day it is kept since."""
    kept = _class_kept(c, to, today, say)
    if kept:
        return kept
    if not c["came"]:
        return T["st_none_outside" if which == "outside" else "st_none_own"]
    return " ".join(s for s in (_class_head(which, c, say), _class_rate(c, say, floor_note)) if s)


def _class(which: str, c: dict, p: dict, say: bool, to=None, today: date | None = None) -> list[str]:
    out = [_class_first(which, c, say, to, today)]
    if not c["came"] or _class_kept(c, to, today, say):
        return out
    out.append(parts("st_rest", say, late=c["late"], missed=c["missed"], aside=c["aside"], after=c["dropped_after"], lapsed=c["lapsed"]))
    out.append(parts("st_not_in_rate", say, day_unknown=c["done_day_unknown"], how_unknown=c["done_how_unknown"],
                     drop_unknown=c["dropped_day_unknown"], open=c["open"], not_judged=c.get("not_judged", 0)))
    if c.get("late_days_max") and c["late"]:
        out.append(fill("st_late_days", say, n=c["late_days_max"]))
    if which == "outside" and c["missed"]:
        out.append(T["st_missed_means"])
    if c.get("imported") and ("imported_days" in c["notes"] if "notes" in c else True):
        out.append(fill("st_imported_days", say, n=c["imported"]))
    return [s for s in out if s]


def _follow_parts(r: dict, p: dict, today: date, say: bool) -> tuple[list[str], list[str]]:
    """Follow-through's sentences as (the two classes and what is said of both, the lesser facts after them: dates moved, dates
    heard, undated commitments, why dropped). The page folds the second part behind one line (`page`'s `lesser`)."""
    to = r["range"]["to"]
    out = _class("outside", p["outside"], p, say, to, today) + _class("own", p["own"], p, say, to, today)
    if p["outside"]["came"] and p["own"]["came"]:
        out.append(T["st_never_added"])
    out, main = [], [s for s in out if s]
    mv = p["own"].get("moved") or {}
    if p["own"]["came"] and (mv.get("ahead") or mv.get("after")):
        out.append(fill("st_moved", say, ahead=mv.get("ahead", 0), after=mv.get("after", 0)))
    if p.get("heard"):
        out.append(fill("st_heard_one" if p["heard"] == 1 else "st_heard", say, n=p["heard"]))
    u = p.get("undated") or {}
    if any(u.get(k) for k in ("done", "dropped", "let_go", "open")):
        out.append(fill("st_undated", say, done=u.get("done", 0), dropped=u.get("dropped", 0), let_go=u.get("let_go", 0), open=u.get("open", 0)))
    w = p.get("why") or {}
    why = parts("st_why", say, not_needed=w.get("not_needed", 0), someone_else=w.get("someone_else", 0), no_time=w.get("no_time", 0),
                decided_against=w.get("decided_against", 0), unsure=w.get("unsure", 0), unanswered=w.get("unanswered", 0))
    if why:
        out.append(why)
    return main, [s for s in out if s]


def _follow(r: dict, p: dict, today: date, say: bool) -> list[str]:
    main, lesser = _follow_parts(r, p, today, say)
    return main + lesser


def _where_label(p: dict, say: bool) -> str:
    if p.get("label") == "checked":
        return fill("st_where_checked", say, n=p["answers_used"])
    return fill("st_where_start", say, n=p["answers_given"])


def _order(p: dict, say: bool, label=_name) -> str:
    rows = [x for x in p.get("rows") or [] if x.get("share") is not None]
    if len(rows) < 2:
        return ""
    return fill("st_where_order", say, first=label(rows[0]["key"], say), second=label(rows[1]["key"], say))


def _amount(h: dict, say: bool) -> str:
    """The hours' bounds in the words the engine's `form` names: "About 10 to 30", "Under 10", "Up to about 20"."""
    if h.get("form") == "under_10":
        return fill("st_where_under", say, n=10)
    if h.get("form") == "up_to":
        return fill("st_where_up_to", say, hi=h["hi"])
    return fill("st_where_about", say, lo=h["lo"], hi=h["hi"])


def _hours(p: dict, say: bool) -> str:
    """The hours sentence, chosen from the engine's facts: large tasks beside, the label, and large tasks in the hours."""
    h = p.get("hours")
    if not h:
        return ""
    if h.get("at_least"):
        return fill("st_where_at_least", say, lo=h["lo"])
    amount = _amount(h, say)
    if "large_beside" in p.get("notes", []):
        return fill("st_where_hours", say, amount=amount, large=p["large"])
    if p.get("label") != "checked":
        return fill("st_where_hours_start", say, amount=amount)
    if p.get("large_in_hours"):
        return fill("st_where_hours_all", say, amount=amount)
    return fill("st_where_hours_checked", say, amount=amount)


def _where_base(p: dict, say: bool) -> str:
    return fill("st_where_base_all" if p.get("large_counted") else "st_where_base", say, n=p["base"])


def _meetings(p: dict, say: bool) -> str:
    """Recorded meetings' hours, left out when no recording of known length is in the period or the hours round to nothing."""
    m = p.get("meetings")
    return fill("st_meetings", say, h=_decimal(m["hours"], say)) if m and m.get("recordings") and m.get("hours") else ""


def _claude_code(p: dict, say: bool) -> str:
    """Claude Code's hours on the hand-offs; the count alone when the hours round to nothing."""
    c = p.get("claude_code")
    if not c or not c.get("runs"):
        return ""
    if not c.get("hours"):
        return fill("st_claude_code_runs", say, n=c["runs"])
    return fill("st_claude_code", say, h=_decimal(c["hours"], say), n=c["runs"])


def _where(r: dict, p: dict, today: date, say: bool) -> list[str]:
    out = [_order(p, say, _labeler(r)), _where_label(p, say), _where_base(p, say), _hours(p, say), _meetings(p, say),
           _claude_code(p, say)]
    return [s for s in out if s]


def multi_row(row: dict, today: date, say: bool) -> str:
    """One goal with steps, from a `multi` row (the page draws its name; no name is said here)."""
    if row.get("reached_on") is None:
        return fill("st_multi_open", say, closed=row["closed"], n=row["steps"], d=row["span_days"], day=_date(row["recorded_on"]), today=today)
    if row.get("reached_on") == row.get("recorded_on"):
        return fill("st_multi_same", say, d=row["span_days"])
    return fill("st_multi_reached", say, day=_date(row["reached_on"]), d=row["span_days"], day2=_date(row["recorded_on"]), today=today)


def _multi(r: dict, p: dict, today: date, say: bool) -> list[str]:
    out = [fill("st_multi", say, n=p["tasks"], reached=p["reached"], marked=p["marked"])]
    if p.get("steps_total"):
        out.append(fill("st_multi_steps", say, closed=p["steps_closed"], total=p["steps_total"]))
    if p.get("longterm_alone"):
        out.append(fill("st_multi_alone", say, n=len(p["longterm_alone"])))
    return out


def source_row(row: dict, say: bool) -> str:
    """One source group's line: its lead-in word, then `st_sources_row`."""
    lead = SOURCE_WORDS.get(row["key"], _cap(_name(row["key"], say)))
    body = parts("st_sources_row", say, n=row["tasks"], finished=row["finished"], dropped=row["dropped"], let_go=row["let_go"], open=row["open"])
    return f"{lead}. {body}" if body else ""


def _ranked_sources(p: dict) -> list[dict]:
    return sorted(p.get("rows") or [], key=lambda x: (-x["tasks"], x["key"]))


def _sources(r: dict, p: dict, today: date, say: bool) -> list[str]:
    out = [source_row(x, say) for x in _ranked_sources(p)]
    rec = p.get("recordings") or {}
    if rec.get("count"):
        out.append(fill("st_sources_rec", say, r=rec["count"], n=rec["tasks"], m=rec["median"], x=rec["most"], f=rec["most_finished"]))
    nr = p.get("not_real", 0)
    if nr:
        out.append(fill("st_sources_not_real", say, n=nr))
    return [s for s in out if s]


def _days_text(n: int, say: bool) -> str:
    return f"{num(n, say)} day" + ("" if n == 1 else "s")


def days_row(size: str, row: dict, say: bool) -> str:
    """One size's turnaround: the size's word, then `st_days_row` (or `st_days_row_open` while four in five are not in yet)."""
    if not row or not row.get("n") or row.get("median") is None:
        return ""
    lead = NONE_WORD if size == "none" else _cap(spoken.size_words(size))
    if row.get("p80") is None:
        return f"{lead}. " + fill("st_days_row_open", say, m=row["median"])
    return f"{lead}. " + fill("st_days_row", say, m=row["median"], p=_days_text(row["p80"], say))


def _days_rows(p: dict, say: bool) -> list[str]:
    s = p.get("sizes") or {}
    return [x for x in (days_row(k, s.get(k), say) for k in SIZE_ORDER) if x]


def _days_head(p: dict, say: bool) -> str:
    s = p.get("sizes") or {}
    for k in ("M",) + tuple(x for x in SIZE_ORDER if x != "M"):
        if s.get(k) and s[k].get("n"):
            return days_row(k, s[k], say)
    return ""


def _days(r: dict, p: dict, today: date, say: bool) -> list[str]:
    out = [fill("st_days_base", say, n=p["base"])] + _days_rows(p, say)
    o = p.get("open_after")
    if o and o.get("n"):
        out.append(fill("st_days_open", say, d=o["days"], n=o["n"], of=o["of"]))
    out.append(T["st_days_lag"])
    if p.get("left_out"):
        out.append(fill("st_days_left_out", say, n=p["left_out"]))
    return out


def _rhythm(r: dict, p: dict, today: date, say: bool) -> list[str]:
    out = []
    s = p.get("sittings") or {}
    if s.get("n"):
        out.append(fill("st_sittings", say, n=_decimal(s["per_week"], say), day=_date(s["since"]), m=s["median_looked"], today=today))
    c = p.get("closes") or {}
    if c.get("n"):
        out.append(T["st_closes_caption"])
        b = c.get("busiest")
        if b:
            out.append(fill("st_closes_hours", say, h1=_clock(b["h1"], say), h2=_clock(b["h2"], say), n=b["n"]))
    v = p.get("voice") or {}
    if v.get("review") or v.get("talk"):
        out.append(fill("st_voice", say, review=v["review"], talk=v["talk"], day=_date(v["since"]), today=today))
    a = p.get("applies") or {}
    if a.get("by_voice") or a.get("by_hand"):
        out.append(fill("st_applies", say, v=a["by_voice"], n=a["all"]))
    f = p.get("followups") or {}
    if f.get("made"):
        out.append(fill("st_followups", say, made=f["made"], answered=f["answered"], unsure=f["unsure"], passed=f["passed"], waiting=f["waiting"]))
    return out


def _people(r: dict, p: dict, today: date, say: bool) -> list[str]:
    o = p.get("owed") or {}
    out = [fill("st_people", say, n=p["owe"], new=p["owe_new"], w=p["wait_on"])]
    if o.get("tasks"):
        out.append(fill("st_owed", say, n=o["tasks"], finished=o["finished"], dropped=o["dropped"], open=o["open"]))
    out.append(T["st_people_note"])
    return out


def _proposed_line(p: dict, say: bool) -> str:
    return fill("st_proposed", say, offered=p["base"], accepted=p["accepted"])


def _claude(r: dict, p: dict, today: date, say: bool) -> list[str]:
    out = [_proposed_line(p, say)]
    if 0 < p["base"] < FLOOR:
        out.append(T["st_too_few"])
    a = p.get("assistant")
    if a:
        c = a.get("cards") or {}
        if any(c.get(k) for k in ("made", "accepted", "discarded", "expired")):
            out.append(fill("st_cards", say, made=c["made"], accepted=c["accepted"], discarded=c["discarded"], expired=c["expired"]))
        if a.get("staged_applied"):
            out.append(fill("st_staged", say, n=a["staged_applied"]))
        lk = a.get("lookups") or {}
        out.append(fill("st_lookups", say, asked=lk["asked"], first=lk["asked_first"], sent=lk["sent"]) if lk.get("asked") else T["st_lookups_none"])
        left = a.get("egress_total", 0)
        if left:
            out.append(fill("st_left", say, n=left))
        h, q = a.get("handoffs") or {}, a.get("requests") or {}
        line = parts("st_handoffs", say, drafted=h.get("drafted", 0), copied=h.get("copied", 0), sent=h.get("sent", 0),
                     approved=q.get("approved", 0), refused=q.get("refused", 0), finished=h.get("finished", 0))
        if line:
            out.append(line)
    return out


def _bucket_range(lo, hi, size: str, n: int, say: bool) -> str:
    sz = _cap(spoken.size_words(size))
    if lo == hi:
        return fill("st_est_size_one", say, size=sz, n=n, bucket=_label(lo, say))
    return fill("st_est_size", say, size=sz, n=n, **{"from": _label(lo, say), "to": _label(hi, say)})


def _estimates(r: dict, p: dict, today: date, say: bool) -> list[str]:
    out = [T["st_est_intro"]]
    for s in ("XS", "S", "M", "L"):
        e = (p.get("sizes") or {}).get(s)
        if s == "L" and (p.get("large") or {}).get("n", 0) < (p.get("large") or {}).get("needed", 5):
            continue
        if e and e.get("n") and e.get("lo_bucket") and e.get("hi_bucket"):
            out.append(_bucket_range(e["lo_bucket"], e["hi_bucket"], s, e["n"], say))
        if e and e.get("meant"):
            out.append(fill("st_est_meant", say, meant=_label(e["meant"], say), size=spoken.size_words(s)))
    lg = p.get("large") or {}
    if lg.get("n") is not None and lg["n"] < lg.get("needed", 5):
        out.append(fill("st_est_large", say, n=lg["n"]))
    lo = p.get("longest")
    if lo:
        out.append(fill("st_est_longest", say, id=lo["id"], bucket=_label(lo["bucket"], say), d=lo["elapsed"]))
    return out


def _curio(r: dict, p: dict, today: date, say: bool) -> list[str]:
    out = []
    if p.get("longest_lived"):
        out.append(fill("st_cur_lived", say, id=p["longest_lived"]["id"], d=p["longest_lived"]["days"]))
    ff = p.get("fastest_firm")
    if ff:
        out.append(fill("st_cur_fast_same" if ff["days"] == 0 else "st_cur_fast", say, id=ff["id"], d=ff["days"]))
    if p.get("most_mentioned"):
        out.append(fill("st_cur_mentioned", say, id=p["most_mentioned"]["id"], n=p["most_mentioned"]["n"]))
    if p.get("recording_most"):
        out.append(fill("st_cur_recording", say, n=p["recording_most"]["tasks"], f=p["recording_most"]["finished"]))
    sd = p.get("same_day") or {}
    for which in ("outside", "own"):
        if (sd.get(which) or {}).get("of"):
            out.append(fill("st_cur_same_day_" + ("out" if which == "outside" else "own"), say, n=sd[which]["n"], of=sd[which]["of"]))
    la = p.get("longest_answered")
    if la:
        out.append(fill("st_cur_answered", say, id=la["id"], bucket=_label(la["bucket"], say)))
    return out


def _names(r: dict, lst: str) -> dict:
    return (r.get("tag_names") or {}).get(lst) or {}


def _kinds_line(r: dict, p: dict, say: bool) -> str:
    """The kinds most finished (the engine's order, a type set empty left out): with its base `named`, the finished tasks with
    a kind."""
    rows = [t for t in p.get("types") or [] if t["key"] != "(none)" and t["finished"]]
    if not rows:
        return T["st_kinds_none"]
    nm = lambda k: _tag_name(_names(r, "type"), "type", k, say)        # noqa: E731
    if len(rows) == 1:
        return fill("st_kinds_one", say, n=p["named"], first=nm(rows[0]["key"]))
    return fill("st_kinds", say, n=p["named"], first=nm(rows[0]["key"]), second=nm(rows[1]["key"]))


def _kinds_effort(r: dict, p: dict, say: bool) -> str:
    """The two kinds with the most estimated effort, by the engine's shares (none under its floor): an order, never a figure."""
    rows = sorted((t for t in p.get("types") or [] if t["key"] != "(none)" and t.get("share_effort") is not None),
                  key=lambda t: -t["share_effort"])
    if len(rows) < 2:
        return ""
    nm = lambda k: _tag_name(_names(r, "type"), "type", k, say)        # noqa: E731
    return fill("st_kinds_effort", say, first=nm(rows[0]["key"]), second=nm(rows[1]["key"]))


def _dropped_by_kind(r: dict, p: dict, say: bool) -> str:
    rows = sorted((t for t in p.get("types") or [] if t["key"] != "(none)" and t["dropped"]), key=lambda t: -t["dropped"])
    if not rows:
        return ""
    return fill("st_dropped_by_kind", say, first=_tag_name(_names(r, "type"), "type", rows[0]["key"], say), a=rows[0]["dropped"])


def _ranked(rows: list, two: str, one: str, none: str, name, say: bool) -> str:
    """The two rows seen most (the engine's counts, the panel's order on a tie), each with its finished tasks."""
    rows = sorted((x for x in rows if x["finished"]), key=lambda x: -x["finished"])
    if not rows:
        return T[none]
    if len(rows) == 1:
        return fill(one, say, first=name(rows[0]), a=rows[0]["finished"])
    return fill(two, say, first=name(rows[0]), a=rows[0]["finished"], second=name(rows[1]), b=rows[1]["finished"])


def _skills_line(r: dict, p: dict, say: bool) -> str:
    return _ranked(p.get("skills") or [], "st_skills", "st_skills_one", "st_skills_none",
                   lambda x: _tag_name(_names(r, "skill"), "skill", x["key"], say), say)


def _signals_line(r: dict, p: dict, say: bool) -> str:
    """The signals the model read, seen most (fix round 1: the counted ones, which nearly every hand-made task carries, would
    always lead); the counted rows only when no model-read signal has a finished task. The panel's rows are unchanged."""
    rows = p.get("rows") or []
    model = [x for x in rows if x.get("kind") == "model" and x["finished"]]
    return _ranked(model or rows, "st_signals", "st_signals_one", "st_signals_none",
                   lambda x: _tag_name(_names(r, "signal"), "signal", x["key"], say, counted=x.get("kind") == "counted"), say)


TAGGED_KEYS = {"type": "st_tagged_kind", "skill": "st_tagged_skills", "signal": "st_tagged_signals"}


def _tagged(t: dict | None, lst: str, say: bool) -> str:
    """"N of M tasks closed in this period have a kind." (or "have their skills set.", "have their signals set."): the count of
    ONE list, named by its sentence (the fix pass, F4), while some are not."""
    return fill(TAGGED_KEYS[lst], say, n=t["n"], of=t["of"]) if t and t.get("of") and t["n"] < t["of"] else ""


def _kinds(r: dict, p: dict, today: date, say: bool) -> list[str]:
    out = [_kinds_line(r, p, say), _kinds_effort(r, p, say), _dropped_by_kind(r, p, say), _tagged(p.get("tagged"), "type", say),
           _skills_line(r, p, say)]
    if "several_each" in p.get("notes", []):
        out.append(T["st_several_each"])
    return [s for s in out if s]


def _signals(r: dict, p: dict, today: date, say: bool) -> list[str]:
    out = [_signals_line(r, p, say), _tagged(p.get("tagged"), "signal", say)]
    if "several_each" in p.get("notes", []):
        out.append(T["st_several_each"])
    return [s for s in out if s]


PANEL_LINES = {"flow": _flow, "follow": _follow, "where": _where, "kinds": _kinds, "signals": _signals, "multi": _multi,
               "sources": _sources, "days": _days,
               "rhythm": _rhythm, "people": _people, "claude": _claude, "estimates": _estimates, "curio": _curio}


def _head(name: str, p: dict, lines: list[str], say: bool, to=None, today: date | None = None) -> str:
    """A panel's folded line: its first fact, as the brief names it (the largest source, the M row, outside deadlines first)."""
    if name == "follow":
        o, w = p["outside"], p["own"]
        return _class_first("outside", o, say, to, today) if o["came"] or not w["came"] else _class_first("own", w, say, to, today)
    if name == "days":
        return _days_head(p, say) or (lines[0] if lines else "")
    if name == "sources":
        return lines[0] if lines else ""
    return lines[0] if lines else ""


def page(result: dict, today: date) -> dict:
    """The page's words, in digits: {"request", "panels": {name: {"head", "lines", "none"}}, "list": None}; Follow-through's also
    carries `lesser`, how many of its last `lines` are the lesser facts (dates moved, dates heard, undated commitments, why dropped)."""
    panels = {}
    for name, p in result["panels"].items():
        none = _none(result, p, name, today, False)
        if none:
            panels[name] = {"head": none, "lines": [], "none": none}
            continue
        lines = [s for s in PANEL_LINES[name](result, p, today, False) if s]
        panels[name] = {"head": _head(name, p, lines, False, result["range"]["to"], today), "lines": lines, "none": None}
        if name == "follow":                                 # how many of its last lines are the lesser facts (the page folds them)
            panels[name]["lesser"] = len(_follow_parts(result, p, today, False)[1])
    return {"request": request(result, today, False), "panels": panels, "list": None}


def list_head(n: int) -> str:
    """The line over the list of finished tasks to answer."""
    return fill("st_list", False, n=n) if n else T["st_list_none"]


# ---- what a figure says aloud -----------------------------------------------------------------------------------------------

def _words(s: str) -> int:
    return len(s.split())


def _split_row(figure: str, p: dict, key, say: bool, to=None, today: date | None = None, label=_name) -> str:
    """One split row's words, the row of `key` in `p["split_rows"]` ("" when there is none or it has nothing to say): what
    `_split_rows` says for each row, and what one project's answer says (stats by voice), so the two never differ. `label`
    names the key (`_labeler`: a tag split's keys by their configured names, 1b)."""
    r = next((x for x in p.get("split_rows") or [] if x["key"] == key), None)
    if r is None:
        return ""
    if figure in ("flow", "finished"):
        return f"{label(r['key'], say)}. " + _flow_line(r, say)
    if figure in ("follow_through", "went_past"):
        bits = []
        for which in ("outside", "own"):
            c = r[which]
            bits.append(_class_first(which, c, say, to, today, floor_note=False) if figure == "follow_through"
                        else _went_past(which, c, say, to, today))
        return f"{label(r['key'], say)}. " + " ".join(b for b in bits if b)
    if figure == "turnaround":
        h = _days_head({"sizes": r["sizes"]}, say)
        return f"{label(r['key'], say)}. {h}" if h else ""
    return ""


def _split_rows(panel: dict, figure: str, p: dict, say: bool, top: int, to=None, today: date | None = None,
                label=_name) -> list[str]:
    """The split rows said, at most `top`, in the order of a key the engine gave (never said): flow and finished by what came
    in; went_past by `past` (a row with nothing past its day left out) and follow_through by `due` (1v fix pass); turnaround
    by key; then by key."""
    rows = p.get("split_rows") or []
    if figure in ("flow", "finished"):
        order = sorted(rows, key=lambda x: (-x["came"], x["key"]))
    elif figure == "went_past":
        order = sorted((x for x in rows if x.get("past")), key=lambda x: (-x["past"], x["key"]))
    elif figure == "follow_through":
        order = sorted((x for x in rows if x.get("due")), key=lambda x: (-x["due"], x["key"]))
    elif figure == "turnaround":
        order = sorted(rows, key=lambda x: x["key"])
    else:
        return []
    return [s for s in (_split_row(figure, p, r["key"], say, to, today, label) for r in order[:top]) if s]


def _went_past(which: str, c: dict, say: bool, to=None, today: date | None = None) -> str:
    kept = _class_kept(c, to, today, say)
    if kept:
        return kept
    head =_class_head(which, c, say) if c["came"] else T["st_none_outside" if which == "outside" else "st_none_own"]
    rest = parts("st_rest", say, late=c["late"], missed=c["missed"], aside=0, after=c["dropped_after"], lapsed=0) if c["came"] else ""
    return " ".join(s for s in (head, rest) if s)


def _fit(core: list[str], extra: list[str], rows: list[str], note: str, shed: bool) -> list[str]:
    """Aloud at most sixty words: shed the note, then split rows from the last, then extra facts from the last; never the
    core (the span, the first fact, the follow-through sentences). Anything shed ends with `st_more`."""
    keep_rows, keep_extra = list(rows), list(extra)
    sentences = lambda: core + keep_extra + keep_rows + ([note] if note else []) + ([T["st_more"]] if shed else [])   # noqa: E731
    total = lambda: sum(_words(s) for s in sentences())                                                              # noqa: E731
    while total() > MAX_WORDS:
        if note:
            note = ""
        elif keep_rows:
            keep_rows.pop()
        elif keep_extra:
            keep_extra.pop()
        else:
            break
        shed = True
    return sentences()


def _refuse(figure: str, reason: str | None, say: list[str], others: bool = False) -> dict:
    return {"figure": figure, "say": say, "text": " ".join(say), "refused": reason, "others": others}


def before_records(figure: str) -> dict:
    """The whole answer for a span (or a comparison span) that ends before the earliest day the data holds (1v fix pass):
    one sentence, no span said (the engine clamps such a custom span to its last day, which is not what was asked)."""
    return _refuse(figure, None, [T["st_v_before_records"]])


def _vs(which: str, a: dict, b: dict, to_a, to_b, today: date) -> str:
    """One follow-through class set beside the same class of the other span, never the two classes together (R8). In this
    order: a span before the class's record began says so (1s's `_class_kept`, once); nothing came due in either; something
    came due with no outcome yet; else both rates' counts."""
    k = "out" if which == "outside" else "own"
    for c, to in ((a, to_a), (b, to_b)):                     # 1s's `_class_kept` test, said with its class (1v fix pass follow-up)
        if _class_kept(c, to, today, True):
            return fill(f"st_v_{k}_vs_kept", True, day=_date(c["since"]), today=today)
    if not a["came"] or not b["came"]:
        return T[f"st_v_{k}_vs_none"]
    if not a["resolved"] or not b["resolved"]:
        return T[f"st_v_{k}_vs_open"]
    return fill(f"st_v_{k}_vs", True, a=a["on_time"], b=a["resolved"], c=a["within_day"], d=b["on_time"], e=b["resolved"], f=b["within_day"])


def _compare(result: dict, against: dict, figure: str, name: str, today: date, week_start: int | None) -> dict:
    """A figure of COMPARE_FIGURES for two spans, each fact "…, against …": only totals the engine gave for each (R8)."""
    def noun(r):
        return span_name(_date(r["range"]["from"]), _date(r["range"]["to"]), today, period=r["params"]["period"], week_start=week_start)
    lead = fill("st_v_against", True, a=noun(result), b=noun(against))
    pa, pb = result["panels"].get(name), against["panels"].get(name)
    if pa is None or pb is None:
        raise ValueError(f"the result has no {name} panel")
    for r, p in ((result, pa), (against, pb)):
        none = _none(r, p, name, today, True)
        if none:
            return _refuse(figure, None, [lead, none])
    era = _era_vs(result, against, today)
    extra: list[str] = []
    if figure in ("flow", "finished"):
        fa, fb = pa["figures"], pb["figures"]
        core = [lead, fill("st_v_finished_vs", True, a=fa["finished"], b=fb["finished"])]
        if figure == "flow":
            extra = [fill("st_v_came_vs", True, a=fa["came"], b=fb["came"])]
        extra.append(fill("st_v_dropped_vs", True, a=fa["dropped"], b=fb["dropped"]))
    else:
        ta, tb = result["range"]["to"], against["range"]["to"]
        core = [lead] + [_vs(w, pa[w], pb[w], ta, tb, today) for w in ("outside", "own")]
    return _refuse(figure, None, _fit(core, extra, [], era, False))


def _waits(p: dict) -> tuple[str, bool]:
    """The names sentence of People: the two people he waits on most (`wait_rows`), each a person's name as the records wrote it
    (an address alone is "someone"), and whether a name is said (others' words)."""
    rows = (p.get("wait_rows") or [])[:2]
    if not rows:
        return "", False
    names = [spoken.person(r.get("name") or "") for r in rows]
    said = [n or T["someone"] for n in names]
    if len(said) == 2 and said[0] != said[1]:
        return fill("st_v_wait_two", True, a=said[0], b=said[1]), any(names)
    return fill("st_v_wait_one", True, a=said[0]), bool(names[0])


def answer(result: dict, figure: str, today: date, *, split: str = "none", top: int = 3, against: dict | None = None,
           project: str | None = None, week_start: int | None = None) -> dict:
    """What one figure says aloud (number words): {"figure", "say": [sentences], "text", "refused": None | "tags_missing" | "split"
    | "compare" | "project", "others": whether a person's name is said}. The span first, in Factotum's words (`said_span`); at
    most sixty words; a tag figure, or a split by a tag list, says `st_tags_later` while no counted task has that list set
    (the engine's `tags_set`) and with counts once one has (1b); a split the figure does not take is refused. `against` (a
    second result, the comparison span, same params otherwise) sets each fact beside the other span's, for COMPARE_FIGURES only;
    `project` (a result computed with split "project") says that project's row alone, for PROJECT_FIGURES only; a comparison
    of one project is refused "compare". `week_start` lets a comparison name a week by its days ("last week")."""
    is_set = result.get("tags_set") or {}
    if (figure in TAG_FIGURES and not is_set.get(TAG_LIST[figure])) or (split in TAG_SPLITS and not is_set.get(split)):
        return _refuse(figure, "tags_missing", [T["st_tags_later"]])
    if figure not in FIGURE_PANELS:
        raise ValueError(f"unknown figure {figure!r}")
    if split not in ("none", "project", "area", "source") + TAG_SPLITS:
        return _refuse(figure, "split", [])
    if against is not None and (figure not in COMPARE_FIGURES or project is not None):
        return _refuse(figure, "compare", [])
    if project is not None and figure not in PROJECT_FIGURES:
        return _refuse(figure, "project", [])
    name = FIGURE_PANELS[figure]
    p = result["panels"].get(name)
    if p is None:
        raise ValueError(f"the result has no {name} panel")
    if split != "none":
        if figure not in SPLIT_FIGURES:
            return _refuse(figure, "split", [])
        have = result["params"].get("split", "none")
        if figure == "effort":
            if have != split and split != "project":
                return _refuse(figure, "split", [])
        elif have != split or p.get("split_rows") is None:
            return _refuse(figure, "split", [])
    if project is not None and (result["params"].get("split") != "project" or p.get("split_rows") is None):
        return _refuse(figure, "split", [])
    if against is not None:
        return _compare(result, against, figure, name, today, week_start)
    span = said_span(result, today)
    none = _none(result, p, name, today, True)
    if none:
        return _refuse(figure, None, [span, none])
    era = _era_said(result, today)
    to = result["range"]["to"]
    label = _labeler(result)
    if split in TAG_SPLITS and not era and "several_each" in p.get("notes", []):
        era = T["st_several_each"]                          # the one note (rule 10): the era's wins
    if project is not None:
        rows_ = p.get("split_rows") or []
        key = next((x["key"] for x in rows_ if x["key"] == project), None)
        if key is None:
            key = next((x["key"] for x in rows_ if str(x["key"]).casefold() == str(project).casefold()), None)
        row = _split_row(figure, p, key, True, to, today) if key is not None else ""
        return _refuse(figure, None, _fit([span, row or fill("st_v_project_none", True, project=_name(project, True))], [], [], era, False))
    rows: list[str] = []
    extra: list[str] = []
    if figure in ("flow", "finished"):
        core = [span, _flow_line(p["figures"], True)]
        if figure == "flow":
            extra = _flow(result, p, today, True)[1:2] \
                if p["figures"].get("overdue") is not None else []
    elif figure in ("follow_through", "went_past") and split != "none":
        # asked by a split (1v fix pass): the rows are the answer. The span and the first row are the core, the further rows
        # are kept next, and the two totals are the facts the sixty words drop first. With no row to say, the totals, and for
        # went_past "Nothing went past its day in any of them."
        said_rows = _split_rows(name, figure, p, True, top, to, today, label)
        totals = [_class_first(w, p[w], True, to, today) for w in ("outside", "own")] if figure == "follow_through" \
            else [s for s in (_went_past(w, p[w], True, to, today) for w in ("outside", "own")) if s]
        if said_rows:                                        # "In all." leads the totals and is shed with them, never alone
            totals = [f"{T['st_v_in_all']} {totals[0]}"] + totals[1:]
            return _refuse(figure, None, _fit([span, said_rows[0]], said_rows[1:], totals, era, False))
        core = [span] + totals + ([T["st_v_past_none"]] if figure == "went_past" else [])
        return _refuse(figure, None, _fit(core, [], [], era, False))
    elif figure == "follow_through":
        core = [span] + [_class_first(w, p[w], True, to, today) for w in ("outside", "own")]
    elif figure == "went_past":
        core = [span] + [s for s in (_went_past(w, p[w], True, to, today) for w in ("outside", "own")) if s]
    elif figure == "effort" and split == "project":
        # asked by project (stats by voice, 1v fix round): the projects are the answer, said with the label; the hours are
        # the fact the sixty words may drop. No split rows after it: the order sentence is what the split says aloud
        core = [span] + [s for s in (_order(p, True, label), _where_label(p, True)) if s]
        extra = [s for s in (_hours(p, True),) if s]
        rows = []
    elif figure == "effort":
        # the hours are the answer, always said with their label; the order is the fact the sixty words may drop
        core = [span] + [s for s in (_where_label(p, True), _hours(p, True)) if s]
        extra = [s for s in (_order(p, True, label),) if s]
        rows = []
    elif figure in TAG_FIGURES:
        # 1b: the kinds, skills or signals seen most, with their counts; the one note is the era's, else how many are tagged
        if figure == "kinds":
            core = [span, _kinds_line(result, p, True)]
            extra = [s for s in (_kinds_effort(result, p, True), _dropped_by_kind(result, p, True)) if s]
        elif figure == "skills":
            core = [span, _skills_line(result, p, True)]
        else:
            core = [span, _signals_line(result, p, True)]
        era = era or (_tagged(p.get("skill_tagged"), "skill", True) if figure == "skills"
                      else _tagged(p.get("tagged"), "type" if figure == "kinds" else "signal", True))
    elif figure == "meetings":
        m, ms = _meetings(p, True), _date((p.get("meetings") or {}).get("since"))
        if not m:                                           # before the first recording: the day; after it: none in the period
            m = fill("st_none", True, day=ms, today=today) if ms and _date(to) and _date(to) < ms else T["st_meetings_none"]
        core = [span, m]
    elif figure == "goals":
        core = [span, _multi(result, p, today, True)[0]]
        extra = _multi(result, p, today, True)[1:2]
    elif figure == "sources":
        srcs = [source_row(x, True) for x in _ranked_sources(p)]
        srcs = [s for s in srcs if s]
        core = [span] + srcs[:1]
        extra = srcs[1:3]
    elif figure == "turnaround":
        core = [span, _days_head(p, True) or fill("st_days_base", True, n=p["base"])]
    elif figure == "reviews":
        lines = _rhythm(result, p, today, True)
        pick = [s for s in lines if "sittings" in s or "sessions" in s]
        core = [span] + (pick[:1] or [T["st_reviews_none"]])      # the record covers the period: `_none` above said so otherwise
        extra = pick[1:2]
    elif figure == "people":
        core = [span, fill("st_people", True, n=p["owe"], new=p["owe_new"], w=p["wait_on"])]
        names, others = _waits(p)
        if names:                                           # at most two names, in this figure only (D26), marked as others' words
            core.append(names)
            return _refuse(figure, None, _fit(core, extra, rows, era, False), others)
    elif figure == "estimates":
        core = [span] + _estimates(result, p, today, True)[1:2]
        extra = _estimates(result, p, today, True)[2:]
    else:                                                   # proposed
        core = [span, _proposed_line(p, True)]
    if split != "none" and figure != "effort":
        rows = _split_rows(name, figure, p, True, top, to, today, label)
    return _refuse(figure, None, _fit(core, extra, rows, era, False))


def unbacked(text: str, numbers: set[str]) -> list[str]:
    """The digit runs in a model's text that no stats result of its turn held (`numbers`, as strings): what Task 4 withholds."""
    return [m for m in re.findall(r"\d+(?:[.,]\d+)*", text or "") if m not in numbers]
