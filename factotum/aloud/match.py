"""The matcher for Review aloud's listening: one whole utterance in, a command, a yes or no, or an option of the item in
front out, and None for everything else. Pure: no database, no config, no I/O. It never reads part of a sentence, and an
option is matched only by words that are fixed here or in `spoken.TEMPLATES`, so what a stranger wrote (a card's name, a
mail's text) never becomes a command."""
from __future__ import annotations

import math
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
    # task stats 1f: a follow-up question's answers (their own words are the `o_` templates). Read only for an option of
    # that id, which only a follow-up of its kind offers; none is a command, a yes, a no or another option's words.
    "under_30": {"half an hour", "less than half an hour", "under thirty minutes", "a few minutes", "ten minutes", "fifteen minutes",
                 "twenty minutes"},
    "hour": {"an hour", "one hour", "about one hour", "an hour or so"},
    "few_hours": {"few hours", "a couple of hours", "two hours", "three hours", "four hours", "several hours"},
    "day": {"a day", "one day", "all day", "a whole day", "a full day"},
    "few_days": {"few days", "a couple of days", "two days", "three days", "several days"},
    "week_plus": {"a week", "about a week", "more than a week", "a couple of weeks", "two weeks", "weeks"},
    "unsure": {"no idea", "i dont know", "dont know", "i dont remember", "cant remember"},
    "not_needed": {"not needed", "no longer needed", "didnt need it", "it wasnt needed"},
    "someone_else": {"somebody else did it", "someone else", "someone else took it"},
    "no_time": {"no time", "ran out of time", "out of time", "too busy"},
    "decided_against": {"i decided against it", "changed my mind", "decided not to", "not worth it"},
    "not_real": {"not a real task", "a duplicate", "duplicate", "a mistake", "wrong task"},
    # task stats 1t: a tag question's answers. Read only for an option of that id, which only a tag question offers; "yes" and
    # "no" here are the first small rule's (a standing question still takes them first, `_match`)
    "right": {"yes", "yeah", "yep", "correct", "thats right", "thats correct", "its right"},
    "not_right": {"no", "nope", "wrong", "thats wrong", "its wrong", "not quite", "incorrect"},
    "none": {"none", "nothing fits", "none fits", "no kind", "none of those"},
}
# A suggested link's answers (2026-11-29), keyed by the answer's NAME (the option id is `<name>:<evidence id>`; these names are
# `review_decide.LINK_ANSWERS`', written here because this module reads no other Factotum module but `dates` and `spoken`).
# Read only for an option of one of these names, and only on an item with one suggested link (one option of that name, one
# Not related): with two, only the ordinal template words answer. Never read for any other id ("dismiss:<E>" is a
# proposal's, and the card phrases of SYNONYMS["dismiss"] are not its words). Today's "a step of it" and "waits on it" stay
# sayable here with today's meaning. Not part of FIXED: they are read only on an item offering a link answer, and a tag
# question (the only reader of FIXED) offers none.
LINK_NAMES = ("link", "step", "has_step", "waits", "frees", "same", "not_related")
LINK_SYNONYMS = {
    "link": frozenset({"link", "link it", "link them", "link these", "theyre linked", "they are linked", "accept the link"}),
    "not_related": frozenset({"theyre not related", "they are not related", "not linked", "dont link them", "no link"}),
    "same": frozenset({"same task", "the same", "theyre the same task", "they are the same task", "its the same task"}),
    "step": frozenset({"a step of it", "its a step of it"}),
    "waits": frozenset({"waits on it", "it waits on it"}),
}
_LINK_ID = re.compile(r"([a-z_]{1,20}):([0-9]{1,12})")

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
        return r.option not in (None, "rec") and r.day is None and not (rest in YES_PLAIN and r.option.startswith("link:"))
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
    still asked first by voice. Last, and only at a time follow-up (2026-11-27): a spoken length of time (`length_answer`),
    tried only when everything above answered None, so it never takes what the table takes. Then, only at an item whose
    options name kinds of work (a tag question, 1t): a kind said by its name (`named_answer`)."""
    r = _table(text, options=options, state=state, question=question, today=today, now=now)
    if r is None and state == "item" and took_followup(options):
        r = length_answer(text, options)
    if r is None and state == "item":
        r = named_answer(text, options)
    return r


def _table(text: str, *, options: list[dict] | None, state: str, question: bool, today: date, now: datetime) -> Match | None:
    """Review's own table: the whole utterance, then the loose path (`match`'s first two steps, as they were before 2026-11-27)."""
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


def _link_names(ids) -> dict[str, int]:
    """How many options of each link answer's name the item offers ({"link": 1, "not_related": 1, …})."""
    out: dict[str, int] = {}
    for i in ids:
        m = _LINK_ID.fullmatch(i)
        if m and m.group(1) in LINK_NAMES:
            out[m.group(1)] = out.get(m.group(1), 0) + 1
    return out


def _link_yes(ids) -> str | None:
    """The `link:<E>` a plain yes means: only with no suggested answer offered, one `link:<E>` offered and a `step:<E>` of the
    same suggestion (that pair is a suggestion whose kind is not known, which has no suggested answer); else None."""
    if "rec" in ids:
        return None
    links = [i for i in ids if _LINK_ID.fullmatch(i) and i.startswith("link:")]
    return links[0] if len(links) == 1 and "step:" + links[0][len("link:"):] in ids else None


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
    if t in YES_PLAIN or t in NO:                          # the first small rule (task stats 1f, spec 4.8.8 (1)): a yes or a no that
        named = {o["id"] for o in opts if t in SYNONYMS.get(o["id"], ())}     # exactly one offered option names is that answer.
        if len(named) == 1:                                # Live since 1t (a tag question's right / not right); a standing question came first
            return M("decide", option=named.pop())
    if t in YES_PLAIN and _link_yes(ids):                  # 2026-11-29: "Link it, or not related?" has no suggested answer: yes is Link
        return M("decide", option=_link_yes(ids))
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
    lnames = _link_names(ids)
    one_link = lnames.get("not_related", 0) == 1             # one suggested link on the item: its answers' phrases are read
    for o in opts:
        if o.get("named"):                                 # 1t: a kind of work is read by `named_answer` only, after this table
            continue
        i = o["id"]
        own = _clean(str(o.get("words") or "").lower())
        if i in PHRASES:
            offered = _OFFERS[i].get(own)
            said = _said_dir(i, t)
            if offered is not None and said is not None and said == offered:
                hits.append((i, own, said))
            continue
        ok = (own in TEMPLATE_WORDS and t == own) or t in SYNONYMS.get(i, ())
        if not ok and one_link:
            lm = _LINK_ID.fullmatch(i)
            ok = bool(lm) and lm.group(1) in LINK_NAMES and lnames.get(lm.group(1)) == 1 and t in LINK_SYNONYMS.get(lm.group(1), ())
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


# --- the assistant's fast path (stage 2, design §5.5; Planner's calls 2, 11, 12, 13) ------------------------------------
# Everything below is new and is read only by `match_in`: `match` above and every table it reads are unchanged, so a Review
# session answers exactly as before. A stage-2 row is a whole normalised utterance: fixed words, or fixed words and ONE closed
# slot (two only in the plan's compounds, "plan the <nth> one for <day>": `_fit2`), or a fixed lead and the whole rest as the
# owner's own dictation (a note). A slot takes only a value from a closed set:
# `<nth>` first to tenth and last; `<num>` one to ten; `<day>` what `dates.resolve_spoken` reads; `<window>` what
# `dates.resolve_window` reads (in Assist mode only and only on a turn that carries the calendar's screen, `_screen_words`, a
# `<day>` also a `dates.SCREEN_DAY` word and a `<window>` a SCREEN_DAY word, "on" and one, or a SCREEN_SPAN word); `<minutes>` 1 to 480 minutes, or half an hour; `<remind>` a `<day>`, "at" and a `<time>`
# (`clock`) ahead of now; `<project>` only a key of the state's `projects` (an exact configured name or a `heard_as` alias,
# normalised by `project_key`), a leading "the" taken off when the whole does not name one. A task's name, a card's title or a
# mail's subject is never a slot: "pin <whatever a task is called>" is no row. Rows of later stages ("send it": stage 5) are
# not here at all; stage 3 brought the Walk rows, "step through them", the Card rows, "what's waiting" and the Capture rows.

@dataclass(frozen=True)
class Ask:
    """A stage-2 row's match (Review's rows keep answering `Match`): what was understood, never whether to ask first
    (`confirm.needs_ask` decides that). `kind`: answer | card | session | mode | ref | change | walk | view | stats (task
    stats 1v: `what` a figure for a fixed question, or a follow-up of STATS_FOLLOW, `span` its span words) | capture (a
    capture's `what` is its lead, `rest` the dictation as matched, `said` the raw text after the lead, as a note's). `nth` is 1 to 10, or -1 for
    "the last"; `day` and `window` are the words as said (normalised), read again by the caller with the date readers;
    `at` a reminder's "YYYY-MM-DDTHH:MM"; `project` the configured name; `view` a name of `views.NAMES` and `shape` "list" or
    "pick"; `rest` a note's words (normalised: what the row matched); `words` the utterance as matched (normalised, its leads
    off); `loose` when one EAR_LEAD word had to be taken off the front for the match; `said` (a note only, else None) the
    text after the note's lead exactly as given to `match_in` (capitals, apostrophes, digits, punctuation, the trailing
    words `normalise` drops, a final full stop: all kept; only outer whitespace trimmed, and a typed colon after the lead),
    the words written into the task (Ruling 14). `said` is None on a note only when its words cannot be lined up with the
    raw tokens or the lead ends inside a raw token (`_said_after`); no text tried does either (ordinals, numbers with
    commas or points, times, a.m., hyphens, apostrophes, symbols, emoji, punctuation alone, accents). The caller then asks
    again and never writes `rest`, which is only what matched."""
    kind: str
    what: str
    nth: int | None = None
    day: str | None = None
    at: str | None = None
    window: str | None = None
    minutes: int | None = None
    project: str | None = None
    view: str | None = None
    shape: str | None = None
    rest: str | None = None
    words: str = ""
    loose: bool = False
    said: str | None = None
    target: str | None = None    # a finding row's (stage 4): "asked" (the lookup's task) or "focus" (the focus now)
    span: str | None = None      # a stats row's (task stats 1v): the span words as said (normalised), or the fixed row's own
                                 # ("this week" for "how was my week"); None for none. Read again by the caller.


ASSIST_LEAD = ("actually",)          # taken off the front by match_in only ("actually, keep it"); LEAD above is unchanged
ASSIST_KINDS = ("answer", "card", "session", "mode", "ref", "change", "walk", "view", "capture", "stats")
# The Walk rows (design §5.5, stage 3), Assist mode only: whole utterances → `Ask("walk", what)`. In Review mode these words
# are Review's own table's and these rows are never tried (`_assist_rows`). Outside Review "keep" is "next": it stages
# nothing and stamps nothing (D15); "skip" is "next" too.
WALKS = {"next": "next", "skip": "next", "keep": "next", "back": "back", "keep going": "continue"}
# The Card rows (design §5.5, stage 3): "accept", "discard", whole, on the card JUST SAID (`MatchState.card`) and no other;
# with no card just said they are no row (the turn says `assist.SAID["no_card"]`). Never loose: a card is the model's words.
CARDS = {"accept": "accept", "discard": "discard"}
# stage 4 (Planner's call 17): a finding added to a task as a note. "the task" is the LOOKUP's task (the one in focus when he
# asked), "this one" the focus now (W9); tried with the Card rows, only while a finding was said (`MatchState.finding`).
FINDING_ROWS = {"add that to the task": "asked", "add it to the task": "asked", "add that to this one": "focus",
                "add it to this one": "focus"}
# The Capture rows (design §5.5, stage 3), tried LAST: a fixed lead and the whole rest as the owner's own dictation, longest
# lead first (`capture.LEADS`, the same four; a test holds the two equal). Never loose (an ear's extra word in front of a
# dictation is no command), and the rest is never a slot: what he said after the lead is the task, read by `capture.parse`.
CAPTURES = ("add a task to", "add a task", "new task", "remind me to")
YES_NO_QUESTIONS = ("decide", "apply", "heard")     # the stored questions a yes or a no answers (today's kinds but "day")
ASSIST_YES_NO = YES_NO_QUESTIONS + ("lookup", "note")   # Assist mode's too (stage 4, Planner's call 5): read only by match_in's Assist branch

# The answers to a choice question ("Which one, A or B?"): the first, the second, or the other one. A no answers any question.
CHOICE_ANSWERS = {"the first": 1, "the first one": 1, "the second": 2, "the second one": 2,
                  "the other": "other", "the other one": "other", "no the other one": "other", "no the other": "other"}

# Session asks: what (as `Ask.what`) → whole utterances. Today's command words for the same acts are included as they are.
SESSION_ASKS = {
    "staged": frozenset({"whats staged", "what have i staged", "what is staged"}),
    "undo": frozenset(COMMANDS["undo"]),
    "apply": frozenset(COMMANDS["apply"]),
    "pause": frozenset(COMMANDS["pause"] | {"hang on"}),
    "stop": frozenset(COMMANDS["stop"]),
    "repeat": frozenset(COMMANDS["repeat"]),
    "where": frozenset({"where were we", "where was i"}),
    "help": frozenset({"what can you do", "what can i say", "help"}),
    "waiting": frozenset({"whats waiting", "what is waiting"}),          # stage 3: the cards that wait, one at a time
}
MODE_ASKS = {"review": frozenset({"back to review", "lets review", "review", "go back to review"})}
# A time follow-up's answers asked for (2026-11-27, the owner's request: the card no longer reads its six answers; asked, they
# are said, `spoken.TEMPLATES["q_took_options"]`). Tried in Review mode only, after Review's own table answered nothing, and
# only while the item in front is a time follow-up (`took_followup`) or, since 1t's fix pass, a tag question whose item names
# kinds of work (`kinds_followup`: "Which kind was it? You can say …"): on any other item these words go on as before.
FOLLOWUP_ASKS = {"options": frozenset({"what are the options", "what are my options", "options"})}
# A time follow-up's answer ids (`definitions.TIME_BUCKETS`, written here because this module reads no other Factotum module
# but `dates` and `spoken`; a test holds the two equal). An item offering all six is a time follow-up: no other item offers one.
TOOK_IDS = ("under_30", "hour", "few_hours", "day", "few_days", "week_plus")


def took_followup(options) -> bool:
    """Whether the item whose options these are is a time follow-up (it offers every answer of TOOK_IDS)."""
    ids = {o.get("id") for o in options or [] if isinstance(o, dict)}
    return set(TOOK_IDS) <= ids


def kinds_followup(options) -> bool:
    """Whether the item whose options these are names kinds of work (a tag question about a kind, or one where Factotum found
    no kind; 1t's fix pass): an option `named` True with id `kind:<key>`, as `named_answer` reads them. FOLLOWUP_ASKS are
    taken there too, answered with "Which kind was it? You can say …"."""
    return any(isinstance(o, dict) and o.get("named") is True and isinstance(o.get("id"), str) and o["id"].startswith("kind:")
               and len(o["id"]) > len("kind:") for o in options or [])

# References to the working list or the focus: pattern → what. One slot at most.
REFERENCES = {
    "the <nth>": "nth", "the <nth> one": "nth", "number <num>": "nth", "tell me the <nth> one": "nth",
    "read me the <nth> one": "nth", "tell me the <nth>": "nth", "read me the <nth>": "nth",
    "that one": "that", "which one was that": "which", "whats its number": "number",
    "and after that": "next", "the next one": "next", "whats next": "next", "the one before": "before",
    "more": "more", "read them again": "again", "what about <window>": "what_about",
    "step through them": "step", "go through them": "step", "lets step through them": "step", "lets go through them": "step",
}
_REF_NEEDS_LIST = ("nth", "next", "before", "again", "what_about")
_REF_NEEDS_FOCUS = ("that", "which", "number")

# Changes on the focus: pattern → what. A pattern holding <nth> is a compound ("drop the second one"): it needs the working
# list, not the focus, and is reported with its `nth`.
CHANGES = {
    "done": "done", "mark it done": "done", "drop it": "drop", "keep it": "keep",
    "later <day>": "later", "move it to <day>": "move", "i meant <day>": "meant",
    "make it firm": "firm", "not firm": "not_firm",
    "pin it": "pin", "pin that": "pin", "pin that to the top": "pin", "pin it to the top": "pin", "unpin it": "unpin",
    "remind me <remind>": "remind",
    "put it under <project>": "project", "put that under <project>": "project",
    "note that <rest>": "note", "note <rest>": "note",
    "drop the <nth> one": "drop", "drop the <nth>": "drop", "pin the <nth> one": "pin", "pin the <nth>": "pin",
    "unpin the <nth> one": "unpin", "unpin the <nth>": "unpin", "keep the <nth> one": "keep", "keep the <nth>": "keep",
    "mark the <nth> one done": "done", "mark the <nth> done": "done",
    # the plan by voice (stage 3, 2026-11-28): the day he means to work on it, never a due date. "plan" carries `day`, and
    # `nth` in a compound (the only rows with two slots, `_fit`); "clear_plan" carries nothing. Never loose (a change with a
    # day; clear_plan is not in _LOOSE_CHANGES), never in Review mode (`_change_ask` is not tried there).
    "plan it for <day>": "plan", "plan that for <day>": "plan",
    "plan the <nth> one for <day>": "plan", "plan the <nth> for <day>": "plan",
    "clear the plan": "clear_plan", "clear its plan": "clear_plan",
}
_LOOSE_CHANGES = ("done", "drop", "keep", "firm", "not_firm", "pin", "unpin")    # with no slot: as today's options, loose
_REST_CAP = 300
# A note whose rest is only these words is no dictation ("note that", said before a pause; "note that um"): not a note.
_NOTE_EMPTY = frozenset({w for w in LEAD if " " not in w} | EAR_LEAD | {"that", "this", "it", "er", "erm", "um", "uh", "hmm"})

# Views: pattern → (view name, shape). The fixed rows are tried before the rows with a slot, and the project rows last, so a
# project named like fixed words is shadowed by them (never the other way round). The view's own shape unless design §5.8
# makes it a list ("anything overdue", "what's overdue", "<project> tasks", "go through the <project> ones").
VIEW_ASKS = {
    "whats most important": ("most_important", "pick"), "what should i work on": ("most_important", "pick"),
    "top overdue": ("overdue", "pick"), "read me the top overdue item": ("overdue", "pick"),
    "anything overdue": ("overdue", "list"), "whats overdue": ("overdue", "list"),
    "whats pinned": ("top", "list"), "who am i waiting on": ("waiting", "list"), "whos waiting on me": ("owed", "list"),
    "how many open tasks": ("all_open", "list"), "how many open tasks do i have": ("all_open", "list"),
    "whats due <window>": ("due", "list"), "whats on <window>": ("due", "list"), "whats on for <window>": ("due", "list"),
    "due in <window>": ("due", "list"),
    "whats planned": ("planned", "list"), "whats planned <window>": ("planned", "list"), "whats planned for <window>": ("planned", "list"),
    "ive got <minutes>": ("fits", "pick"), "i have <minutes>": ("fits", "pick"),
    "<project> tasks": ("project", "list"), "for <project>": ("project", "pick"),
    "go through the <project> ones": ("project", "list"),
}

# Stats by voice (task stats 1v, Task 3): the fixed questions, whole utterances → `Ask("stats", figure, span=...)`, the span
# the words named (`<span>`: only what `dates.resolve_period` reads as a span that has passed) or the row's own span words when
# the question names none (None: the figure's default, `stats_voice.DEFAULT_SPAN`). Tried in Assist mode after the views, and
# in Review mode only after Review's own table answered nothing, after the views (`_assist_rows`). Answered by
# `stats_voice` and `stats_words`, never by a model: every number is Factotum's.
STATS_ASKS = {
    "how was my week": ("flow", "this week"), "how was my month": ("flow", "this month"), "how was <span>": ("flow", None),
    "how many did i finish": ("finished", None), "how many did i finish <span>": ("finished", None),
    "what did i work on": ("effort", None), "what did i work on <span>": ("effort", None),
    "how is my follow through": ("follow_through", None), "hows my follow through": ("follow_through", None),
    "how am i doing on deadlines": ("follow_through", None), "how did i do on deadlines <span>": ("follow_through", None),
}
# The follow-ups on the session's last stats ask → `Ask("stats", what, span=...)`, `what` one of `stats_voice.FOLLOWS`. Tried
# only while a stats answer was the session's newest answered turn (`MatchState.stats`): in Assist mode right after the
# session asks, before the references (so "what about this week" just after a stats answer is its span, and the list's
# window otherwise); in Review mode after the fixed questions.
STATS_FOLLOW = {"and <span>": "span", "what about <span>": "span", "compared with <span>": "compare",
                "split that by project": "split_project"}

_NTH = {**{dates.ordinal_words(n): n for n in range(1, 11)}, "last": -1}
_NUM = {**{w: i + 1 for i, w in enumerate("one two three four five six seven eight nine ten".split())},
        **{str(n): n for n in range(1, 11)}}
_HALF_HOUR = ("half an hour", "half a hour", "a half hour", "half hour")
_MIN_NUM = {**{w: i for i, w in enumerate("zero one two three four five six seven eight nine".split())}, **_TEENS, **_MIN_WORDS}
MAX_ASK_MINUTES = 480

# --- a spoken length of time at a time follow-up (2026-11-27, the owner's request: he answers in his own words) ------------
# Read only by `match`, last, at an item offering every answer of TOOK_IDS whose options carry their bounds
# (`definitions.time_option_facts`, put on by `review_pass._speak`). A whole utterance: optional leads, a length, an optional
# "or so". A length is a number (digits 1 to 999, or a word of _LEN_NUM) and a unit, with "and a half" after the unit or
# before it, or one of _LEN_FIXED. Anything else, a length with other words around it included, is None (it goes on as before).
_LEN_LEAD = ("it took me", "it took", "took me", "about", "around", "roughly", "maybe", "like", "probably")
_LEN_NUM = {**{w: v for w, v in _MIN_NUM.items() if v > 0}, "a": 1, "an": 1, "a couple of": 2, "a couple": 2, "a few": 3}
_LEN_UNIT = {"minute": "m", "minutes": "m", "hour": "h", "hours": "h", "day": "d", "days": "d", "week": "w", "weeks": "w"}
_LEN_FIXED = {"half an hour": ("h", 0.5), "half a hour": ("h", 0.5), "a half hour": ("h", 0.5), "half hour": ("h", 0.5),
              "an hour and a half": ("h", 1.5), "half a day": ("d", 0.5), "all day": ("d", 1), "a full day": ("d", 1),
              "the whole day": ("d", 1), "a whole day": ("d", 1)}
_LEN_NUM_RE = r"(?:[1-9][0-9]{0,2}|" + "|".join(re.escape(k) for k in sorted(_LEN_NUM, key=len, reverse=True)) + ")"
_LEN_UNIT_RE = "(?:" + "|".join(sorted(_LEN_UNIT, key=len, reverse=True)) + ")"
_LEN_RE = re.compile(rf"(?P<n>{_LEN_NUM_RE}) (?P<u>{_LEN_UNIT_RE})(?P<h> and a half)?|(?P<n2>{_LEN_NUM_RE}) and a half (?P<u2>{_LEN_UNIT_RE})")
_DECIMAL = re.compile(r"[0-9]\s?[.,]\s?[0-9]")          # "1.5 hours": `normalise` would read it as 15; never read


def _len_body(t: str) -> str:
    """`t` with its leads (_LEN_LEAD, up to three) and a last "or so" taken off."""
    for _ in range(3):
        f = next((x for x in _LEN_LEAD if t.startswith(x + " ")), None)
        if f is None:
            break
        t = t[len(f) + 1:]
    return t[:-6] if t.endswith(" or so") else t


def length_minutes(body: str, day: float, week_days: int) -> float | None:
    """A length as said (`_len_body` already off) in minutes, a day being `day` minutes and a week `week_days` days; None
    when it is not one."""
    unit = {"m": 1, "h": 60, "d": day, "w": day * week_days}
    if body in _LEN_FIXED:
        u, n = _LEN_FIXED[body]
        return unit[u] * n
    m = _LEN_RE.fullmatch(body)
    if not m:
        return None
    n, u = (m.group("n"), m.group("u")) if m.group("n") else (m.group("n2"), m.group("u2"))
    v = int(n) if n.isdigit() else _LEN_NUM[n]
    return unit[_LEN_UNIT[u]] * (v + (0.5 if m.group("h") or m.group("n2") else 0))


def length_answer(text: str, options) -> Match | None:
    """At a time follow-up (TOOK_IDS offered, each with its `minutes`): the answer a spoken length picks, as a decide. Its
    words, leads off, that are an offered answer's own words or synonym are that answer; else the length in minutes: the
    answer one of whose own phrases says that same length ("2 hours" as "two hours"), else the answer whose interval holds it, the one whose geometric middle is nearer when two do (they overlap by design), the
    first answer below the first bound and the last above the last. None for anything else."""
    if not isinstance(text, str) or _DECIMAL.search(text[:MAX_CHARS]):
        return None
    opts = {o["id"]: o for o in options or [] if isinstance(o, dict) and o.get("id") in TOOK_IDS}
    if set(opts) != set(TOOK_IDS):
        return None
    t = normalise(text)
    body = _len_body(t)
    if not body:
        return None
    try:
        b = {i: (float(opts[i]["minutes"][0]), float(opts[i]["minutes"][1])) for i in TOOK_IDS}
        day, week = float(opts["day"]["day_minutes"]), int(opts["day"]["week_days"])
    except (KeyError, TypeError, ValueError, IndexError):
        return None
    if day <= 0 or week <= 0 or any(lo <= 0 or hi < lo for lo, hi in b.values()):
        return None
    for i in TOOK_IDS:
        if body == _clean(str(opts[i].get("words") or "").lower()) or body in SYNONYMS.get(i, ()):
            return Match("decide", option=i, words=t)
    v = length_minutes(body, day, week)
    if v is None or v <= 0:
        return None
    same = {i for i in TOOK_IDS for p in SYNONYMS.get(i, set()) | {_clean(str(opts[i].get("words") or "").lower())}
            if (w := length_minutes(_len_body(p), day, week)) is not None and abs(w - v) < 1e-6}
    if len(same) == 1:                                     # "2 hours" is "two hours", "30 minutes" is "half an hour": as said
        return Match("decide", option=same.pop(), words=t)
    held = [i for i in TOOK_IDS if b[i][0] <= v <= b[i][1]]
    if not held:
        if v < b[TOOK_IDS[0]][0]:
            held = [TOOK_IDS[0]]
        elif v > b[TOOK_IDS[-1]][1]:
            held = [TOOK_IDS[-1]]
        else:
            return None
    i = min(held, key=lambda k: abs(math.log(v / math.sqrt(b[k][0] * b[k][1]))))
    return Match("decide", option=i, words=t)


def project_key(text) -> str:
    """A project's name or alias as an utterance holding it reads after `normalise`, without taking any filler off: lower
    case, the a.m. / ordinal / quote handling and the cleaning `normalise` does. "" for none."""
    if not isinstance(text, str):
        return ""
    t = text[:MAX_CHARS].lower().replace("a.m.", "am").replace("p.m.", "pm")
    t = re.sub("[‘’‛ʼ]", "'", t)
    t = re.sub(r"\b([1-9]|[12][0-9]|3[01])(?:st|nd|rd|th)\b", lambda m: dates.ordinal_words(int(m.group(1))), t)
    return _clean(t)


def _ask_minutes(s: str) -> int | None:
    if s in _HALF_HOUR:
        return 30
    m = re.fullmatch(r"(.{1,20}?) minutes?", s)
    if not m:
        return None
    n = m.group(1)
    v = int(n) if re.fullmatch(r"[0-9]{1,3}", n) and not (len(n) > 1 and n.startswith("0")) else _MIN_NUM.get(n)
    return v if v is not None and 1 <= v <= MAX_ASK_MINUTES else None


def _ask_remind(s: str, today: date, now: datetime) -> str | None:
    day_s, sep, time_s = s.rpartition(" at ")
    if not sep or not day_s:
        return None
    hm = clock(time_s)
    d = dates.resolve_spoken(day_s, today)
    if hm is None or d is None:
        return None
    at = datetime(d.year, d.month, d.day, hm[0], hm[1])
    if at <= now.replace(tzinfo=None):
        return None
    return at.strftime("%Y-%m-%dT%H:%M")


def _screen_words(st) -> bool:
    """Whether a slot takes the calendar's screen words (`dates.SCREEN_DAY`, `dates.SCREEN_SPAN`; calendar edit and Talk,
    2026-11-28): in Assist mode only, never in Review mode whatever `st.screen` holds, and only on a turn that carries a screen
    (`st.screen`; the lead's ruling after V1's review): with none the words are matched exactly as before the stage, so off the
    Calendar tab "plan it for that day" goes on to Claude as it did; with a screen but no day selected the turn says so."""
    return getattr(st, "mode", None) == "assist" and bool(getattr(st, "assist_ok", False)) and getattr(st, "screen", None) is not None


def _slot(name: str, s: str, st, today: date, now: datetime) -> dict | None:
    """The slot's value as Ask fields, or None when `s` is not one of its closed values."""
    if not s:
        return None
    if name == "nth":
        return {"nth": _NTH[s]} if s in _NTH else None
    if name == "num":
        return {"nth": _NUM[s]} if s in _NUM else None
    if name == "day":
        if _screen_words(st) and dates.screen_word(s) == "day":      # "this day": the day selected on the calendar
            return {"day": s}
        return {"day": s} if dates.resolve_spoken(s, today) is not None else None
    if name == "window":
        if _screen_words(st) and dates.screen_word(s, window=True) is not None:   # "this day", "on this day", "on screen"
            return {"window": s}                                                    # (read by the caller from the screen)
        return {"window": s} if dates.resolve_window(s, today) is not None else None
    if name == "minutes":
        v = _ask_minutes(s)
        return {"minutes": v} if v is not None else None
    if name == "remind":
        at = _ask_remind(s, today, now)
        return {"at": at} if at else None
    if name == "project":
        projects = getattr(st, "projects", None) or {}
        p = projects.get(s)
        if p is None and s.startswith("the "):
            p = projects.get(s[4:])
        return {"project": p} if isinstance(p, str) else None
    if name == "span":                                    # a span that has passed, never "future", never unread
        got = dates.resolve_period(s, today, week_start=getattr(st, "week_start", 0), spans=getattr(st, "spans", ()))
        return {"span": s} if isinstance(got, dates.Span) else None
    if name == "rest":
        if all(w in _NOTE_EMPTY for w in s.split(" ")):
            return None                                   # "note that" with a pause after it, "note that um": no dictation
        return {"rest": s[:_REST_CAP]}
    raise ValueError(f"unknown slot {name!r}")


_PATTERN = re.compile(r"^(?P<pre>[a-z0-9 ]*?)<(?P<slot>[a-z]+)>(?P<post>[a-z0-9 ]*)$")
_PATTERN2 = re.compile(r"^(?P<pre>[a-z0-9 ]*?)<(?P<a>[a-z]+)>(?P<mid>[a-z0-9 ]+?)<(?P<b>[a-z]+)>(?P<post>[a-z0-9 ]*)$")


def _fit2(m, t: str, st, today: date, now: datetime) -> dict | None:
    """A two-slot pattern (`_PATTERN2`, the plan compounds only): `t` starts with its fixed front and ends with its fixed end,
    and the body between is split at each occurrence of the fixed middle, left to right, until both halves are non-empty,
    have no outer space and fill their slots; else None."""
    pre, mid, post = m.group("pre"), m.group("mid"), m.group("post")
    if len(t) <= len(pre) + len(mid) + len(post) or not t.startswith(pre) or not t.endswith(post):
        return None
    body = t[len(pre): len(t) - len(post)]
    i = body.find(mid)
    while i != -1:
        x, y = body[:i], body[i + len(mid):]
        if x and y and x == x.strip() and y == y.strip():
            a = _slot(m.group("a"), x, st, today, now)
            b = _slot(m.group("b"), y, st, today, now) if a is not None else None
            if a is not None and b is not None:
                return {**a, **b}
        i = body.find(mid, i + 1)
    return None


def _fit(pattern: str, t: str, st, today: date, now: datetime) -> dict | None:
    """The slot fields when the WHOLE of `t` is `pattern` ({} for fixed words), else None. A pattern holds no slot, one, or
    (the plan compounds only, `_fit2`) two; three or more raise ValueError."""
    if "<" not in pattern:
        return {} if t == pattern else None
    m = _PATTERN.match(pattern)
    if m is None:
        m2 = _PATTERN2.match(pattern)
        if m2 is None:
            raise ValueError(f"a pattern holds one slot or two: {pattern!r}")
        return _fit2(m2, t, st, today, now)
    pre, post = m.group("pre"), m.group("post")
    if len(t) <= len(pre) + len(post) or not t.startswith(pre) or not t.endswith(post):
        return None
    mid = t[len(pre): len(t) - len(post)]
    if mid != mid.strip() or not mid:
        return None
    return _slot(m.group("slot"), mid, st, today, now)


def _ordered(table: dict) -> list[tuple[str, object]]:
    """The order a table is tried in: fixed rows first, then rows with a slot, the project rows last; among rows with a
    slot, the one with more fixed words first ("what's on for <window>" before "what's on <window>")."""
    def key(kv):
        p = kv[0]
        return (0 if "<" not in p else 2 if "<project>" in p else 1, -len(re.sub(r"<[a-z]+>", "", p)))
    return sorted(table.items(), key=key)


def _courtesy_off(t: str) -> str | None:
    return next((t[len(c) + 1:].strip() for c in COURTESY if t.startswith(c + " ")), None)


def _session_ask(t: str) -> Ask | None:
    bare = _courtesy_off(t)
    for what, ws in SESSION_ASKS.items():
        if t in ws or (bare and bare in ws):
            return Ask("session", what, words=t)
    for what, ws in MODE_ASKS.items():
        if t in ws or (bare and bare in ws):
            return Ask("mode", what, words=t)
    return None


def _followup_ask(t: str, st) -> Ask | None:
    """"What are the options" at a time follow-up, or (1t's fix pass) at a tag question whose item names kinds of work
    (`kinds_followup`), in Review mode (FOLLOWUP_ASKS): `Ask("session", "options")`; else None."""
    rv = st.review if isinstance(getattr(st, "review", None), dict) else {}
    if rv.get("state") != "item" or not (took_followup(rv.get("options")) or kinds_followup(rv.get("options"))):
        return None
    bare = _courtesy_off(t)
    for what, ws in FOLLOWUP_ASKS.items():
        if t in ws or (bare and bare in ws):
            return Ask("session", what, words=t)
    return None


# In Review mode a bare "for <project>" is not a view (Ruling 15): at a Review item it most plausibly says where the item goes.
# Nor is "what's planned" (the plan by voice, stage 3): at a Review item it goes on as before, to Claude, the item in front.
_NOT_IN_REVIEW = frozenset({"for <project>", "whats planned", "whats planned <window>", "whats planned for <window>"})


def _view_ask(t: str, st, today: date, now: datetime, *, review: bool = False) -> Ask | None:
    for pattern, (view, shape) in _ordered(VIEW_ASKS):
        if review and pattern in _NOT_IN_REVIEW:
            continue
        got = _fit(pattern, t, st, today, now)
        if got is not None:
            return Ask("view", "view", view=view, shape=shape, words=t, **got)
    return None


def _ref_ask(t: str, st, today: date, now: datetime) -> Ask | None:
    lst, foc = getattr(st, "list", None), getattr(st, "focus", None)
    for pattern, what in _ordered(REFERENCES):
        got = _fit(pattern, t, st, today, now)
        if got is None:
            continue
        if what in _REF_NEEDS_LIST and not lst:
            return None
        if what in _REF_NEEDS_FOCUS and not foc:
            return None
        if what == "more" and not (lst or foc):
            return None
        if what == "what_about" and not (lst and lst.get("takes_window")):
            return None
        return Ask("ref", what, words=t, **got)
    return None


def _change_ask(t: str, st, today: date, now: datetime) -> Ask | None:
    for pattern, what in _ordered(CHANGES):
        got = _fit(pattern, t, st, today, now)
        if got is None:
            continue
        if "<nth>" in pattern:
            if not getattr(st, "list", None):
                return None
        elif not getattr(st, "focus", None):
            return None
        return Ask("change", what, words=t, **got)
    return None


def _stats_ask(t: str, st, today: date, now: datetime) -> Ask | None:
    """A fixed stats question (STATS_ASKS): the whole utterance, its span the slot's words or the row's own."""
    for pattern, (figure, own) in _ordered(STATS_ASKS):
        got = _fit(pattern, t, st, today, now)
        if got is not None:
            return Ask("stats", figure, span=got.get("span") or own, words=t)
    return None


def _stats_follow(t: str, st, today: date, now: datetime) -> Ask | None:
    """A follow-up on the last stats ask (STATS_FOLLOW), only while one was just answered (`MatchState.stats`); else no row."""
    if not getattr(st, "stats", False):
        return None
    for pattern, what in _ordered(STATS_FOLLOW):
        got = _fit(pattern, t, st, today, now)
        if got is not None:
            return Ask("stats", what, span=got.get("span"), words=t)
    return None


def _walk_ask(t: str) -> Ask | None:
    """A Walk row (WALKS): the whole utterance, no slot. Taken whatever the state: what it does depends on whether the
    working list steps, which the turn reads (`assist._walk`)."""
    what = WALKS.get(t)
    return Ask("walk", what, words=t) if what is not None else None


def _card_ask(t: str, st) -> Ask | None:
    """A Card row (CARDS): the whole utterance, only while a card was just said (`MatchState.card`); else no row. A finding
    row (FINDING_ROWS, stage 4): the whole utterance, only while there is a finding it can mean (`MatchState.finding`, Assist
    mode only), `Ask("card", "note", target=...)`; else no row."""
    target = FINDING_ROWS.get(t)
    if target is not None:
        return Ask("card", "note", words=t, target=target) if getattr(st, "finding", None) else None
    what = CARDS.get(t)
    return Ask("card", what, words=t) if what is not None and getattr(st, "card", None) else None


def _capture_ask(t: str) -> Ask | None:
    """A Capture row (CAPTURES): a lead and the rest. `rest` the rest as matched (normalised), None when nothing follows
    the lead (the turn asks for the task); `said` is filled by `match_in` from the raw text."""
    for lead in CAPTURES:
        if t == lead:
            return Ask("capture", lead, words=t)
        if t.startswith(lead + " "):
            rest = t[len(lead) + 1:].strip()
            return Ask("capture", lead, rest=rest[:_REST_CAP] or None, words=t)
    return None


def _question_ask(t: str, st, today: date) -> Ask | None:
    q = getattr(st, "question", None)
    if q is None:
        return None
    if q in ASSIST_YES_NO:                                # only the Assist branch reaches here (`_assist_rows`, review False)
        if t in YES:
            return Ask("answer", "yes", words=t)
        if t in NO or t in NO_ASKED:
            return Ask("answer", "no", words=t)
        return None
    if q == "choice":
        c = CHOICE_ANSWERS.get(t)
        if c == "other":
            return Ask("answer", "other", words=t)
        if c is not None:
            return Ask("answer", "choice", nth=c, words=t)
        if t in NO:
            return Ask("answer", "no", words=t)
        return None
    if q == "day":
        d = day(t, today)
        if d is not None:
            return Ask("answer", "day", day=d, words=t)
        if t in NO or t in NO_ASKED:
            return Ask("answer", "no", words=t)
    return None


def _assist_rows(t: str, st, today: date, now: datetime, *, review: bool) -> Ask | None:
    """The stage-2 rows in their order, first that takes the whole of `t` wins. In Assist mode: the open question, session
    and mode asks, the stats follow-ups (task stats 1v, only while a stats answer was just given), references, changes, the
    Walk rows (stage 3), views, the fixed stats questions, captures. In Review mode (after today's table answered nothing):
    session and mode asks, views, the fixed stats questions, the stats follow-ups, captures (Review's item is answered by
    Review's table, whose "next", "skip", "keep", "back" and "keep going" are Review's own; a working list is Assist mode's)."""
    if not review:
        r = _question_ask(t, st, today) or _card_ask(t, st)
        if r is not None:
            return r
    r = _session_ask(t)
    if r is not None:
        return r
    if review:
        r = _followup_ask(t, st)
        if r is not None:
            return r
    if not review:
        r = (_stats_follow(t, st, today, now) or _ref_ask(t, st, today, now) or _change_ask(t, st, today, now)
             or _walk_ask(t))
        if r is not None:
            return r
        return _view_ask(t, st, today, now) or _stats_ask(t, st, today, now) or _capture_ask(t)
    return (_view_ask(t, st, today, now, review=True) or _stats_ask(t, st, today, now) or _stats_follow(t, st, today, now)
            or _capture_ask(t))


def _loose_assist_ok(r: Ask) -> bool:
    """What an ear's extra word may be taken off for on a stage-2 row: a session or mode ask, a reference, a view, a Walk
    row (each reads or moves the focus, at once and harmless), a stats question or follow-up (it only reads), and a change
    with no slot (a close is then asked first: `loose`). Never an answer (yes, no, a day, a choice), nor a change with a day,
    a time, a project, a note or a place."""
    if r.kind in ("session", "mode", "ref", "view", "walk", "stats"):
        return True
    if r.kind == "change":
        return r.what in _LOOSE_CHANGES and r.nth is None and r.day is None and r.at is None and r.project is None and r.rest is None
    return False


def _assist(t: str, st, today: date, now: datetime, *, review: bool) -> Ask | None:
    r = _assist_rows(t, st, today, now, review=review)
    if r is not None:
        return r
    words = t.split(" ")
    if len(words) < 2 or words[0] not in EAR_LEAD:
        return None
    r = _assist_rows(" ".join(words[1:]), st, today, now, review=review)
    if r is None or not _loose_assist_ok(r):
        return None
    return dataclasses.replace(r, loose=True)


def _with_said(r, text):
    """A capture's `said`: the raw text after its lead (as a note's, `_said_after`); None for a bare lead."""
    if isinstance(r, Ask) and r.kind == "capture" and r.rest:
        return dataclasses.replace(r, said=_said_after(text, r.words, r.rest))
    return r


def _assist_lead_off(t: str) -> str | None:
    """`t` (normalised) with ASSIST_LEAD taken off its front, normalised again; None when it does not lead with one."""
    out = None
    while t:
        f = next((x for x in ASSIST_LEAD if t.startswith(x + " ") or t == x), None)
        if f is None:
            break
        t = normalise(t[len(f):].strip())
        out = t
    return out


_DASH_SPLIT = re.compile(r"[^\s\u2010-\u2015-]+")
_WS = re.compile(r"\s")


def _spaced(text):
    """Every whitespace character as a space, so a tab or a line break between two typed words parts them on the stage-2
    path (`normalise` deletes them, which joins the words). Only `match_in`'s stage-2 path reads this; `match` gets the text
    as given."""
    return _WS.sub(" ", text) if isinstance(text, str) else text


# A note typed with a colon after its lead ("note: call the venue", "note that : …"): the only place a colon is read as
# part of a lead. Every other row reads the utterance as `normalise` writes it, colons and all.
_NOTE_COLON = re.compile(r"^(note(?: that)?)(?::| :) (?P<rest>.+)$")
_NOTE_COLON_ALONE = re.compile(r"^note(?: that)?(?::| :)$")             # the lead and its colon, nothing after: no note


def _stage2(text) -> str:
    """The utterance as the stage-2 rows read it: `normalise` on the text with every whitespace a space (`_spaced`)."""
    return normalise(_spaced(text))


def _token_words(tok: str) -> list[str]:
    """One raw token as `normalise` writes it (its character-level steps): no word ("&", "...", an emoji), one, or several
    ("21st" is "twenty first")."""
    t = tok.lower().replace("a.m.", "am").replace("p.m.", "pm")
    t = re.sub("[‘’‛ʼ]", "'", t)
    t = re.sub(r"\b([1-9]|[12][0-9]|3[01])(?:st|nd|rd|th)\b", lambda m: dates.ordinal_words(int(m.group(1))), t)
    return [w for w in _clean(t).split(" ") if w]


def _said_after(text: str, t: str, rest: str) -> str | None:
    """The raw text after the note's lead: `t` (the utterance as matched, its leads off) ends in `rest`. The raw text is
    walked token by token (whitespace and dashes part tokens, as `normalise` parts words), each token normalised on its own
    into its words (none, one or several), and those words lined up with `t`, so the lead's end is found among the raw
    tokens, never by an offset into the normalised string. The text is taken from the first raw token after the lead's
    last token, so a token that gives no word ("& co", "... the room", an emoji) stays in the note. None when the words
    cannot be lined up, or the lead ends inside a raw token."""
    if not isinstance(text, str):
        return None
    raw = list(_DASH_SPLIT.finditer(_spaced(text)[:MAX_CHARS]))
    parts = [(j, n == 0, w) for j, m in enumerate(raw) for n, w in enumerate(_token_words(m.group()))]
    words = [w for _, _, w in parts]
    tw, rw = t.split(" "), rest.split(" ")
    k = len(tw) - len(rw)
    if k < 1 or tw[k:] != rw:
        return None
    for i in range(len(words) - len(tw) + 1):
        if words[i:i + len(tw)] == tw:
            j, first, _ = parts[i + k]
            if not first or parts[i + k - 1][0] == j:
                return None                               # the lead ends inside a raw token
            nxt = parts[i + k - 1][0] + 1
            if nxt >= len(raw):
                return None
            out = text[raw[nxt].start():].strip()
            return out or None
    return None


def match_in(text: str, st, *, today: date, now: datetime) -> Match | Ask | None:
    """One whole utterance in a session's state (`state.MatchState`): a `Match` (Review's table), an `Ask` (a stage-2 row) or
    None. Pure.

    Review mode, or any session with `assist_ok` False: `match(text, options=st.review's options, state=st.review's state,
    question=…)` first, called exactly as `turns.take` calls it (`question` is True for a stored question of a yes / no kind,
    decide, apply or heard, or when the caller marks Claude's own question with `review["asked"]`; a "day" question is
    answered by turns before the match, as today). With `assist_ok` False that is all: match_in IS match, on every input
    (Planner's call 2). With `assist_ok` True and nothing taken: the same table again with "actually" taken off the front,
    then the stage-2 session asks, mode asks and views (Planner's call 13: today's table first). References and changes are
    never tried in Review mode (Ruling 13, "Review mode exactly as today"): in Review the item in front is the focus and its
    changes are Review's own answers, so "pin that" or "the second one" at a Review item stays what it is today. For the
    same reason a bare "for <project>" is not taken in Review mode (Ruling 15): said at an item it reads both as a view
    and as where the item goes, and most plausibly means the second, so it goes on as today (to Claude, the item in
    front); the unambiguous view asks ("<project> tasks", "go through the <project> ones", "what's overdue", the windows)
    and the session and mode asks are taken. In Assist mode "for <project>" is the design's pick (§5.8).

    Assist mode (`mode` "assist" and `assist_ok`): "actually" off the front (Planner's call 11), then the open question (a
    yes / no question takes a yes or a no word, soft ones too: the plain-yes rule for a spoken yes is the caller's, as today;
    a choice question takes "the first", "the second", "the other one"; a day question a day `day` reads), session asks,
    mode asks, references (each needs the state it refers to: a working list, or the focus), changes (each needs the focus;
    a compound "drop the second one" needs the working list), the Walk rows of stage 3 ("next", "skip", "keep", "back",
    "keep going": `WALKS`, whatever the state; the turn decides what each does), views, and last the Capture rows (stage 3:
    `CAPTURES`, a lead and the whole rest as his dictation, `said` the raw text after the lead); the Card rows ("accept",
    "discard": `CARDS`) right after the question, only while a card was just said (`MatchState.card`). In Review mode with
    `assist_ok` the Capture rows are tried too, after the views (Planner's call 11). The first row that takes the whole
    utterance wins; a row whose state is missing answers None, never a guess. Today's Review table is not read in Assist
    mode; in Review mode the Walk rows are never tried (those words are Review's own). Task stats 1v: the fixed stats
    questions (STATS_ASKS) after the views in both modes, and the follow-ups (STATS_FOLLOW) only while `st.stats`: in Assist
    mode right after the session asks, in Review mode after the fixed questions (`_assist_rows`).

    The loose path: one EAR_LEAD word off the front is tried when the whole matched nothing, as today, and the result says
    `loose`. A stage-2 row may match loosely when it is a session or mode ask, a reference or a view (taken at once: each
    only reads or moves the focus, design §6.3) or a change with no slot (a close so heard is reported `loose`, so
    `confirm.needs_ask` asks it first); never an answer, nor a change with a day, a time, a project, a note or a place.
    `loose` is a report: the caller reads it for a voice turn only, as today, so a typed line is never treated as loose."""
    rv = st.review if isinstance(st.review, dict) else {}
    question = st.question in YES_NO_QUESTIONS or rv.get("asked") is True
    if st.mode != "assist" or not st.assist_ok:
        r = match(text, options=rv.get("options"), state=rv.get("state") or "none", question=question, today=today, now=now)
        if r is not None or not st.assist_ok:
            return r
        t = _stage2(text)
        if not t:
            return None
        bare = _assist_lead_off(t)
        if bare:
            r = match(bare, options=rv.get("options"), state=rv.get("state") or "none", question=question, today=today, now=now)
            if r is not None:
                return r
            t = bare
        return _with_said(_assist(t, st, today, now, review=True), text)
    t = _stage2(text)
    if not t:
        return None
    bare = _assist_lead_off(t)
    if bare is not None:
        t = bare
    if not t:
        return None
    if _NOTE_COLON_ALONE.match(t):
        return None
    c = _NOTE_COLON.match(t)
    if c is not None:                                     # a note typed with a colon after its lead, and nothing else
        r = _change_ask(f"{c.group(1)} {c.group('rest')}", st, today, now)
        if isinstance(r, Ask) and r.what == "note" and r.rest:
            return dataclasses.replace(r, words=t, said=_said_after(text, t, r.rest))
    r = _assist(t, st, today, now, review=False)
    if isinstance(r, Ask) and r.kind == "change" and r.what == "note" and r.rest:
        r = dataclasses.replace(r, said=_said_after(text, r.words, r.rest))
    return _with_said(r, text)


# --- a kind of work said by its name, at a tag question (task stats 1t, design §4.8.8 (2)) -----------------------------
# Read only by `match`, last, at an item: Review's own table (and the length reader) answered nothing. The kinds are the
# item's OWN options marked `named` (put on by `review_pass.options` from his effective list, carried by `spoken`), never a
# list of this module's: a name is his config's word. A whole utterance, optionally after one of NAMED_LEADS (longest
# first); one named option whose name (cleaned) or key (its "_" as spaces) equals the rest, or nothing. A rest that is a
# FIXED word (any phrase Review's or the assistant's tables take, or a whole Later or reminder) is taken only after an
# "it was" lead (`_WAS_LEADS`): a kind named "Next" is "it was next", and "next" stays the move.
NAMED_LEADS = ("not right it was an", "not right it was a", "not right it was", "no it was an", "no it was a", "no it was",
               "it was an", "it was a", "it was", "not right its", "no its", "its an", "its a", "its", "make it")
_WAS_LEADS = ("it was", "no it was", "not right it was")
_NAMED_ORDER = tuple(sorted(NAMED_LEADS, key=len, reverse=True))


def _fixed_words() -> frozenset[str]:
    out: set[str] = set()
    for ws in COMMANDS.values():
        out |= set(ws)
    for ws in SYNONYMS.values():
        out |= set(ws)
    for d in PHRASES.values():
        for ws in d.values():
            out |= set(ws)
    for table in (SESSION_ASKS, MODE_ASKS, FOLLOWUP_ASKS):
        for ws in table.values():
            out |= set(ws)
    out |= set(CONTINUE) | set(YES) | set(NO) | set(NO_ASKED) | set(BACKCHANNEL) | set(NOISE) | set(COURTESY)
    out |= set(TEMPLATE_WORDS) | set(WALKS) | set(CARDS) | set(CHOICE_ANSWERS)
    return frozenset(out)


FIXED = _fixed_words()


def fixed_word(body: str) -> bool:
    """Whether `body` (normalised) is a FIXED phrase or a whole Later or reminder: a kind so named is taken only after "it was"."""
    return body in FIXED or _LATER.fullmatch(body) is not None or _REMIND.fullmatch(body) is not None


def _kind_forms(o: dict) -> set[str]:
    """A kind's forms: its name and its key ("_" and "-" as spaces), each cleaned and also as `normalise` reads it (the fix
    pass of 1t: the utterance is normalised, so a name holding a filler, "Just admin", is also "admin"); empty forms dropped."""
    key = o["id"][len("kind:"):]
    name, spaced = str(o.get("words") or ""), key.replace("_", " ").replace("-", " ")
    return {f for f in (_clean(name.lower()), key.replace("_", " "), normalise(name), normalise(spaced)) if f}


def named_answer(text: str, options) -> Match | None:
    """At an item whose options name kinds of work (`named` True, id `kind:<key>`): the one kind the whole utterance names,
    bare or after a lead of NAMED_LEADS, as a decide of its id; None for none, for two, and for a FIXED word said bare or
    after a lead that is not an "it was" one."""
    opts = [o for o in options or [] if isinstance(o, dict) and o.get("named") is True and isinstance(o.get("id"), str)
            and o["id"].startswith("kind:") and len(o["id"]) > len("kind:")]
    if not opts:
        return None
    t = normalise(text)
    if not t:
        return None
    tries = [(t[len(lead) + 1:].strip(), lead.startswith(_WAS_LEADS)) for lead in _NAMED_ORDER if t.startswith(lead + " ")]
    tries.append((t, False))
    for body, was in tries:
        if not body or (not was and fixed_word(body)):
            continue
        hits = {o["id"] for o in opts if body in _kind_forms(o)}
        if len(hits) == 1:
            return Match("decide", option=hits.pop(), words=t)
        if hits:
            return None                                    # two kinds fit: neither (he is asked which)
    return None
