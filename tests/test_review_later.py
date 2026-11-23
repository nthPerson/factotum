"""Review reads a Later as Today does (assistant stage 1, task 7): a Later with a time today keeps the task off Review
all of that day and it comes back the next day; a date alone and a value nobody can read are as before."""
from datetime import date, datetime, timedelta
from unittest import mock

import pytest

from stage4_helpers import mk
from test_review_pass import D, begin, offered

from factotum import batches, definitions, lifecycle, review_pass, review_queue
from factotum.db import get_task

DS = D.isoformat()
NEXT = (D + timedelta(days=1)).isoformat()
PREV = (D - timedelta(days=1)).isoformat()
# (stored value, offered by the old code at 7b0564d) ; an old crash is recorded as "crash"
TABLE = [
    (None, True), ("", True), (PREV, True), (DS, True), (NEXT, False),
    (f"{PREV}T23:00", True), (f"{DS}T00:00", True), (f"{DS}T15:00", True), (f"{DS}T23:59", True), (f"{NEXT}T00:00", False),
    (f"{DS}T15:00:00-08:00", True), (f"{DS}T15:00:00Z", True), ("soon", True), (5, "crash"),
]
CHANGED = {f"{DS}T00:00", f"{DS}T15:00", f"{DS}T23:59", f"{DS}T15:00:00-08:00", f"{DS}T15:00:00Z"}


def _task(v):
    return {"id": 1, "status": "open", "snoozed_until": v}


@pytest.mark.parametrize("until,old", TABLE)
def test_review_offers_a_task_by_the_old_table_except_a_timed_later_of_today(until, old, cfg):
    got = lifecycle.review_reasons(_task(until), D, cfg, None) != []
    if until in CHANGED:
        assert old is True and got is False                     # the one deliberate change
    else:
        assert got == (True if old == "crash" else old)          # the int used to raise TypeError; now offered


@pytest.mark.parametrize("until", [u for u, _ in TABLE if isinstance(u, str) and u])
def test_review_and_today_read_later_alike_for_every_readable_value(until, cfg):
    t = _task(until)
    readable = lifecycle.parse_date(until) is not None
    assert (lifecycle.review_reasons(t, D, cfg, None) == []) == (definitions.is_later(t, D) and readable)


@pytest.mark.parametrize("until", ["soon", 5])
def test_a_value_nobody_can_read_is_offered_not_set_for_later(until, conn, cfg):
    assert lifecycle.set_for_later(_task(until), D) is False and lifecycle.review_reasons(_task(until), D, cfg, None) != []
    mk(conn, 1, status="open")
    conn.execute("UPDATE tasks SET snoozed_until = ? WHERE id = 1", (until,)); conn.commit()
    item, why = review_pass._settled(conn, cfg, D, "t:1", "undecided")
    assert why != review_pass.WORDS["settled_later"]


def _clock(cfg, hour, minute):
    return mock.patch("factotum.reminders.local_now", lambda c: datetime(D.year, D.month, D.day, hour, minute))


@pytest.mark.parametrize("hh,mm", [(0, 30), (23, 30)])
def test_a_later_with_a_time_today_is_off_review_all_day_even_after_the_time_has_passed(hh, mm, conn, cfg):
    mk(conn, 1, status="open"); mk(conn, 2, status="open")
    conn.execute("UPDATE tasks SET snoozed_until = ? WHERE id = 1", (f"{DS}T15:00",)); conn.commit()
    with _clock(cfg, hh, mm):
        today = review_queue.today(cfg)
        assert today == D
        ids = [i["task"]["id"] for i in review_queue.items(conn, cfg, today)["tasks"]]
        assert ids == [2]
        assert review_queue.undecided_count(conn, cfg, today) == 1 and review_queue.count(conn, cfg, today) == 1


def test_a_later_until_three_today_does_not_bring_the_task_back_at_one_minute_past_three_but_tomorrow_as_back_from_later(conn, cfg):
    mk(conn, 1, status="open")
    conn.execute("UPDATE tasks SET snoozed_until = ? WHERE id = 1", (f"{DS}T15:00",)); conn.commit()
    with _clock(cfg, 15, 1):
        assert review_queue.items(conn, cfg, D)["tasks"] == []
    t = get_task(conn, 1)
    assert "snooze_over" in lifecycle.review_reasons(t, D + timedelta(days=1), cfg, None)
    dated = dict(t, snoozed_until=DS)                                  # the same reason a date Later gives
    assert lifecycle.review_reasons(t, D + timedelta(days=1), cfg, None) == lifecycle.review_reasons(dated, D + timedelta(days=1), cfg, None)
    items = review_queue.items(conn, cfg, D + timedelta(days=1))["tasks"]
    assert [i["task"]["id"] for i in items] == [1] and "snooze_over" in items[0]["reasons"]


def test_a_timed_later_item_left_in_a_walk_reads_set_for_later(conn, cfg):
    mk(conn, 1); mk(conn, 2)
    v = begin(conn, cfg)
    assert "t:1" in {r["key"] for r in v["list"]}
    batches.apply(conn, [{"op": "set", "task_id": 1, "fields": {"snoozed_until": f"{DS}T15:00"}}], "ui", D)
    conn.commit()
    v = review_pass.view(conn, cfg, D)
    row = next(r for r in v["list"] if r["key"] == "t:1")
    assert row["state"] == "gone"
    assert review_pass.entry(conn, cfg, D, "t:1")["settled"] == "It is set for later."


def test_a_task_set_aside_until_a_time_today_is_not_stamped_offered_that_day(conn, cfg):
    mk(conn, 1); mk(conn, 2)
    conn.execute("UPDATE tasks SET snoozed_until = ? WHERE id = 1", (f"{DS}T15:00",)); conn.commit()
    begin(conn, cfg)
    assert offered(conn, 1) is None and offered(conn, 2) == DS


@pytest.mark.parametrize("until", ["20261124", "20261120", "2026-W48-1"])
def test_a_compact_or_week_date_is_unreadable_for_review_and_stays_offered(until, cfg):
    assert lifecycle.set_for_later(_task(until), D) is False
    assert lifecycle.review_reasons(_task(until), D, cfg, None) != []


@pytest.mark.parametrize("until", [f"{DS}T15:00", f"{DS} 15:00", f"{DS}T15:00:30", f"{DS}T15:00:00-08:00", f"{DS}T15:00:00Z"])
def test_every_shape_a_writer_produces_with_a_time_today_is_set_for_later(until):
    assert lifecycle.set_for_later(_task(until), D) is True


def test_a_plain_date_of_today_is_not_set_for_later():
    assert lifecycle.set_for_later(_task(DS), D) is False


@pytest.mark.parametrize("until", [PREV, f"{PREV}T10:00"])
def test_a_later_that_has_ended_and_was_answered_reads_quiet_not_set_for_later(until, conn, cfg):
    mk(conn, 1, status="open")
    begin(conn, cfg)                                                   # the task is in a walk
    conn.execute("UPDATE tasks SET snoozed_until = ?, last_reviewed_at = ? WHERE id = 1", (until, DS)); conn.commit()
    assert review_pass._settled(conn, cfg, D, "t:1", "undecided")[1] == review_pass.WORDS["settled_quiet"]
    assert review_pass.entry(conn, cfg, D, "t:1")["settled"] == review_pass.WORDS["settled_quiet"]


@pytest.mark.parametrize("until", [
    "2026-11-24x15:00",     # another separator than T or a space: not the shape, though parse_date reads it
    "2026-13-45",           # the shape, but no such date: parse_date must still be asked
    "2026-11-24T99:99",     # the shape, but no such time: parse_date refuses it
    "2026-11-24t15:00",     # a lower-case t: not the shape (the pattern is case-sensitive), though parse_date reads it
])
def test_a_later_in_another_separator_an_impossible_date_or_time_or_a_lower_case_t_is_unreadable_and_stays_offered(until, conn, cfg):
    """Each is a Later the text compare calls later (`definitions.is_later` is True on it), so Today hides the task; for
    Review it is unreadable (Ruling 8) and the task stays offered, by the rule and through the real queue."""
    assert definitions.is_later(_task(until), D) is True
    assert lifecycle.set_for_later(_task(until), D) is False
    assert lifecycle.review_reasons(_task(until), D, cfg, None) != []
    mk(conn, 1, status="open")
    conn.execute("UPDATE tasks SET snoozed_until = ? WHERE id = 1", (until,)); conn.commit()
    assert [i["task"]["id"] for i in review_queue.items(conn, cfg, D)["tasks"]] == [1]
