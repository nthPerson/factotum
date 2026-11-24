"""The session's own conversation (the assistant, stage 2, design §5.7 "One conversation record", the owner's D18; Planner's
call 15): one `chat_threads` row per voice session, origin `assistant`, named on the session row (`aloud_sessions.thread_id`)
and made at the session's first recorded turn, and two `chat_messages` per turn (what was heard or typed, and what was
said back), each with `via` (voice, typed, tap; `aloud` for a Claude turn's exchange) and `about` (the key of the task in
focus, "t:<id>", or of Review's item in front, "t:<id>" / "s:<n>"; NULL for none). The Chat tab does not list these
threads until plan 2B draws them read-only (`chat.threads(sessions=True)`), and `POST /api/chat/turn` refuses one (409):
nothing is ever typed into a session's thread from Chat.

What is stored is what the session itself stores already: the heard text at most `session.HEARD_CAP` characters (never
audio), the reply at most `session.SAID_CAP`; never a token, a nonce or a question's arguments. Task names said in a reply
may have come from others' text (a mail, Canvas): the turn's row in `aloud_turns` marks it (`said_others`), and `strip`
carries that mark as `others`.

`thread_of` and `record` write inside a write the caller began (`db.begin_write`; they begin one when none is open) and
never commit; `strip` only reads."""
from __future__ import annotations

import json
import re
import sqlite3

from ..db import begin_write, now_iso, rows
from . import confirm, session

ORIGIN = "assistant"
VIA = ("voice", "typed", "tap", "aloud")
TITLE = "Spoken session"
STRIP_HOWS_LEFT_OUT = ("hearing", "noise")        # a turn still being heard, or one that heard nothing: not on the strip
NOT_SAID_MAX, NOT_SAID_CAP = 20, 2000              # a Claude turn's sentences kept but not said: at most this many, this many characters
_CONTROL = re.compile(r"[\x00-\x1f\x7f\u2028\u2029\u0085]")


def thread_of(w: sqlite3.Connection, session_id: int) -> int:
    """The session's thread (`aloud_sessions.thread_id`), made now when it has none (or names a thread that is not a
    session thread any more): an `assistant` thread, its id written on the session row in the same write. ValueError for
    a session that does not exist. Inside the caller's write; no commit."""
    begin_write(w)
    r = w.execute("SELECT thread_id FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone()
    if r is None:
        raise ValueError("no such voice session")
    if r[0] is not None and w.execute("SELECT 1 FROM chat_threads WHERE id = ? AND origin = ?", (r[0], ORIGIN)).fetchone():
        return int(r[0])
    cur = w.execute("INSERT INTO chat_threads (title, origin, created_at) VALUES (?, ?, ?)", (TITLE, ORIGIN, now_iso()))
    w.execute("UPDATE aloud_sessions SET thread_id = ? WHERE id = ?", (cur.lastrowid, session_id))
    return int(cur.lastrowid)


def record(w: sqlite3.Connection, session_id: int, seq: int, *, heard: str | None, said: str | None, by: str, about: str | None,
           via: str, not_said: list[str] | None = None) -> None:
    """Turn `seq`'s exchange in the session's thread: what he said (role `user`) and what was said back (role
    `assistant`), each with `via` and `about`. `heard` is cut to session.HEARD_CAP characters and `said` to
    session.SAID_CAP. `by` is the turn's (voice, typed, tap) and must agree with `via` unless `via` is `aloud` (a Claude
    turn, whatever way its words came). `not_said` (a Claude turn: the model's sentences kept but NOT said, after a view or
    past the spoken limit) is marked on the assistant's message as `rejected_json` = {"seq", "not_said": [...]} (the
    sentences rejected for speech; the column a chat turn uses for proposals Factotum rejected, read as a list there, so an
    object is drawn as nothing by the Chat tab), each sentence on one line with no control character, at most
    NOT_SAID_MAX of them and NOT_SAID_CAP characters; none: NULL. ValueError for an unknown `via` or `by`. Inside the
    caller's write; no commit."""
    if via not in VIA:
        raise ValueError(f"unknown via {str(via)[:20]!r}")
    if by not in session.BY or (via != "aloud" and via != by):
        raise ValueError(f"unknown by {str(by)[:20]!r}")
    tid = thread_of(w, session_id)
    at = now_iso()
    about = about if isinstance(about, str) and about else None
    w.execute("INSERT INTO chat_messages (thread_id, role, text, created_at, via, about) VALUES (?, 'user', ?, ?, ?, ?)",
              (tid, str(heard or "")[:session.HEARD_CAP], at, via, about))
    kept, n = [], 0
    for x in not_said or ():
        x = " ".join(_CONTROL.sub(" ", str(x)).split())[:session.SAID_CAP]
        if x and len(kept) < NOT_SAID_MAX and n + len(x) <= NOT_SAID_CAP:
            kept.append(x)
            n += len(x)
    mark = json.dumps({"seq": int(seq), "not_said": kept}, ensure_ascii=False) if kept else None
    w.execute("INSERT INTO chat_messages (thread_id, role, text, created_at, via, about, rejected_json) VALUES (?, 'assistant', ?, ?, ?, ?, ?)",
              (tid, str(said or "")[:session.SAID_CAP], at, via, about, mark))


def _task_of(about) -> int | None:
    if isinstance(about, str) and about.startswith("t:") and about[2:].isdigit() and len(about) <= 18:
        return int(about[2:])
    return None


def strip(conn: sqlite3.Connection, session_id: int, n: int = 4) -> list[dict]:
    """The newest `n` turns of the session that heard something, oldest first, as the page's strip draws them: [{seq, by,
    heard, said, not_said, how, about, chips: [{id, name}], staged, others}]: `said` what was SAID (`aloud_turns.said`),
    `not_said` a Claude turn's sentences the assistant wrote but did not say (the thread's mark, `record`; [] for none),
    `about` the turn's focus or item key (`aloud_turns.front` where it is one), `chips` the task it was about with its name
    read now, `staged` whether the turn staged a change (matched or answered with a change of `confirm.CHANGES`; never a
    Claude turn's), `others` whether what was said carries others' words. Reads only (three statements)."""
    n = max(0, min(int(n), 50))
    got = rows(conn, "SELECT seq, by, heard, said, how, what, front, said_others FROM aloud_turns WHERE session_id = ? "
                     f"AND how NOT IN ({','.join('?' * len(STRIP_HOWS_LEFT_OUT))}) ORDER BY seq DESC LIMIT ?",
               (session_id, *STRIP_HOWS_LEFT_OUT, n))
    got.reverse()
    ids = sorted({i for i in (_task_of(r["front"]) for r in got) if i is not None})
    names = {r["id"]: r["name"] for r in rows(conn, f"SELECT id, name FROM tasks WHERE id IN ({','.join('?' * len(ids))})", ids)} if ids else {}
    quiet: dict[int, list] = {}
    reading: dict[int, str] = {}
    if any(r["how"] == "claude" for r in got):
        seqs = [r["seq"] for r in got if r["how"] == "claude"]
        for sq, label in conn.execute(f"SELECT seq, label FROM assistant_read WHERE session_id = ? AND kind = 'source' AND seq IN "
                                      f"({','.join('?' * len(seqs))}) ORDER BY id", (session_id, *seqs)):
            reading.setdefault(sq, label)               # stage 4: a turn that read one of his sources (the page draws "Reading {label}…")
        for (mk,) in conn.execute("SELECT m.rejected_json FROM chat_messages m JOIN aloud_sessions s ON s.thread_id = m.thread_id "
                                  "WHERE s.id = ? AND m.role = 'assistant' AND m.via = 'aloud' AND m.rejected_json IS NOT NULL "
                                  "ORDER BY m.id DESC LIMIT 200", (session_id,)):
            try:
                v = json.loads(mk)
            except (TypeError, ValueError):
                continue
            if isinstance(v, dict) and type(v.get("seq")) is int and isinstance(v.get("not_said"), list):
                quiet.setdefault(v["seq"], [str(x) for x in v["not_said"] if isinstance(x, str)])
    out = []
    for r in got:
        about = r["front"] if _task_of(r["front"]) is not None or (isinstance(r["front"], str) and r["front"].startswith("s:")) else None
        t = _task_of(about)
        out.append({"seq": r["seq"], "by": r["by"], "heard": r["heard"], "said": r["said"],
                    "not_said": quiet.get(r["seq"], []) if r["how"] == "claude" else [], "how": r["how"], "about": about,
                    "chips": [{"id": t, "name": names.get(t)}] if t is not None and t in names else [],
                    "staged": r["how"] in ("matched", "answered") and r["what"] in confirm.CHANGES,
                    "others": bool(r["said_others"])})
        if r["seq"] in reading:
            out[-1]["reading"] = reading[r["seq"]]          # only on a turn that read a source: its label, as data
    return out
