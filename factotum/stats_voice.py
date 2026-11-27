"""Task stats 1v, Task 2: the ONE ask the three callers of stats by voice share (the matcher's fast path, the assistant's
`assistant_stats` tool, the follow-ups after either). `resolve` reads a figure and the owner's own words (a span, a comparison,
a project) in Python into a `StatsAsk`, or names the problem; `follow` builds on the session's last ask; `store` keeps it in
`assistant_stats` (ids, period ids, ISO days and configured project names: never a number, never a person); `answer` computes
it on a `query_only` connection of its own and hands it to `stats_words.answer`, which says every number. Imports no server code."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from datetime import date

from . import dates, definitions as D, stats, stats_words, views
from .db import connect, now_iso

DEFAULT_SPAN = {"flow": "this_week", "finished": "this_week"}    # every other figure: this_month (spec §9.1.2)
WORD_MAX = 80
PROBLEMS = ("no_period", "future", "not_a_stat", "which_project", "no_project", "split", "compare", "project", "same")
FOLLOWS = ("span", "compare", "split_project")
WORD_KEYS = ("period", "compare", "project")
BY = ("fast", "model")
CANDIDATES_MAX = 2
TOPS = (1, 2, 3)
BEFORE = "before"                                                # the compare word that means the period just before the span
# mcp_server._ID_IN_WORDS, copied so this module imports no server code (tests/test_stats_voice.py holds the two equal)
_ID_IN_WORDS = re.compile(r"(?i)(?<![a-z0-9])[ts]\s*:\s*[0-9]|\btask\s*[-#:]?\s*[0-9]|#\s*[0-9]")   # t:N, s:N, Task-N, task N, #N
# the `aloud_turns.how` of a turn that answered nothing: still being heard, noise, dropped, or not understood
UNANSWERED = ("hearing", "noise", "dropped", "not_understood")


@dataclass(frozen=True)
class StatsAsk:
    figure: str
    period: str                                   # an id of definitions.PERIODS
    frm: str | None                               # ISO days, for `custom` only (the engine's params)
    to: str | None
    against: tuple[str | None, str] | None        # the comparison span (from, to) as ISO days, or None
    split: str
    project: str | None                           # a configured project's name, or None
    top: int


def _problem(code: str, **more) -> tuple[None, dict]:
    return None, dict({"problem": code}, **more)


def _iso(d: date | None) -> str | None:
    return d.isoformat() if isinstance(d, date) else None


def _word(v) -> str | None:
    """The owner's words for one key: a stripped string of 1 to WORD_MAX characters holding nothing id-like, else None."""
    if not isinstance(v, str):
        return None
    v = v.strip()
    if not v or len(v) > WORD_MAX or _ID_IN_WORDS.search(v):
        return None
    return v


def _span(cfg, today: date, words: str):
    """(period, frm, to) of the owner's words for a span, or a problem code."""
    s = dates.resolve_period(words, today, week_start=D.week_start(cfg), spans=D.named_spans(cfg))
    if s == "future":
        return "future"
    if not isinstance(s, dates.Span):
        return "no_period"
    if s.period == "custom":
        return s.period, _iso(s.frm), _iso(s.to)
    return s.period, None, None


def _range(cfg, today: date, period: str, frm: str | None, to: str | None) -> tuple[date | None, date]:
    f = date.fromisoformat(frm) if frm else None
    t = date.fromisoformat(to) if to else None
    return D.period_range(period, today, cfg, f, t)


def _against(cfg, today: date, period: str, frm: str | None, to: str | None, words: str):
    """The comparison span (from, to) of the owner's words: `before` is the period just before the span, anything else is read
    as a span is; or a problem code."""
    if dates.span_words(words) == BEFORE:
        b = D.before_range(*_range(cfg, today, period, frm, to))
        return (_iso(b[0]), _iso(b[1])) if b else "compare"
    got = _span(cfg, today, words)
    if isinstance(got, str):
        return got
    p, f, t = got
    rng = _range(cfg, today, p, f, t)
    return _iso(rng[0]), _iso(rng[1])


def _same(cfg, today: date, period: str, frm: str | None, to: str | None, against: tuple) -> bool:
    """The comparison span is the ask's own span ("October, against October"), by the days each resolves to (1v fix pass)."""
    rng = _range(cfg, today, period, frm, to)
    return (_iso(rng[0]), _iso(rng[1])) == tuple(against)


def _tags(figure: str, split: str) -> bool:
    return figure in stats_words.TAG_FIGURES or split in stats_words.TAG_SPLITS


def _check(a: StatsAsk) -> tuple[StatsAsk | None, dict | None]:
    """What the words would refuse, refused up front with the same code, so no caller stores an ask the words refuse. A tag
    figure or a tag split resolves whatever else it holds: it is said as `st_tags_later`."""
    if a.split not in stats.SPLITS + stats.TAG_SPLITS:
        return _problem("split")
    if _tags(a.figure, a.split):
        return a, None
    if a.project is not None and a.split != "project":
        return _problem("split")
    if a.against is not None and (a.figure not in stats_words.COMPARE_FIGURES or a.project is not None):
        return _problem("compare")
    if a.project is not None and a.figure not in stats_words.PROJECT_FIGURES:
        return _problem("project")
    if a.split != "none" and (a.figure not in stats_words.SPLIT_FIGURES or (a.figure == "effort" and a.split != "project")):
        return _problem("split")
    return a, None


def resolve(cfg, today: date, figure, words: dict | None = None, split: str = "none", top: int = 3) -> tuple[StatsAsk | None, dict | None]:
    """(the ask, None) or (None, {"problem": one of PROBLEMS, "candidates": [at most two configured names] for which_project}).
    `words` holds the owner's own words under `period`, `compare` and `project` only. Reads the config, never the database."""
    if not isinstance(figure, str) or figure not in stats.FIGURES:
        return _problem("not_a_stat")
    if words is None:
        words = {}
    if not isinstance(words, dict) or set(words) - set(WORD_KEYS):
        return _problem("not_a_stat")
    w = {}
    for k, v in words.items():
        w[k] = _word(v)
        if w[k] is None:
            return _problem("not_a_stat")
    if not isinstance(split, str) or split not in stats.SPLITS + stats.TAG_SPLITS:
        return _problem("split")
    top = top if type(top) is int and top in TOPS else 3
    if "period" in w:
        got = _span(cfg, today, w["period"])
        if isinstance(got, str):
            return _problem(got)
        period, frm, to = got
    else:
        period, frm, to = DEFAULT_SPAN.get(figure, "this_month"), None, None
    against = None
    if "compare" in w:
        against = _against(cfg, today, period, frm, to, w["compare"])
        if isinstance(against, str):
            return _problem(against)
        if _same(cfg, today, period, frm, to, against):
            return _problem("same")
    project = None
    if "project" in w:
        project, _loose, cands = views._pick(w["project"], views._projects(cfg))
        if project is None:
            if len(cands) >= 2:
                return _problem("which_project", candidates=[str(c) for c in cands[:CANDIDATES_MAX]])
            return _problem("no_project")
        if split == "none":
            split = "project"
    return _check(StatsAsk(figure, period, frm, to, against, split, project, top))


def follow(cfg, today: date, last: StatsAsk, what: str, span_words: str | None = None) -> tuple[StatsAsk | None, dict | None]:
    """A follow-up on the session's last ask: `span` (its figure for a new span; a comparison is not carried over, it was
    of the old span), `compare` (the last ask against `span_words`, or `before`), `split_project` (the last ask by project,
    no comparison and no one project). The same problems as `resolve`."""
    if not isinstance(last, StatsAsk) or what not in FOLLOWS:
        return _problem("not_a_stat")
    if what == "split_project":
        return _check(replace(last, split="project", project=None, against=None))
    words = _word(span_words)
    if words is None:
        return _problem("not_a_stat" if span_words is not None else "no_period")
    if what == "span":
        got = _span(cfg, today, words)
        if isinstance(got, str):
            return _problem(got)
        period, frm, to = got
        return _check(replace(last, period=period, frm=frm, to=to, against=None))
    against = _against(cfg, today, last.period, last.frm, last.to, words)
    if isinstance(against, str):
        return _problem(against)
    if _same(cfg, today, last.period, last.frm, last.to, against):
        return _problem("same")
    return _check(replace(last, against=against))


def understood(a: StatsAsk) -> dict:
    """What the model is handed back: ids and configured names only, never a day, a count or a person."""
    return {"figure": a.figure, "period": a.period, "compare": a.against is not None, "split": a.split, "project": a.project}


def to_json(a: StatsAsk) -> str:
    return json.dumps({"figure": a.figure, "period": a.period, "from": a.frm, "to": a.to,
                       "against": list(a.against) if a.against is not None else None,
                       "split": a.split, "project": a.project, "top": a.top}, sort_keys=True)


def _day_or_none(v) -> bool:
    if v is None:
        return True
    try:
        return isinstance(v, str) and date.fromisoformat(v).isoformat() == v
    except ValueError:
        return False


def from_json(s) -> StatsAsk | None:
    """The stored ask, or None for anything that is not one this module wrote."""
    try:
        d = json.loads(s)
        ag = d["against"]
        if ag is not None:
            if not (isinstance(ag, list) and len(ag) == 2 and _day_or_none(ag[0]) and ag[1] is not None and _day_or_none(ag[1])):
                return None
            ag = (ag[0], ag[1])
        a = StatsAsk(d["figure"], d["period"], d["from"], d["to"], ag, d["split"], d["project"], d["top"])
    except (TypeError, ValueError, KeyError):
        return None
    if a.figure not in stats.FIGURES or a.period not in D.PERIODS or a.split not in stats.SPLITS + stats.TAG_SPLITS \
            or not (_day_or_none(a.frm) and _day_or_none(a.to)) or type(a.top) is not int or a.top not in TOPS \
            or not (a.project is None or isinstance(a.project, str)):
        return None
    return a


def store(w, session_id: int, seq: int, by: str, a: StatsAsk) -> None:
    """One INSERT on the writer the caller holds; no commit (the caller commits)."""
    if by not in BY:
        raise ValueError(f"unknown by {by!r}")
    w.execute("INSERT INTO assistant_stats (session_id, seq, by, ask_json, at) VALUES (?, ?, ?, ?, ?)",
              (session_id, seq, by, to_json(a), now_iso()))


def last(conn, session_id: int) -> StatsAsk | None:
    """The session's newest stored ask."""
    r = conn.execute("SELECT ask_json FROM assistant_stats WHERE session_id = ? ORDER BY seq DESC, id DESC LIMIT 1",
                     (session_id,)).fetchone()
    return from_json(r[0]) if r is not None else None


_JUST = ("SELECT (SELECT max(seq) FROM aloud_turns WHERE session_id = ? AND how NOT IN ({})) "
         "= (SELECT max(seq) FROM assistant_stats WHERE session_id = ?)").format(", ".join(f"'{h}'" for h in UNANSWERED))


def just_answered(conn, session_id: int) -> bool:
    """Whether the session's newest answered turn (its `how` none of UNANSWERED) is the one its newest ask was stored for: a
    follow-up ("and last month?") builds on the last ask only then. ONE statement."""
    r = conn.execute(_JUST, (session_id, session_id)).fetchone()
    return bool(r[0]) if r is not None and r[0] is not None else False


def _params(a: StatsAsk, period: str, frm: str | None, to: str | None) -> dict:
    p = {"period": period, "from": frm if period == "custom" else None, "to": to if period == "custom" else None,
         "split": a.split, "figure": a.figure}
    panel = stats_words.FIGURE_PANELS.get(a.figure)
    if panel:
        p["panels"] = [panel]                     # the words read the figure's own panel only
    return p


def answer(cfg, today: date, a: StatsAsk, db_path) -> dict:
    """`stats_words.answer` for the ask: one `stats.read` on a `query_only` connection of its own (closed here), the span
    computed and, with a comparison, the comparison span as custom days on the same read. Writes nothing. A tag figure or a
    tag split is said as `st_tags_later` without a read. A refused answer is never stored by a caller."""
    ws = D.week_start(cfg)
    if _tags(a.figure, a.split):
        return stats_words.answer({}, a.figure, today, split=a.split, top=a.top, week_start=ws)
    conn = connect(db_path)
    try:
        conn.execute("PRAGMA query_only = ON")
        rec = stats.read(conn, cfg)
        res = stats.compute(rec, cfg, _params(a, a.period, a.frm, a.to), today)
        against = None
        if a.against is not None:
            against = stats.compute(rec, cfg, _params(a, "custom", a.against[0], a.against[1]), today)
        if any(_before_records(r) for r in (res, against) if r is not None):
            return stats_words.before_records(a.figure)
        return stats_words.answer(res, a.figure, today, split=a.split, top=a.top, against=against, project=a.project,
                                  week_start=ws)
    finally:
        conn.close()


def _before_records(res: dict) -> bool:
    """The span ends before the earliest day the data holds (1v fix pass): the range's last day as the engine used it against
    `coverage.earliest`, the earliest of the tasks' created, due and closed days (the day the engine clamps a custom span to).
    With no data at all, never."""
    to, earliest = res["range"].get("to"), res["coverage"].get("earliest")
    return bool(to and earliest) and str(to) < str(earliest)
