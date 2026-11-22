"""The matcher for Review aloud's listening: one whole utterance in, a command, a yes or no, or an option of the item in
front out, and None for everything else. Pure: no database, no config, no I/O. It never reads part of a sentence, and an
option is matched only by words that are fixed here or in `spoken.TEMPLATES`, so what a stranger wrote (a card's name, a
mail's text) never becomes a command."""
from __future__ import annotations

import re
import dataclasses
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from factotum import dates, spoken

MAX_CHARS = 300

NOISE = frozenset({"", "you", "thank you", "thanks", "bye", "bye bye", "so"})
LEAD = ("okay so", "ok so", "can you", "could you", "would you", "um", "uh", "er", "erm", "hmm", "oh", "so", "hey",
        "please", "just")
TRAIL = ("thank you", "please", "thanks", "then")

YES_PLAIN = frozenset({"yes", "yeah", "yep", "yup", "yes please", "do it", "go ahead", "please do"})
SOFT = frozenset({"ok", "okay", "right", "sure", "correct", "thats right"})
YES = YES_PLAIN | SOFT
NO = frozenset({"no", "nope", "no thanks", "dont", "cancel", "never mind", "not that", "wrong"})
NO_ASKED = frozenset({"leave them", "leave it", "leave them for the screen", "not now"})     # a no only inside a question ("…or leave them for the screen?"); outside one "not now" is a Later

COMMANDS = {
    "stop": {"stop", "stop reading", "thats all", "thats it", "thats everything", "quit", "end review", "im done", "were done",
             "thats all for now", "thats it for now", "stop it", "lets stop"},      # "let's stop" normalises to "lets stop"
    "pause": {"pause", "wait", "hold on"},
    "repeat": {"repeat", "repeat that", "again", "say that again", "read it again", "read that again", "what was that",
               "pardon", "come again", "what was the question", "repeat the question", "say it again", "what was the question again"},
    "next": {"next", "next one", "skip", "skip it", "skip this", "skip this one", "pass", "move on"},
    "back": {"back", "go back", "previous", "the one before"},
    "one_by_one": {"one by one", "one at a time"},
    "more": {"more", "what else", "tell me more", "why", "details", "what else can you tell me", "what else can you tell me about it",
             "what else can you tell me about this", "what else can you tell me about this one",
             "what else can you tell me about this task", "tell me more about it", "tell me more about this",
             "tell me more about this task", "what else do you know", "what else do you know about it",
             "what else do you know about this task", "what else do you know about this", "tell me more about this one"},
    "undo": {"undo", "undo that", "take that back", "take it back", "scratch that"},
    "apply": {"apply", "apply them", "apply it", "apply all", "apply everything", "apply now"},
    "status": {"how many left", "how many are left", "how many more", "how much is left"},
}
CONTINUE = frozenset({"keep going", "continue", "go on", "carry on"})
# B1 (whole-stage review): a courtesy word in front of a whole COMMAND ("thanks, that's all", "ok that's it") is taken off for
# the commands only, never before an option's words ("ok keep it" stays what it was).
COURTESY = ("thank you", "thanks", "okay", "ok", "alright", "all right")
# Sounds a listener makes and words the recogniser invents from them: by voice, a whole utterance of one of these is noise and
# never a sentence for Claude (`turns._turn`); compared on the cleaned words and on the normalised ones ("uh huh" normalises
# to "huh", "okay then" to "okay").
BACKCHANNEL = frozenset({"mm hmm", "uh huh", "you know", "i see", "thank you so much", "thank you very much", "thanks for watching",
                         "okay then", "all right", "alright"})

SYNONYMS = {
    "keep": {"keep", "keeper", "keep it", "keep this", "keep this one", "still on"},
    "done": {"done", "its done", "thats done", "mark it done", "mark done", "finished", "completed", "i did it",
             "already done"},
    "drop": {"drop", "drop it", "drop this", "drop this one", "forget it", "not doing it"},
    "create": {"create", "create it", "make it", "add it"},
    "dismiss": {"dismiss", "dismiss it", "not a task", "ignore it"},
    "keep_all": {"keep all", "keep them", "keep them all", "keep all of them", "keep"},
}
# The direction a person says: on or off. The item's own option carries one direction (its template words); a phrase of
# the other direction is not an answer to it.
PHRASES = {
    "pin": {True: {"pin", "pin it", "pin to top"}, False: {"unpin", "unpin it", "take it off"}},
    "longterm": {True: {"long term", "make it long term"}, False: {"not long term"}},
}

# One small word the ear puts in front of a short answer ("and keep.", "is stop.", "the drop."): measured 2026-11-21
# (docs/superpowers/research/2026-11-20-review-aloud/one-word.md). Taken off once, only at the start, only when the rest is
# an option of the item or a fixed command; never before a yes, a no, a day, a Later with a day, a reminder or a time.
# A filler `normalise` takes off (LEAD: "oh", "uh", "um" …) comes off before it, so "oh and keep" and "uh and keep" lose two
# words in all and are a loose keep; a close said so ("uh and done") is still asked first by voice (`turns._turn`).
EAR_LEAD = frozenset({"and", "is", "the", "a", "so", "oh"})

_LATER = re.compile(r"(?:later|snooze it|snooze|put it off(?: until| till)?|not now(?: until| till)?)"
                    r"(?: (?P<day>.{1,60}))?")
_REMIND = re.compile(r"remind me(?: about it| about this)?(?: (?P<rest>.{1,60}))?")


@dataclass(frozen=True)
class Match:
    kind: str
    option: str | None = None
    day: str | None = None
    on: bool | None = None
    at: str | None = None
    move: str | None = None
    words: str = ""
    loose: bool = False                  # True when EAR_LEAD had to be taken off for the match


def _clean(text: str) -> str:
    text = re.sub("[\u2010-\u2015-]", " ", text)
    return re.sub(r" +", " ", re.sub(r"[^a-z0-9: ]", "", text)).strip()


def normalise(text: str) -> str:
    if not isinstance(text, str):
        return ""
    t = text[:MAX_CHARS].lower()
    t = t.replace("a.m.", "am").replace("p.m.", "pm")
    t = re.sub("[‘’‛ʼ]", "'", t)
    t = re.sub(r"\b([1-9]|[12][0-9]|3[01])(?:st|nd|rd|th)\b",
               lambda m: dates.ordinal_words(int(m.group(1))), t)
    t = _clean(t)
    changed = True
    while changed and t:
        changed = False
        for f in LEAD:
            if t == f:
                continue
            if t.startswith(f + " ") and not (f == "please" and t == "please do"):
                t, changed = t[len(f) + 1:].strip(), True
                break
        for f in TRAIL:
            if t != f and t.endswith(" " + f):
                t, changed = t[: -len(f) - 1].strip(), True
                break
    return "" if t in NOISE else t


_HOURS = {w: i + 1 for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split())}
_ONES = {w: i + 1 for i, w in enumerate("one two three four five six seven eight nine".split())}
_TEENS = {w: 10 + i for i, w in enumerate("ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen "
                                          "nineteen".split())}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50}
_MIN_WORDS: dict[str, int] = {}
_MIN_WORDS.update(_TEENS)
for _t, _v in _TENS.items():
    _MIN_WORDS[_t] = _v
    for _o, _n in _ONES.items():
        _MIN_WORDS[f"{_t} {_o}"] = _v + _n
        _MIN_WORDS[f"{_t}{_o}"] = _v + _n
for _o, _n in _ONES.items():
    _MIN_WORDS[f"oh {_o}"] = _n
_MARKER = re.compile(r"^(?P<body>.{1,40}?) ?(?P<m>am|pm|in the morning|in the afternoon|in the evening|tonight)$")


def _hour(tok: str) -> int | None:
    if re.fullmatch(r"[0-9]{1,2}", tok):
        return int(tok)
    return _HOURS.get(tok)


def _minutes(s: str) -> int | None:
    if re.fullmatch(r"[0-9]{2}", s):
        n = int(s)
        return n if n < 60 else None
    return _MIN_WORDS.get(s)


def _to24(h: int, marker: str | None) -> int | None:
    if marker in ("am", "in the morning"):
        return None if not 1 <= h <= 12 else h % 12
    if marker in ("pm", "in the afternoon", "in the evening", "tonight"):
        return None if not 1 <= h <= 12 else h % 12 + 12
    if 13 <= h <= 23:
        return h
    if not 1 <= h <= 12:
        return None
    return h if 7 <= h <= 12 else h + 12


def clock(text: str) -> tuple[int, int] | None:
    t = _clean(str(text).lower()[:80].replace("a.m.", "am").replace("p.m.", "pm")) if isinstance(text, str) else ""
    if not t:
        return None
    if t in ("noon", "midday"):
        return (12, 0)
    marker = None
    m = _MARKER.match(t)
    if m:
        t, marker = m.group("body").strip(), m.group("m")
    if marker is None and t in ("noon", "midday"):
        return (12, 0)
    mm = re.fullmatch(r"(half past|quarter past|quarter to) ([0-9a-z]{1,8})", t)
    if mm:
        h = _hour(mm.group(2))
        h24 = _to24(h, marker) if h is not None else None
        if h24 is None:
            return None
        if mm.group(1) == "half past":
            return (h24, 30)
        if mm.group(1) == "quarter past":
            return (h24, 15)
        return ((h24 - 1) % 24, 45)
    mm = re.fullmatch(r"([0-9]{1,2}):([0-9]{2})", t)
    if mm:
        h, mi = int(mm.group(1)), int(mm.group(2))
        h24 = _to24(h, marker)
        return (h24, mi) if h24 is not None and mi < 60 else None
    parts = t.split(" ", 1)
    h = _hour(parts[0])
    if h is None:
        return None
    h24 = _to24(h, marker)
    if h24 is None:
        return None
    if len(parts) == 1:
        return (h24, 0)
    mi = _minutes(parts[1])
    return (h24, mi) if mi is not None else None


def _template_words() -> frozenset[str]:
    out = set()
    for k, v in spoken.TEMPLATES.items():
        if not k.startswith("o_") or not isinstance(v, str):
            continue
        if "{nth}" in v:
            for n in range(1, 10):
                out.add(_clean(v.format(nth=dates.ordinal_words(n)).lower()))
        else:
            out.add(_clean(v.lower()))
    return frozenset(out)


TEMPLATE_WORDS = _template_words()
_W = {k: _clean(spoken.TEMPLATES[k].lower()) for k in ("o_pin", "o_unpin", "o_longterm", "o_not_longterm")}
PHRASES["pin"][True].add(_W["o_pin"])
PHRASES["pin"][False].add(_W["o_unpin"])
PHRASES["longterm"][True].add(_W["o_longterm"])
PHRASES["longterm"][False].add(_W["o_not_longterm"])
_OFFERS = {"pin": {_W["o_pin"]: True, _W["o_unpin"]: False},
           "longterm": {_W["o_longterm"]: True, _W["o_not_longterm"]: False}}


def _said_dir(i: str, t: str) -> bool | None:
    for on, ws in PHRASES[i].items():
        if t in ws:
            return on
    return None


def _remind(rest: str | None, today: date, now: datetime) -> Match | None:
    if not rest:
        return None
    if rest.startswith("at "):
        day_s, time_s = "", rest[3:]
    elif " at " in rest:
        day_s, _, time_s = rest.rpartition(" at ")
    else:
        return None
    hm = clock(time_s)
    if hm is None:
        return None
    d = today
    if day_s:
        d = dates.resolve_spoken(day_s, today)
        if d is None:
            return None
    at = datetime(d.year, d.month, d.day, hm[0], hm[1])
    if at <= now.replace(tzinfo=None):
        return None
    return Match("remind", at=at.strftime("%Y-%m-%dT%H:%M"))


_DAY_LEAD = re.compile(r"^(?:until|till|on) ")


def backchannel(text: str) -> bool:
    """The whole utterance is one of BACKCHANNEL, read as cleaned (lower case, marks and hyphens out) and as normalised."""
    if not isinstance(text, str):
        return False
    return _clean(text[:MAX_CHARS].lower().replace("’", "'")) in BACKCHANNEL or normalise(text) in BACKCHANNEL


def day(text: str, today: date) -> str | None:
    """The whole utterance as a day for Later, the answer to "Which day?": its words as said (normalised, a leading
    "until", "till" or "on" taken off) when `dates.resolve_spoken` reads them, else None. Never a part of a sentence."""
    t = _DAY_LEAD.sub("", normalise(text)).strip()
    if not t or dates.resolve_spoken(t, today) is None:
        return None
    return t


def _loose_ok(r: Match, rest: str) -> bool:
    """The kinds an ear's extra word may be taken off for: an option of the item (not the suggested answer, which a yes
    makes, and not a Later with a day) or a fixed command spelled in COMMANDS / CONTINUE. Never a yes, a no, a day, a
    reminder or a time."""
    if r.kind == "decide":
        return r.option not in (None, "rec") and r.day is None
    if r.kind == "beside":
        return True
    if r.kind == "move":
        return r.move in COMMANDS and rest in COMMANDS[r.move]
    if r.kind in COMMANDS:
        return rest in COMMANDS[r.kind]
    if r.kind == "continue":
        return rest in CONTINUE
    return False                         # yes, no, remind, remind_unclear and anything else


def match(text: str, *, options: list[dict] | None, state: str, question: bool, today: date, now: datetime) -> Match | None:
    """The whole utterance's match, else with one EAR_LEAD word taken off the front (`loose`, `_loose_ok`), else None. The
    fillers `normalise` takes off go first, so "oh and keep" is a loose keep with two words off in all; a close said so is
    still asked first by voice."""
    t = normalise(text)
    if not t:
        return None
    r = _match(t, options=options, state=state, question=question, today=today, now=now)
    if r is not None:
        return r
    words = t.split(" ")
    if len(words) < 2 or words[0] not in EAR_LEAD:
        return None
    rest = " ".join(words[1:])
    r = _match(rest, options=options, state=state, question=question, today=today, now=now)
    if r is None or not _loose_ok(r, rest):
        return None
    return dataclasses.replace(r, loose=True)


def _match(t: str, *, options: list[dict] | None, state: str, question: bool, today: date, now: datetime) -> Match | None:
    opts = [o for o in (options or []) if isinstance(o, dict) and isinstance(o.get("id"), str)]
    ids = {o["id"] for o in opts}

    def M(kind, **kw):
        return Match(kind, words=t, **kw)

    if question:
        if t in YES:
            return M("yes")
        if t in NO or t in NO_ASKED:
            return M("no")
    bare = next((t[len(c) + 1:].strip() for c in COURTESY if t.startswith(c + " ")), None)
    for kind, ws in COMMANDS.items():
        if t in ws or (bare and bare in ws):
            if kind in ("next", "back", "one_by_one"):
                if kind == "one_by_one" and "keep_all" not in ids:
                    continue
                return M("move", move=kind)
            return M(kind)
    if state in ("end", "empty") and (t in NO or t in NO_ASKED):
        return M("stop")                                   # the ending says "Say apply to apply them, or stop to leave them for the screen."
    if state in ("end", "empty") and t in YES_PLAIN:
        return M("apply")                                  # a plain yes there is apply, which reads back and asks its own question
    if state == "checkpoint":
        if t in CONTINUE or t in YES:
            return M("continue")
        if t in NO:
            return M("stop")
        return None
    if t in YES_PLAIN:
        return M("decide", option="rec") if "rec" in ids else M("yes")
    if t in NO:
        return M("no")
    if "later" in ids:
        m = _LATER.fullmatch(t)
        if m:
            day = m.group("day")
            if day:
                day = re.sub(r"^(?:until|till) ", "", day).strip()
            if day in (None, "", "it", "with a day"):
                return M("decide", option="later")
            if dates.resolve_spoken(day, today) is None:
                return None
            return M("decide", option="later", day=day)
    if "pin" in ids:
        m = _REMIND.fullmatch(t)
        if m:
            r = _remind(m.group("rest"), today, now)
            return r and M("remind", at=r.at) or M("remind_unclear")
    hits: list[tuple[str, str | None, bool | None]] = []
    for o in opts:
        i = o["id"]
        own = _clean(str(o.get("words") or "").lower())
        if i in PHRASES:
            offered = _OFFERS[i].get(own)
            said = _said_dir(i, t)
            if offered is not None and said is not None and said == offered:
                hits.append((i, own, said))
            continue
        ok = (own in TEMPLATE_WORDS and t == own) or t in SYNONYMS.get(i, ())
        if ok:
            hits.append((i, own, None))
    if len({h[0] for h in hits}) != 1:
        return None
    i, own, _ = hits[0]
    if i in ("pin", "longterm"):
        return M("beside", option=i, on=_said_dir(i, t))
    if i == "undecide":
        return M("undo")
    return M("decide", option=i)
