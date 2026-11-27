"""Task stats 1v, Task 1: the span reader (`dates.resolve_period`) and the owner's named spans (`definitions.named_spans`).
The owner's day is Thursday 26 November 2026 and weeks begin on Monday unless a test says otherwise."""
import re
from datetime import date
from pathlib import Path

import pytest

from factotum import dates, definitions as D, followups, spoken, views
from factotum.aloud import match as M
from factotum.dates import Span, resolve_period

TODAY = date(2026, 11, 26)
d = date.fromisoformat
TERM = ((frozenset({"this semester", "term", "semester"}), d("2026-08-24"), d("2026-12-18")),)


@pytest.mark.parametrize("text,want", [
    ("today", ("custom", "2026-11-26", "2026-11-26")),
    ("Yesterday.", ("custom", "2026-11-25", "2026-11-25")),
    ("this week", ("this_week", "2026-11-23", "2026-11-26")),
    ("For last week.", ("last_week", "2026-11-16", "2026-11-22")),
    ("the week before", ("custom", "2026-11-09", "2026-11-15")),
    ("the week before last", ("custom", "2026-11-09", "2026-11-15")),
    ("this month", ("this_month", "2026-11-01", "2026-11-26")),
    ("last month", ("last_month", "2026-10-01", "2026-10-31")),
    ("october", ("last_month", "2026-10-01", "2026-10-31")),
    ("in Oct", ("last_month", "2026-10-01", "2026-10-31")),
    ("november", ("this_month", "2026-11-01", "2026-11-26")),
    ("december", ("custom", "2025-12-01", "2025-12-31")),
    ("October 2025", ("custom", "2025-10-01", "2025-10-31")),
    ("this year", ("custom", "2026-01-01", "2026-11-26")),
    ("last year", ("custom", "2025-01-01", "2025-12-31")),
    ("the last 10 days", ("custom", "2026-11-17", "2026-11-26")),
    ("the past ten days", ("custom", "2026-11-17", "2026-11-26")),
    ("in the last two weeks", ("custom", "2026-11-13", "2026-11-26")),
    ("the last 3 months", ("custom", "2026-08-27", "2026-11-26")),
    ("the last twelve months", ("last_12_months", "2025-11-27", "2026-11-26")),
    ("the last 12 months", ("last_12_months", "2025-11-27", "2026-11-26")),
    ("the last 366 days", ("custom", "2025-11-26", "2026-11-26")),
    ("since monday", ("custom", "2026-11-23", "2026-11-26")),
    ("since Thursday", ("custom", "2026-11-26", "2026-11-26")),
    ("since september", ("custom", "2026-09-01", "2026-11-26")),
    ("all time", ("all", None, "2026-11-26")),
    ("ever", ("all", None, "2026-11-26")),
    ("during this semester", ("custom", "2026-08-24", "2026-11-26")),
    ("the term", ("custom", "2026-08-24", "2026-11-26")),
    ("semester", ("custom", "2026-08-24", "2026-11-26")),
    ("the last 0 days", None), ("the last 367 days", None), ("the last 53 weeks", None), ("the last 25 months", None),
    ("this week and last week", None), ("this autumn", None), ("", None),
])
def test_each_form_of_the_reader(text, want):
    got = resolve_period(text, TODAY, week_start=0, spans=TERM)
    if want is None:
        assert got is None, text
        return
    period, frm, to = want
    assert got == Span(period, d(frm) if frm else None, d(to)), text


def test_since_a_weekday_on_that_day_and_a_month_back_clamped_to_its_end():
    monday = date(2026, 11, 23)
    assert resolve_period("since monday", monday) == Span("custom", monday, monday)
    assert resolve_period("the last month", TODAY) is None
    assert resolve_period("the last 1 month", date(2026, 3, 31)) == Span("custom", d("2026-03-01"), d("2026-03-31"))


def test_a_span_is_cut_at_today_and_one_ahead_is_future():
    assert resolve_period("this year", TODAY).to == TODAY
    assert resolve_period("december 2026", TODAY) == "future"
    ahead = ((frozenset({"the trip"}), d("2026-11-30"), d("2026-12-04")),)
    assert resolve_period("the trip", TODAY, spans=ahead) == "future"
    assert resolve_period("this semester", TODAY, spans=TERM).to == TODAY
    # a `today` that is no date never raises
    assert resolve_period("this week", None) is None and resolve_period("last month", "2026-11-26") is None


def test_the_three_meanings_of_this_week_stay_apart():
    assert resolve_period("this week", TODAY) == Span("this_week", d("2026-11-23"), TODAY)
    # the literal answers of the two readers beside it, as the code gave them at bba9b48: neither is edited
    assert dates.resolve_window("this week", TODAY) == dates.Window("week", TODAY, d("2026-12-03"), True)
    assert views._back_window("this week", TODAY) == {"key": "back_week", "start": "2026-11-20", "end": "2026-11-26",
                                                     "starts_today": False}


def test_the_reader_reads_no_follow_up_answer():
    said = {p for ps in M.SYNONYMS.values() for p in ps}
    said |= {spoken.TEMPLATES[f"o_{o}"] for opts in followups.ANSWERS.values() for o in opts if f"o_{o}" in spoken.TEMPLATES}
    said |= {"a few days", "about a week", "right", "not needed any more", "skip", "not sure"}
    corpus = (Path(__file__).parent / "test_aloud_match.py").read_text(encoding="utf-8")
    said |= set(re.findall(r'"words": "([^"]+)"', corpus))
    assert len(said) > 60
    for s in sorted(said):
        assert resolve_period(s, TODAY, spans=TERM) is None, s


def test_week_start_sunday():
    assert resolve_period("this week", TODAY, week_start=6) == Span("this_week", d("2026-11-22"), TODAY)
    assert resolve_period("last week", TODAY, week_start=6) == Span("last_week", d("2026-11-15"), d("2026-11-21"))
    assert resolve_period("the week before", TODAY, week_start=6) == Span("custom", d("2026-11-08"), d("2026-11-14"))


def test_named_spans_skip_bad_entries():
    cfg = {"stats": {"spans": [
        {"name": "This Semester", "heard_as": ["the term", "semester"], "start": "2026-08-24", "end": date(2026, 12, 18)},
        {"name": "the trip", "heard_as": ["term"], "start": "2026-11-30", "end": "2026-12-04"},
        {"name": "2026", "start": "2026-01-01", "end": "2026-12-31"},
        {"name": "backwards", "start": "2026-12-01", "end": "2026-11-01"},
        {"name": "bad day", "start": "2026-02-30", "end": "2026-03-01"},
        "not a mapping",
    ]}}
    got = D.named_spans(cfg)
    assert got == ((frozenset({"this semester", "semester"}), d("2026-08-24"), d("2026-12-18")),
                   (frozenset({"trip"}), d("2026-11-30"), d("2026-12-04")))
    assert D.named_spans({}) == () and D.named_spans({"stats": {"spans": "x"}}) == () and D.SPANS == []
