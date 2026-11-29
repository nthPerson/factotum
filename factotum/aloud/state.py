"""The state an utterance is matched in (the assistant, stage 2, design §5.5): `MatchState`, read from the voice session
by `state_of`, which only reads. `match.match_in` takes it; it decides what a word means (Review's item and its options,
the open question, the focus, the working list, the configured projects). Pure data: nothing here writes, speaks or runs
a model.

Review mode is today's: for a session in Review mode, or one started for Review only (`assist_ok` 0, Planner's call 2),
`review` is what `turns.take` hands `match` (the state drawn from the turn's `front` and the options of that item in the
live pass, `review_pass.entry`), and no function of `walk` or `focus` is called and `walks` is not read (the Global
Constraints' "no public walk function on Review's path"). The focus and the working list are read only in Assist mode."""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date

from .. import config as C, definitions, review_pass, stats_voice, views
from . import focus as F, match as M, session as S

QUESTION_KINDS = ("decide", "apply", "heard", "day", "choice", "lookup", "note")   # lookup, note: stage 4, stored as a choice is (Planner's call 5)


@dataclass(frozen=True)
class MatchState:
    mode: str                  # review | assist
    assist_ok: bool
    question: str | None       # decide | apply | heard | day | choice | lookup
    review: dict | None        # {state, options} as turns.take builds them, in Review mode
    focus: dict | None         # {kind: "task", open: bool, heard: bool}
    list: dict | None          # {n, read, page_left: bool, view, takes_window: bool}
    stepping: bool             # the working list is live and stepping (stage 3), whatever the current walk
    card: dict | None          # {id, kind, heard} of the card just said (`card_said_json`) while it waits (stage 3), else None
    projects: dict[str, str]   # normalised exact names and heard_as aliases → the configured name
    finding: dict | None = None    # stage 4, Assist mode: {id, just, heard} of the finding "add that to the task" means
                                   # (`cards.last_finding`: the card just said when a finding, else the session's newest said)
    stats: bool = False            # task stats 1v: a stats answer was the session's newest answered turn
                                   # (`stats_voice.just_answered`), read ONLY for a session with assist_ok 1, in both modes
    week_start: int = 0            # definitions.week_start(cfg), for the span reader (no SQL)
    spans: tuple = ()              # definitions.named_spans(cfg), for the span reader (no SQL)
    screen: dict | None = None     # calendar edit and Talk (2026-11-28): the screen the turn was said from ({from, to, day},
                                   # `api.say_body`), put on by `assist._turn` in Assist mode only; never read by `state_of`.
                                   # The matcher takes a screen word only when the turn carries a screen (the lead's ruling after V1's review:
                                   # off the Calendar tab "that day" still reaches Claude)


def projects_of(cfg: dict) -> dict[str, str]:
    """{key: configured name} for every configured project and each of its `heard_as` aliases, each key through
    `match.project_key`, and the name's "/" and "." also read as spaces ("Diagram/Doc" said "diagram doc"). A key that two
    projects would share is dropped (neither is guessed); an empty key is never one."""
    seen: dict[str, set[str]] = {}
    names = [p.get("name") for p in (C.get(cfg, "taxonomy.projects", []) or []) if isinstance(p, dict)]
    aliases = definitions.heard_as(cfg)
    for name in names:
        if not isinstance(name, str) or not name.strip():
            continue
        forms = {name, name.replace("/", " ").replace(".", " ")} | set(aliases.get(name) or [])
        for f in forms:
            k = M.project_key(f)
            if k:
                seen.setdefault(k, set()).add(name)
    return {k: next(iter(v)) for k, v in seen.items() if len(v) == 1}


def _empty(cfg: dict) -> MatchState:
    """A state that matches nothing new: Review's table with no item (a session that ended, or none)."""
    return MatchState(mode="review", assist_ok=False, question=None, review={"state": "none", "options": None}, focus=None,
                      list=None, stepping=False, card=None, projects=projects_of(cfg))


def _question(raw) -> str | None:
    """The stored question's kind when it is one a turn can answer (today's checks, `turns._valid_question`, for decide,
    apply, heard and day; a choice needs its seq; a lookup its seq, its lookup id and its token), else None."""
    if not isinstance(raw, dict):
        return None
    if raw.get("kind") == "choice":
        return "choice" if type(raw.get("seq")) is int else None
    if raw.get("kind") == "lookup":                       # a web lookup asked of him (stage 4): its seq, its lookup, its token
        ok = type(raw.get("seq")) is int and type(raw.get("lookup")) is int and isinstance(raw.get("token"), str) and raw["token"]
        return "lookup" if ok else None
    if raw.get("kind") == "note":                         # a note from a finding asked of him (stage 4): its seq, card, task, token
        ok = (type(raw.get("seq")) is int and type(raw.get("card")) is int and type(raw.get("task")) is int
              and isinstance(raw.get("token"), str) and raw["token"])
        return "note" if ok else None
    from . import turns                                  # at call time: turns may import this module
    q = turns._valid_question(raw)
    return q["kind"] if q is not None and q["kind"] in QUESTION_KINDS else None


def _review(conn: sqlite3.Connection, cfg: dict, today: date, front) -> dict:
    """{state, options} exactly as `turns._turn` builds what it hands `match` for this front."""
    key = front if isinstance(front, str) and front and front not in ("end", "empty", "none") and not front.startswith("checkpoint:") else None
    e = review_pass.entry(conn, cfg, today, key) if key else None
    state = "checkpoint" if isinstance(front, str) and front.startswith("checkpoint:") else ("item" if key else (front or "none"))
    return {"state": state, "options": (e.get("spoken") or {}).get("options") if e else None}


def _working_list(conn: sqlite3.Connection, walk_id) -> tuple[dict | None, bool]:
    """({n, read, page_left, view, takes_window} of the working list (`list_walk_id`), live or ended (its places still
    resolve, `focus.goto`), or None when there is none; whether it is live and stepping (stage 3)), in ONE statement
    whatever its length."""
    if walk_id is None:
        return None, False
    r = conn.execute("SELECT w.view_json, (SELECT COUNT(*) FROM walk_items i WHERE i.walk_id = w.id),"
                     " (SELECT COUNT(*) FROM walk_items i WHERE i.walk_id = w.id AND i.read_at IS NOT NULL),"
                     " w.stepping = 1 AND w.ended_at IS NULL"
                     " FROM walks w WHERE w.id = ? AND w.kind = 'list'", (walk_id,)).fetchone()
    if r is None or not r[1]:
        return None, False
    try:
        v = json.loads(r[0]) if r[0] else None
    except ValueError:
        v = None
    name = v.get("view") if isinstance(v, dict) and v.get("view") in views.VIEWS else None
    spec = views.VIEWS.get(name) or {}
    return ({"n": r[1], "read": r[2], "page_left": r[2] < r[1], "view": name,
             "takes_window": "window" in tuple(spec.get("needs", ())) + tuple(spec.get("takes", ()))}, bool(r[3]))


def state_of(conn: sqlite3.Connection, cfg: dict, today: date, session_id: int, *, front=None) -> MatchState:
    """The session's state for one utterance. Reads only (works on `PRAGMA query_only = ON`) and never raises for a
    session that ended or does not exist (a state that matches nothing new: `assist_ok` False, no item), nor for a walk that
    ended (no focus).

    Review mode (`mode` 'review', or `assist_ok` 0): `review` from `front` as `turns.take` builds it, `question` the stored
    question's kind. `question` is the kind STORED: a turn answers it only when it names it (`showing`), so the caller
    replaces it with None when the turn does not (`dataclasses.replace`), and marks Claude's own question with
    `review["asked"] = True`, as turns does today (`claude_q`).

    Assist mode: `focus` from `focus.current` (the only reader of the focus) and the task's status; `list` the WORKING list
    (the one he heard: a pending one is not it, W8); `stepping` whether that list is live and stepping (stage 3: a tapped
    task between does not end it); `review` None; `card` the card just said while it waits (stage 3)."""
    try:
        r = conn.execute(_ROW, (session_id,)).fetchone()
    except sqlite3.Error:
        try:                                             # a file without task stats 1v's table: the row as before, no flag
            r = conn.execute(_ROW_BEFORE, (session_id,)).fetchone()
            r = None if r is None else tuple(r) + (None,)
        except sqlite3.Error:
            return _empty(cfg)
    if r is None or r[2]:
        return _empty(cfg)
    mode, assist_ok, _, _, list_walk_id, card_said, just = r
    try:
        raw = S.question(conn, session_id)
    except sqlite3.Error:
        raw = None
    question = _question(raw)
    projects = projects_of(cfg)
    if mode != "assist" or not assist_ok:
        ok = bool(assist_ok) and mode == "review"
        return MatchState(mode="review", assist_ok=ok, question=question,
                          review=_review(conn, cfg, today, front), focus=None, list=None, stepping=False, card=None,
                          projects=projects, **(_stats_state(cfg, just) if ok else {}))
    foc = None
    cur = F.current(conn, cfg, today, session_id)
    if cur is not None:
        t = conn.execute("SELECT status FROM tasks WHERE id = ?", (cur["task_id"],)).fetchone() if cur["task_id"] is not None else None
        foc = {"kind": "task", "open": bool(t and t[0] == "open"), "heard": bool(cur["heard"])}
    lst, stepping = _working_list(conn, list_walk_id)
    return MatchState(mode="assist", assist_ok=True, question=question, review=None, focus=foc,
                      list=lst, stepping=stepping, card=_card(conn, card_said), projects=projects,
                      finding=_finding(conn, session_id), **_stats_state(cfg, just))


_ROW_BEFORE = "SELECT mode, assist_ok, ended_at, question_json, list_walk_id, card_said_json FROM aloud_sessions WHERE id = ?"
# Task stats 1v: `stats_voice.just_answered`'s comparison (the session's newest answered turn is the one its newest stats ask
# was stored for; the same UNANSWERED), folded into the session row's one read and computed only for a session with
# assist_ok 1 (a CASE branch is evaluated only when taken), so state_of makes no statement more than before
# (tests/test_assist_match.py::test_state_of_reads_only's bound) and a Review-only session's row reads nothing new. A test
# holds the flag equal to `just_answered` (tests/test_stats_voice_fast.py).
_ROW = ("SELECT s.mode, s.assist_ok, s.ended_at, s.question_json, s.list_walk_id, s.card_said_json, "
        "CASE WHEN s.assist_ok = 1 THEN "
        "(SELECT max(seq) FROM aloud_turns WHERE session_id = s.id AND how NOT IN ({})) "
        "= (SELECT max(seq) FROM assistant_stats WHERE session_id = s.id) END "
        "FROM aloud_sessions s WHERE s.id = ?").format(", ".join(f"'{h}'" for h in stats_voice.UNANSWERED))


def _stats_state(cfg: dict, just) -> dict:
    """The stats fields of a session that may leave Review (task stats 1v): whether a stats answer was its newest answered
    turn (`just`, the flag `_ROW` read; NULL when either side has none), and the span reader's week start and named spans
    (no SQL)."""
    return {"stats": bool(just), "week_start": definitions.week_start(cfg), "spans": definitions.named_spans(cfg)}


def _finding(conn: sqlite3.Connection, session_id: int) -> dict | None:
    """{id, just, heard} of the finding "add that to the task" means (`cards.last_finding`), or None: `just` when it is the
    card just said, `heard` when its announcement was heard to the end (`heard_at`)."""
    from .. import cards
    cid = cards.last_finding(conn, session_id)
    c = cards.get(conn, cid) if cid is not None else None
    if c is None:
        return None
    return {"id": cid, "just": cards.last_named(conn, session_id) == cid, "heard": c["heard_at"] is not None}


def _card(conn: sqlite3.Connection, raw) -> dict | None:
    """{id, kind, heard} of the card the session said last (`card_said_json`), while that card waits (an accepted card whose
    batch was undone waits again: `cards.get`); None otherwise. One statement, and only when a card was said."""
    if not raw:
        return None
    try:
        said = json.loads(raw)
    except (TypeError, ValueError):
        return None
    cid = said.get("id") if isinstance(said, dict) else None
    if type(cid) is not int:
        return None
    from .. import cards                                 # at call time: a module of the server's, read only here
    c = cards.get(conn, cid)
    if c is None or c["state"] != "waiting":
        return None
    return {"id": cid, "kind": c["kind"], "heard": c["heard_at"] is not None}
