"""Highlights (task stats 2, design §12): one sentence about finished work in a project the owner shows BY NAME, drafted by one
small Claude run with no tools, flagged by Python, and shown nowhere until HE approves its words for each audience.

What the run is shown (`prompt_input`): the anchor project's public (or resume) name and description, the anchor's name, the
month it was reached, its kinds of work and skills (their public names), and, for a goal, each step whose OWN project is
`detail` for every audience the draft is for. The anchor's `outcome` only when the owner wrote it (the newest live change of
it is by a batch `definitions.owner_batch` calls his and not via a model, and its source is not `chat`). Never `context`,
people, evidence, mail or a recording. Every value is one JSON string on its line, the prompt filled in one pass.

What is stored (`highlights`): `draft` is the model's words and `flags_json` Python's flags; `text` is written ONLY by `approve`,
from the words the owner's page sent, with each flagged word ticked. A reply of any other shape, or of more than one sentence
or 30 words, writes no draft: the row is `discarded` with `{"error": code}` and is drafted again only by a tap.

What bounds the spend (`job`, the scheduler's; never the API): the switch, a project `detail` for some audience, Claude
available today, HOURLY_CAP runs an hour, DAY_FAILURES failed runs or DAY_USD of `highlight` runs in his day (taps included;
a timeout or budget stop with no cost counts at the run's budget). One run per call. The worst day is DAY_USD plus one run's
budget: $0.60.

    audiences(cfg, project) -> tuple                     the audiences the project is detail for (with its label)
    prompt_input(conn, cfg, task_id) -> dict | None      the run's one JSON value; None: no detail audience
    shape_ok(text) -> bool                               one sentence of at most MAX_WORDS words
    flags(conn, cfg, text, task_id) -> [{code, word}]    Python's flags, before he sees a draft and on every edited text
    draft(conn, cfg, task_id, ...) -> dict               one run now (the command); dry: only its `runs` row
    due / job(conn, cfg, now, runner=None)               the scheduler's: one run per call, every write committed
    request / request_reached                            the taps: queued rows (Refused: 409 with WORDS)
    approve / discard / withdraw                         the owner's taps; `approve` has ONE caller, its route
    listing(conn, cfg) / of_task(conn, cfg, task_id)     what the page reads
"""
from __future__ import annotations

import json
import re
import secrets
import time
import unicodedata
from datetime import date, datetime, timedelta, timezone

from . import batches, config as C, definitions, tags, visibility as V
from . import prompts as P
from .db import get_settings, log_run, now_iso, set_setting
from .ripple import _utc

KIND, JOB = "highlight", "highlights"          # runner kind / runs.kind; the scheduler job
STATES = ("queued", "draft", "approved", "withdrawn", "discarded")
DELAY_MINUTES, HOURLY_CAP, DAY_FAILURES, DAY_USD = 15, 6, 3, 0.50   # code constants (the lead's ruling 6)
EST_RUN = (0.03, 0.04)          # one draft's cost at API prices, low and high (measured 2026-11-27: $0.0339, sonnet, 7.3 s)
MAX_WORDS, NAME_CAP = 30, 120
OUTCOME_CAP, TEXT_MAX = 300, 400                 # an outcome shown to the run; an approved text in characters
SINCE_KEY, ERRORS = "state.highlights.since", ("shape", "timeout", "budget", "failed")
FLAGS = ("address", "digits", "task_number", "person", "project", "name_like", "codename", "repeats")
PROMPT = C.ROOT / "prompts" / "highlight.md"
RUNS_DIR = C.ROOT / "data" / "runs" / "highlight"
# Who closed a task when it counts as reached by itself: an owner batch (definitions.owner_batch's first half) or a sweep.
CLOSERS = definitions.OWNER_BATCHES + definitions.VIA_CLAUDE + ("canvas", "mail-evidence", "calendar")
# A counted task (§4.1): not merged into another, not a create an undo took back.
COUNTED = ("COALESCE(t.closed_by, '') NOT IN ('undo', 'merge') AND NOT EXISTS (SELECT 1 FROM relations r WHERE r.src = t.id "
           "AND r.kind = 'same_as' AND r.removed_at IS NULL)")

# Every fixed sentence this module says (the routes' refusals, the Log's lines): a forbidden-words test reads them.
WORDS = {
    "not_detail": "Highlights are drafted only for projects shown by name.",
    "not_finished": "Only finished work gets a highlight.",
    "has_one": "This task already has a highlight; discard it to draft again.",
    "rested": "Highlights rest until tomorrow: today's drafts reached their limit.",
    "no_scheduler": "This instance runs no scheduler, so nothing here can start a run.",
    "off": "Highlights are switched off in Settings → Stats.",
    "no_task": "No such task.",
    "no_row": "No such highlight.",
    "none_reached": "No reached goal of a project shown by name waits for a highlight.",
    "stale": "This highlight changed since it was shown; open it again.",
    "no_draft": "There is no draft to approve yet.",
    "not_approved": "Only an approved highlight can be withdrawn.",
    "already": "This highlight is already discarded.",
    "bad_audiences": "Name public, resume or both, among those this project is shown by name for.",
    "bad_rev": "rev is the highlight's revision number.",
    "bad_ticked": "ticked is a list of at most 60 words.",
    "bad_task": "task_id is a task's number.",
    "shape": "A highlight is one sentence of at most 30 words.",
    "flagged": "Some words are flagged: edit them out, or tick each one to keep it.",
    "hidden": "That sentence holds a name that cannot go on the public page: edit it out.",
    "hidden_resume": "That sentence holds a name that cannot go in the resume: edit it out.",     # stage 3 fix pass, item 9
    "drafted": "Task-{id}: a highlight drafted, {n} flagged",
    "failed": "Task-{id}: {code}, discarded; a tap drafts it again",
    "skipped": "Task-{id}: {why}",
    "unavailable": "highlights wait until Claude runs on this machine",
    "dry": "dry run: ",
}
SHAPE = 'the reply is not {"highlight": "<one sentence>"}'
_BREAKS = ("\n", "\r", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", " ", " ")
_END_RE = re.compile(r"[.!?…]+[\"'’”)\]]*\s+\S")            # a sentence end with more text after it
_LETTERS_RE = re.compile(r"[^\W\d_]+")
_TOKEN_RE = re.compile(r"[^\W_]+")
_LINK_RE = re.compile(r"https?://|www\.", re.I)
_TLDS = frozenset("com org net edu gov io ai co uk de us info app dev".split())
_DIGITS_RE = re.compile(r"\d{5}")
_TASK_RE = re.compile(r"task-\d+", re.I)


class Refused(ValueError):
    """A tap that cannot be done: `status` the route's answer (400 or 409; never 401 or 403), the message one of WORDS; `why`
    a code the page may branch on (only `hidden` so far: the fix pass, item 2)."""

    def __init__(self, status: int, sentence: str, flags: list | None = None, why: str | None = None):
        super().__init__(sentence)
        self.status = status
        self.flags = flags
        self.why = why


# --- who may have one -----------------------------------------------------------------------------------------------------------

def audiences(cfg, project) -> tuple[str, ...]:
    """The audiences `project` is `detail` for, with a name to show (visibility.of); () for none, no project or a bad value."""
    if not isinstance(project, str):
        return ()
    out = []
    for aud in V.AUDIENCES:
        s = V.of(cfg, aud).get(project)
        if s is not None and s.setting == "detail" and s.label:
            out.append(aud)
    return tuple(out)


_detail_for = audiences                           # for `approve` and `withdraw`, whose keyword `audiences` is the owner's list


def _any_detail(cfg) -> bool:
    return any(s.setting == "detail" and s.label for aud in V.AUDIENCES for s in V.of(cfg, aud).values())


def _on(cfg) -> bool:
    return bool(C.value(cfg, "claude.highlights.enabled"))


def _task(conn, task_id) -> dict | None:
    r = conn.execute("SELECT id, name, project, status, closed_by, completed_at, outcome FROM tasks WHERE id = ?", (int(task_id),)).fetchone()
    return dict(r) if r else None


def _finished(t: dict) -> bool:
    return t["status"] == "done" and (t["closed_by"] or "") not in ("undo", "merge")


def _row(conn, hid) -> dict | None:
    r = conn.execute("SELECT * FROM highlights WHERE id = ?", (int(hid),)).fetchone()
    return dict(r) if r else None


def _newest(conn, task_id) -> dict | None:
    r = conn.execute("SELECT * FROM highlights WHERE task_id = ? ORDER BY id DESC LIMIT 1", (int(task_id),)).fetchone()
    return dict(r) if r else None


# --- what the run is shown ------------------------------------------------------------------------------------------------------

def _shown_tags(conn, cfg, ids) -> dict[int, dict[str, list[str]]]:
    """{task id: {"types": [...], "skills": [...]}}: each live key's public name (else its name) in the effective lists."""
    names = {lst: {e.key: (e.public_name or e.name) for e in es} for lst, es in tags.lists(cfg, conn).items()}
    st = tags.state(conn, ids)
    return {tid: {"types": [names["type"][k] for k in st[tid]["type"].keys if k in names["type"]],
                  "skills": [names["skill"][k] for k in st[tid]["skill"].keys if k in names["skill"]]} for tid in st}


def _owner_outcome(conn, t: dict) -> str | None:
    """The anchor's outcome when the owner wrote it (Found in the spec 5, ruling 4), else None."""
    if not isinstance(t.get("outcome"), str) or not t["outcome"].strip():
        return None
    r = conn.execute("SELECT c.new, b.source, b.cause_json FROM changes c JOIN batches b ON b.id = c.batch_id WHERE c.task_id = ? "
                     "AND c.field = 'outcome' AND b.undone_at IS NULL ORDER BY c.id DESC LIMIT 1", (t["id"],)).fetchone()
    if r is None or r["source"] == "chat":
        return None
    try:
        cause, new = json.loads(r["cause_json"]) if r["cause_json"] else None, json.loads(r["new"]) if r["new"] else None
    except ValueError:
        return None
    if definitions.owner_batch(r["source"], cause if isinstance(cause, dict) else None) != (True, False) or new != t["outcome"]:
        return None
    return t["outcome"][:OUTCOME_CAP]


def _steps(conn, task_id) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT t.id, t.name, t.project, t.status FROM relations r JOIN tasks t ON t.id = r.src WHERE r.dst = ? AND r.kind = 'part_of' "
        f"AND r.removed_at IS NULL AND {COUNTED} ORDER BY t.id", (int(task_id),)).fetchall()]


def prompt_input(conn, cfg, task_id) -> dict | None:
    """§12's one JSON value: {"project": {"name", "description"?}, "anchor": {"name", "reached", "types", "skills", "outcome"?},
    "steps": [{"name", "finished", "types", "skills"}]}; None when the anchor's project is detail for no audience (or the task
    is gone). A step is in only when ITS project is detail for every audience of the draft."""
    t = _task(conn, task_id)
    if t is None:
        return None
    auds = audiences(cfg, t["project"])
    if not auds:
        return None
    shown = V.of(cfg, "public" if "public" in auds else auds[0])[t["project"]]
    steps = [s for s in _steps(conn, t["id"]) if set(auds) <= set(audiences(cfg, s["project"]))]
    tg = _shown_tags(conn, cfg, [t["id"]] + [s["id"] for s in steps])
    day = definitions.owner_day(t["completed_at"], cfg) if t["status"] == "done" else None
    project = {"name": shown.label}
    if shown.description:
        project["description"] = shown.description
    anchor = {"name": P.one_line(t["name"])[:NAME_CAP], "reached": day.strftime("%Y-%m") if day else None,
              "types": tg[t["id"]]["types"], "skills": tg[t["id"]]["skills"]}
    if (out := _owner_outcome(conn, t)) is not None:
        anchor["outcome"] = P.one_line(out)
    return {"project": project, "anchor": anchor,
            "steps": [{"name": P.one_line(s["name"])[:NAME_CAP], "finished": s["status"] == "done", "types": tg[s["id"]]["types"],
                       "skills": tg[s["id"]]["skills"]} for s in steps]}


def build_prompt(inp: dict) -> str:
    """`prompts/highlight.md` filled in ONE pass; the work is the input as JSON, every string one JSON string on its own line."""
    work = P.json_breaks(json.dumps(inp, ensure_ascii=False, indent=1))
    return P.fill(PROMPT.read_text(encoding="utf-8"), {"work": work})


# --- the flags --------------------------------------------------------------------------------------------------------------------

def _plain(s) -> str:
    """A text as the flags read it, the way the bundle's walk reads one (`stats_public._norm`, less its casefold, since the
    flags read capitals): NFKC, every format character (category Cf: zero-width characters, the soft hyphen) dropped, each
    run of white space one space (fix round 1)."""
    s = unicodedata.normalize("NFKC", s if isinstance(s, str) else "")
    return " ".join("".join(ch for ch in s if unicodedata.category(ch) != "Cf").split())


def shape_ok(text) -> bool:
    """One sentence (no sentence end with more text after it, no line break) of 1 to MAX_WORDS words, holding no format
    character (category Cf: a sentence he approves has no use for one; fix round 1)."""
    if not isinstance(text, str):
        return False
    t = text.strip()
    if not t or len(t) > TEXT_MAX or any(b in t for b in _BREAKS) or any(unicodedata.category(ch) == "Cf" for ch in t):
        return False
    return len(t.split()) <= MAX_WORDS and not _END_RE.search(_plain(t))


def _phrase(text: str, value: str):
    """The first whole-word, case-insensitive match of `value` (its spaces any white space) in `text`, or None."""
    words = value.split()
    if not words:
        return None
    pat = r"(?<![^\W_])" + r"\s+".join(re.escape(w) for w in words) + r"(?![^\W_])"
    return re.search(pat, text, re.I)


def _record(conn, cfg, task_id) -> dict:
    """One read of what the flags compare a text with."""
    tasks_ = [{k: (_plain(v) if isinstance(v, str) else v) for k, v in dict(r).items()}
              for r in conn.execute("SELECT id, name, project, counterpart, waiting_on FROM tasks").fetchall()]
    anchor = next((t for t in tasks_ if t["id"] == int(task_id)), None)
    steps = [dict(s, name=_plain(s["name"])) for s in _steps(conn, task_id)]
    return {"tasks": tasks_, "anchor": anchor, "steps": steps, "lists": tags.lists(cfg, conn)}


def _people(rec: dict) -> tuple[list[str], set[str]]:
    """(whole counterpart / waiting_on values, their words of four letters or more not in tagging.PEOPLE_COMMON)."""
    from .tagging import PEOPLE_COMMON
    whole, words = set(), set()
    for t in rec["tasks"]:
        for v in (t["counterpart"], t["waiting_on"]):
            if isinstance(v, str) and v.strip():
                whole.add(" ".join(v.split()))
                words |= {w.casefold() for w in _LETTERS_RE.findall(v) if len(w) >= 4 and w.casefold() not in PEOPLE_COMMON}
    return sorted(whole, key=lambda s: (-len(s), s)), words


def _project_names(cfg, rec: dict, keep: set[str]) -> list[str]:
    """Every project's internal name, alias, public and resume name and public slug, but the anchor's labels for its
    audiences (`keep`)."""
    out: set[str] = set()
    for p in C.get(cfg or {}, "taxonomy.projects", None) or []:
        if not isinstance(p, dict):
            continue
        for k in ("name", "public_name", "resume_name", "public_slug"):
            if isinstance(p.get(k), str):
                out.add(p[k])
        for a in p.get("heard_as") or []:
            if isinstance(a, str):
                out.add(a)
    out |= {t["project"] for t in rec["tasks"] if isinstance(t["project"], str)}
    keep_cf = {_plain(k).casefold() for k in keep}
    return sorted({_plain(s) for s in out if _plain(s) and _plain(s).casefold() not in keep_cf}, key=lambda s: (-len(s), s))


def _anchor_auds(cfg, rec: dict, aud=None) -> tuple[str, ...]:
    """The audiences whose labels and descriptions the anchor's sentence may use: every one its project is detail for; with
    `aud` naming the public page, the public page's alone (fix pass, item 3: the resume's words are a name there)."""
    a = rec["anchor"]
    have = audiences(cfg, a["project"]) if a is not None else ()
    if aud is not None and "public" in aud:
        return tuple(x for x in have if x == "public")
    return have


def _labels(cfg, rec: dict, keep: set[str], auds=None) -> set[str]:
    """Words a capitalised word inside the sentence may be: the anchor's labels and descriptions (for `auds`, else every
    audience), the lists' names."""
    words: set[str] = set()
    texts = list(keep)
    a = rec["anchor"]
    if a is not None:
        for aud in (audiences(cfg, a["project"]) if auds is None else auds):
            s = V.of(cfg, aud)[a["project"]]
            texts += [s.label or "", s.description or ""]
    for es in rec["lists"].values():
        for e in es:
            texts += [e.name, e.public_name or ""]
    for t in texts:
        words |= {w.casefold() for w in _LETTERS_RE.findall(_plain(t))}
    return words


def _proper(rec: dict) -> set[str]:
    """Words the record's task names write capitalised inside a name and never in lower case (a proper noun by its evidence)."""
    caps, lower = set(), set()
    for t in rec["tasks"]:
        for i, w in enumerate(_LETTERS_RE.findall(str(t["name"] or ""))):
            if w == w.lower():
                lower.add(w.casefold())
            elif i > 0 and w[0].isupper():
                caps.add(w.casefold())
    return caps - lower


def _codenames(rec: dict) -> set[str]:
    """Words of four letters or more that the names of one project's tasks only use (no project counts as one)."""
    seen: dict[str, set] = {}
    for t in rec["tasks"]:
        for w in _LETTERS_RE.findall(str(t["name"] or "")):
            if len(w) >= 4:
                seen.setdefault(w.casefold(), set()).add(t["project"] if isinstance(t["project"], str) else "")
    return {w for w, ps in seen.items() if len(ps) == 1}


def _trigrams(name) -> set[tuple[str, ...]]:
    toks = [w.casefold() for w in _TOKEN_RE.findall(str(name or ""))]
    return {tuple(toks[i:i + 3]) for i in range(len(toks) - 2)}


def flags(conn, cfg, text, task_id, aud=None) -> list[dict]:
    """Python's flags on `text` for the anchor `task_id` ([{"code", "word"}], FLAGS order, each word once per code). Never mends
    the text; a flag that fires wrongly costs one tick. Reads the record once. The text, and every value it is compared
    with, is read as `_plain` gives it (fix round 1), so a zero-width character or a full-width letter hides nothing. `aud`:
    the audiences an approval names; with the public page among them only the anchor's PUBLIC label and description are its
    own, so its resume name is a `project` flag and a resume word the public ones do not hold is `name_like` (fix pass)."""
    text = _plain(text)
    rec = _record(conn, cfg, task_id)
    a = rec["anchor"]
    auds = _anchor_auds(cfg, rec, aud)
    keep = set()
    if a is not None:
        for x in auds:
            keep.add(V.of(cfg, x)[a["project"]].label)
    found: list[dict] = []
    seen: set[tuple[str, str]] = set()

    def add(code: str, word: str) -> None:
        k = (code, word.casefold())
        if word and k not in seen:
            seen.add(k)
            found.append({"code": code, "word": word})

    for m in re.finditer(r"\S*@\S*", text):
        add("address", m.group(0))
    for m in batches.EMAIL_RE.finditer(text):
        add("address", m.group(0))
    for tok in text.split():
        if _LINK_RE.search(tok) or ("." in tok.strip(".,;:!?)(\"'") and
                                    tok.strip(".,;:!?)(\"'").rsplit(".", 1)[-1].casefold() in _TLDS):
            add("address", tok.strip(",;:!?)(\"'"))
    for m in _DIGITS_RE.finditer(text):
        add("digits", m.group(0))
    for m in _TASK_RE.finditer(text):
        add("task_number", m.group(0))
    whole, pwords = _people(rec)
    for v in whole:
        if (m := _phrase(text, v)):
            add("person", m.group(0))
    letters = list(_LETTERS_RE.finditer(text))
    for m in letters:
        if m.group(0).casefold() in pwords:
            add("person", m.group(0))
    for name in _project_names(cfg, rec, keep):
        if (m := _phrase(text, name)):
            add("project", m.group(0))
    labels, proper = _labels(cfg, rec, keep, auds), _proper(rec)
    for i, m in enumerate(letters):
        w = m.group(0)
        if (i > 0 and w[0].isupper() and w.casefold() not in labels) or w.casefold() in proper:
            add("name_like", w)
    code = _codenames(rec)
    for m in letters:
        if len(m.group(0)) >= 4 and m.group(0).casefold() in code:
            add("codename", m.group(0))
    grams = set()
    for n in [a["name"] if a else ""] + [s["name"] for s in rec["steps"]]:
        grams |= _trigrams(n)
    toks = list(_TOKEN_RE.finditer(text))
    for i in range(len(toks) - 2):
        three = toks[i:i + 3]
        if tuple(t.group(0).casefold() for t in three) in grams:
            add("repeats", " ".join(t.group(0) for t in three))
    order = {c: i for i, c in enumerate(FLAGS)}
    return sorted(found, key=lambda f: order[f["code"]])


# --- the bounds -------------------------------------------------------------------------------------------------------------------

def _budget(cfg) -> float:
    from .claude import runner as _runner
    try:
        return float(C.get(cfg, f"claude.budgets_usd.{KIND}", _runner.BUDGETS_USD[KIND]))
    except (TypeError, ValueError):
        return _runner.BUDGETS_USD[KIND]


def run_cents() -> list[int]:
    """EST_RUN's ends in whole cents: the switch's "About 3 to 4 cents a draft", so a change of the constant changes the words."""
    return [int(round(EST_RUN[0] * 100)), int(round(EST_RUN[1] * 100))]


def day_bound(cfg) -> float:
    """The day's bound `job` really enforces: DAY_USD, plus one run's budget (the run that starts just under it)."""
    return round(DAY_USD + _budget(cfg), 2)


def _row_cost(r, budget: float) -> float:
    """What a `highlight` runs row counts toward the day: its cost; ANY failed row with no cost counts the whole budget (a
    timeout, a budget stop, a process that died with no JSON envelope: the runner cannot know what such a run cost; fix
    round 1), except the once-a-day unavailable row, for which no run started."""
    cost = float(r["cost_usd"] or 0)
    if not r["ok"] and cost <= 0 and WORDS["unavailable"] not in str(r["error"] or ""):
        return budget
    return cost


def _day(conn, cfg, today: date) -> tuple[int, float]:
    """(failed runs, dollars) of today's `highlight` rows (the owner's day, as usage reads it), taps and the command included;
    the once-a-day unavailable row is no failure, and neither is a run the service's end cut short (`marks.PREFIX`), which
    counts its budget only."""
    from . import usage
    from .claude import marks
    tz = usage._zone(cfg)
    since = (datetime.combine(today, datetime.min.time(), tzinfo=tz).astimezone(timezone.utc) - timedelta(days=1)).replace(microsecond=0).isoformat()
    budget = _budget(cfg)
    fails, usd = 0, 0.0
    for r in conn.execute("SELECT started_at, ok, cost_usd, error FROM runs WHERE kind = ? AND started_at >= ?", (KIND, since)).fetchall():
        if usage._day_of(r["started_at"], tz) != today:
            continue
        if not r["ok"] and WORDS["unavailable"] not in str(r["error"] or "") and not str(r["error"] or "").startswith(marks.PREFIX):
            fails += 1                                           # a run the service's end cut short did not fail: its budget counts, not a failure
        usd += _row_cost(r, budget)
    return fails, usd


def _rested(conn, cfg, today: date) -> bool:
    """The day's breaker and ceiling: DAY_FAILURES failed runs, or DAY_USD of runs, in his day. Reads only."""
    fails, usd = _day(conn, cfg, today)
    return fails >= DAY_FAILURES or usd >= DAY_USD - 1e-9


def _capped(conn, now_utc: datetime) -> bool:
    recent = conn.execute("SELECT started_at FROM runs WHERE kind = ? ORDER BY id DESC LIMIT ?", (KIND, HOURLY_CAP)).fetchall()
    return sum(1 for r in recent if (at := _utc(r[0])) is not None and now_utc - at < timedelta(hours=1)) >= HOURLY_CAP


def _since(conn) -> datetime | None:
    v = get_settings(conn).get(SINCE_KEY)
    return _utc(v) if isinstance(v, str) else None


def _stamp(conn, now_utc: datetime) -> datetime:
    """Written once, the first time the job runs with the switch in effect and a project detail for some audience (so a fresh
    install writes nothing), and committed; never rewritten."""
    have = _since(conn)
    if have is not None:
        return have
    set_setting(conn, SINCE_KEY, now_utc.replace(microsecond=0).isoformat())
    conn.commit()
    return now_utc.replace(microsecond=0)


def _reached(conn, cfg) -> list[dict]:
    """Every reached goal (a done task with a live part_of step, closed by an owner batch or a sweep, counted) of a project
    detail for some audience, with no highlights row: [{"id", "closed_at"}] by close time. `closed_at` is the newest live
    `status` → done change's batch time (None for a close outside a batch)."""
    marks = ",".join("?" * len(CLOSERS))
    rs = conn.execute(
        "SELECT t.id, t.project, (SELECT COALESCE(b.applied_at, b.created_at) FROM changes c JOIN batches b ON b.id = c.batch_id WHERE c.task_id = t.id "
        "AND c.field = 'status' AND c.new = '\"done\"' AND b.undone_at IS NULL ORDER BY c.id DESC LIMIT 1) AS closed_at "
        f"FROM tasks t WHERE t.status = 'done' AND COALESCE(t.closed_by, '') IN ({marks}) AND {COUNTED} "
        "AND EXISTS (SELECT 1 FROM relations s WHERE s.dst = t.id AND s.kind = 'part_of' AND s.removed_at IS NULL) "
        "AND NOT EXISTS (SELECT 1 FROM highlights h WHERE h.task_id = t.id) ORDER BY t.id", CLOSERS).fetchall()
    out = [{"id": r["id"], "closed_at": _utc(r["closed_at"]) if r["closed_at"] else None} for r in rs if audiences(cfg, r["project"])]
    return sorted(out, key=lambda r: (r["closed_at"] or datetime.min.replace(tzinfo=timezone.utc), r["id"]))


def _next_reached(conn, cfg, now_utc: datetime, since: datetime) -> int | None:
    for r in _reached(conn, cfg):
        at = r["closed_at"]
        if at is not None and at > since and now_utc - at >= timedelta(minutes=DELAY_MINUTES):
            return r["id"]
    return None


def _gate(conn, cfg, today: date, now_utc: datetime) -> bool:
    """Whether the job may make a run now (the switch is the caller's). Reads only."""
    from .claude import runner as _runner
    if not _any_detail(cfg) or _runner.unavailable_today(conn, today):
        return False
    return not _capped(conn, now_utc) and not _rested(conn, cfg, today)


def _queued(conn) -> dict | None:
    r = conn.execute("SELECT * FROM highlights WHERE state = 'queued' ORDER BY id LIMIT 1").fetchone()
    return dict(r) if r else None


def due(conn, cfg, now: datetime | None = None, *, now_utc: datetime | None = None) -> bool:
    """Whether `job` has a run to make now. Writes nothing but the stamp, once (committed)."""
    if not _on(cfg) or not _any_detail(cfg):
        return False
    now_utc = now_utc or datetime.now(timezone.utc)
    since = _stamp(conn, now_utc)
    today = now.date() if now is not None else definitions.today(cfg)
    if not _gate(conn, cfg, today, now_utc):
        return False
    return _queued(conn) is not None or _next_reached(conn, cfg, now_utc, since) is not None


def job(conn, cfg, now: datetime | None, runner=None, *, now_utc: datetime | None = None) -> str | None:
    """The scheduler's job, one run per call: nothing when the switch is off, no project is detail, Claude was unavailable
    today, HOURLY_CAP runs started in the last hour, or the day rests (DAY_FAILURES failed runs, or DAY_USD of runs, taps
    included); else the oldest queued row, else the first reached goal past the stamp and DELAY_MINUTES old (a row made
    queued and committed first). Returns the Log's line or None and leaves no transaction open."""
    if not _on(cfg) or not _any_detail(cfg):
        return None
    now_utc = now_utc or datetime.now(timezone.utc)
    since = _stamp(conn, now_utc)
    today = now.date() if now is not None else definitions.today(cfg)
    if not _gate(conn, cfg, today, now_utc):
        return None
    row = _queued(conn)
    if row is None:
        tid = _next_reached(conn, cfg, now_utc, since)
        if tid is None:
            return None
        hid = conn.execute("INSERT INTO highlights (task_id, state, rev) VALUES (?, 'queued', 1)", (tid,)).lastrowid
        conn.commit()
        row = _row(conn, hid)
    return _run_row(conn, cfg, row, runner=runner, today=today)["line"]


# --- one run ----------------------------------------------------------------------------------------------------------------------

def _code(res) -> str:
    """A failed run's code (ERRORS), never its text."""
    err = str(res.error or "")
    if err.startswith("timeout"):
        return "timeout"
    sub = str((res.envelope or {}).get("subtype") or "") if isinstance(res.envelope, dict) else ""
    if "budget" in sub or "budget" in err.lower():
        return "budget"
    if "no JSON" in err:
        return "shape"
    return "failed"


def _reply(data) -> str | None:
    """The one sentence of a reply {"highlight": "<one sentence>"}, or None for any other shape."""
    if not isinstance(data, dict) or set(data) != {"highlight"} or not isinstance(data["highlight"], str):
        return None
    text = data["highlight"].strip()
    return text if shape_ok(text) else None


def _ask(cfg, inp: dict, task_id: int, *, runner, today: date, budget_usd=None) -> dict:
    """Build the prompt, make the run, read the reply. Writes nothing to the database."""
    from .claude import runner as _runner
    prompt = build_prompt(inp)
    workdir = RUNS_DIR / today.isoformat() / f"{datetime.now().strftime('%H%M%S')}-{secrets.token_hex(2)}-{task_id}"
    workdir.mkdir(parents=True, exist_ok=True)
    (workdir / "prompt.md").write_text(prompt, encoding="utf-8")
    kw = {} if budget_usd is None else {"budget_usd": budget_usd}
    t0 = time.monotonic()
    # tools="": every value in this prompt may hold others' words, so the run gets no tool at all
    res = runner(cfg, KIND, prompt, allowed_tools=[], tools="", workdir=workdir, **kw)
    out = {"res": res, "prompt": prompt, "ms": int((time.monotonic() - t0) * 1000), "unavailable": _runner.unavailable(res),
           "code": None, "text": None}
    # Paid for from here on: nothing below may raise, or the scheduler would back off and pay for the same row again.
    try:
        (workdir / "result.txt").write_text(res.result_text or "", encoding="utf-8")
    except OSError:
        pass
    if out["unavailable"]:
        return out
    if not res.ok:
        out["code"] = _code(res)
        return out
    out["text"] = _reply(res.data)
    if out["text"] is None:
        out["code"] = "shape"
    return out


def _run_row(conn, cfg, row: dict, *, runner=None, today: date, budget_usd=None) -> dict:
    """One run for a queued row. A success: `draft`, `flags_json`, `drafted_at`, `run_id`, `rev + 1`; a failure: `discarded`
    with `{"error": code}`; Claude unavailable: the row stays queued. Commits on every path."""
    from .claude import runner as _runner
    runner = runner or _runner.run
    tid, hid = row["task_id"], row["id"]
    t = _task(conn, tid)
    why = "no_task" if t is None else "not_finished" if not _finished(t) else None
    inp = None if why else prompt_input(conn, cfg, tid)
    if why is None and inp is None:
        why = "not_detail"
    if why:                                               # nothing to run for: no run, the row set aside with its reason
        conn.execute("UPDATE highlights SET state = 'discarded', flags_json = ?, rev = rev + 1 WHERE id = ? AND state = 'queued'",
                     (json.dumps({"error": why}), hid))
        conn.commit()
        return {"ok": False, "line": WORDS["skipped"].format(id=tid, why=why), "code": why, "cost_usd": 0.0}
    a = _ask(cfg, inp, tid, runner=runner, today=today, budget_usd=budget_usd)
    res = a["res"]
    if a["unavailable"]:
        if _runner.note_unavailable(conn, KIND, a["unavailable"], today):
            log_run(conn, KIND, a["ms"], ok=False, summary=f"Task-{tid}",
                    error=f"{str(res.error or a['unavailable'])[:600]} · {WORDS['unavailable']}", usage=res.usage)
        conn.commit()
        return {"ok": False, "line": WORDS["unavailable"], "unavailable": a["unavailable"], "cost_usd": 0.0}
    if res.ok:
        _runner.clear_unavailable(conn)
    if a["code"] is None:
        try:
            fl = flags(conn, cfg, a["text"], tid)
        except Exception:                                 # noqa: BLE001  a fault of ours reading the record: a failed run, counted
            a["code"] = "failed"
    if a["code"]:
        line = WORDS["failed"].format(id=tid, code=a["code"])
        run_id = log_run(conn, KIND, a["ms"], ok=False, summary=line, error=(a["code"] + ": " + str(res.error or SHAPE))[:1000],
                         cost_usd=res.cost_usd, usage=res.usage)
        conn.execute("UPDATE highlights SET state = 'discarded', flags_json = ?, run_id = ?, rev = rev + 1 WHERE id = ? AND state = 'queued'",
                     (json.dumps({"error": a["code"]}), run_id, hid))
        conn.commit()
        return {"ok": False, "line": line, "code": a["code"], "cost_usd": res.cost_usd}
    line = WORDS["drafted"].format(id=tid, n=len(fl))
    run_id = log_run(conn, KIND, a["ms"], ok=True, summary=line, cost_usd=res.cost_usd, usage=res.usage)
    conn.execute("UPDATE highlights SET state = 'draft', draft = ?, flags_json = ?, drafted_at = ?, run_id = ?, rev = rev + 1 "
                 "WHERE id = ? AND state = 'queued'", (a["text"], json.dumps(fl, ensure_ascii=False), now_iso(), run_id, hid))
    conn.commit()
    return {"ok": True, "line": line, "flags": fl, "cost_usd": res.cost_usd}


def draft(conn, cfg, task_id, *, runner=None, dry_run: bool = False, budget_usd: float | None = None) -> dict:
    """One run now, whatever the switch says (the command). Dry: the input, the reply, its flags, and only its `runs` row
    (no highlights row is made or changed). Otherwise the task's queued row (made, or a discarded one queued again) is run
    as the job runs it. Commits on every path."""
    from .claude import runner as _runner
    runner = runner or _runner.run
    today = definitions.today(cfg)
    t = _task(conn, task_id)
    if t is None:
        return {"ok": False, "error": WORDS["no_task"]}
    if not _finished(t):
        return {"ok": False, "error": WORDS["not_finished"]}
    inp = prompt_input(conn, cfg, task_id)
    if inp is None:
        return {"ok": False, "error": WORDS["not_detail"]}
    if not dry_run:
        old = _newest(conn, task_id)
        if old is not None and old["state"] not in ("queued", "discarded"):
            return {"ok": False, "error": WORDS["has_one"]}
        hid = _queue(conn, task_id, old)
        conn.commit()
        out = _run_row(conn, cfg, _row(conn, hid), runner=runner, today=today, budget_usd=budget_usd)
        return dict(out, input=inp, id=hid)
    a = _ask(cfg, inp, int(task_id), runner=runner, today=today, budget_usd=budget_usd)
    res = a["res"]
    fl, code = [], a["code"]
    if a["unavailable"]:
        code = "unavailable"
    elif code is None:
        try:
            fl = flags(conn, cfg, a["text"], task_id)
        except Exception:                                 # noqa: BLE001
            code = "failed"
    line = WORDS["dry"] + (WORDS["drafted"].format(id=t["id"], n=len(fl)) if code is None else WORDS["failed"].format(id=t["id"], code=code))
    log_run(conn, KIND, a["ms"], ok=code is None, summary=line, cost_usd=res.cost_usd, usage=res.usage,
            error=None if code is None else (code + ": " + str(res.error or SHAPE))[:1000])
    conn.commit()
    return {"ok": code is None, "dry_run": True, "input": inp, "reply": res.result_text or "", "text": a["text"], "flags": fl,
            "code": code, "line": line, "cost_usd": res.cost_usd, "usage": res.usage, "ms": a["ms"]}


# --- the taps -----------------------------------------------------------------------------------------------------------------------

def _queue(conn, task_id, old: dict | None) -> int:
    """A queued row for the task: a discarded one queued again (everything it held cleared, rev + 1), else a new one. The
    caller commits."""
    if old is not None and old["state"] == "queued":
        return old["id"]
    if old is not None:
        conn.execute("UPDATE highlights SET state = 'queued', draft = NULL, flags_json = NULL, text = NULL, drafted_at = NULL, "
                     "run_id = NULL, public_at = NULL, resume_at = NULL, withdrawn_at = NULL, rev = rev + 1 WHERE id = ?", (old["id"],))
        return old["id"]
    return int(conn.execute("INSERT INTO highlights (task_id, state, rev) VALUES (?, 'queued', 1)", (int(task_id),)).lastrowid)


def request(conn, cfg, task_id, now: datetime) -> dict:
    """The tap "Draft a highlight" on a finished task of a detail project: a queued row the job runs (Refused 409
    with WORDS; nothing stored then). {"id", "state", "rev"}. The caller commits and wakes the scheduler."""
    t = _task(conn, task_id)
    if t is None:
        raise Refused(409, WORDS["no_task"])
    if not _on(cfg):
        raise Refused(409, WORDS["off"])
    if not audiences(cfg, t["project"]):
        raise Refused(409, WORDS["not_detail"])
    if not _finished(t):
        raise Refused(409, WORDS["not_finished"])
    old = _newest(conn, t["id"])
    if old is not None and old["state"] != "discarded":
        raise Refused(409, WORDS["has_one"])
    if _rested(conn, cfg, now.date()):
        raise Refused(409, WORDS["rested"])
    hid = _queue(conn, t["id"], old)
    r = _row(conn, hid)
    return {"id": hid, "state": r["state"], "rev": r["rev"]}


def request_reached(conn, cfg, now: datetime) -> int:
    """"Draft highlights for reached goals": a queued row for every reached goal of a detail project with no row, whenever it
    was closed. The number queued; Refused 409 when off, resting, or none waits. The caller commits."""
    if not _on(cfg):
        raise Refused(409, WORDS["off"])
    if _rested(conn, cfg, now.date()):
        raise Refused(409, WORDS["rested"])
    ids = [r["id"] for r in _reached(conn, cfg)]
    if not ids:
        raise Refused(409, WORDS["none_reached"])
    for tid in ids:
        _queue(conn, tid, None)
    return len(ids)


def _check_rev(row: dict | None, rev) -> dict:
    if row is None:
        raise Refused(409, WORDS["no_row"])
    if type(rev) is not int:
        raise Refused(400, WORDS["bad_rev"])
    if rev != row["rev"]:
        raise Refused(409, WORDS["stale"])
    return row


def _step_words(conn, cfg, text, task_id, named) -> list[dict]:
    """At an approval (fix round 1): a draft may have been made while a step's project was detail for another audience (the
    resume only, say), so the run saw that step. For each audience named, every live step whose project is NOT detail for it
    now gives each word of four letters or more of its name that the text holds, flagged `repeats`. No stored input needed:
    it reads every such step, shown to the run or not, which is the conservative side."""
    have: dict[str, str] = {}
    for m in _LETTERS_RE.findall(_plain(text)):
        have.setdefault(m.casefold(), m)
    out = []
    for s in _steps(conn, task_id):
        if all(a in _detail_for(cfg, s["project"]) for a in named):
            continue
        for w in _LETTERS_RE.findall(_plain(s["name"])):
            if len(w) >= 4 and w.casefold() in have:
                out.append({"code": "repeats", "word": have[w.casefold()]})
    return out


def _audiences_named(names) -> list[str] | None:
    if not isinstance(names, list) or not names or not all(isinstance(a, str) and a in V.AUDIENCES for a in names):
        return None
    return [a for a in V.AUDIENCES if a in names]


def approve(w, cfg, hid, *, text, rev, ticked, audiences) -> dict:
    """The owner's approval, in his own words, for the audiences he named (compare-and-set on `rev`). The ONE writer of
    `text`, with ONE caller: its route. `text` passes the shape rule and is flagged again; every flagged word must be ticked
    (else 409 with the flags). A changed text keeps no earlier audience's approval. The caller commits."""
    row = _check_rev(_row(w, hid), rev)
    if row["state"] not in ("draft", "approved", "withdrawn"):
        raise Refused(409, WORDS["no_draft"])
    t = _task(w, row["task_id"])
    allowed = _detail_for(cfg, t["project"]) if t else ()
    named = _audiences_named(audiences)
    if named is None or not set(named) <= set(allowed):
        raise Refused(400, WORDS["bad_audiences"])
    if not isinstance(ticked, list) or len(ticked) > 60 or not all(isinstance(x, str) for x in ticked):
        raise Refused(400, WORDS["bad_ticked"])
    words = text.strip() if isinstance(text, str) else ""
    if not shape_ok(words):
        raise Refused(400, WORDS["shape"])
    fl = flags(w, cfg, words, row["task_id"], aud=named)
    seen = {(f["code"], f["word"].casefold()) for f in fl}
    for f in _step_words(w, cfg, words, row["task_id"], named):
        if (f["code"], f["word"].casefold()) not in seen:
            seen.add((f["code"], f["word"].casefold()))
            fl.append(f)
    ok = {_plain(x).casefold() for x in ticked}
    if any(f["word"].casefold() not in ok for f in fl):
        raise Refused(409, WORDS["flagged"], flags=fl)
    # the walk of each audience named would refuse it: no tick keeps it (fix pass, item 2); the resume answers to its own
    # hidden list as the public page does to its own (stage 3, ruling a2); the sentence names the audience whose list refused,
    # the public page's when both do (stage 3 fix pass, item 9)
    from . import stats_public
    for aud in [a for a in ("public", "resume") if a in named]:
        if stats_public.hidden_in(words, stats_public.forbidden(w, cfg, aud)):
            raise Refused(409, WORDS["hidden" if aud == "public" else "hidden_resume"], why="hidden")
    at = now_iso()
    same = words == row["text"]
    stamps = {a: at if a in named else (row[f"{a}_at"] if same else None) for a in V.AUDIENCES}
    cur = w.execute("UPDATE highlights SET text = ?, state = 'approved', public_at = ?, resume_at = ?, withdrawn_at = NULL, "
                    "flags_json = ?, rev = rev + 1 WHERE id = ? AND rev = ?",
                    (words, stamps["public"], stamps["resume"], json.dumps(fl, ensure_ascii=False), row["id"], rev))
    if cur.rowcount != 1:
        raise Refused(409, WORDS["stale"])
    return {"id": row["id"], "state": "approved", "rev": rev + 1, "public_at": stamps["public"], "resume_at": stamps["resume"]}


def discard(w, hid, *, rev) -> dict:
    """The owner's discard of any row not already discarded (compare-and-set on `rev`): it leaves every bundle. The caller
    commits."""
    row = _check_rev(_row(w, hid), rev)
    if row["state"] == "discarded":
        raise Refused(409, WORDS["already"])
    cur = w.execute("UPDATE highlights SET state = 'discarded', public_at = NULL, resume_at = NULL, rev = rev + 1 WHERE id = ? AND rev = ?",
                    (row["id"], rev))
    if cur.rowcount != 1:
        raise Refused(409, WORDS["stale"])
    return {"id": row["id"], "state": "discarded", "rev": rev + 1}


def withdraw(w, hid, *, audiences, rev) -> dict:
    """An approved highlight withdrawn for the audiences named (compare-and-set on `rev`); with neither left it is `withdrawn`.
    The caller commits."""
    row = _check_rev(_row(w, hid), rev)
    if row["state"] != "approved":
        raise Refused(409, WORDS["not_approved"])
    named = _audiences_named(audiences)
    if named is None:
        raise Refused(400, WORDS["bad_audiences"])
    stamps = {a: None if a in named else row[f"{a}_at"] for a in V.AUDIENCES}
    left = any(stamps.values())
    cur = w.execute("UPDATE highlights SET public_at = ?, resume_at = ?, state = ?, withdrawn_at = ?, rev = rev + 1 WHERE id = ? AND rev = ?",
                    (stamps["public"], stamps["resume"], "approved" if left else "withdrawn", None if left else now_iso(), row["id"], rev))
    if cur.rowcount != 1:
        raise Refused(409, WORDS["stale"])
    return {"id": row["id"], "state": "approved" if left else "withdrawn", "rev": rev + 1, "public_at": stamps["public"],
            "resume_at": stamps["resume"]}


# --- what the page reads ------------------------------------------------------------------------------------------------------------

def _flags_of(raw) -> list | dict:
    try:
        v = json.loads(raw) if raw else []
    except ValueError:
        return []
    return v


def listing(conn, cfg) -> dict:
    """GET /api/stats/highlights: every row but a plain discard, grouped, the newest first, with what the page draws. Task
    names are the owner's own view (the page escapes them); nothing here reaches a bundle."""
    out = {"enabled": _on(cfg), "detail": [a for a in V.AUDIENCES if any(s.setting == "detail" and s.label for s in V.of(cfg, a).values())],
           "resting": WORDS["rested"] if _rested(conn, cfg, definitions.today(cfg)) else None,
           "reached_waiting": len(_reached(conn, cfg)),
           "queued": [], "drafts": [], "approved": [], "needs_public": [], "withdrawn": [], "failed": []}
    rs = conn.execute("SELECT h.*, t.name AS task_name, t.project AS task_project FROM highlights h LEFT JOIN tasks t ON t.id = h.task_id "
                      "ORDER BY h.id DESC").fetchall()
    for r in rs:
        auds = list(audiences(cfg, r["task_project"]))
        base = {"id": r["id"], "task_id": r["task_id"], "task": r["task_name"] or "", "state": r["state"], "rev": r["rev"], "audiences": auds}
        st = r["state"]
        if st == "queued":
            out["queued"].append(base)
        elif st == "draft":
            out["drafts"].append(dict(base, draft=r["draft"] or "", flags=_flags_of(r["flags_json"]), drafted_at=r["drafted_at"]))
        elif st == "approved":
            item = dict(base, text=r["text"] or "", public_at=r["public_at"], resume_at=r["resume_at"])
            out["approved"].append(item)
            if r["public_at"] is None and r["resume_at"] is not None and "public" in auds:
                out["needs_public"].append(item)
        elif st == "withdrawn":
            out["withdrawn"].append(dict(base, text=r["text"] or "", withdrawn_at=r["withdrawn_at"]))
        else:
            f = _flags_of(r["flags_json"])
            if isinstance(f, dict) and isinstance(f.get("error"), str):
                out["failed"].append(dict(base, error=f["error"]))
    return out


def of_task(conn, cfg, task_id) -> dict:
    """`get_one`'s `highlight`: {"can": whether "Draft a highlight" may be tapped, "audiences": the project's detail audiences,
    "row": {"id", "state", "rev"} of the task's newest row, or None}."""
    t = _task(conn, task_id)
    auds = list(audiences(cfg, t["project"])) if t else []
    r = _newest(conn, task_id) if t else None
    can = bool(t and auds and _on(cfg) and _finished(t) and (r is None or r["state"] == "discarded"))
    return {"can": can, "audiences": auds, "row": {"id": r["id"], "state": r["state"], "rev": r["rev"]} if r else None}
