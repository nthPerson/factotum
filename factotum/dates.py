"""Small date helpers shared by scoring, lifecycle and the command grammar."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import NamedTuple

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def parse_date(s: str | None) -> date | None:
    """ISO date or datetime string → date (None stays None)."""
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).date() if len(s) > 10 else date.fromisoformat(s[:10])
    except ValueError:
        return None


def days_until(s: str | None, today: date) -> int | None:
    d = parse_date(s)
    return None if d is None else (d - today).days


def resolve_when(text: str, today: date) -> date | None:
    """'tomorrow', 'fri', 'friday', 'next week', 'next fri', '2026-11-06', 'nov 6' → date."""
    t = text.strip().lower()
    if not t:
        return None
    if t in ("today",):
        return today
    if t in ("tomorrow", "tmrw"):
        return today + timedelta(days=1)
    if t in ("next week", "nextweek"):
        return today + timedelta(days=7 - today.weekday())  # next Monday
    m = re.match(r"(next\s+)?([a-z]{3,9})$", t)
    if m and m.group(2)[:3] in WEEKDAYS:
        target = WEEKDAYS.index(m.group(2)[:3])
        delta = (target - today.weekday()) % 7
        if delta == 0:
            delta = 7
        if m.group(1):
            delta += 7 if delta < 7 else 0
        return today + timedelta(days=delta)
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})$", t)
    if m:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.match(r"([a-z]{3,9})\s+(\d{1,2})$", t)
    if m:
        months = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
        if m.group(1)[:3] in months:
            month = months.index(m.group(1)[:3]) + 1
            d = date(today.year, month, int(m.group(2)))
            return d if d >= today else date(today.year + 1, month, int(m.group(2)))
    return None


# --- dates for the ear (spoken Review 2e, design §6.10) ------------------------------------------------------

DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
_ORD_ONES = ["", "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth", "eleventh", "twelfth",
             "thirteenth", "fourteenth", "fifteenth", "sixteenth", "seventeenth", "eighteenth", "nineteenth"]


def ordinal_words(n: int) -> str:
    """1 → "first", 22 → "twenty-second", 30 → "thirtieth" (1 to 39; anything else as digits with a suffix)."""
    if 1 <= n < 20:
        return _ORD_ONES[n]
    if n in (20, 30):
        return {20: "twentieth", 30: "thirtieth"}[n]
    if 20 < n < 40:
        return ("twenty" if n < 30 else "thirty") + "-" + _ORD_ONES[n % 10]
    return f"{n}th"


def _when(value) -> tuple[date | None, tuple[int, int] | None]:
    """(the day, (hour, minute) when the value carries a time) of an ISO date or datetime string, a date or a datetime."""
    if isinstance(value, datetime):
        return value.date(), (value.hour, value.minute)
    if isinstance(value, date):
        return value, None
    s = str(value or "").strip()
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?", s)
    if not m:
        return None, None
    try:
        d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None, None
    hm = (int(m.group(4)), int(m.group(5))) if m.group(4) else None
    return d, hm if hm and hm[0] < 24 and hm[1] < 60 else None


def say_time(hour: int, minute: int) -> str:
    """"2 PM", "5:30 PM", "noon", "midnight"."""
    if (hour, minute) == (12, 0):
        return "noon"
    if (hour, minute) == (0, 0):
        return "midnight"
    h = hour % 12 or 12
    return f"{h}{'' if minute == 0 else f':{minute:02d}'} {'AM' if hour < 12 else 'PM'}"


def say_day(value, today: date, time: bool = True) -> str:
    """A day as a person says it, from Review's day: "today", "tomorrow", "yesterday", a weekday within six days
    ("Sunday"; before today "three days ago"), "the thirtieth" later this month, else "December fourth" (and the year when
    it is another: "March first, 2027"); with `time` and a time in the value, " at 2 PM". "" for what it cannot read."""
    d, hm = _when(value)
    if d is None:
        return ""
    n = (d - today).days
    if n == 0:
        out = "today"
    elif n == 1:
        out = "tomorrow"
    elif n == -1:
        out = "yesterday"
    elif 1 < n <= 6:
        out = DAY_NAMES[d.weekday()]
    elif -6 <= n < -1:
        out = ("two", "three", "four", "five", "six")[-n - 2] + " days ago"
    elif n > 0 and (d.year, d.month) == (today.year, today.month):
        out = "the " + ordinal_words(d.day)
    else:
        out = f"{MONTH_NAMES[d.month - 1]} {ordinal_words(d.day)}" + (f", {d.year}" if d.year != today.year else "")
    return out + (f" at {say_time(*hm)}" if time and hm else "")


# --- a day as the owner says it (spoken Review stage 3, design §7.2) ------------------------------------------

_NUM_WORDS = {w: i for i, w in enumerate(["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
                                           "eleven", "twelve", "thirteen", "fourteen"])} | {"a": 1, "an": 1, "a couple of": 2}
_ORDINALS = {ordinal_words(n): n for n in range(1, 32)} | {ordinal_words(n).replace("-", " "): n for n in range(21, 32)}
_MONTHS3 = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
_MONTH_WORDS = {m.lower() for m in MONTH_NAMES} | set(_MONTHS3) | {"sept"}
_WEEKDAY_WORDS = {d.lower() for d in DAY_NAMES} | set(WEEKDAYS) | {"tues", "thur", "thurs"}
_LEAD = re.compile(r"^(?:on|by|until|till|til|for|before|around|about|maybe|say|let's say|lets say|make it|how about) ")
_DAY_NUM = r"[0-9]{1,2}(?:st|nd|rd|th)?|[a-z]+(?:[- ](?!of\b)[a-z]+)?"


def _day_of(word: str) -> int | None:
    """"3", "3rd", "third", "twenty-first", "twenty first" → the day of the month (1 to 31), else None."""
    m = re.fullmatch(r"([0-9]{1,2})(?:st|nd|rd|th)?", word)
    if m:
        n = int(m.group(1))
        return n if 1 <= n <= 31 else None
    return _ORDINALS.get(word)


def _in_month(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _next_with_day(today: date, day: int) -> date | None:
    """That day of this month when it is not past, else of the next month that has it (the 31st in November is December's)."""
    y, m = today.year, today.month
    for _ in range(13):
        d = _in_month(y, m, day)
        if d is not None and d >= today:
            return d
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return None


def _month_day(today: date, month: int, day: int) -> date | None:
    """That day of that month this year when it is not past, else next year."""
    d = _in_month(today.year, month, day)
    if d is None:
        return None
    return d if d >= today else _in_month(today.year + 1, month, day)


def _when_reads(t: str) -> bool:
    """Whether `resolve_when` may read this: its weekday and month patterns look only at three letters ("sunshine" is a
    Sunday there, "novel 6" a sixth of November), so a word that is not a weekday or a month is kept from it."""
    m = re.fullmatch(r"(?:next )?([a-z]+)", t)
    if m:
        return m.group(1) in _WEEKDAY_WORDS or t in ("today", "tomorrow", "tmrw", "next week", "nextweek")
    m = re.fullmatch(r"([a-z]+) [0-9]{1,2}", t)
    return m is None or m.group(1) in _MONTH_WORDS


def resolve_spoken(text, today: date) -> date | None:
    """A day as a person says it to a voice assistant, from Review's day, or None when it is not clear. What
    `resolve_when` reads (the add line's words; that function is unchanged) and also: "this friday", "friday next
    week", "in 3 days" / "in two weeks" / "in a week" / "two weeks from now" (digits, or one to fourteen in words),
    "the day after tomorrow", "the 3rd" / "the third" / "the twenty-first" (this month if not past, else the next month
    that has it), "december 1st" / "december the first" / "the first of december" / "1 december" (this year if not
    past, else next), "end of the week" (Friday), "the weekend" (Saturday), "next weekend", "next month" (its first
    day). Never raises; the day it gives may be today or past (the caller says whether that will do)."""
    if not isinstance(text, str):
        return None
    t = re.sub(r"\s+", " ", text.strip().lower()[:80]).strip(" .,!?;:'\"")
    t = _LEAD.sub("", t)
    if not t:
        return None
    m = re.fullmatch(r"(next|this|coming|this coming) ([a-z]+)", t)
    if m and m.group(2) in _WEEKDAY_WORDS:                  # review 2026-11-20: "next tuesday" is Tuesday of next week, as
        wd = WEEKDAYS.index(m.group(2)[:3])                 # "tuesday next week" is (resolve_when reads it as the one after
        if m.group(1) == "next":                            # the coming one); "this tuesday" said on a Tuesday is today
            return today + timedelta(days=7 - today.weekday() + wd)
        return today + timedelta(days=(wd - today.weekday()) % 7)
    if _when_reads(t):
        try:
            d = resolve_when(t, today)
        except ValueError:                                  # "2026-02-30", "nov 31": no such day
            return None
        if d is not None:
            return d
    if t in ("the day after tomorrow", "day after tomorrow"):
        return today + timedelta(days=2)
    if t in ("end of the week", "the end of the week", "end of this week", "the end of this week", "end of week"):
        return today + timedelta(days=(4 - today.weekday()) % 7)
    if t in ("the weekend", "this weekend", "weekend", "over the weekend"):
        return today + timedelta(days=(5 - today.weekday()) % 7)
    if t == "next weekend":
        return today + timedelta(days=(5 - today.weekday()) % 7 + 7)
    if t in ("next month", "the start of next month", "start of next month", "the beginning of next month"):
        return date(today.year + 1, 1, 1) if today.month == 12 else date(today.year, today.month + 1, 1)
    m = re.fullmatch(r"([a-z]+) next week|next week ([a-z]+)", t)
    if m:
        wd = m.group(1) or m.group(2)
        if wd not in _WEEKDAY_WORDS:
            return None
        return today + timedelta(days=7 - today.weekday() + WEEKDAYS.index(wd[:3]))
    m = re.fullmatch(r"(?:in |after )?([0-9]{1,3}|a couple of|[a-z]+) (days?|weeks?)(?: from (?:now|today))?", t)
    if m and (t.startswith(("in ", "after ")) or t.endswith((" from now", " from today"))):
        n = int(m.group(1)) if m.group(1).isdigit() else _NUM_WORDS.get(m.group(1))
        if n is None or not 0 < n <= (366 if m.group(2).startswith("day") else 52):
            return None
        return today + timedelta(days=n * (7 if m.group(2).startswith("week") else 1))
    m = re.fullmatch(rf"(?:the )?({_DAY_NUM})(?: of)? ([a-z]+)", t)                       # "1st december", "the first of december"
    if m and m.group(2) in _MONTH_WORDS and _day_of(m.group(1)) is not None:
        return _month_day(today, _MONTHS3.index(m.group(2)[:3]) + 1, _day_of(m.group(1)))
    m = re.fullmatch(rf"([a-z]+)\.? (?:the )?({_DAY_NUM})", t)                             # "december 1st", "dec the first"
    if m and m.group(1) in _MONTH_WORDS and _day_of(m.group(2)) is not None:
        return _month_day(today, _MONTHS3.index(m.group(1)[:3]) + 1, _day_of(m.group(2)))
    m = re.fullmatch(rf"the ({_DAY_NUM})|([0-9]{{1,2}}(?:st|nd|rd|th))", t)                 # "the 3rd", "the third", "3rd"
    if m:
        n = _day_of(m.group(1) or m.group(2))
        return _next_with_day(today, n) if n is not None else None
    return None


def say_whose(day, today: date) -> str:
    """Whose, for a day: "today's", "yesterday's", "tomorrow's", "Monday's" within six days, else "November second's"."""
    d, _ = _when(day)
    if d is None:
        return ""
    n = (d - today).days
    if n in (0, 1, -1):
        return {0: "today's", 1: "tomorrow's", -1: "yesterday's"}[n]
    if -6 <= n <= 6:
        return DAY_NAMES[d.weekday()] + "'s"
    return f"{MONTH_NAMES[d.month - 1]} {ordinal_words(d.day)}'s"


class Window(NamedTuple):
    key: str
    start: date
    end: date
    starts_today: bool


WINDOW_KEYS = ("today", "tomorrow", "week", "days_n", "next_week", "by_day", "on_day", "month")
_WINDOW_NUM = {**{w: n for w, n in _NUM_WORDS.items() if w not in ("a", "an", "a couple of", "zero")},
               "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
               "twenty one": 21, "twenty two": 22, "twenty three": 23, "twenty four": 24, "twenty five": 25,
               "twenty six": 26, "twenty seven": 27, "twenty eight": 28, "twenty nine": 29, "thirty": 30,
               "thirty one": 31}


def resolve_window(text, today: date) -> Window | None:
    """A span of days as it is said ("today", "this week", "the next ten days", "next week", "by friday", "on friday",
    "this month"), from the owner's day; None when it is not one of these whole phrases. Pure; never raises."""
    if not isinstance(text, str):
        return None
    t = re.sub(r"\s+", " ", text.strip().lower()[:80]).strip().rstrip("?.!").strip()
    t = t.replace("-", " ")
    if not t:
        return None
    day = timedelta(days=1)
    if t in ("today", "tonight"):
        return Window("today", today, today, True)
    if t == "tomorrow":
        return Window("tomorrow", today + day, today + day, False)
    t = re.sub(r"^(?:in|within|over) (?=the next )", "", t)      # "in the next week", "within the next ten days"
    if t in ("this week", "the next week", "by next week", "before next week"):     # "by next week": before next week begins
        return Window("week", today, today + 7 * day, True)
    m = re.fullmatch(r"the next ([0-9]{1,2}|[a-z]+(?: [a-z]+)?) days?", t)
    if m:
        n = int(m.group(1)) if m.group(1).isdigit() else _WINDOW_NUM.get(m.group(1))
        if n == 7:                                                  # seven days is the week, however it is worded
            return Window("week", today, today + 7 * day, True)
        if n is not None and 1 <= n <= 31:
            return Window("days_n", today, today + n * day, True)
        return None
    if t in ("next week", "the week after"):
        return Window("next_week", today + 8 * day, today + 14 * day, False)
    if t in ("the end of the week", "end of the week", "by the end of the week"):
        return Window("by_day", today, today + timedelta(days=(6 - today.weekday()) % 7), True)
    if t in ("this month", "by the end of the month", "the end of the month", "end of the month"):
        nxt = date(today.year + 1, 1, 1) if today.month == 12 else date(today.year, today.month + 1, 1)
        return Window("month", today, nxt - day, True)
    m = re.fullmatch(r"(by|before|until|till) (.+)", t)
    if m:
        d = resolve_spoken(m.group(2), today)
        return Window("by_day", today, d, True) if d is not None and d >= today else None
    if t.startswith(("next month", "the start of next month", "the beginning of next month")):
        return None
    body = t[3:] if t.startswith("on ") else t
    d = resolve_spoken(body, today)
    return Window("on_day", d, d, False) if d is not None and d >= today else None


# --- the days the calendar shows (calendar edit and Talk, 2026-11-28, design §5.1, §5.2) -----------------------------------
# Words naming the day the owner selected on the calendar, or the days it shows, said while he talks from the Calendar tab.
# Neither `resolve_spoken` nor `resolve_window` reads them (Review's readers are unchanged); the matcher takes them in Assist
# mode only (`match._slot`), and the caller reads them against the screen the page sent with the turn (`screen_window`).
SCREEN_DAY = ("this day", "that day", "the day on screen")
SCREEN_SPAN = ("on screen", "the days on screen", "these days")
SCREEN_KEY = "screen"                      # a window over the days on screen from today: a key `resolve_window` never gives
SCREEN_PROBLEMS = ("no_screen", "no_screen_day", "day_passed")
SCREEN_MAX_DAYS = 400                      # the longest span a screen may hold, its first day to its last (`api.say_body`)
_ISO_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def screen_word(text, *, window: bool = False) -> str | None:
    """"day" for a SCREEN_DAY word, "span" for a SCREEN_SPAN word (case and outer or doubled spaces aside), else None. With
    `window` (a window's words: "what's due on this day"), a SCREEN_DAY word may carry a leading "on " (the lead's ruling after
    V1's review); a SCREEN_SPAN word never does ("on on screen" is none)."""
    if not isinstance(text, str):
        return None
    t = " ".join(text.lower().split())
    if window and t.startswith("on ") and t[3:] in SCREEN_DAY:
        return "day"
    return "day" if t in SCREEN_DAY else "span" if t in SCREEN_SPAN else None


def iso_day(v) -> date | None:
    """A `YYYY-MM-DD` string as a date, or None (anything else, or no such day)."""
    if not isinstance(v, str) or not _ISO_DAY.fullmatch(v):
        return None
    try:
        return date.fromisoformat(v)
    except ValueError:
        return None


def screen_span(screen) -> tuple[date, date, date | None] | None:
    """(first day, last day, selected day or None) of a screen as `api.say_body` keeps it ({from, to, day}), or None for no
    screen or one whose days cannot be read in order."""
    if not isinstance(screen, dict):
        return None
    frm, to = iso_day(screen.get("from")), iso_day(screen.get("to"))
    if frm is None or to is None or frm > to:
        return None
    day = iso_day(screen.get("day"))
    return frm, to, day if day is not None and frm <= day <= to else None


def screen_day(screen) -> date | None:
    """The day selected on the screen, or None (no screen, or no day selected)."""
    got = screen_span(screen)
    return got[2] if got is not None else None


def screen_window(text, screen, today: date) -> "Window | str | None":
    """A screen word read against the screen: None when `text` is no screen word (a window's: "on this day" is one); else a
    Window, or the problem (one of SCREEN_PROBLEMS). A SCREEN_DAY word is the selected day as "on <day>" reads it
    (`no_screen_day` with none selected, `day_passed` before today); a SCREEN_SPAN word the days shown from today on (L8: a span that began before today is read
    from today), `SCREEN_KEY`, starting today when it began today or before (`no_screen` with no screen, `day_passed` when
    its last day is before today). Pure; never raises."""
    kind = screen_word(text, window=True)
    if kind is None:
        return None
    got = screen_span(screen)
    if kind == "day":
        d = got[2] if got is not None else None
        if d is None:
            return "no_screen_day"
        return Window("on_day", d, d, False) if d >= today else "day_passed"
    if got is None:
        return "no_screen"
    frm, to, _ = got
    if to < today:
        return "day_passed"
    start = max(frm, today)
    return Window(SCREEN_KEY, start, to, start == today)


# --- a span of time as the owner says it (task stats 1v, stats by voice) -----------------------------------------------------
# Beside `resolve_spoken` (a day) and `resolve_window` (days ahead): a span that has passed, for the stats. Each reads its own
# words; none of the three is changed by the others.

@dataclass(frozen=True)
class Span:
    period: str            # an id of definitions.PERIODS: this_week, last_week, this_month, last_month, last_12_months, all, custom
    frm: date | None       # None only for all time
    to: date               # never after today


NamedSpan = tuple[frozenset, date, date]      # (the heard keys, start, end), from definitions.named_spans
_PERIOD_LEAD = re.compile(r"^(?:in|during|for|over) ")
_UNITS_MAX = {"day": 366, "week": 52, "month": 24}


def span_words(text) -> str:
    """An utterance as the span reader reads it: lower case, hyphens as spaces, punctuation off, spaces collapsed ("" for a
    non-string or anything over 80 characters)."""
    if not isinstance(text, str) or len(text) > 80:
        return ""
    t = re.sub(r"[-‐-―]", " ", text.lower())
    t = re.sub(r"[^\w\s]", "", t)
    return re.sub(r"\s+", " ", t).strip()


def span_key(text) -> str:
    """A named span's key: `span_words`, then one leading "the" off (so "the term" and "term" are one key)."""
    t = span_words(text)
    return t[4:] if t.startswith("the ") else t


def _month_end(y: int, m: int) -> date:
    return (date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)) - timedelta(days=1)


def _months_back(today: date, n: int) -> date:
    """The day after the same day `n` months back (clamped to that month's end): the first day of "the last n months"."""
    k = today.year * 12 + today.month - 1 - n
    y, m = divmod(k, 12)
    return date(y, m + 1, min(today.day, _month_end(y, m + 1).day)) + timedelta(days=1)


def _month_span(y: int, m: int, today: date):
    """A whole calendar month (to today when it is this month); "future" when it starts after today."""
    first = date(y, m, 1)
    if first > today:
        return "future"
    if (y, m) == (today.year, today.month):
        return Span("this_month", first, today)
    prev = today.replace(day=1) - timedelta(days=1)
    return Span("last_month" if (y, m) == (prev.year, prev.month) else "custom", first, _month_end(y, m))


def _cut(frm: date, to: date, today: date):
    """A span cut at today; "future" when it lies wholly after today."""
    if frm > today:
        return "future"
    return Span("custom", frm, min(to, today))


def _read_period(t: str, today: date, ws: int, spans) -> "Span | str | None":
    day = timedelta(days=1)
    week0 = today - timedelta(days=(today.weekday() - ws) % 7)
    if t == "today":
        return Span("custom", today, today)
    if t == "yesterday":
        return Span("custom", today - day, today - day)
    if t == "this week":
        return Span("this_week", week0, today)
    if t == "last week":
        return Span("last_week", week0 - 7 * day, week0 - day)
    if t in ("the week before", "the week before last"):
        return Span("custom", week0 - 14 * day, week0 - 8 * day)
    if t == "this month":
        return Span("this_month", today.replace(day=1), today)
    if t == "last month":
        end = today.replace(day=1) - day
        return Span("last_month", end.replace(day=1), end)
    if t == "this year":
        return Span("custom", date(today.year, 1, 1), today)
    if t == "last year":
        return Span("custom", date(today.year - 1, 1, 1), date(today.year - 1, 12, 31))
    if t in ("all time", "ever"):
        return Span("all", None, today)
    if t in _MONTH_WORDS:
        m = _MONTHS3.index(t[:3]) + 1
        return _month_span(today.year if m <= today.month else today.year - 1, m, today)
    mt = re.fullmatch(r"([a-z]+) ([0-9]{4})", t)
    if mt and mt.group(1) in _MONTH_WORDS:
        return _month_span(int(mt.group(2)), _MONTHS3.index(mt.group(1)[:3]) + 1, today)
    mt = re.fullmatch(r"(?:the )?(?:last|past) ([0-9]{1,3}|[a-z]+(?: [a-z]+){0,2}?) (day|week|month)s?", t)
    if mt:
        n = int(mt.group(1)) if mt.group(1).isdigit() else _NUM_WORDS.get(mt.group(1))
        unit = mt.group(2)
        if n is None or not 1 <= n <= _UNITS_MAX[unit]:
            return None
        if unit == "month" and n == 12:
            return Span("last_12_months", today - 364 * day, today)
        if unit == "month":
            return Span("custom", _months_back(today, n), today)
        return Span("custom", today - (n * (7 if unit == "week" else 1) - 1) * day, today)
    mt = re.fullmatch(r"since ([a-z]+)", t)
    if mt and mt.group(1) in _WEEKDAY_WORDS:
        wd = WEEKDAYS.index(mt.group(1)[:3])
        return Span("custom", today - timedelta(days=(today.weekday() - wd) % 7), today)
    if mt and mt.group(1) in _MONTH_WORDS:
        m = _MONTHS3.index(mt.group(1)[:3]) + 1
        return Span("custom", date(today.year if m <= today.month else today.year - 1, m, 1), today)
    key = t[4:] if t.startswith("the ") else t
    for keys, start, end in spans or ():
        if key in keys or t in keys:
            return _cut(start, end, today)
    return None


def resolve_period(text, today: date, *, week_start: int = 0, spans: tuple = ()) -> "Span | str | None":
    """A span that has passed, as the owner says it in ONE whole utterance (stats by voice): "today", "yesterday", "this week",
    "last week", "the week before (last)", "this month", "last month", a month ("october", "oct", "october 2025"), "this year",
    "last year", "the last / past N days | weeks | months" (digits or words; at most 366 days, 52 weeks, 24 months), "since
    <weekday>", "since <month>", "all time", "ever", or a named span (`spans`, from definitions.named_spans). One lead word off
    (in, during, for, over). Weeks begin on `week_start` (0 Monday .. 6 Sunday). A span running past today is cut at today;
    one wholly after it is the string "future"; anything else is None. Pure; never raises."""
    try:
        t = span_words(text)
        t = _PERIOD_LEAD.sub("", t, count=1)
        if not t:
            return None
        ws = week_start if isinstance(week_start, int) and not isinstance(week_start, bool) and 0 <= week_start <= 6 else 0
        return _read_period(t, today, ws, spans)
    except (ValueError, OverflowError, TypeError, AttributeError):
        return None
