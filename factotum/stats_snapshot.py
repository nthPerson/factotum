"""Task stats, stage 1a: the nightly snapshot and the day's activity counts (design §7). Numbers and classes only: no task
text, no person, nothing copied from a text column. `take` writes `stats_days`, `stats_day_counts` and `stats_day_tasks` and
never commits (the scheduler's `_run` does); it is run on the line before `expire`, so the open list is the day's, not the
night's after fading."""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta, timezone

from . import cards, config as C, definitions, egress, followups, lifecycle, plans, relations, review_queue
from .aloud import report
from .db import rows

FILL_MAX = 30                                  # an event day is filled late at most this many days back
V = 1


def _stats_view(stats):
    """The `stats` subtree without what is no figure's and may name a place (stage 2): `stats.publish` (the folder, the
    repository, its label, the site's address, the theme) and the public page's `title` and `intro`. A subtree without them
    is returned as it is."""
    if not isinstance(stats, dict):
        return stats
    out = {k: v for k, v in stats.items() if k != "publish"}
    if isinstance(out.get("public"), dict):
        out["public"] = {k: v for k, v in out["public"].items() if k not in ("title", "intro")}
    return out


def config_view(cfg: dict) -> dict:
    """The allowlisted values the stats read; never a secret, a description or an alias."""
    projects = []
    for p in C.get(cfg, "taxonomy.projects", None) or []:
        if not isinstance(p, dict):
            continue
        e = {"name": p.get("name"), "area": p.get("area"), "weight": p.get("weight")}
        for k in ("public", "resume"):
            if k in p:
                e[k] = p[k]
        projects.append(e)
    return {"taxonomy.projects": projects, "taxonomy.effort_minutes": C.get(cfg, "taxonomy.effort_minutes", None),
            "stats": _stats_view(C.get(cfg, "stats", None)), "review.followups": C.get(cfg, "review.followups", None),
            "lifecycle": C.get(cfg, "lifecycle", None), "scoring": C.get(cfg, "scoring", None)}


def fill_horizon(cfg: dict) -> int:
    """Days back whose event rows are certainly all still there (the shortest keep, less one), 1 to FILL_MAX."""
    h = min(report.keep_days(cfg) or 3650, cards.keep_days(cfg), egress.KEEP_DAYS) - 1
    return max(1, min(FILL_MAX, h))


def _zone(cfg):
    return definitions.owner_zone(cfg) or timezone.utc


def _day_of(stamp, zone) -> date | None:
    """The owner's day of a stored UTC stamp (a stamp with no offset is UTC), or None for what is not one."""
    if not isinstance(stamp, str):
        return None
    try:
        at = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return at.astimezone(zone).date()


def _add(d: dict, *path) -> None:
    for k in path[:-1]:
        d = d.setdefault(k, {})
    d[path[-1]] = d.get(path[-1], 0) + 1


def _activity(conn, cfg: dict, days: list[date], day: date) -> dict[date, dict]:
    """Counts of each wanted day, from the tables' category columns and stamps only (never a text column)."""
    zone, want = _zone(cfg), set(days)
    out = {d: {"v": V, "counted_at": None, "late": d + timedelta(days=1) < day, "sessions": {}, "turns": {"by": {}, "how": {}},
               "items_read": 0, "cards": {"made": {}, "accepted": 0, "discarded": 0, "expired": 0},
               "lookups": {"asked": 0, "asked_first": 0, "sent": 0, "ended": {}}, "egress": {"kind": {}, "confirmed_by": {}},
               "review_sittings": 0} for d in days}
    cut = (min(days) - timedelta(days=1)).isoformat()                 # a stamp's UTC date is within a day of its owner's day

    def each(sql, _n):
        for r in conn.execute(sql, (cut,)):
            d = _day_of(r[0], zone)
            if d in want:
                yield d, r

    for d, r in each("SELECT started_at, mode, items_read FROM aloud_sessions WHERE started_at >= ?", 3):
        _add(out[d], "sessions", r[1] or "review")
        out[d]["items_read"] += int(r[2] or 0)
    for d, r in each("SELECT at, by, how FROM aloud_turns WHERE at >= ?", 3):
        _add(out[d], "turns", "by", r[1])
        _add(out[d], "turns", "how", r[2])
    for d, r in each("SELECT made_at, kind FROM cards WHERE made_at >= ?", 2):
        _add(out[d], "cards", "made", r[1])
    for d, r in each("SELECT decided_at, state, decided_how FROM cards WHERE decided_at >= ?", 3):
        if r[2] == "expired":
            out[d]["cards"]["expired"] += 1
        elif r[1] == "accepted":
            out[d]["cards"]["accepted"] += 1
        elif r[1] == "discarded":
            out[d]["cards"]["discarded"] += 1
    for d, r in each("SELECT asked_at, state, confirmed_by, confirmed_at FROM lookups WHERE asked_at >= ?", 4):
        lk = out[d]["lookups"]
        lk["asked"] += 1
        if r[2] in ("said", "tap"):
            lk["asked_first"] += 1
        if r[3]:
            lk["sent"] += 1
        if r[1] not in ("asking", "queued", "running"):
            lk["ended"][r[1]] = lk["ended"].get(r[1], 0) + 1
    for d, r in each("SELECT at, kind, confirmed_by FROM egress WHERE at >= ?", 3):
        _add(out[d], "egress", "kind", r[1])
        _add(out[d], "egress", "confirmed_by", r[2])
    for d, r in each("SELECT started_at FROM walks WHERE kind = 'review' AND started_at >= ?", 1):
        out[d]["review_sittings"] += 1
    return out


def _scope_counts(tasks: list[dict], done: list[dict], reasons: dict[int, list[str]], day: date, cfg: dict, sizes: list[str]) -> dict:
    c = {k: 0 for k in ("open", "open_firm", "overdue", "slipped", "due_today", "due_7", "later", "waits_person", "waits_task", "top",
                        "longterm", "multistep_open", "unsized", "review_queue", "fading_soon", "last_call")}
    c["open_by_size"] = {s: 0 for s in sizes}
    c["finished_time"] = {s: {"answered": 0, "unanswered": 0} for s in sizes}
    c["review_reasons"] = {}
    for t in tasks:
        cl = definitions.due_class(t, day, cfg)
        rel = t.get("rel") or {}
        c["open"] += 1
        c["open_firm"] += 1 if t.get("hard") and t.get("due") else 0
        c["overdue"] += cl == "overdue"
        c["slipped"] += cl == "slipped"
        c["due_today"] += cl == "today"
        c["due_7"] += cl in ("today", "tomorrow", "week")
        c["later"] += bool(definitions.is_later(t, day))
        task_wait = bool(rel.get("waits_on_open"))
        c["waits_task"] += task_wait
        c["waits_person"] += bool(t.get("waiting_on")) and not task_wait
        c["top"] += definitions.top_rank(t) is not None
        c["longterm"] += bool(lifecycle.is_long_term(t, cfg))
        c["multistep_open"] += int(rel.get("steps_open") or 0) >= 2
        if t.get("effort") in c["open_by_size"]:
            c["open_by_size"][t["effort"]] += 1
        else:
            c["unsized"] += 1
        rs = reasons.get(t["id"])
        if rs is not None:
            c["review_queue"] += 1
            for r in rs:
                c["review_reasons"][r] = c["review_reasons"].get(r, 0) + 1
            c["fading_soon"] += "fading" in rs
        lc = lifecycle.last_call_at(t, cfg)
        c["last_call"] += lc is not None and lc <= day
    for t in done:
        if t.get("effort") in c["finished_time"]:
            c["finished_time"][t["effort"]]["answered" if t["answered"] else "unanswered"] += 1
    return c


def _json(o) -> str:
    return json.dumps(o, sort_keys=True, separators=(",", ":"), default=str)


def take(conn, cfg: dict, day: date, *, now_utc: datetime | None = None, after_expire: bool = False, build: str = "") -> str | None:
    """The day's snapshot and any missing event days. Writes with INSERT OR IGNORE and never commits. One line for the Log, or
    None when nothing was written."""
    now_utc = now_utc or datetime.now(timezone.utc)
    parts: list[str] = []
    if conn.execute("SELECT 1 FROM stats_days WHERE day = ?", (day.isoformat(),)).fetchone() is None:
        n, scopes = _state(conn, cfg, day, now_utc, after_expire, build)
        parts.append(f"{n} open tasks in {scopes} scopes")
    horizon = fill_horizon(cfg)
    have = {r[0] for r in conn.execute("SELECT day FROM stats_day_counts WHERE scope_kind = 'activity'")}
    missing = [d for d in (day - timedelta(days=i) for i in range(horizon, 0, -1)) if d.isoformat() not in have]
    if missing:
        stamp = now_utc.replace(microsecond=0).isoformat()
        for d, c in _activity(conn, cfg, missing, day).items():
            c["counted_at"] = stamp
            conn.execute("INSERT OR IGNORE INTO stats_day_counts (day, scope_kind, scope, counts_json) VALUES (?, 'activity', 'all', ?)",
                         (d.isoformat(), _json(c)))
        parts.append(f"activity counted for {len(missing)} day{'s' if len(missing) != 1 else ''}")
    return "; ".join(parts) or None


def _state(conn, cfg: dict, day: date, now_utc: datetime, after_expire: bool, build: str) -> tuple[int, int]:
    d = day.isoformat()
    cv = _json(config_view(cfg))
    conn.execute("INSERT OR IGNORE INTO stats_days (day, taken_at, build, defs_version, zone, config_fp, config_json) VALUES (?,?,?,?,?,?,?)",
                 (d, now_utc.replace(microsecond=0).isoformat(), build or "", definitions.STATS_VERSION, str(_zone(cfg)),
                  hashlib.sha256(cv.encode()).hexdigest()[:16], cv))
    open_rows = relations.scored(conn, plans.open_rows(conn), day, cfg)      # a planned task is not fading (the planned day, C6), as Review says
    queue = review_queue.queue(conn, cfg, day, open_rows)
    reasons = {i["task"]["id"]: list(i["reasons"]) for i in queue}
    places = definitions.top_places(open_rows, cfg)
    done = rows(conn, "SELECT id, effort, project, area, EXISTS (SELECT 1 FROM task_time tt JOIN batches b ON b.id = tt.batch_id "
                      "WHERE tt.task_id = tasks.id AND tt.kind = 'took' AND tt.removed_batch_id IS NULL AND b.undone_at IS NULL) AS answered "
                      "FROM tasks WHERE status = 'done'")
    sizes = list(definitions.effort_minutes(cfg))
    scopes: dict[tuple[str, str], tuple[list, list]] = {("all", "all"): (open_rows, done)}
    for kind, col in (("area", "area"), ("project", "project")):
        for t in open_rows:
            scopes.setdefault((kind, t.get(col) or "(none)"), ([], []))[0].append(t)
        for t in done:
            scopes.setdefault((kind, t.get(col) or "(none)"), ([], []))[1].append(t)
    for (kind, scope), (ts, dn) in scopes.items():
        c = _scope_counts(ts, dn, reasons, day, cfg, sizes)
        if kind == "all":
            c.update(review_cards=review_queue.card_count(conn), undecided=review_queue.undecided_count(conn, cfg, day), v=V)
            try:      # the follow-up count never fails the snapshot: a failure counts none
                fw = followups.waiting_all(conn, cfg, day)
                c["followups_waiting"] = {k: sum(1 for r in fw if r["kind"] == k) for k in followups.KINDS}
            except Exception:
                c["followups_waiting"] = {k: 0 for k in followups.KINDS}
            if after_expire:
                c["after_expire"] = True
        conn.execute("INSERT OR IGNORE INTO stats_day_counts (day, scope_kind, scope, counts_json) VALUES (?,?,?,?)", (d, kind, scope, _json(c)))
    for t in open_rows:
        later = bool(definitions.is_later(t, day))
        why = definitions.reason(t, day, cfg, None if later else places.get(t["id"]))["why"]
        rs = reasons.get(t["id"])
        conn.execute("INSERT OR IGNORE INTO stats_day_tasks (day, task_id, score, priority, due_class, why, in_review, reasons_json, top_place, later) "
                     "VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (d, t["id"], t.get("score"), t.get("priority"), definitions.due_class(t, day, cfg), why, 1 if rs is not None else 0,
                      _json(rs or []), places.get(t["id"]), 1 if later else 0))
    return len(open_rows), len(scopes)
