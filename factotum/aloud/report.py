"""What Review aloud's own records say: `python -m factotum aloud-report`. Reads `aloud_turns`, `aloud_sessions` and `runs`;
never audio (none is kept), and heard text only for turns that were not answers. `prune` is the nightly deletion of old turn
records (the scheduler's expire job), and `prune_assistant` the nightly deletion of what an ended voice session left beside
them (its chat thread, what its model was handed, its ended walks). Pure over a connection; the two prunes are the only
writers and the caller commits."""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from .. import kinds, usage, walk  # noqa: F401 (kinds: registers the walk kinds walk.prune_ended checks)
from ..db import begin_write

KEEP_DAYS = 90                       # file-only review.aloud.turns_keep_days (also bounds prune_assistant); 0 = never pruned
KEEP_MIN = 31                        # Usage looks back at most 30 days: nothing it counts is pruned
SHOWN = 20                           # sessions listed, newest first
UNMATCHED = ("not_understood", "noise", "claude")   # turns whose heard text is printed (never what = "echo")
HEARD_SHOWN = 40


def keep_days(cfg) -> int:
    """The configured days: an int in [KEEP_MIN, 3650], or 0 (never pruned); anything else is KEEP_DAYS."""
    node = cfg
    for part in ("review", "aloud", "turns_keep_days"):
        node = node.get(part) if isinstance(node, dict) else None
    if type(node) is not int:
        return KEEP_DAYS
    return node if node == 0 or KEEP_MIN <= node <= 3650 else KEEP_DAYS


def pct(values: list, p: float):
    """Nearest-rank percentile; None for an empty list."""
    if not values:
        return None
    v = sorted(values)
    return v[max(1, math.ceil(p / 100 * len(v))) - 1]


def _now(now):
    return now or datetime.now(timezone.utc)


def _iso(dt) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _spread(values: list) -> dict:
    vals = [v for v in values if v is not None]
    return {"n": len(vals), "median": pct(vals, 50), "p90": pct(vals, 90)}


def _lp(values: list) -> dict:
    vals = [v for v in values if v is not None]
    return {"n": len(vals), "min": min(vals) if vals else None, "p10": pct(vals, 10), "median": pct(vals, 50)}


def _stats(turns: list) -> dict:
    n = len(turns)

    def count(key):
        out: dict = {}
        for t in turns:
            out[t[key]] = out.get(t[key], 0) + 1
        return out

    def rate(k):
        return round(k / n, 3) if n else 0.0

    matched = [t for t in turns if t["how"] == "matched"]
    voice = [t for t in matched if t["by"] == "voice"]
    what: dict = {}
    for t in matched:
        what[t["what"]] = what.get(t["what"], 0) + 1
    ms = sorted(t["speech_ms"] for t in voice if t["speech_ms"] is not None)
    return {
        "turns": n,
        "by": {k: sum(1 for t in turns if t["by"] == k) for k in ("voice", "typed", "tap")},
        "how": count("how"), "what": what,
        "rates": {
            "noise": rate(sum(1 for t in turns if t["how"] == "noise" and t["what"] != "echo")),
            "echo": rate(sum(1 for t in turns if t["how"] == "noise" and t["what"] == "echo")),
            "late": rate(sum(1 for t in turns if t["what"] == "late")),
            "dropped": rate(sum(1 for t in turns if t["how"] == "dropped")),
            "heard_not_answer": rate(sum(1 for t in turns if t["how"] == "not_understood")),
            "asked_again": rate(sum(1 for t in turns if t["how"] == "asked" and t["what"] == "again")),
            "claude": rate(sum(1 for t in turns if t["how"] == "claude")),
        },
        "logprob": {"yes_no": _lp([t["logprob"] for t in voice if t["what"] in ("yes", "no")]),
                    "closes": _lp([t["logprob"] for t in voice if t["what"] in ("done", "drop")])},
        "speech_ms_matched": {"shortest": ms[:5], "median": pct(ms, 50)},
        "ms": {"hear_ms": _spread([t["hear_ms"] for t in turns]), "act_ms": _spread([t["act_ms"] for t in turns]),
               "first_ms": _spread([t["first_ms"] for t in turns]), "claude_ms": _spread([t["claude_ms"] for t in turns])},
    }


def report(conn, *, days: int | None = 30, session: int | None = None, now=None) -> dict:
    now = _now(now)
    since = _iso(now - timedelta(days=days)) if days else None
    cols = "session_id, seq, at, by, heard, how, what, logprob, speech_ms, hear_ms, act_ms, first_ms, claude_ms"
    if session is not None:
        turns = [dict(r) for r in conn.execute(f"SELECT {cols} FROM aloud_turns WHERE session_id = ? ORDER BY at, seq", (session,))]
        srows = [dict(r) for r in conn.execute("SELECT * FROM aloud_sessions WHERE id = ?", (session,))]
    else:
        turns = [dict(r) for r in conn.execute(f"SELECT {cols} FROM aloud_turns WHERE (? IS NULL OR at >= ?) ORDER BY at, seq", (since, since))]
        ids_in = sorted({t["session_id"] for t in turns})          # a session is listed when it has a turn inside the window
        ph0 = ",".join("?" * len(ids_in))
        srows = [dict(r) for r in conn.execute(f"SELECT * FROM aloud_sessions WHERE id IN ({ph0}) ORDER BY started_at DESC, id DESC", ids_in)] if ids_in else []
    total_sessions = len(srows)
    srows = srows[:SHOWN]
    by_session: dict = {}
    for t in turns:
        by_session.setdefault(t["session_id"], []).append(t)
    ids = [s["id"] for s in srows]
    spent: dict = {}
    if ids:
        ph = ",".join("?" * len(ids))
        for r in conn.execute(f"SELECT session, cost_usd FROM runs WHERE kind = 'aloud-turn' AND {usage.COUNTS} AND session IN ({ph})", [str(i) for i in ids]):
            s = spent.setdefault(int(r["session"]), {"cost": 0.0, "unknown": 0})
            if r["cost_usd"] is None:
                s["unknown"] += 1
            else:
                s["cost"] += r["cost_usd"]
    sessions = []
    for s in srows:
        c = spent.get(s["id"], {"cost": 0.0, "unknown": 0})
        sessions.append({**_stats(by_session.get(s["id"], [])), "id": s["id"], "started_at": s["started_at"], "device": s["device"],
                         "end_why": s["end_why"], "items_read": s["items_read"], "cost_usd": round(c["cost"], 4), "cost_unknown": c["unknown"]})
    heard = [{"session": t["session_id"], "seq": t["seq"], "how": t["how"], "what": t["what"], "heard": t["heard"]}
             for t in reversed(turns) if t["how"] in UNMATCHED and t["what"] != "echo" and t["heard"]][:HEARD_SHOWN]
    return {"window": {"days": days, "since": since, "session": session, "sessions": total_sessions, "shown": len(sessions)},
            "overall": _stats(turns), "sessions": sessions, "heard": heard}


def _ms(d: dict) -> str:
    return f"n={d['n']} median {d['median']} p90 {d['p90']}"


def _block(s: dict, label: str) -> list[str]:
    """A figure line is printed only when it has something to say (an n above 0, a non-empty list)."""
    r = s["rates"]
    out = [f"{label}: {s['turns']} turns (voice {s['by']['voice']}, typed {s['by']['typed']}, tap {s['by']['tap']})"]
    if s["how"]:
        out.append("  how: " + ", ".join(f"{k} {v}" for k, v in sorted(s["how"].items())))
    if s["what"]:
        out.append("  matched: " + ", ".join(f"{k} {v}" for k, v in sorted(s["what"].items(), key=lambda kv: str(kv[0]))))
    if s["turns"]:
        out.append("  rates: " + ", ".join(f"{k} {v:.3f}" for k, v in r.items()))
    for k, d in s["logprob"].items():
        if d["n"]:
            out.append(f"  logprob {k}: n={d['n']} min {d['min']} p10 {d['p10']} median {d['median']}")
    sm = s["speech_ms_matched"]
    if sm["shortest"]:
        out.append(f"  speech ms of matched voice turns: shortest {sm['shortest']} median {sm['median']}")
    ms = [f"{k} {_ms(v)}" for k, v in s["ms"].items() if v["n"]]
    if ms:
        out.append("  ms: " + "; ".join(ms))
    return out


def _tune_line(tune: dict, not_read: dict | None = None) -> str:
    line = "Values in use: " + ", ".join(f"{k} {v[0]} ({v[1]})" for k, v in tune.items())
    if not_read and not_read.get("names"):
        more = f" and {not_read['more']} more" if not_read.get("more") else ""
        line += "; Not read: " + ", ".join(not_read["names"]) + more
    return line


def text(rep: dict, tune: dict | None = None, not_read: dict | None = None) -> str:
    """`tune` is `aloud.tune.in_use(cfg)` when the caller has the config; one line of the values in force, ending with
    "Not read: <names>" when `not_read` (`aloud.tune.not_read(cfg)`) names keys under review.aloud.tune that nothing reads."""
    w = rep["window"]
    span = f"session {w['session']}" if w["session"] is not None else (f"the last {w['days']} days" if w["days"] else "all time")
    lines = [f"Review aloud, {span}: {w['sessions']} sessions (dollar figures are what the runs would cost at API prices, not a bill)"]
    if tune:
        lines.append(_tune_line(tune, not_read))
    lines += _block(rep["overall"], "Overall")
    if rep["sessions"]:
        lines.append(f"Sessions, newest first (showing {len(rep['sessions'])} of {w['sessions']}):")
    for s in rep["sessions"]:
        plus = "+" if s["cost_unknown"] else ""
        lines.append(f"- session {s['id']} {s['started_at']} device {s['device'] or '-'} ended {s['end_why'] or 'live'}; "
                     f"{s['turns']} turns, {s['items_read']} items read, ${s['cost_usd']:.2f}{plus}")
        lines += ["  " + x for x in _block(s, "turns")[1:]]
    if rep["heard"]:
        lines.append("Heard, not an answer (newest first):")
        for h in rep["heard"]:
            lines.append(f"- session {h['session']} #{h['seq']} {h['how']}/{h['what'] or '-'}: {' '.join(str(h['heard']).split())}")
    return "\n".join(lines)


def prune(conn, days: int, now=None) -> int:
    """Delete the turn records of ENDED sessions older than `days`; the caller commits."""
    cut = _iso(_now(now) - timedelta(days=days))
    cur = conn.execute("DELETE FROM aloud_turns WHERE at < ? AND session_id IN (SELECT id FROM aloud_sessions WHERE ended_at IS NOT NULL)", (cut,))
    return cur.rowcount


ASSISTANT_PRUNED = ("threads", "messages", "seen", "read", "walks", "stats")
SESSION_WALKS = ("list", "one")      # a session's own walks; Review's (kind `review`, shared) is never pruned
# The sessions that ENDED before the cut (a NULL `ended_at`, a live session or one that never ended, compares as nothing).
_OLD = "SELECT id FROM aloud_sessions WHERE ended_at < ?"
# A session thread pruned: origin `assistant`, named by a session that ended before the cut, and named by no session that is
# live or ended at or after it (one thread per session, convo.thread_of; the second half holds should that ever change; its
# `thread_id IS NOT NULL` is needed: a NULL in a NOT IN list would make it name nothing).
_OLD_THREADS = ("SELECT t.id FROM chat_threads t WHERE t.origin = 'assistant' "
                "AND t.id IN (SELECT thread_id FROM aloud_sessions WHERE ended_at < ?) "
                "AND t.id NOT IN (SELECT thread_id FROM aloud_sessions WHERE thread_id IS NOT NULL AND (ended_at IS NULL OR ended_at >= ?))")


def prune_assistant(conn, days: int, now=None) -> dict:
    """Delete what a voice session that ENDED more than `days` ago left beside its turns: its chat thread (origin
    `assistant` only) with that thread's messages first, its `assistant_seen`, `assistant_read` and `assistant_stats` rows, and
    its ended walks of kind `list` / `one` with their items (`walk.prune_ended`); the session row stays, its `thread_id` set NULL
    once its thread is gone. A live session, a session ended at or after the cut, Review's walks and a thread of any other origin
    are never touched. {"threads", "messages", "seen", "read", "walks", "stats"}: the rows deleted of each. Inside one write the
    caller began or this begins (no commit: the caller commits)."""
    cut = _iso(_now(now) - timedelta(days=days))
    out = dict.fromkeys(ASSISTANT_PRUNED, 0)
    begin_write(conn)
    out["messages"] = conn.execute(f"DELETE FROM chat_messages WHERE thread_id IN ({_OLD_THREADS})", (cut, cut)).rowcount
    out["threads"] = conn.execute(f"DELETE FROM chat_threads WHERE id IN ({_OLD_THREADS})", (cut, cut)).rowcount
    conn.execute("UPDATE aloud_sessions SET thread_id = NULL WHERE ended_at < ? AND thread_id NOT IN (SELECT id FROM chat_threads)", (cut,))
    out["seen"] = conn.execute(f"DELETE FROM assistant_seen WHERE session_id IN ({_OLD})", (cut,)).rowcount
    out["read"] = conn.execute(f"DELETE FROM assistant_read WHERE session_id IN ({_OLD})", (cut,)).rowcount
    out["stats"] = conn.execute(f"DELETE FROM assistant_stats WHERE session_id IN ({_OLD})", (cut,)).rowcount
    out["walks"] = walk.prune_ended(conn, SESSION_WALKS, cut)
    return out
