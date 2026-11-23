from datetime import date, datetime, timedelta

import pytest

from factotum import config as C
from factotum import dates, definitions, reminders, review_queue
from conftest import FIXTURE

D = date(2026, 11, 22)
D1, D7, D8, D10, D14 = (D + timedelta(days=n) for n in (1, 7, 8, 10, 14))
FRI = date(2026, 11, 27)


def row(**kw):
    return {"id": 1, "name": "x", "status": "open", **kw}


def test_today_is_the_owners_day(monkeypatch, cfg):
    monkeypatch.setattr(reminders, "local_now", lambda c: datetime(2026, 11, 23, 0, 30))
    assert definitions.today(cfg) == date(2026, 11, 23) and review_queue.today(cfg) == date(2026, 11, 23)


@pytest.mark.parametrize("due,hard,extra,cls", [
    ("2026-11-21", 1, {}, "overdue"), ("2026-11-21", 0, {}, "slipped"), ("2026-11-21", 0, {"top_rank": 1}, "slipped"),
    ("2026-11-22T17:00", 1, {}, "today"), ("2026-11-23", 0, {}, "tomorrow"), ("2026-11-24", 0, {}, "week"),
    ("2026-11-29", 0, {}, "week"), ("2026-11-30", 0, {}, "next_week"), ("2026-12-06", 0, {}, "next_week"),
    ("2026-12-07", 0, {}, "later_dated"), (None, 0, {"longterm": 1}, "undated_longterm"),
    (None, 0, {"project": "BDA M.S."}, "undated_longterm"), (None, 0, {}, "undated")])
def test_due_class(due, hard, extra, cls, cfg):
    assert definitions.due_class(row(due=due, hard=hard, **extra), D, cfg) == cls


def test_offered_in_its_order():
    f = definitions.offered
    assert f(row(snoozed_until="2026-11-23", waiting_on="Dana Lee"), D) == "later"
    assert f(row(snoozed_until="2026-11-22"), D) is None
    assert f(row(waiting_on="Dana Lee"), D) == "waits_person"
    assert f(row(waiting_on="  "), D) is None
    assert f(row(legacy_status="Waiting"), D) == "waits_person"
    assert f(row(rel={"waits_on_open": [5]}), D) == "waits_task"
    assert f(row(due="2026-11-19", hard=1, waiting_on="Dana Lee"), D) == "waits_person"


def test_ready_now():
    assert definitions.ready_now(row(rel={"waits_on_open": [5]}, hard=0)) is False
    assert definitions.ready_now(row(rel={"waits_on_open": [5]}, hard=1, due="2026-11-25")) is True
    assert definitions.ready_now(row()) is True


def test_effort_minutes_default_and_bad_values(cfg):
    assert definitions.effort_minutes({}) == {"XS": 15, "S": 60, "M": 240, "L": None}
    c = {"taxonomy": {"effort_minutes": {"XS": 10, "S": True, "M": "x", "L": 600}}}
    assert definitions.effort_minutes(c) == {"XS": 10, "S": 60, "M": 240, "L": 600}
    assert definitions.effort_minutes({"taxonomy": {"efforts": ["S", "XL"]}}) == {"S": 60, "XL": None}


@pytest.mark.parametrize("n,want", [(10, ["XS"]), (15, ["XS"]), (60, ["XS", "S"]), (240, ["XS", "S", "M"]), (1000, ["XS", "S", "M"])])
def test_sizes_for(n, want):
    assert definitions.sizes_for(n, {}) == want


def test_sizes_for_other_configs():
    assert definitions.sizes_for(10, {"taxonomy": {"efforts": ["S", "M", "L"]}}) == ["S"]
    c = {"taxonomy": {"effort_minutes": {"XS": None, "S": None, "M": None, "L": None}}}
    assert definitions.sizes_for(10, c) == []


def test_fits():
    assert definitions.fits(row(), 30, {}) is None
    assert definitions.fits(row(effort="L"), 480, {}) is False
    assert definitions.fits(row(effort="XS"), 10, {}) is True
    assert definitions.fits(row(effort="S"), 10, {}) is False


def test_reason_codes(cfg):
    r = lambda t, top=None: definitions.reason(t, D, cfg, top)
    x = r(row(due="2026-11-27", hard=1), 1)
    assert (x["fact"], x["fact_day"], x["why"], x["why_n"]) == ("due", "2026-11-27", "top", 1)
    x = r(row(due="2026-11-19", hard=1, manual_priority="P1"))
    assert (x["fact"], x["why"]) == ("overdue", "manual")
    x = r(row(rel={"needed_by": "2026-11-24", "needed_by_id": 12}))
    assert (x["why"], x["why_ref"], x["why_day"]) == ("needed", 12, "2026-11-24")
    x = r(row(rel={"frees_open": [12, 14]}))
    assert (x["why"], x["why_n"], x["why_ref"]) == ("frees", 2, 12)
    assert r(row(counterpart="Sam"))["why"] == "owed"
    assert r(row(effort="XS", due="2026-11-23"))["why"] == "quick"
    assert r(row(effort="L", due="2026-11-27"))["why"] == "start"
    x = r(row(mentions=3))
    assert (x["why"], x["why_n"]) == ("mentions", 3)
    assert r(row(project="DiCE Lab"))["why"] == "weight"
    x = r(row(project="Unknown"))
    assert x["why"] is None and x["fact"] == "no_date" and x["fact_day"] is None


def test_orders():
    rows = [
        {"id": 1, "top_rank": 2, "score": 10, "created_at": "2026-11-01"},
        {"id": 2, "top_rank": 1, "score": 5, "due": "2026-11-30", "created_at": "2026-11-03"},
        {"id": 3, "score": 90, "due": "2026-11-25", "created_at": "2026-11-02"},
        {"id": 4, "score": 90, "due": "2026-11-23", "created_at": "2026-11-03"},
        {"id": 5, "score": 50, "created_at": "2026-10-30"}]
    ids = lambda n: [t["id"] for t in sorted(rows, key=definitions.ORDERS[n])]
    assert ids("important") == [2, 1, 4, 3, 5]
    assert ids("due") == [4, 3, 2, 1, 5]
    assert ids("score") == [3, 4, 5, 1, 2]
    assert ids("added") == [4, 2, 3, 1, 5]            # 2 and 4 made together: the sooner due first (Ruling 6)
    assert ids("slipped") == [2, 3, 4, 1, 5]


@pytest.mark.parametrize("text,want", [
    ("today", ("today", D, D, True)), ("Tonight", ("today", D, D, True)), ("tomorrow", ("tomorrow", D1, D1, False)),
    ("this week", ("week", D, D7, True)), ("the next week", ("week", D, D7, True)), ("The next seven days?", ("week", D, D7, True)),
    ("in the next week", ("week", D, D7, True)), ("the next 10 days", ("days_n", D, D10, True)), ("in the next ten days", ("days_n", D, D10, True)),
    ("next week", ("next_week", D8, D14, False)), ("the week after", ("next_week", D8, D14, False)),
    ("by friday", ("by_day", D, FRI, True)), ("until friday", ("by_day", D, FRI, True)), ("the end of the week", ("by_day", D, D, True)),
    ("on friday", ("on_day", FRI, FRI, False)), ("friday", ("on_day", FRI, FRI, False)),
    ("this month", ("month", D, date(2026, 11, 30), True)), ("by the end of the month", ("month", D, date(2026, 11, 30), True))])
def test_resolve_window(text, want):
    assert tuple(dates.resolve_window(text, D)) == want


@pytest.mark.parametrize("text", ["", "what's due", "next month", "the next 40 days", "by yesterday", "whenever"])
def test_resolve_window_refuses(text):
    assert dates.resolve_window(text, D) is None


def test_effort_minutes_and_heard_as_in_the_three_files():
    root = FIXTURE.parent.parent.parent / "config"
    example = root / ("factotum." + "example.yaml")
    for path in (example, root / "factotum.starter.yaml", FIXTURE):
        c = C.load(path)
        assert C.get(c, "taxonomy.effort_minutes") == {"XS": 15, "S": 60, "M": 240, "L": None}, path.name
        projects = C.get(c, "taxonomy.projects")
        assert projects[0].get("heard_as") == [], path.name
        assert all(isinstance(p.get("heard_as", []), list) for p in projects)
        assert definitions.heard_as(c)[projects[0]["name"]] == []


@pytest.mark.parametrize("today", [date(2026, 11, 22), date(2026, 11, 25), date(2026, 11, 28)])
@pytest.mark.parametrize("text", ["by next week", "before next week", "By next week?", "in the next week", "over the next week",
                                  "within the next week", "in the next seven days", "the next seven days", "the next 7 days",
                                  "in the next 7 days", "within the next 7 days", "over the next seven days"])
def test_the_week_windows(text, today):
    w = dates.resolve_window(text, today)
    assert w == dates.resolve_window("this week", today) == ("week", today, today + timedelta(days=7), True)


@pytest.mark.parametrize("text,n", [("in the next 10 days", 10), ("within the next ten days", 10), ("over the next 3 days", 3),
                                    ("the next three days", 3), ("in the next five days", 5)])
def test_n_day_windows_with_a_lead_word(text, n):
    assert tuple(dates.resolve_window(text, D)) == ("days_n", D, D + timedelta(days=n), True)


def test_next_week_is_unchanged():
    assert tuple(dates.resolve_window("next week", D)) == ("next_week", D8, D14, False)
    assert dates.resolve_window("in the next 40 days", D) is None


def test_top_order_puts_an_unranked_row_last():
    rows = [{"id": 1, "top_rank": 2}, {"id": 2, "top_rank": None}, {"id": 3, "top_rank": 1}, {"id": 0}]
    assert [t["id"] for t in sorted(rows, key=definitions.ORDERS["top"])] == [3, 1, 0, 2]
    imp = [{"id": 1, "top_rank": 2, "score": 1}, {"id": 2, "top_rank": None, "score": 99}, {"id": 3, "top_rank": 1, "score": 1}]
    assert [t["id"] for t in sorted(imp, key=definitions.ORDERS["important"])] == [3, 1, 2]


@pytest.mark.parametrize("snoozed,later", [
    ("2026-11-22", False),                  # set aside until today: back at the start of today
    ("2026-11-22T15:00", True),             # until a time today: set aside through the whole of today (the page's reading)
    ("2026-11-23", True), ("2026-11-23T08:00", True),
    ("2026-11-21T15:00", False), ("2026-11-21", False), (None, False), ("", False)])
def test_is_later_reads_the_stored_value_as_the_page_does(snoozed, later):
    """Ruling 5: the stored value is compared with today's date as text, exactly the page's `snoozed_until > data.today`."""
    assert definitions.is_later(row(snoozed_until=snoozed), D) is later
    assert (definitions.offered(row(snoozed_until=snoozed), D) == "later") is later


def test_equal_keys_break_by_due_then_id_as_the_screen_does():
    """Ruling 6: the page sorts rows read in due-then-id order with a stable sort, so `added` and `top` break ties so."""
    top = [{"id": 1, "top_rank": 99, "due": "2026-11-28"}, {"id": 2, "top_rank": 99, "due": "2026-11-24"},
           {"id": 3, "top_rank": 99}, {"id": 4, "top_rank": 1, "due": "2026-12-30"}]
    assert [t["id"] for t in sorted(top, key=definitions.ORDERS["top"])] == [4, 2, 1, 3]
    made = [{"id": 1, "created_at": "2026-11-20T15:28:37+00:00", "due": "2026-12-20"},
            {"id": 2, "created_at": "2026-11-20T15:28:37+00:00", "due": "2026-11-30"},
            {"id": 3, "created_at": "2026-11-20T15:28:37+00:00"}, {"id": 4, "created_at": "2026-11-21T08:00:00+00:00"}]
    assert [t["id"] for t in sorted(made, key=definitions.ORDERS["added"])] == [4, 2, 1, 3]
