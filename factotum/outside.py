"""Outside information (stage 4 of the assistant, design §5.11, §6.1 B4 to B7, §6.4): what may leave the machine as a web
lookup's question, and what may come back from a reader run as a finding.

The pure parts (this task; Task 3 adds the database parts below them): no database, no config load, no network but the
injected resolver of `public_url`.

    check_question(q) -> (cleaned, None | "not_sendable" | "too_short" | "too_long")
    qnorm(q) -> str                                    the form two questions are compared in (reuse within 30 minutes)
    own_words(question, heard) -> bool                 every word of the question is one he said in this turn
    public_url(u, *, resolve=None) -> bool             factotum/urlcheck.py's, the one home of the address check
    reader_check(expected, *, resolve=None)            a stateful check for `reader.run`: ev -> reason | None
    clean_findings(data, events, *, resolve=None, fetched_hosts=None) -> (findings, dropped)
    counts(events, result_env) -> (searches, fetches)
    note_text(day, findings) -> str                    the note Python alone builds from a finding
    finding_sentences(findings, *, task_name, hint, more) -> [sentences]
    prompt(question, today, fetch) -> str              prompts/lookup.md filled in one pass

Text a web page wrote is read through bounded patterns only, and only after it was found short enough: a claim over
CLAIM_CHARS is dropped before any pattern sees it.
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import date
from urllib.parse import urlsplit

from . import prompts, spoken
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
MAX_FINDINGS, SAID_FINDINGS, CLAIM_WORDS, CLAIM_CHARS, PATH_MAX, NOTE_MAX = 3, 2, 30, 240, 120, 600
SAY_AT_ONCE_S = 8
ERRORS = ("over_cap", "no_answer", "refused", "timeout", "budget", "no_claude", "cancelled", "lost", "off")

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
    if not isinstance(raw, str) or len(raw) > CLAIM_CHARS * 2:
        return None
    c = prompts.one_line(raw)
    if not c or len(c) > CLAIM_CHARS or len(c.split()) > CLAIM_WORDS or _bad_char(c):
        return None
    kept = [s for s in _SENTENCE.split(c) if s and not (_FIRST_PERSON.search(s) or _US.search(s))]
    c = " ".join(kept).strip()
    if not c or not re.search(r"[A-Za-z0-9]", c):
        return None
    if (IMPERATIVE_RE.search(c) or _URL_C.search(c) or _DOMAIN.search(c) or _EMAIL_C.search(c) or _HTML.search(c)
            or _PHONE.search(_ISO_DAY.sub("day", c)) or spoken.FORBIDDEN.search(c)):
        return None
    return c


def _day(v) -> str | None:
    if isinstance(v, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", v):
        try:
            return date.fromisoformat(v).isoformat()
        except ValueError:
            return None
    return None


def clean_findings(data, events, *, resolve=None, fetched_hosts=None) -> tuple[list[dict], int]:
    """A reader's reply → (at most MAX_FINDINGS findings `{claim, host, path, date, confidence, disagree, basis}`, how many
    were dropped). The reply must be exactly `{"findings": [...], "answered": bool}` else ValueError("no_answer"). A finding
    is dropped, never mended, when it is not exactly the five known keys with a claim and a url, its claim fails `_claim`,
    its url fails `public_url`, or its url is neither an address this run fetched without error (basis `fetched`) nor a
    link of this run's search results (basis `search`, confidence at most medium). A `fetched` finding is kept only when its
    host is in `fetched_hosts`, the record of what the run fetched (`reader.ReaderResult.fetched_hosts`: the stream's
    WebFetch calls and the hook's log); no record (None) drops every fetched finding. A `search` finding does not depend on
    that record or on the hook: its url must be exactly a link of this run's own WebSearch results and pass `public_url`."""
    if not isinstance(data, dict) or set(data) != {"findings", "answered"} or not isinstance(data["findings"], list) \
            or type(data["answered"]) is not bool:
        raise ValueError("no_answer")
    items = data["findings"]
    fetched, links = sources_of(events)
    allowed = frozenset(str(h).lower().rstrip(".") for h in (fetched_hosts or ()))     # None or empty: no fetched finding is kept
    out: list[dict] = []
    for f in items[:SEEN_MAX]:
        if len(out) >= MAX_FINDINGS:
            break
        if not isinstance(f, dict) or not set(f) <= FINDING_KEYS or "claim" not in f or "url" not in f:
            continue
        claim = _claim(f.get("claim"))
        url = f.get("url")
        if claim is None or not isinstance(url, str) or len(url) > URL_MAX or not public_url(url, resolve=resolve):
            continue
        nu = _norm_url(url)
        basis = "fetched" if nu in fetched else "search" if nu in links else None
        if basis is None:
            continue
        p = urlsplit(url)
        host = (p.hostname or "").rstrip(".")
        if basis == "fetched" and host.lower() not in allowed:
            continue
        dis = f.get("others_disagree", False)
        if dis is None:
            dis = False
        if type(dis) is not bool:
            continue
        conf = f.get("confidence") if f.get("confidence") in ("high", "medium", "low") else "low"
        if basis == "search" and conf == "high":
            conf = "medium"
        out.append({"claim": claim, "host": host[4:] if host.startswith("www.") else host, "path": (p.path or "/")[:PATH_MAX],
                    "date": _day(f.get("date")), "confidence": conf, "disagree": dis, "basis": basis})
    return out, len(items) - len(out)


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
