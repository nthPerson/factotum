"""More than one Google sign-in, and every ticked calendar of each (2026-12-15). The owner's events on a second Google
account never reached the Calendar tab: `gcal.events` read one calendar with one token. Pinned here: a file without the
two new keys asks Google exactly what it asked before; `every_calendar` reads each sign-in's own calendar and every other
calendar ticked in Google Calendar's list; `more_accounts` reads each further sign-in with its own token; the answers are
one list (one event once, in order of start); a sign-in that has not consented yet is passed over and named; one that
fails stops the whole fetch before anything is stored. Google is never called: every request goes through
`httpx.MockTransport`. Made-up calendars, titles and addresses only."""
import copy
import inspect
from datetime import datetime
from urllib.parse import unquote

import httpx
import pytest

from conftest import FIXTURE
from factotum import config as C, gcal
from factotum.db import get_settings, rows

LO, HI = datetime(2026, 12, 16), datetime(2026, 12, 19)


def _timed(i, hhmm, title=None, status=None):
    e = {"id": i, "summary": title or f"Seminar {i}", "htmlLink": f"https://calendar.example/{i}",
         "start": {"dateTime": f"2026-12-17T{hhmm}:00-08:00"}, "end": {"dateTime": f"2026-12-17T{hhmm[:2]}:50:00-08:00"}}
    if status:
        e["attendees"] = [{"email": "sam.okafor@example.org", "self": True, "responseStatus": status}]
    return e


def _google(lists, events, seen, fail=None):
    """A fake Google for several sign-ins. `lists[token]` is that sign-in's calendar list (a list of pages, each a list of
    entries); `events[(token, calendar id)]` its events; `fail[(token, calendar id)]` a status to answer instead. Every
    request is recorded as (token, what was asked)."""
    fail = fail or {}

    def handler(req):
        token = req.headers["authorization"].removeprefix("Bearer ")
        path = req.url.raw_path.decode().split("?")[0]
        if path.endswith("/users/me/calendarList"):
            seen.append((token, "list"))
            if (token, "list") in fail:
                return httpx.Response(fail[(token, "list")], json={"error": {"code": fail[(token, "list")]}})
            pages = lists[token]
            n = int(req.url.params.get("pageToken", "0"))
            body = {"items": pages[n]}
            if n + 1 < len(pages):
                body["nextPageToken"] = str(n + 1)
            return httpx.Response(200, json=body)
        raw = path.split("/calendars/")[1]
        if raw == "primary":
            seen.append((token, "who"))
            return httpx.Response(200, json={"id": f"{token}@example.org"})
        cal = unquote(raw.removesuffix("/events"))
        seen.append((token, cal))
        assert "#" not in path and "@" not in raw and "%25" not in raw         # the id is sent percent-encoded, whole, once
        if (token, cal) in fail:
            return httpx.Response(fail[(token, cal)], json={"error": {"code": fail[(token, cal)]}})
        return httpx.Response(200, json={"items": events.get((token, cal), [])})
    return httpx.MockTransport(handler)


def _entry(cid, **more):
    return {"id": cid, "summary": f"Calendar {cid}", "accessRole": "owner", "selected": True, **more}


@pytest.fixture
def cfg():
    return copy.deepcopy(C.load(FIXTURE))


def _two(cfg, tmp_path, monkeypatch, signed_in=True, every=False):
    """The fixture's sign-in plus one more, named `school`; each token is its account's name."""
    token_file = tmp_path / "google-token-school.json"
    if signed_in:
        token_file.write_text("{}", encoding="utf-8")
    cfg["sources"]["calendar"]["more_accounts"] = [{"name": "school", "token_file": str(token_file)}]
    cfg["sources"]["calendar"]["every_calendar"] = every
    monkeypatch.setattr(gcal, "access_token", lambda c, account=None: account["name"] if account else "main")
    return cfg


# --- a file without the new keys ---------------------------------------------------------------------------------------------

def test_a_file_without_the_keys_asks_google_what_it_asked_before(cfg, monkeypatch):
    monkeypatch.setattr(gcal, "access_token", lambda c: "main")                 # called with the config alone, as before
    seen = []
    tp = _google({}, {("main", "primary"): [_timed("b", "11:00"), _timed("a", "09:00")]}, seen)
    evs = gcal.events(cfg, LO, HI, transport=tp)
    assert seen == [("main", "primary")]                                         # one request, no calendar list
    assert [e["id"] for e in evs] == ["b", "a"]                                  # Google's order, untouched
    assert [a["name"] for a in gcal.accounts(cfg)] == ["main"] and gcal.unsigned(cfg) == []
    del cfg["sources"]["calendar"]["every_calendar"], cfg["sources"]["calendar"]["more_accounts"]     # an old file: neither key
    seen.clear()
    assert len(gcal.events(cfg, LO, HI, transport=tp)) == 2 and seen == [("main", "primary")]


@pytest.mark.parametrize("written", ["en.usa#holiday@group.v.calendar.example", "en.usa%23holiday%40group.v.calendar.example"])
def test_a_calendar_id_is_encoded_once_however_the_file_writes_it(cfg, monkeypatch, written):
    monkeypatch.setattr(gcal, "access_token", lambda c: "main")
    cfg["sources"]["calendar"]["calendar_id"] = written
    seen = []
    gcal.events(cfg, LO, HI, transport=_google({}, {}, seen))
    assert seen == [("main", "en.usa#holiday@group.v.calendar.example")]


def test_the_two_keys_are_the_codes_in_the_three_files():
    root = FIXTURE.parent.parent.parent / "config"
    example = root / ("factotum." + "example.yaml")
    for path in (example, root / "factotum.starter.yaml", FIXTURE):
        c = C.load(path)
        assert C.get(c, "sources.calendar.every_calendar") is False, path.name
        assert C.get(c, "sources.calendar.more_accounts") == [], path.name
    assert '"sources.calendar.every_calendar", False)' in inspect.getsource(gcal.every_calendar)
    assert '"sources.calendar.more_accounts", [])' in inspect.getsource(gcal.accounts)
    assert not [k for k in C.SETTINGS_KEYS if "every_calendar" in k or "more_accounts" in k]   # file only: no Settings key


# --- every ticked calendar ---------------------------------------------------------------------------------------------------

def test_every_calendar_reads_the_own_calendar_and_each_ticked_one(cfg, monkeypatch):
    monkeypatch.setattr(gcal, "access_token", lambda c: "main")
    cfg["sources"]["calendar"]["every_calendar"] = True
    group, holiday = "lab-group@group.calendar.example", "en.usa#holiday@group.v.calendar.example"
    lists = {"main": [[_entry("main@example.org", primary=True), _entry(group), _entry("unticked@example.org", selected=False)],
                      [_entry(holiday, accessRole="reader"), _entry("busy@example.org", accessRole="freeBusyReader"),
                       _entry("gone@example.org", deleted=True)]]}
    events = {("main", "primary"): [_timed("p1", "13:00")], ("main", group): [_timed("g1", "09:00")],
              ("main", holiday): [{"id": "h1", "summary": "A holiday", "start": {"date": "2026-12-17"}, "end": {"date": "2026-12-18"}}]}
    seen = []
    evs = gcal.events(cfg, LO, HI, transport=_google(lists, events, seen))
    assert seen == [("main", "list"), ("main", "list"), ("main", "primary"), ("main", group), ("main", holiday)]
    assert [e["id"] for e in evs] == ["h1", "g1", "p1"]                          # one list, by start; the all-day one first
    told = {c["id"]: (c["read"], c["why"]) for c in gcal.calendars(cfg, "main", transport=_google(lists, events, []))}
    assert told == {"primary": (True, gcal.WHY["own"]), group: (True, gcal.WHY["ticked"]), holiday: (True, gcal.WHY["ticked"]),
                    "unticked@example.org": (False, gcal.WHY["unticked"]), "busy@example.org": (False, gcal.WHY["busy"])}


def test_a_named_calendar_id_is_read_once_and_first(cfg, monkeypatch):
    monkeypatch.setattr(gcal, "access_token", lambda c: "main")
    cfg["sources"]["calendar"].update(every_calendar=True, calendar_id="lab-group@group.calendar.example")
    lists = {"main": [[_entry("main@example.org", primary=True), _entry("lab-group@group.calendar.example")]]}
    seen = []
    gcal.events(cfg, LO, HI, transport=_google(lists, {}, seen))
    assert seen == [("main", "list"), ("main", "lab-group@group.calendar.example"), ("main", "main@example.org")]


# --- more than one sign-in ---------------------------------------------------------------------------------------------------

def test_each_sign_in_is_read_with_its_own_token_and_the_answers_are_one_list(cfg, tmp_path, monkeypatch):
    cfg = _two(cfg, tmp_path, monkeypatch)
    events = {("main", "primary"): [_timed("m1", "15:00"), _timed("both", "10:00", status="accepted")],
              ("school", "primary"): [_timed("s1", "09:00", "Research group"), _timed("both", "10:00"), _timed("s2", "16:00", "Project meeting")]}
    seen = []
    evs = gcal.events(cfg, LO, HI, transport=_google({}, events, seen))
    assert seen == [("main", "primary"), ("school", "primary")]                  # no calendar list unless every_calendar
    assert [e["id"] for e in evs] == ["s1", "both", "m1", "s2"]
    assert [e["self_status"] for e in evs if e["id"] == "both"] == ["accepted"]  # one event once: the first sign-in's copy
    assert [a["name"] for a in gcal.accounts(cfg)] == ["main", "school"]
    assert gcal.accounts(cfg)[1]["scopes"] == gcal.READ_SCOPES and gcal.accounts(cfg)[0]["scopes"] == gcal.SCOPES


def test_every_calendar_of_every_sign_in(cfg, tmp_path, monkeypatch):
    cfg = _two(cfg, tmp_path, monkeypatch, every=True)
    lists = {"main": [[_entry("main@example.org", primary=True)]],
             "school": [[_entry("school@example.org", primary=True), _entry("course@group.calendar.example")]]}
    events = {("school", "course@group.calendar.example"): [_timed("c1", "08:00")], ("school", "primary"): [_timed("s1", "09:00")]}
    seen = []
    evs = gcal.events(cfg, LO, HI, transport=_google(lists, events, seen))
    assert seen == [("main", "list"), ("school", "list"), ("main", "primary"), ("school", "primary"),
                    ("school", "course@group.calendar.example")]
    assert [e["id"] for e in evs] == ["c1", "s1"]


def test_an_accounts_own_copy_wins_over_the_copy_shared_with_another_sign_in(cfg, tmp_path, monkeypatch):
    """The other account's calendar is ALSO shared with the main sign-in and ticked there: a private event comes through
    the share with nothing but its times. The copy the account itself reads, whole, is the one kept."""
    cfg = _two(cfg, tmp_path, monkeypatch, every=True)
    lists = {"main": [[_entry("main@example.org", primary=True), _entry("school@example.org", accessRole="reader")]],
             "school": [[_entry("school@example.org", primary=True)]]}
    hidden = {k: v for k, v in _timed("x", "09:00").items() if k not in ("summary", "htmlLink")}
    events = {("main", "school@example.org"): [hidden], ("school", "primary"): [_timed("x", "09:00", "Research group", status="accepted")]}
    seen = []
    evs = gcal.events(cfg, LO, HI, transport=_google(lists, events, seen))
    assert seen == [("main", "list"), ("school", "list"), ("main", "primary"), ("school", "primary"), ("main", "school@example.org")]
    assert [(e["id"], e["summary"], e["self_status"]) for e in evs] == [("x", "Research group", "accepted")]


def test_a_sign_in_that_has_not_consented_is_passed_over_and_named(conn, cfg, tmp_path, monkeypatch):
    cfg = _two(cfg, tmp_path, monkeypatch, signed_in=False)
    seen = []
    tp = _google({}, {("main", "primary"): [_timed("m1", "15:00")]}, seen)
    assert [e["id"] for e in gcal.events(cfg, LO, HI, transport=tp)] == ["m1"] and seen == [("main", "primary")]
    assert gcal.unsigned(cfg) == ["school"]
    monkeypatch.setattr(gcal, "events", lambda c, s, e: gcal.fetch_events(c, "main", s, e, transport=tp))
    line = gcal.keep_job(conn, cfg, datetime(2026, 12, 15, 0, 5))
    assert line.endswith("0 removed, 0 pruned; not signed in: school") and not conn.in_transaction


def test_a_sign_in_that_fails_stops_the_whole_fetch_and_nothing_is_deleted(conn, cfg, tmp_path, monkeypatch):
    cfg = _two(cfg, tmp_path, monkeypatch)
    gcal.store(conn, [{"id": "kept", "summary": "Seminar kept", "start": "2026-12-17T09:00", "end": "2026-12-17T10:00", "all_day": False,
                       "self_status": None, "link": None}], LO, HI, cfg)
    conn.commit()
    real = gcal.events
    for status in (401, 403, 500):
        seen = []
        tp = _google({}, {("main", "primary"): [_timed("m1", "15:00")]}, seen, fail={("school", "primary"): status})
        monkeypatch.setattr(gcal, "events", lambda c, s, e, tp=tp: real(c, s, e, transport=tp))
        with pytest.raises(RuntimeError) as err:
            gcal.sweep_job(conn, cfg, datetime(2026, 12, 17, 8, 0))
        said = str(err.value)
        assert said == f"Google account school: HTTP {status}"                   # the account's name; no address, no title
        conn.rollback()
        assert [r["id"] for r in rows(conn, "SELECT id FROM calendar_events")] == ["kept"]


def test_a_calendar_list_that_fails_stops_the_whole_fetch_too(conn, cfg, tmp_path, monkeypatch):
    cfg = _two(cfg, tmp_path, monkeypatch, every=True)
    gcal.store(conn, [{"id": "kept", "summary": "Seminar kept", "start": "2026-12-17T09:00", "end": "2026-12-17T10:00", "all_day": False,
                       "self_status": None, "link": None}], LO, HI, cfg)
    conn.commit()
    real = gcal.events
    tp = _google({"main": [[_entry("main@example.org", primary=True)]]}, {}, [], fail={("school", "list"): 500})
    monkeypatch.setattr(gcal, "events", lambda c, s, e: real(c, s, e, transport=tp))
    with pytest.raises(RuntimeError) as err:
        gcal.keep_job(conn, cfg, datetime(2026, 12, 17, 0, 5))
    conn.rollback()
    assert str(err.value) == "Google account school: HTTP 500"
    assert [r["id"] for r in rows(conn, "SELECT id FROM calendar_events")] == ["kept"]


def test_a_token_file_that_goes_away_after_it_was_read_is_an_error_not_a_quiet_deletion(conn, cfg, tmp_path, monkeypatch):
    """`store` deletes what a fetch did not return, and a sign-in with no token file is passed over: without this a token
    file moved or deleted later would empty that account's events from the Calendar tab at the next sweep, in silence."""
    cfg = _two(cfg, tmp_path, monkeypatch)
    real = gcal.events
    tp = _google({}, {("main", "primary"): [_timed("m1", "15:00")], ("school", "primary"): [_timed("s1", "09:00")]}, [])
    monkeypatch.setattr(gcal, "events", lambda c, s, e: real(c, s, e, transport=tp))
    now = datetime(2026, 12, 17, 8, 0)
    gcal.sweep_job(conn, cfg, now)
    assert get_settings(conn)[gcal.READ_KEY] == ["school"] and not conn.in_transaction
    assert sorted(r["id"] for r in rows(conn, "SELECT id FROM calendar_events")) == ["m1", "s1"]
    (tmp_path / "google-token-school.json").unlink()
    for job in (gcal.sweep_job, gcal.keep_job):
        with pytest.raises(RuntimeError) as err:
            job(conn, cfg, now)
        conn.rollback()
        assert str(err.value) == ("Google account school: its token file is gone: run `python -m factotum google-auth --account school`, "
                                  "or take it out of sources.calendar.more_accounts")
        assert sorted(r["id"] for r in rows(conn, "SELECT id FROM calendar_events")) == ["m1", "s1"]
    cfg["sources"]["calendar"]["more_accounts"] = []                             # taken out of the file: its events go, on purpose
    gcal.sweep_job(conn, cfg, now)
    assert get_settings(conn)[gcal.READ_KEY] == [] and [r["id"] for r in rows(conn, "SELECT id FROM calendar_events")] == ["m1"]


def test_a_file_without_further_accounts_writes_no_setting(conn, cfg, monkeypatch):
    monkeypatch.setattr(gcal, "events", lambda c, s, e: [])
    gcal.sweep_job(conn, cfg, datetime(2026, 12, 17, 8, 0))
    gcal.keep_job(conn, cfg, datetime(2026, 12, 17, 0, 5))
    assert gcal.READ_KEY not in get_settings(conn)


def test_a_further_account_asks_for_its_own_token_file(cfg, tmp_path):
    cfg["sources"]["calendar"]["more_accounts"] = [{"name": "school", "token_file": str(tmp_path / "google-token-school.json")}]
    with pytest.raises(RuntimeError) as err:
        gcal.access_token(cfg, gcal.account(cfg, "school"))
    assert "google-token-school.json is missing: run `python -m factotum google-auth --account school`" in str(err.value)


def test_a_token_that_no_longer_works_names_its_account_and_the_command(cfg, tmp_path, monkeypatch):
    cfg = _two(cfg, tmp_path, monkeypatch)

    def token(c, account=None):
        if account:
            raise RuntimeError("the sign-in was refused")
        return "main"
    monkeypatch.setattr(gcal, "access_token", token)
    with pytest.raises(RuntimeError) as err:
        gcal.events(cfg, LO, HI, transport=_google({}, {}, []))
    assert str(err.value) == "Google account school: the sign-in was refused"


@pytest.mark.parametrize("more", [
    "school",
    [{"name": "school"}],
    [{"token_file": "config/google-token-school.json"}],
    [{"name": "main", "token_file": "config/google-token-school.json"}],
    [{"name": "Not a name!", "token_file": "config/google-token-school.json"}],
    [{"name": "school", "token_file": "config/google-token.json"}],
    [{"name": "school", "token_file": "config/../config/google-token.json"}],
    [{"name": "school", "token_file": "config/google-credentials.json"}],
    [{"name": "school", "token_file": "config/a.json"}, {"name": "school", "token_file": "config/b.json"}],
])
def test_a_wrong_more_accounts_entry_is_refused_in_words(cfg, more):
    cfg["sources"]["calendar"]["more_accounts"] = more
    with pytest.raises(RuntimeError) as err:
        gcal.accounts(cfg)
    assert str(err.value).startswith("sources.calendar.more_accounts: ")


def test_account_finds_one_by_name(cfg, tmp_path, monkeypatch):
    cfg = _two(cfg, tmp_path, monkeypatch)
    assert gcal.account(cfg, None)["name"] == "main" and gcal.account(cfg, "school")["token_file"] == tmp_path / "google-token-school.json"
    with pytest.raises(RuntimeError) as err:
        gcal.account(cfg, "work")
    assert str(err.value) == "no Google account named work in sources.calendar.more_accounts (it holds: school)"


# --- what the commands show --------------------------------------------------------------------------------------------------

def test_describe_says_what_each_sign_in_reads(cfg, tmp_path, monkeypatch):
    cfg = _two(cfg, tmp_path, monkeypatch, every=True)
    lists = {"main": [[_entry("main@example.org", primary=True)]],
             "school": [[_entry("school@example.org", primary=True), _entry("quiet@example.org", selected=False)]]}
    told = gcal.describe(cfg, transport=_google(lists, {}, []))
    assert [(a["name"], a["signed_in"], a["as"]) for a in told] == [("main", True, "main@example.org"), ("school", True, "school@example.org")]
    assert [(c["id"], c["read"]) for c in told[1]["calendars"]] == [("primary", True), ("quiet@example.org", False)]
    assert [c["error"] for c in told[1]["calendars"]] == [None, None]
    told = gcal.describe(cfg, transport=_google(lists, {}, [], fail={("school", "primary"): 404}))
    assert [c["error"] for c in told[1]["calendars"]] == ["HTTP 404", None] and told[1]["error"] is None   # which calendar, said once
    (tmp_path / "google-token-school.json").unlink()
    told = gcal.describe(cfg, transport=_google(lists, {}, []))
    assert told[1] == {"name": "school", "signed_in": False, "as": None, "calendars": [], "error": None}


def test_the_commands_take_an_account_and_list_the_calendars():
    from factotum import __main__ as M
    src = inspect.getsource(M)
    assert 'p.add_argument("--account"' in src and 'p.add_argument("--calendars"' in src
    assert "gcal.account(ecfg, a.account)" in src and "gcal.describe(ecfg)" in src


def test_the_token_of_another_sign_in_is_not_committed():
    ignored = (FIXTURE.parent.parent.parent / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "config/google-token*.json" in ignored
