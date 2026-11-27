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


# --- the source: no reader outside dates.py turns a task's due into a day by itself --------------------------------

# What a due may not be given to, outside the definitions' own helpers: parse_date / days_until / fromisoformat (a day by
# its written date), say_day / say_whose / day_words / when_words (said or labelled by its written date), a prompt's cut
# `_q(…, n)`, a first-ten or first-sixteen slice (`[:10]`, `[0:16]`), `.split("T")[0]`, or a field named for a day
# (`fact_day`, `why_day`, …) set to the raw due. "Something named due" is a row's "due", `due`, `task_due`.
DUE = r"""(?:\b|_)due\b"""
DUE_TO_DAY = re.compile(
    r"""(?:parse_date|days_until|fromisoformat|say_day|say_whose|day_words|when_words|\b_q)\([^)\n]{0,60}?""" + DUE    # parse_date(t.get("due"))
    + r"""|["']due["'][^\[\n]{0,24}\[\s*0?\s*:\s*1[06]\s*\]"""                                                    # str(t["due"])[:10]
    + r"""|\bdue\)?\s*\[\s*0?\s*:\s*1[06]\s*\]"""                                                              # str(due)[0:16]
    + r"""|""" + DUE + r"""["'\])]{0,3}[^\n]{0,20}\.split\(\s*["']T["']"""                                          # due.split("T")[0]
    + r"""|_day["']?\s*[:=]\s*(?:\w+\.get\(\s*["']due["']\s*\)|\w+\[\s*["']due["']\s*\]|due\b)""")             # "fact_day": due
# A call to the definitions' due helpers is taken out of the line before the patterns look, so a line that reads a due
# through them AND by itself is still caught; a slice of `due_local`'s text is of the owner's clock already.
THROUGH = re.compile(r"""(?:definitions|Df|D)\.due_(?:day|local|at|sort)\((?:[^()]|\([^()]*\))*\)""")
ALLOWED = {
    # (file, a fragment of the line): why it may read a due by itself. Nothing else outside dates.py.
    ("review_decide.py", "datetime.fromisoformat(str(due))"): "checks that a staged due is a date or a datetime (a shape, not a day)",
    ("tagging.py", "'yes' if t.get('due') and t.get('hard') else 'no'"): "tells the tagging run only WHETHER a task has a firm date (presence, never a day; task stats 1b)",
    ("sync_file.py", 'f["due"] = str(f["due"])[:16]'): "cuts a due a recording proposes to minutes before it is stored (a write)",
    ("sync_file.py", 'datetime.fromisoformat(f["due"])'): "checks that a due a recording proposes is a datetime (a shape)",
    ("review_decide.py", '"label": f"due {day_words(due)}"'): "labels the due a Review decision stages (the owner's own value)",
    ("recommend.py", "when_words(due) if \"T\" in due else day_words(due)"): "words for a proposal's due (the planner's value, no offset)",
    ("review_mcp.py", 'SAID["s_due_change"].format(day=dates.say_day(due, today))'): "says a proposal's due as written (the planner's value)",
}


def reads_due_itself(line: str) -> bool:
    """Whether a line of code turns a task's due into a day without the definitions."""
    s = line.strip()
    return not s.startswith("#") and bool(DUE_TO_DAY.search(THROUGH.sub("", s)))


def test_no_reader_turns_a_due_into_a_day_by_itself():
    root = C.ROOT / "factotum"
    bad, used = [], set()
    for p in sorted(root.rglob("*.py")):
        if p.name == "dates.py":
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if not reads_due_itself(line):
                continue
            hit = [k for k in ALLOWED if p.name == k[0] and k[1] in line]
            if hit:
                used.update(hit)
                continue
            bad.append(f"{p.relative_to(root)}:{n}: {line.strip()[:120]}")
    assert not bad, "\n".join(bad)
    assert used == set(ALLOWED), f"allowed but not found (remove them): {set(ALLOWED) - used}"


@pytest.mark.parametrize("line", [
    'd = parse_date(t.get("due"))', 'x = str(t["due"])[:10]', 'days_until(task.get("due"), today)', 'b["due"][:10]',
    'date.fromisoformat(str(t["due"])[:10])', 'parse_date(r.get("task_due"))', 'x = str(due)[0:10]', 't["due"].split("T")[0]',
    'due=review_decide.day_words(t["due"]) if t["due"] else None', '"due": review_decide.day_words(due) if due else None',
    "due = f\"due {_q(n['due'], 20)}\"", 'day = dates.say_day(t.get("due"), today)', 'out = {"fact": fact, "fact_day": due, "why": None}',
    'x = definitions.due_day(t["due"], cfg) or parse_date(t["due"])'])         # a right read beside a wrong one is still found
def test_the_source_test_finds_a_due_read_by_itself(line):
    assert reads_due_itself(line), line


@pytest.mark.parametrize("line", [
    'parse_date(task.get("snoozed_until"))', 'parse_date(t.get("created_at"))', 'definitions.due_day(t.get("due"), cfg)',
    'str(r.get("fire_at") or "")[:10]', 'due=review_decide.day_words(definitions.due_local(t["due"], cfg))',
    "due = f\"due {_q(definitions.due_local(n['due'], cfg), 20)}\"", 'say_day(f["snoozed_until"], today, time=False)',
    "{flat(str(definitions.due_local(r['due'], cfg)))[:16]}", '"fact_day": definitions.due_local(due, cfg)',
    '# parse_date(t.get("due")) in a comment'])
def test_the_source_test_lets_a_read_through_the_definitions_pass(line):
    assert not reads_due_itself(line), line


# --- fix round 1: the Review list, the ripple prompt, a reason's date fact, Search's sort ------------------------

def test_reviews_list_its_group_rows_and_the_spoken_card_name_one_day(conn, cfg):
    """A due written in UTC for 11:59 pm on Tuesday the 24th (Los Angeles), Review's day Thursday the 19th: the list's
    row ("Tue Nov 24"), a group member's row and the spoken card ("Tuesday at 11:59 PM") all name the owner's day."""
    from test_review_groups import begin, first_on_group, group_of, mv, new, view
    new(conn, 1, rec="of_aaa", due=CANVAS)
    new(conn, 2, rec="of_aaa", due="2026-11-26")
    new(conn, 3, due=CANVAS)
    v = begin(conn, cfg)
    rows_ = {r["key"]: r for r in v["list"]}
    assert rows_["t:3"]["due"] == "Tue Nov 24"
    member = next(m for m in group_of(v)["members"] if m["key"] == "t:1")
    assert member["due"] == "Tue Nov 24"
    if v["cursor_key"] != "t:3":
        _, v = mv(conn, cfg, "goto", key="t:3", from_key=None)
    say = v["current"]["spoken"]["say"]
    assert "Tuesday at 11:59 PM" in say and "Wednesday" not in say, say
    _, g = first_on_group(conn, cfg)
    said = [m.get("spoken", {}).get("say", "") for m in g["current"]["item"]["members"] if m["key"] == "t:1"]
    assert not said or ("Wednesday" not in said[0]), said


def test_the_ripple_prompt_shows_a_neighbours_due_on_the_owners_clock(conn, cfg):
    from stage4_helpers import link, mk
    from factotum import batches, ripple
    mk(conn, 1); mk(conn, 2, due=CANVAS, hard=1); link(conn, 2, 1, "waits_on")
    batches.apply(conn, [{"op": "done", "task_id": 1}], "ui", DAY24)
    p = ripple.build_prompt(cfg, ripple.bundle(conn, cfg, [1], DAY24), DAY24, "09:30")
    line = next(l for l in p.splitlines() if l.startswith("Task-2 |"))
    assert 'due "2026-11-24T23:59" hard' in line and "2026-11-25" not in line, line


def test_a_reasons_date_fact_is_the_owners_day_and_clock():
    r = D.reason(row(due=CANVAS, hard=1), DAY24, LA, None)
    assert r["fact"] == "due" and r["fact_day"] == "2026-11-24T23:59"
    assert D.reason(row(due="2026-11-25"), DAY24, LA, None)["fact_day"] == "2026-11-25"        # a date alone as it is
    assert D.reason(row(due=CANVAS), DAY24, None, None)["fact_day"] == CANVAS                  # no config: as written
    assert D.due_local(CANVAS, None) == CANVAS and D.due_local(CANVAS, LA) == "2026-11-24T23:59"


def test_searchs_due_sort_puts_one_days_two_shapes_in_instant_order(conn, cfg):
    from factotum import search
    base = dict(project="COMPE 510", status="open", hard=0, mentions=1, created_at="2026-10-01T08:00:00+00:00")
    nine = upsert_task(conn, dict(base, name="Local nine", due="2026-11-24T21:00"))                       # 9 pm
    eight = upsert_task(conn, dict(base, name="Offset eight thirty", due="2026-11-25T04:30:00+00:00"))    # 8:30 pm there
    conn.commit()
    for sort in ("due", "relevance"):
        got = [r["id"] for r in search.run(conn, cfg, DAY24, sort=sort)["results"]]
        assert got == [eight, nine], (sort, got)


def test_the_filing_prompt_shows_the_filed_task_and_its_rows_on_the_owners_clock(conn, cfg):
    from factotum import filing
    p = filing.build_prompt(cfg, conn, {"id": 9, "name": "Filed", "created_at": "2026-11-01", "due": CANVAS},
                            [{"id": 1, "project": None, "due": CANVAS, "name": "Other row"}])
    assert "due 2026-11-24T23:59" in p and "| 2026-11-24T23:59 |" in p and "07:59" not in p
