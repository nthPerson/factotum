"""Google Calendar (SPEC.md §6; docs/SETUP.md §6). OAuth Desktop-app client, consent once with
`python -m factotum google-auth`, token refreshed here. The REST API is called with httpx; the
Google libraries are used only for the consent flow and the token refresh.

    events(cfg, start, end)        -> [{id, summary, start, end, all_day, self_status, link}], local wall time; every
                                      sign-in (`accounts`) and every calendar it reads (`calendars`), one event once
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

More than one Google account, more than one calendar (2026-12-15; two file-only keys, both absent in an old file, which then
asks Google exactly what it asked before). `sources.calendar.more_accounts` names further Google sign-ins, each with a token
file of its own, read-only (`READ_SCOPES`), consented once with `python -m factotum google-auth --account NAME`; one whose
token file does not exist yet is passed over and named (`unsigned`), one that fails stops the whole fetch, so `store` never
deletes what a broken sign-in could not answer. `sources.calendar.every_calendar: true` reads, for each sign-in, its own
calendar and every other calendar ticked in Google Calendar's list. Events are created only with the main sign-in, on
`calendar_id`. With either key in use, an error names the account by its configured name and never holds a calendar's id
or name (`_why`); a file with neither key raises what it always raised. A further sign-in that a stored fetch has read
(`READ_KEY`) and whose token file is then gone is an error, never "not signed in yet" (`_gone`).

A task gets a `calendar` link from the Plaud run (phase 3) or by hand; nothing is matched by name,
so an auto-created event never closes anything (the old sync put every dated task on the calendar).
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, unquote

import httpx

from . import batches, config as C, definitions
from .db import get_settings, now_iso, rows, set_setting

SCOPES = ["https://www.googleapis.com/auth/calendar.events", "https://www.googleapis.com/auth/calendar.readonly"]
READ_SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]   # a further sign-in is only ever read
API = "https://www.googleapis.com/calendar/v3"
MAIN = "main"                  # the first sign-in's name: sources.calendar.token_file, the one events are created with
_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,30}")
WHY = {"own": "the sign-in's own calendar", "ticked": "ticked in Google Calendar", "unticked": "not ticked in Google Calendar",
       "busy": "shows only free or busy"}   # why a calendar is read or not (`calendars`; printed by calendar-check --calendars)

KEEP_BACK = 90                 # file-only sources.calendar.keep_days_back (the three YAML files say 90)
KEEP_AHEAD = 370               # file-only sources.calendar.keep_days_ahead (370)
PRUNE_DAYS = 400               # an event that ended more than this many days before today is deleted (code, no key)
KEPT_KEY = "state.calendar.kept"   # {"from": iso, "to": iso}: the days events are kept for, written by keep_job
READ_KEY = "state.calendar.signed_in"   # the further sign-ins the last stored fetch read (their names): see _gone
_COLS = ("id", "summary", "start_at", "end_at", "all_day", "self_status", "link", "seen_at")


def paths(cfg: dict) -> tuple[Path, Path]:
    def p(key, default):
        v = Path(C.get(cfg, key, default))
        return v if v.is_absolute() else C.ROOT / v
    return p("sources.calendar.credentials_file", "config/google-credentials.json"), p("sources.calendar.token_file", "config/google-token.json")


def every_calendar(cfg: dict) -> bool:
    """File-only `sources.calendar.every_calendar` (only the boolean true is on): each sign-in's own calendar AND every other
    calendar ticked in its Google Calendar list are read. Off, one calendar a sign-in, as before."""
    return C.get(cfg, "sources.calendar.every_calendar", False) is True


def accounts(cfg: dict) -> list[dict]:
    """Every Google sign-in the calendar reads, the main one first: {"name", "token_file", "base", "scopes"}. The main one is
    `MAIN` with `sources.calendar.token_file` and the calendar `calendar_id`; the others are the file-only list
    `sources.calendar.more_accounts`, each `{name, token_file}`, read-only, their base their own primary calendar. A wrong
    entry is refused in words (a RuntimeError starting with the key), never guessed at."""
    creds_file, main_token = paths(cfg)
    out = [{"name": MAIN, "token_file": main_token, "base": str(C.get(cfg, "sources.calendar.calendar_id", "primary") or "primary"), "scopes": SCOPES}]
    more = C.get(cfg, "sources.calendar.more_accounts", [])
    if more is None:
        return out

    def bad(why: str):
        return RuntimeError(f"sources.calendar.more_accounts: {why}")
    if not isinstance(more, list):
        raise bad("it is a list of {name, token_file} entries")
    for m in more:
        name, tf = (m.get("name"), m.get("token_file")) if isinstance(m, dict) else (None, None)
        if not isinstance(name, str) or not isinstance(tf, str) or not tf.strip():
            raise bad("every entry needs a name and a token_file")
        if not _NAME.fullmatch(name) or name == MAIN:
            raise bad(f"a name is lower-case letters, digits, - or _, and not {MAIN!r}")
        path = Path(tf.strip())
        path = path if path.is_absolute() else C.ROOT / path
        if any(a["name"] == name for a in out):
            raise bad(f"the name {name} is there twice")
        if path.resolve() in {a["token_file"].resolve() for a in out} | {creds_file.resolve()}:
            raise bad(f"{name} needs a token_file of its own")
        out.append({"name": name, "token_file": path, "base": "primary", "scopes": READ_SCOPES})
    return out


def account(cfg: dict, name: str | None) -> dict:
    """The sign-in of that name (None: the main one); a RuntimeError naming the ones the file holds when there is none."""
    accts = accounts(cfg)
    if name is None or name == MAIN:
        return accts[0]
    for a in accts[1:]:
        if a["name"] == name:
            return a
    held = ", ".join(a["name"] for a in accts[1:]) or "none"
    raise RuntimeError(f"no Google account named {name} in sources.calendar.more_accounts (it holds: {held})")


def unsigned(cfg: dict) -> list[str]:
    """The names of the further sign-ins whose token file does not exist yet: configured, never consented. They are passed
    over by `events` and named by `keep_job`'s line and `calendar-check --calendars`."""
    return [a["name"] for a in accounts(cfg)[1:] if not a["token_file"].exists()]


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


def authorize(cfg: dict, manual: bool = False, account: dict | None = None) -> Path:
    """Run the one-time consent flow and write the token file. Returns its path. `account` is one of `accounts(cfg)`
    (None: the main sign-in): a further sign-in consents to reading only and writes its own token file."""
    from google_auth_oauthlib.flow import InstalledAppFlow
    creds_file, token_file = paths(cfg)
    scopes = SCOPES
    if account is not None and account["name"] != MAIN:
        token_file, scopes = account["token_file"], account["scopes"]
    if not creds_file.exists():
        raise SystemExit(f"{creds_file} is missing: download the Desktop-app client JSON (docs/SETUP.md §6 step 5)")
    flow = InstalledAppFlow.from_client_secrets_file(str(creds_file), scopes)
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


def access_token(cfg: dict, account: dict | None = None) -> str:
    """Load the stored token, refresh it when expired, save it back. `account` is one of `accounts(cfg)`; None is the main
    sign-in, and the main sign-in is always asked for with the config alone."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    _, token_file = paths(cfg)
    scopes, again = SCOPES, "python -m factotum google-auth"
    if account is not None and account["name"] != MAIN:
        token_file, scopes, again = account["token_file"], account["scopes"], f"python -m factotum google-auth --account {account['name']}"
    if not token_file.exists():
        raise RuntimeError(f"{token_file} is missing: run `{again}` (docs/SETUP.md §6)")
    creds = Credentials.from_authorized_user_file(str(token_file), scopes)
    if not creds.valid:
        if not creds.refresh_token:
            raise RuntimeError(f"the Google token has no refresh token: run `{again}` again")
        creds.refresh(Request())   # raises RefreshError on invalid_grant (expired Testing-mode token, revoked consent)
        token_file.write_text(creds.to_json(), encoding="utf-8")
    return creds.token


def _cal(cal) -> str:
    """A calendar id as one URL path segment: percent-encoded whole (a holiday calendar's id holds a `#`, which would cut the
    address short), and once, however the file wrote it (an id written already encoded is decoded first)."""
    return quote(unquote(str(cal)), safe="")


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


def fetch_events(cfg: dict, token: str, time_min: datetime, time_max: datetime, transport=None, cal: str | None = None) -> list[dict]:
    """One calendar's events in the window: `cal`, or `sources.calendar.calendar_id` when none is named (`_cal`)."""
    cal = _cal(cal or C.get(cfg, "sources.calendar.calendar_id", "primary"))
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


def _token(cfg: dict, acct: dict) -> str:
    return access_token(cfg) if acct["name"] == MAIN else access_token(cfg, acct)


def _why(e: Exception) -> str:
    """An error in words that hold no address: a refused request is its status alone (its own text carries the URL, and the
    URL a calendar's id)."""
    if isinstance(e, httpx.HTTPStatusError):
        return f"HTTP {e.response.status_code}"
    return str(e)[:200] if type(e) is RuntimeError else f"{type(e).__name__}: {str(e)[:160]}"


def whoami(token: str, transport=None) -> str | None:
    """The id of the sign-in's own calendar, which is its address: what `google-auth` and `calendar-check --calendars` print
    so a consent given with the wrong Google account is seen at once. Never logged."""
    with httpx.Client(timeout=30, transport=transport) as client:
        r = client.get(f"{API}/calendars/primary", headers={"Authorization": f"Bearer {token}"})
        r.raise_for_status()
        return r.json().get("id")


def calendars(cfg: dict, token: str, base: str = "primary", transport=None) -> list[dict]:
    """The calendars of one sign-in, `base` first: [{"id", "name", "read", "why"}]. Without `every_calendar` that is `base`
    alone and Google is not asked. With it, Google's calendar list: `base` is always read, another calendar is read when it
    is ticked in Google Calendar (`selected`) and shows more than free or busy; a deleted entry is not listed."""
    first = {"id": base, "name": None, "read": True, "why": WHY["own"]}
    out = [first]
    if not every_calendar(cfg):
        return out
    params = {"maxResults": "250"}
    with httpx.Client(timeout=30, transport=transport) as client:
        while True:
            r = client.get(f"{API}/users/me/calendarList", params=params, headers={"Authorization": f"Bearer {token}"})
            r.raise_for_status()
            data = r.json()
            for c in data.get("items", []):
                cid = c.get("id")
                if not cid or c.get("deleted"):
                    continue
                name = c.get("summaryOverride") or c.get("summary")
                if cid == base or (base == "primary" and c.get("primary")):
                    first["name"] = name
                    continue
                why = "busy" if c.get("accessRole") == "freeBusyReader" else "ticked" if c.get("selected") else "unticked"
                out.append({"id": cid, "name": name, "read": why == "ticked", "why": WHY[why]})
            page_token = data.get("nextPageToken")
            if not page_token:
                return out
            params["pageToken"] = page_token


def events(cfg: dict, start: datetime, end: datetime, transport=None) -> list[dict]:
    """Every event in the window, from every sign-in and every calendar it reads. With one sign-in and `every_calendar` off
    this is one request to one calendar and Google's own order, as it always was. Otherwise the answers are one list: an
    event two calendars hold is kept once and the list is in order of start. Every sign-in's own calendar is read before
    anyone's other calendars, so of one invitation to two of the owner's addresses the earlier sign-in's copy is kept, and
    of an event also seen through a calendar shared with another sign-in, the copy its own account reads. A further sign-in with no token file yet is passed over (`unsigned`); any other failure
    raises a RuntimeError naming the account, before the caller stores anything."""
    accts = accounts(cfg)
    if len(accts) == 1 and not every_calendar(cfg):
        return fetch_events(cfg, access_token(cfg), start, end, transport)
    out: list[dict] = []
    seen: set = set()

    def each(acct: dict, work):
        try:
            return work()
        except Exception as e:
            raise RuntimeError(f"Google account {acct['name']}: {_why(e)}") from e

    def take(token: str, cals: list[dict]) -> None:
        for c in cals:
            if not c["read"]:
                continue
            for ev in fetch_events(cfg, token, start, end, transport, cal=c["id"]):
                if ev.get("id") is not None:
                    if ev["id"] in seen:
                        continue
                    seen.add(ev["id"])
                out.append(ev)

    signed = []
    for a in accts:
        if a["name"] != MAIN and not a["token_file"].exists():
            continue
        token = each(a, lambda: _token(cfg, a))
        signed.append((a, token, each(a, lambda: calendars(cfg, token, a["base"], transport))))
    for own in (True, False):       # every sign-in's own calendar first: its copy of an event is whole, a shared copy may hide a private one
        for a, token, cals in signed:
            each(a, lambda: take(token, cals[:1] if own else cals[1:]))
    return sorted(out, key=lambda ev: str(ev.get("start") or ""))


def describe(cfg: dict, transport=None) -> list[dict]:
    """What each sign-in reads, for `calendar-check --calendars`: [{"name", "signed_in", "as", "calendars", "error"}], `as`
    the sign-in's own address and `calendars` what `calendars` answers, each with an `error` of its own (None, or why one
    day of it could not be read: the one calendar that stops the whole fetch). Never raises for one account: its `error`
    says why in words. For the owner's terminal only: a calendar's name is someone's text and goes in no log line."""
    out = []
    for a in accounts(cfg):
        d = {"name": a["name"], "signed_in": False, "as": None, "calendars": [], "error": None}
        out.append(d)
        if a["name"] != MAIN and not a["token_file"].exists():
            continue
        try:
            token = _token(cfg, a)
            d["signed_in"] = True
            d["as"] = whoami(token, transport)
            d["calendars"] = calendars(cfg, token, a["base"], transport)
        except Exception as e:
            d["error"] = _why(e)
            continue
        day = datetime.now().replace(microsecond=0)
        for c in d["calendars"]:
            c["error"] = None
            if c["read"]:
                try:
                    fetch_events(cfg, token, day, day + timedelta(days=1), transport, cal=c["id"])
                except Exception as e:
                    c["error"] = _why(e)
    return out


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


def _gone(conn: sqlite3.Connection, cfg: dict) -> None:
    """Raise when a further sign-in that the last stored fetch read (`READ_KEY`) has no token file now. `events` passes a
    sign-in without a token file over as "not consented yet", and `store` deletes what a fetch did not return: together
    they would empty an account's stored events, in silence, when its token file is moved or deleted. Called by the two
    jobs that store, before they fetch."""
    had = get_settings(conn).get(READ_KEY)
    gone = [n for n in unsigned(cfg) if isinstance(had, list) and n in had]
    if gone:
        raise RuntimeError(f"Google account {gone[0]}: its token file is gone: run `python -m factotum google-auth --account {gone[0]}`, "
                           "or take it out of sources.calendar.more_accounts")


def _note_read(conn: sqlite3.Connection, cfg: dict) -> None:
    """Record the further sign-ins the fetch just stored has read (those with a token file); written only when it changes,
    never for a file with no further account. No commit."""
    names = [a["name"] for a in accounts(cfg)[1:] if a["token_file"].exists()]
    had = get_settings(conn).get(READ_KEY)
    if names != (had if isinstance(had, list) else []):
        set_setting(conn, READ_KEY, names)


def sweep_job(conn: sqlite3.Connection, cfg: dict, now_local: datetime) -> str | None:
    days = int(C.get(cfg, "sources.calendar.days_ahead", 14))
    lo, hi = now_local - timedelta(days=1), now_local + timedelta(days=days)
    _gone(conn, cfg)
    evs = events(cfg, lo, hi)
    store(conn, evs, lo, hi, cfg)
    _note_read(conn, cfg)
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
    before anything is written. The line holds counts and days only, never a title; it ends by naming a further sign-in
    that has not consented yet (`unsigned`), so a configured account that is not read is in the Log every day."""
    back = int(C.get(cfg, "sources.calendar.keep_days_back", 90))
    ahead = int(C.get(cfg, "sources.calendar.keep_days_ahead", 370))
    today = now_local.date()
    lo = datetime.combine(today - timedelta(days=back), time())
    hi = datetime.combine(today + timedelta(days=ahead + 1), time())
    _gone(conn, cfg)
    evs = events(cfg, lo, hi)
    res = store(conn, evs, lo, hi, cfg)
    _note_read(conn, cfg)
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
    waiting = unsigned(cfg)
    return (f"kept {res['kept']} events from {kept['from']} to {kept['to']}; {res['removed']} removed, {pruned} pruned"
            + (f"; not signed in: {', '.join(waiting)}" if waiting else ""))


def create_event(cfg: dict, token: str, ev: dict, transport=None) -> dict:
    """One event on the configured calendar (SPEC.md §8.1 `calendar`). `start`/`end` are local wall
    time (`YYYY-MM-DDTHH:MM`) or a date for all-day; a timed event without an end lasts an hour.
    Returns {"id", "link"}."""
    tz = str(C.get(cfg, "owner.timezone", "UTC"))
    cal = _cal(C.get(cfg, "sources.calendar.calendar_id", "primary"))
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
