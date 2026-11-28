"""What Claude runs cost and used, by feature and by the owner's day. Reads `runs` only; writes nothing."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from . import config as C
from .db import get_settings

FEATURES = {"sync-file": "Recordings", "mail-triage": "Mail triage", "planner-morning": "Planner", "today-summary": "Today summary",
            "chat-turn": "Chat and card conversations", "ripple": "Ripples", "filing": "Filing", "check": "Checks", "aloud-turn": "Review aloud",
            "lookup": "Web lookups", "handoff": "Hand-offs to Claude Code",
            "tagging": "Tagging", "highlight": "Highlights"}
LOOKUPS = "Web lookups"
SEARCH_FEE_UNKNOWN = "search_fee_unknown"     # whether a web search's own fee is inside the reported cost is not known (design §5.18)

# Which `runs` rows are Claude's, for every table here (B8: one predicate): a Claude process ran (`claude = 1`), or an older
# build left the flag NULL and the row has a cost above zero. A flag of 0 never counts.
COUNTS = "(claude = 1 OR (claude IS NULL AND cost_usd > 0))"
COUNTS_R = COUNTS.replace("claude", "r.claude").replace("cost_usd", "r.cost_usd")      # the same, on `runs r`

SUMS = ("runs", "failed", "cost_usd", "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "seconds", "untracked", "unknown_cost")


def _zone(cfg: dict):
    try:
        return ZoneInfo(str(C.get(cfg, "owner.timezone", "UTC")))
    except Exception:
        return timezone.utc


def _blank() -> dict:
    return {"runs": 0, "failed": 0, "cost_usd": 0.0, "input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0, "cache_write_tokens": 0, "seconds": 0.0, "untracked": 0,
            "unknown_cost": 0}


def _add(into: dict, r) -> None:
    into["runs"] += 1
    into["failed"] += 0 if r["ok"] else 1
    into["cost_usd"] += float(r["cost_usd"] or 0)
    for k in ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens"):
        into[k] += int(r[k] or 0)
    into["seconds"] += (r["duration_ms"] or 0) / 1000
    into["untracked"] += 1 if r["input_tokens"] is None else 0
    # a run that failed without reporting anything (a timeout, a crash), or a killed turn that kept only the tokens its stream
    # showed (cost NULL, A7): its cost is not known, which is not $0
    into["unknown_cost"] += 1 if not r["ok"] and (r["cost_usd"] is None or (not float(r["cost_usd"] or 0) and r["input_tokens"] is None)) else 0


def _tokens(d: dict) -> int:
    return d["input_tokens"] + d["output_tokens"] + d["cache_read_tokens"] + d["cache_write_tokens"]


def _day_of(started: str, tz) -> date | None:
    try:
        d = datetime.fromisoformat(str(started).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(tz).date()


def _window(cfg: dict, days: int, now: datetime | None):
    """(days, zone, today, first day, `since`): the owner's days, and the UTC instant a row's start is read from."""
    days = days if days in (7, 30) else 7
    tz = _zone(cfg)
    if now is None:
        now = datetime.now(tz)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)          # a naive time is UTC, as a naive started_at is
    today = now.astimezone(tz).date()
    first = today - timedelta(days=days - 1)
    # Only the window's rows are read: from the owner's midnight on its first day, in UTC, less a day so a row
    # written with another offset or none is still read; the day of each row is then decided exactly below.
    since = (datetime.combine(first, time(0), tzinfo=tz).astimezone(timezone.utc) - timedelta(days=1)).replace(microsecond=0).isoformat()
    return days, tz, today, first, since


def summary(conn, cfg: dict, days: int, now: datetime | None = None) -> dict:
    days, tz, today, first, since = _window(cfg, days, now)
    by_day = {(first + timedelta(days=i)).isoformat(): {"day": (first + timedelta(days=i)).isoformat(), "runs": 0, "cost_usd": 0.0, "tokens": 0} for i in range(days)}
    feats: dict[str, dict] = {}
    total = _blank()
    today_d = {"runs": 0, "cost_usd": 0.0}
    cur = conn.execute("SELECT kind, started_at, duration_ms, cost_usd, ok, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens FROM runs "
                       f"WHERE started_at >= ? AND {COUNTS}", (since,))
    for r in cur.fetchall():
        d = _day_of(r["started_at"], tz)
        if d is None or not (first <= d <= today):
            continue
        f = feats.setdefault(FEATURES.get(r["kind"], r["kind"]), _blank())
        _add(f, r)
        _add(total, r)
        bd = by_day[d.isoformat()]
        bd["runs"] += 1
        bd["cost_usd"] += float(r["cost_usd"] or 0)
        bd["tokens"] += sum(int(r[k] or 0) for k in ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens"))
        if d == today:
            today_d["runs"] += 1
            today_d["cost_usd"] += float(r["cost_usd"] or 0)
    out = [dict(feature=n, **v) for n, v in sorted(feats.items(), key=lambda kv: -kv[1]["cost_usd"])]
    for f in out:                                 # stage 4: the web lookups' searches and fetches, from `lookups`, and the note
        if f["feature"] == LOOKUPS:
            f["searches"], f["fetches"] = _lookup_counts(conn, tz, first, today, since)
            f["note"] = SEARCH_FEE_UNKNOWN
    return {"days": days, "complete_since": get_settings(conn).get("state.usage.complete_since"), "features": out,
            "by_day": list(by_day.values()), "total": total, "today": today_d}


def _lookup_counts(conn, tz, first: date, today: date, since: str) -> tuple[int, int]:
    """(searches, fetches) of the lookups whose reader started within the window's days (the owner's)."""
    n_s = n_f = 0
    for r in conn.execute("SELECT started_at, searches, fetches FROM lookups WHERE started_at >= ?", (since,)).fetchall():
        d = _day_of(r[0], tz)
        if d is not None and first <= d <= today:
            n_s += int(r[1] or 0)
            n_f += int(r[2] or 0)
    return n_s, n_f


SESSIONS_SHOWN = 20


def sessions(conn, cfg: dict, days: int, now: datetime | None = None, *, more: list | None = None) -> list[dict]:
    """The window's Review aloud sessions, newest first, at most SESSIONS_SHOWN (`more`, when given, gets the number left out):
    its sentences (turns handed to Claude that reached a Claude run, B8), `not_run` (turns handed to Claude that never ran one: no
    program, a failed start), short answers (turns Python took), and what its `aloud-turn` runs cost, counted by the same
    predicate as `summary` (COUNTS). Reads only, in four queries however many sessions there are."""
    days, tz, today, first, since = _window(cfg, days, now)
    rows = [r for r in conn.execute("SELECT id, started_at, device, items_read, ended_at, last_at FROM aloud_sessions WHERE started_at >= ? ORDER BY started_at DESC, id DESC", (since,)).fetchall()
            if (d := _day_of(r["started_at"], tz)) is not None and first <= d <= today]
    if more is not None:
        more.append(max(0, len(rows) - SESSIONS_SHOWN))
    rows = rows[:SESSIONS_SHOWN]
    if not rows:
        return []
    ids = [r["id"] for r in rows]
    ph = ",".join("?" * len(ids))
    counts: dict[int, dict] = {}
    for r in conn.execute(f"SELECT t.session_id, CASE WHEN t.how = 'claude' AND NOT EXISTS (SELECT 1 FROM runs r WHERE r.id = t.run_id AND "
                          f"{COUNTS_R}) "
                          f"THEN 'not_run' ELSE t.how END AS how, COUNT(*) AS n FROM aloud_turns t WHERE t.session_id IN ({ph}) "
                          f"AND t.how IN ('claude', 'matched', 'answered') GROUP BY 1, 2", ids):
        counts.setdefault(r["session_id"], {})[r["how"]] = r["n"]
    keys = {str(i): i for i in ids}
    spent: dict[int, dict] = {}
    for r in conn.execute(f"SELECT session, ok, cost_usd, duration_ms, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens FROM runs WHERE kind = 'aloud-turn' AND {COUNTS} AND session IN ({ph})", list(keys)):
        _add(spent.setdefault(keys[r["session"]], _blank()), r)
    out = []
    for r in rows:
        at = datetime.fromisoformat(str(r["started_at"]).replace("Z", "+00:00"))
        at = (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).astimezone(tz)
        c, s = counts.get(r["id"], {}), spent.get(r["id"]) or _blank()
        try:
            a = datetime.fromisoformat(str(r["started_at"]).replace("Z", "+00:00"))
            b = datetime.fromisoformat(str(r["ended_at"] or r["last_at"]).replace("Z", "+00:00"))
            minutes = round(max(0.0, (b - a).total_seconds()) / 60, 1)
        except (ValueError, TypeError):
            minutes = 0.0
        out.append({"id": r["id"], "started_at": r["started_at"], "day": at.date().isoformat(), "clock": at.strftime("%H:%M"), "device": r["device"], "minutes": minutes, "sentences": c.get("claude", 0), "not_run": c.get("not_run", 0),
                    "short": c.get("matched", 0) + c.get("answered", 0), "items_read": r["items_read"], "cost_usd": s["cost_usd"],
                    "unknown_cost": s["unknown_cost"], "seconds": s["seconds"]})
    return out
