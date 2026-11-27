"""Task stats 1s, Task 1: the definitions every figure rests on, as small hand-worked tables (made-up rows; today is
Thursday 2026-11-26 where the owner is, history starts 2026-11-01, the neutral working day of 360 to 480 minutes, 5 days)."""
from datetime import date

import pytest
import yaml

from factotum import config as C, definitions as D

from conftest import FIXTURE

LA = {"owner": {"timezone": "America/Los_Angeles"}}
TODAY = date(2026, 11, 26)
HISTORY = date(2026, 11, 1)


def d(s):
    return date.fromisoformat(s) if s else None


# ---- a commitment (Review Focus 2) ------------------------------------------------------------------------------------
# Each row: the task's source, whether its date is firm (a hard flag and a due that counts), whether he made it, whether
# an owner batch dated it in time (`owner_dated`), the owner batches before the end of its due day and any close, each
# (batch source, {field: new value}) as one batch writes them, whether it is imported, the outside sources, and the class.
LATER = {"snoozed_until": "2026-11-20", "last_reviewed_at": "2026-11-10"}          # a Later writes both rows in one batch
COMMITMENTS = [
    ("canvas firm, untouched", "Canvas", True, False, False, [], False, ("Canvas",), "outside"),
    ("canvas firm, imported", "Canvas", True, False, False, [], True, ("Canvas",), "outside"),
    ("recording firm, untouched", "Plaud", True, False, False, [], False, ("Canvas",), "heard"),
    ("recording firm, a Keep on Review", "Plaud", True, False, False, [("review", {"last_reviewed_at": "2026-11-10"})], False, ("Canvas",), "accepted"),
    ("recording firm, renamed only", "Plaud", True, False, False, [("ui", {"name": "Write the report"})], False, ("Canvas",), "heard"),
    ("recording firm, closed only", "Plaud", True, False, False, [("review", {"status": "done", "completed_at": "2026-11-12"})], False, ("Canvas",), "heard"),
    ("recording firm, a Later only", "Plaud", True, False, False, [("review", LATER)], False, ("Canvas",), "heard"),
    ("recording firm, a Later, then a Keep", "Plaud", True, False, False, [("ui", LATER), ("review", {"last_reviewed_at": "2026-11-11"})], False, ("Canvas",), "accepted"),
    ("recording firm, a notification's Snooze", "Plaud", True, False, False, [("ntfy", {"reminder": {"fire_at": "2026-11-11T09:00"}})], False, ("Canvas",), "heard"),
    ("recording firm, a reminder he set", "Plaud", True, False, False, [("ui", {"reminder": {"fire_at": "2026-11-11T09:00"}})], False, ("Canvas",), "accepted"),
    ("manual firm", "Manual", True, True, False, [("ui", {"created": {"name": "Write the report"}})], False, ("Canvas",), "own"),
    ("recording soft made firm by ui", "Plaud", True, False, True, [("ui", {"hard": 1})], False, ("Canvas",), "own"),
    ("dictated, soft date", "Manual", False, True, False, [("ui", {"created": {"name": "Write the report"}})], False, ("Canvas",), "undated"),
    ("recording undated, given a Top rank", "Plaud", False, False, False, [("ui", {"top_rank": 2})], False, ("Canvas",), "undated"),
    ("recording undated, long-term unmarked", "Plaud", False, False, False, [("ui", {"longterm": 0})], False, ("Canvas",), None),
    ("calendar firm", "Calendar", True, False, False, [], False, ("Canvas",), "heard"),
    ("calendar firm, calendar outside", "Calendar", True, False, False, [], False, ("Canvas", "Calendar"), "outside"),
    ("recording undated, untouched (not a commitment)", "Plaud", False, False, False, [], False, ("Canvas",), None),
]


def took_on(batches):
    return any(D.taking_on(f, new, beside=frozenset(fields) - {f}, source=src) for src, fields in batches for f, new in fields.items())


@pytest.mark.parametrize("label,source,firm,made,dated,acts,imported,outside,want", COMMITMENTS, ids=[r[0] for r in COMMITMENTS])
def test_commitment_table(label, source, firm, made, dated, acts, imported, outside, want):
    took_on_ = took_on(acts)
    if imported:            # only an outside deadline can be known of an imported task
        made = dated = took_on_ = False
    got = D.commitment(group=D.source_group(source), firm=firm, outside=outside, made_by_owner=made,
                       taking_on_before=took_on_, dated_by_owner=dated)
    assert got == want


# Rule (b) bounded by the due day: a recording's task, its due changes by the owner's batches (all before any close).
# Each row: the row's due, its hard flag, the dating changes (day, old, new, field), and the class.
DATED = [
    ("a firm date of the 12th he moves on the 15th", "2026-11-20", 1,
     [("2026-11-15", "2026-11-12", "2026-11-20", "due")], "heard"),
    ("no date, he dates it on the 15th for the 20th", "2026-11-20", 1,
     [("2026-11-15", 0, 1, "hard"), ("2026-11-15", None, "2026-11-20", "due")], "own"),
    ("a date of the 12th he moves on the 10th", "2026-11-18", 1,
     [("2026-11-10", "2026-11-12", "2026-11-18", "due")], "own"),
]


@pytest.mark.parametrize("label,row_due,row_hard,acts,want", DATED, ids=[r[0] for r in DATED])
def test_owner_dated_table(label, row_due, row_hard, acts, want):
    changes = [ch(f"{day}T18:00:00Z", old, new, field) for day, old, new, field in acts]
    due = D.due_that_counts(row_due, row_hard, changes, LA, False)
    firm = due["hard"] and due["day"] is not None
    acts_days = [D.owner_day(c["at"], LA) for c in changes]
    took = any(D.taking_on(c["field"], c["new"]) and D.owner_day(c["at"], LA) <= due["day"] for c in changes)
    got = D.commitment(group="recording", firm=firm, outside=("Canvas",), made_by_owner=False, taking_on_before=took,
                       dated_by_owner=D.owner_dated(acts_days, due["day"]))
    assert got == want
    assert D.owner_dated([], date(2026, 11, 12)) is False and D.owner_dated([date(2026, 11, 1)], None) is False


# ---- the due that counts ------------------------------------------------------------------------------------------------
def ch(at, old, new, field="due"):
    return {"at": at, "field": field, "old": old, "new": new}


DUES = [
    ("no change", "2026-11-12", 1, [], False, {"day": d("2026-11-12"), "hard": True, "moved_ahead": 0, "moved_after": False, "removed_ahead": False}),
    ("moved ahead of time", "2026-11-18", 1, [ch("2026-11-10T18:00:00Z", "2026-11-12", "2026-11-18")], False,
     {"day": d("2026-11-18"), "hard": True, "moved_ahead": 1, "moved_after": False, "removed_ahead": False}),
    ("moved after it passed", "2026-11-20", 1, [ch("2026-11-15T18:00:00Z", "2026-11-12", "2026-11-20")], False,
     {"day": d("2026-11-12"), "hard": True, "moved_ahead": 0, "moved_after": True, "removed_ahead": False}),
    ("canvas's same instant in another spelling", "2026-11-13T07:59:00Z", 1,
     [ch("2026-11-10T18:00:00Z", "2026-11-12T23:59:00-08:00", "2026-11-13T07:59:00Z")], False,
     {"day": d("2026-11-12"), "hard": True, "moved_ahead": 0, "moved_after": False, "removed_ahead": False}),
    ("removed ahead of time", None, 0, [ch("2026-11-05T18:00:00Z", "2026-11-12", None)], False,
     {"day": None, "hard": False, "moved_ahead": 0, "moved_after": False, "removed_ahead": True}),
    # added (the brief's `imported` rule had no row): an imported task's row due is never moved
    ("imported: the row's due", "2026-11-18", 1, [ch("2026-11-10T18:00:00Z", "2026-11-12", "2026-11-18")], True,
     {"day": d("2026-11-18"), "hard": True, "moved_ahead": 0, "moved_after": False, "removed_ahead": False}),
    # added (the firm flag's walk had no row): a soft date made firm ahead of its day is firm
    ("made firm ahead of time", "2026-11-12", 1, [ch("2026-11-10T18:00:00Z", 0, 1, field="hard")], False,
     {"day": d("2026-11-12"), "hard": True, "moved_ahead": 0, "moved_after": False, "removed_ahead": False}),
    # fix round 1: a soft date was no deadline, so a move after it passed replaces it (here made firm in the same batch)
    ("a soft date moved and made firm after it passed", "2026-11-20", 1,
     [ch("2026-11-15T18:00:00Z", 0, 1, field="hard"), ch("2026-11-15T18:00:00Z", "2026-11-12", "2026-11-20")], False,
     {"day": d("2026-11-20"), "hard": True, "moved_ahead": 0, "moved_after": False, "removed_ahead": False}),
]
# The brief's sixth row (a change of an undone batch is never passed) is the caller's filter, pinned by Task 2's `stats.read`.


@pytest.mark.parametrize("label,row_due,row_hard,changes,imported,want", DUES, ids=[r[0] for r in DUES])
def test_due_that_counts_table(label, row_due, row_hard, changes, imported, want):
    assert D.due_that_counts(row_due, row_hard, changes, LA, imported) == want


# ---- outcomes (Review Focus 3); the due day 2026-11-12 --------------------------------------------------------------------
def cs(**kw):
    base = {"state": "graded", "excused": 0, "graded": 1, "submitted": 0, "marked_complete": 0, "late": 0, "missing": 1,
            "submitted_seen": None, "graded_seen": None, "zero_unsubmitted": 0}
    return dict(base, **kw)


def t(status, source="Plaud", closed_by="ui"):
    return {"id": 1, "status": status, "source": source, "closed_by": closed_by, "hard": 1}


OUTCOMES = [
    ("done on the day", t("done"), "2026-11-12", "2026-11-12", None, True, "on_time", None),
    ("done the day after", t("done"), "2026-11-12", "2026-11-13", None, True, "within_day", None),
    ("done three days after", t("done"), "2026-11-12", "2026-11-15", None, True, "late", 3),
    ("done, no close day", t("done"), "2026-11-12", None, None, True, "done_day_unknown", None),
    ("canvas, no state, closed by canvas", t("done", "Canvas", "canvas"), "2026-11-12", "2026-11-12", None, False, "done_how_unknown", None),
    ("canvas excused, status done", t("done", "Canvas", "canvas"), "2026-11-12", "2026-11-12", cs(state="excused", excused=1, graded=0), False, "aside", None),
    ("canvas handed in, closed 11-14", t("done", "Canvas", "canvas"), "2026-11-12", "2026-11-14", cs(state="submitted", submitted=1, missing=0), False, "late", 2),
    ("canvas graded, nothing handed in, canvas late", t("done", "Canvas", "canvas"), "2026-11-12", "2026-11-20", cs(late=1), False, "late", None),
    ("canvas graded, not handed in, closed 11-11", t("done", "Canvas", "canvas"), "2026-11-12", "2026-11-11", cs(), False, "on_time", None),
    ("canvas graded, not handed in, closed 11-20", t("done", "Canvas", "canvas"), "2026-11-12", "2026-11-20", cs(), False, "done_day_unknown", None),
    ("canvas automatic zero", t("done", "Canvas", "canvas"), "2026-11-12", "2026-11-20", cs(zero_unsubmitted=1), False, "missed", None),
    ("canvas closed by his hand, whatever the state", t("done", "Canvas", "review"), "2026-11-12", "2026-11-13", cs(zero_unsubmitted=1), True, "within_day", None),
    ("dropped ahead", t("dropped"), "2026-11-12", "2026-11-10", None, True, "aside", None),
    ("dropped after", t("dropped"), "2026-11-12", "2026-11-14", None, True, "dropped_after", None),
    ("dropped, no day", t("dropped"), "2026-11-12", None, None, True, "dropped_day_unknown", None),
    ("lapsed by the lifecycle", t("lapsed", closed_by="automation"), "2026-11-12", "2026-11-20", None, False, "lapsed", None),
    ("open, due ahead", t("open", closed_by=None), "2026-11-30", None, None, False, "open_ahead", None),
    ("open, firm date passed", t("open", closed_by=None), "2026-11-20", None, None, False, "open_overdue", None),
]


@pytest.mark.parametrize("label,task,due,close,canvas,by_hand,want,late", OUTCOMES, ids=[r[0] for r in OUTCOMES])
def test_outcome_table(label, task, due, close, canvas, by_hand, want, late):
    kw = dict(due_day=d(due), close_day=d(close), today=TODAY, cfg=LA, canvas=canvas, by_hand=by_hand, imported_close_known=True)
    assert D.outcome(task, **kw) == want
    assert D.days_late(task, **kw) == late
    assert want in D.OUTCOMES


def test_a_canvas_zero_is_not_finished_work_and_a_graded_item_is():
    assert D.finished(t("done", "Canvas", "canvas"), cs(zero_unsubmitted=1)) is False
    assert D.finished(t("done", "Canvas", "canvas"), cs()) is True
    # fix round 1: finished agrees with outcome; excused not by his hand is set aside, any close by his hand is finished
    assert D.finished(t("done", "Canvas", "canvas"), cs(state="excused", excused=1, graded=0)) is False
    assert D.finished(t("done", "Canvas", "review"), cs(zero_unsubmitted=1), by_hand=True) is True


# ---- what is counted, and the changeover (Review Focus 1) -------------------------------------------------------------------
@pytest.mark.parametrize("closer", ["merge", "undo"])
def test_a_merge_or_an_undo_is_never_a_drop(closer):
    task = t("dropped", closed_by=closer)
    for close in ("2026-11-10", "2026-11-14", None):
        assert D.outcome(task, due_day=d("2026-11-12"), close_day=d(close), today=TODAY, cfg=LA, canvas=None, by_hand=True,
                         imported_close_known=True) is None


CHANGEOVER = [
    ("imported, closed on the history start", "2026-11-01", True, None),
    ("imported, closed the day after", "2026-11-02", True, None),
    ("imported, closed the day after that", "2026-11-03", True, "2026-11-03"),
]


@pytest.mark.parametrize("label,completed,imported,want", CHANGEOVER, ids=[r[0] for r in CHANGEOVER])
def test_counted_and_changeover_table(label, completed, imported, want):
    task = {"id": 1, "status": "done", "completed_at": completed}
    assert D.changeover(task, LA, imported=imported, history_start=HISTORY) is (want is None)
    assert D.close_day(task, LA, imported=imported, history_start=HISTORY) == d(want)


# ---- effort (Review Focus 5) --------------------------------------------------------------------------------------------------
def test_effort_table():
    assert [D.start_interval(s, {}) for s in ("XS", "S", "M", "L")] == [(5, 30), (30, 120), (120, 360), None]
    assert D.pooled([(120, 360)] * 5, (30, 120), 3) == (71, 238)
    assert [D.round_hours(h) for h in (87, 123, 126)] == [90, 100, 150]
    his = {"stats": {"time": {"day_minutes": [480, 720], "week_days": 7}}}
    assert D.time_bounds(his)["day"] == (360, 1080)


# ---- periods (Review Focus 7) ---------------------------------------------------------------------------------------------------
SUNDAY = {"stats": {"week_starts": "sunday"}}
PERIODS = [
    ("this week", "this_week", {}, None, None, ("2026-11-23", "2026-11-26"), None),
    ("this week from sunday", "this_week", SUNDAY, None, None, ("2026-11-22", "2026-11-26"), None),
    ("last week", "last_week", {}, None, None, ("2026-11-16", "2026-11-22"), None),
    ("this month", "this_month", {}, None, None, ("2026-11-01", "2026-11-26"), ("2026-10-06", "2026-10-31")),
    ("last month", "last_month", {}, None, None, ("2026-10-01", "2026-10-31"), ("2026-08-31", "2026-09-30")),
    ("the last 12 months", "last_12_months", {}, None, None, ("2025-11-27", "2026-11-26"), None),
    ("custom, cut at today", "custom", {}, "2026-09-01", "2026-12-31", ("2026-09-01", "2026-11-26"), None),
    # added (each rule had no row): all time, a reversed custom range, an unknown id
    ("all time", "all", {}, None, None, (None, "2026-11-26"), "none"),
    ("custom, reversed", "custom", {}, "2026-12-31", "2026-09-01", ("2026-09-01", "2026-11-26"), None),
    ("an unknown id", "fortnight", {}, None, None, ("2026-11-01", "2026-11-26"), None),
]


@pytest.mark.parametrize("label,period,cfg,frm,to,want,before", PERIODS, ids=[r[0] for r in PERIODS])
def test_period_table(label, period, cfg, frm, to, want, before):
    got = D.period_range(period, TODAY, cfg, d(frm), d(to))
    assert got == (d(want[0]), d(want[1]))
    if before == "none":
        assert D.before_range(*got) is None
    elif before:
        assert D.before_range(*got) == (d(before[0]), d(before[1]))


def test_owner_day_of_an_instant():
    assert D.owner_day("2026-11-27T07:50:00Z", LA) == date(2026, 11, 26)
    assert D.owner_day("2026-11-27T07:50:00+00:00", LA) == date(2026, 11, 26)
    assert D.owner_day("2026-11-27 07:50:00", LA) == date(2026, 11, 26)          # a naive stamp is UTC
    assert D.owner_day("not a time", LA) is None and D.owner_day(None, LA) is None


def test_source_groups_and_owner_batches():
    assert D.source_group("Email") == D.source_group("Mail") == "mail"
    assert D.source_group("Assistant") == D.source_group("Claude") == "claude"
    said = {"applied_by": "said"}
    assert D.owner_batch("review", said) == (True, False) and D.by_voice(said)
    assert D.owner_batch("ui", {"staged_by": {"assistant": 1, "page": 2}}) == (True, True)
    assert D.owner_batch("review", {"applied_by": "connector", "staged_by": {"page": 2}}) == (True, True)   # applied through the Claude app
    assert not D.by_voice({"staged_by": {"page": 1}}) and not D.by_voice(None)
    for src in ("planner", "plaud", "canvas", "ripple", "automation"):
        assert D.owner_batch(src, said)[0] is False


# ---- the four file-only keys ---------------------------------------------------------------------------------------------------
FILE_ONLY = {"stats.outside_sources": ["Canvas"], "stats.week_starts": "monday",
             "stats.time.min_answers": {"private": 5, "resume": 10, "resume_total": 30}, "stats.time.pool_k": 3}


def test_the_new_file_only_keys_are_equal_in_code_and_the_three_files():
    code = {"stats.outside_sources": list(D.OUTSIDE_SOURCES), "stats.week_starts": D.WEEK_STARTS,
            "stats.time.min_answers": dict(D.MIN_ANSWERS), "stats.time.pool_k": D.POOL_K}
    assert code == FILE_ONLY
    for f in (C.ROOT / "config" / ("factotum." + "example.yaml"), C.ROOT / "config" / "factotum.starter.yaml", FIXTURE):
        cfg = yaml.safe_load(f.read_text(encoding="utf-8"))
        for k, v in FILE_ONLY.items():
            assert C.get(cfg, k, "MISSING") == v, (f.name, k)
        assert D.outside_sources(cfg) == ("Canvas",) and D.week_start(cfg) == 0
        assert D.min_answers(cfg) == D.MIN_ANSWERS and D.pool_k(cfg) == 3
    for k in FILE_ONLY:
        assert k not in C.SETTINGS_KEYS and k not in C.DEFAULTS
