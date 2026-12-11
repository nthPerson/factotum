"""Review aloud's assistant (design 2026-11-20-review-aloud §5.1-5.3, 6.3, 7.4, 8; stage 4): what the matcher does not take
goes, as a sentence, to ONE `claude` process kept open for the session (`runner.KeptOpen`), which reaches Factotum only through
`python -m factotum mcp` in its aloud mode (source `assistant`, driver `aloud`, the session's guard at every write).

`turns.hand_off` writes the open Claude turn on the session row; `Assistant.begin` then runs that turn on a thread of its own:
the process started when the session starts (`warm`, stage 5: a start writes nothing to it and no `runs` row; not measured
to be free: at most a fraction of a cent a session) or else at
the session's first sentence, one JSON message per turn (the filled
`prompts/assistant.md` at the head of a process's first), the model's text made into spoken sentences as it arrives, each through
`clean_sentence` (the ONLY door from the model's words to the owner's ears and the bar) and each checked against the session
row before its clip is asked for (a press, a newer or closed turn: the turn is `passed`, nothing more is said). At the end the
SERVER says what this turn really staged (the tray's rows of origin `assistant` written after it began), then a question a tool
asked, or the item's own question again; the exchange goes in the card's conversation (`via = "aloud"`), the turn's own cost in
one `runs` row, the timings on the turn's row, and the Claude turn is closed on every exit (A1).

Trust, in one place. A stranger's mail reaches the model only as a tool result or inside `item` / `just_said`, both marked as
data in the message and in the prompt. What it could make the model DO is bounded by the aloud server's tools: read, move the
shared cursor, stage a decision (a close asks the owner first, through Python), stage an edit of the item in front (no
address, no other task), take back a staged decision; nothing applies, sends or drafts. What it could make the model SAY is
bounded by `clean_sentence` and followed by the server's read-back of the tray, so a false "I've done it" is dropped or
contradicted. The stage-3 guard drops any write once the owner has moved on.

Nothing here touches the API's shared connection or `commit_lock`: every read and write is on a connection of its own
(`db.connect`), every write starts with `db.begin_write`, rolls back on any exception and is closed in `finally`. Intervals
are measured on the monotonic clock (this machine's wall clock steps 12.8 s).

The assistant, stage 2 (Task 9): the same process is the assistant on every tab, with ONE prompt for both modes
(`prompts/assistant.md`, which keeps every line of Review aloud's). A turn reads its session's mode when it begins; how it
ENDS is decided by the mode at its end (a view or a focus of the model's may take a Review session that may leave Review
to Assist). REVIEW MODE is everything above, unchanged, the message gaining four keys (`mode` "review", or "review_only"
for a session that cannot leave Review, `list`, `walk`, `card`) and the exchange written in the session's thread too.
ASSIST MODE: the turn's front is the focus KEY of the token the line was said under (the tray checks read it; there is no
item question); the message carries `focus`, `list` and `walk` instead of `item` and `state`, and the ids it hands the
model are recorded as seen (`focus.seen`, how `message`) in a short write of their own before the line is written; the
moment `assistant_view` answers `listed` (or `none`) the SERVER says the view's first page (or its "Nothing …"
sentence), tagged with the walk's token, never with a search word but the owner's own span of this turn (`owners_span`); once a
view was made in the turn (its result, or `claude_viewed` on the session row) nothing more of the model's is said; the
model's first sentence is said at once and the rest are held to the turn's end, so a turn with a view says at most one,
written before it; a model sentence that names a task of the turn's refs (`names_task`) is dropped; after
`assistant_focus` the server says the task's line at the turn's end, or the choice question the tool stored; the
exchange goes in the session's thread only. In both modes `aloud_turns.said` is what was SAID; the model's sentences kept
but not said are marked as such on the session thread's message (`convo.record`'s `not_said`), for the strip. Where the
model cannot run, Assist mode says the twins `no_claude_assist` / `spent_assist`, which name no Review option."""
from __future__ import annotations

import collections
import contextlib
import json
import os
import queue
import re
import secrets
import subprocess
import sys
import threading
import time
from datetime import date
from pathlib import Path

from .. import cards as cardsmod, config as C, chat, dates, definitions, mcp_server, outside, prompts, review_mcp, review_pass, spoken, tray, views, walk
from .. import stats_voice
from .. import kinds  # noqa: F401  (registers every walk kind: review, list, one)
from ..claude import marks, runner
from ..db import begin_write, connect, log_run, now_iso
from ..mcp_server import REF_RE, VIEW_NAME_MAX, VIEW_REFS, VIEW_WORD_MAX
from . import clips as clipmod, convo, focus as focusmod, match as matchmod, session, turns

KIND, LOG_KIND = "aloud_turn", "aloud-turn"
MAX_SPOKEN, SPOKEN_CHARS, SHOWN_CAP = 3, 450, 4000   # sentences and characters of the model's words said aloud; the rest only on the card
BUSY_WAIT_S, WATCH_S = 5, 60
WARM_WAIT_S = 5               # a first turn waits this long for a warm start in flight for its session, then starts its own
WARM_CANCEL_WAIT_S = 5        # then, having cancelled it, this long more for it to end what it started, before starting its own
SIGNED_OUT_S = 300            # after a dead login no process is started for this long (each start would die in a second)
MISSING_S = 300               # nor after a start that found no `claude` program (each start would fail at once)
SPEAKER_JOIN_S = 10           # for the sentence thread to finish what the turn left it
REPLIES_KEPT = 4              # the newest Replies kept per session; an older seq answers as unknown
CARD_TITLE = 60
PROMPT = C.ROOT / "prompts" / "assistant.md"      # one prompt for both modes (the assistant, stage 2; Planner's call 23)
LOOKING = "Looking…"
SAID = {"no_claude": "I can't reach Claude right now. Say keep, done, later, or tap.",
        "spent": "Review aloud has used what it may spend on sentences this session. Say keep, done, later, or tap.",
        # Assist mode's twins (design §5.6): the same why without Review's options; the ladder then says what can be said here
        "no_claude_assist": "I can't reach Claude right now.",
        "spent_assist": "I've used what I may spend on answers this session.",
        "more_assist": "The rest is written down, not said.",      # Assist mode has no card (R4: nothing draws the strip in 2A)
        "no_tools": "Claude started without Factotum's tools, so nothing was answered.",
        "failed": "Claude could not answer that.", "too_long": "That took too long, so I stopped.",
        "not_applied": "Nothing is applied until you say apply or tap Apply.", "nothing_staged": "Nothing new was staged.",
        "let_go": "Let go before it was answered.",
        # task stats 1v, fix round 1: a statistics turn the tool did not answer `said` and the model said nothing in
        "stats_none": "I could not answer that one. The Stats tab has the numbers.",
        "staged": "Staged: {parts}.", "more_on_card": "There's more on the card.", "a_number": "a number",
        "took_back": "Taken back: {parts}.", "replaced_yours": "That replaces what you had staged: {parts}.",
        "its": "its {parts}", "reminder": "reminder",
        "why_missing": "The claude program is not installed on this machine, so Review aloud takes only short answers.",
        "why_signed_out": "Claude is not signed in on this machine, so Review aloud takes only short answers."}
UNAVAILABLE = {"missing": "why_missing", "signed_out": "why_signed_out"}    # runner.unavailable_today's cause → its SAID sentence (GET /api/aloud)
# A sentence that reads as a claim of a change (task 7, fix round 2, Ruling 19, replacing Ruling 18's one tier). A pattern cannot
# tell a report of what a mail says from a claim, so a wrong match must cost little. When NOTHING was staged this turn: tier 1
# (never information: a bare option word, a first-person claim) is dropped; tier 2 (the broad patterns) is said as it is, and
# "Nothing new was staged." follows once at the turn's end. When something was staged, only the bare option words are dropped (the
# read-back says what happened). A sentence that ends with a question mark is never a claim.
# A4 (whole-stage review): the verbs of closing, removing and the rest of what a tool could do, in the forms the lists held.
_MORE = r"closed|completed|finished|removed|deleted|cleared|cancell?ed|archived|resolved|unpinned"
_P = (r"(?:marked|moved|updated|changed|set|added|saved|noted|scheduled|rescheduled|renamed|filed|staged|kept|dropped|snoozed|pinned|reopened|done|"
      + _MORE + ")")
BARE_RE = re.compile(r"^\W*(?:done|kept|dropped|pinned|undone|snoozed|reopened|renamed|filed|scheduled|" + _MORE +
                     r")(?:\s+(?:it(?:\s+for\s+you)?|that))?\W*$", re.I)
CLAIM_RE = re.compile(r"\bI(?:'ve|\s+have)?(?:\s+(?:just|now|went\s+ahead\s+and|gone\s+ahead\s+and))*\s+(?:staged|changed|moved|set|updated|marked|"
                      r"added|renamed|put|dropped|kept|noted|pinned|snoozed|scheduled|rescheduled|filed|saved|reopened|undid|" + _MORE + "|"
                      r"(?:took|taken|take)\s+(?:it|that)\s+back)\b")
TIER2 = (re.compile(r"^\W*(?:done|marked|moved|updated|changed|set|added|saved|noted|scheduled|rescheduled|renamed|filed|kept|dropped|snoozed|"
                    r"pinned|reopened|undone|" + _MORE + r")\b", re.I),
         re.compile(r"(?:\b(?:has|have|had)|'s|'ve|'d)\s+(?:(?:now|already|just|also)\s+)?been\s+" + _P + r"\b", re.I),
         re.compile(r"(?:\b(?:is|are|was|were)|'s|'re)\s+(?:(?:now|already|just|also)\s+)?" + _P + r"\b", re.I),
         re.compile(r"^\W*(?:\S+\s+){0,3}" + _P + r"\W*$", re.I),          # "Reminder added.": a short sentence ending in one
         re.compile(r"\b(?:went ahead|taken care of|all set|live now|in place)\b", re.I))
APPLIED_RE = re.compile(r"\bapplied\b", re.I)
# A5: Factotum's own words for what a turn staged or took back; a model sentence that opens in them is dropped (tier 1), staged
# or not. F1 (Ruling 30) narrowed the rest of A5: a sentence with "staged" in it elsewhere (STAGED_RE) is dropped when this turn
# staged (the read-back says it) or the tray holds no row on the item in front, and said then corrected (tier 2) when nothing was
# staged this turn and a row is held there (it may describe that row: "…with a change to Monday staged.").
SERVER_WORDS_RE = re.compile(r"^\W*(?:taken back|nothing (?:new )?was staged)\b", re.I)
STAGED_RE = re.compile(r"\bstag(?:ed|ing)\b", re.I)
# A claim that something was taken back, removed or cleared: true after a turn the server says "Taken back…" of (A1).
UNDO_CLAIM_RE = re.compile(r"\b(?:(?:took|taken|take|put|set)\s+(?:\S+\s+){0,3}?back|undid|undone|removed|cleared|deleted|reverted)\b", re.I)
_TASK_WORD = re.compile(r"\btask\s?#\s?[0-9]{1,9}\b|\btask\s+[0-9]{3,9}\b|\bT-[0-9]{1,9}\b", re.I)   # "task #4", "Task 412", "T-412";
                                                                                              # "Task 4" (a deliverable) stays; speakable takes Task-412
_SLASH_DATE = re.compile(r"\b([0-9]{1,2})/([0-9]{1,2})/([0-9]{4})\b")          # 11/27/2026 (27/11/2026 when that is no date)
_DOT_DATE = re.compile(r"\b([0-9]{1,2})\.([0-9]{1,2})\.([0-9]{4})\b")          # 27.11.2026 (11.27.2026 when that is no date)
_PHONE = re.compile(r"(?<!\w)\+?\(?[0-9]{1,4}\)?(?:[ .-]\(?[0-9]{1,4}\)?){1,5}(?!\w)")
# What a turn with no reported cost (killed or timed out: no envelope) is counted as when the session's budget is summed (A7,
# Ruling 26). The estimate prices the tokens the stream showed before the kill with these figures: a ceiling-side guess at API
# list prices, for the budget only, never shown as a cost (the row's cost stays NULL: unknown).
UNKNOWN_TURN_USD = 0.05       # a turn the say route dropped within DROP_EARLY_MS of its start: a process's first turn, $0.054 in task 7's paid check
KILLED_TURN_USD = 0.25        # any other killed turn (its deadline, a takeover, no start): a 60 s turn that loops on lookups can cost tens of cents
DROP_EARLY_MS = 10_000
TURN_WORST_USD = 0.08         # `python -m factotum assistant --sentences`: what one more model turn is allowed for before it is sent: the
                              # largest measured is a session's first turn, $0.0648 cold (2026-11-24, the stage-2 prompt and 30 tools; $0.022
                              # to $0.024 with a warm prompt cache)
EST_IN_PER_MTOK, EST_CACHE_READ_PER_MTOK, EST_CACHE_WRITE_PER_MTOK, EST_OUT_PER_MTOK = 3.0, 0.30, 3.75, 15.0
OTHERS_TOOLS = frozenset(("mail_search", "mail_thread", "mail_message", "calendar_events", "plaud_search", "plaud_summary", "slack_channels",
                          "slack_history", "slack_thread", "slack_search", "discord_channels", "discord_threads", "discord_messages",
                          "discord_search", "finding_note", "handoff_status"))       # B3: what these answer is other people's words,
                                                   # marked or not; finding_note (stage 4) is about a web page's words; handoff_status (stage 5)
                                                   # carries a Claude Code session's report; every `src_*` tool too (`_others_tool`)


def others_tool(name: str) -> bool:
    """A tool whose answer is others' words, marked or not (B3): OTHERS_TOOLS, and every `src_*` tool of his sources (stage 4:
    his own server's, but text he did not write, Planner's call 19)."""
    return name in OTHERS_TOOLS or (isinstance(name, str) and name.startswith("src_"))


# Task stats 1v (§9.1.4): a model sentence that may give a number of the owner's work. In a session that may leave Review it,
# and every later sentence of its turn, waits (`_Turn.num_held`) until the next server sentence or the turn's end; in a turn
# that called `assistant_stats` it is never said and never on the card. "one" is left out ("which one", "this one"). Any digit
# counts: the plan's `\b(?:\d|…)\b` took a one-digit number only ("14" has no word boundary between its digits). A number
# word takes its plural or ordinal ending ("dozens", "fourth"; the tens' "twenties", "twentieth"). Tested only through
# `holds_number`, which first takes out the configured projects' names and a year (fix round 1).
STATS_NUMBER_RE = re.compile(r"(?i)\d|\b(?:(?:zero|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|"
                             r"sixteen|seventeen|eighteen|nineteen|hundred|thousand|dozen)(?:s|th|ths)?|"
                             r"(?:twent|thirt|fort|fift|sixt|sevent|eight|ninet)(?:y|ies|ieth|ieths)|"
                             r"third|thirds|quarter|quarters|twice|double|couple|majority|"
                             r"percent|per cent|half|most of|rate|on time)\b")
_YEAR_RE = re.compile(r"(?<![0-9])(?:19|20)[0-9]{2}(?![0-9])")       # a year may be said aloud (rule R8)


def holds_number(s, names=()) -> bool:
    """Whether a model sentence may give a number of the owner's work (STATS_NUMBER_RE), once every configured project name
    and alias in `names` (case-insensitive, longest first, as whole words) and a year 19xx or 20xx are taken out: "Did you
    mean CS 576 or CS 596?" holds none, "CS 576 had 14 late." still does."""
    x = str(s)
    for n in sorted((n for n in names if isinstance(n, str) and n.strip()), key=len, reverse=True):
        x = re.sub(r"(?i)(?<!\w)" + re.escape(n.strip()) + r"(?!\w)", " ", x)
    return bool(STATS_NUMBER_RE.search(_YEAR_RE.sub(" ", x)))


_APOSTROPHES = str.maketrans({"’": "'", "‘": "'"})
_MARK = ""              # a probe: does the text so far end a sentence?


# --- what the model's words may say aloud -----------------------------------------------------------------------------

def clean_sentence(s: str, today, *, staged: bool, exempt=frozenset(), held: bool = False) -> str | None:
    """One sentence of the model's as it may be said and shown, or None when it must not be: a word no one reads
    (`spoken.FORBIDDEN`), "applied" (only the owner applies; the server says so once), a tier-1 claim (`claim_tier`; when
    nothing was staged the server says "Nothing new was staged." once). Kept: through `numbers` and `speakable` (a markdown mark, a
    list bullet, a task number, an id, an address, a link, a phone number, a date with its year said as a day), at most one
    clip long. A tier-2 sentence is kept: the caller asks `claim_tier` and corrects it. `exempt`: assistant_status's own sentences
    this turn, as `_same` gives them (said by the model, they are no claim and not the server's words).
    `staged` and `held` are never a tool's say-so: the caller reads both from the tray (`Assistant._tray_now`, A1, F1)."""
    raw = spoken._MD_LINE.sub("", str(s if s is not None else "").strip())
    if _dropped_why(raw, staged, exempt, held) or claim_tier(raw, staged, exempt, held) == 1:
        return None
    return _spoken_form(raw, today)


def _spoken_form(raw: str, today) -> str | None:
    """A sentence through `numbers` and `speakable`, no check of what it claims."""
    out = review_mcp.speakable(_numbers(raw, today), clipmod.MAX_CHARS, today)
    if not out or not any(c.isalpha() for c in out) or spoken.FORBIDDEN.search(out) or APPLIED_RE.search(out):
        return None
    if raw[:1].isupper() and out[:1].islower():
        out = out[:1].upper() + out[1:]
    return out


def claim_tier(s: str, staged: bool, exempt=frozenset(), held: bool = False) -> int | None:
    """1: never information (a bare option word, staged or not; a sentence that opens in Factotum's own words, "Taken back…",
    "Nothing was staged…" or "Nothing new was staged…", staged or not, A5; one with "staged" in it when this turn staged or
    the tray holds no row on the item in front, F1; a first-person claim of a change when nothing was staged); 2: the broad
    patterns, and a sentence with "staged" in it while `held` (the tray holds a row on the item in front) and nothing was
    staged this turn, F1 (said, then corrected); None: no claim, a question, or one of assistant_status's sentences (`exempt`)."""
    plain = str(s or "").translate(_APOSTROPHES).strip()
    if plain.rstrip("”\"' ").endswith("?"):
        return None
    if _same(plain) not in exempt:
        if SERVER_WORDS_RE.search(plain):
            return 1
        if STAGED_RE.search(plain):
            return 2 if held and not staged else 1
    if BARE_RE.match(plain):
        return 1
    if staged:
        return None
    if CLAIM_RE.search(plain):
        return 1
    if any(r.search(plain) for r in TIER2):
        return 2
    return None


def _same(s: str) -> str:
    """A sentence as two are compared: one space, any case, no final full stop."""
    return " ".join(str(s or "").split()).casefold().rstrip(".").strip()


def _dropped_why(s: str, staged: bool, exempt=frozenset(), held: bool = False) -> str | None:
    """Why `clean_sentence` drops `s` in a way the server then answers: "applied" (it says `not_applied`), "claim" (a tier-1
    claim with nothing staged: it says `nothing_staged`); a forbidden word, or a bare option word with something staged,
    is dropped silently."""
    plain = str(s or "").translate(_APOSTROPHES)
    if spoken.FORBIDDEN.search(plain):
        return "forbidden"
    if APPLIED_RE.search(plain):
        return "applied"
    if not staged and claim_tier(plain, staged, exempt, held) == 1:
        return "undo_claim" if UNDO_CLAIM_RE.search(plain) else "claim"
    return None


def _day_words(y, m, d, today) -> str | None:
    try:
        return dates.say_day(date(int(y), int(m), int(d)).isoformat(), today) or None
    except (ValueError, TypeError):
        return None


def _numbers(s: str, today) -> str:
    """A task number written with a hyphen, a # or three digits or more as "another task"; a date in digits WITH its year
    (11/27/2026 or 27/11/2026, 27.11.2026 or 11.27.2026, an ISO date) as the day in words; a phone number (7 or more digits with
    separators) as "a number". A day without a year, a fraction ("3/4"), "24/7" and "Task 4" stay exactly as written."""
    s = _TASK_WORD.sub(review_mcp.SAID["another_task"], s)
    s = _SLASH_DATE.sub(lambda m: _day_words(m.group(3), m.group(1), m.group(2), today) or _day_words(m.group(3), m.group(2), m.group(1), today)
                        or m.group(0), s)
    s = _DOT_DATE.sub(lambda m: _day_words(m.group(3), m.group(2), m.group(1), today) or _day_words(m.group(3), m.group(1), m.group(2), today)
                      or m.group(0), s)
    s = spoken._ISO.sub(lambda m: dates.say_day(m.group(0), today) or "", s)

    def phone(m):
        t = m.group(0)
        return SAID["a_number"] if sum(c.isdigit() for c in t) >= 7 and any(c in " .-()" for c in t.strip()) else t
    return _PHONE.sub(phone, s)


def _open_quote(line: str) -> int | None:
    """Where an opening “ with no close yet stands in `line`, or None."""
    depth, at = 0, None
    for i, c in enumerate(line):
        if c == "“":
            if depth == 0:
                at = i
            depth += 1
        elif c == "”" and depth:
            depth -= 1
    return at if depth else None


def _complete(line: str, whole: bool) -> list[str]:
    """The sentences of one line known to be complete: all of them when `whole` (a line break followed, a tool was called,
    the turn ended); else those text follows, never one inside a quotation “…” still open."""
    if whole:
        return clipmod.sentences(line)
    cut = _open_quote(line)
    cand = line if cut is None else line[:cut]
    pieces = clipmod.sentences(cand)
    if not pieces:
        return []
    if cut is None and not cand[-1:].isspace():
        return pieces[:-1]
    probe = clipmod.sentences(cand.rstrip() + " " + _MARK)
    return pieces if probe and probe[-1] == _MARK else pieces[:-1]


class _Splitter:
    """The model's text as it arrives, made into sentences once each is complete. A line break (between two messages or two
    text blocks: `KeptOpen` passes one) ends a sentence, so "…first." and "Second…" are never one run of words."""

    def __init__(self):
        self.text = ""
        self.done: dict[int, int] = {}

    def feed(self, t: str) -> list[str]:
        self.text += t
        return self._take(final=False)

    def flush(self) -> list[str]:
        return self._take(final=True)

    def _take(self, final: bool) -> list[str]:
        lines = self.text.split("\n")
        out = []
        for i, line in enumerate(lines):
            pieces = _complete(line, final or i < len(lines) - 1)
            n = self.done.get(i, 0)
            out += pieces[n:]
            self.done[i] = max(n, len(pieces))
        return out


# --- a model sentence that names a task the server says (Assist mode, design §5.6) -----------------------------------

_WORD = re.compile(r"\w+")
NAME_MIN_WORDS = 2              # a form of a name shorter than this names a task only when written capitalised mid-sentence
NAME_FIRST_WORDS = 5            # the second form of a name: its first five words
NAME_FIRST_CHARS = 6            # in a script written without spaces: a long run's first six characters
# scripts written without spaces between words (Thai, Lao, Myanmar, Khmer, kana, CJK): a run of two or more of their characters
_NOSPACE = re.compile(r"[\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff66-\uff9f]{2,}")


def _flat(text) -> str:
    return spoken.flat(text, sentences=40, words=400) if text else ""


def _words(text) -> tuple[str, ...]:
    """`text` as `names_task` compares it: through `spoken.flat` (a `Task-N`, an address, a date, markdown taken out as the
    ear gets them), case folded, its runs of word characters (any script, digits included) in order."""
    return tuple(_WORD.findall(_flat(text).casefold()))


def _name_forms(name) -> tuple[list[tuple[str, ...]], list[str], list[str]]:
    """The forms of a task's name a sentence must hold to name it: (word forms, one-word forms, runs). Its short name
    (`spoken.short`) and its first five words, each as `_words` gives it: a form of NAME_MIN_WORDS words or more with a
    word not in `spoken.SMALL` is a word form; a form of ONE word not in `spoken.SMALL` is a one-word form; small words
    only is no form ("To the"). Runs: each run of two or more characters of a script written without spaces in the name
    (`_NOSPACE`), and a long run's first NAME_FIRST_CHARS characters too."""
    raw = str(name or "")
    forms: list[tuple[str, ...]] = []
    ones: list[str] = []
    for form in (spoken.short(raw), " ".join(raw.split()[:NAME_FIRST_WORDS])):
        ws = _words(form)
        if not any(w not in spoken.SMALL for w in ws):
            continue
        if len(ws) >= NAME_MIN_WORDS:
            if ws not in forms:
                forms.append(ws)
        elif len(ws) == 1 and ws[0] not in ones:
            ones.append(ws[0])
    runs: list[str] = []
    for run in _NOSPACE.findall(_flat(raw)):
        for r in (run, run[:NAME_FIRST_CHARS]):
            if r not in runs:
                runs.append(r)
    return forms, ones, runs


CALENDAR_WORDS = frozenset(("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "january", "february",
                            "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"))
PEOPLE_READ = 500               # the most open tasks' counterpart / waiting_on values read for `common_words`


def common_words(conn, cfg: dict | None) -> frozenset:
    """Ruling 25: words a ONE-word task name never counts as, because they are written capitalised in ordinary speech:
    each configured project's name and `heard_as` alias that is one word (from `cfg`), and every word of a person's name
    the open tasks know (`counterpart`, `waiting_on`, at most PEOPLE_READ values), case folded. The weekday and month
    names are `names_task`'s own (CALENDAR_WORDS). Reads only; never raises (an unreadable source adds nothing)."""
    out: set[str] = set()
    try:
        for p in C.get(cfg or {}, "taxonomy.projects") or []:
            if isinstance(p, dict):
                for x in [p.get("name")] + list(p.get("heard_as") or []):
                    ws = _WORD.findall(str(x or "").casefold())
                    if len(ws) == 1:
                        out.add(ws[0])
    except Exception:                                            # noqa: BLE001
        pass
    try:
        for a, b in conn.execute("SELECT counterpart, waiting_on FROM tasks WHERE status = 'open' AND (counterpart IS NOT NULL "
                                 "OR waiting_on IS NOT NULL) LIMIT ?", (PEOPLE_READ,)):
            for v in (a, b):
                if isinstance(v, str) and "@" not in v:
                    out.update(w for w in _WORD.findall(v.casefold()) if w not in spoken.SMALL)
    except Exception:                                            # noqa: BLE001
        pass
    return frozenset(out)


def names_task(sentence: str, refs: list[dict], common=frozenset()) -> bool:
    """The sentence names one of `refs` ({ref, name}) when, after `spoken.flat`:
    - case folded, it holds, as whole words in order and one after another, the task's short name (`spoken.short`) or the
      first five words of its name, either of two words or more and not small words only (design §5.6);
    - a name of ONE word (as a short name or as its first words) counts only where the sentence writes it CAPITALISED and
      not as its first word ("the Email one is overdue" names it; "email is overdue" and "Email is overdue" are ordinary
      speech; Ruling 21 (a)), since a common word would otherwise silence every sentence holding it; and never (Ruling 25)
      when it is a weekday or a month (CALENDAR_WORDS), one of `common` (`common_words`: a configured project or alias, a
      person the tasks know), or in a sentence written in capitals only;
    - in a script written without spaces (Thai, Lao, Myanmar, Khmer, kana, CJK), a run of two or more of the name's
      characters, whole or its first NAME_FIRST_CHARS, appears in the sentence (Ruling 21 (b)).
    A name of small words only, or empty, names nothing. Pure; no pattern is built from task text."""
    flat = _flat(sentence)
    words = tuple(_WORD.findall(flat.casefold()))
    if not words:
        return False
    raw = _WORD.findall(flat)
    shouting = any(c.isalpha() and c.isupper() for c in flat) and not any(c.isalpha() and c.islower() for c in flat)
    for r in refs or ():
        forms, ones, runs = _name_forms(r.get("name") if isinstance(r, dict) else None)
        for form in forms:
            n = len(form)
            if any(words[i:i + n] == form for i in range(len(words) - n + 1)):
                return True
        for one in ([] if shouting else [o for o in ones if o not in CALENDAR_WORDS and o not in common]):
            if any(raw[i].casefold() == one and raw[i][:1].isupper() for i in range(1, len(raw))):
                return True
        if any(x in flat for x in runs):
            return True
    return False


def _q_of(view: dict) -> str | None:
    """The search words a view's answer would say (`spoken._search_words` reads `params.q`, then `said.q`)."""
    for k in ("params", "said"):
        d = view.get(k) if isinstance(view, dict) else None
        if isinstance(d, dict) and isinstance(d.get("q"), str) and d["q"].strip():
            return d["q"]
    return None


def owners_span(q, words) -> str | None:
    """I1 (fix round 1, and the security review of 9d874f5): the search words the SERVER may say for a model's view, taken
    from the OWNER's utterance of this turn and never from `q`: the run of his own words (`match.normalise(words)`, split)
    equal to `q`'s words, joined by one space; None when there is none. `q` must be a string of at most VIEW_WORD_MAX
    characters that `match.normalise` leaves whole: trimmed, case folded and its white space joined, it must equal its own
    normalised form exactly (a filler, a courtesy word, punctuation, a tab, a zero-width or control character dropped or
    changed: no match), so the check and what is said can never be two different strings. Nothing derived from `q` is
    returned."""
    if not isinstance(q, str) or not isinstance(words, str) or not q.strip() or len(q) > VIEW_WORD_MAX:
        return None
    nq = matchmod.normalise(q)
    if not nq or " ".join(q.casefold().split()) != nq:
        return None
    wq, ww = nq.split(), matchmod.normalise(words).split()
    n = len(wq)
    for i in range(len(ww) - n + 1):
        if ww[i:i + n] == wq:
            return " ".join(ww[i:i + n])                       # the owner's side of the match, not q
    return None


def owners_words(q, words) -> bool:
    """Whether a model's search words are the owner's own (`owners_span`)."""
    return owners_span(q, words) is not None


def _with_q(view: dict, span: str | None) -> dict:
    """A view's answer whose search words are `span` (the owner's own, `owners_span`), or none at all, so `spoken` says
    "I searched for {span}. …" or the bare search sentence ("Nothing open matches your search."). Nothing else changes."""
    out = dict(view)
    for k in ("params", "said"):
        if isinstance(out.get(k), dict) and "q" in out[k]:
            out[k] = {x: v for x, v in out[k].items() if x != "q"}
            if span:
                out[k]["q"] = span
    return out


# --- the message ---------------------------------------------------------------------------------------------------

def _state(front) -> str:
    if isinstance(front, str) and front.startswith("checkpoint:"):
        return "checkpoint"
    if turns._item_key(front):
        return "item"
    return front if front in ("end", "empty") else "empty"


def message(conn, cfg: dict, today: date, *, session_id: int, seq: int, front, words: str, by: str) -> str:
    """One turn's message, one JSON value on one line: what he said, where the review stands, the item in front as the review
    tools give it, the pending Python question, what was last said to him on this front, what he answered since Claude's last
    turn (fixed words only), how many times he tapped since then, the day and time, and `data` when anything in it is others'
    words. Never a sentence the page wrote. Reads only.

    The assistant, stage 2 (design §14.2): `mode` from the session row. REVIEW MODE: the keys above, unchanged, then `mode`
    "review" (or "review_only" for a session started for Review only, which can make no view: fix round 1, item 7), `list` (the working list, `_list_out`, or null: always null in a session started for Review only, whose
    walks are never read), `walk` null and `card` null. ASSIST MODE: `said`, `by`, `mode` "assist", `focus` (`_focus_out`:
    {ref, kind, line, heard, how} of the turn's own focus token, or null), `list`, `walk` (`_walk_out`: {kind, position, of,
    stepping}), `question`, `card` (stage 3: {id: "c:<id>", kind, heard} of the card just said while it waits, else null; never
    its words), `just_said` (on the focus key), `since`, `taps`, `today`; no `item`, no `state`.
    `data` also when a list or a focus line is in it: task names may have been written from others' text (design §5.9).
    Never a token, a nonce or a question's arguments."""
    s = _session_row(conn, session_id)
    if s is not None and s["mode"] == "assist":
        return prompts.json_breaks(json.dumps(_assist_message(conn, cfg, today, s, session_id=session_id, seq=seq, front=front,
                                                              words=words, by=by), ensure_ascii=False))
    key = turns._item_key(front)
    item = None
    if key:
        e = review_pass.entry(conn, cfg, today, key)
        v = review_pass.view(conn, cfg, today)
        item = review_mcp.item_out(e, v, today) if e and v else None
    ask, just, since, taps = _asked_and_since(conn, today, session_id, seq, front)
    msg = {"said": str(words or "")[:session.HEARD_CAP], "by": by, "state": _state(front), "item": item, "question": ask, "just_said": just,
           "since": since, "taps": taps, "today": _today_out(cfg, today)}
    if _item_others(item) or (just and just["others"]) or ask:      # a question may name a card, from a stranger's mail
        msg["data"] = review_mcp.DATA
    lst = _list_out(conn, cfg, today, s)
    msg.update(mode="review" if s is not None and s["assist_ok"] else "review_only", list=lst, walk=None, card=None)
    if lst is not None:
        msg["data"] = review_mcp.DATA
    return prompts.json_breaks(json.dumps(msg, ensure_ascii=False))


def _asked_and_since(conn, today: date, session_id: int, seq: int, front) -> tuple:
    """(the pending Python question's words, what was last said to him on `front`, his fixed answers since Claude's last
    turn, his taps since then), as the message carries them. Reads only."""
    q = session.question(conn, session_id)
    ask = review_mcp.speakable(q.get("ask"), today=today) if q and q.get("ask") else None
    just = None
    if isinstance(front, str):
        r = conn.execute("SELECT said, said_others FROM aloud_turns WHERE session_id = ? AND seq < ? AND front = ? AND said IS NOT NULL "
                         "AND said != '' ORDER BY seq DESC LIMIT 1", (session_id, seq, front)).fetchone()
        if r is not None:
            just = {"text": r[0], "others": bool(r[1])}
    last = conn.execute("SELECT seq, presses FROM aloud_turns WHERE session_id = ? AND seq < ? AND how = 'claude' ORDER BY seq DESC LIMIT 1",
                        (session_id, seq)).fetchone()
    since = [{"by": r[0], "what": r[1]} for r in conn.execute(
        "SELECT by, what FROM aloud_turns WHERE session_id = ? AND seq > ? AND seq < ? AND how IN ('matched', 'answered') ORDER BY seq",
        (session_id, last[0] if last else 0, seq)).fetchall() if isinstance(r[1], str) and re.fullmatch(r"[a-z_:]{1,30}", r[1])][-10:]
    now_p = conn.execute("SELECT presses FROM aloud_turns WHERE session_id = ? AND seq = ?", (session_id, seq)).fetchone()
    taps = max(0, int(now_p[0] or 0) - int(last[1] or 0)) if last is not None and now_p is not None and now_p[0] is not None else 0
    return ask, just, since, taps


def _today_out(cfg: dict, today: date) -> dict:
    return {"date": today.isoformat(), "said": review_mcp.day_said(today, today), "time": review_mcp._local_now(cfg).strftime("%H:%M")}


_SESSION_COLS = ("mode", "assist_ok", "walks_open", "walk_id", "list_walk_id", "focus_heard", "focus_how", "claude_seq", "claude_focus")


def _session_row(conn, session_id) -> dict | None:
    """The session row's columns a turn of the assistant reads (its mode, its walks, the open Claude turn's focus), or None."""
    r = conn.execute(f"SELECT {', '.join(_SESSION_COLS)} FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone()
    return dict(zip(_SESSION_COLS, r)) if r is not None else None


def mode_of(conn, session_id) -> str:
    """The session's mode now: "assist" or "review" (a missing session is Review's). Reads only."""
    s = _session_row(conn, session_id)
    return "assist" if s is not None and s["mode"] == "assist" else "review"


def _turn_token(s: dict | None, seq: int) -> str | None:
    """The focus token the open Claude turn `seq` was handed off with (`claude_focus`, written by `assist.hand_off` from the
    token the line was said under), or None: never `focus.current`."""
    if s is None or s.get("claude_seq") != seq or not isinstance(s.get("claude_focus"), str) or not s["claude_focus"]:
        return None
    return s["claude_focus"]


def _snapshot(conn, cfg, today, walk_id) -> dict | None:
    if type(walk_id) is not int:
        return None
    try:
        return walk.snapshot(conn, cfg, today, walk_id)
    except (walk.NoWalk, ValueError):
        return None


def _list_out(conn, cfg: dict, today: date, s: dict | None) -> dict | None:
    """The working list (the one whose places he heard) as the message carries it: {view, understood, refs: [{ref, name}]
    (at most VIEW_REFS, names cut as `assistant_view` cuts them), read (how many of its rows were said to him), position
    (the place of its cursor, or null)}; None with no working list, and without reading any walk when the session owns none
    (a session started for Review only never calls a walk function: the plan's "No public walk function on Review's path")."""
    if s is None or not s.get("walks_open") or s.get("list_walk_id") is None:
        return None
    snap = _snapshot(conn, cfg, today, s["list_walk_id"])
    if snap is None or snap["kind"] != "list":
        return None
    view = snap.get("view") if isinstance(snap.get("view"), dict) else {}
    items = snap["items"][:VIEW_REFS]
    names = _names_of(conn, [it["task_id"] for it in items])
    cur = snap.get("cursor_key")
    return {"view": view.get("view"), "understood": view.get("said") if isinstance(view.get("said"), dict) else {},
            "refs": [{"ref": it["key"], "name": spoken.flat(names.get(it["task_id"]) or "", words=40)[:VIEW_NAME_MAX]} for it in items],
            "read": snap["counts"].get("read", 0), "position": next((it["n"] for it in snap["items"] if it["key"] == cur), None)}


def _names_of(conn, ids) -> dict[int, str]:
    ks = [i for i in ids if type(i) is int]
    if not ks:
        return {}
    return {r[0]: r[1] for r in conn.execute("SELECT id, name FROM tasks WHERE id IN (SELECT value FROM json_each(?))", (json.dumps(ks),))}


def _focus_key(front) -> str | None:
    """The task key an Assist-mode turn's front names (`claude_front`: "t:<id>", or "none"), or None."""
    return front if isinstance(front, str) and REF_RE.fullmatch(front) else None


def _focus_out(conn, cfg: dict, today: date, s: dict, seq: int, front) -> tuple[dict | None, bool]:
    """({ref, kind, line, heard, how} of the turn's focus, whether its line holds others' words), or (None, False) with
    nothing in focus. `kind` the token's walk's (`list` or `one`), `line` the server's (`views.say_task`), `heard` whether
    the token's line was heard (`focus_heard`), `how` how the focus came (`focus_how`)."""
    key = _focus_key(front)
    if key is None:
        return None, False
    tok = _turn_token(s, seq)
    kind = None
    if tok is not None:
        r = conn.execute("SELECT kind FROM walks WHERE id = ?", (int(tok.split(".", 1)[0]),)).fetchone()
        kind = r[0] if r is not None else None
    line = views.say_task(conn, cfg, int(key[2:]), today=today)
    return ({"ref": key, "kind": kind, "line": line["say"] or None, "heard": tok is not None and s.get("focus_heard") == tok,
             "how": s.get("focus_how")}, bool(line["from_others"]))


def _walk_out(conn, cfg: dict, today: date, s: dict, seq: int) -> dict | None:
    """{kind, position, of, stepping} of the walk the turn's focus token names (else the session's current walk), or None."""
    tok = _turn_token(s, seq)
    wid = int(tok.split(".", 1)[0]) if tok is not None else s.get("walk_id")
    if not s.get("walks_open"):
        return None
    snap = _snapshot(conn, cfg, today, wid)
    if snap is None:
        return None
    cur = snap.get("cursor_key")
    return {"kind": snap["kind"], "position": next((it["n"] for it in snap["items"] if it["key"] == cur), None),
            "of": len(snap["items"]), "stepping": bool(snap.get("stepping"))}


def _assist_message(conn, cfg: dict, today: date, s: dict, *, session_id: int, seq: int, front, words: str, by: str) -> dict:
    key = _focus_key(front)
    foc, foc_others = _focus_out(conn, cfg, today, s, seq, front)
    lst = _list_out(conn, cfg, today, s)
    ask, just, since, taps = _asked_and_since(conn, today, session_id, seq, key)
    last = stats_voice.last(conn, session_id)                   # task stats 1v: the session's newest ask, as ids and names
    msg = {"said": str(words or "")[:session.HEARD_CAP], "by": by, "mode": "assist", "focus": foc, "list": lst,
           "walk": _walk_out(conn, cfg, today, s, seq), "question": ask, "card": _card_out(conn, session_id),
           "stats": stats_voice.understood(last) if last is not None else None, "just_said": just, "since": since,
           "taps": taps, "today": _today_out(cfg, today)}
    from . import assist
    scr = assist.screen_of(conn, session_id, seq)               # calendar edit and Talk (2026-11-28): the Calendar tab's days and
    if scr is not None:                                         # the day selected, only when the turn was said from it, so a turn
        msg["screen"] = scr                                     # without one is the message it was
    if foc is not None or lst is not None or foc_others or (just and just["others"]) or ask or (msg["card"] or {}).get("kind") == "finding":
        msg["data"] = review_mcp.DATA                           # a finding's claims are a web page's words (stage 4)
    return msg


def _card_out(conn, session_id: int) -> dict | None:
    """The card just said (stage 3), as the message carries it: {id: "c:<id>", kind, heard}, while it waits; never its title
    (the model's own words, said by the server) or its body. None otherwise."""
    st = conn.execute("SELECT card_said_json FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone()
    try:
        said = json.loads(st[0]) if st is not None and st[0] else None
    except ValueError:
        return None
    cid = said.get("id") if isinstance(said, dict) else None
    c = cardsmod.get(conn, cid) if type(cid) is int else None
    if c is None or c["state"] != "waiting":
        return None
    if c["kind"] == "finding":                 # stage 4: its fixed fields as marked data (`outside.card_for_model`)
        return outside.card_for_model(conn, cid)
    return {"id": f"c:{cid}", "kind": c["kind"], "heard": c["heard_at"] is not None}


def message_ids(text: str) -> list[int]:
    """The task ids a message hands the model (its focus's ref and its list's refs), to be recorded as seen."""
    try:
        m = json.loads(text)
    except ValueError:
        return []
    refs = [((m.get("focus") or {}).get("ref"))] + [r.get("ref") for r in ((m.get("list") or {}).get("refs") or []) if isinstance(r, dict)] \
        + [(m.get("card") or {}).get("about") if isinstance(m.get("card"), dict) else None]     # a finding's task (stage 4)
    return list(dict.fromkeys(int(x[2:]) for x in refs if isinstance(x, str) and REF_RE.fullmatch(x)))


def _fed_strangers(msg) -> bool:
    """V3's security rounds: the message hands the model words others wrote, exactly when it carries `data`, the marker the
    message builders already set (Review's `message`: an item with others' words, a `just_said` with others, a pending
    question, a list; Assist mode's `_assist_message`: a focus, a list, a focus line with others' parts, a `just_said` with
    others, a pending question, a finding card), in both modes. No second, narrower list (the lead's ruling, security round 2:
    fail closed). Recorded on the turn's row before the line is written (`aloud_turns.fed_strangers`), for assistant_edit's
    gate (`mcp_server._strangers_in_talk`). Pure."""
    return isinstance(msg, dict) and bool(msg.get("data"))


def _item_others(item) -> bool:
    """The item on the wire carries words others wrote: its `from_others`, or a card (named by mail triage from a stranger's mail)."""
    return bool(item) and (bool(item.get("from_others")) or item.get("kind") == "card")


def head(cfg: dict | None = None) -> str:
    """`prompts/assistant.md` (`PROMPT`) filled in one pass with the server's words only."""
    return prompts.fill(PROMPT.read_text(encoding="utf-8"), {"data": review_mcp.DATA, "max": "three"}).strip()


# --- one turn's buffer --------------------------------------------------------------------------------------------

class Reply:
    """One turn's spoken reply as it is made, for the page's long-poll. `sentences` only grows ({text, id, part}); `status`
    is the newest tool's friendly name, None once text comes after it; `passed` once the owner went past the turn; `done`
    with `final` ({question, tray, pass}) when the turn has ended. Thread-safe."""

    def __init__(self, seq: int):
        self.seq = seq
        self.sentences: list[dict] = []
        self.status: str | None = None
        self.done = False
        self.passed = False
        self.final: dict | None = None
        self.others = False
        self._cond = threading.Condition()

    def _set(self, **kw) -> None:
        with self._cond:
            for k, v in kw.items():
                setattr(self, k, v)
            self._cond.notify_all()

    def add(self, s: dict) -> None:
        with self._cond:
            self.sentences.append(s)
            self._cond.notify_all()

    def wait(self, after: int, timeout_s: float) -> dict:
        """At once when there are sentences past `after`, or it is done or passed; else at the next change (a status, a
        sentence, the end) or when `timeout_s` runs out."""
        after = max(0, int(after or 0))
        with self._cond:
            if not (len(self.sentences) > after or self.done or self.passed):
                self._cond.wait(max(0.0, float(timeout_s)))
            return {"sentences": list(self.sentences[after:]), "status": self.status, "done": self.done, "passed": self.passed,
                    "final": self.final, "others": self.others}


# --- the turn -----------------------------------------------------------------------------------------------------

_END = object()


class _Gone(Exception):
    """The turn was dropped, passed or killed before its line was written: it starts nothing and writes nothing (A3)."""


class _Turn:
    """One sentence's turn: its Reply, the events the process's listener puts on `q` (the listener never blocks), the
    sentences said and kept, and what the tools did."""

    def __init__(self, reply: Reply, *, session_id, seq, front, presses, words, by, today, token=None):
        self.reply = reply
        self.sid, self.seq, self.front, self.presses, self.words, self.by, self.today = session_id, seq, front, presses, words, by, today
        # the assistant, stage 2 (Task 9): what a turn of either mode keeps besides
        self.token = token                  # the focus token the line was said under (Assist mode; else the row's claude_focus)
        self.run_mark: int | None = None    # this turn's `runs_open` row (claude/marks.py), removed with its record
        self.mode = "review"                # the session's mode when the turn began
        self.cfg: dict | None = None
        self.assist_ok = False              # the session may leave Review (it may make a view; `claude_viewed` is read for it)
        self.held: list[str] = []           # Assist mode: model sentences after the first, held to the turn's end (no view: said)
        self.after_view = False             # assistant_view answered listed or none: the model's words after it are not said
        self.view_said = False              # the view's page (or its "Nothing …") was said: never twice
        self.focused: str | None = None     # assistant_focus brought this ref into focus: its line is said at the turn's end
        self.focus_said = False
        self.step_said: str | None = None   # stage 3: a stepped list's move or decision reached its pause or its end ("checkpoint" |
                                            # "end"): the server says it at the turn's end
        # task stats 1v (§9.1.4): the numbers hold, in a session that may leave Review (`assist_ok`), either mode
        self.stats_called = False           # this turn called `assistant_stats` (its call, or any result of it)
        self.stats_said = False             # the server said the statistics' sentences: never twice
        self.stats_ok = False               # the tool answered `said`
        self.stats_mark: int | None = None  # len(spoken) at the call: nothing said after it ends the turn with `stats_none`
        self.stat_names: tuple | None = None   # the configured projects' names and aliases, read once per turn (`_holds_number`)
        self.num_hold = False               # a model sentence matched STATS_NUMBER_RE: from it on, what would be said waits
        self.num_held: list[tuple] = []     # (cleaned, raw, claim, on_card), in the order `_say` would have said them today
        self.tags: dict[str, dict] = {}     # a server sentence's tag for the page (the focus token it says): text → tag
        self.ref_names: dict[int, str] = {} # the tasks this turn handed the model (message, view, focus) by id: names_task's refs
        self.common: frozenset = frozenset()  # words a one-word name never counts as this turn (Ruling 25, `common_words`)
        self.q: queue.Queue = queue.Queue()
        self.split = _Splitter()
        self.card: list[str] = []           # every cleaned sentence of the model's
        self.spoken: list[str] = []         # every text said aloud, the model's and the server's, in order
        self.n_spoken = 0
        self.chars = 0
        self.full = False
        self.more = False
        self.others = False                 # a result of THIS turn's own call carried others' words (`data` / `from_others`, or an OTHERS_TOOLS call)
        self.rev0: int | None = None        # the tray's revision when the turn began: "staged this turn" is its rows of origin assistant above it (A1)
        self.snap: dict = {}                # the tray's rows then, {key: (entry, meta)}: what a turn took back or replaced is said (A2)
        self.calls: dict = {}               # this turn's tool calls by their id: a result is read only as the result of ITS call (A6)
        self.usage: dict = {}               # the stream's newest counts per model call: a killed turn's budget estimate (A7)
        self.stale_q: dict | None = None    # a question this turn asked about an item no longer in front: cleared, never said
        self.killed: str | None = None      # why this turn's process was killed under it: dropped | ended | replaced | no start
        self.item_others = False            # the item in the message carries others' words: a reply about it may quote them
        self.status_says: set[str] = set()  # assistant_status's sentences this turn, as `_same` gives them: said by the model, no claim
        self.reread: dict | None = None     # {key, entry, texts}: the item read again after `changed`
        self.changed = False                # focus_decide answered `changed`: the item is read again, not only its question
        self.undone: list[str] = []         # what this turn's focus_undo said it took back: said by the server (an undo deletes rows, so no read-back)
        self.undone_named = False           # calendar edit and Talk: that focus_undo took back a call of assistant_edit whole
        self.edit_said: tuple | None = None  # (said, day) of this turn's assistant_edit that staged nothing: said by the server if fixed
        self.asking = False                 # a tool answered `asking`: the owner is being asked; the model's words after it go to the card only
        self.dropped: set[str] = set()      # what the server answers at the end: claim, undo_claim, applied
        self.tools: list[dict] = []
        self.init_seen = False
        self.t_send: float | None = None
        self.first_ms: int | None = None
        self.last_model: str | None = None
        self.thread: threading.Thread | None = None

    def on_event(self, ev: dict) -> None:
        """The process's listener: a field set or one put on the queue, and back. Never blocks."""
        if isinstance(ev, dict) and ev.get("type") == "init":
            self.init_seen = True
        self.q.put(ev)


def _has_data(x) -> bool:
    if isinstance(x, dict):
        return bool(x.get("data")) or bool(x.get("from_others")) or any(_has_data(v) for v in x.values())
    if isinstance(x, list):
        return any(_has_data(v) for v in x)
    return False


def _seen_usage(t, model) -> runner.Usage | None:
    """The tokens a turn's stream showed (each model call's newest counts, summed), as a Usage whose turns and API time are
    unknown (None), or None when the stream showed none."""
    if not t.usage:
        return None
    tot = {k: sum(int(u.get(k) or 0) for u in t.usage.values()) for k in ("input_tokens", "cache_read_tokens", "cache_write_tokens", "output_tokens")}
    return runner.Usage(model, tot["input_tokens"], tot["output_tokens"], tot["cache_read_tokens"], tot["cache_write_tokens"], None, None, True)


def estimate_usd(input_tokens, output_tokens, cache_read_tokens, cache_write_tokens) -> float:
    """What the counts would cost at the EST_* figures: for the session's budget only, never shown as a cost."""
    n = lambda v: max(0, int(v or 0))                    # noqa: E731
    return (n(input_tokens) * EST_IN_PER_MTOK + n(cache_read_tokens) * EST_CACHE_READ_PER_MTOK + n(cache_write_tokens) * EST_CACHE_WRITE_PER_MTOK
            + n(output_tokens) * EST_OUT_PER_MTOK) / 1_000_000


def counted_usd(r) -> float:
    """One `aloud-turn` row as the session's budget counts it (A7, Ruling 26): its cost when one was reported; a Claude row with
    no cost (NULL, or the 0 an earlier build wrote with no tokens) is max(the floor, the estimate of the tokens it kept), where
    the floor is UNKNOWN_TURN_USD for a turn the say route dropped within DROP_EARLY_MS and KILLED_TURN_USD for any other."""
    cost = r["cost_usd"]
    no_cost = cost is None or (r["claude"] == 1 and r["input_tokens"] is None and not float(cost or 0))
    if not no_cost:
        return float(cost or 0)
    if r["claude"] != 1:
        return 0.0
    early = str(r["error"] or "").startswith("killed: dropped") and int(r["duration_ms"] or 0) < DROP_EARLY_MS
    return max(UNKNOWN_TURN_USD if early else KILLED_TURN_USD,
               estimate_usd(r["input_tokens"], r["output_tokens"], r["cache_read_tokens"], r["cache_write_tokens"]))


def _parts(words: list[str]) -> str:
    parts = words[:review_mcp.CLAUDE_PARTS] + ([review_mcp.SAID["and_more"]] if len(words) > review_mcp.CLAUDE_PARTS else [])
    return ", ".join(parts)


_EDIT_KEY = re.compile(r"[0-9]{1,12}:edit-([a-z_]{1,20})")
_DUE_KEY = re.compile(r"[0-9]{1,12}:due")
_REMIND_KEY = re.compile(r"[0-9]{1,12}:r")
_PLAN_KEY = re.compile(r"[0-9]{1,12}:plan")              # the plan by voice (stage 3): a plan's own key (plans.SUFFIX)


def _back_words(k: str, e: dict, m: dict, today) -> list[str]:
    """A row taken back, in the words focus_edit uses for a withdrawal ("its date left as it was"), else what it staged."""
    x = _EDIT_KEY.fullmatch(k)
    if x and x.group(1) in review_mcp.FIELD_SAID:
        return [review_mcp.EDIT_WORDS["back"].format(field=review_mcp.FIELD_SAID[x.group(1)])]
    if _DUE_KEY.fullmatch(k):
        return [review_mcp.EDIT_WORDS["back"].format(field=review_mcp.FIELD_SAID["due"])]
    if _PLAN_KEY.fullmatch(k):
        return [review_mcp.EDIT_WORDS["back"].format(field=review_mcp.FIELD_SAID["plan"])]
    return review_mcp._claude_words(k, e, m, today)


def _yours_words(k: str, e: dict, m: dict, today) -> list[str]:
    """What of the owner's a row of the assistant's replaced, in plain words: "its name", "its date", "its reminder", or the
    decision's word ("kept")."""
    x = _EDIT_KEY.fullmatch(k)
    if x and x.group(1) in review_mcp.FIELD_SAID:
        return [SAID["its"].format(parts=review_mcp.FIELD_SAID[x.group(1)])]
    if _DUE_KEY.fullmatch(k):
        return [SAID["its"].format(parts=review_mcp.FIELD_SAID["due"])]
    if _REMIND_KEY.fullmatch(k):
        return [SAID["its"].format(parts=SAID["reminder"])]
    if _PLAN_KEY.fullmatch(k):
        return [SAID["its"].format(parts=review_mcp.FIELD_SAID["plan"])]
    return review_mcp._claude_words(k, e, m, today)


class _Warm:
    """A warm start in flight for one session: `done` is set when it has stored its process or given up; `cancelled` (set
    under the assistant's lock by an end, or by a turn that stopped waiting for it) means it must end what it started."""

    def __init__(self, session_id: int):
        self.sid = session_id
        self.done = threading.Event()
        self.cancelled = False


class Assistant:
    """`app.state.assistant`: at most one `claude` process, for one session. `cfg_fn()` is the effective config now,
    `clips_fn()` the clip store (or None), `voice_fn()` the reading voice's name."""

    def __init__(self, db: str, cfg_fn, clips_fn, voice_fn, *, popen_=subprocess.Popen, killpg_=os.killpg, start_timeout_s=30):
        self.db = str(db)
        self.cfg_fn, self.clips_fn, self.voice_fn = cfg_fn, clips_fn, voice_fn
        self._popen, self._killpg = popen_, killpg_
        self.start_timeout_s = start_timeout_s
        self._lock = threading.RLock()
        self._proc: runner.KeptOpen | None = None
        self._proc_sid: int | None = None
        self._running: _Turn | None = None
        self._replies: dict[int, collections.OrderedDict] = {}
        self._signed_out_at: float | None = None
        self._missing_at: float | None = None
        self._leftover: tuple | None = None
        self._watch: threading.Thread | None = None
        self._stop = threading.Event()
        self._warming: dict[int, _Warm] = {}
        self.on_lookup = None               # stage 4: called (no argument) after a turn's lookup_request queued a lookup: the worker looks now

    # --- what the route asks ------------------------------------------------------------------------------------

    def _budget(self, cfg: dict) -> float:
        return float(C.get(cfg, f"claude.budgets_usd.{KIND}", runner.BUDGETS_USD[KIND]))

    def _spent(self, conn, session_id: int) -> float:
        """What this session's turns have cost, as the budget counts them (`counted_usd`). Reads only."""
        cur = conn.execute("SELECT cost_usd, claude, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, error, duration_ms "
                           "FROM runs WHERE kind = ? AND session = ?", (LOG_KIND, str(session_id)))
        cols = [d[0] for d in cur.description]
        return float(sum(counted_usd(dict(zip(cols, r))) for r in cur.fetchall()))

    def why_not(self, conn, cfg: dict, session_id: int, today) -> str | None:
        """None when a sentence may go to Claude, else what to say instead: no_claude after a dead login (for SIGNED_OUT_S) or a
        start that found no program (for MISSING_S),
        spent when this session's turns have cost its budget. Whether sentences are on at all is the route's call. Reads only."""
        twin = "_assist" if mode_of(conn, session_id) == "assist" else ""     # Assist mode: the why without Review's options
        at = self._signed_out_at
        if at is not None and time.monotonic() - at < SIGNED_OUT_S:
            return SAID["no_claude" + twin]
        at = self._missing_at                                     # B4: no program found, remembered as a dead login is
        if at is not None and time.monotonic() - at < MISSING_S:
            return SAID["no_claude" + twin]
        if self._spent(conn, session_id) >= self._budget(cfg) - 1e-9:
            return SAID["spent" + twin]
        return None

    def running(self, session_id: int, seq: int) -> bool:
        """A thread here is running the Claude turn `seq` of `session_id` (B7: when none is, an open turn on the row is a
        leftover, and the say route drops it at once rather than waiting for the watchdog)."""
        with self._lock:
            t = self._running
            return t is not None and t.sid == session_id and t.seq == seq and t.thread is not None and t.thread.is_alive()

    def reply(self, session_id: int, seq: int) -> Reply | None:
        with self._lock:
            return (self._replies.get(session_id) or {}).get(seq)

    def begin(self, *, session_id, seq, front, presses, words, by, today, token: str | None = None) -> Reply:
        """The Claude turn `seq` (opened on the session row by `turns.hand_off`) on a thread of its own; answers its Reply at once.
        A turn still running is marked passed; the new turn's thread waits for it up to BUSY_WAIT_S, then kills its process.
        `token` (Assist mode): the focus token the line was said under; a turn whose token is not the one `assist.hand_off`
        put on the row for this seq (`claude_focus`) starts nothing and says nothing (passed). None: the row's is taken.
        Never `focus.current`."""
        r = Reply(seq)
        t = _Turn(r, session_id=session_id, seq=seq, front=front, presses=presses, words=words, by=by, today=today,
                  token=token if isinstance(token, str) and token else None)
        with self._lock:
            for other in [x for x in self._replies if x != session_id]:     # B5: another session's replies are never asked for again
                del self._replies[other]
            slot = self._replies.setdefault(session_id, collections.OrderedDict())
            slot[seq] = r
            while len(slot) > REPLIES_KEPT:
                slot.popitem(last=False)
            prev = self._running
            t.thread = threading.Thread(target=self._run, args=(t, prev), daemon=True, name="aloud-assistant")
            self._running = t
            t.thread.start()                                     # M1: under the lock, so `running`, `drop` and `_busy` never see the
                                                                 # running turn with no thread, or one not started (its _run waits for the lock)
            self._watch_on()
        return r

    def _watch_on(self) -> None:
        """Under `self._lock`: the watchdog runs (a process waiting for a session that goes quiet is ended by it)."""
        if not self._stop.is_set() and (self._watch is None or not self._watch.is_alive()):
            self._watch = threading.Thread(target=self._watch_loop, daemon=True, name="aloud-assistant-watch")
            self._watch.start()

    def warm(self, session_id: int) -> str | None:
        """The session's process started now, before its first sentence (stage 5, task 4): nothing is written to it and it
        writes no `runs` row; not measured to be free: at most a fraction of a cent a session (Ruling 1). The prompt still rides
        on the first turn (`aloud_prompted` stays False). None: a process
        for this session now waits (or one already did). Else why not: busy (a turn runs), unavailable (`why_not` would
        refuse, or Claude was found unable to run here today), spent, passed (the session is not live, it ended or was taken
        over meanwhile, an end or a turn that stopped waiting cancelled it, or the nonce on the row moved), start (the
        process could not start; silent: the first turn tries again as before). Never raises, logs no run, writes no line.

        The same steps as `_process`'s start, in an order that never takes a turn's place: the session the live one BEFORE a
        stored process is taken out (a late warm of an ended session never closes the live session's, S3); the budget left; the process
        started with a fresh nonce; that nonce put on the row only while the row still holds the one read before the start
        (`set_nonce_for(expect=)`: a turn that started its own meanwhile wrote its own, which stays); the session still the
        live one; then, under the lock, stored only when no end cancelled it, no process is there and no turn runs but one
        waiting for this very start (`_process` waits up to WARM_WAIT_S, then cancels it, waits up to WARM_CANCEL_WAIT_S more
        for it to end and only then starts its own, S4). Whatever is
        not stored is killed. No lock is held across the start, the kill or a database write."""
        w = _Warm(session_id)
        old = None
        k = None
        try:
            with self._lock:
                if self._stop.is_set():
                    return "passed"
                if self._busy():
                    return "busy"
                if session_id in self._warming:
                    return None                                  # one is on its way
                if self._proc is not None and self._proc_sid == session_id and self._proc.alive:
                    return None
                self._warming[session_id] = w
            cfg = self.cfg_fn()
            conn = connect(self.db)
            try:
                lv = session.live(conn)
                if lv is None or lv["id"] != session_id:
                    return "passed"                              # S3: before anything stored is touched: a late warm of an
                                                                 # ended session never closes the live session's process
                with self._lock:
                    if w.cancelled or self._stop.is_set():
                        return "passed"
                    if self._busy() and self._running.sid != session_id:
                        return "busy"                            # another session's turn; one of this session (which may be
                                                                 # waiting for this very start) is not, as at the store below
                    if self._proc is not None and self._proc_sid == session_id and self._proc.alive:
                        return None                              # a turn of this session started one meanwhile
                    old, self._proc, self._proc_sid = self._proc, None, None
                if old is not None:
                    old.close(wait_s=2)                          # another session's, or one that ended
                today = date.today()
                why = self.why_not(conn, cfg, session_id, today)
                if why in (SAID["spent"], SAID["spent_assist"]):
                    return "spent"
                if why is not None or runner.unavailable_today(conn, today) is not None:
                    return "unavailable"
                left = self._budget(cfg) - self._spent(conn, session_id)
                r = conn.execute("SELECT claude_nonce FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone()
                before = r[0] if r is not None else None
            finally:
                conn.close()
            if left <= 0:
                return "spent"
            nonce = secrets.token_hex(8)
            k = self._start(cfg, session_id, left, nonce)
            if k.start_error:
                k = None
                return "start"
            if not session.set_nonce_for(self.db, session_id, nonce, expect=before):
                return "passed"                                  # the session ended, or a turn's own process is bound to the row
            conn = connect(self.db)
            try:
                lv = session.live(conn)
            finally:
                conn.close()
            if lv is None or lv["id"] != session_id:
                return "passed"
            with self._lock:
                run = self._running
                turn_ok = run is None or run.thread is None or not run.thread.is_alive() or run.sid == session_id
                if w.cancelled or self._stop.is_set() or self._proc is not None or not turn_ok or not k.alive:
                    return "passed"
                self._proc, self._proc_sid = k, session_id
                k = None                                         # stored: not ours to kill any more
                self._watch_on()
                return None
        except Exception as e:                                   # noqa: BLE001: a warm start never fails the route
            print(f"factotum: Review aloud's warm start: {type(e).__name__}: {e}", file=sys.stderr)
            return "start"
        finally:
            if k is not None:
                k.kill()                                         # started and not stored: never left running untracked
            with self._lock:
                if self._warming.get(session_id) is w:
                    del self._warming[session_id]
                w.done.set()

    def end(self, why: str, keep: int | None = None, final: bool = False, only: int | None = None) -> None:
        """The process closed (stdin, then the group); a turn running on it is passed. `keep` (a start's new session): the
        process and a turn of that session are left alone, so an end that runs late never takes the new session's. `only` (a
        stop): only that session's process and turn are ended. `final` (the app's shutdown): the watchdog stops too and no turn
        starts it again. Never raises."""
        if final:
            self._stop.set()
            w = self._watch
            if w is not None and w is not threading.current_thread():
                w.join(2)
        try:
            with self._lock:
                for w in self._warming.values():                # a warm start in flight for a session this end ends: it ends what it starts
                    if (keep is None or w.sid != keep) and (only is None or w.sid == only):
                        w.cancelled = True
                if keep is not None and self._proc_sid == keep:
                    return
                if only is not None and self._proc is not None and self._proc_sid != only:
                    return
                k, self._proc, self._proc_sid = self._proc, None, None
                running = self._running
            if only is not None and running is not None and running.sid != only:
                running = None
            if running is not None and running.sid != keep and running.thread is not None and running.thread.is_alive():
                running.killed = running.killed or "ended"
                running.reply._set(passed=True)
                if k is not None:
                    k.kill()
            elif k is not None:
                k.close(wait_s=2)
        except Exception as e:                                   # noqa: BLE001: end never raises
            print(f"factotum: Review aloud's assistant did not end cleanly ({why}): {e}", file=sys.stderr)

    def drop(self, session_id: int, seq: int) -> None:
        """The open Claude turn `seq` of `session_id` is one the owner has pressed past and a new sentence is waiting (the say
        route, Ruling 16): the session's process is killed first (so nothing of the old turn can write under the new one),
        the turn running here is marked passed and done (its poll lets it go; its thread still records it), then the Claude
        turn is closed on the session row, only while it is still `seq`'s. Bounded: the kill and reap (KEPT_KILL_WAIT_S +
        KEPT_JOIN_S, 3 s) and one short write on a connection of its own; never waits for the turn's thread. Never raises."""
        try:
            with self._lock:
                running = self._running
                alive = running is not None and running.thread is not None and running.thread.is_alive()
                mine = alive and running.sid == session_id and running.seq == seq
                k = None
                if mine or not alive:                            # B7: never the process or turn of a newer seq
                    k = self._proc if self._proc_sid == session_id else None
                    if k is not None:
                        self._proc, self._proc_sid = None, None
                if mine:
                    running.killed = running.killed or "dropped"
            if mine:
                running.reply._set(passed=True, done=True)
            if k is not None:
                k.kill()
        except Exception as e:                                   # noqa: BLE001: drop never raises
            print(f"factotum: Review aloud's assistant did not drop turn {seq}: {e}", file=sys.stderr)
        w = None
        try:
            w = connect(self.db)
            session.close_claude(w, session_id, seq)
            w.commit()
        except Exception as e:                                   # noqa: BLE001: the say then answers busy; the watch closes a leftover
            print(f"factotum: Review aloud's turn {seq} could not be closed: {e}", file=sys.stderr)
            if w is not None:
                with contextlib.suppress(Exception):
                    w.rollback()
        finally:
            if w is not None:
                with contextlib.suppress(Exception):
                    w.close()

    # --- the watchdog ---------------------------------------------------------------------------------------------

    def _watch_loop(self) -> None:
        while not self._stop.wait(WATCH_S):
            try:
                self.watch_once()
            except Exception as e:                               # noqa: BLE001: the watch goes on
                print(f"factotum: Review aloud's watch: {e}", file=sys.stderr)

    def _busy(self) -> bool:
        t = self._running
        return t is not None and t.thread is not None and t.thread.is_alive()

    def watch_once(self) -> None:
        """The process ends when its session is no longer the live one (another instance took it over, it went quiet, it
        stopped); a Claude turn left open on the live session's row while no turn runs here, seen so twice running, is
        closed (A1: otherwise every later sentence would be refused as busy)."""
        conn = connect(self.db)
        try:
            lv = session.live(conn)
            with self._lock:
                sid = self._proc_sid
            if sid is not None and (lv is None or lv["id"] != sid):
                self.end("not live", only=sid)                   # the session it watched: never one that took its place meanwhile
            t = session.claude_turn(conn, lv["id"]) if lv else None
            if t is None or self._busy():
                self._leftover = None
                return
            key = (lv["id"], t["seq"])
            if self._leftover != key:
                self._leftover = key
                return
            self._leftover = None
            try:
                session.close_claude(conn, lv["id"], t["seq"])
                conn.commit()
            except BaseException:
                with contextlib.suppress(Exception):
                    conn.rollback()
                raise
        finally:
            with contextlib.suppress(Exception):
                conn.close()

    # --- the process ------------------------------------------------------------------------------------------------

    def _start(self, cfg: dict, session_id: int, budget_usd: float, nonce: str) -> runner.KeptOpen:
        run_dir = Path(self.db).resolve().parent / "runs" / "aloud" / str(session_id)
        run_dir.mkdir(parents=True, exist_ok=True)
        env_mcp = {"PYTHONPATH": str(C.ROOT), "FACTOTUM_DB": self.db, "FACTOTUM_ALOUD_SESSION": str(int(session_id)),
                   "FACTOTUM_ALOUD_RUN_DIR": str(run_dir), "FACTOTUM_ALOUD_NONCE": nonce}
        if cfg.get("_path"):
            env_mcp["FACTOTUM_CONFIG"] = str(cfg["_path"])
        servers = {"factotum": {"command": sys.executable, "args": ["-m", "factotum", "mcp"], "env": env_mcp}}
        c = connect(self.db)
        try:
            r = c.execute("SELECT * FROM aloud_sessions WHERE id = ?", (int(session_id),))
            row = dict(zip([x[0] for x in r.description], r.fetchone() or ())) or None
            names = mcp_server.aloud_names(cfg, row, c)          # decided once, at the process's start (Planner's call 9), as the child does
        finally:
            c.close()
        cmd = runner.kept_command(cfg, KIND, allowed_tools=["mcp__factotum__" + t for t in names], mcp_servers=servers,
                                  model=str(C.value(cfg, "claude.aloud.model")), budget_usd=round(max(budget_usd, 0.0), 4))
        env = dict(os.environ)
        env.pop("FACTOTUM_RUN_DIR", None)                    # the child would take itself for a chat turn's server, with no writer
        env["FACTOTUM_ALOUD"] = "1"
        return runner.KeptOpen(cmd, env=env, cwd=str(run_dir), stderr_path=str(run_dir / "stderr.txt"), popen_=self._popen, killpg_=self._killpg)

    def _live(self, t: _Turn) -> bool:
        """Under `self._lock`: `t` is still the running turn and nobody passed, killed or dropped it (A3)."""
        return self._running is t and not t.reply.passed and t.killed is None

    def _process(self, t: _Turn, cfg: dict, session_id: int, conn) -> tuple[runner.KeptOpen | None, bool, str | None]:
        """(the session's process, whether this turn is its first, a failure: missing | spent | start | passed) — one per
        service. A process is started, and stored, only for the running turn (A3): one started for a turn that died
        meanwhile is ended at once. Each start writes a fresh nonce on the session row and hands the same to the MCP child
        (`FACTOTUM_ALOUD_NONCE`, Ruling 28), so no child but the newest process's can pass the guard."""
        with self._lock:
            if not self._live(t):
                return None, False, "passed"
            warm = self._warming.get(session_id)
        if warm is not None:
            warm.done.wait(WARM_WAIT_S)                          # a warm start for this session in flight: its process, if it lands in time
            with self._lock:
                if not warm.done.is_set():
                    warm.cancelled = True                        # given up on: it ends what it starts, and it never stores its process
            warm.done.wait(WARM_CANCEL_WAIT_S)                   # S4: and the turn starts its own only once that is done (bounded),
                                                                 # so two `claude` processes never run side by side
        with self._lock:
            if warm is not None and not self._live(t):
                return None, False, "passed"
            k, sid = self._proc, self._proc_sid
            if k is not None and sid == session_id and k.alive:
                return k, not getattr(k, "aloud_prompted", False), None
            self._proc, self._proc_sid = None, None
        if k is not None:
            k.close(wait_s=2)                                    # another session's, or one that ended
        left = self._budget(cfg) - self._spent(conn, session_id)
        if left <= 0:
            return None, False, "spent"
        nonce = secrets.token_hex(8)
        if not session.set_nonce_for(self.db, session_id, nonce):
            return None, False, "passed"                         # the session ended: nothing starts for it
        with self._lock:
            if not self._live(t):
                return None, False, "passed"
        k = self._start(cfg, session_id, left, nonce)
        if k.start_error:
            if k.start_error.startswith(runner._MISSING):
                self._missing_at = time.monotonic()
                return k, True, "missing"
            return k, True, "start"
        with self._lock:
            if self._live(t):
                self._proc, self._proc_sid = k, session_id
                return k, True, None
        k.kill()                                                 # its turn died while it started: never left running untracked
        return None, False, "passed"

    # --- the turn's thread --------------------------------------------------------------------------------------------

    def _run(self, t: _Turn, prev: _Turn | None) -> None:
        res, fail, k, first = None, None, None, False
        speaker = None
        cfg = None
        try:
            with self._lock:
                if not self._live(t):
                    raise _Gone()
            if prev is not None and prev.thread is not None and prev.thread.is_alive():
                prev.reply._set(passed=True)
                prev.thread.join(BUSY_WAIT_S)
                if prev.thread.is_alive():
                    with self._lock:
                        old = self._proc
                        self._proc, self._proc_sid = None, None
                    if old is not None:
                        prev.killed = prev.killed or "replaced"
                        old.kill()
                    prev.thread.join(runner.KEPT_KILL_WAIT_S + 1)
            with self._lock:
                if not self._live(t):                            # dropped or passed while it waited: it starts and writes nothing
                    raise _Gone()
            cfg = self.cfg_fn()
            t.cfg = cfg
            conn = connect(self.db)
            try:
                srow = _session_row(conn, t.sid)
                t.mode = "assist" if srow is not None and srow["mode"] == "assist" else "review"
                t.assist_ok = bool(srow is not None and srow["assist_ok"])
                if t.mode == "assist":
                    row_tok = _turn_token(srow, t.seq)           # the token assist.hand_off put on the row for this turn
                    if t.token is not None and row_tok != t.token:
                        raise _Gone()                            # the line was said under another focus: it starts and says nothing
                    t.token = row_tok
                snap = tray.read(conn)
                t.rev0, t.snap = int(snap["rev"]), {k_: (e_, m_) for k_, e_, m_ in snap["entries"]}
                k, first, fail = self._process(t, cfg, t.sid, conn)
                text, ids = None, []
                fed = False
                if fail is None:
                    text = message(conn, cfg, t.today, session_id=t.sid, seq=t.seq, front=t.front, words=t.words, by=t.by)
                    fed = _fed_strangers(json.loads(text))
                    t.item_others = _item_others(json.loads(text).get("item")) or bool((json.loads(text).get("card") or {}).get("findings"))
                    ids = message_ids(text)
                    if ids:
                        t.ref_names.update(_names_of(conn, ids))
                        t.item_others = t.item_others or bool(json.loads(text).get("data"))
                    if t.mode == "assist":
                        t.common = common_words(conn, cfg)       # once per turn, with the refs (Ruling 25)
                    if first:
                        text = head(cfg) + "\n\n" + text
            finally:
                conn.close()
            if fail is None and ids:
                self._seen(t.sid, ids)                           # in a short write of its own, before the line is written
            if fail is None and fed and t.assist_ok:             # a session that can be in Assist mode only (the fix pass): a
                self._fed(t.sid, t.seq)                          # Review-only session's turn writes and risks nothing more
            if fail is None:
                speaker = threading.Thread(target=self._speak_loop, args=(t,), daemon=True, name="aloud-assistant-say")
                speaker.start()
                timer = None
                if first:
                    k.aloud_prompted = True                 # the prompt rides on this process's first turn only
                    timer = threading.Timer(self.start_timeout_s, lambda: (None if t.init_seen else (setattr(t, "killed", "no start"), k.kill())))
                    timer.daemon = True
                    timer.start()
                deadline = float(C.get(cfg, f"claude.timeouts_s.{KIND}", runner.TIMEOUTS_S[KIND]))
                t.t_send = time.monotonic()
                try:
                    with self._lock:
                        if not self._live(t):                    # the last moment before its line is written
                            raise _Gone()
                    t.run_mark = marks.opened(KIND, runner._flag(getattr(k, "cmd", []), "--max-budget-usd"), getattr(k, "model", None), session=str(t.sid))
                    res = k.turn(text, deadline_s=deadline, on_event=t.on_event)
                finally:
                    if timer is not None:
                        timer.cancel()
        except _Gone:
            fail = "passed"
            t.reply._set(passed=True)
            if first and k is not None and res is None:
                k.aloud_prompted = False                         # its line was never written: the next turn carries the prompt
        except BaseException as e:                               # noqa: BLE001: our own fault: said as failed, the turn closed
            print(f"factotum: Review aloud's turn {t.seq} failed: {type(e).__name__}: {e}", file=sys.stderr)
            fail = fail or "error"
        finally:
            if speaker is not None:
                t.q.put(_END)
                speaker.join(SPEAKER_JOIN_S)
            self._finish(t, cfg, k, res, fail)

    def _speak_loop(self, t: _Turn) -> None:
        """The model's events into sentences and clips, on a connection of its own; ends at _END."""
        conn = connect(self.db)
        try:
            while True:
                ev = t.q.get()
                if ev is _END:
                    for s in t.split.flush():
                        self._model_sentence(t, s, conn)
                    self._release(t, conn)                       # Assist mode: said now unless a view was made this turn
                    self._release_numbers(t, conn)               # task stats 1v: what the numbers hold kept, in order
                    return
                typ = ev.get("type") if isinstance(ev, dict) else None
                try:
                    if typ == "text":
                        if t.reply.status is not None:
                            t.reply._set(status=None)
                        for s in t.split.feed(str(ev.get("text") or "")):
                            self._model_sentence(t, s, conn)
                    elif typ == "tool":
                        for s in t.split.flush():
                            self._model_sentence(t, s, conn)
                        name = str(ev.get("name") or "")
                        inp = ev.get("input") if isinstance(ev.get("input"), dict) else {}
                        call = {"name": name, "keys": sorted(str(x) for x in inp), "status": None}
                        call["input"] = inp                      # a view's own words: its "Nothing …" is built from them
                        t.tools.append(call)
                        cid = ev.get("id")
                        if isinstance(cid, str) and cid and cid not in t.calls:
                            t.calls[cid] = call
                        if name == "assistant_stats" and t.assist_ok:
                            t.stats_called = True                # task stats 1v: ANY call (ruling 2), before its answer
                            if t.stats_mark is None:
                                t.stats_mark = len(t.spoken)
                        t.reply._set(status=chat.FRIENDLY.get(name, LOOKING))
                    elif typ == "tool_result":
                        self._tool_result(t, ev)
                        self._after_tool(t, ev, conn)
                    elif typ == "usage":
                        mid = ev.get("message")
                        if isinstance(mid, (str, int)) and len(t.usage) < 200:
                            t.usage[mid] = {k: int(ev.get(k) or 0) for k in ("input_tokens", "cache_read_tokens", "cache_write_tokens", "output_tokens")}
                except Exception as e:                           # noqa: BLE001: one bad event never ends the turn's speech
                    print(f"factotum: Review aloud's sentence: {type(e).__name__}: {e}", file=sys.stderr)
        finally:
            with contextlib.suppress(Exception):
                conn.close()

    def _tool_result(self, t: _Turn, ev: dict) -> None:
        """A tool's result, read only as the result of ITS call (A6: matched by the call's id; a result with no id or an id
        this turn never called is no tool's: it marks nothing and exempts nothing). What a result sets here: `asking`
        (focus_decide asked the owner: the model's words after it go to the card only, so only stricter), `changed`
        (focus_decide: the item is read again), `undone` (focus_undo's own sentence, said by the server), `status_says`
        (assistant_status's sentences: the model saying one of them is not corrected), `others` (the reply is marked as data).
        Nothing here decides whether something was staged: the tray does (A1)."""
        call = t.calls.get(ev.get("id")) if isinstance(ev.get("id"), str) else None
        if call is None:
            return
        try:
            d = json.loads(str(ev.get("text") or ""))
        except ValueError:
            d = None
        status = "error" if ev.get("is_error") else (d.get("status") if isinstance(d, dict) else None)
        if call["status"] is None:
            call["status"] = str(status) if status is not None else "ok"
        name = call["name"]
        if status == "asking" and name == "focus_decide":
            t.asking = True
        if name == "assistant_status" and not ev.get("is_error") and isinstance(d, dict) and isinstance(d.get("say"), str):
            for x in clipmod.sentences(d["say"]):                # the status's own sentences: the model saying one of them is no claim
                t.status_says.add(_same(x))
                c = _spoken_form(spoken._MD_LINE.sub("", x.strip()), t.today)
                if c:
                    t.status_says.add(_same(c))
        if status == "changed" and name == "focus_decide":
            t.changed = True                                     # the item changed since it was read: it is read again at the end
        if status == "undone" and name == "focus_undo" and isinstance(d, dict) and isinstance(d.get("say"), str):
            t.undone.append(d["say"])                            # said by the server; not a staged change for the claim tiers
            if d.get("whole") is True:
                t.undone_named = True                            # calendar edit and Talk: its sentence names the whole call
        if name == "assistant_edit" and status in ("refused", "same") and isinstance(d, dict) and isinstance(d.get("said"), str):
            t.edit_said = (d["said"], d.get("day"))              # said by the server only when it is one of its own (`_edit_refusal`)
        if others_tool(name) or _has_data(d):
            t.others = True
            t.reply._set(others=True)

    def _tray_now(self, t: _Turn, conn) -> tuple[bool, bool]:
        """(staged, held), from ONE read of the tray on the turn's own connection when a sentence is judged; no tool call or
        result can set either. `staged`: something was staged this turn, a row of origin `assistant` above the revision read
        when the turn began (A1, Ruling 23: the same source as the read-back). `held`: the tray holds a row, of any origin, on
        the item in front, a member of the group in front included (`turns.front_keys`, `turns.of_item`; F1, Ruling 30).
        Unreadable: (False, False) (the stricter reading)."""
        if t.rev0 is None:
            return False, False
        try:
            rows = tray.read(conn)["entries"]
            keys = turns.front_keys(conn, t.front)
        except Exception:                                        # noqa: BLE001
            return False, False
        staged = any(m.get("origin") == "assistant" and int(m.get("rev") or 0) > t.rev0 for _, _, m in rows)
        held = any(turns.of_item(k, e, m, key) for k, e, m in rows for key in keys)
        return staged, held

    def _sentence(self, t: _Turn, s: str, conn) -> None:
        staged, held = self._tray_now(t, conn)
        c = clean_sentence(s, t.today, staged=staged, exempt=t.status_says, held=held)
        if c is None:
            why = _dropped_why(s, staged, t.status_says, held)
            if why in ("claim", "undo_claim") and not self._would_say(t):
                why = None                                       # a tier-1 claim he would not have heard anyway: no correction for it
            if why:
                t.dropped.add(why)
            return
        claim = claim_tier(s, staged, t.status_says, held) == 2 and _same(c) not in t.status_says
        on_card = sum(len(x) + 1 for x in t.card) + len(c) <= SHOWN_CAP
        if on_card:
            t.card.append(c)
        if t.item_others and not t.others:                      # it may quote the item's words, tool call or not
            t.others = True
            t.reply._set(others=True)
        if t.asking:
            return                                               # the question Factotum puts to him comes next; nothing in front of it
        if t.full or t.n_spoken >= MAX_SPOKEN or t.chars + len(c) > SPOKEN_CHARS:
            t.full = t.more = True
            return
        if t.num_hold:                                           # task stats 1v: judged now, as today; said at the next server
            t.num_held.append((c, s, claim, on_card))            # sentence or the turn's end (`_release_numbers`), in this order
            t.n_spoken += 1
            t.chars += len(c)
            return
        if self._say(t, c, conn, "model"):
            t.n_spoken += 1
            t.chars += len(c)
            t.last_model = c
            if claim:                                            # said as it is; "Nothing new was staged." follows once at the end
                t.dropped.add("undo_claim" if UNDO_CLAIM_RE.search(str(s)) else "claim")

    # --- the assistant, stage 2: the model's sentences in Assist mode, the view said at once, the focus said at the end ---

    def _model_sentence(self, t: _Turn, s: str, conn) -> None:
        """One complete sentence of the model's. Assist mode: dropped when it names a task this turn handed the model
        (`names_task` over the turn's refs: the message's focus and list, a view's, a focus's: the server says names, the
        model does not). Once a view was made this turn (`_viewed`: the view's result, or the session row's
        `claude_viewed`, whatever id the stream carried) it is kept, cleaned, as not said (`_quiet`), in either mode.
        Review mode: `_sentence`, as ever. Assist mode: the first is said at once, the rest are HELD to the turn's end
        (`_release`), so in a turn that makes a view at most one model sentence is said, written before the view."""
        if t.mode == "assist" and names_task(s, self._refs(t), t.common):
            return
        if t.assist_ok and self._holds_number(t, s):
            if t.stats_called:
                return                                           # task stats 1v: a model's number in a statistics turn: never said,
            t.num_hold = True                                    # never on the card; else it and what follows wait (`_sentence`)
        if self._viewed(t, conn):
            self._quiet(t, s, conn)
            return
        if t.mode != "assist":
            self._sentence(t, s, conn)
            return
        if t.held or t.n_spoken >= 1:
            t.held.append(s)
            return
        self._sentence(t, s, conn)

    def _viewed(self, t: _Turn, conn) -> bool:
        """A view was made in this turn: its result was read (`after_view`), or the session row says so (`claude_viewed` is
        this seq: the tool sets it in the write that makes the list, whatever the stream's ids say, M2). Read only for a
        session that may leave Review (a session started for Review only never makes a view); an unreadable row is a view
        (the stricter reading: nothing more is said)."""
        if t.after_view:
            return True
        if not t.assist_ok:
            return False
        try:
            r = conn.execute("SELECT claude_viewed FROM aloud_sessions WHERE id = ?", (t.sid,)).fetchone()
        except Exception:                                        # noqa: BLE001
            r = (t.seq,)
        if r is not None and r[0] == t.seq:
            t.after_view = True
        return t.after_view

    def _release(self, t: _Turn, conn) -> None:
        """Assist mode, at the turn's end (or as its view's result comes): what was held is said now under `_sentence`'s
        checks, or, once a view was made this turn, kept as not said."""
        held, t.held = t.held, []
        viewed = self._viewed(t, conn) if held else t.after_view
        for s in held:
            if t.stats_called and self._holds_number(t, s):
                continue                                         # task stats 1v: never said, never on the card
            if viewed:
                self._quiet(t, s, conn)
            else:
                self._sentence(t, s, conn)

    def _holds_number(self, t: _Turn, s) -> bool:
        """`holds_number` with the configured projects' names and aliases (`views._projects`, the turn's config), read once
        per turn and kept on it; no SQL. An unreadable config takes nothing out (the stricter reading)."""
        if t.stat_names is None:
            try:
                cfg = t.cfg if t.cfg is not None else self.cfg_fn()
                t.stat_names = tuple({n for _, ns in views._projects(cfg) for n in ns if isinstance(n, str) and n.strip()})
            except Exception:                                    # noqa: BLE001
                t.stat_names = ()
        return holds_number(s, t.stat_names)

    def _release_numbers(self, t: _Turn, conn) -> None:
        """Task stats 1v (§9.1.4, the lead's ruling 1): what the numbers hold kept, said now in the order `_sentence` judged
        it, at the next server sentence (`_say`), a statistics answer (`_after_stats`) or the turn's end (`_speak_loop`'s end,
        `_record`). In a turn that called `assistant_stats` a kept sentence that holds a number is dropped: never said, taken
        off the card, and it costs nothing of the turn's limit. A turn that never called the tool says the same words in the
        same order as without the hold, only later."""
        held, t.num_held = t.num_held, []
        for c, s, claim, on_card in held:
            if t.stats_called and (self._holds_number(t, s) or self._holds_number(t, c)):
                if on_card:
                    for i in range(len(t.card) - 1, -1, -1):
                        if t.card[i] == c:
                            del t.card[i]
                            break
                t.n_spoken -= 1
                t.chars -= len(c)
                continue
            if self._say(t, c, conn, "model"):
                t.last_model = c
                if claim:
                    t.dropped.add("undo_claim" if UNDO_CLAIM_RE.search(str(s)) else "claim")
        if t.stats_called:
            t.num_hold = False                                   # from here a number is dropped as it comes (`_model_sentence`)

    def _after_stats(self, t: _Turn, ev: dict, conn) -> None:
        """Task stats 1v: `assistant_stats`'s answer, read as the result of ITS call only. Any answer (said, refused, an error)
        marks the turn a statistics turn (`stats_called`: a model's number in it is never said, and in Review mode it is
        recorded in the session's thread only). said: as after a view, nothing the model writes after it is said; what the
        numbers hold kept is released (its numbers dropped), then the SERVER says the answer (`_say_stats`). Anything else:
        what was kept is released, its numbers dropped, and the model may say in one sentence what could not be told."""
        if not t.assist_ok:
            return                                               # a session for Review only has no such tool: not its answer
        t.stats_called = True
        if t.stats_mark is None:
            t.stats_mark = len(t.spoken)
        try:
            d = json.loads(str(ev.get("text") or ""))
        except ValueError:
            d = None
        if isinstance(d, dict) and not ev.get("is_error") and d.get("status") == "said":
            t.stats_ok = True
            t.after_view = True
            self._release(t, conn)
            self._release_numbers(t, conn)
            self._say_stats(t, conn)
            return
        self._release_numbers(t, conn)

    def _say_stats(self, t: _Turn, conn) -> None:
        """The statistics answer in Factotum's own sentences: the ask the tool stored for THIS turn (`assistant_stats`, by
        `model`, this seq), believed only while the session row's `claude_seq` and `claude_viewed` are this turn's, computed
        by `stats_voice.answer` (a `query_only` connection of its own) and each sentence said by the server and put on the
        card; a person's name in it marks the reply as others' words. Said once, never on a turn dropped, passed or let go.
        Nothing the model wrote is in it: its result is never read for the figures (ids and names only)."""
        if t.stats_said:
            return
        t.stats_said = True
        with self._lock:
            if not self._live(t):
                return
        cfg = t.cfg if t.cfg is not None else self.cfg_fn()
        try:
            r = conn.execute("SELECT claude_seq, claude_viewed FROM aloud_sessions WHERE id = ?", (t.sid,)).fetchone()
            if r is None or r[0] != t.seq or r[1] != t.seq:
                return
            row = conn.execute("SELECT ask_json FROM assistant_stats WHERE session_id = ? AND seq = ? AND by = 'model' ORDER BY id DESC "
                               "LIMIT 1", (t.sid, t.seq)).fetchone()
            ask = stats_voice.from_json(row[0]) if row is not None else None
            if ask is None:
                return
            ans = stats_voice.answer(cfg, t.today, ask, self.db)
            if ans.get("others"):
                t.others = True
                t.reply._set(others=True)
            for x in ans.get("say") or []:
                if isinstance(x, str) and x and self._say(t, x, conn, "server") and sum(len(y) + 1 for y in t.card) + len(x) <= SHOWN_CAP:
                    t.card.append(x)
        except Exception as e:                                   # noqa: BLE001: the turn goes on; the Stats tab has the numbers
            print(f"factotum: the assistant's statistics: {type(e).__name__}", file=sys.stderr)

    def _quiet(self, t: _Turn, s: str, conn) -> None:
        """A model sentence kept as NOT said (the card, and the session thread's `not_said`), never said and never read
        back: through `clean_sentence` as a said one is (a tier-1 claim, a forbidden word, "applied": not kept), and a
        tier-2 claim with nothing staged this turn is not kept either (no correction would follow it, M7)."""
        staged, held = self._tray_now(t, conn)
        c = clean_sentence(s, t.today, staged=staged, exempt=t.status_says, held=held)
        if c is None:
            return
        if claim_tier(s, staged, t.status_says, held) == 2 and _same(c) not in t.status_says and not staged:
            return
        if sum(len(x) + 1 for x in t.card) + len(c) <= SHOWN_CAP:
            t.card.append(c)
        if t.item_others and not t.others:
            t.others = True
            t.reply._set(others=True)

    def _refs(self, t: _Turn) -> list[dict]:
        return [{"ref": f"t:{i}", "name": n} for i, n in t.ref_names.items()]

    def _seen(self, session_id: int, ids: list[int]) -> None:
        """The ids the message hands the model, recorded as seen (`focus.seen`, how `message`) in a short write of the turn's
        own, before the line is written, so `assistant_focus` takes a ref the server itself showed (W4). A failure fails the
        turn before the model is asked: it never holds an id the record does not."""
        w = connect(self.db)
        try:
            begin_write(w)
            focusmod.seen(w, int(session_id), ids, how="message")
            w.commit()
        except BaseException:
            with contextlib.suppress(Exception):
                w.rollback()
            raise
        finally:
            with contextlib.suppress(Exception):
                w.close()

    def _fed(self, session_id: int, seq: int) -> None:
        """The turn's message carried a stranger's verbatim text (`_fed_strangers`): its row's `fed_strangers` set, in a short
        write of its own before the line is written. A failure fails the turn before the model is asked (as `_seen`)."""
        w = connect(self.db)
        try:
            begin_write(w)
            w.execute("UPDATE aloud_turns SET fed_strangers = 1 WHERE session_id = ? AND seq = ?", (int(session_id), int(seq)))
            w.commit()
        except BaseException:
            with contextlib.suppress(Exception):
                w.rollback()
            raise
        finally:
            with contextlib.suppress(Exception):
                w.close()

    def _after_tool(self, t: _Turn, ev: dict, conn) -> None:
        """After `_tool_result`, for the two tools of stage 2, read as the result of ITS call only (matched by id, A6):
        `assistant_view` answering listed or none: the server says its page (or its "Nothing …") NOW and nothing the model
        writes after it is said; refused or an error: what was held waits for the turn's end as before; asking: the
        model's words after it go to the card only. `assistant_focus`
        answering focused: its line is said at the turn's end; asking: the choice the tool stored is said at the end, and the
        model's words after it go to the card only. The ids either handed the model join the turn's refs (`names_task`)."""
        call = t.calls.get(ev.get("id")) if isinstance(ev.get("id"), str) else None
        if call is not None and call["name"] in ("walk_move", "focus_decide") and t.mode == "assist":
            self._after_step(t, ev, conn, call["name"])
            return
        if call is not None and call["name"] == "add_task":
            self._after_add(t, ev, conn)
            return
        if call is not None and call["name"] == "lookup_request":
            self._after_lookup(t, ev, conn)
            return
        if call is not None and call["name"] == "finding_note":
            self._after_note(t, ev, conn)
            return
        if call is not None and call["name"] in mcp_server.HANDOFF_TOOLS:
            self._after_handoff(t, ev, conn, call["name"])
            return
        if call is not None and call["name"] == "assistant_stats":
            self._after_stats(t, ev, conn)
            return
        if call is None or call["name"] not in ("assistant_view", "assistant_focus"):
            return
        try:
            d = json.loads(str(ev.get("text") or ""))
        except ValueError:
            d = None
        d = d if isinstance(d, dict) and not ev.get("is_error") else {}
        status = d.get("status")
        if call["name"] == "assistant_view":
            if status in ("listed", "none"):
                ids = [int(r["ref"][2:]) for r in d.get("refs") or [] if isinstance(r, dict) and isinstance(r.get("ref"), str)
                       and REF_RE.fullmatch(r["ref"])]
                t.ref_names.update(_names_of(conn, ids))
                t.after_view = True
                self._release(t, conn)
                self._say_view(t, conn, call, status)
            elif status == "asking":
                t.asking = True                                  # the owner is asked: the model's words after it, card only
            return
        if status == "focused" and isinstance(d.get("ref"), str) and REF_RE.fullmatch(d["ref"]):
            t.focused = d["ref"]
            t.ref_names.update(_names_of(conn, [int(d["ref"][2:])]))
        elif status == "asking":
            t.asking = True

    def _after_add(self, t: _Turn, ev: dict, conn) -> None:
        """Stage 3: `add_task` answering made or card, read as the result of ITS call only. As after a view, nothing of the
        model's after it is said (what it holds back is kept as not said), and the server says at once "Added. {name}{fact}."
        (the task read from the database: his own words, its day and its reminder; tagged {focus: token} when the new task is
        the focus) or "I've put that on a card. “{name}”." (the card read from the database: the model's words, quoted and
        marked as others'), then why there is no reminder when a time was said that could not be kept. The ref and the card
        are believed only when they are this turn's (the task's key `add:voice-<session>-<seq>`, the card's session and seq)."""
        from . import assist
        try:
            d = json.loads(str(ev.get("text") or ""))
        except ValueError:
            return
        if not isinstance(d, dict) or ev.get("is_error") or d.get("status") not in ("made", "card"):
            return
        t.after_view = True
        self._release(t, conn)
        with self._lock:
            if not self._live(t):
                return
        cfg = t.cfg if t.cfg is not None else self.cfg_fn()
        try:
            text, tag, others = None, None, False
            if d["status"] == "made" and isinstance(d.get("ref"), str) and REF_RE.fullmatch(d["ref"]):
                tid = int(d["ref"][2:])
                r = conn.execute("SELECT source_key FROM tasks WHERE id = ?", (tid,)).fetchone()
                if r is None or r[0] != f"add:{assist._key(t.sid, t.seq)}":
                    return
                text = assist.added_words(conn, cfg, t.today, tid)
                cur = focusmod.current(conn, cfg, t.today, t.sid)
                if cur is not None and cur["task_id"] == tid:
                    tag = {"focus": cur["token"]}
            elif d["status"] == "card" and isinstance(d.get("card"), str) and re.fullmatch(r"c:[1-9][0-9]{0,17}", d["card"]):
                c = cardsmod.get(conn, int(d["card"][2:]))
                if c is None or c.get("session_id") != t.sid or c.get("turn_seq") != t.seq:
                    return
                text, others, tag = assist.card_words(c, "carded"), True, {"card": c["id"]}    # the page reports it heard
            if not text:
                return
            if others:
                t.others = True
                t.reply._set(others=True)
            more = {"passed": "time_passed", "unread": "time_unread"}.get(d.get("reminder"))
            for x, tg in ((text, tag), *(((assist.SAID[more], None),) if more else ())):
                if self._say(t, x, conn, "server", tag=tg) and sum(len(y) + 1 for y in t.card) + len(x) <= SHOWN_CAP:
                    t.card.append(x)
        except Exception as e:                                   # noqa: BLE001: the turn goes on; the task or card is on the screen
            print(f"factotum: the assistant's add: {type(e).__name__}: {e}", file=sys.stderr)

    def _after_lookup(self, t: _Turn, ev: dict, conn) -> None:
        """Stage 4: `lookup_request` answering sent, again, asking, or refused because lookups are off, read as the result of
        ITS call only. As after an add, nothing of the model's after it is said (what it holds back is kept as not said). The
        server says at once, from the DATABASE (never the result's text), "Looking up “…”." (the lookup this very turn made),
        "You looked that up at …." (the lookup it reused) or the sentence that lookups are off; a question asked of him is
        said by the server at the turn's end, from the session row (`_assist_end`), and the model's words after it go to the
        card only. A question not wholly his is marked as others' words. A lookup queued wakes the worker (`on_lookup`)."""
        try:
            d = json.loads(str(ev.get("text") or ""))
        except ValueError:
            return
        if not isinstance(d, dict) or ev.get("is_error") or d.get("status") not in ("sent", "again", "asking", "refused"):
            return
        if d["status"] == "refused" and d.get("reason") != "off":
            return                                               # the model was told why; it may ask again in his words
        t.after_view = True
        self._release(t, conn)
        if d["status"] == "asking":
            t.asking = True
            t.others = True
            t.reply._set(others=True)
            return
        with self._lock:
            if not self._live(t):
                return
        cfg = t.cfg if t.cfg is not None else self.cfg_fn()
        text, others = None, False
        try:
            if d["status"] == "refused":
                text = outside._said("off")
            elif isinstance(d.get("lookup"), str) and re.fullmatch(r"l:[1-9][0-9]{0,17}", d["lookup"]):
                r = conn.execute("SELECT session_id, turn_seq, question, own_words, asked_at, state FROM lookups WHERE id = ?",
                                 (int(d["lookup"][2:]),)).fetchone()
                if r is None:
                    return
                if d["status"] == "sent":
                    if r[0] != t.sid or r[1] != t.seq or r[5] not in ("queued", "running", "done", "failed"):
                        return                                   # believed only when it is this very turn's lookup
                    text, others = outside._said("looking", q=outside._q(r[2])), not r[3]
                    if callable(self.on_lookup):
                        try:
                            self.on_lookup()
                        except Exception as e:                   # noqa: BLE001: the worker's own poll takes it
                            print(f"factotum: the lookup worker was not woken: {type(e).__name__}", file=sys.stderr)
                else:
                    text = outside._said("reused", time=outside._say_time(cfg, r[4]))
            if not text:
                return
            if others:
                t.others = True
                t.reply._set(others=True)
            if self._say(t, text, conn, "server") and sum(len(y) + 1 for y in t.card) + len(text) <= SHOWN_CAP:
                t.card.append(text)
        except Exception as e:                                   # noqa: BLE001: the turn goes on; the lookup is on the screen
            print(f"factotum: the assistant's lookup: {type(e).__name__}: {e}", file=sys.stderr)

    def _after_note(self, t: _Turn, ev: dict, conn) -> None:
        """Stage 4: `finding_note` answering staged, asking or refused, read as the result of ITS call only. As after an add,
        nothing of the model's after it is said. The server says at once, from the DATABASE (never the result's text):
        "Note staged on {name}. Looked up today, from {host}." when the tray holds the note under `<task>:note-f<card>` staged
        by the assistant (the card the session's, the task read from the row); the task's line when it asks (the question
        itself is said at the turn's end from the session row, `_assist_end`); the refusal's own sentence (no task, nothing
        in focus, a closed task). Marked as others' words: a finding is a web page's."""
        try:
            d = json.loads(str(ev.get("text") or ""))
        except ValueError:
            return
        if not isinstance(d, dict) or ev.get("is_error") or d.get("status") not in ("staged", "asking", "refused"):
            return
        t.after_view = True
        self._release(t, conn)
        t.others = True
        t.reply._set(others=True)
        with self._lock:
            if not self._live(t):
                return
        cfg = t.cfg if t.cfg is not None else self.cfg_fn()
        try:
            texts = []
            card = outside.finding(conn, int(d["card"][2:])) if isinstance(d.get("card"), str) and re.fullmatch(r"c:[1-9][0-9]{0,17}", d["card"]) else None
            tid = int(d["task"][2:]) if isinstance(d.get("task"), str) and REF_RE.fullmatch(d["task"]) else None
            if d["status"] == "staged" and card is not None and tid is not None:
                key = outside.note_key(tid, card["id"])
                row = next((m for k, _, m in tray.read(conn)["entries"] if k == key), None)
                if row is None or row.get("origin") != "assistant":
                    return                                       # believed only when the tray holds this very note
                texts = [outside.note_words(conn, card, tid)]
            elif d["status"] == "asking":
                t.asking = True
                q = session.question(conn, t.sid)
                if q and q.get("kind") == "note" and q.get("seq") == t.seq and type(q.get("task")) is int:
                    line = views.say_task(conn, cfg, q["task"], today=t.today)["say"]
                    texts = [line] if line else []
            elif d["status"] == "refused" and d.get("reason") in ("note_no_task", "note_no_focus", "not_open", "gone"):
                texts = [outside._said({"not_open": "note_closed", "gone": "note_gone"}.get(d["reason"], d["reason"]))]
            for x in texts:
                if self._say(t, x, conn, "server") and sum(len(y) + 1 for y in t.card) + len(x) <= SHOWN_CAP:
                    t.card.append(x)
        except Exception as e:                                   # noqa: BLE001: the turn goes on; the note is on the screen
            print(f"factotum: the assistant's note: {type(e).__name__}: {e}", file=sys.stderr)

    def _after_handoff(self, t: _Turn, ev: dict, conn, name: str) -> None:
        """Stage 5: a hand-off tool's answer, read as the result of ITS call only. `handoff_draft` answering drafted: as after
        an add, nothing of the model's after it is said, and the server says at once, from the DATABASE, what it drafted (the
        card believed only when it is this very turn's prompt card): the machine or the picker or Copy, the goal only when it
        is the owner's own run of words (`handoff.goal_span` over the turn's stored heard text), the mark. which_folder: the
        folder keys the config holds, asked by the server. `handoff_revise` answering revised (a prompt card of this
        session): "I changed the prompt on the screen." A refusal because hand-offs are off: its sentence. `handoff_status`:
        the hand-off's state in Factotum's words, read again from its row (never its report, which reaches the model as
        data); the model's words after it are judged as ever."""
        from .. import handoff, handoff_machines as HM
        try:
            d = json.loads(str(ev.get("text") or ""))
        except ValueError:
            return
        if not isinstance(d, dict) or ev.get("is_error"):
            return
        status = d.get("status")
        quiet = name in ("handoff_draft", "handoff_revise") and status in ("drafted", "revised", "which_folder") \
            or (status == "refused" and d.get("reason") == "off")
        if quiet:
            t.after_view = True
            self._release(t, conn)
        with self._lock:
            if not self._live(t):
                return
        cfg = t.cfg if t.cfg is not None else self.cfg_fn()
        try:
            texts: list = []
            c = cardsmod.get(conn, int(d["card"][2:])) if isinstance(d.get("card"), str) and re.fullmatch(r"c:[1-9][0-9]{0,17}", d["card"]) else None
            mine = c is not None and c["kind"] == "prompt" and c.get("session_id") == t.sid
            if name == "handoff_draft" and status == "drafted" and mine and c.get("turn_seq") == t.seq:
                row = handoff.of_card(conn, c["id"])
                h = conn.execute("SELECT heard FROM aloud_turns WHERE session_id = ? AND seq = ?", (t.sid, t.seq)).fetchone()
                texts = handoff.drafted_words(conn, cfg, row, h[0] if h is not None else None) if row is not None else []
            elif name == "handoff_draft" and status == "which_folder":
                keys = {f["key"] for f in HM.folders(cfg)}
                got = [k for k in d.get("folders") or [] if isinstance(k, str) and k in keys]
                texts = [handoff._which_folder(got)] if got else []
            elif name == "handoff_revise" and status == "revised" and mine:
                texts = [handoff.SAID["revised"]]
            elif status == "refused" and d.get("reason") == "off":
                texts = [handoff.SAID["off"]]
            elif name == "handoff_status" and isinstance(d.get("handoff"), str) and re.fullmatch(r"h:[1-9][0-9]{0,17}", d["handoff"]):
                row = handoff.get(conn, int(d["handoff"][2:]))
                texts = handoff.state_words(conn, cfg, row) if row is not None else []
            elif name == "handoff_status" and status == "none":
                texts = [handoff.SAID["st_none"]]
            for x in texts:
                x = review_mcp.speakable(x, today=t.today)
                if self._say(t, x, conn, "server") and sum(len(y) + 1 for y in t.card) + len(x) <= SHOWN_CAP:
                    t.card.append(x)
        except Exception as e:                                   # noqa: BLE001: the turn goes on; the card is on the screen
            print(f"factotum: the assistant's hand-off: {type(e).__name__}", file=sys.stderr)

    def _after_step(self, t: _Turn, ev: dict, conn, name: str) -> None:
        """Stage 3, Assist mode: a `walk_move` answering ok, or a `focus_decide` answering `advanced` (a stepped list moved
        on), sets the turn's focus to the ref it answers (its line is said by the server at the turn's end, `_focus_line`);
        one reaching the list's pause or its end has the server say that at the end (`step_said`). Read as the result of
        ITS call only; anything else changes nothing."""
        try:
            d = json.loads(str(ev.get("text") or ""))
        except ValueError:
            return
        if not isinstance(d, dict) or ev.get("is_error"):
            return
        where = d.get("status") if name == "walk_move" else (d.get("next") if d.get("advanced") is True else None)
        if where == "ok" and isinstance(d.get("ref"), str) and REF_RE.fullmatch(d["ref"]):
            t.focused, t.focus_said, t.step_said = d["ref"], False, None
            t.ref_names.update(_names_of(conn, [int(d["ref"][2:])]))
        elif where in ("checkpoint", "end"):
            t.focused, t.step_said = None, where

    def _step_words(self, t: _Turn, cfg, conn) -> list[str]:
        """A stepped list's pause or end, said by the server at the turn's end (the fast path's words, `assist.SAID`), only
        while the session's working list still stands there."""
        from . import assist
        where, t.step_said = t.step_said, None
        lst = focusmod.stepping_list(conn, t.sid)
        if where is None or lst is None or focusmod.current(conn, cfg, t.today, t.sid) is not None:
            return []
        at = focusmod._where(conn, cfg, t.today, lst["id"])
        if at["state"] != where:
            return []
        if where == "checkpoint":
            return [assist.SAID["checkpoint"].format(N=spoken.view_count(at["looked"]))]
        if not tray.read(conn)["entries"]:
            return [assist.SAID["step_end"]]
        return [assist.SAID["step_end"], assist._staged_words(conn), assist.SAID["apply_hint"]]

    def _say_view(self, t: _Turn, conn, call: dict, status: str) -> None:
        """The view's first page (`views.say_page` over the list walk the tool just made, read on the turn's own connection:
        the session's pending list, only when this turn made the turn's one view), tagged {list: {walk_id, keys_said,
        next_start, token}} with that walk's token as it is now; or, for `none`, the view's "Nothing …" sentence built from
        the call's own arguments as recorded (`views.resolve`, `views.run`, `spoken.view_words`, as `assist._view` builds
        it). Said once, never on a turn that was dropped, passed or let go (`_live`, then `_say`'s own check)."""
        if t.view_said:
            return
        t.view_said = True
        with self._lock:
            if not self._live(t):
                return
        cfg = t.cfg if t.cfg is not None else self.cfg_fn()
        try:
            text, tag, others = None, None, False
            if status == "listed":
                r = conn.execute("SELECT walk_id, pending_walk_id, claude_seq, claude_viewed FROM aloud_sessions WHERE id = ?", (t.sid,)).fetchone()
                if r is None or r[2] != t.seq or r[3] != t.seq:
                    return
                wid = r[1] if r[1] is not None else r[0]
                row = conn.execute("SELECT * FROM walks WHERE id = ?", (wid,)).fetchone() if wid is not None else None
                if row is None or row["kind"] != "list" or row["ended_at"]:
                    return
                snap = walk.snapshot(conn, cfg, t.today, wid)
                if snap.get("stepping"):                         # stage 3, step true: the count, then the first task's line
                    text, tag, others = self._step_start(t, cfg, conn, row, snap)
                    if text is None:
                        return
                else:
                    # I1: the tool stores the owner's own span or no q at all (R1, mcp_server.assistant_view); this is the
                    # second line of defence, should a stored view ever hold another string
                    if isinstance(snap.get("view"), dict) and _q_of(snap["view"]) is not None:
                        snap = dict(snap, view=_with_q(snap["view"], owners_span(_q_of(snap["view"]), t.words)))
                    page = views.say_page(conn, cfg, snap, start=0, today=t.today)
                    text, others = page["say"], bool(page["from_others"])
                    tag = {"list": {"walk_id": wid, "keys_said": page["keys_said"], "next_start": page["next_start"], "token": focusmod.token(row)}}
            else:
                inp = call.get("input") if isinstance(call.get("input"), dict) else {}
                name = inp.get("view")
                words = inp.get("words") if isinstance(inp.get("words"), dict) else {}
                words = {k: (v.strip() if isinstance(v, str) else v) for k, v in words.items()}
                if name not in views.VIEWS:
                    return
                from . import assist
                rv = views.resolve(conn, cfg, name, words, today=t.today, screen=assist.screen_of(conn, t.sid, t.seq))
                if rv.problem:
                    return
                res = views.run(conn, cfg, name, rv.params, today=t.today, keep_rows=True)
                if "loose" in rv.said:
                    res["said"]["loose"] = rv.said["loose"]
                if res["keys"]:
                    return                                       # something came since the tool found nothing: no list was made
                if _q_of(res) is not None:                       # I1: never the model's q, only his own words
                    res = _with_q(res, owners_span(_q_of(res), t.words))
                vw = spoken.view_words(res, res["rows"], t.today, res["names"], shape=views.VIEWS[name]["shape"],
                                       tz=definitions.owner_zone(cfg))
                text, others = vw["say"], bool(vw["from_others"])
            if not text:
                return
            if others:
                t.others = True
                t.reply._set(others=True)
            if self._say(t, text, conn, "server", tag=tag):
                if sum(len(x) + 1 for x in t.card) + len(text) <= SHOWN_CAP:
                    t.card.append(text)                          # the thread keeps it where it was said
        except Exception as e:                                   # noqa: BLE001: the turn goes on; the list is on the screen
            print(f"factotum: the assistant's view page: {type(e).__name__}: {e}", file=sys.stderr)

    def _step_start(self, t: _Turn, cfg, conn, row, snap) -> tuple[str | None, dict | None, bool]:
        """(text, tag, others) of a stepped list just made: "{n} to go through." and the first task's line, as one server
        sentence tagged {list: {walk_id, keys_said: [the first key], next_start: None, token}} with the walk's token, which
        is the focus token (the page's heard report makes the list the working one and the line heard); or the end's words
        when nothing is undecided. (None, None, False) when the list has nothing in front any more."""
        from . import assist
        cur = snap.get("cursor_key")
        left = sum(1 for it in snap["items"] if it["state"] in ("waiting", "passed"))
        if snap.get("state") != "item" or cur is None:
            return None, None, False
        line = views.say_task(conn, cfg, walk._task_id(cur), today=t.today)
        if not line["say"]:
            return None, None, False
        head = assist.SAID["step_start_1"] if left == 1 else assist.SAID["step_start"].format(N=spoken._ncap(left))
        tag = {"list": {"walk_id": row["id"], "keys_said": [cur], "next_start": None, "token": focusmod.token(row)}}
        return f"{head} {line['say']}", tag, bool(line["from_others"])

    def _focus_line(self, t: _Turn, cfg, conn) -> str | None:
        """The line of the task `assistant_focus` brought into focus, said once at the turn's end, tagged {focus: token} with
        the focus token as it is then (read on the turn's own connection); None when the focus is not that task any more."""
        if not t.focused or t.focus_said:
            return None
        t.focus_said = True
        cur = focusmod.current(conn, cfg, t.today, t.sid)
        if cur is None or cur["key"] != t.focused:
            return None
        line = views.say_task(conn, cfg, cur["task_id"], today=t.today)
        if not line["say"]:
            return None
        if line["from_others"]:
            t.others = True
            t.reply._set(others=True)
        t.tags[line["say"]] = {"focus": cur["token"]}
        return line["say"]

    def _assist_end(self, t: _Turn, cfg, conn, out: list, outcome: str) -> tuple[list[str], dict | None, bool]:
        """`_server_sentences`' Assist-mode part, after the read-back and the corrections: the focus line (`_focus_line`),
        the why of a turn that could not run in its twin's words, else a question a tool stored this turn (a choice, a
        decision asked) while the focus is still what it was about; never an item's question (there is none)."""
        line = self._focus_line(t, cfg, conn) if not t.reply.passed else None
        if line:
            out.append(line)
        if t.step_said and not t.reply.passed:
            out += self._step_words(t, cfg, conn)
        if outcome != "ok":
            out.append(SAID[outcome + "_assist"] if outcome + "_assist" in SAID else SAID[outcome])
            return out, None, False
        q = session.question(conn, t.sid)
        if q and q.get("seq") == t.seq and q.get("front"):
            cur = focusmod.current(conn, cfg, t.today, t.sid)
            if (cur["key"] if cur else "none") != q["front"]:
                t.stale_q = q                                    # its focus moved: never said, cleared
                return out, None, False
        if q and q.get("seq") == t.seq and q.get("ask"):
            ask = review_mcp.speakable(q["ask"], clipmod.MAX_CHARS, t.today)
            out.append(ask)
            shown = {"seq": t.seq, "ask": ask, "kind": q.get("kind")}
            if q.get("from_others"):
                shown["from_others"] = q["from_others"]          # a choice names tasks: as the say route shows it
            return out, shown, False
        if t.last_model and t.last_model.rstrip("”\"").endswith("?") and not t.more:
            return out, None, True
        return out, None, False

    def _convo(self, w, t: _Turn, said: str, not_said: list[str]) -> None:
        """The exchange in the session's own thread (`convo.record`, via `aloud`, `about` the focus key in Assist mode or
        Review's item key): what was SAID (and "Let go …" for a turn let go), and the model's sentences kept but not said
        (`not_said`, marked so on the message: I2), inside the record's write under a savepoint: a failure here loses only
        this record."""
        about = _focus_key(t.front) if t.mode == "assist" else turns._item_key(t.front)
        try:
            w.execute("SAVEPOINT assistant_convo")
            try:
                convo.record(w, t.sid, t.seq, heard=t.words, said=said, by=t.by, about=about, via="aloud", not_said=not_said)
                w.execute("RELEASE assistant_convo")
            except Exception:
                w.execute("ROLLBACK TO assistant_convo")
                w.execute("RELEASE assistant_convo")
                raise
        except Exception as e:                                   # noqa: BLE001: the card, the run and the turn stand
            print(f"factotum: the session's thread was not written for turn {t.seq}: {type(e).__name__}: {e}", file=sys.stderr)

    @staticmethod
    def _would_say(t: _Turn) -> bool:
        """A model sentence at this point would be said: not after `asking`, within the limit, the turn not passed."""
        return not t.asking and not t.full and t.n_spoken < MAX_SPOKEN and not t.reply.passed

    def _still_on(self, t: _Turn, conn) -> bool:
        """The turn may still speak: the session not ended, this Claude turn still the open one, no press since it opened."""
        r = conn.execute("SELECT presses, claude_seq, ended_at FROM aloud_sessions WHERE id = ?", (t.sid,)).fetchone()
        return r is not None and r[2] is None and r[1] == t.seq and r[0] == t.presses

    def _say(self, t: _Turn, text: str, conn, part: str, tag: dict | None = None) -> bool:
        """One clip asked for and handed to the Reply, unless the owner went past the turn (then it is passed: nothing more).
        `tag` (Assist mode, a server sentence that says a list's page or a focus line): its {list} or {focus} for the page's
        heard report, added to the sentence's entry."""
        if part != "model" and t.num_held:
            self._release_numbers(t, conn)                       # task stats 1v: the model's words held before keep their place
        if t.reply.passed:
            return False
        try:
            on = self._still_on(t, conn)
        except Exception:                                        # noqa: BLE001: unreadable: say nothing rather than speak past a tap
            on = False
        if not on:
            t.reply._set(passed=True)
            return False
        cid = None
        try:
            store = self.clips_fn()
            if store is not None:
                cid = store.request([text], self.voice_fn(), front=True)[0]      # B6: ahead of an item's clips made ahead
        except Exception as e:                                   # noqa: BLE001: the sentence is still shown
            print(f"factotum: Review aloud's clip: {type(e).__name__}: {e}", file=sys.stderr)
        t.spoken.append(text)
        if t.first_ms is None and t.t_send is not None:
            t.first_ms = int((time.monotonic() - t.t_send) * 1000)
        t.reply.add(dict({"text": text, "id": cid, "part": part}, **(tag or {})))
        return True

    # --- the end of a turn ------------------------------------------------------------------------------------------

    def _staged_rows(self, t: _Turn, conn) -> list:
        rev0 = t.rev0
        if rev0 is None:
            return []
        return [(k, e, m) for k, e, m in tray.read(conn)["entries"] if m.get("origin") == "assistant" and int(m.get("rev") or 0) > rev0]

    def _tray_diff(self, t: _Turn, conn) -> tuple[list[str], list[str]]:
        """(what this turn took back, what of the owner's it replaced), in the server's words (A2, Ruling 25): the item in
        front's rows in the tray when the turn began (`t.snap`) that are gone now ("its date left as it was", "a note added"),
        and those a row of origin `assistant` written this turn replaced when the owner had staged them (origin page, carry
        or said: "its name"). A deciding row focus_undo took back, and the rows staged beside it, are its own sentence's
        (`t.undone`), not said twice. Reads only."""
        if t.rev0 is None or not t.snap:
            return [], []
        now = {k: (e, m) for k, e, m in tray.read(conn)["entries"]}
        mine = [(k, e, m) for k, (e, m) in t.snap.items() if turns.of_item(k, e, m, t.front)]
        gone = [(k, e, m) for k, e, m in mine if k not in now]
        named = self._named_act(t, conn)                         # calendar edit and Talk: what a call of assistant_edit took out
        if named is not None:                                    # is said in its own read-back, never again here
            gone = [(k, e, m) for k, e, m in gone if k not in set(named["keys"]) | set(named.get("dels") or [])]
        if t.undone_named:                                       # focus_undo's sentence names the call it took back whole
            gone = [(k, e, m) for k, e, m in gone if not (m.get("origin") == "assistant" and not m.get("decides"))]
        if t.undone:                                             # focus_undo's sentence names the decision and what went with it
            revs = {int(m.get("rev") or 0) for _, _, m in gone if m.get("decides")}
            gone = [(k, e, m) for k, e, m in gone if not m.get("decides") and int(m.get("rev") or 0) not in revs]
        took = [w for k, e, m in gone for w in _back_words(k, e, m, t.today)]
        calls = set(named["keys"]) if named is not None else set()  # its replacing a row of his is said in its own read-back
        yours = [w for k, e, m in mine if k in now and k not in calls and m.get("origin") in ("page", "carry", "said")
                 and now[k][1].get("origin") == "assistant" and int(now[k][1].get("rev") or 0) > t.rev0 for w in _yours_words(k, e, m, t.today)]
        clean = lambda ws: [x for x in (review_mcp.speakable(w, 120, t.today) for w in ws) if x]       # noqa: E731
        return clean(took), clean(yours)

    def _item_question(self, t: _Turn, cfg, conn) -> tuple[str | None, dict | None]:
        """(the item's own question, its entry) while the turn's item is still the one in front and undecided, else (None, None)."""
        key = turns._item_key(t.front)
        e = review_pass.entry(conn, cfg, t.today, key) if key and turns.front_seen(conn, cfg, t.today) == t.front else None
        if e is None or e.get("state") not in review_pass.UNDECIDED:
            return None, None
        ask = review_mcp.speakable(((e.get("spoken") or {}).get("question")) or "", clipmod.MAX_CHARS, t.today)
        return ask or None, e

    def _named_act(self, t: _Turn, conn) -> dict | None:
        """Calendar edit and Talk: the record of THIS turn's one call of assistant_edit, on the turn's own row
        (`aloud_turns.named_json`, written in the call's write; V3's fix round: never the session's newest act, which an add
        could replace), read from the database, never from a tool's result; None with none (always so for a turn that opened
        in Review mode: the tool refuses it)."""
        try:
            r = conn.execute("SELECT named_json FROM aloud_turns WHERE session_id = ? AND seq = ?", (t.sid, t.seq)).fetchone()
            la = json.loads(r[0]) if r is not None and r[0] else None
        except Exception:                                        # noqa: BLE001: unreadable: no read-back of its own (the rows
            return None                                          # are then said by the generic read-back)
        if not isinstance(la, dict) or not isinstance(la.get("keys"), list):
            return None
        return la

    @staticmethod
    def _edit_refusal(t: _Turn, cfg) -> str:
        """The sentence a call of assistant_edit that staged nothing answered, said by the server only when it is one of
        `review_mcp.edit_many`'s own (`many_refusals`, or `many_none` said again from its day), else "That can't be staged
        here." Nothing the result carried is said otherwise."""
        said, day = t.edit_said
        if said in review_mcp.many_refusals(cfg):
            return said
        if isinstance(day, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day):
            try:
                again = review_mcp.SAID["many_none"].format(day=review_mcp.day_said(date.fromisoformat(day), t.today))
            except ValueError:
                again = None
            if again == said:
                return said
        return review_mcp.SAID["cant_plain"]

    def _read_back(self, t: _Turn, rows: list, name_said: bool = False) -> str | None:
        """"Staged: …" for the rows the model staged this turn. `name_said` (Assist mode at the turn's end, 2026-12-11): a rename
        says its new name, quoted; Review mode's read-back is recorded and says "renamed" alone."""
        words = [review_mcp.speakable(x, 120, t.today) for k, e, m in rows for x in review_mcp._claude_words(k, e, m, t.today, name_said)]
        words = [w for w in words if w]
        if not words:
            return None
        parts = words[:review_mcp.CLAUDE_PARTS] + ([review_mcp.SAID["and_more"]] if len(words) > review_mcp.CLAUDE_PARTS else [])
        if name_said and any(x.startswith(review_mcp.RENAMED_TO) for x in parts):
            t.others = True                                      # a new name the model staged, said quoted: its words (as many_said's)
            t.reply._set(others=True)
        return SAID["staged"].format(parts=", ".join(parts))

    def _outcome(self, k, res, fail) -> str:
        if fail == "passed":
            return "passed"
        if fail in ("missing", "spent"):
            return {"missing": "no_claude", "spent": "spent"}[fail]
        if fail is not None or res is None:
            return "failed"
        if res.ok:
            return "ok"
        if res.auth_failed:
            return "no_claude"
        if res.tools_failed:
            return "no_tools"
        if res.timed_out:
            return "too_long"
        if "budget" in (res.error or "").lower():
            return "spent"
        return "failed"

    def _finish(self, t: _Turn, cfg, k, res, fail) -> None:
        """Everything after the process answered (or did not): the server's sentences, the record, the Claude turn closed.
        A1: the Claude turn is closed on every exit, here or in the last resort below, and `done` is always set."""
        closed = False
        final = None
        try:
            cfg = cfg if cfg is not None else self.cfg_fn()
            outcome = self._outcome(k, res, fail)
            if outcome in ("no_claude", "no_tools", "too_long", "spent") or (outcome == "failed" and (res is None or res.closed)):
                with self._lock:                                 # this process can do no more: the next sentence starts a fresh one
                    if self._proc is k and k is not None:
                        self._proc, self._proc_sid = None, None
                if k is not None:
                    k.kill()
            if outcome == "no_claude" and (res is not None and res.auth_failed):
                self._signed_out_at = time.monotonic()
            if fail == "missing":
                self._missing_at = time.monotonic()
            final = self._record(t, cfg, k, res, fail, outcome)
            closed = True
            if outcome == "ok":
                self._clear_unavailable()
        except BaseException as e:                               # noqa: BLE001
            print(f"factotum: Review aloud's turn {t.seq} was not recorded: {type(e).__name__}: {e}", file=sys.stderr)
        finally:
            if not closed:
                marks.drop(t.run_mark)                           # no record was written: as before marks, no row
                self._close_only(t)
            t.reply._set(done=True, final=final)

    def _close_only(self, t: _Turn) -> None:
        w = None
        try:
            w = connect(self.db)
            session.close_claude(w, t.sid, t.seq)
            w.commit()
        except Exception as e:                                   # noqa: BLE001: the watch closes a leftover
            print(f"factotum: Review aloud's turn {t.seq} could not be closed: {e}", file=sys.stderr)
            if w is not None:
                with contextlib.suppress(Exception):
                    w.rollback()
        finally:
            if w is not None:
                with contextlib.suppress(Exception):
                    w.close()

    def _clear_unavailable(self) -> None:
        w = connect(self.db)
        try:
            begin_write(w)
            runner.clear_unavailable(w)
            w.commit()
        except Exception:                                        # noqa: BLE001: Settings' sentence clears at the next success
            with contextlib.suppress(Exception):
                w.rollback()
        finally:
            with contextlib.suppress(Exception):
                w.close()

    def _server_sentences(self, t: _Turn, cfg, conn, rows, outcome) -> tuple[list[str], dict | None, bool]:
        """(what the server says after the model, the question shown, whether Claude's own question is marked)."""
        if outcome == "passed":
            return [], None, False                               # a turn that never ran says nothing
        out: list[str] = []
        end_mode = mode_of(conn, t.sid)
        if t.more:
            out.append(SAID["more_on_card"] if end_mode != "assist" else SAID["more_assist"])
        named = self._named_act(t, conn)                         # calendar edit and Talk: this turn's call of assistant_edit
        if named is not None:                                    # (its rows are read back in their own words, task by task)
            rows = [(k, e, m) for k, e, m in rows if not (k in set(named["keys"]) and m.get("rev") == named.get("rev"))]
        rb = self._read_back(t, rows, name_said=end_mode == "assist")
        if rb:
            out.append(rb)
        many: list[str] = []
        if named is not None:
            many, oth = review_mcp.many_said(conn, named, t.today)
            many = [x for x in many if x]
            out += many
            if many and oth:
                t.others = True
                t.reply._set(others=True)
        elif t.edit_said is not None and t.mode == "assist":
            out.append(self._edit_refusal(t, cfg))
        # M3: a passed turn says nothing of what the tray lost or gained meanwhile (a press, an Apply on any device may have done it)
        took, yours = self._tray_diff(t, conn) if not t.reply.passed else ([], [])
        if yours:
            out.append(SAID["replaced_yours"].format(parts=_parts(yours)))
        undone = [x for x in (review_mcp.speakable(u, clipmod.MAX_CHARS, t.today) for u in t.undone) if x]
        out += undone
        if took:
            out.append(SAID["took_back"].format(parts=_parts(took)))
        # A1 / A2: with nothing staged, a claim is corrected once ("Nothing new was staged."); a claim that something was taken
        # back is true when the server says "Taken back…", and is then not corrected.
        if not (rb or many) and ("claim" in t.dropped or ("undo_claim" in t.dropped and not (undone or took))):
            out.append(SAID["nothing_staged"])
        if "applied" in t.dropped:
            out.append(SAID["not_applied"])
        if outcome == "ok" and t.stats_called and len(t.spoken) <= (t.stats_mark or 0) and not t.reply.passed:
            out.append(SAID["stats_none"])                       # task stats 1v (fix pass): nothing said since the call
        if end_mode == "assist":                                # I3: the session's mode at the END (a view or a focus may
            return self._assist_end(t, cfg, conn, out, outcome)  # have taken a Review session to Assist): no item question
        if outcome != "ok":
            out.append(SAID[outcome])
            ask, _ = self._item_question(t, cfg, conn)           # B2: what the microphone waits for, as after an ok turn
            return out + ([ask] if ask else []), None, False
        q = session.question(conn, t.sid)
        if q and q.get("seq") == t.seq and q.get("front") and turns.front_seen(conn, cfg, t.today) != q["front"]:
            t.stale_q = q                                        # Ruling 17 (b): its item is no longer in front: never said, cleared
            return out, None, False
        if q and q.get("seq") == t.seq and q.get("ask"):
            ask = review_mcp.speakable(q["ask"], clipmod.MAX_CHARS, t.today)
            out.append(ask)
            return out, {"seq": t.seq, "ask": ask, "kind": q.get("kind")}, False
        key = turns._item_key(t.front)
        ask, e = self._item_question(t, cfg, conn)
        if e is not None and t.changed:                          # read again, as its description promises, whatever the model ended on
            parts = [x for _, x in clipmod.parts(e)]             # as the page reads an item: its say, basis and question
            t.reread = {"key": key, "entry": e, "texts": parts}  # recorded as read for the driver aloud once all of it was said
            return out + parts, None, False
        if t.last_model and t.last_model.rstrip("”\"").endswith("?") and not t.more and not t.stats_ok:
            return out, None, True                               # (task stats 1v, fix pass: after numbers said, the item's question)
        if ask:
            out.append(ask)
        return out, None, False

    def _record(self, t: _Turn, cfg, k, res, fail, outcome) -> dict:
        reader = connect(self.db)
        try:
            self._release_numbers(t, reader)                     # task stats 1v: should the sentence thread not have ended
            rows = self._staged_rows(t, reader)
            server, shown_q, mark = self._server_sentences(t, cfg, reader, rows, outcome)
            said_now = [x for x in server if self._say(t, x, reader, "server", tag=t.tags.get(x))]
            reread = t.reread if t.reread and not t.reply.passed and all(x in said_now for x in t.reread["texts"]) else None
            final = {"question": shown_q if not t.reply.passed else None, "tray": tray.read(reader),
                     "pass": review_pass.view(reader, cfg, t.today)}
        finally:
            reader.close()
        # F3: a turn that ended because the owner let it go (dropped by the say route, passed, replaced by his next sentence, its
        # session ended) is no failure of its own: the card keeps what was said of it and "Let go before it was answered.",
        # with no error. A turn that failed by itself (failed, too long, a timeout, no start) keeps its error.
        let_go = outcome != "ok" and (fail == "passed" or t.killed in ("dropped", "ended", "replaced"))
        stored = " ".join(t.card + ([SAID["let_go"]] if let_go else [s for s in server if s != SAID["more_on_card"]]))[:SHOWN_CAP]
        ms = int(res.ms) if res is not None else 0
        w = connect(self.db)
        try:
            ran = outcome != "passed" or bool(t.card)            # a turn dropped before its line was written leaves no exchange
            # the card's own conversation in Review mode only; Assist mode's exchange is the session thread's alone (below), and so
            # is a Review-mode turn that called `assistant_stats`, refused or said (task stats 1v, ruling 2)
            thread = self._thread(w, t) if ran and t.mode != "assist" and not t.stats_called else None   # chat.new_thread commits
                                                                 # on this connection, before the write below
            begin_write(w)
            marks.close(w, t.run_mark)                           # in the commit that writes the turn's record (claude/marks.py)
            if thread is not None:
                w.execute("INSERT INTO chat_messages (thread_id, role, text, created_at, via) VALUES (?, 'user', ?, ?, 'aloud')",
                          (thread, str(t.words or "")[:session.HEARD_CAP], now_iso()))
                w.execute("INSERT INTO chat_messages (thread_id, role, text, cost_usd, duration_ms, error, created_at, via) "
                          "VALUES (?, 'assistant', ?, ?, ?, ?, ?, 'aloud')",
                          (thread, stored, res.cost_usd if res is not None else 0.0, ms,
                           None if outcome == "ok" or let_go else ((res.error if res is not None else None) or outcome)[:500], now_iso()))
            if ran:                                              # the session's thread, both modes (Planner's call 15): what
                spoken_now = set(t.spoken)                       # was said, and the model's kept sentences that were not (I2)
                self._convo(w, t, " ".join(t.spoken + ([SAID["let_go"]] if let_go else [])),
                            [c for c in t.card if c not in spoken_now                  # R2: a claim-like sentence of a turn
                             and (rows or claim_tier(c, False, t.status_says) is None)])  # that staged nothing is not kept
            run_id = self._log(w, t, k, res, fail, outcome, len(rows))
            said = turns._said_text(t.spoken)                    # what was SAID, in both modes ("repeat" and just_said read it)
            w.execute("UPDATE aloud_turns SET what = ?, claude_ms = ?, first_ms = ?, run_id = ?, cost_usd = ?, said = ?, said_others = ? "
                      "WHERE session_id = ? AND seq = ?",
                      (outcome if not t.reply.passed else "passed", ms if res is not None else None, t.first_ms, run_id,
                       res.cost_usd if res is not None else None, said or None, 1 if t.others else 0, t.sid, t.seq))
            if reread is not None:                               # the re-read, recorded as the page's /said records its own reading
                try:
                    session.read_out(w, t.today, t.sid, reread["key"], reread["entry"])
                except session.NotLive:
                    pass
            stale = getattr(t, "stale_q", None)
            if stale is not None:
                r = w.execute("SELECT question_json FROM aloud_sessions WHERE id = ?", (t.sid,)).fetchone()
                try:
                    now_q = json.loads(r[0]) if r is not None and r[0] else None
                except ValueError:
                    now_q = None
                if isinstance(now_q, dict) and now_q.get("seq") == t.seq and now_q.get("token") == stale.get("token"):
                    w.execute("UPDATE aloud_sessions SET question_json = NULL WHERE id = ?", (t.sid,))
                session._drop_token(w, stale.get("token"))
            if mark and not t.reply.passed:
                ct = session.claude_turn(w, t.sid)
                if ct is not None and ct["seq"] == t.seq:
                    session.mark_asked(w, t.sid, t.front)
            session.close_claude(w, t.sid, t.seq)
            w.commit()
        except BaseException:
            with contextlib.suppress(Exception):
                w.rollback()
            raise
        finally:
            with contextlib.suppress(Exception):
                w.close()
        return final

    def _thread(self, w, t: _Turn) -> int | None:
        """The card's conversation: a task's Review thread, a suggestion card's; none for a group, the checkpoint or the end."""
        key = turns._item_key(t.front)
        if not key or not key[2:].isdigit():
            return None
        n = int(key[2:])
        title = str(t.words or "")[:CARD_TITLE] or None
        if key.startswith("t:"):
            return chat.place_thread(w, "review", n) or chat.new_thread(w, title, origin="review", task_id=n)
        if key.startswith("s:"):
            return chat.place_thread(w, "suggestion", None, card_id=n) or chat.new_thread(w, title, origin="suggestion", card_id=n)
        return None

    def _log(self, w, t: _Turn, k, res, fail, outcome, n_staged: int) -> int | None:
        """One `runs` row for this turn with THIS turn's cost (A11); a cause where Claude cannot run (a missing program, a dead
        login) once a day (`runner.note_unavailable`)."""
        summary = f"session {t.sid} turn {t.seq}: {n_staged} staged"
        if fail == "missing" or (res is not None and res.auth_failed):
            why = "missing" if fail == "missing" else "signed_out"
            if not runner.note_unavailable(w, KIND, why, t.today):
                return None
            err = (k.start_error if fail == "missing" and k is not None else (res.error if res is not None else None)) or why
            return log_run(w, LOG_KIND, int(res.ms) if res is not None else 0, ok=False, error=str(err)[:300], cost_usd=res.cost_usd if res else 0.0,
                           usage=res.usage if res is not None else None, session=str(t.sid), claude=fail != "missing", summary=summary)
        if res is None:
            if fail in ("spent", "passed"):
                return None
            return log_run(w, LOG_KIND, 0, ok=False, error=str(fail or "failed")[:300], session=str(t.sid), claude=False, summary=summary)
        if not res.ok and (t.killed or res.timed_out):
            # A7: a killed turn reports no envelope, so its cost is unknown: NULL, never 0 (Usage shows +). The tokens the stream
            # showed before the kill are kept when any were seen, and `_spent` counts the row as max(the floor, their estimate).
            why = f"killed: {t.killed}" if t.killed else f"timed out: {res.error or 'no result'}"
            model = k.model if k is not None else None
            seen = _seen_usage(t, model)
            return log_run(w, LOG_KIND, int(res.ms), ok=False, error=why[:300], cost_usd=None, usage=seen or runner.usage_of(None, model),
                           session=str(t.sid), claude=True, summary=summary)
        return log_run(w, LOG_KIND, int(res.ms), ok=bool(res.ok), error=None if res.ok else str(res.error or outcome)[:300], cost_usd=res.cost_usd,
                       usage=res.usage, session=str(t.sid), claude=True, summary=summary)
