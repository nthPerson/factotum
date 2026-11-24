"""A task added by voice (the assistant's design §5.7, stage 3; Planner's calls 12, 13 and 19). Pure: no database, no clock of
its own, nothing written.

`parse` reads what the owner said after an add lead ("add a task to …", "remind me to …"): a trailing day ("by Thursday",
"on Friday", "tomorrow") through `dates.resolve_spoken`, a trailing time ("at seven", "at 7 pm") through `match.clock`, or a
day then a time ("tomorrow at nine"), are read off the END; everything before them is the name, exactly as he said it (only
the outer spaces and a final , . ; : trimmed). A day said is the task's due (soft); a time is a reminder only.

`dictated` is the check on the model path (`add_task`): the name written into a task is the owner's own run of words in the
heard text of that turn, found by normalising (`match.normalise`) a run of his words and comparing it with the model's words
normalised. What it returns is that run of HIS text, the same string the check was made on, never the model's string.
`negated_before` holds such a run back when his word right before it is a negation ("don't" before "pay the invoice"): a card."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .. import dates
from . import match

LEADS = ("add a task to", "add a task", "new task", "remind me to")
NAME_MAX = 200
HEARD_MAX = 600                     # a heard text is at most 300 characters (turns.HEARD_CAP); this bounds the search all the same
_TRIM = " ,.;:"
_DAY_WORDS_MAX = 5                  # "the first of december", "two weeks from now", "the day after tomorrow"
_TIME_WORDS_MAX = 6                 # "quarter to eight in the evening"


@dataclass(frozen=True)
class Capture:
    name: str
    due: str | None                 # YYYY-MM-DD: the day said, soft
    fire_at: str | None             # YYYY-MM-DDTHH:MM in the owner's zone, no offset: the reminder, when a time was said and is ahead
    day_said: bool
    time_said: bool


def _words(s: str) -> list[tuple[int, int, str]]:
    """(start, end, the word folded for reading: lower case, its outer punctuation off) for each run of non-space characters."""
    return [(m.start(), m.end(), m.group().strip(".,;:!?").lower()) for m in re.finditer(r"\S+", s)]


def _day(words: list[str], today: date) -> date | None:
    """The day these words name, when they are a day said at the end: "by <day>", "on <day>" or a bare day; never one that
    another lead word opens ("for friday", "about monday": those are the name's own words), never a day before today."""
    if not words:
        return None
    if words[0] in ("by", "on"):
        words = words[1:]
        if not words:
            return None
    text = " ".join(words)
    if dates._LEAD.match(text + " "):
        return None
    d = dates.resolve_spoken(text, today)
    return d if d is not None and d >= today else None


def _ambiguous(text: str) -> int | None:
    """The hour as said (1 to 11) when the time names no part of the day ("at seven", "at half past six"), else None."""
    am = match.clock(text + " am")
    return am[0] if am is not None and 1 <= am[0] <= 11 else None


def _fire(text: str, day: date | None, today: date, now: datetime) -> str | None:
    """The reminder's time (Planner's call 19). No day: the next such time ahead, and a bare hour 1 to 11 is the next of h:00
    and h+12:00 today, else tomorrow at h:00. A day said: that day at the clock's own reading (today: the next ahead of the
    two), and None when it has passed."""
    hm = match.clock(text)
    if hm is None:
        return None
    h, m = hm
    bare = _ambiguous(text)
    on = day or today
    hours = [bare, bare + 12] if bare is not None and on == today else [h]
    for hh in hours:
        t = datetime(on.year, on.month, on.day, hh, m)
        if t > now:
            return t.isoformat(timespec="minutes")
    if day is not None:
        return None
    t = datetime(today.year, today.month, today.day, bare if bare is not None else h, m) + timedelta(days=1)
    return t.isoformat(timespec="minutes")


def parse(said: str, *, lead: str, today: date, now: datetime) -> Capture | str:
    """What the owner said after `lead` (one of LEADS) as a task: a Capture, or "empty" (no name is left) or "long" (a name over
    NAME_MAX). `today` is the owner's day and `now` his local time (an offset, if any, is ignored)."""
    if lead not in LEADS:
        raise ValueError(f"not an add lead: {lead!r}")
    if not isinstance(said, str):
        return "empty"
    now = now.replace(tzinfo=None)
    s = said.strip().rstrip(_TRIM).rstrip()
    ws = _words(s)
    folded = [w for _, _, w in ws]
    cut, due, fire, time_said = len(ws), None, None, False
    for i in range(len(ws) - 2, max(-1, len(ws) - 2 - _TIME_WORDS_MAX), -1):          # "… at <time>", the rightmost that reads
        if folded[i] != "at":
            continue
        text = " ".join(folded[i + 1:])
        if match.clock(text) is None:
            continue
        cut, time_said = i, True
        for k in range(min(_DAY_WORDS_MAX + 1, i), 0, -1):                              # "<day> at <time>": the longest day that reads
            d = _day(folded[i - k:i], today)
            if d is not None:
                cut, due = i - k, d
                break
        fire = _fire(text, due, today, now)
        break
    if not time_said:
        for k in range(min(_DAY_WORDS_MAX + 1, len(ws)), 0, -1):                        # "… <day>", the longest that reads
            d = _day(folded[len(ws) - k:], today)
            if d is not None:
                cut, due = len(ws) - k, d
                break
    name = (s[:ws[cut][0]] if cut < len(ws) else s).strip().rstrip(_TRIM).strip()
    if not name:
        return "empty"
    if len(name) > NAME_MAX:
        return "long"
    return Capture(name=name, due=due.isoformat() if due else None, fire_at=fire, day_said=due is not None, time_said=time_said)


def dictated(words: str, heard: str | None) -> str | None:
    """The owner's own run of words in `heard` whose normalised form is `words`' normalised form, as he said it (his capitals,
    outer spaces and a final , . ; : trimmed); the shortest such run, the first one heard; None when there is none (a word he
    did not say, his words in another order, a word between them) or when `words` normalise to nothing. The check is made on
    the very string returned."""
    if not isinstance(words, str) or not isinstance(heard, str):
        return None
    want = match.normalise(words)
    if not want:
        return None
    h = heard[:HEARD_MAX]
    ws = _words(h)
    best = None
    for i in range(len(ws)):
        for j in range(i, len(ws)):
            if best is not None and j - i >= best[0]:
                break
            run = h[ws[i][0]:ws[j][1]].strip().rstrip(_TRIM).strip()
            if run and match.normalise(run) == want:
                best = (j - i, run)
                break
    return best[1] if best else None


NEGATIONS = frozenset({"dont", "not", "never", "no", "cannot", "cant", "wont", "shouldnt", "mustnt"})


def negated_before(words: str, heard: str | None) -> bool:
    """True when a run of the owner's words in `heard` that reads as `words` (as `dictated` finds one) comes right after a
    negation word of his (`NEGATIONS`, the word read through `match.normalise`: "don't", "Don't", "not" of "do not", "never",
    "can't" …): "don't pay the invoice" heard and "pay the invoice" passed is the opposite of what he said, so the model's add
    is a card, never a task made at once. A run that starts with the negation itself is his own words (False), and so is one
    whose negation is not the word right before it."""
    if not isinstance(words, str) or not isinstance(heard, str):
        return False
    want = match.normalise(words)
    if not want:
        return False
    h = heard[:HEARD_MAX]
    ws = _words(h)
    for i in range(1, len(ws)):
        if match.normalise(h[ws[i - 1][0]:ws[i - 1][1]]) not in NEGATIONS:
            continue
        for j in range(i, len(ws)):
            run = h[ws[i][0]:ws[j][1]].strip().rstrip(_TRIM).strip()
            if run and match.normalise(run) == want:
                return True
    return False


def fields_of(c: Capture, *, project: str | None = None) -> tuple[dict, list[dict]]:
    """(the create's fields for `by_hand.add`, its reminders): the name, the day said as a soft due, a project when one was
    matched to a configured name; one reminder at `fire_at` when there is one."""
    f: dict = {"name": c.name}
    if c.due:
        f["due"] = c.due
    if project:
        f["project"] = project
    return f, ([{"fire_at": c.fire_at}] if c.fire_at else [])
