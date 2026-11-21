"""What Claude runs cost and used, by feature and by the owner's day. Reads `runs` only; writes nothing."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from . import config as C
from .db import get_settings

FEATURES = {"sync-file": "Recordings", "mail-triage": "Mail triage", "planner-morning": "Planner", "today-summary": "Today summary",
            "chat-turn": "Chat and card conversations", "ripple": "Ripples", "filing": "Filing", "check": "Checks", "aloud-turn": "Review aloud"}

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
    # a run that failed without reporting anything (a timeout, a crash): its cost is not known, which is not $0
    into["unknown_cost"] += 1 if not r["ok"] and not float(r["cost_usd"] or 0) and r["input_tokens"] is None else 0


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


def summary(conn, cfg: dict, days: int, now: datetime | None = None) -> dict:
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
    by_day = {(first + timedelta(days=i)).isoformat(): {"day": (first + timedelta(days=i)).isoformat(), "runs": 0, "cost_usd": 0.0, "tokens": 0} for i in range(days)}
    feats: dict[str, dict] = {}
    total = _blank()
    today_d = {"runs": 0, "cost_usd": 0.0}
    cur = conn.execute("SELECT kind, started_at, duration_ms, cost_usd, ok, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens FROM runs "
                       "WHERE started_at >= ? AND (claude = 1 OR (claude IS NULL AND cost_usd > 0))", (since,))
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
    return {"days": days, "complete_since": get_settings(conn).get("state.usage.complete_since"), "features": out,
            "by_day": list(by_day.values()), "total": total, "today": today_d}
