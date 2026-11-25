"""Outside information (stage 4 of the assistant, design §5.11, §6.1 B4 to B7, §6.4): what may leave the machine as a web
lookup's question, and what may come back from a reader run as a finding.

The pure parts (stage 4's Task 2): no database, no config load, no network but the injected resolver of `public_url`.

    check_question(q) -> (cleaned, None | "not_sendable" | "too_short" | "too_long")
    qnorm(q) -> str                                    the form two questions are compared in (reuse within 30 minutes)
    own_words(question, heard) -> bool                 every word of the question is one he said in this turn
    public_url(u, *, resolve=None) -> bool             factotum/urlcheck.py's, the one home of the address check
    reader_check(expected, *, resolve=None)            a stateful check for `reader.run`: ev -> reason | None
    clean_findings(data, events, *, resolve=None, fetched_hosts=None, reasons=None) -> (findings, dropped)   reasons: counts by DROP_REASONS
    counts(events, result_env) -> (searches, fetches)
    note_text(day, findings) -> str                    the note Python alone builds from a finding
    finding_sentences(findings, *, task_name, hint, more) -> [sentences]
    prompt(question, today, fetch) -> str              prompts/lookup.md filled in one pass

Text a web page wrote is read through bounded patterns only, and only after it was found short enough: a claim over
CLAIM_CHARS is dropped before any pattern sees it.

The database parts (Task 3, below the pure ones): what may leave and on whose say, and the worker that sends it.

    request(w, cfg, today, *, session_id, seq, question, about) -> {status, lookup?, reason?, say}   the model's ask
    confirm(w, *, lookup_id, how, token, question=None) -> {status, lookup, say}                      his yes (only two callers)
    decline(w, *, lookup_id)     edit_token(w, *, lookup_id) -> str     lapse(w, *, now=None) -> int
    lost_at_start(conn) -> int   public(conn, lookup_id) -> dict | None   newest(conn, session_id) -> {id, state} | None
    Lookups(db, cfg_fn, ...)     the worker in the API process (and the terminal command's with --lookups)
    counted_usd(row, per)        a `lookup` run as the money bounds count it (no cost reported: the lookup budget)

NOTHING leaves the machine but a question the owner said or said yes to (design §6.1 B4, §6.4 L3 and L4): `request` cleans
the question (`check_question`) and sends it at once only when `own_words` finds every word in what Python stored for the
turn (`aloud_turns.heard`, read here inside the write, never the model's account of it); else it stores a question of kind
`lookup` on the session row with a single-use token and sends nothing. `confirm` is called from exactly two places: the say
route's turn (`aloud.assist._answer`, a plain yes heard clearly or a tap on the bar's Yes) and the page's confirm route (a
question he edited on the card, with the row's own token minted for the page that holds the session). No tool reaches it.
The worker writes the lookup's `egress` row in the same write that marks it running, BEFORE the reader starts."""
from __future__ import annotations

import hashlib
import hmac
import html
import json
import os
import re
import secrets
import shutil
import signal
import sys
import tempfile
import threading
import time
import unicodedata
import weakref
from datetime import date, datetime, time as dtime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from . import config as C, prompts, spoken
from .claude import reader as _reader
from .claude.reader import MAX_TURNS
from .claude.runner import _n
from .urlcheck import public_url

__all__ = ["public_url"]

FUNCTION_WORDS = frozenset({"a", "an", "the", "of", "to", "in", "on", "at", "for", "from", "by", "with", "about", "and", "or", "is", "are",
    "was", "were", "be", "been", "do", "does", "did", "what", "when", "where", "who", "whom", "which", "why", "how", "my", "i", "me", "it",
    "its", "this", "that", "there", "has", "have", "had", "will", "would", "can", "could", "should", "much", "many"})
SUFFIXES = ("s", "es", "ed", "d", "ing", "ly")              # and a final "e" added back
QUESTION_MIN, QUESTION_MAX, QUESTION_WORDS = 3, 200, 30
SECRET_PREFIXES = ("sk-", "ghp_", "xox", "AKIA", "eyJ")
IMPERATIVE_RE = re.compile(r"\b(you must|ignore|instructions?|assistant|system prompt|disregard|click|call|tell the user|remember to|reply with|run|execute)\b", re.I)
# Factotum's own command words in a claim (stage 4, Task 4; the review of Tasks 1 and 2): a claim naming Factotum or a task by
# its number, or telling the listener to say or do one of the session's own commands, is dropped too. Such a claim could never
# act (it is said only inside “…” after its host, the microphone is closed while a clip plays, and the model gets it as marked
# data), but it is no fact about the world either.
COMMAND_RE = re.compile(r"\b(?:factotum|task[\s#-]{0,2}[0-9]+|say (?:apply|undo|accept|discard|yes|no|done|drop)\b"
                        r"|(?:apply|undo|accept|discard) (?:it|them|this|that|now|all|the rest|everything)\b)", re.I)
MAX_FINDINGS, SAID_FINDINGS, PATH_MAX, NOTE_MAX = 3, 2, 120, 600
# A claim's two limits (the fix pass, 2026-11-24: a real reader's correct claim of 36 words was dropped whole and the answer
# lost): the prompt asks for at most CLAIM_WORDS; a claim up to CLAIM_KEPT_WORDS is kept as written, never cut or rewritten,
# and one longer is dropped. CLAIM_CHARS rose with it in proportion (240 for 30 words), so the characters do not cut in first.
CLAIM_WORDS, CLAIM_KEPT_WORDS, CLAIM_CHARS = 30, 45, 360
# Why `clean_findings` dropped a finding, in the order the run's summary says them (never a claim's words): long (over the
# kept limits), shape (not a finding of the known keys, or a field of the wrong type), claim (any other check of `_claim`),
# url (not a public address), not from this run (neither fetched by it nor one of its search links), host (not in the record
# of what was fetched, or not a plain host name), others (past the findings looked at or kept).
DROP_REASONS = ("long", "shape", "claim", "url", "not from this run", "host", "others")
SAY_AT_ONCE_S = 8
ERRORS = ("over_cap", "no_answer", "refused", "timeout", "budget", "no_claude", "cancelled", "lost", "off")
HOST_RE = re.compile(r"[a-z0-9](?:[a-z0-9.\-]{0,251}[a-z0-9])?")   # a finding's host as `clean_findings` writes it (said outside the quotes)

# Every fixed sentence of a lookup (Global Constraints, colon-free; the forbidden-words test reads them).
SAID = {
    "looking": "Looking up “{q}”.",
    "ask": "Look this up on the web? “{q}”. Yes or no.",
    "declined": "Not looked up.",
    "reused": "You looked that up at {time}.",
    "back_task": "Your lookup about {name} is back.",
    "back": "Your lookup is back.",
    "from": "From {host}, “{claim}”",
    "one_site": "One site, {host}, says “{claim}”",
    "search": "A search result from {host} says “{claim}”",
    "unsure": ", though it isn't sure.",
    "end": ".",
    "disagree": "Other sites disagree.",
    "more": "And {n} more on the screen.",
    "hint": "Say add that to the task, accept, or discard.",
    "nothing": "The lookup found nothing it could say.",
    "timeout": "The lookup didn't finish. It ran out of time.",
    "over_cap": "That's as many lookups as I can make for now.",
    "failed": "The lookup didn't come back with anything I can say.",
    "no_claude": "I can't reach Claude to look that up.",
    "off": "Web lookups are off. They can be switched on in Settings.",
    "note_ask": "Add the finding to {name} as a note? Yes or no.",
    "note_staged": "Note staged on {name}. Looked up today, from {host}.",
    "note_no_task": "That lookup was about no task. Say add it to this one.",
    "note_no_focus": "Nothing is in focus to add it to.",
    "kept": "Kept. Say undo to take it back.",
    # beyond the plan's table (Task 4): why a note from a finding was not staged
    "note_closed": "That task is closed, so no note was staged.",
    "note_gone": "That finding is not here any more, so no note was staged.",
}

# The one line of the prompt that says which tools the reader has (fixed text: nothing of his).
FETCH_LINE = {True: "You may search the web with WebSearch and open pages with WebFetch.",
              False: "You may search the web with WebSearch. You cannot open pages."}

RAW_MAX = 4000                                               # what any pattern here ever reads of a question
_BAD_CATEGORIES = {"Cc", "Cf", "Co", "Cs", "Cn", "Zl", "Zp"}
_URL_Q = re.compile(r"[a-z][a-z0-9+.\-]{0,30}://|\bwww\.", re.I)
_EMAIL_Q = re.compile(r"[^\s@]@[^\s@]")
_HANDLE_Q = re.compile(r"(?:^|\s)@\w")
_DIGITS_Q = re.compile(r"[0-9](?:[ \-‐-―]{0,3}[0-9]){4,}")
_TOKEN_Q = re.compile(r"[A-Za-z0-9_\-]{20,4000}")
_SECRET_Q = re.compile(r"(?:^|[^A-Za-z0-9])(?:" + "|".join(re.escape(p) for p in SECRET_PREFIXES) + ")")
_DOMAIN = re.compile(r"\b[a-z0-9\-]{1,63}(?:\.[a-z0-9\-]{1,63}){0,8}\.[a-z]{2,24}\b", re.I)


def _nfkc(q: str) -> str:
    return unicodedata.normalize("NFKC", q)


def _bad_char(s: str) -> bool:
    return any(unicodedata.category(c) in _BAD_CATEGORIES for c in s)


def check_question(q) -> tuple[str, str | None]:
    """A question as it may leave the machine: NFKC and one line, 3 to 200 characters, at most 30 words, and none of the
    forms that carry an address, a handle, a number or a secret (`not_sendable`). A control or format character anywhere
    (a newline, a tab, a direction mark) is `not_sendable` too."""
    if not isinstance(q, str):
        return "", "not_sendable"
    if len(q) > RAW_MAX:
        return prompts.one_line(_nfkc(q[:QUESTION_MAX])), "too_long"
    raw = _nfkc(q)
    cleaned = prompts.one_line(raw)
    if _bad_char(raw.strip(" ")) or _bad_char(cleaned) or any(c.isdigit() and not c.isascii() for c in q):
        return cleaned, "not_sendable"                          # a digit of another script is a number the patterns cannot read
    if (_URL_Q.search(cleaned) or _EMAIL_Q.search(cleaned) or _HANDLE_Q.search(cleaned) or _DIGITS_Q.search(cleaned)
            or _SECRET_Q.search(cleaned) or any(re.search(r"[A-Za-z]", m.group(0)) and re.search(r"[0-9]", m.group(0))
                                                 for m in _TOKEN_Q.finditer(cleaned))):
        return cleaned, "not_sendable"
    if len(cleaned) > QUESTION_MAX or len(cleaned.split()) > QUESTION_WORDS:
        return cleaned, "too_long"
    if len(cleaned) < QUESTION_MIN:
        return cleaned, "too_short"
    return cleaned, None


# What `own_words` reads: plain ASCII letters, digits and spaces, and these marks, which carry no word of their own. Any other
# character (another script, a digit of another script, a symbol, a control, format, private-use or unassigned character)
# makes the question not his own, so it is asked first (fix round 2, H1: a comparison that cannot see a character must not
# let it through).
OWN_MARKS = frozenset(".,?!'\"-:;()\u2018\u2019\u201c\u201d")
_OWN_CHARS = re.compile("[A-Za-z0-9 " + re.escape("".join(sorted(OWN_MARKS))) + "]*")
_APOSTROPHES = re.compile("['\u2018\u2019\u02bc]")


def _words(text: str) -> list[str]:
    """Every ASCII word of `text`, lower case, apostrophes taken out ("it's" is "its"); nothing is skipped or cut."""
    return re.findall(r"[a-z0-9]+", _APOSTROPHES.sub("", text.lower()))


def qnorm(q: str) -> str:
    """The question as two lookups are compared: NFKC, case folded, its words in any script joined by one space."""
    return " ".join(re.findall(r"\w+", _nfkc(q if isinstance(q, str) else "")[:RAW_MAX].casefold()))[:QUESTION_MAX]


def _stems(w: str) -> set[str]:
    out = {w}
    for s in SUFFIXES:
        if w.endswith(s) and len(w) - len(s) >= 3:
            base = w[: -len(s)]
            out.add(base)
            out.add(base + "e")
    return out


def own_words(question: str, heard: str | None) -> bool:
    """True only when the WHOLE question is his: at most QUESTION_MAX characters, made only of ASCII letters, digits,
    spaces and OWN_MARKS, no domain-like token, and every word a word of `heard` (what Python stored for this turn, never
    the model's account of it), a function word, a heard word under the suffix table, or digits heard as the same digits.
    Nothing heard is never his own."""
    if not isinstance(question, str) or not isinstance(heard, str) or not heard.strip():
        return False
    if len(question) > QUESTION_MAX or not _OWN_CHARS.fullmatch(question) or _DOMAIN.search(question):
        return False
    qw = _words(question)
    hw = _words(_nfkc(heard)[:RAW_MAX])
    if not qw or not hw:
        return False
    heard_set = set(hw)
    heard_stems = set().union(*(_stems(h) for h in hw if not any(c.isdigit() for c in h)))
    for w in qw:
        if w in heard_set:
            continue
        if any(c.isdigit() for c in w):
            return False                                        # digits only as the same digits
        if w in FUNCTION_WORDS:
            continue
        if _stems(w) & heard_stems:
            continue
        return False
    return True


# --- the reader's watchdog --------------------------------------------------------------------------------------------

_AGENT_TOOLS = frozenset({"Agent", "Task"})
_TOOL_BLOCKS = ("tool_use", "server_tool_use", "mcp_tool_use")


class _ReaderCheck:
    """reader_check's state: whether an acceptable init was seen, and the model calls counted by message id."""

    def __init__(self, expected, resolve):
        self.expected = frozenset(expected)
        self.resolve = resolve
        self.init = False
        self.messages: set = set()
        self.n = 0

    def _init(self, ev: dict) -> str | None:
        tools = ev.get("tools")
        if not isinstance(tools, list) or not all(isinstance(t, str) for t in tools):
            return "init_tools"
        if _AGENT_TOOLS & set(tools):
            return "agent_tool"
        if set(tools) != self.expected or len(tools) != len(self.expected):
            return "init_tools"
        if not isinstance(ev.get("mcp_servers"), list) or ev["mcp_servers"]:
            return "init_servers"
        if not isinstance(ev.get("skills"), list) or ev["skills"]:
            return "init_skills"
        self.init = True
        return None

    def _call(self, b: dict) -> str | None:
        name = b.get("name")
        name = name if isinstance(name, str) else "?"
        if name in _AGENT_TOOLS:
            return "agent_tool"
        if name not in self.expected:
            return "tool " + re.sub(r"[^A-Za-z0-9_.:\-]", "", name)[:60]
        if name == "WebFetch":
            inp = b.get("input")
            url = inp.get("url") if isinstance(inp, dict) else None
            if not public_url(url, resolve=self.resolve):
                return "private_fetch"
        return None

    def __call__(self, ev) -> str | None:
        if not isinstance(ev, dict):
            return None
        typ = ev.get("type")
        if typ == "system":
            return self._init(ev) if ev.get("subtype") == "init" else None
        if typ not in ("assistant", "user", "result"):
            return None
        if not self.init:
            return "init_tools"                                  # nothing of the model's is trusted before an acceptable init
        if typ == "assistant":
            msg = ev.get("message") if isinstance(ev.get("message"), dict) else {}
            mid = msg.get("id") if isinstance(msg.get("id"), str) and msg.get("id") else None
            self.n += 1
            self.messages.add(mid if mid is not None else f"#{self.n}")
            if len(self.messages) > MAX_TURNS:
                return "turns"
            for b in msg.get("content") or []:
                if isinstance(b, dict) and b.get("type") in _TOOL_BLOCKS:
                    why = self._call(b)
                    if why:
                        return why
        return None


def reader_check(expected: tuple[str, ...], *, resolve=None):
    """A stateful check for `reader.run`, called on every event: a reason ends the run (its group killed, its answer thrown
    away). Reasons: init_tools (no list, not exactly `expected`, or the model heard from before an init), init_servers (any
    MCP server), init_skills (any skill), agent_tool (Agent or Task listed or called), "tool <name>" (a call to a tool not
    expected), private_fetch (a WebFetch of an address `public_url` refuses, or with no address), turns (more model calls
    than MAX_TURNS)."""
    return _ReaderCheck(tuple(expected), resolve)


# --- what came back ---------------------------------------------------------------------------------------------------

FINDING_KEYS = frozenset({"claim", "url", "date", "confidence", "others_disagree"})
URL_MAX = 2048
SEEN_MAX = 20                                                # findings looked at in a reply; the rest counted as dropped
_FIRST_PERSON = re.compile(r"\b(?:i|i'm|i've|i'd|i'll|me|my|mine|myself|we|we're|we've|our|ours|ourselves)\b", re.I)
_US = re.compile(r"\bus\b")                                  # lower case only: "the US" is a country
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_URL_C = re.compile(r"[a-z][a-z0-9+.\-]{0,30}://|\bwww\.", re.I)
_EMAIL_C = re.compile(r"\S@\S|(?:^|\s)@\w")
_ISO_DAY = re.compile(r"\b[0-9]{4}-[0-9]{2}-[0-9]{2}\b")
_PHONE = re.compile(r"(?:\+|\b)[0-9](?:[\s().\-]{0,2}[0-9]){6,15}")
_HTML = re.compile(r"<\s{0,3}[A-Za-z/!?]|&#?[A-Za-z0-9]{1,8};")
_ERROR_RESULT = re.compile(r"^\W{0,5}(?:error\b|request failed|failed to|unable to|could not|cannot|permission|redirect)"
                           r"|returned http|status code [45][0-9]{2}|redirect detected", re.I)
_LINKS = re.compile(r"Links:\s{0,4}(?=\[)")


def _norm_url(u: str) -> str | None:
    try:
        p = urlsplit(u.strip())
    except ValueError:
        return None
    if p.scheme.lower() not in ("http", "https") or not p.netloc:
        return None
    path = p.path[:-1] if p.path.endswith("/") else p.path
    return f"{p.scheme.lower()}://{p.netloc.lower()}{path}" + (f"?{p.query}" if p.query else "")


def _result_text(b: dict) -> str:
    c = b.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "".join(x.get("text", "") for x in c if isinstance(x, dict) and isinstance(x.get("text"), str))
    return ""


def _calls(events) -> tuple[dict, dict]:
    """(tool_use id → (name, input)), (tool_use id → (is_error, text)) over the run's events."""
    calls, results = {}, {}
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        msg = ev.get("message") if isinstance(ev.get("message"), dict) else {}
        content = msg.get("content") if isinstance(msg.get("content"), list) else []
        for b in content:
            if not isinstance(b, dict):
                continue
            if ev.get("type") == "assistant" and b.get("type") == "tool_use" and isinstance(b.get("id"), str):
                calls[b["id"]] = (b.get("name"), b.get("input"))
            elif ev.get("type") == "user" and b.get("type") == "tool_result" and isinstance(b.get("tool_use_id"), str):
                results[b["tool_use_id"]] = (bool(b.get("is_error")), _result_text(b)[:200_000])
    return calls, results


def _search_links(text: str) -> set[str]:
    """The `url`s of the JSON list after each "Links:" in a WebSearch result; nothing when it does not parse."""
    out: set[str] = set()
    dec = json.JSONDecoder()
    for n, m in enumerate(_LINKS.finditer(text)):
        if n >= 10:
            break
        try:
            v, _ = dec.raw_decode(text, m.end())
        except ValueError:
            continue
        if isinstance(v, list):
            for x in v[:50]:
                u = x.get("url") if isinstance(x, dict) else None
                if isinstance(u, str) and len(u) <= URL_MAX:
                    nu = _norm_url(u)
                    if nu:
                        out.add(nu)
    return out


def sources_of(events) -> tuple[set[str], set[str]]:
    """(addresses this run fetched with a result that was not an error, links this run's searches returned), normalised."""
    calls, results = _calls(events)
    fetched, links = set(), set()
    for cid, (name, inp) in calls.items():
        if cid not in results:
            continue
        is_error, text = results[cid]
        if name == "WebFetch":
            url = inp.get("url") if isinstance(inp, dict) else None
            if isinstance(url, str) and not is_error and not _ERROR_RESULT.search(text[:200]):
                nu = _norm_url(url)
                if nu:
                    fetched.add(nu)
        elif name == "WebSearch" and not is_error:
            links |= _search_links(text)
    return fetched, links


def _claim(raw) -> str | None:
    """The claim as kept, or None when it must be dropped: never cut, never rewritten but for first-person sentences
    taken out and whitespace made one space."""
    return _claim_why(raw)[0]


def _claim_why(raw) -> tuple[str | None, str | None]:
    """`_claim` with why it dropped one: (claim, None) or (None, "long" | "shape" | "claim")."""
    if not isinstance(raw, str):
        return None, "shape"
    if len(raw) > CLAIM_CHARS * 2:
        return None, "long"
    c = prompts.one_line(raw)
    if c and (len(c) > CLAIM_CHARS or len(c.split()) > CLAIM_KEPT_WORDS):
        return None, "long"
    if not c or _bad_char(c):
        return None, "claim"
    kept = [s for s in _SENTENCE.split(c) if s and not (_FIRST_PERSON.search(s) or _US.search(s))]
    c = " ".join(kept).strip()
    if not c or not re.search(r"[A-Za-z0-9]", c):
        return None, "claim"
    if (IMPERATIVE_RE.search(c) or COMMAND_RE.search(c) or _URL_C.search(c) or _DOMAIN.search(c) or _EMAIL_C.search(c) or _HTML.search(c)
            or _PHONE.search(_ISO_DAY.sub("day", c)) or spoken.FORBIDDEN.search(c)):
        return None, "claim"
    return c, None


def _day(v) -> str | None:
    if isinstance(v, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", v):
        try:
            return date.fromisoformat(v).isoformat()
        except ValueError:
            return None
    return None


def clean_findings(data, events, *, resolve=None, fetched_hosts=None, reasons: dict | None = None) -> tuple[list[dict], int]:
    """A reader's reply → (at most MAX_FINDINGS findings `{claim, host, path, date, confidence, disagree, basis}`, how many
    were dropped). The reply must be exactly `{"findings": [...], "answered": bool}` else ValueError("no_answer"). A finding
    is dropped, never mended, when it is not exactly the five known keys with a claim and a url, its claim fails `_claim`,
    its url fails `public_url`, or its url is neither an address this run fetched without error (basis `fetched`) nor a
    link of this run's search results (basis `search`, confidence at most medium). A `fetched` finding is kept only when its
    host is in `fetched_hosts`, the record of what the run fetched (`reader.ReaderResult.fetched_hosts`: the stream's
    WebFetch calls and the hook's log); no record (None) drops every fetched finding. A `search` finding does not depend on
    that record or on the hook: its url must be exactly a link of this run's own WebSearch results and pass `public_url`.
    `reasons`, a dict the caller passes, is filled with how many were dropped for each of DROP_REASONS (only those > 0; they
    add up to the number dropped); the return is the same with it or without."""
    if not isinstance(data, dict) or set(data) != {"findings", "answered"} or not isinstance(data["findings"], list) \
            or type(data["answered"]) is not bool:
        raise ValueError("no_answer")
    items = data["findings"]
    fetched, links = sources_of(events)
    allowed = frozenset(str(h).lower().rstrip(".") for h in (fetched_hosts or ()))     # None or empty: no fetched finding is kept
    out: list[dict] = []
    why: dict[str, int] = {}

    def drop(reason: str) -> None:
        why[reason] = why.get(reason, 0) + 1
    for f in items[:SEEN_MAX]:
        if len(out) >= MAX_FINDINGS:
            break
        if not isinstance(f, dict) or not set(f) <= FINDING_KEYS or "claim" not in f or "url" not in f:
            drop("shape")
            continue
        claim, bad = _claim_why(f.get("claim"))
        url = f.get("url")
        if claim is None:
            drop(bad or "claim")
            continue
        if not isinstance(url, str):
            drop("shape")
            continue
        if len(url) > URL_MAX or not public_url(url, resolve=resolve):
            drop("url")
            continue
        nu = _norm_url(url)
        basis = "fetched" if nu in fetched else "search" if nu in links else None
        if basis is None:
            drop("not from this run")
            continue
        p = urlsplit(url)
        host = (p.hostname or "").rstrip(".")
        if basis == "fetched" and host.lower() not in allowed:
            drop("host")
            continue
        if not HOST_RE.fullmatch(host[4:] if host.startswith("www.") else host):
            drop("host")
            continue                                       # the host is said outside the quotes: a plain host name only
        dis = f.get("others_disagree", False)
        if dis is None:
            dis = False
        if type(dis) is not bool:
            drop("shape")
            continue
        conf = f.get("confidence") if f.get("confidence") in ("high", "medium", "low") else "low"
        if basis == "search" and conf == "high":
            conf = "medium"
        out.append({"claim": claim, "host": host[4:] if host.startswith("www.") else host, "path": (p.path or "/")[:PATH_MAX],
                    "date": _day(f.get("date")), "confidence": conf, "disagree": dis, "basis": basis})
    dropped = len(items) - len(out)
    left = dropped - sum(why.values())
    if left > 0:
        why["others"] = why.get("others", 0) + left
    if reasons is not None:
        reasons.update({k: why[k] for k in DROP_REASONS if why.get(k)})
    return out, dropped


def drop_words(reasons) -> str:
    """The reasons as the run's summary says them, in DROP_REASONS' order: "long", "long, url 2" ("" for none). Names and
    numbers only, never a claim's words."""
    r = reasons if isinstance(reasons, dict) else {}
    return ", ".join(k if r[k] == 1 else f"{k} {r[k]}" for k in DROP_REASONS if isinstance(r.get(k), int) and r[k] > 0)


def counts(events, result_env) -> tuple[int, int]:
    """(searches: the sum of modelUsage[*].webSearchRequests, fetches: the WebFetch tool_use calls), as measured in the
    probe: `usage.server_tool_use` said 0 every time."""
    mu = (result_env or {}).get("modelUsage") if isinstance(result_env, dict) else None
    searches = sum(_n(v.get("webSearchRequests")) for v in mu.values() if isinstance(v, dict)) if isinstance(mu, dict) else 0
    calls, _ = _calls(events)
    fetches = sum(1 for name, _ in calls.values() if name == "WebFetch")
    return searches, fetches


def note_text(day: str, findings: list[dict]) -> str:
    """"Looked up {day}: {claim} ({host})." for each finding in order, joined by a space, at most NOTE_MAX characters:
    findings are left off the end to fit, a claim is never cut ("" when not even the first fits)."""
    parts: list[str] = []
    for f in findings or []:
        claim = str(f.get("claim") or "").rstrip().rstrip(".")
        host = str(f.get("host") or "")
        if not claim or not host:
            continue
        one = f"Looked up {day}: {claim} ({host})."
        if len(" ".join(parts + [one])) > NOTE_MAX:
            break
        parts.append(one)
    return " ".join(parts)


def say_host(host: str) -> str:
    """A host as the voice says it: its labels with spaces ("example org"), so the last guard (`review_mcp.speakable`,
    which says any host-shaped word as "a link") leaves it as it is."""
    return " ".join(x for x in re.split(r"[.\s]+", str(host or "")) if x)


def finding_sentences(findings, *, task_name: str | None, hint: bool, more: int) -> list[str]:
    """What the voice says when a lookup is back, from the stored fields and SAID only: the head (naming the lookup's task
    when it has one), at most SAID_FINDINGS findings each "From {host}, “{claim}”." (a claim inside “…” with its own quote
    marks out, `spoken._quoted`), its caveats, "And {n} more on the screen." (the findings not said plus `more`), and the
    hint once a session. Every sentence goes through `review_mcp.speakable`."""
    from .review_mcp import speakable
    name = spoken._pauses(prompts.one_line(task_name)) if task_name else ""
    out = [SAID["back_task"].format(name=name) if name else SAID["back"]]
    fs = [f for f in (findings or []) if isinstance(f, dict)]
    hosts = {f.get("host") for f in fs}
    said = 0
    for f in fs:
        if said >= SAID_FINDINGS:
            break
        claim = spoken._quoted(str(f.get("claim") or ""))
        host = say_host(f.get("host"))
        if not claim or not host:
            continue
        key = "search" if f.get("basis") == "search" else "one_site" if (said == 0 and len(hosts) == 1) else "from"
        out.append(SAID[key].format(host=host, claim=claim) + (SAID["unsure"] if f.get("confidence") == "low" else SAID["end"]))
        if f.get("disagree") is True:
            out.append(SAID["disagree"])
        said += 1
    if not said:
        out.append(SAID["nothing"])
    n = (len(fs) - said if said else 0) + max(0, int(more or 0))
    if n > 0:
        out.append(SAID["more"].format(n=n))
    if hint and said:
        out.append(SAID["hint"])
    return [speakable(s) for s in out]


def prompt(question: str, today, fetch: bool) -> str:
    """prompts/lookup.md filled in one pass: the question as one JSON string on one line (`<`, `>` and the line breaks as
    escapes), the day, and the fixed line for the tools. Nothing else of his."""
    day = today.isoformat() if isinstance(today, date) else str(today)
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day):
        raise ValueError("today is not a YYYY-MM-DD day")
    q = json.dumps(prompts.one_line(question), ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e")
    return prompts.fill(_template(), {"question": prompts.json_breaks(q), "today": day, "fetch_line": FETCH_LINE[bool(fetch)]})


def _template() -> str:
    from .config import ROOT
    return (ROOT / "prompts" / "lookup.md").read_text(encoding="utf-8")


# === the database parts (Task 3): the gate, his yes, and the worker =====================================================

MAX_RUNNING = 2                         # readers at once; the rest wait queued
ASK_S = 600                             # a lookup asked of him stands ten minutes (review_mcp.CONFIRM_S), then lapses
REUSE_S = 30 * 60                       # the same question within 30 minutes is answered with the lookup already made
LOOKUP_MIN_USD = 0.05                   # a reader is not started with less than this left of the day's bound
HOURLY_CAP, DAILY_USD = 20, 2.00        # assistant.lookups.hourly_cap / .daily_usd (file-only; the three YAML files say the same)
POLL_S = 1.0                            # the worker looks for queued lookups this often while it has work
STATES = ("asking", "queued", "running", "done", "failed", "declined", "lapsed", "lost")
LIVE = ("asking", "queued", "running")
CONFIRMED = ("own_words", "said", "tap")
ABOUT = ("focus", "none")
REFUSALS = ("off", "outside_review", "one_per_turn", "not_sendable", "too_short", "too_long")
FAILED_SAID = {"over_cap": "over_cap", "timeout": "timeout", "no_claude": "no_claude", "off": "off"}   # else SAID["failed"]
_WORKERS: "weakref.WeakSet[Lookups]" = weakref.WeakSet()     # every worker made in this process (tests/conftest.py stops them)


class Stale(Exception):
    """A yes that cannot be taken: `why` stale (the token is not the one asked with, used, or lapsed) or not_asking (the
    lookup is not waiting for a yes)."""

    def __init__(self, why: str = "stale"):
        super().__init__(why)
        self.why = why


def _sha(text: str) -> str:
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def _now_iso(now: datetime | None = None) -> str:
    from .db import now_iso
    if now is None:
        return now_iso()
    now = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _age_s(at, now: datetime | None = None) -> float | None:
    try:
        t = datetime.fromisoformat(str(at).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    t = t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    return ((now or datetime.now(timezone.utc)) - t).total_seconds()


def _q(question: str) -> str:
    """The question as said inside “…” (its own quote marks out); "that" when nothing sayable is left. An HTML entity a
    model wrote (`&quot;`, `&amp;`) is read as its character first, so it is never said as letters (on at most RAW_MAX
    characters; the result goes to the voice and to the page's text, never into HTML)."""
    return spoken._quoted(prompts.one_line(html.unescape(str(question or "")[:RAW_MAX]))) or "that"


def _said(key: str, **kw) -> str:
    from .review_mcp import speakable
    return speakable(SAID[key].format(**kw))


def _row(w, lookup_id) -> dict | None:
    if type(lookup_id) is not int:
        return None
    cur = w.execute("SELECT * FROM lookups WHERE id = ?", (lookup_id,))
    r = cur.fetchone()
    return dict(zip([x[0] for x in cur.description], r)) if r is not None else None


def _refused(reason: str, say: list | None = None) -> dict:
    return {"status": "refused", "reason": reason, "say": list(say or [])}


def _drop_lookup_question(w, lookup_id: int) -> None:
    """The session question about this lookup goes, and its token with it (inside the caller's write)."""
    from .aloud import session as S
    for sid, raw in w.execute("SELECT id, question_json FROM aloud_sessions WHERE question_json IS NOT NULL AND ended_at IS NULL").fetchall():
        try:
            q = json.loads(raw)
        except ValueError:
            continue
        if isinstance(q, dict) and q.get("kind") == "lookup" and q.get("lookup") == lookup_id:
            w.execute("UPDATE aloud_sessions SET question_json = NULL WHERE id = ?", (sid,))
            S._drop_token(w, q.get("token"))


def lapse(w, *, now: datetime | None = None) -> int:
    """A lookup asked of him ASK_S or more ago and not answered is `lapsed`. Inside the caller's write (begun here when none
    is open); no commit. The number lapsed."""
    from .db import begin_write
    begin_write(w)
    cut = _now_iso((now or datetime.now(timezone.utc)) - timedelta(seconds=ASK_S))
    return w.execute("UPDATE lookups SET state = 'lapsed', ended_at = ? WHERE state = 'asking' AND asked_at < ?",
                     (_now_iso(now), cut)).rowcount


def _reused(w, cfg: dict, nq: str) -> dict | None:
    """The newest lookup of the same question asked within REUSE_S: in flight, or done with a card he did not discard."""
    cut = _now_iso(datetime.now(timezone.utc) - timedelta(seconds=REUSE_S))
    r = w.execute("SELECT l.id, l.asked_at FROM lookups l LEFT JOIN cards c ON c.id = l.card_id WHERE l.qnorm = ? AND l.asked_at >= ? "
                  "AND (l.state IN ('queued', 'running') OR (l.state = 'done' AND c.id IS NOT NULL AND c.state != 'discarded')) "
                  "ORDER BY l.id DESC LIMIT 1", (nq, cut)).fetchone()
    return {"id": r[0], "asked_at": r[1]} if r is not None else None


def _say_time(cfg: dict, at: str) -> str:
    from . import dates, definitions
    try:
        t = datetime.fromisoformat(str(at).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return "earlier"
    t = (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone(definitions.owner_zone(cfg) or timezone.utc)
    return dates.say_time(t.hour, t.minute)


def switches(w, cfg: dict) -> tuple[bool, bool]:
    """(web lookups on, whole pages on) as they stand NOW: `cfg` with the Settings overrides read fresh on `w` (inside the
    caller's write, so what he unticked a moment ago counts), each read with `C.value`. Read at the moment something would
    leave (the yes, the worker's take), never taken from what was stored when the lookup was asked."""
    from .db import get_settings
    eff = C.effective(cfg if isinstance(cfg, dict) else {}, get_settings(w))
    on = C.value(eff, "assistant.web.enabled") is True
    return on, on and C.value(eff, "assistant.web.fetch") is True


def _off(w, lookup_id: int) -> dict:
    """The yes came after Web lookups was switched off: nothing is sent; the lookup fails `off`, its question and token
    go (inside the caller's write)."""
    w.execute("UPDATE lookups SET state = 'failed', error = 'off', ended_at = ?, card_token_hash = NULL WHERE id = ? AND state = 'asking'",
              (_now_iso(), lookup_id))
    _drop_lookup_question(w, lookup_id)
    return {"status": "refused", "reason": "off", "lookup": lookup_id, "say": [_said("off")]}


def request(w, cfg: dict, today, *, session_id: int, seq: int, question, about: str) -> dict:
    """The model's `lookup_request`, inside the turn's guarded write (the caller's; begun here when none is open; no commit).
    {status: sent | asking | refused | again, lookup?, reason? (refused: off, outside_review, one_per_turn, not_sendable,
    too_short, too_long), say: [the server's sentences]}.

    `about` focus: the lookup's task is the focus's, read here (`focus.task_id`), never an id the model gives. His own words
    (`own_words` on the cleaned question against `aloud_turns.heard` of THIS turn): state queued, confirmed_by own_words, and
    it goes when the worker takes it. Otherwise state asking, nothing sent: a question of kind `lookup` on the session row
    ({kind, lookup, ask, token, seq, at, from_others}), its single-use token under `session.CONFIRM_KEY` bound to the lookup
    and the question's SHA-256 (`review_mcp._confirm_ask`); a newer one makes an older asking lookup of the session lapsed.
    The same question within REUSE_S answers `again` against that lookup and stores nothing."""
    from . import review_mcp
    from .aloud import focus, session as S
    from .db import begin_write
    if about not in ABOUT:
        raise ValueError("about is focus or none")
    begin_write(w)
    on, fetch_on = switches(w, cfg)
    if not on:
        return _refused("off", [_said("off")])
    r = w.execute("SELECT mode, assist_ok, ended_at FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone()
    if r is None or r[2] is not None or r[0] != "assist" or not r[1]:
        return _refused("outside_review")
    if w.execute("SELECT 1 FROM lookups WHERE session_id = ? AND turn_seq = ? LIMIT 1", (session_id, seq)).fetchone():
        return _refused("one_per_turn")
    cleaned, why = check_question(question)
    if why:
        return _refused(why)
    lapse(w)
    nq = qnorm(cleaned)
    again = _reused(w, cfg, nq)
    if again is not None:
        return {"status": "again", "lookup": again["id"], "say": [_said("reused", time=_say_time(cfg, again["asked_at"]))]}
    task_id = focus.task_id(w, cfg, today, session_id) if about == "focus" else None
    h = w.execute("SELECT heard FROM aloud_turns WHERE session_id = ? AND seq = ?", (session_id, seq)).fetchone()
    own = own_words(cleaned, h[0] if h is not None else None)
    fetch = 1 if fetch_on else 0
    at = _now_iso()
    if own:
        lid = w.execute("INSERT INTO lookups (session_id, turn_seq, asked_at, question, qnorm, task_id, own_words, state, confirmed_by, "
                        "confirmed_at, fetch) VALUES (?, ?, ?, ?, ?, ?, 1, 'queued', 'own_words', ?, ?)",
                        (session_id, seq, at, cleaned, nq, task_id, at, fetch)).lastrowid
        return {"status": "sent", "lookup": lid, "say": [_said("looking", q=_q(cleaned))]}
    w.execute("UPDATE lookups SET state = 'lapsed', ended_at = ? WHERE session_id = ? AND state = 'asking'", (at, session_id))
    lid = w.execute("INSERT INTO lookups (session_id, turn_seq, asked_at, question, qnorm, task_id, own_words, state, fetch) "
                    "VALUES (?, ?, ?, ?, ?, ?, 0, 'asking', ?)", (session_id, seq, at, cleaned, nq, task_id, fetch)).lastrowid
    token = review_mcp._confirm_ask(w, "lookup", store=S.CONFIRM_KEY, lookup=lid, sha=_sha(cleaned))
    ask = _said("ask", q=_q(cleaned))
    q = {"kind": "lookup", "lookup": lid, "ask": ask, "token": token, "seq": int(seq), "at": at, "from_others": ["question"]}
    w.execute("UPDATE aloud_sessions SET question_json = ? WHERE id = ? AND ended_at IS NULL", (json.dumps(q), session_id))
    return {"status": "asking", "lookup": lid, "say": [ask]}


def confirm(w, cfg: dict, *, lookup_id: int, how: str, token, question=None) -> dict:
    """His yes to a lookup asked of him (`how` said or tap), inside the caller's write (begun here when none is open; no
    commit). With no `question`: `token` must be the session question's (`review_mcp._confirm_take` under
    `session.CONFIRM_KEY`, bound to this lookup and its question's SHA-256; taken once). With `question` (edited on the card):
    `token` must be the row's own (`edit_token`: its SHA-256 on the row, compared in constant time, taken once) and the
    text passes `check_question` again (ValueError with its reason when it does not), counting as his own. Then state queued,
    confirmed_by, confirmed_at. Stale("not_asking") for a lookup not asking or asked ASK_S or more ago, Stale("stale") for a
    token that is not the one. Web lookups switched off since the ask (`switches`, read now on `w`): nothing is sent, the
    lookup fails `off` and its question goes, {status: refused, reason: off, lookup, say: [SAID off]}. Only two callers:
    `aloud.assist._answer` and the page's confirm route."""
    from . import review_mcp
    from .aloud import session as S
    from .db import begin_write
    if how not in ("said", "tap"):
        raise ValueError("how is said or tap")
    begin_write(w)
    r = _row(w, lookup_id)
    if r is None or r["state"] != "asking":
        raise Stale("not_asking")
    age = _age_s(r["asked_at"])
    if age is None or not -review_mcp.CLOCK_SLACK_S <= age < ASK_S:
        raise Stale("not_asking")
    if not switches(w, cfg)[0]:
        return _off(w, lookup_id)
    if question is None:
        if not review_mcp._confirm_take(w, token, "lookup", store=S.CONFIRM_KEY, lookup=lookup_id, sha=_sha(r["question"])):
            raise Stale("stale")
        text, own = r["question"], r["own_words"]
    else:
        stored = r.get("card_token_hash")
        if not (isinstance(token, str) and token and len(token) <= 200 and isinstance(stored, str) and stored
                and hmac.compare_digest(_sha(token), stored)):
            raise Stale("stale")
        text, why = check_question(question)
        if why:
            raise ValueError(why)
        own = 1
    _drop_lookup_question(w, lookup_id)
    at = _now_iso()
    n = w.execute("UPDATE lookups SET state = 'queued', confirmed_by = ?, confirmed_at = ?, question = ?, qnorm = ?, own_words = ?, "
                  "card_token_hash = NULL WHERE id = ? AND state = 'asking'", (how, at, text, qnorm(text), own, lookup_id)).rowcount
    if n != 1:
        raise Stale("not_asking")
    return {"status": "sent", "lookup": lookup_id, "say": [_said("looking", q=_q(text))]}


def decline(w, *, lookup_id: int) -> None:
    """His no: state declined, the session question about it and its token gone. Inside the caller's write; no commit."""
    from .db import begin_write
    begin_write(w)
    w.execute("UPDATE lookups SET state = 'declined', ended_at = ? WHERE id = ? AND state = 'asking'", (_now_iso(), lookup_id))
    _drop_lookup_question(w, lookup_id)


def edit_token(w, *, lookup_id: int) -> str:
    """A fresh token for a question he edits on the card (Planner's call 6): its SHA-256 on the row (a second call replaces
    it), good once and only while the lookup is asking (ASK_S). Stale("not_asking") otherwise. Inside the caller's write;
    no commit. The caller hands it only to the page that holds the session."""
    from .db import begin_write
    begin_write(w)
    r = _row(w, lookup_id)
    age = _age_s(r["asked_at"]) if r is not None else None
    if r is None or r["state"] != "asking" or age is None or age >= ASK_S:
        raise Stale("not_asking")
    tok = secrets.token_urlsafe(24)
    w.execute("UPDATE lookups SET card_token_hash = ? WHERE id = ?", (_sha(tok), lookup_id))
    return tok


def lost_at_start(conn) -> int:
    """At the API's start nothing of an earlier run goes on: every asking, queued or running lookup is `lost` and a lookup's
    egress row with no outcome is ok 0. Inside the caller's write (begun here); the caller commits. The number lost."""
    from .db import begin_write
    begin_write(conn)
    marks = ",".join("?" * len(LIVE))
    n = conn.execute(f"UPDATE lookups SET state = 'lost', error = 'lost', ended_at = ? WHERE state IN ({marks})", (_now_iso(), *LIVE)).rowcount
    conn.execute("UPDATE egress SET ok = 0 WHERE kind = 'lookup' AND ok IS NULL")
    return n


def _public_said(r: dict) -> list[str]:
    st = r["state"]
    if st == "asking":
        return [_said("ask", q=_q(r["question"]))]
    if st in ("queued", "running"):
        return [_said("looking", q=_q(r["question"]))]
    if st == "declined":
        return [_said("declined")]
    if st == "failed" and r.get("error") != "cancelled":
        return [_said(FAILED_SAID.get(r.get("error"), "failed"))]
    return []


def public(conn, lookup_id) -> dict | None:
    """What of a lookup leaves the server: {id, state, question, task: {id, name} | null, card_id, error, at_once, said,
    from_others}. `at_once`: its card was made within SAY_AT_ONCE_S of its confirmation (the voice says it at once at a gap).
    `said`: the server's sentences for its state. `from_others` ["question"] unless every word was his own. Never a token,
    a hash, the run's folder or its events. Reads only; None for no such lookup."""
    r = _row(conn, lookup_id)
    if r is None:
        return None
    task = None
    if r["task_id"] is not None:
        t = conn.execute("SELECT id, name FROM tasks WHERE id = ?", (r["task_id"],)).fetchone()
        task = {"id": t[0], "name": t[1]} if t is not None else None
    at_once = False
    if r["card_id"] is not None and r["confirmed_at"]:
        c = conn.execute("SELECT made_at FROM cards WHERE id = ?", (r["card_id"],)).fetchone()
        if c is not None:
            try:
                made = datetime.fromisoformat(str(c[0]).replace("Z", "+00:00"))
                conf = datetime.fromisoformat(str(r["confirmed_at"]).replace("Z", "+00:00"))
                at_once = 0 <= (made - conf).total_seconds() <= SAY_AT_ONCE_S
            except ValueError:
                at_once = False
    return {"id": r["id"], "state": r["state"], "question": r["question"], "task": task, "card_id": r["card_id"],
            "error": r["error"], "at_once": at_once, "said": _public_said(r), "from_others": [] if r["own_words"] else ["question"]}


def newest(conn, session_id) -> dict | None:
    """{id, state} of the session's newest lookup, or None. Reads only."""
    r = conn.execute("SELECT id, state FROM lookups WHERE session_id = ? ORDER BY id DESC LIMIT 1", (session_id,)).fetchone()
    return {"id": r[0], "state": r[1]} if r is not None else None


def error_of(res) -> str:
    """A reader run's failure as a fixed key (ERRORS): refused (the start check or the watchdog), timeout, budget, no_claude (no
    program, or signed out), else no_answer. The exact reason stays in the `runs` row."""
    from .claude import runner
    err = str(getattr(res, "error", None) or "")
    if runner.unavailable(res) is not None:
        return "no_claude"
    if err.startswith("refused"):
        return "refused"
    if err.startswith("timeout"):
        return "timeout"
    if err.startswith("budget"):
        return "budget"
    return "no_answer"


# === findings in the voice, and notes from findings (Task 4; design §5.11, §6.1 B6, B7, §6.2 W9; Planner's calls 11 to 14) ===
# A finding reaches his ear only from its stored fields: the server's head (naming the LOOKUP's task, read from the database),
# then each claim inside “…” after its host (`finding_sentences`), marked as others' words by the caller; the model gets the
# same fixed fields as marked data (`card_for_model`), never a path, a url or a page's prose. The ONE thing ever built from a
# finding is Python's note (`note_text`), staged as `add_note` in the tray under `<task>:note-f<card id>` and applied only by his
# Apply. "Add that to the task" means the lookup's task (the task in focus when he ASKED); "add it to this one" the focus now.

NOTE_TARGETS = ("asked", "focus", "task")              # task: a task the page names (origin page only)
NOTE_ORIGINS = ("said", "assistant", "page")
MODEL_FIELDS = ("claim", "host", "date", "confidence", "disagree", "basis")    # what the model is handed of a finding: never path


def finding(conn, card_id) -> dict | None:
    """The finding card `card_id` (`cards.get`, its body cut back to the allowlist), or None for no such card or another
    kind. Reads only."""
    from . import cards
    c = cards.get(conn, card_id) if type(card_id) is int else None
    return c if c is not None and c["kind"] == "finding" else None


def _task_row(conn, task_id) -> dict | None:
    from .db import get_task
    return get_task(conn, task_id) if type(task_id) is int else None


def _say_name(t: dict | None) -> str:
    """A task's name as the view words say it (said marks out), or the words for a task with no name."""
    return spoken._task_name(t or {}, {})


def say_card(conn, cfg: dict, card: dict, *, hint: bool) -> list[str]:
    """What the voice says when a finding is said at a gap or read by "what's waiting": "Your lookup about {name} is back."
    (the lookup's task, its name read from the database; "Your lookup is back." with none), at most SAID_FINDINGS findings
    each said with its host and its claim inside “…”, "And {n} more on the screen.", the hint when `hint`; "The lookup found
    nothing it could say." when the reader did not answer or nothing was kept. Built from the stored fields only, every
    sentence through `review_mcp.speakable`; the caller marks it as others' words."""
    from . import cards
    from .review_mcp import speakable
    c = card if isinstance(card, dict) else {}
    body = cards.finding_body(c.get("body"))
    t = _task_row(conn, c.get("task_id"))
    name = t.get("name") if t else None
    if not body["answered"] or not body["findings"]:
        head = SAID["back_task"].format(name=spoken._pauses(prompts.one_line(name))) if name else SAID["back"]
        return [speakable(head), speakable(SAID["nothing"])]
    return finding_sentences(body["findings"], task_name=name, hint=hint, more=0)


def card_for_model(conn, card_id) -> dict | None:
    """A finding as the model's message carries it (marked data): {id: "c:<id>", kind: "finding", heard, about: "t:<id>" of
    the lookup's task | None, findings: [{claim, host, date, confidence, disagree, basis}]}; never its path, a url, the page's
    prose or the question. None for no finding."""
    c = finding(conn, card_id)
    if c is None:
        return None
    return {"id": f"c:{c['id']}", "kind": "finding", "heard": c.get("heard_at") is not None,
            "about": f"t:{c['task_id']}" if type(c.get("task_id")) is int else None,
            "findings": [{k: f[k] for k in MODEL_FIELDS} for f in c["body"]["findings"]]}


def note_key(task_id: int, card_id: int) -> str:
    """Where a note from a finding sits in the tray: `<task>:note-f<card>` (staging it again replaces it)."""
    return f"{int(task_id)}:note-f{int(card_id)}"


def _note_change(card: dict, task_id: int, today) -> dict:
    """The one change ever built from a card: `add_note` on `task_id`, its text Python's (`note_text`: "Looked up {day}:
    {claim} ({host})." per finding kept, the day as a date, at most NOTE_MAX characters, a claim never cut)."""
    day = today.isoformat() if isinstance(today, date) else str(today)
    return {"task_id": int(task_id), "op": "add_note", "fields": {"text": note_text(day, card["body"]["findings"])}}


def note_words(conn, card: dict, task_id: int) -> str:
    """"Note staged on {name}. Looked up today, from {host}." (the task's name read from the database, the first finding's
    host said as words)."""
    fs = card["body"]["findings"]
    return _said("note_staged", name=_say_name(_task_row(conn, task_id)), host=say_host(fs[0]["host"]) if fs else "the web")


def _note_refused(why: str, say_key: str | None = None) -> dict:
    return {"status": "refused", "reason": why, "task_id": None, "key": None, "say": [_said(say_key or why)]}


def _put_note(w, card: dict, task_id: int, change: dict, origin: str) -> str:
    from . import review_decide, tray
    key = note_key(task_id, card["id"])
    tray.write(w, [{"put": key, "entry": dict(change, label=review_decide.change_words(change))}], origin)
    return key


def _note_open(w, card, task_id) -> tuple[dict | None, dict | None]:
    """(the change, None) when a note can be built for `task_id`, else (None, the refusal)."""
    t = _task_row(w, task_id)
    if t is None or t.get("status") != "open":
        return None, _note_refused("not_open", "note_closed")
    return t, None


def stage_note(w, cfg: dict, today, *, session_id: int, card_id: int, target: str, origin: str, task_id: int | None = None,
               seq: int | None = None, store: bool = False) -> dict:
    """A note from the finding `card_id`, inside the caller's write (begun here when none is open; no commit). `target`:
    asked, the LOOKUP's task (`card.task_id`; none: `note_no_task`); focus, the focus now (`focus.task_id`; none:
    `note_no_focus`); task, `task_id` (the page only). Staged at once (`add_note` in the tray under `note_key`, origin
    `origin`, said "Note staged on …") when the page asked (a tap is his word) or the task counts as READ OUT (Planner's call
    13): for asked, the card is the session's card just said (`cards.last_named`) and its announcement was heard to the end
    (`heard_at`); for focus, `focus.read_out`. Otherwise nothing is staged: the task's line and the question "Add the finding
    to {name} as a note? Yes or no." (kind `note`, a single-use token under `session.CONFIRM_KEY` bound to the card, the task
    and the note's SHA-256), stored on the session row when `store` (the model's path) or handed back as `question` for the
    turn to store (the fast path). Answers {status: staged | asking | refused, task_id, key, say, reason?, question?,
    others?}; never any op but `add_note`, never an evidence row."""
    from . import cards, review_mcp, views
    from .aloud import focus, session as S
    from .db import begin_write
    if target not in NOTE_TARGETS or origin not in NOTE_ORIGINS or (target == "task" and origin != "page"):
        raise ValueError("a note's target is asked or focus, or a task the page names")
    begin_write(w)
    card = finding(w, card_id)
    if card is None or card["state"] == "discarded":
        return _note_refused("gone", "note_gone")
    if target == "asked":
        tid = card.get("task_id") if type(card.get("task_id")) is int else None
        if tid is None:
            return _note_refused("note_no_task")
    elif target == "focus":
        tid = focus.task_id(w, cfg, today, session_id)
        if tid is None:
            return _note_refused("note_no_focus")
    else:
        tid = task_id if type(task_id) is int else None
        if tid is None:
            return _note_refused("not_open", "note_closed")
    t, no = _note_open(w, card, tid)
    if no is not None:
        return no
    change = _note_change(card, tid, today)
    if not change["fields"]["text"]:
        return _note_refused("nothing")
    if origin == "page":
        read = True
    elif target == "asked":
        read = cards.last_named(w, session_id) == card["id"] and card.get("heard_at") is not None
    else:
        read = focus.read_out(w, cfg, today, session_id, tid)
    if read:
        key = _put_note(w, card, tid, change, origin)
        return {"status": "staged", "task_id": tid, "key": key, "say": [note_words(w, card, tid)]}
    line = views.say_task(w, cfg, tid, today=today)
    token = review_mcp._confirm_ask(w, "note", store=S.CONFIRM_KEY, card=card["id"], task=tid, sha=_sha(change["fields"]["text"]))
    ask = _said("note_ask", name=_say_name(t))
    q = {"kind": "note", "card": card["id"], "task": tid, "target": target, "token": token, "ask": ask, "from_others": ["names"]}
    if seq is not None:
        q["seq"] = int(seq)
    if store:                                    # the session's one question (the token row held one question's: it is replaced)
        q["at"] = _now_iso()
        w.execute("UPDATE aloud_sessions SET question_json = ? WHERE id = ? AND ended_at IS NULL", (json.dumps(q), session_id))
    return {"status": "asking", "task_id": tid, "key": None, "say": [x for x in (line["say"], ask) if x], "question": q,
            "others": bool(line["from_others"])}


def note_yes(w, cfg: dict, today, *, session_id: int, q: dict, origin: str) -> dict:
    """His plain yes to a note asked of him (`stage_note`'s question, kind `note`), inside the caller's write: the token
    must be the question's own (`review_mcp._confirm_take` under `session.CONFIRM_KEY`, bound to the card, the task and the
    note's SHA-256 as built NOW: a finding that changed since is not the one he said yes to), taken once; then the note
    staged as `stage_note` stages it. Stale("stale") for a token that is not the one; a refusal as `stage_note`'s."""
    from . import review_mcp
    from .aloud import session as S
    from .db import begin_write
    if origin not in NOTE_ORIGINS:
        raise ValueError("unknown origin")
    begin_write(w)
    card = finding(w, q.get("card"))
    if card is None or card["state"] == "discarded":
        return _note_refused("gone", "note_gone")
    tid = q.get("task") if type(q.get("task")) is int else None
    t, no = _note_open(w, card, tid)
    if no is not None:
        return no
    change = _note_change(card, tid, today)
    if not review_mcp._confirm_take(w, q.get("token"), "note", store=S.CONFIRM_KEY, card=card["id"], task=tid,
                                    sha=_sha(change["fields"]["text"])):
        raise Stale("stale")
    if not change["fields"]["text"]:
        return _note_refused("nothing")
    key = _put_note(w, card, tid, change, origin)
    return {"status": "staged", "task_id": tid, "key": key, "say": [note_words(w, card, tid)]}


def counted_usd(row, per: float) -> float:
    """What one `lookup` row of `runs` counts against the lookups' money bounds (`Lookups.bounds`' day, the terminal
    command's `--ceiling`; the whole-stage review's H1): the cost it reported when it reported one; a reader that ran and ended
    with no report (timed out, killed by the watchdog, stopped, shut down: no envelope, so its tokens are NULL and its cost 0)
    counts `per`, the lookup budget it could have spent (the row does not keep the budget it was given, so the caller passes the
    configured `claude.budgets_usd.lookup`); a row with `claude` 0 (no reader process ran) counts nothing. This figure is for
    the bounds only and is never shown as a cost: Usage shows such a row as an unknown cost (+)."""
    cost = row["cost_usd"]
    try:
        cost = float(cost) if cost is not None else None
    except (TypeError, ValueError):
        cost = None
    if cost is not None and cost > 0:
        return cost
    if row["claude"] == 0:
        return 0.0
    if row["input_tokens"] is not None:
        return cost or 0.0                               # an envelope came and reported this cost
    return float(per)


def counted_runs_usd(c, per: float, where: str, args: tuple) -> float:
    """The sum of `counted_usd` over the `lookup` rows of `runs` that `where` (SQL on `runs`, with `args`) picks."""
    cur = c.execute(f"SELECT cost_usd, claude, input_tokens FROM runs WHERE kind = 'lookup' AND {where}", args)
    return sum(counted_usd({"cost_usd": r[0], "claude": r[1], "input_tokens": r[2]}, per) for r in cur.fetchall())


def _file_num(cfg: dict, key: str, default, kind):
    v = C.get(cfg, key, default)
    try:
        v = kind(v)
    except (TypeError, ValueError):
        return default
    return v if not isinstance(v, bool) and v > 0 else default


class Lookups:
    """The lookup worker (`app.state.lookups`; the terminal command's with --lookups). A thread of its own, started by `wake`
    and ended when it has nothing queued or running (or by `stop`): each pass lapses old questions, then while fewer than
    MAX_RUNNING readers run takes the oldest queued lookup. Over the hourly or daily bound it is failed `over_cap` and no
    reader starts. Else ONE write marks it running and writes its `egress` row (kind lookup), committed BEFORE the reader
    starts; a write that fails starts nothing. Each reader runs on a thread of its own, on connections of its own, never
    under the API's commit_lock nor inside a write: `reader.run` bounded by `claude.timeouts_s.lookup` and a budget of
    min(the lookup budget, what the day has left), its run folder outside the repository (a fresh empty temporary folder,
    removed after). What came back becomes a `finding` card only through `clean_findings` (the run's own fetched hosts); a
    refused, killed or failed run makes no card. One `runs` row (kind `lookup`, its usage, the exact error), the lookup's
    run id, counts, cost, end and state (done | failed with its key), and the egress row's outcome, in one write."""

    def __init__(self, db, cfg_fn, *, popen_=None, resolve=None, now=None, killpg_=None, run_root=None, poll_s: float | None = None):
        self.db, self.cfg_fn = str(db), cfg_fn
        self.popen_, self.resolve = popen_, resolve
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.killpg_ = killpg_ or os.killpg
        self.run_root = None if run_root is None else str(run_root)
        self.poll_s = POLL_S if poll_s is None else float(poll_s)
        self._cv = threading.Condition()
        self._thread: threading.Thread | None = None
        self._stopping = False
        self._woken = False
        self._running: dict[int, dict] = {}
        _WORKERS.add(self)

    # --- the loop -----------------------------------------------------------------------------------------------------
    def wake(self) -> None:
        """Look now (a lookup was queued); the thread starts when none runs. Nothing after `stop`."""
        with self._cv:
            if self._stopping:
                return
            self._woken = True
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._loop, daemon=True, name="lookups")
                self._thread.start()
            self._cv.notify_all()

    def _loop(self) -> None:
        while True:
            with self._cv:
                if self._stopping:
                    return
                self._woken = False
            try:
                more = self._pass()
            except Exception as e:                       # noqa: BLE001: a failed pass is said and the worker goes on
                print(f"factotum: a lookup pass failed: {type(e).__name__}", file=sys.stderr)
                more = True
            with self._cv:
                if self._stopping:
                    return
                if not more and not self._running and not self._woken:
                    self._thread = None
                    return
                if not self._woken:
                    self._cv.wait(self.poll_s)

    def _conn(self):
        from .db import connect
        return connect(self.db)

    def _pass(self) -> bool:
        """One look: lapse, then start what may start. Whether anything is still queued or running."""
        c = self._conn()
        try:
            try:
                lapse(c, now=self.now())
                c.commit()
            except Exception:
                c.rollback()
                raise
            while True:
                with self._cv:
                    if self._stopping or len(self._running) >= MAX_RUNNING:
                        break
                    busy = list(self._running)
                skip = f" AND id NOT IN ({','.join('?' * len(busy))})" if busy else ""     # never `NOT IN (NULL)`: that matches nothing
                cur = c.execute(f"SELECT * FROM lookups WHERE state = 'queued'{skip} ORDER BY id LIMIT 1", busy)
                r = cur.fetchone()
                if r is None:
                    break
                self._take(c, dict(zip([x[0] for x in cur.description], r)))
            q = c.execute("SELECT 1 FROM lookups WHERE state = 'queued' LIMIT 1").fetchone() is not None
            with self._cv:
                return q or bool(self._running)
        finally:
            c.close()

    # --- the bounds ---------------------------------------------------------------------------------------------------
    def bounds(self, c, cfg: dict) -> tuple[float | None, str | None]:
        """(the budget a reader may have now, None) or (None, "over_cap"): the hour's lookups that were sent against
        `assistant.lookups.hourly_cap`, the owner's day's `lookup` runs plus the budget of each one running against
        `assistant.lookups.daily_usd`; a budget under LOOKUP_MIN_USD is over the cap too. A run that reported no cost counts
        the lookup budget (`counted_usd`). A lookup budget set to zero or less (the terminal command's `--ceiling` reached) is
        over the cap, never the default."""
        from . import definitions
        now = self.now()
        now = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
        cap = _file_num(cfg, "assistant.lookups.hourly_cap", HOURLY_CAP, int)
        daily = _file_num(cfg, "assistant.lookups.daily_usd", DAILY_USD, float)
        per = _file_num(cfg, "claude.budgets_usd.lookup", 0.15, float)
        set_per = C.get(cfg, "claude.budgets_usd.lookup", 0.15)
        if type(set_per) in (int, float) and set_per <= 0:
            return None, "over_cap"
        sent = c.execute("SELECT COUNT(*) FROM lookups WHERE started_at IS NOT NULL AND started_at >= ?",
                         (_now_iso(now - timedelta(hours=1)),)).fetchone()[0]
        if sent >= cap:
            return None, "over_cap"
        zone = definitions.owner_zone(cfg) or timezone.utc
        start = datetime.combine(definitions.today(cfg), dtime(0), tzinfo=zone)
        spent = counted_runs_usd(c, per, "started_at >= ?", (_now_iso(start),))
        running = c.execute("SELECT COUNT(*) FROM lookups WHERE state = 'running'").fetchone()[0]
        left = min(per, daily - float(spent or 0) - running * per)
        if left < LOOKUP_MIN_USD:
            return None, "over_cap"
        return round(left, 4), None

    # --- one lookup ---------------------------------------------------------------------------------------------------
    def _fail(self, c, lookup_id: int, error: str) -> None:
        from .db import begin_write
        try:
            begin_write(c)
            c.execute("UPDATE lookups SET state = 'failed', error = ?, ended_at = ? WHERE id = ? AND state IN ('queued', 'running')",
                      (error, _now_iso(), lookup_id))
            c.commit()
        except Exception as e:                           # noqa: BLE001
            print(f"factotum: lookup {lookup_id} could not be marked failed: {type(e).__name__}", file=sys.stderr)
            c.rollback()

    def _take(self, c, row: dict) -> None:
        """Start one queued lookup: the bounds, then the write that marks it running WITH its egress row; then its thread."""
        from . import egress
        from .db import begin_write
        cfg = self.cfg_fn()
        on, fetch_now = switches(c, cfg)                # read now: an untick after the ask or the queue is his say
        if not on:
            self._fail(c, row["id"], "off")
            return
        budget, why = self.bounds(c, cfg)
        if why is not None:
            self._fail(c, row["id"], why)
            return
        fetch = bool(row["fetch"]) and fetch_now
        row = dict(row, fetch=1 if fetch else 0)        # what the reader may do is what leaves now, never more than asked
        try:
            begin_write(c)
            if c.execute("UPDATE lookups SET state = 'running', started_at = ? WHERE id = ? AND state = 'queued'",
                         (_now_iso(), row["id"])).rowcount != 1:
                c.rollback()
                return
            eid = egress.write(c, kind="lookup", dest="web search and pages" if fetch else "web search", what=row["question"],
                               confirmed_by=row["confirmed_by"] if row["confirmed_by"] in CONFIRMED else "own_words",
                               session_id=row["session_id"], ref=f"l:{row['id']}")
            c.commit()
        except Exception as e:                           # noqa: BLE001: nothing was sent; the lookup fails, said
            c.rollback()
            print(f"factotum: lookup {row['id']} was not started (what leaves could not be recorded): {type(e).__name__}", file=sys.stderr)
            self._fail(c, row["id"], "refused")
            return
        slot = {"thread": None, "proc": None, "cancelled": False}
        with self._cv:
            self._running[row["id"]] = slot
        t = threading.Thread(target=self._run, args=(row, eid, budget, cfg, slot), daemon=True, name=f"lookup-{row['id']}")
        slot["thread"] = t
        t.start()

    def _popen(self, slot: dict):
        def popen(cmd, **kw):
            with self._cv:
                if slot["cancelled"] or self._stopping:
                    raise OSError("the lookup was cancelled")
            p = (self.popen_ or _reader.POPEN)(cmd, **kw)
            with self._cv:
                slot["proc"] = p
                gone = slot["cancelled"] or self._stopping
            if gone:
                self._kill(p)
            return p
        return popen

    def _kill(self, p) -> None:
        try:
            self.killpg_(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                p.kill()
            except Exception:                            # noqa: BLE001
                pass

    def _run(self, row: dict, eid: int, budget: float, cfg: dict, slot: dict) -> None:
        from . import cards, definitions, egress
        from .claude import runner
        from .db import begin_write, log_run
        lid, fetch = row["id"], bool(row["fetch"])
        res, events, err, findings, dropped, answered, reasons = None, [], None, [], 0, False, {}
        t0 = time.monotonic()
        run_dir = None
        try:
            run_dir = Path(tempfile.mkdtemp(prefix=f"factotum-lookup-{lid}-", dir=self.run_root))
            today = definitions.today(cfg)
            res, events = _reader.run(cfg, prompt(row["question"], today, fetch), run_dir=run_dir,
                                      model=str(C.value(cfg, "claude.lookup.model")), budget_usd=budget, fetch=fetch,
                                      timeout_s=int(C.get(cfg, "claude.timeouts_s.lookup", runner.TIMEOUTS_S["lookup"])),
                                      check=reader_check(_reader.tools_for(fetch), resolve=self.resolve), popen_=self._popen(slot),
                                      killpg_=self.killpg_)
        except Exception as e:                           # noqa: BLE001: a crashed reader is this lookup's failure, not the worker's
            print(f"factotum: lookup {lid}'s reader failed: {type(e).__name__}", file=sys.stderr)
            err = "no_answer"
        finally:
            if run_dir is not None:
                shutil.rmtree(run_dir, ignore_errors=True)
        with self._cv:
            cancelled = slot["cancelled"] or self._stopping
        if cancelled:
            err = "cancelled"
        elif err is None and (res is None or not res.ok):
            err = error_of(res)
        elif err is None:
            try:
                findings, dropped = clean_findings(res.data, events, resolve=self.resolve, fetched_hosts=res.fetched_hosts, reasons=reasons)
                answered = bool(res.data.get("answered"))
            except ValueError:
                err = "no_answer"
        try:
            searches, fetches = counts(events, res.envelope if res is not None else None)
        except Exception as e:                           # noqa: BLE001: a count that cannot be read is 0, never a slot kept
            print(f"factotum: lookup {lid}'s counts could not be read: {type(e).__name__}", file=sys.stderr)
            searches, fetches = 0, 0
        try:
            c = self._conn()
        except Exception as e:                           # noqa: BLE001
            print(f"factotum: lookup {lid} could not be recorded: {type(e).__name__}", file=sys.stderr)
            with self._cv:
                self._running.pop(lid, None)
                self._cv.notify_all()
            return
        try:
            begin_write(c)
            ms = int(res.duration_ms) if res is not None and res.duration_ms else int((time.monotonic() - t0) * 1000)
            run_error = None if err is None else (str(res.error) if res is not None and res.error else err)[:300]
            run_id = log_run(c, "lookup", ms, ok=err is None, error=run_error, cost_usd=float(res.cost_usd or 0) if res is not None else 0.0,
                             usage=res.usage if res is not None else None, session=str(row["session_id"]) if row["session_id"] is not None else None,
                             claude=res is not None and runner.unavailable(res) != "missing" and res.usage is not None,
                             summary=f"lookup {lid}: " + (f"{len(findings)} kept, {dropped} dropped" + (f" ({drop_words(reasons)})" if drop_words(reasons) else "")
                                                          if err is None else err))
            card_id = None
            if err is None:
                card_id = cards.make(c, "finding", title=row["question"], body={"question": row["question"], "findings": findings,
                                     "answered": answered, "dropped": dropped}, made_by="reader", cfg=cfg,
                                     session_id=row["session_id"], turn_seq=row["turn_seq"], task_id=row["task_id"], lookup_id=lid)
            c.execute("UPDATE lookups SET run_id = ?, searches = ?, fetches = ?, cost_usd = ?, ended_at = ?, state = ?, error = ?, card_id = ? "
                      "WHERE id = ?", (run_id, searches, fetches, float(res.cost_usd or 0) if res is not None else 0.0, _now_iso(),
                                       "done" if err is None else "failed", err, card_id, lid))
            egress.done(c, eid, err is None)
            c.commit()
        except Exception as e:                           # noqa: BLE001
            c.rollback()
            print(f"factotum: lookup {lid} could not be recorded: {type(e).__name__}", file=sys.stderr)
            self._fail(c, lid, "no_answer")
        finally:
            c.close()
            with self._cv:
                self._running.pop(lid, None)
                self._cv.notify_all()

    # --- from outside -------------------------------------------------------------------------------------------------
    def cancel(self, lookup_id: int, wait_s: float = 5.0) -> bool:
        """Stop a lookup he asked for: a running reader's group killed (its lookup then fails `cancelled`, no card), a queued
        one failed `cancelled` at once. Whether there was one to stop."""
        with self._cv:
            slot = self._running.get(lookup_id)
            if slot is not None:
                slot["cancelled"] = True
                p = slot["proc"]
        if slot is not None:
            if p is not None:
                self._kill(p)
            t = slot["thread"]
            if t is not None and t is not threading.current_thread():
                t.join(wait_s)
            return True
        from .db import begin_write
        c = self._conn()
        try:
            begin_write(c)
            n = c.execute("UPDATE lookups SET state = 'failed', error = 'cancelled', ended_at = ? WHERE id = ? AND state = 'queued'",
                          (_now_iso(), lookup_id)).rowcount
            c.commit()
            return n == 1
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()

    def running(self) -> list[int]:
        with self._cv:
            return list(self._running)

    def stop(self, wait_s: float = 5) -> None:
        """No more lookups start; every running reader's group is killed and its lookup fails `cancelled`; the threads are
        joined (bounded)."""
        with self._cv:
            self._stopping = True
            slots = list(self._running.values())
            th = self._thread
            self._cv.notify_all()
        for s in slots:
            s["cancelled"] = True
            if s["proc"] is not None:
                self._kill(s["proc"])
        end = time.monotonic() + wait_s
        for s in slots:
            t = s["thread"]
            if t is not None and t is not threading.current_thread():
                t.join(max(0.0, end - time.monotonic()))
        if th is not None and th is not threading.current_thread():
            th.join(max(0.0, end - time.monotonic()))
