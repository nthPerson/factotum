"""Task stats 1a, Task 1: the time answers' intervals, the draw, who is asked, the fixed words, the config keys."""
import re

import yaml

from factotum import config as C, definitions as D

from conftest import FIXTURE


def test_each_answers_interval_from_a_day_given_as_a_range():
    assert D.time_bounds({}) == {"under_30": (5, 30), "hour": (30, 120), "few_hours": (120, 360), "day": (270, 720),
                                 "few_days": (540, 2400), "week_plus": (1800, 7200)}
    his = {"stats": {"time": {"day_minutes": [480, 720], "week_days": 7}}}
    assert D.time_bounds(his) == {"under_30": (5, 30), "hour": (30, 120), "few_hours": (120, 540), "day": (360, 1080),
                                  "few_days": (720, 5040), "week_plus": (3360, 15120)}


def test_week_days_moves_two_answers_and_no_other():
    a, b = D.time_bounds({}), D.time_bounds({"stats": {"time": {"week_days": 7}}})
    assert {k for k in a if a[k] != b[k]} == {"few_days", "week_plus"}


def test_a_working_day_that_is_not_usable_is_the_default():
    for bad in ([720, 480], [0, 480], [480], "8h", None, [480, 2000], [True, 480], [360.5, 480]):
        assert D.working_day({"stats": {"time": {"day_minutes": bad}}})[:2] == (360, 480)
    for bad in (0, 8, True, 2.5, "7", None):
        assert D.working_day({"stats": {"time": {"week_days": bad}}})[2] == 5


def test_the_draw_is_fixed_and_about_one_in_four():
    picks = [i for i in range(1, 4001) if D.time_draw(i, 0.25)]
    assert picks == [i for i in range(1, 4001) if D.time_draw(i, 0.25)] and 880 <= len(picks) <= 1120
    assert not any(D.time_draw(i, 0) for i in range(1, 200)) and all(D.time_draw(i, 1) for i in range(1, 200))


def _t(tid, status="done", effort=None, closed_by="ui"):
    return {"id": tid, "status": status, "effort": effort, "closed_by": closed_by}


def test_which_closes_are_asked_how_long():
    cfg = {}
    small = next(i for i in range(1, 100) if D.time_draw(i, 0.25))
    unsmall = next(i for i in range(1, 100) if not D.time_draw(i, 0.25))
    ok = dict(has_steps=False, canvas_zero=False)
    for size in ("L", "M"):
        assert D.took_eligible(_t(unsmall, effort=size), cfg, **ok)
    for size in ("S", "XS", None):
        assert D.took_eligible(_t(small, effort=size), cfg, **ok)
        assert not D.took_eligible(_t(unsmall, effort=size), cfg, **ok)
    for st in ("open", "dropped", "faded", "lapsed"):
        assert not D.took_eligible(_t(small, status=st, effort="L"), cfg, **ok)
    assert not D.took_eligible(_t(1, effort="L"), cfg, has_steps=True, canvas_zero=False)
    assert not D.took_eligible(_t(1, effort="L"), cfg, has_steps=False, canvas_zero=True)
    assert not D.took_eligible(_t(1, status="dropped", effort="L", closed_by="merge"), cfg, **ok)
    only_l = {"stats": {"time": {"ask_sizes": ["L"]}}}
    assert not D.took_eligible(_t(unsmall, effort="M"), only_l, **ok)
    assert D.took_eligible(_t(small, effort="M"), only_l, **ok)


def test_which_drops_are_asked_why():
    for by in ("ui", "review", "plaud", "planner", "voice", "mail-evidence", "calendar", None):
        for size in ("L", "M"):
            assert D.dropped_eligible(_t(1, "dropped", size, by), {})
    for size in ("S", "XS", None):
        assert not D.dropped_eligible(_t(1, "dropped", size), {})
    for by in ("merge", "undo"):
        assert not D.dropped_eligible(_t(1, "dropped", "L", by), {})
    for st in ("faded", "lapsed", "done", "open"):
        assert not D.dropped_eligible(_t(1, st, "L"), {})


def test_the_fixed_words_pass():
    for text in list(D.TIME_LABELS.values()) + list(D.DROP_LABELS.values()):
        words = set(re.findall(r"[a-z']+", text.lower()))
        assert not ({"worked", "logged", "spent", "weekend", "blocked", "dependency"} & words), text
        assert "day off" not in text.lower() and "working week" not in text.lower(), text


# stats by voice (1v) added the file-only "stats.spans", the owner's named spans, none by default
FILE_ONLY = {"stats.time.day_minutes": [360, 480], "stats.time.week_days": 5, "stats.time.ask_sizes": ["L", "M"],
             "stats.time.sample_small": 0.25, "stats.time.ask_per_day": 3, "review.followups.per_sitting": 10,
             "review.followups.keep_days": 21, "review.followups.delay_minutes": 10,
             "stats.spans": [],
             "review.followups.tag_share": 2, "review.followups.tag_per_week": 6}     # 1t: the tag question's two caps


def test_the_file_only_keys_are_equal_in_code_and_the_three_files():
    code = {"stats.time.day_minutes": list(D.DAY_MINUTES), "stats.time.week_days": D.WEEK_DAYS, "stats.time.ask_sizes": list(D.ASK_SIZES),
            "stats.time.sample_small": D.SAMPLE_SMALL, "stats.time.ask_per_day": D.ASK_PER_DAY,
            "review.followups.per_sitting": D.FOLLOWUPS_PER_SITTING, "review.followups.keep_days": D.FOLLOWUPS_KEEP_DAYS,
            "review.followups.delay_minutes": D.FOLLOWUPS_DELAY_MINUTES, "stats.spans": list(D.SPANS),
            "review.followups.tag_share": D.FOLLOWUPS_TAG_SHARE, "review.followups.tag_per_week": D.FOLLOWUPS_TAG_PER_WEEK}
    assert code == FILE_ONLY
    for f in (C.ROOT / "config" / ("factotum." + "example.yaml"), C.ROOT / "config" / "factotum.starter.yaml", FIXTURE):
        cfg = yaml.safe_load(f.read_text(encoding="utf-8"))
        for k, v in FILE_ONLY.items():
            assert C.get(cfg, k, "MISSING") == v, (f.name, k)
        assert C.get(cfg, "stats.time.ask", None) is True
    assert "stats.time.ask" in C.SETTINGS_KEYS and C.DEFAULTS["stats.time.ask"] is True
    assert C.value({}, "stats.time.ask") is True
    assert "stats.time.ask" not in C.PAID_SWITCHES and "stats.time.ask" not in C.ON_WHEN_NEW
    assert C.OLD_DEFAULTS["stats.time.ask"] is True
