"""The Calendar tab, stage 2, Task 1: Google Calendar events kept in the database. The `calendar_events` table, the window
`fetch_events` sends to Google (the owner's zone for a naive time), `stored_row` (an all-day end is the last day it covers),
`store` (replaced inside the window, kept outside, nothing deleted on a failed fetch), the prune, the daily wide fetch
(`keep_job`) and its scheduler branch, the sweep storing what it fetched, and the two file-only keys. Google is never called:
every fetch goes through `httpx.MockTransport` or a monkeypatched `gcal.events`. Made-up event titles only."""
import copy
import inspect
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import httpx
import pytest

from conftest import FIXTURE, task
from factotum import config as C, gcal
from factotum.db import add_link, connect, get_settings, init_db, rows, set_setting, upsert_task

ROOT = Path(__file__).resolve().parent.parent
LA = ZoneInfo("America/Los_Angeles")
SEVEN = {"id", "summary", "start", "end", "all_day", "self_status", "link"}


def _ev(i, start, end, all_day=False, summary=None, status="accepted"):
    return {"id": i, "summary": summary or f"Seminar {i}", "start": start, "end": end, "all_day": all_day,
            "self_status": status, "link": f"https://calendar.example/{i}"}


def _kept(conn):
    return {r["id"]: r for r in rows(conn, "SELECT * FROM calendar_events")}


def _google(items_pages, seen):
    """A fake Google: each request recorded (its decoded query), the pages answered in turn."""
    pages = list(items_pages)

    def handler(req):
        seen.append(dict(req.url.params))
        page = pages.pop(0)
        if isinstance(page, int):
            return httpx.Response(page, json={"error": {"code": page}})
        return httpx.Response(200, json=page)
    return httpx.MockTransport(handler)


# --- the window ------------------------------------------------------------------------------------------------------------

def test_a_naive_window_is_the_owners_local_time(cfg):
    seen = []
    items = {"items": [
        {"id": "e1", "summary": "Lab sync", "htmlLink": "https://calendar.example/e1", "start": {"dateTime": "2026-11-02T10:00:00-08:00"},
         "end": {"dateTime": "2026-11-02T11:00:00-08:00"}, "attendees": [{"email": "someone@example.org", "self": True, "responseStatus": "accepted"}]},
        {"id": "e2", "summary": "Seminar A", "start": {"date": "2026-11-03"}, "end": {"date": "2026-11-05"}},
    ]}
    evs = gcal.fetch_events(cfg, "tok", datetime(2026, 11, 1), datetime(2026, 11, 8), transport=_google([items], seen))
    assert seen[0]["timeMin"] == "2026-11-01T00:00:00-07:00"            # PDT
    assert seen[0]["timeMax"] == "2026-11-08T00:00:00-08:00"            # PST: the change of offset between them
    assert seen[0]["timeZone"] == "America/Los_Angeles" and seen[0]["singleEvents"] == "true"
    assert [set(e) for e in evs] == [SEVEN, SEVEN]                         # exactly the seven keys
    assert evs[0]["start"] == "2026-11-02T10:00" and evs[1]["all_day"] is True
    # an aware time is sent as its own isoformat()
    seen.clear()
    aware = datetime(2026, 11, 1, tzinfo=LA)
    gcal.fetch_events(cfg, "tok", aware, aware + timedelta(days=3), transport=_google([{"items": []}], seen))
    assert seen[0]["timeMin"] == aware.isoformat() and seen[0]["timeMax"] == (aware + timedelta(days=3)).isoformat()
    # no owner.timezone: a naive time is UTC
    bare = copy.deepcopy(cfg)
    bare["owner"].pop("timezone", None)
    seen.clear()
    gcal.fetch_events(bare, "tok", datetime(2026, 11, 1), datetime(2026, 11, 8), transport=_google([{"items": []}], seen))
    assert seen[0]["timeMin"] == "2026-11-01T00:00:00+00:00" and seen[0]["timeMax"] == "2026-11-08T00:00:00+00:00"
    # the helpers
    assert gcal._instant(datetime(2026, 7, 1, 9, 30), cfg) == "2026-07-01T09:30:00-07:00"
    assert gcal._local(datetime(2026, 11, 2, 18, 0, tzinfo=ZoneInfo("UTC")), cfg) == datetime(2026, 11, 2, 10, 0)
    assert gcal._local(datetime(2026, 11, 2, 18, 0), cfg) == datetime(2026, 11, 2, 18, 0)


# --- the row ---------------------------------------------------------------------------------------------------------------

def test_an_all_day_end_is_the_last_day_it_covers():
    at = "2026-11-28T08:00:00+00:00"
    r = gcal.stored_row(_ev("a", "2026-12-03", "2026-12-05", all_day=True), at)
    assert r == {"id": "a", "summary": "Seminar a", "start_at": "2026-12-03", "end_at": "2026-12-04", "all_day": 1,
                 "self_status": "accepted", "link": "https://calendar.example/a", "seen_at": at}
    assert gcal.stored_row(_ev("b", "2026-12-03", "2026-12-04", all_day=True), at)["end_at"] == "2026-12-03"
    assert gcal.stored_row(_ev("c", "2026-12-03", "2026-12-03", all_day=True), at)["end_at"] == "2026-12-03"   # malformed: never before the start
    assert gcal.stored_row(_ev("c2", "2026-12-03", "", all_day=True), at)["end_at"] == "2026-12-03"
    t = gcal.stored_row(_ev("d", "2026-12-02T23:30", "2026-12-03T00:30"), at)
    assert (t["start_at"], t["end_at"], t["all_day"]) == ("2026-12-02T23:30", "2026-12-03T00:30", 0)
    assert gcal.stored_row(_ev("e", "2026-12-02T23:30", ""), at)["end_at"] == "2026-12-02T23:30"   # no end: the start
    assert gcal.stored_row(_ev(None, "2026-12-02T23:30", ""), at) is None
    assert gcal.stored_row(_ev("f", "", ""), at) is None
    # the span: an all-day row runs from its first day's midnight to the midnight after its last day
    assert gcal._span(r) == (datetime(2026, 12, 3), datetime(2026, 12, 5))
    assert gcal._span(t) == (datetime(2026, 12, 2, 23, 30), datetime(2026, 12, 3, 0, 30))


# --- the store -------------------------------------------------------------------------------------------------------------

def test_store_replaces_inside_the_window_and_keeps_outside(conn, cfg):
    lo, hi = datetime(2026, 12, 1), datetime(2026, 12, 8)
    a = _ev("A", "2026-12-02T10:00", "2026-12-02T11:00")
    b = _ev("B", "2026-12-03", "2026-12-04", all_day=True)
    c = _ev("C", "2026-11-20T10:00", "2026-11-20T11:00")                    # ended before the window
    d = _ev("D", "2026-12-08T09:00", "2026-12-08T10:00")                    # starts at the window's end: after it
    e = _ev("E", "2026-11-30", "2026-12-02", all_day=True)                  # all-day, its last day the window's first
    f = _ev("F", "2026-11-30T23:00", "2026-12-01T01:00")                    # timed, crossing the window's start
    g = _ev("G", "2026-11-30", "2026-12-01", all_day=True)                  # all-day, its last day the day before: outside
    h = _ev("H", "2026-11-30T22:00", "2026-12-01T00:00")                    # ends exactly at the window's start: outside
    assert gcal.store(conn, [a, b, c, d, e, f, g, h], lo, hi, cfg) == {"kept": 8, "removed": 0}
    conn.commit()
    assert set(_kept(conn)) == set("ABCDEFGH")
    assert _kept(conn)["E"]["end_at"] == "2026-12-01"
    a2 = dict(a, summary="Seminar A retitled")
    assert gcal.store(conn, [a2], lo, hi, cfg) == {"kept": 1, "removed": 3}
    conn.commit()
    k = _kept(conn)
    assert set(k) == {"A", "C", "D", "G", "H"}                               # B, E and F were inside and not returned
    assert k["A"]["summary"] == "Seminar A retitled"
    # an aware window is converted to the owner's wall clock: 17:00 to 20:00 UTC on Dec 2 is 09:00 to 12:00 there, over A
    utc = ZoneInfo("UTC")
    assert gcal.store(conn, [], datetime(2026, 12, 2, 17, tzinfo=utc), datetime(2026, 12, 2, 20, tzinfo=utc), cfg) == {"kept": 0, "removed": 1}
    assert set(_kept(conn)) == {"C", "D", "G", "H"}
    conn.rollback()


def test_a_failed_fetch_deletes_nothing(conn, cfg, monkeypatch):
    lo, hi = datetime(2026, 12, 1), datetime(2026, 12, 8)
    gcal.store(conn, [_ev("A", "2026-12-02T10:00", "2026-12-02T11:00")], lo, hi, cfg)
    conn.commit()
    page1 = {"items": [{"id": "Z", "summary": "Lab sync", "start": {"dateTime": "2026-12-02T09:00:00-08:00"}, "end": {"dateTime": "2026-12-02T09:30:00-08:00"}}],
             "nextPageToken": "p2"}
    for second in (500, 403):
        seen = []
        tp = _google([page1, second], seen)
        monkeypatch.setattr(gcal, "events", lambda c, s, e, tp=tp: gcal.fetch_events(c, "tok", s, e, transport=tp))
        with pytest.raises(httpx.HTTPStatusError) as err:
            gcal.keep_job(conn, cfg, datetime(2026, 12, 3, 0, 5))
        assert "Lab sync" not in str(err.value)
        conn.rollback()
        assert set(_kept(conn)) == {"A"} and len(seen) == 2


def test_the_prune_deletes_only_what_ended_400_days_ago(conn, cfg):
    lo, hi = datetime(2025, 10, 1), datetime(2025, 11, 1)
    gcal.store(conn, [_ev("old", "2025-10-20", "2025-10-24", all_day=True),          # last day 2025-10-23
                      _ev("edge", "2025-10-24T09:00", "2025-10-24T10:00"),
                      _ev("timed-old", "2025-10-23T22:00", "2025-10-23T23:00")], lo, hi, cfg)
    assert gcal.prune(conn, date(2026, 11, 28)) == 2
    conn.commit()
    assert set(_kept(conn)) == {"edge"}
    assert gcal.PRUNE_DAYS == 400


# --- the daily wide fetch --------------------------------------------------------------------------------------------------

def test_keep_job_fetches_the_wide_window_and_records_it(conn, cfg, monkeypatch):
    seen = []
    tp = _google([{"items": [{"id": "k1", "summary": "Seminar A", "start": {"date": "2026-12-03"}, "end": {"date": "2026-12-04"}}]},
                  {"items": []}, {"items": []}], seen)
    monkeypatch.setattr(gcal, "access_token", lambda c: "tok")
    monkeypatch.setattr(gcal, "events", lambda c, s, e: gcal.fetch_events(c, "tok", s, e, transport=tp))
    line = gcal.keep_job(conn, cfg, datetime(2026, 11, 28, 0, 5))
    assert seen[0]["timeMin"] == "2026-08-30T00:00:00-07:00" and seen[0]["timeMax"] == "2027-12-04T00:00:00-08:00"
    assert get_settings(conn)[gcal.KEPT_KEY] == {"from": "2026-08-30", "to": "2027-12-03"}
    assert line == "kept 1 events from 2026-08-30 to 2027-12-03; 0 removed, 0 pruned"
    assert "Seminar" not in line and not conn.in_transaction
    assert set(_kept(conn)) == {"k1"}
    gcal.keep_job(conn, cfg, datetime(2026, 11, 29, 0, 5))                   # the next day: the older first day stays
    assert get_settings(conn)[gcal.KEPT_KEY] == {"from": "2026-08-30", "to": "2027-12-04"}
    assert _kept(conn) == {}                                                  # inside the window and no longer returned
    later = date(2026, 11, 29) + timedelta(days=500)
    gcal.keep_job(conn, cfg, datetime.combine(later, datetime.min.time()).replace(hour=1))
    assert get_settings(conn)[gcal.KEPT_KEY]["from"] == (later - timedelta(days=400)).isoformat()
    assert not conn.in_transaction


def test_the_sweep_stores_what_it_fetched_and_still_closes(conn, cfg, monkeypatch):
    for i in (1, 2, 3):
        upsert_task(conn, task(id=i, name=f"t{i}", due="2026-10-31", hard=1))
    add_link(conn, 1, "calendar", "ev1", "accepted, passed"); add_link(conn, 2, "calendar", "ev2", "not accepted")
    add_link(conn, 3, "calendar", "ev3", "future"); conn.commit()
    evs = [_ev("ev1", "2026-10-31T10:00", "2026-10-31T11:00"), _ev("ev2", "2026-10-31T10:00", "2026-10-31T11:00", status=None),
           _ev("ev3", "2026-11-09T10:00", "2026-11-09T11:00")]
    asked = []
    monkeypatch.setattr(gcal, "events", lambda c, s, e: (asked.append((s, e)), evs)[1])
    now = datetime(2026, 11, 1, 8, 0)
    out = gcal.sweep_job(conn, cfg, now)
    assert asked == [(now - timedelta(days=1), now + timedelta(days=14))]
    assert "Task-1" in out and not conn.in_transaction
    st = {r[0]: r[1] for r in conn.execute("SELECT id, status FROM tasks")}
    assert st == {1: "done", 2: "open", 3: "open"}
    assert set(_kept(conn)) == {"ev1", "ev2", "ev3"}
    other = connect(conn.execute("PRAGMA database_list").fetchone()[2])     # committed: another connection sees the rows
    assert other.execute("SELECT COUNT(*) FROM calendar_events").fetchone()[0] == 3
    other.close()
    assert not hasattr(gcal, "_cache")


# --- the scheduler ---------------------------------------------------------------------------------------------------------

def test_the_scheduler_keeps_once_a_day_when_the_calendar_is_on(conn, cfg):
    from factotum.scheduler import Scheduler
    calls = []
    fail = {"on": False}

    def keep_job(c, ecfg, now):
        calls.append(("keep", now))
        if fail["on"]:
            c.execute("INSERT INTO calendar_events (id, start_at, end_at, seen_at) VALUES ('x', '2026-12-01', '2026-12-01', 't')")
            raise RuntimeError("Google said no")
        return "kept 0 events from 2026-08-30 to 2027-12-03; 0 removed, 0 pruned"
    cal = SimpleNamespace(sweep_job=lambda c, ecfg, now: calls.append(("sweep", now)), keep_job=keep_job)
    for k in ("notify.ntfy.enabled", "notify.morning_brief.enabled", "sources.canvas.enabled", "sources.mail.enabled", "sinks.notion_tasks_mirror.enabled"):
        set_setting(conn, k, False)
    set_setting(conn, "sources.calendar.enabled", True)
    conn.commit()
    s = Scheduler(cfg, conn, push=lambda *a, **k: None, calendar=cal)
    s.tick(datetime(2026, 11, 28, 0, 5))
    s.tick(datetime(2026, 11, 28, 10, 0))
    assert [k for k, _ in calls] == ["keep", "sweep", "sweep"]
    assert not conn.in_transaction
    s.tick(datetime(2026, 11, 29, 0, 1))
    assert [k for k, _ in calls].count("keep") == 2
    assert rows(conn, "SELECT kind, ok, summary FROM runs WHERE kind = 'calendar_keep'")[0]["summary"].startswith("kept 0 events")
    # off: neither
    set_setting(conn, "sources.calendar.enabled", False); conn.commit()
    calls.clear()
    s.tick(datetime(2026, 11, 30, 9, 0))
    assert calls == []
    # a keep_job that raises: one failed row, its write rolled back, no retry within the hour
    set_setting(conn, "sources.calendar.enabled", True); conn.commit()
    fail["on"] = True
    s.tick(datetime(2026, 12, 1, 0, 5))
    s.tick(datetime(2026, 12, 1, 0, 40))
    assert [k for k, _ in calls].count("keep") == 1
    bad = rows(conn, "SELECT ok, error FROM runs WHERE kind = 'calendar_keep' AND ok = 0")
    assert len(bad) == 1 and "Google said no" in bad[0]["error"]
    assert conn.execute("SELECT COUNT(*) FROM calendar_events").fetchone()[0] == 0 and not conn.in_transaction
    s.tick(datetime(2026, 12, 1, 1, 10))                                     # after the hour: once more
    assert [k for k, _ in calls].count("keep") == 2 and not conn.in_transaction
    assert "calendar_keep" in inspect.getmodule(Scheduler).__doc__


# --- guards ----------------------------------------------------------------------------------------------------------------

def test_only_gcal_writes_calendar_events():
    write = re.compile(r"\b(INSERT\s+(OR\s+\w+\s+)?INTO|UPDATE|DELETE\s+FROM|REPLACE\s+INTO)\s+calendar_events\b", re.I)
    found = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "factotum").rglob("*.py") if write.search(p.read_text(encoding="utf-8")))
    assert found == ["factotum/gcal.py"]
    text = (ROOT / "factotum" / "gcal.py").read_text(encoding="utf-8")
    writers = set()
    for m in write.finditer(text):
        head = text.rfind("\ndef ", 0, m.start())
        writers.add(re.match(r"\ndef (\w+)", text[head:]).group(1))
    assert writers == {"store", "prune"}


def test_no_review_module_names_calendar_events():
    """Review and the walk never name the table; the voice modules never read or write it. `aloud/assistant.py` names the MCP
    tool `calendar_events` (another thing of the same name, in OTHERS_TOOLS), so for the voice modules a statement naming the
    table is what is looked for."""
    f = ROOT / "factotum"
    files = sorted(f.glob("review_*.py")) + [f / "walk.py"]
    assert len(files) > 4
    for p in files:
        assert "calendar_events" not in p.read_text(encoding="utf-8"), p.name
    sql = re.compile(r"\b(FROM|INTO|UPDATE|JOIN|TABLE(\s+IF\s+NOT\s+EXISTS)?)\s+calendar_events\b", re.I)
    voice = sorted((f / "aloud").glob("*.py"))
    assert len(voice) > 4
    for p in voice:
        assert not sql.search(p.read_text(encoding="utf-8")), p.name


def test_the_keep_keys_are_the_codes_in_the_three_files():
    root = FIXTURE.parent.parent.parent / "config"
    example = root / ("factotum." + "example.yaml")
    for path in (example, root / "factotum.starter.yaml", FIXTURE):
        c = C.load(path)
        assert C.get(c, "sources.calendar.keep_days_back") == 90 == gcal.KEEP_BACK, path.name
        assert C.get(c, "sources.calendar.keep_days_ahead") == 370 == gcal.KEEP_AHEAD, path.name
    src = inspect.getsource(gcal.keep_job)
    assert '"sources.calendar.keep_days_back", 90)' in src and '"sources.calendar.keep_days_ahead", 370)' in src
    assert "keep_days" not in "".join(C.SETTINGS_KEYS)                         # file only: no Settings key


def test_a_fresh_database_has_the_table_and_index(tmp_path):
    from factotum.__main__ import _not_migrated
    c = connect(tmp_path / "f.db")
    init_db(c)
    assert [r[1] for r in c.execute("PRAGMA table_info(calendar_events)")] == ["id", "summary", "start_at", "end_at", "all_day", "self_status", "link", "seen_at"]
    assert c.execute("SELECT tbl_name FROM sqlite_master WHERE type = 'index' AND name = 'idx_calendar_events_start'").fetchone()[0] == "calendar_events"
    assert c.execute("PRAGMA user_version").fetchone()[0] == 3
    assert _not_migrated(c) is None
    c.execute("DROP TABLE calendar_events")                                  # a file stage 1 made
    c.commit()
    assert _not_migrated(c) == "it has no calendar_events"
    init_db(c)
    assert _not_migrated(c) is None
    c.close()
