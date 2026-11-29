"""Google Calendar (SPEC.md §6; docs/SETUP.md §6). OAuth Desktop-app client, consent once with
`python -m factotum google-auth`, token refreshed here. The REST API is called with httpx; the
Google libraries are used only for the consent flow and the token refresh.

    events(cfg, start, end)        -> [{id, summary, start, end, all_day, self_status, link}], local wall time
    sweep(conn, cfg, events, now)  -> closes open tasks linked (links.kind = 'calendar') to an event
                                      that has ended and that you accepted; automation batch, closed_by 'calendar'
    sweep_job(conn, cfg, now)      -> what the scheduler calls every sources.calendar.sweep_minutes; stores what it fetched
    keep_job(conn, cfg, now)       -> once a day (calendar_keep): the wide fetch that keeps the Calendar tab's events
                                      (sources.calendar.keep_days_back / keep_days_ahead, file only), then the prune

`calendar_events` (the Calendar tab, stage 2) is written only by `store` and `prune`. Inside a fetched window it is what
Google answered; outside it, rows are left; a failed fetch raises before `store` and so deletes nothing. A naive time
handed to `fetch_events` is the owner's wall clock (`owner.timezone`), and Google answers in that zone, so a stored
timed event's text is the owner's wall clock. An event's title is someone else's text: never in a log line or a run's
summary (counts and days only).

A task gets a `calendar` link from the Plaud run (phase 3) or by hand; nothing is matched by name,
so an auto-created event never closes anything (the old sync put every dated task on the calendar).
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import httpx

from . import batches, config as C, definitions
from .db import get_settings, now_iso, rows, set_setting

SCOPES = ["https://www.googleapis.com/auth/calendar.events", "https://www.googleapis.com/auth/calendar.readonly"]
API = "https://www.googleapis.com/calendar/v3"

KEEP_BACK = 90                 # file-only sources.calendar.keep_days_back (the three YAML files say 90)
KEEP_AHEAD = 370               # file-only sources.calendar.keep_days_ahead (370)
PRUNE_DAYS = 400               # an event that ended more than this many days before today is deleted (code, no key)
KEPT_KEY = "state.calendar.kept"   # {"from": iso, "to": iso}: the days events are kept for, written by keep_job
_COLS = ("id", "summary", "start_at", "end_at", "all_day", "self_status", "link", "seen_at")


def paths(cfg: dict) -> tuple[Path, Path]:
    def p(key, default):
        v = Path(C.get(cfg, key, default))
        return v if v.is_absolute() else C.ROOT / v
    return p("sources.calendar.credentials_file", "config/google-credentials.json"), p("sources.calendar.token_file", "config/google-token.json")


def manual_token_kwargs(pasted: str) -> dict:
    """What `--manual` hands to fetch_token. Google redirects to `http://localhost:8765/?code=...`,
    and oauthlib refuses any non-https response URL (RFC 6749); the local-server flow rewrites the
    scheme the same way (google_auth_oauthlib.flow.run_local_server). A bare code is accepted too."""
    s = pasted.strip()
    if not s:
        raise ValueError("nothing pasted")
    if "://" not in s:
        return {"code": s}
    if s.startswith("http://"):
        s = "https://" + s[len("http://"):]
    return {"authorization_response": s}


def authorize(cfg: dict, manual: bool = False) -> Path:
    """Run the one-time consent flow and write the token file. Returns its path."""
    from google_auth_oauthlib.flow import InstalledAppFlow
    creds_file, token_file = paths(cfg)
    if not creds_file.exists():
        raise SystemExit(f"{creds_file} is missing: download the Desktop-app client JSON (docs/SETUP.md §6 step 5)")
    flow = InstalledAppFlow.from_client_secrets_file(str(creds_file), SCOPES)
    if manual:
        flow.redirect_uri = "http://localhost:8765/"
        url, _ = flow.authorization_url(access_type="offline", prompt="consent")
        print(f"\nOpen this URL in any browser, consent, then paste the address of the page you land on\n(even if it says the site cannot be reached):\n\n{url}\n")
        flow.fetch_token(**manual_token_kwargs(input("Pasted address: ")))
        creds = flow.credentials
    else:
        creds = flow.run_local_server(port=0, access_type="offline", prompt="consent", open_browser=True,
                                      authorization_prompt_message="Opening the browser for Google consent; if nothing opens, visit:\n{url}\n",
                                      success_message="Factotum is authorised. You can close this tab.")
    token_file.write_text(creds.to_json(), encoding="utf-8")
    token_file.chmod(0o600)
    return token_file


def access_token(cfg: dict) -> str:
    """Load the stored token, refresh it when expired, save it back."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    _, token_file = paths(cfg)
    if not token_file.exists():
        raise RuntimeError(f"{token_file} is missing: run `python -m factotum google-auth` (docs/SETUP.md §6)")
    creds = Credentials.from_authorized_user_file(str(token_file), SCOPES)
    if not creds.valid:
        if not creds.refresh_token:
            raise RuntimeError("the Google token has no refresh token: run `python -m factotum google-auth` again")
        creds.refresh(Request())   # raises RefreshError on invalid_grant (expired Testing-mode token, revoked consent)
        token_file.write_text(creds.to_json(), encoding="utf-8")
    return creds.token


def _when(v: dict) -> tuple[str, bool]:
    if "date" in v:
        return v["date"], True
    return str(v.get("dateTime", ""))[:16], False


def _zone(cfg):
    return definitions.owner_zone(cfg) or timezone.utc


def _instant(v: datetime, cfg) -> str:
    """What fetch_events sends as timeMin / timeMax: an aware v as its own isoformat(); a naive v is the owner's wall clock
    (definitions.owner_zone, UTC when none), sent with its offset to the second (as the old naive form was)."""
    if v.tzinfo is not None:
        return v.isoformat()
    return v.replace(tzinfo=_zone(cfg)).isoformat(timespec="seconds")


def _local(v: datetime, cfg) -> datetime:
    """The owner's naive wall clock of v: an aware v converted to the owner's zone; a naive one as it is."""
    if v.tzinfo is None:
        return v
    return v.astimezone(_zone(cfg)).replace(tzinfo=None)


def fetch_events(cfg: dict, token: str, time_min: datetime, time_max: datetime, transport=None) -> list[dict]:
    cal = C.get(cfg, "sources.calendar.calendar_id", "primary")
    tz = str(C.get(cfg, "owner.timezone", "UTC"))
    params = {"timeMin": _instant(time_min, cfg), "timeMax": _instant(time_max, cfg),
              "singleEvents": "true", "orderBy": "startTime", "maxResults": "250", "timeZone": tz}
    out: list[dict] = []
    with httpx.Client(timeout=30, transport=transport) as client:
        page_token = None
        while True:
            if page_token:
                params["pageToken"] = page_token
            r = client.get(f"{API}/calendars/{cal}/events", params=params, headers={"Authorization": f"Bearer {token}"})
            r.raise_for_status()
            data = r.json()
            for e in data.get("items", []):
                if e.get("status") == "cancelled":
                    continue
                start, all_day = _when(e.get("start", {}))
                end, _ = _when(e.get("end", {}))
                me = next((a for a in e.get("attendees", []) if a.get("self")), None)
                out.append({"id": e.get("id"), "summary": e.get("summary"), "start": start, "end": end, "all_day": all_day,
                            "self_status": me.get("responseStatus") if me else None, "link": e.get("htmlLink")})
            page_token = data.get("nextPageToken")
            if not page_token:
                return out


def events(cfg: dict, start: datetime, end: datetime) -> list[dict]:
    return fetch_events(cfg, access_token(cfg), start, end)


def sweep(conn: sqlite3.Connection, cfg: dict, events: list[dict], now_local: datetime) -> str | None:
    by_id = {e["id"]: e for e in events if e.get("id")}
    links = rows(conn, "SELECT l.task_id, l.ref FROM links l JOIN tasks t ON t.id = l.task_id WHERE l.kind = 'calendar' AND t.status = 'open'")
    closes = []
    for l in links:
        e = by_id.get(l["ref"])
        if not e:
            continue
        conn.execute("UPDATE links SET last_seen_at = ? WHERE task_id = ? AND kind = 'calendar' AND ref = ?", (now_local.isoformat(), l["task_id"], l["ref"]))
        ended = e["end"] and (e["end"] <= now_local.strftime("%Y-%m-%dT%H:%M") if not e.get("all_day") else e["end"] <= now_local.date().isoformat())
        if ended and e.get("self_status") == "accepted":
            closes.append(l["task_id"])
    if not closes:
        conn.commit()
        return None
    batches.apply(conn, [{"task_id": tid, "op": "done"} for tid in closes], "automation", now_local.date(), closed_by="calendar")
    return "closed on passed, accepted events: " + " ".join(f"Task-{t}" for t in closes)


def sweep_job(conn: sqlite3.Connection, cfg: dict, now_local: datetime) -> str | None:
    days = int(C.get(cfg, "sources.calendar.days_ahead", 14))
    lo, hi = now_local - timedelta(days=1), now_local + timedelta(days=days)
    evs = events(cfg, lo, hi)
    store(conn, evs, lo, hi, cfg)
    conn.commit()
    return sweep(conn, cfg, evs, now_local)


# ---- the events kept for the Calendar tab (stage 2) --------------------------------------------------------------------

def stored_row(e: dict, seen_at: str) -> dict | None:
    """fetch_events' dict as the table's row. An all-day end_at is the LAST day the event covers (Google's end.date is the
    day after), never before start_at; a timed event with no end (or an end before its start) ends at its start. None
    without an id or a readable start."""
    eid, start, end = e.get("id"), str(e.get("start") or ""), str(e.get("end") or "")
    if not eid or not start:
        return None
    all_day = bool(e.get("all_day"))
    try:
        if all_day:
            s = date.fromisoformat(start)
            try:
                last = date.fromisoformat(end) - timedelta(days=1)
            except ValueError:
                last = s
            start_at, end_at = s.isoformat(), max(last, s).isoformat()
        else:
            s = datetime.fromisoformat(start)
            try:
                ends = datetime.fromisoformat(end) >= s
            except (TypeError, ValueError):
                ends = False
            start_at, end_at = start, (end if ends else start)
    except ValueError:
        return None
    return {"id": str(eid), "summary": e.get("summary"), "start_at": start_at, "end_at": end_at, "all_day": 1 if all_day else 0,
            "self_status": e.get("self_status"), "link": e.get("link"), "seen_at": seen_at}


def _span(row: dict) -> tuple[datetime, datetime]:
    """(start, end) as naive wall clocks; an all-day row runs from its first day's 00:00 to the 00:00 after its last day."""
    if row["all_day"]:
        return (datetime.combine(date.fromisoformat(row["start_at"]), time()),
                datetime.combine(date.fromisoformat(row["end_at"]) + timedelta(days=1), time()))
    return datetime.fromisoformat(row["start_at"]), datetime.fromisoformat(row["end_at"])


def _minute(v: datetime, up: bool) -> datetime:
    whole = v.replace(second=0, microsecond=0)
    return whole + timedelta(minutes=1) if up and whole != v else whole


def store(conn: sqlite3.Connection, evs: list[dict], time_min: datetime, time_max: datetime, cfg: dict | None = None) -> dict:
    """Keep what one fetch of [time_min, time_max) answered. Inside the window (the owner's wall clock, `_local`), a row whose
    span overlaps it and whose id Google did not return is deleted; every returned event is INSERT OR REPLACEd; rows outside
    the window are left. A stored time is cut to the minute, so the window is narrowed to whole minutes for the deletion:
    only a row Google surely would have returned is deleted. {"kept": n, "removed": n}; no commit."""
    lo, hi = _minute(_local(time_min, cfg), up=True), _minute(_local(time_max, cfg), up=False)
    at = now_iso()
    new = [r for r in (stored_row(e, at) for e in evs) if r]
    returned = {r["id"] for r in new}
    removed = 0
    if lo < hi:
        cand = rows(conn, "SELECT * FROM calendar_events WHERE start_at < ? AND end_at >= ?", (hi.isoformat(), lo.date().isoformat()))
        for r in cand:
            if r["id"] in returned:
                continue
            try:
                s, t = _span(r)
            except (TypeError, ValueError):
                continue
            if s < hi and t > lo:
                conn.execute("DELETE FROM calendar_events WHERE id = ?", (r["id"],))
                removed += 1
    for r in new:
        conn.execute(f"INSERT OR REPLACE INTO calendar_events ({', '.join(_COLS)}) VALUES ({', '.join('?' * len(_COLS))})",
                     tuple(r[c] for c in _COLS))
    return {"kept": len(new), "removed": removed}


def prune(conn: sqlite3.Connection, today: date) -> int:
    """Delete every event that ended more than PRUNE_DAYS before today; the count. No commit."""
    return conn.execute("DELETE FROM calendar_events WHERE end_at < ?", ((today - timedelta(days=PRUNE_DAYS)).isoformat(),)).rowcount


def keep_job(conn: sqlite3.Connection, cfg: dict, now_local: datetime) -> str:
    """The daily wide fetch (the scheduler's calendar_keep): (today - keep_days_back) 00:00 to (today + keep_days_ahead + 1)
    00:00, the owner's wall clock; stored, then the prune; KEPT_KEY records the days kept. Commits. A fetch that fails raises
    before anything is written. The line holds counts and days only, never a title."""
    back = int(C.get(cfg, "sources.calendar.keep_days_back", 90))
    ahead = int(C.get(cfg, "sources.calendar.keep_days_ahead", 370))
    today = now_local.date()
    lo = datetime.combine(today - timedelta(days=back), time())
    hi = datetime.combine(today + timedelta(days=ahead + 1), time())
    evs = events(cfg, lo, hi)
    res = store(conn, evs, lo, hi, cfg)
    pruned = prune(conn, today)
    first = lo.date()
    old = get_settings(conn).get(KEPT_KEY)
    try:
        first = min(first, date.fromisoformat(old["from"]))
    except (TypeError, KeyError, ValueError):
        pass
    kept = {"from": max(first, today - timedelta(days=PRUNE_DAYS)).isoformat(), "to": (today + timedelta(days=ahead)).isoformat()}
    set_setting(conn, KEPT_KEY, kept)
    conn.commit()
    return f"kept {res['kept']} events from {kept['from']} to {kept['to']}; {res['removed']} removed, {pruned} pruned"


def create_event(cfg: dict, token: str, ev: dict, transport=None) -> dict:
    """One event on the configured calendar (SPEC.md §8.1 `calendar`). `start`/`end` are local wall
    time (`YYYY-MM-DDTHH:MM`) or a date for all-day; a timed event without an end lasts an hour.
    Returns {"id", "link"}."""
    tz = str(C.get(cfg, "owner.timezone", "UTC"))
    cal = str(C.get(cfg, "sources.calendar.calendar_id", "primary"))
    start, end = str(ev.get("start") or "")[:16], str(ev.get("end") or "")[:16] or None
    if "T" in start:
        s = datetime.fromisoformat(start)
        e = datetime.fromisoformat(end) if end and "T" in end else s + timedelta(hours=1)
        body_start, body_end = {"dateTime": s.strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": tz}, {"dateTime": e.strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": tz}
    else:
        s = datetime.fromisoformat(start[:10])
        e = datetime.fromisoformat(end[:10]) if end else s + timedelta(days=1)
        body_start, body_end = {"date": s.strftime("%Y-%m-%d")}, {"date": e.strftime("%Y-%m-%d")}
    body = {"summary": str(ev.get("title") or "Untitled")[:200], "start": body_start, "end": body_end}
    if ev.get("description"):
        body["description"] = str(ev["description"])[:4000]
    if ev.get("location"):
        body["location"] = str(ev["location"])[:200]
    with httpx.Client(timeout=30, transport=transport) as client:
        r = client.post(f"{API}/calendars/{cal}/events", headers={"Authorization": f"Bearer {token}"}, json=body)
        r.raise_for_status()
        d = r.json()
    return {"id": d.get("id"), "link": d.get("htmlLink")}
