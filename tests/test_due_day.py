"""The day of a due is the owner's day of that instant (S6, the lead's Ruling 4): a date alone is that date, a date and a
time with no offset is the owner's local time, a date and a time with an offset is converted to `owner.timezone` first.
Every surface that turns a task's due into a day reads it through `definitions.due_day`. A fixed day and a fixed zone in
the config: never the wall clock, never the process's TZ."""
import re
from datetime import date, datetime

import pytest

from factotum import config as C, definitions as D
from factotum.db import upsert_task

LA = {"owner": {"timezone": "America/Los_Angeles"}}
TOKYO = {"owner": {"timezone": "Asia/Tokyo"}}
DAY24, DAY25 = date(2026, 11, 24), date(2026, 11, 25)
CANVAS = "2026-11-25T07:59:00.000+00:00"            # 11:59 pm on the 24th in Los Angeles, written in UTC


def test_a_date_alone_is_that_date():
    assert D.due_day("2026-11-25", LA) == date(2026, 11, 25)


def test_a_time_with_no_offset_is_the_owners_local_time():
    assert D.due_day("2026-11-25T23:30", LA) == date(2026, 11, 25)


def test_an_offset_is_converted_to_the_owners_zone_first():
    assert D.due_day("2026-11-25T07:59:00.000+00:00", LA) == date(2026, 11, 24)   # 11:59 pm on the 24th
    assert D.due_day("2026-11-25T07:59:00Z", LA) == date(2026, 11, 24)
    assert D.due_day("2026-11-24T23:59:00-08:00", LA) == date(2026, 11, 24)        # the same instant, written locally
    assert D.due_day("2026-11-24T23:59:00+09:00", LA) == date(2026, 11, 24)        # 06:59 that morning in LA


def test_no_config_or_no_zone_keeps_the_written_date():
    assert D.due_day("2026-11-25T07:59:00+00:00", None) == date(2026, 11, 25)
    assert D.due_day("2026-11-25T07:59:00+00:00", {}) == date(2026, 11, 25)
    assert D.due_day("2026-11-25T07:59:00+00:00", {"owner": {"timezone": ""}}) == date(2026, 11, 25)


def test_a_misspelt_zone_never_raises_and_keeps_the_written_date():
    for zone in ("America/Los_Angles", "Mars/Base", "UTC+3", 5, None, "../../etc/passwd"):
        assert D.due_day(CANVAS, {"owner": {"timezone": zone}}) == DAY25, zone
        assert D.owner_zone({"owner": {"timezone": zone}}) is None, zone


def test_nonsense_is_none_and_never_raises():
    for bad in (None, "", "soon", "2026-13-45", "2026-11-25T99:99", 5, [], "2026-11-25T07:59:00+99:00"):
        assert D.due_day(bad, LA) is None, bad


def test_seconds_milliseconds_and_z():
    for s in ("2026-11-25T07:59:00Z", "2026-11-25T07:59:00.000Z", "2026-11-25T07:59:00.123456+00:00", "2026-11-25T07:59+00:00",
              "2026-11-25 07:59:00+00:00"):
        assert D.due_day(s, LA) == DAY24, s


def test_exactly_midnight_where_the_owner_is():
    assert D.due_day("2026-11-25T08:00:00Z", LA) == DAY25                 # 00:00 on the 25th in Los Angeles
    assert D.due_day("2026-11-25T07:59:59.999Z", LA) == DAY24
    assert D.due_day("2026-11-25T00:00", LA) == DAY25


def test_across_the_daylight_saving_changes():
    # March 8, 2026: Los Angeles moves from UTC-8 to UTC-7 at 2 am
    assert D.due_day("2026-03-08T07:30:00Z", LA) == date(2026, 3, 7)      # 11:30 pm PST on the 7th
    assert D.due_day("2026-03-08T09:59:00Z", LA) == date(2026, 3, 8)      # 1:59 am PST
    assert D.due_day("2026-03-09T06:59:00Z", LA) == date(2026, 3, 8)      # 11:59 pm PDT on the 8th
    assert D.due_day("2026-03-09T07:00:00Z", LA) == date(2026, 3, 9)      # midnight PDT
    # November 1, 2026: back from UTC-7 to UTC-8 at 2 am
    assert D.due_day("2026-11-01T06:59:00Z", LA) == date(2026, 10, 31)    # 11:59 pm PDT on Oct 31
    assert D.due_day("2026-11-01T07:00:00Z", LA) == date(2026, 11, 1)
    assert D.due_day("2026-11-02T07:59:00Z", LA) == date(2026, 11, 1)     # 11:59 pm PST on the 1st
    assert D.due_day("2026-11-02T08:00:00Z", LA) == date(2026, 11, 2)


def test_a_zone_east_of_utc():
    assert D.due_day("2026-11-25T16:00:00+00:00", TOKYO) == date(2026, 11, 26)     # 1 am on the 26th in Tokyo
    assert D.due_day("2026-11-25T14:59:00+00:00", TOKYO) == DAY25


def row(**kw):
    return dict({"id": 1, "status": "open", "hard": 0, "mentions": 1, "project": "COMPE 510"}, **kw)


def test_days_to_and_due_class_for_the_canvas_shape():
    assert D.days_to(row(due=CANVAS), DAY24, LA) == 0
    assert D.days_to(row(due=CANVAS), DAY24) == 1                          # no config: the written date, as before
    assert D.due_class(row(due=CANVAS), DAY24, LA) == "today"
    assert D.due_class(row(due=CANVAS, hard=1), DAY25, LA) == "overdue"
    assert D.due_class(row(due=CANVAS), DAY25, LA) == "slipped"
    assert D.reason(row(due=CANVAS, hard=1), DAY25, LA, None)["fact"] == "overdue"


def test_due_sort_puts_two_shapes_in_instant_order():
    local_nine = row(id=1, due="2026-11-24T21:00")                        # 9 pm in Los Angeles
    offset_eight_thirty = row(id=2, due="2026-11-25T04:30:00Z")           # 8:30 pm in Los Angeles, written the next day
    date_only = row(id=3, due="2026-11-24")
    next_day = row(id=4, due="2026-11-25")
    none = row(id=5, due=None)
    rows = [none, next_day, local_nine, offset_eight_thirty, date_only]
    assert [t["id"] for t in sorted(rows, key=lambda t: D.due_sort(t, LA))] == [3, 2, 1, 4, 5]
    assert [t["id"] for t in sorted(rows, key=D.orders(LA)["due"])] == [3, 2, 1, 4, 5]
    assert [t["id"] for t in sorted(rows, key=D.ORDERS["due"])] == [3, 1, 4, 2, 5]          # no zone: the written text, as before
    soft = [dict(t, hard=0) for t in rows if t["due"]]
    assert [t["id"] for t in sorted(soft, key=D.orders(LA)["slipped"])] == [4, 1, 2, 3]       # newest first


# --- one instant, written two ways: every surface gives them one day ---------------------------------------------

def _twins(conn):
    base = dict(project="COMPE 510", status="open", hard=1, mentions=1, created_at="2026-10-01T08:00:00+00:00",
                edited_at="2026-10-01T08:00:00+00:00", last_mention_at="2026-11-20", due_is_datetime=1)
    a = upsert_task(conn, dict(base, name="Written in UTC", due=CANVAS))
    b = upsert_task(conn, dict(base, name="Written where the owner is", due="2026-11-24T23:59"))
    conn.commit()
    return a, b


def test_one_instant_in_two_shapes_is_one_day_everywhere(conn, cfg, monkeypatch):
    from factotum import brief, relations, reminders, search, spoken, views
    assert C.get(cfg, "owner.timezone") == "America/Los_Angeles"
    monkeypatch.setattr(reminders, "local_now", lambda c: datetime(2026, 11, 24, 9, 0))
    a, b = _twins(conn)
    rows = relations.annotate(conn, [dict(r) for r in conn.execute("SELECT * FROM tasks ORDER BY id")], cfg)
    ta, tb = rows
    assert D.due_class(ta, DAY24, cfg) == D.due_class(tb, DAY24, cfg) == "today"
    assert relations.score_one(ta, DAY24, cfg) == relations.score_one(tb, DAY24, cfg)
    lists = views.screen_lists(conn, cfg, today=DAY24)
    where = {g["key"]: g["ids"] for g in lists["today"]["all"] + lists["timeline"]["all"] if a in g["ids"] or b in g["ids"]}
    assert all(a in ids and b in ids for ids in where.values()) and "today:today" in where and "timeline:today" in where
    text = brief.build(conn, cfg, DAY24)["text"]
    section = text.split("Due today\n")[1].split("\n\n")[0]
    assert f"Task-{a} " in section and f"Task-{b} " in section and "Due tomorrow" not in text.split("Due today\n")[0][-30:]
    found = search.run(conn, cfg, DAY24, date_field="due", date_from="2026-11-24", date_to="2026-11-24")
    assert sorted(r["id"] for r in found["results"]) == [a, b]
    assert not search.run(conn, cfg, DAY24, date_field="due", date_from="2026-11-25", date_to="2026-11-25")["results"]
    tz = D.owner_zone(cfg)
    said = [spoken._task_due(t, DAY24, tz) for t in rows]
    assert said[0] == said[1] and "today" in said[0] and "11:59 PM" in said[0]
    assert D.days_to(dict(ta, due=relations.decorate(conn, [dict(ta)], DAY24, cfg)[0]["due"]), DAY24, cfg) == 0
    assert relations.decorate(conn, [dict(ta)], DAY24, cfg)[0]["days_until_due"] == 0


def test_a_task_that_frees_an_offset_due_is_needed_by_the_owners_day(conn, cfg):
    from factotum import relations
    firm = upsert_task(conn, dict(name="Firm, written in UTC", project="COMPE 510", status="open", hard=1, due=CANVAS, mentions=1))
    step = upsert_task(conn, dict(name="Frees it", project="COMPE 510", status="open", hard=0, mentions=1))
    relations.add(conn, firm, step, "waits_on", None, "ui", None, at="2026-11-15T08:00:00+00:00")
    conn.commit()
    rel = relations.annotate(conn, [{"id": step}], cfg)[0]["rel"]
    assert rel["needed_by"] == "2026-11-24" and rel["needed_by_id"] == firm
    assert relations.annotate(conn, [{"id": step}])[0]["rel"]["needed_by"] == "2026-11-25"          # no config: as before


# --- the source: no reader outside dates.py and definitions.py turns a task's due into a day by itself -------------

# The patterns: parse_date / days_until / date.fromisoformat / a [:10] slice applied to something named due (a row's
# "due", `due`, `task_due`). Each allowed line is named with its reason; a new one must be added here on purpose.
DUE_TO_DAY = re.compile(r"""(?:parse_date|days_until|fromisoformat)\([^)\n]{0,60}?(?:\b|_)due\b"""          # parse_date(t.get("due"))
                        r"""|["']due["'][^\[\n]{0,24}\[\s*:\s*1[06]\s*\]"""                                  # str(t["due"])[:10]
                        r"""|\bdue\)?\s*\[\s*:\s*1[06]\s*\]""")                                             # str(due)[:16]
ALLOWED = {
    # (file, a fragment of the line): why it may read a due by itself. Nothing else outside dates.py and definitions.py.
    ("review_decide.py", "datetime.fromisoformat(str(due))"): "checks that a staged due is a date or a datetime (a shape, not a day)",
    ("sync_file.py", 'f["due"] = str(f["due"])[:16]'): "cuts a due a recording proposes to minutes before it is stored (a write)",
    ("sync_file.py", 'datetime.fromisoformat(f["due"])'): "checks that a due a recording proposes is a datetime (a shape)",
}
THROUGH = "definitions.due_"            # a line that reads the due through the definitions (a slice of `due_local`'s text is
                                        # of the owner's clock already) is not reading it by itself


def test_no_reader_turns_a_due_into_a_day_by_itself():
    root = C.ROOT / "factotum"
    bad, used = [], set()
    for p in sorted(root.rglob("*.py")):
        if p.name in ("dates.py", "definitions.py"):
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            s = line.strip()
            if s.startswith("#") or not DUE_TO_DAY.search(s) or THROUGH in s:
                continue
            hit = [k for k in ALLOWED if p.name == k[0] and k[1] in s]
            if hit:
                used.update(hit)
                continue
            bad.append(f"{p.relative_to(root)}:{n}: {s[:120]}")
    assert not bad, "\n".join(bad)
    assert used == set(ALLOWED), f"allowed but not found (remove them): {set(ALLOWED) - used}"


def test_the_source_test_finds_what_it_is_meant_to():
    for s in ('d = parse_date(t.get("due"))', 'x = str(t["due"])[:10]', 'days_until(task.get("due"), today)',
              'date.fromisoformat(str(t["due"])[:10])', 'parse_date(r.get("task_due"))', 'b["due"][:10]'):
        assert DUE_TO_DAY.search(s), s
    for s in ('parse_date(task.get("snoozed_until"))', 'parse_date(t.get("created_at"))', 'definitions.due_day(t.get("due"), cfg)',
              'str(r.get("fire_at") or "")[:10]'):
        assert not DUE_TO_DAY.search(s), s
