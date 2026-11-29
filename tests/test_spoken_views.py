"""What is said for a task and a list (stage 0 of the assistant, Task 6, design §5.9): the task line (the short name, the
date fact, at most one "why" sentence), a pick (the first line, then "N more after it."), a list (a head with the count,
at most three names, "And N more."), the left-out clauses, a window's span and a size in words, all fixed sentences in
`spoken.TEMPLATES`, at most 60 words. No task number, no score, no address; the names said are marked as others' text.
No test reads the wall clock: the day is the fixed D, a Sunday."""

import re

import pytest

from datetime import date

from factotum import dates, review_mcp, spoken, views
from screen_helpers import D, _projects, world  # noqa: F401  (pytest fixture)
from test_spoken import DIRTY, FORBID

T = spoken.TEMPLATES
NO_PAUSE = re.compile(r"(?<![0-9]):|:(?![0-9])| - |[–—]")      # a colon (not a time's), a spaced dash, an en or em dash
WEEK = {"key": "week", "start": "2026-11-22", "end": "2026-11-29", "starts_today": True}
BACK_WEEK = {"key": "back_week", "start": "2026-11-16", "end": "2026-11-22", "starts_today": False}


def row(i, name, **kw):
    return {"id": i, "name": name, "status": "open", "due": None, "hard": 0, **kw}


def res(view, ids, *, total=None, parts=None, reasons=None, left_out=None, said=None, params=None, next_size=None):
    keys = [f"t:{i}" for i in ids]
    return {"view": view, "params": params or {}, "said": said or {}, "today": D.isoformat(), "tray_rev": 1, "keys": keys,
            "parts": parts or [{"part": "main", "keys": keys}], "reasons": reasons or {}, "left_out": left_out or {},
            "total": len(keys) if total is None else total, "cut": 0, "next_size": next_size}


def due_r(day, fact="due"):
    return {"fact": fact, "fact_day": day, "why": None, "why_n": None, "why_ref": None, "why_day": None}


def say(result, rows, names=None, **kw):
    return spoken.view_words(result, rows, D, names or {}, **kw)["say"]


# --- a task line and its why -------------------------------------------------------------------------------------

def test_task_line():
    assert spoken.task_line({"id": 7, "name": "Send the lab report", "due": "2026-11-27", "hard": 1},
                            {"fact": "due", "fact_day": "2026-11-27", "why": "top", "why_n": 1}, D, {}) == "Send the lab report, due Friday, firm. It's first on your Top list."
    assert spoken.task_line({"id": 8, "name": "Renew the parking permit", "due": "2026-11-19", "hard": 1},
                            {"fact": "overdue", "fact_day": "2026-11-19", "why": None}, D, {}) == "Renew the parking permit, was due three days ago, firm."
    assert spoken.task_line({"id": 9, "name": "Call the plumber", "due": "2026-11-21", "hard": 0},
                            {"fact": "slipped", "fact_day": "2026-11-21", "why": None}, D, {}) == "Call the plumber, its soft date was yesterday."
    assert spoken.task_line({"id": 10, "name": "Order lab gloves", "mentions": 3}, {"fact": "no_date", "why": "mentions", "why_n": 3}, D, {}) \
        == "Order lab gloves, no date. It came up three times."
    assert spoken.task_line({"id": 11, "name": "Reply to the room booking", "due": "2026-11-23", "effort": "XS"},
                            {"fact": "due", "fact_day": "2026-11-23", "why": "quick"}, D, {}, extra="size") == "Reply to the room booking, due tomorrow, sized extra small."
    assert spoken.task_line({"id": 11, "name": "Reply to the room booking", "due": "2026-11-23", "effort": "XS"},
                            {"fact": "due", "fact_day": "2026-11-23", "why": "quick"}, D, {}) == "Reply to the room booking, due tomorrow. It's small and due soon."
    assert spoken.task_line({"id": 12, "name": "Write the report", "due": "2026-11-26", "effort": "M"},
                            {"fact": "due", "fact_day": "2026-11-26", "why": "start"}, D, {}, extra="size") == "Write the report, due Thursday, sized medium."
    assert spoken.task_line({"id": 12, "name": "Write the report", "effort": "S"},
                            {"fact": "no_date", "why": "mentions", "why_n": 2}, D, {}, extra="size") == "Write the report, no date, sized small. It came up two times."


def test_a_task_line_says_a_time_and_its_other_facts():
    r = {"fact": "due", "fact_day": "2026-11-27T17:00", "why": None}
    assert spoken.task_line(row(1, "Submit the form", hard=1), r, D, {}) == "Submit the form, due Friday at 5 PM, firm."
    assert spoken.task_line(row(1, "Submit the form"), r, D, {}) == "Submit the form, due Friday at 5 PM."
    assert spoken.task_line(row(1, "Submit the form", hard=1), {"fact": "overdue", "fact_day": "2026-11-21T09:30", "why": None}, D, {}) \
        == "Submit the form, was due yesterday at 9:30 AM, firm."
    nd = {"fact": "no_date", "fact_day": None, "why": None}
    assert spoken.task_line(row(1, "Get the keys", waiting_on="Dana Lee"), nd, D, {}, extra="waits") == "Get the keys, no date, waiting on Dana Lee."
    assert spoken.task_line(row(1, "Get the keys", waiting_on="dana@example.org"), nd, D, {}, extra="waits") == "Get the keys, no date, waiting on someone."
    assert spoken.task_line(row(1, "Send the slides", counterpart="Omar Haddad <o@example.org>"), nd, D, {}, extra="owed") \
        == "Send the slides, no date, Omar Haddad expects it."
    assert spoken.task_line(row(1, "Send the slides", counterpart="Omar Haddad"), dict(nd, why="owed"), D, {}, extra="owed") \
        == "Send the slides, no date, Omar Haddad expects it."           # the why is not said twice
    assert spoken.task_line(row(1, "Book the hall", snoozed_until="2026-11-30"), nd, D, {}, extra="later") == "Book the hall, no date, set aside until the thirtieth."
    assert spoken.task_line(row(1, "Book the hall", effort="M"), nd, D, {}, extra="size") == "Book the hall, no date, sized medium."
    assert spoken.task_line(row(1, "Book the hall"), nd, D, {}, extra="size") == "Book the hall, no date."
    assert spoken.task_line(row(1, "Write up the long results section for the review panel today"), nd, D, {}) \
        == "Write up the long results section, no date."                 # the short name: cut before a trailing clause
    assert spoken.task_line(row(1, "Paint the big red barn door green again this coming spring"), nd, D, {}) \
        == "Paint the big red barn door green again, no date."           # and at most eight words
    assert spoken.task_line(row(1, "Book the hall", snoozed_until="2026-11-30T09:00"), nd, D, {}, extra="later") \
        == "Book the hall, no date, set aside until the thirtieth."       # a Later's day, not its hour


def test_why_words():
    t = row(5, "Draft the plan", project="DiCE Lab", counterpart="Dana Lee")
    names = {12: "Book the room"}
    w = lambda **r: spoken.why_words(t, {"fact": "no_date", "why": None, "why_n": None, "why_ref": None, "why_day": None, **r}, D, names)
    assert w(why="frees", why_n=1, why_ref=12) == "One task waits on it, Book the room."
    assert w(why="frees", why_n=1, why_ref=99) == "One task waits on it, another task."
    assert w(why="frees", why_n=3, why_ref=12) == "Three tasks wait on it."
    assert w(why="needed", why_ref=12, why_day="2026-11-24") == "It's needed by Tuesday, for Book the room."
    assert w(why="needed", why_ref=99, why_day="2026-11-24") == "It's needed by Tuesday, for another task."
    assert w(why="weight") == "DiCE Lab counts for more."
    assert w(why="top", why_n=2) == "It's second on your Top list."
    assert w(why="manual") == "You marked it high priority."
    assert w(why="owed") == "Dana Lee expects it."
    assert w(why="quick") == "It's small and due soon."
    assert w(why="start") == "It's large and due within a week."
    assert w(why="mentions", why_n=2) == "It came up two times."
    assert w(why=None) == ""


# --- a pick --------------------------------------------------------------------------------------------------------

LAB = row(7, "Send the lab report", due="2026-11-27", hard=1)
TOP1 = {"fact": "due", "fact_day": "2026-11-27", "why": "top", "why_n": 1}
MORE = {30: row(30, "Pay the deposit"), 31: row(31, "Order gloves"), 32: row(32, "Call Sam"), 33: row(33, "Water the plants"),
        34: row(34, "Fix the bike"), 35: row(35, "Plan the trip")}


def test_a_pick_says_the_first_line_the_count_after_it_and_what_was_left_out():
    rows = {7: LAB, **MORE, 20: row(20, "Renew it", snoozed_until="2026-11-30"), 21: row(21, "Ask", waiting_on="Dana Lee")}
    out = spoken.view_words(res("most_important", [7, 30, 31], reasons={"t:7": TOP1}, left_out={"later": [20], "waits_person": [21]}), rows, D, {})
    assert out["say"] == ("Send the lab report, due Friday, firm. It's first on your Top list. Two more after this one. "
                          "One more set for later. One more waits on Dana Lee.")
    assert out["keys_said"] == ["t:7"] and out["next_start"] == 1 and out["from_others"] == ["names", "people"]
    one = spoken.view_words(res("most_important", [7], reasons={"t:7": TOP1}), rows, D, {})
    assert one["say"] == "Send the lab report, due Friday, firm. It's first on your Top list." and one["from_others"] == ["names"]
    two = say(res("most_important", [7, 30], reasons={"t:7": TOP1}), rows)
    assert two.endswith("Top list. One more after this one.")
    many = say(res("most_important", [7, 30], total=42, reasons={"t:7": TOP1}), rows)
    assert many.endswith("Forty-one more after this one.")


def test_a_pick_takes_its_views_extra_fact():
    rows = {1: row(1, "Reply to the room booking", effort="XS", due="2026-11-23")}
    out = say(res("fits", [1], params={"minutes": 10}, reasons={"t:1": due_r("2026-11-23")}), rows)
    assert out == "Reply to the room booking, due tomorrow, sized extra small."


def test_due_this_week_names_three_and_counts_the_rest():
    rows = {1: row(1, "Renew the parking permit", hard=1), 2: row(2, "Pay the deposit", hard=1), 3: row(3, "Send the consent form"),
            40: row(40, "a", waiting_on="Dana Lee"), 41: row(41, "b", waiting_on="Omar Haddad")}
    for i in range(4, 10):
        rows[i] = row(i, f"Task number {i}")
    reasons = {"t:1": due_r("2026-11-19", "overdue"), "t:2": due_r("2026-11-20", "overdue"), "t:3": due_r("2026-11-26")}
    reasons |= {f"t:{i}": due_r("2026-11-27") for i in range(4, 10)}
    r = res("due", list(range(1, 10)), parts=[{"part": "overdue", "keys": ["t:1", "t:2"]}, {"part": "main", "keys": [f"t:{i}" for i in range(3, 10)]}],
            reasons=reasons, params={"window": WEEK}, said={"window": "week"}, left_out={"waits_person": [40, 41]})
    out = spoken.view_words(r, rows, D, {})
    assert out["say"] == ("Two overdue. Renew the parking permit, and Pay the deposit. Then seven due in the next seven days. "
                          "Send the consent form, Thursday. And six more. Two more wait on someone.")
    assert out["keys_said"] == ["t:1", "t:2", "t:3"] and out["next_start"] == 3 and out["from_others"] == ["names"]
    # one overdue: two of the week's names follow; three overdue: the week has no names left
    r1 = dict(r, parts=[{"part": "overdue", "keys": ["t:1"]}, {"part": "main", "keys": [f"t:{i}" for i in range(3, 10)]}], keys=["t:1"] + [f"t:{i}" for i in range(3, 10)], total=8, left_out={})
    assert say(r1, rows) == ("One overdue. Renew the parking permit. Then seven due in the next seven days. Send the consent form, Thursday. "
                             "And Task number 4, Friday. And five more.")
    r3 = dict(r, parts=[{"part": "overdue", "keys": ["t:1", "t:2", "t:4"]}, {"part": "main", "keys": ["t:3"]}], keys=["t:1", "t:2", "t:4", "t:3"],
              total=4, left_out={}, reasons=reasons | {"t:4": due_r("2026-11-18", "overdue")})
    assert say(r3, rows) == "Three overdue. Renew the parking permit, Pay the deposit, and Task number 4. Then one due in the next seven days."
    # five overdue: the overdue part's own "And two more." comes before the week, whose count is said and not repeated
    over5 = ["t:1", "t:2", "t:4", "t:5", "t:6"]
    r5 = dict(r, parts=[{"part": "overdue", "keys": over5}, {"part": "main", "keys": ["t:3", "t:7"]}], keys=over5 + ["t:3", "t:7"],
              total=7, left_out={}, reasons=reasons | {f"t:{i}": due_r("2026-11-18", "overdue") for i in (4, 5, 6)})
    out5 = spoken.view_words(r5, rows, D, {})
    assert out5["say"] == ("Five overdue. Renew the parking permit, Pay the deposit, and Task number 4. And two more. "
                           "Then two due in the next seven days.")
    assert out5["keys_said"] == ["t:1", "t:2", "t:4"] and out5["next_start"] == 3
    over = dict(r5, view="overdue", parts=[{"part": "main", "keys": over5}], keys=over5, total=5, params={}, said={})
    assert say(over, rows, shape="list") == "Five overdue. Renew the parking permit, Pay the deposit, and Task number 4. And two more."
    # nothing overdue: the head, then the names with their days
    r0 = dict(r, parts=[{"part": "overdue", "keys": []}, {"part": "main", "keys": ["t:3", "t:4"]}], keys=["t:3", "t:4"], total=2, left_out={})
    assert say(r0, rows) == "Two due in the next seven days. Send the consent form, Thursday. And Task number 4, Friday."
    r01 = dict(r0, parts=[{"part": "main", "keys": ["t:3"]}], keys=["t:3"], total=1)
    assert say(r01, rows) == "One due in the next seven days. Send the consent form, Thursday."


# --- nothing found, and the left-out clauses ----------------------------------------------------------------------

def test_nothing_found_says_its_sentence_and_the_counts():
    out = spoken.view_words(res("overdue", [], left_out={"slipped": [5, 6]}), {}, D, {})
    assert out == {"say": "Nothing firm is overdue. And two soft dates have passed.", "keys_said": [], "next_start": 0, "from_others": []}
    fits = res("fits", [], params={"minutes": 10}, said={"minutes": 10}, left_out={"unsized": [1, 2, 3]}, next_size={"size": "S", "count": 2})
    assert say(fits, {}) == "Nothing sized for ten minutes is open. Three have no size yet. Two sized small would take longer."
    assert say(res("overdue", [], left_out={"slipped": [5]}), {}) == "Nothing firm is overdue. And one soft date has passed."
    assert say(res("overdue", []), {}) == "Nothing firm is overdue."
    rows = {3: row(3, "x", waiting_on="Dana Lee")}
    n = lambda left: say(res("overdue", [], left_out=left), rows)
    assert n({"later": [1]}) == "Nothing firm is overdue. One is set for later."
    assert n({"later": [1, 2]}) == "Nothing firm is overdue. Two are set for later."
    assert n({"waits_person": [3]}) == "Nothing firm is overdue. One waits on Dana Lee."
    assert n({"waits_person": [3, 4]}) == "Nothing firm is overdue. Two wait on someone."
    assert n({"waits_task": [5]}) == "Nothing firm is overdue. One waits on another task."
    assert n({"waits_task": [5, 6, 7]}) == "Nothing firm is overdue. Three wait on another task."
    assert n({"later": [1], "waits_person": [3], "waits_task": [5]}) == "Nothing firm is overdue. Three are set aside or waiting."
    assert spoken.left_out_words(res("overdue", [], left_out={"later": [1, 2]}), rows, D, nothing=True) == "Two are set for later."


NONE = [
    ("most_important", {}, "Nothing open is ready to work on."),
    ("ready", {}, "Nothing is ready now."),
    ("overdue", {}, "Nothing firm is overdue."),
    ("due", {"window": WEEK}, "Nothing is due in the next seven days."),
    ("project", {"project": "Caltrans"}, "Nothing open for Caltrans."),
    ("most_important", {"project": "Caltrans"}, "Nothing open for Caltrans."),
    ("all_open", {"project": "Caltrans"}, "Nothing open for Caltrans."),
    ("fits", {"minutes": 60}, "Nothing sized for an hour is open."),
    ("fits", {"minutes": 90}, "Nothing sized for an hour and a half is open."),
    ("waiting", {}, "No one is listed as waiting."),
    ("waiting", {"person": "Dana Lee"}, "Nothing waits on Dana Lee."),
    ("owed", {}, "Nobody is waiting on you."),
    ("owed", {"person": "Dana Lee"}, "Nothing open that Dana Lee expects."),
    ("top", {}, "Nothing is pinned."),
    ("slipped", {}, "No soft dates have passed."),
    ("later", {}, "Nothing is set for later."),
    ("freed", {}, "Nothing was freed in the last seven days."),          # its own window, said as its head says it (Ruling 10c)
    ("freed", {"window": {"key": "yesterday", "start": "2026-11-21", "end": "2026-11-21", "starts_today": False}}, "Nothing was freed yesterday."),
    ("freed", {"window": BACK_WEEK}, "Nothing was freed in the last seven days."),
    ("added", {"window": BACK_WEEK}, "Nothing was added in the last seven days."),
    ("added", {"window": {"key": "back_days", "start": "2026-11-20", "end": "2026-11-22", "starts_today": False}}, "Nothing was added in the last three days."),
    ("added", {"window": {"key": "today", "start": "2026-11-22", "end": "2026-11-22", "starts_today": True}}, "Nothing was added today."),
    ("all_open", {}, "No open tasks."),
    ("search", {"q": "recorder"}, "I searched for recorder. Nothing open matches."),
    ("search", {"q": "https://x.example.com"}, "Nothing open matches your search."),
]


@pytest.mark.parametrize("view,params,said", NONE)
def test_each_views_nothing_sentence(view, params, said):
    s = {k: (v["key"] if k == "window" else v) for k, v in params.items()}
    for shape in ("pick", "list"):
        assert say(res(view, [], params=params, said=s), {}, shape=shape) == said


LEFT = [
    ({"later": [1]}, "One more set for later."),
    ({"later": [1, 2]}, "Two more set for later."),
    ({"waits_person": [3]}, "One more waits on Dana Lee."),
    ({"waits_person": [4]}, "One more waits on someone."),
    ({"waits_person": [3, 4]}, "Two more wait on someone."),
    ({"waits_task": [1]}, "One more waits on another task."),
    ({"waits_task": [1, 2]}, "Two more wait on another task."),
    ({"slipped": [1]}, "And one soft date has passed."),
    ({"slipped": [1, 2]}, "And two soft dates have passed."),
    ({"unsized": [1]}, "One has no size yet."),
    ({"unsized": [1, 2]}, "Two have no size yet."),
    ({"staged": [1, 2]}, ""),
    ({"later": [1, 2], "waits_task": [5]}, "Two more set for later. One more waits on another task."),
    ({"waits_person": [3], "waits_task": [5]}, "One more waits on Dana Lee. One more waits on another task."),
    ({"later": [1], "waits_person": [3], "waits_task": [5, 6]}, "Four more are set aside or waiting."),
    ({"later": [1], "waits_person": [3], "waits_task": [5], "slipped": [7], "unsized": [8]},
     "Three more are set aside or waiting. One has no size yet. And one soft date has passed."),
]


@pytest.mark.parametrize("left,said", LEFT)
def test_left_out_words(left, said):
    rows = {3: row(3, "x", waiting_on="Dana Lee"), 4: row(4, "y", legacy_status="Waiting")}
    assert spoken.left_out_words(res("most_important", [], left_out=left), rows, D) == said


def test_the_next_size_is_said_in_its_words():
    r = lambda n: res("fits", [], params={"minutes": 10}, next_size={"size": "M", "count": n})
    assert spoken.left_out_words(r(1), {}, D) == "One sized medium would take longer."
    assert spoken.left_out_words(r(2), {}, D) == "Two sized medium would take longer."
    assert spoken.left_out_words(res("fits", [], next_size={"size": "XL", "count": 3}), {}, D) == "Three sized XL would take longer."


def test_three_set_aside_kinds_are_one_clause():
    rows = {7: LAB, 21: row(21, "Ask", waiting_on="Dana Lee")}
    out = say(res("most_important", [7], reasons={"t:7": TOP1}, left_out={"later": [20, 22], "waits_person": [21], "waits_task": [23]}), rows)
    assert out.endswith("Four more are set aside or waiting.") and "Dana" not in out


def test_a_loose_project_is_said_first():
    rows = {50: row(50, "Draft the simulator plan"), 51: row(51, "Bravo"), 52: row(52, "Charlie")}
    r = res("project", [50, 51, 52], said={"project": "Caltrans", "loose": True}, params={"project": "Caltrans"}, reasons={"t:50": due_r("2026-11-27")})
    assert say(r, rows) == "I took that as Caltrans. Three open. Draft the simulator plan, due Friday. Two more after this one."
    assert say(dict(r, said={"project": "Caltrans", "loose": False}), rows) == "Draft the simulator plan, due Friday. Two more after this one."
    assert say(r, rows, shape="list") == "I took that as Caltrans. Three open for Caltrans. Draft the simulator plan, Bravo, and Charlie."
    assert say(res("project", [], said={"project": "Caltrans", "loose": True}, params={"project": "Caltrans"}), {}) \
        == "I took that as Caltrans. Nothing open for Caltrans."
    p = res("waiting", [51], said={"person": "Dana Lee", "loose": True}, params={"person": "Dana Lee"})
    assert say(p, {51: row(51, "Get the keys", waiting_on="Dana Lee")}) == "I took that as Dana Lee. One waits on Dana Lee. Get the keys."


def test_more_after_a_pick_reads_the_next_three():
    r = res("most_important", [7, 30, 31, 32, 33, 34, 35], reasons={"t:7": TOP1}, left_out={"later": [20]})
    rows = {7: LAB, **MORE}
    out = spoken.view_words(r, rows, D, {}, start=1)
    assert out["say"] == "Pay the deposit, Order gloves, and Call Sam. And three more."
    assert out["keys_said"] == ["t:30", "t:31", "t:32"] and out["next_start"] == 4 and out["from_others"] == ["names"]
    out = spoken.view_words(r, rows, D, {}, start=4)
    assert out["say"] == "Water the plants, Fix the bike, and Plan the trip." and out["next_start"] == 7
    out = spoken.view_words(r, rows, D, {}, start=7)
    assert out == {"say": "There are no more.", "keys_said": [], "next_start": 7, "from_others": []}
    two = res("most_important", [7, 30, 31], reasons={"t:7": TOP1})
    assert say(two, rows, start=1) == "Pay the deposit, and Order gloves."
    out = spoken.view_words(two, rows, D, {}, start=2)
    assert out["say"] == "Order gloves." and out["next_start"] == 3 and out["keys_said"] == ["t:31"]


def test_more_on_a_days_view_keeps_the_days():
    rows = {i: row(i, f"Item {spoken.count_words(i)}") for i in range(1, 6)}
    reasons = {f"t:{i}": due_r(f"2026-11-{22 + i}") for i in range(1, 6)}
    r = res("due", [1, 2, 3, 4, 5], reasons=reasons, params={"window": WEEK})
    assert say(r, rows) == "Five due in the next seven days. Item one, tomorrow. Item two, Tuesday. And Item three, Wednesday. And two more."
    assert say(r, rows, start=3) == "Item four, Thursday. And Item five, Friday."


# --- the heads, the joins, the cap -------------------------------------------------------------------------------

HEADS = [
    ("ready", {}, "Two ready now. Alpha, and Bravo.", "One ready now. Alpha."),
    ("most_important", {}, "Two ready now. Alpha, and Bravo.", "One ready now. Alpha."),
    ("all_open", {}, "Two open tasks. Alpha, and Bravo.", "One open task. Alpha."),
    ("project", {"project": "Caltrans"}, "Two open for Caltrans. Alpha, and Bravo.", "One open for Caltrans. Alpha."),
    ("ready", {"project": "Caltrans"}, "Two open for Caltrans. Alpha, and Bravo.", "One open for Caltrans. Alpha."),
    ("project", {"project": "GEOG 582"}, "Two open for GEOG 582. Alpha, and Bravo.", "One open for GEOG 582. Alpha."),
    ("fits", {"minutes": 15}, "Two fit in fifteen minutes. Alpha, and Bravo.", "One fits in fifteen minutes. Alpha."),
    ("overdue", {}, "Two overdue. Alpha, and Bravo.", "One overdue. Alpha."),
    ("waiting", {}, "Two wait on someone. Alpha, and Bravo.", "One waits on someone. Alpha."),
    ("waiting", {"person": "Dana Lee"}, "Two wait on Dana Lee. Alpha, and Bravo.", "One waits on Dana Lee. Alpha."),
    ("owed", {}, "Two that someone expects from you. Alpha, and Bravo.", "One that someone expects from you. Alpha."),
    ("owed", {"person": "Dana Lee"}, "Two that Dana Lee expects. Alpha, and Bravo.", "One that Dana Lee expects. Alpha."),
    ("top", {}, "Two on your Top list. Alpha, and Bravo.", "One on your Top list. Alpha."),
    ("later", {}, "Two set for later. Alpha, and Bravo.", "One set for later. Alpha."),
    ("freed", {}, "Two free now. Alpha, free since today. And Bravo, free since yesterday.", "One free now. Alpha, free since today."),
    ("freed", {"window": BACK_WEEK}, "Two free now. Alpha, free since today. And Bravo, free since yesterday.", "One free now. Alpha, free since today."),
    ("slipped", {}, "Two soft dates have passed. Alpha, yesterday. And Bravo, three days ago.", "One soft date has passed. Alpha, yesterday."),
    ("added", {"window": {"key": "today", "start": "2026-11-22", "end": "2026-11-22", "starts_today": True}}, "Two added today. Alpha, and Bravo.", "One added today. Alpha."),
    ("added", {"window": BACK_WEEK}, "Two added in the last seven days. Alpha, added today. And Bravo, added yesterday.", "One added in the last seven days. Alpha, added today."),
    ("search", {"q": "lab report"}, "I searched for lab report. Two found. Alpha, and Bravo.", "I searched for lab report. One found. Alpha."),
]


@pytest.mark.parametrize("view,params,two,one", HEADS)
def test_each_list_head_in_the_plural_and_the_singular(view, params, two, one):
    rows = {1: row(1, "Alpha", created_at="2026-11-22T18:00:00+00:00", rel={"freed_at": "2026-11-22T18:00:00+00:00"}),
            2: row(2, "Bravo", created_at="2026-11-21T18:00:00+00:00", rel={"freed_at": "2026-11-21T18:00:00+00:00"})}
    reasons = {"t:1": due_r("2026-11-21", "slipped"), "t:2": due_r("2026-11-19", "slipped")}
    s = {k: (v["key"] if k == "window" else v) for k, v in params.items()}
    assert say(res(view, [1, 2], reasons=reasons, params=params, said=s), rows, shape="list") == two
    assert say(res(view, [1], reasons=reasons, params=params, said=s), rows, shape="list") == one


def test_a_days_view_says_the_owners_day_of_a_stamp():
    """`added` and `freed` say the day of a stamp where the owner is (`tz`); without one, the day as written."""
    from zoneinfo import ZoneInfo
    rows = {1: row(1, "Alpha", created_at="2026-11-22T03:00:00+00:00", rel={"freed_at": "2026-11-22T03:00:00+00:00"})}
    for view, params, verb in (("added", {"window": BACK_WEEK}, "added"), ("freed", {}, "free since")):
        r = res(view, [1], params=params)
        assert say(r, rows, tz=ZoneInfo("America/Los_Angeles")).endswith(f"Alpha, {verb} yesterday.")
        assert say(r, rows).endswith(f"Alpha, {verb} today.")


def test_the_joins():
    rows = {i: row(i, n) for i, n in enumerate(["Alpha", "Bravo", "Charlie", "Delta"], 1)}
    assert say(res("top", [1, 2, 3]), rows) == "Three on your Top list. Alpha, Bravo, and Charlie."
    assert say(res("top", [1, 2, 3, 4]), rows) == "Four on your Top list. Alpha, Bravo, and Charlie. And one more."
    reasons = {f"t:{i}": due_r(f"2026-11-{22 + i}") for i in range(1, 5)}
    assert say(res("due", [1, 2, 3], reasons=reasons, params={"window": WEEK}), rows) \
        == "Three due in the next seven days. Alpha, tomorrow. Bravo, Tuesday. And Charlie, Wednesday."


def test_a_list_stays_under_sixty_words():
    names = ["Finish the whole methods chapter draft and figures", "Rebuild the old simulator scenery pack from scratch",
             "Collect every signed consent form and scan them"]
    rows = {i + 1: row(i + 1, n) for i, n in enumerate(names)} | {90: row(90, "x", waiting_on="Dana Lee")}
    reasons = {f"t:{i}": due_r(f"2027-12-2{2 + i}T23:30") for i in (1, 2, 3)}
    window = {"key": "by_day", "start": "2026-11-22", "end": "2027-12-31", "starts_today": True}
    r = res("due", [1, 2, 3], total=40, reasons=reasons, params={"window": window}, left_out={"later": [91], "waits_person": [90], "slipped": [92, 93]})
    out = spoken.view_words(r, rows, D, {})
    assert out["say"] == ("Forty due by December thirty-first, 2027. Finish the whole methods chapter draft and figures, December twenty-third, 2027 at 11:30 PM. "
                          "And Rebuild the old simulator scenery pack from scratch, December twenty-fourth, 2027 at 11:30 PM. And thirty-eight more. "
                          "One more set for later. One more waits on Dana Lee. And two soft dates have passed.")
    assert len(out["say"].split()) <= spoken.MAX_LIST_SAY and out["keys_said"] == ["t:1", "t:2"] and out["next_start"] == 2
    # a pick whose line is long: the set-aside clauses go; the slipped, unsized and next size clauses stay
    t = row(1, names[0], hard=1, counterpart="x")
    pr = {"t:1": {"fact": "overdue", "fact_day": "2025-12-23T23:30", "why": "needed", "why_ref": 2, "why_day": "2027-12-29"}}
    p = res("fits", [1, 2], total=42, reasons=pr, params={"minutes": 10},
            left_out={"later": [91, 94], "waits_person": [95], "unsized": [96, 97, 98]}, next_size={"size": "XS", "count": 2})
    rows[95] = row(95, "y", waiting_on="Dana Lee Okafor Smith Jones Brown")
    out = spoken.view_words(p, {**rows, 1: t}, D, {2: names[1]})
    assert out["say"] == ("Finish the whole methods chapter draft and figures, was due December twenty-third, 2025 at 11:30 PM, firm. "
                          "It's needed by December twenty-ninth, 2027, for Rebuild the old simulator scenery pack from scratch. Forty-one more after this one. "
                          "Three have no size yet. Two sized extra small would take longer.")
    assert len(out["say"].split()) <= spoken.MAX_LIST_SAY
    # every list in the cap: the head and the first name always stay
    long = res("due", [1, 2, 3], total=40, reasons=reasons, params={"window": window},
               left_out={"later": [91], "waits_person": [95], "slipped": [92, 93]})
    out = spoken.view_words(long, rows, D, {})
    assert out["keys_said"] == ["t:1", "t:2"] and len(out["say"].split()) <= spoken.MAX_LIST_SAY


def test_the_names_cap_drops_from_the_end_and_counts_what_it_dropped():
    """With an overdue part and a main part, the main part's names go first, then the overdue part's, never the first."""
    long = "Finish the whole methods chapter draft and figures"
    day = "December twenty-third, 2027 at 11:30 PM"
    rows = {i: row(i, long, hard=1) for i in range(1, 7)} | {90: row(90, "x", waiting_on="Dana Lee Okafor Smith Jones Brown")}
    reasons = {f"t:{i}": due_r("2027-12-23T23:30", "overdue" if i <= 2 else "due") for i in range(1, 7)}
    r = res("due", list(range(1, 7)), parts=[{"part": "overdue", "keys": ["t:1", "t:2"]}, {"part": "main", "keys": [f"t:{i}" for i in range(3, 7)]}],
            reasons=reasons, params={"window": {"key": "by_day", "start": "2026-11-22", "end": "2027-12-31", "starts_today": True}},
            left_out={"later": [91, 92], "waits_task": [93, 94], "slipped": [95, 96]})
    out = spoken.view_words(r, rows, D, {})              # exactly 60 words: nothing dropped
    assert out["say"] == (f"Two overdue. {long}, and {long}. Then four due by December thirty-first, 2027. {long}, {day}. And three more. "
                          "Two more set for later. Two more wait on another task. And two soft dates have passed.")
    assert len(out["say"].split()) == 60 and out["keys_said"] == ["t:1", "t:2", "t:3"]
    r["left_out"] = {"later": [91, 92], "waits_person": [90], "slipped": [95, 96]}
    out = spoken.view_words(r, rows, D, {})              # 64: the week's one name goes, and its count is not said twice
    assert out["say"] == (f"Two overdue. {long}, and {long}. Then four due by December thirty-first, 2027. "
                          "Two more set for later. One more waits on Dana Lee Okafor Smith Jones Brown. And two soft dates have passed.")
    assert out["keys_said"] == ["t:1", "t:2"] and out["next_start"] == 2
    r["left_out"] = {"later": [91, 92], "waits_person": [90], "slipped": [95, 96], "unsized": [97, 98]}
    r.update(next_size={"size": "XS", "count": 2}, said={"window": "by_day", "project": "Evidential Deep Learning", "loose": True}, total=3)
    r["parts"][1]["keys"] = ["t:3"]
    r["keys"] = ["t:1", "t:2", "t:3"]
    out = spoken.view_words(r, rows, D, {})              # then the second overdue name, its count said
    assert out["say"] == (f"I took that as Evidential Deep Learning. Two overdue. {long}. And one more. Then one due by December thirty-first, 2027. "
                          "Two more set for later. One more waits on Dana Lee Okafor Smith Jones Brown. Two have no size yet. "
                          "Two sized extra small would take longer. And two soft dates have passed.")
    assert out["keys_said"] == ["t:1"] and len(out["say"].split()) == 60
    r["said"]["project"] = "Construction Diagram/Doc AI"
    out = spoken.view_words(r, rows, D, {})              # then the set-aside clauses; the head and the first name stay
    assert out["say"] == (f"I took that as Construction Diagram or Doc AI. Two overdue. {long}. And one more. Then one due by December thirty-first, 2027. "
                          "Two have no size yet. Two sized extra small would take longer. And two soft dates have passed.")


def test_the_week_counts_what_it_did_not_name():
    rows = {i: row(i, n, hard=1) for i, n in enumerate(["Alpha", "Bravo", "Charlie", "Delta"], 1)}
    reasons = {"t:1": due_r("2026-11-20", "overdue"), "t:2": due_r("2026-11-21", "overdue"), "t:3": due_r("2026-11-24"), "t:4": due_r("2026-11-25")}
    r = res("due", [1, 2, 3, 4], parts=[{"part": "overdue", "keys": ["t:1", "t:2"]}, {"part": "main", "keys": ["t:3", "t:4"]}],
            reasons=reasons, params={"window": WEEK})
    assert say(r, rows) == "Two overdue. Alpha, and Bravo. Then two due in the next seven days. Charlie, Tuesday. And one more."


def test_window_and_size_words():
    w = lambda key, start, end: spoken.window_words({"key": key, "start": start, "end": end, "starts_today": start == "2026-11-22"}, D)
    assert w("today", "2026-11-22", "2026-11-22") == "today"
    assert w("tomorrow", "2026-11-23", "2026-11-23") == "tomorrow"
    assert w("week", "2026-11-22", "2026-11-29") == "in the next seven days"
    assert w("days_n", "2026-11-22", "2026-12-02") == "in the next ten days"
    assert w("by_day", "2026-11-22", "2026-11-27") == "by Friday"
    assert w("by_day", "2026-11-22", "2026-11-22") == "today"
    assert w("next_week", "2026-11-30", "2026-12-06") == "from Monday the thirtieth to Sunday, December sixth"
    assert w("next_week", "2026-12-07", "2026-12-13") == "from Monday, December seventh to Sunday, December thirteenth"
    assert spoken.window_words({"key": "next_week", "start": "2026-11-26", "end": "2026-11-28"}, date(2026, 11, 18)) == "from Thursday the twenty-sixth to Saturday the twenty-eighth"
    assert w("yesterday", "2026-11-21", "2026-11-21") == "yesterday"
    assert w("back_week", "2026-11-16", "2026-11-22") == "in the last seven days"
    assert w("back_days", "2026-11-20", "2026-11-22") == "in the last three days"
    assert w("on_day", "2026-11-27", "2026-11-27") == "on Friday"
    assert w("on_day", "2026-11-23", "2026-11-23") == "tomorrow"
    assert w("on_day", "2026-12-04", "2026-12-04") == "on December fourth"
    assert w("month", "2026-11-22", "2026-11-30") == "by the end of the month"
    assert spoken.window_words(dates.resolve_window("next week", D), D) == "from Monday the thirtieth to Sunday, December sixth"   # a Window too
    assert spoken.window_words(dates.resolve_window("the next three days", D), D) == "in the next three days"
    assert [spoken.size_words(s) for s in ("XS", "S", "M", "L", "XL")] == ["extra small", "small", "medium", "large", "XL"]
    assert [spoken.minutes_words(n) for n in (1, 10, 45, 60, 70, 90, 120, 150, 200)] == [
        "one minute", "ten minutes", "forty-five minutes", "an hour", "an hour and ten minutes", "an hour and a half", "two hours",
        "two and a half hours", "three hours and twenty minutes"]


def test_the_review_view_has_no_list_words():
    for shape in (None, "pick", "list"):
        with pytest.raises(ValueError):
            spoken.view_words({"view": "review", "keys": ["t:1"], "total": 1}, {}, D, {}, shape=shape)
    with pytest.raises(ValueError):
        spoken.view_words({"view": "nonsense", "keys": [], "total": 0}, {}, D, {})


def test_the_backward_views_say_their_own_window_when_nothing_is_found():
    """Ruling 10c: `freed` with no window looks back seven days and its sentence says so in the window's own words, as
    `added` with no window says "today", the words its head uses."""
    assert T["v_none_freed"] == T["v_none_freed_in"].format(window=T["v_win_back_week"])
    assert spoken.view_words({"view": "added", "params": {}, "keys": [], "total": 0, "left_out": {}}, {}, D, {})["say"] == \
        T["v_none_added"].format(window=T["v_win_today"])


def test_every_new_sentence_is_a_template():
    """Every fixed sentence a view says is in TEMPLATES (the forbidden-words test reads them), none says the two words."""
    vs = {k: v for k, v in T.items() if k.startswith("v_")}
    assert len(vs) >= 90 and not any(spoken.FORBIDDEN.search(v) for v in vs.values())
    for view in views.NAMES:
        if view != "review":
            assert f"v_none_{view}" in T, view


# --- every view over the world, with hostile names ------------------------------------------------------------------

def test_every_view_word_passes_the_spoken_checks(conn, cfg, world):  # noqa: F811
    """Over the world with every task name, waiting-on and counterpart made of hostile text: every view in both shapes,
    and "more" after it, says no id, address, URL, score, markdown or forbidden word, comes back unchanged from
    `review_mcp.speakable`, stays under 60 words, and marks the names and people it said as others' text."""
    from zoneinfo import ZoneInfo
    conn.execute("UPDATE tasks SET name = 'Fix ' || name || ' ' || ?", (DIRTY,))
    conn.execute("UPDATE tasks SET waiting_on = ? WHERE waiting_on IS NOT NULL", (f"{DIRTY} <dana@evil.example.com>",))
    conn.execute("UPDATE tasks SET counterpart = ? WHERE id IN (SELECT id FROM tasks WHERE status = 'open' ORDER BY id LIMIT 6)",
                 (f"{DIRTY} <dana@evil.example.com>",))
    conn.commit()
    words = {"due": {"window": "this week"}, "project": {"project": _projects(cfg)["plain"]}, "fits": {"minutes": 60}, "search": {"q": "fix"},
             "day": {"window": "friday"}}           # moved on purpose (calendar edit and Talk, 2026-11-28): the view `day` needs one day
    said = 0
    for name in views.NAMES:
        if name == "review":
            continue
        r = views.resolve(conn, cfg, name, words.get(name, {}), today=D)
        assert r.problem is None, (name, r.problem)
        within = {"within_ids": [x[0] for x in conn.execute("SELECT id FROM tasks ORDER BY id")]} if name == "quick" else {}   # stage 3: a list it picks from
        result = views.run(conn, cfg, name, r.params, today=D, keep_rows=True, **within)
        for shape in ("pick", "list"):
            for start in (0, 1, 4):
                out = spoken.view_words(result, result["rows"], D, result["names"], start=start, shape=shape, tz=ZoneInfo("America/Los_Angeles"))
                s = out["say"]
                assert s and not FORBID.search(s), (name, shape, FORBID.search(s) and FORBID.search(s).group(0), s)
                assert review_mcp.speakable(s) == s, (name, s)
                assert len(s.split()) <= spoken.MAX_LIST_SAY, (name, s)
                if out["keys_said"]:
                    said += 1
                    assert out["from_others"][:1] == ["names"], (name, out)
                assert set(out["from_others"]) <= {"names", "people", "words"}
                assert ("words" in out["from_others"]) == (name == "search" and "I searched for" in s)
                assert ";" not in s and "“" not in s and not NO_PAUSE.search(s), (name, s)
    assert said > 20


def test_the_day_view_with_events_stays_under_the_caps(conn, cfg, world):  # noqa: F811
    """V2's fix round: `day` with the calendar ON, five long hostile event titles and four tasks that day, in both shapes and
    after "more": under 60 words, no id, address, URL or markdown, unchanged by `speakable`, the titles inside “…” and marked
    `words`, and the events sentence alone under one clip (`clips.MAX_CHARS`); fewer events are named before a task name goes."""
    import copy
    from zoneinfo import ZoneInfo
    from stage4_helpers import mk
    from factotum.aloud import clips
    on = copy.deepcopy(cfg)
    on["sources"]["calendar"]["enabled"] = True
    fri = "2026-11-27"
    for i in range(4):
        mk(conn, 900 + i, name=f"Fix part {i} {DIRTY}", due=fri)
    for i in range(5):
        title = f"{DIRTY} " + " ".join(f"{w}{chr(97 + i)}" for w in ("Considerations", "Interdepartmental", "Reconciliation", "Extraordinarily",
                                                                      "Responsibilities", "Characteristically", "Misunderstandings",
                                                                      "Telecommunications", "Incomprehensibility", "Overgeneralization",
                                                                      "Institutionalization", "Counterrevolutionary"))
        conn.execute("INSERT INTO calendar_events (id, summary, start_at, end_at, all_day, self_status, link, seen_at) VALUES (?, ?, ?, ?, 0, NULL, NULL, 't')",
                     (f"L{i}", title, f"{fri}T{8 + i:02d}:00:00-08:00", f"{fri}T{8 + i:02d}:30:00-08:00"))
    conn.commit()
    r = views.resolve(conn, on, "day", {"window": "friday"}, today=D)
    result = views.run(conn, on, "day", r.params, today=D, keep_rows=True)
    assert len(result["events"]) == 5 and result["total"] >= 4
    for shape in ("pick", "list"):
        for start in (0, 1, 4):
            out = spoken.view_words(result, result["rows"], D, result["names"], start=start, shape=shape, tz=ZoneInfo("America/Los_Angeles"))
            s = out["say"]
            assert s and not FORBID.search(s), (shape, start, FORBID.search(s) and FORBID.search(s).group(0), s)
            assert review_mcp.speakable(s) == s, s
            assert len(s.split()) <= spoken.MAX_LIST_SAY, (shape, start, len(s.split()), s)
            assert ";" not in s and not NO_PAUSE.search(s), s
            assert s.count("“") == s.count("”"), s
            if start == 0:
                events = s.split(". ")[0]
                assert events.startswith("Five events, “") and "more" in events and len(events) < clips.MAX_CHARS, s
                assert "words" in out["from_others"] and out["keys_said"], (shape, out)      # a task name is said too
                assert all(len(q) <= spoken.EVENT_CHARS for q in re.findall(r"“([^“”]*)”", s)), s
            else:
                assert "“" not in s and "event" not in s.lower(), s                          # "more" never says the events


def test_a_person_said_is_marked_and_cleaned():
    rows = {1: row(1, "Get the keys", waiting_on=f"{DIRTY} <dana@evil.example.com>")}
    out = spoken.view_words(res("waiting", [1]), rows, D, {}, shape="pick")
    assert not FORBID.search(out["say"]) and out["from_others"] == ["names", "people"]
    out = spoken.view_words(res("waiting", [3]), {3: row(3, "Get the keys", waiting_on="d@example.org")}, D, {}, shape="pick")
    assert out["say"] == "Get the keys, no date, waiting on someone." and out["from_others"] == ["names"]
    out = spoken.view_words(res("most_important", [], left_out={"waits_person": [1]}), rows, D, {})
    assert out["say"].startswith("Nothing open is ready to work on. One waits on ") and out["from_others"] == ["people"]
    out = spoken.view_words(res("most_important", [], left_out={"waits_person": [2]}), {2: row(2, "x", waiting_on="a@b.org")}, D, {})
    assert out == {"say": "Nothing open is ready to work on. One waits on someone.", "keys_said": [], "next_start": 0, "from_others": []}


# --- fix round 1: by ear ---------------------------------------------------------------------------------------------

def test_no_head_relies_on_a_colon_and_a_day_in_a_name_stays_apart():
    """A voice does not pause at a colon: "Then two due by Friday: Friday review, Friday" ran the window's day into a name."""
    assert not [k for k, v in T.items() if k.startswith("v_") and any(c in v for c in ":;/()[]—–“”")]
    rows = {1: row(1, "Pay rent", hard=1), 2: row(2, "Friday review"), 3: row(3, "Monday standup notes")}
    r = res("due", [1, 2, 3], parts=[{"part": "overdue", "keys": ["t:1"]}, {"part": "main", "keys": ["t:2", "t:3"]}],
            reasons={"t:1": due_r("2026-11-20", "overdue"), "t:2": due_r("2026-11-27"), "t:3": due_r("2026-11-24")},
            params={"window": {"key": "by_day", "start": "2026-11-22", "end": "2026-11-27", "starts_today": True}})
    assert say(r, rows) == "One overdue. Pay rent. Then two due by Friday. Friday review, Friday. And Monday standup notes, Tuesday."
    p = res("project", [1, 2], said={"project": "COMPE 510"}, params={"project": "COMPE 510"})
    assert say(p, rows, shape="list") == "Two open for COMPE 510. Pay rent, and Friday review."


def test_a_name_that_is_only_a_number_is_said_as_a_task():
    rows = {1: row(1, "2"), 2: row(2, "Lab 3"), 3: row(3, "42.5")}
    assert spoken.task_line(rows[1], due_r("2026-11-27"), D, {}) == "The task 2, due Friday."
    assert say(res("top", [2, 1, 3]), rows) == "Three on your Top list. Lab 3, the task 2, and the task 42.5."
    assert say(res("top", [1, 2]), rows) == "Two on your Top list. The task 2, and Lab 3."
    assert spoken.task_line(row(4, "Quiz 5"), due_r("2026-11-27"), D, {}) == "Quiz 5, due Friday."
    frees = {"fact": "no_date", "why": "frees", "why_n": 1, "why_ref": 9}
    assert spoken.task_line(row(4, "Order the parts"), frees, D, {9: "7"}) == "Order the parts, no date. One task waits on it, the task 7."


def test_more_past_the_end_of_a_cut_list_names_nothing_it_cannot_read():
    rows = {i: row(i, f"Item {spoken.count_words(i)}") for i in range(1, 4)}
    r = res("top", [1, 2, 3], total=600)
    assert spoken.view_words(r, rows, D, {}, start=3) == {"say": "There are no more.", "keys_said": [], "next_start": 3, "from_others": []}
    assert say(r, rows, start=2) == "Item three. And five hundred ninety-seven more."


def test_the_problem_words_say_what_a_backward_view_can_do():
    assert spoken.problem_words("added", "past_only") == "I can say what was added today, yesterday, or in the last few days."
    assert spoken.problem_words("freed", "past_only") == "I can say what was freed today, yesterday, or in the last few days."
    assert spoken.problem_words("due", "no_window") == ""


# --- fix round 2: a pick on `due` says its span (Ruling 12); a search's words and count apart, days by full stops (13) ---

DUE_ROWS = {1: row(1, "Renew the parking permit", hard=1), 2: row(2, "Pay the deposit", hard=1), 3: row(3, "Send the consent form"),
            4: row(4, "Book the hall"), 5: row(5, "Call Sam"), 40: row(40, "a", waiting_on="Dana Lee"), 41: row(41, "b", waiting_on="Omar Haddad")}
DUE_REASONS = {"t:1": due_r("2026-11-19", "overdue"), "t:2": due_r("2026-11-20", "overdue"), "t:3": due_r("2026-11-26"),
               "t:4": due_r("2026-11-27"), "t:5": due_r("2026-11-28")}


def due_pick(window, main, over=(), **kw):
    keys = [f"t:{i}" for i in (*over, *main)]
    parts = ([{"part": "overdue", "keys": [f"t:{i}" for i in over]}] if window.get("starts_today") else []) + [{"part": "main", "keys": [f"t:{i}" for i in main]}]
    kw.setdefault("said", {"window": window["key"]})
    r = res("due", [*over, *main], parts=parts, reasons=DUE_REASONS, params={"window": window}, **kw)
    return spoken.view_words(r, DUE_ROWS, D, {}, shape="pick")


WINDOWS = {
    "today": {"key": "today", "start": "2026-11-22", "end": "2026-11-22", "starts_today": True},
    "tomorrow": {"key": "tomorrow", "start": "2026-11-23", "end": "2026-11-23", "starts_today": False},
    "week": WEEK,
    "days_n": {"key": "days_n", "start": "2026-11-22", "end": "2026-12-02", "starts_today": True},
    "next_week": {"key": "next_week", "start": "2026-11-30", "end": "2026-12-06", "starts_today": False},
    "by_day": {"key": "by_day", "start": "2026-11-22", "end": "2026-11-27", "starts_today": True},
    "on_day": {"key": "on_day", "start": "2026-11-27", "end": "2026-11-27", "starts_today": False},
    "month": {"key": "month", "start": "2026-11-22", "end": "2026-11-30", "starts_today": True},
}
WINDOW_WORDS = {"today": "today", "tomorrow": "tomorrow", "week": "in the next seven days", "days_n": "in the next ten days",
                "next_week": "from Monday the thirtieth to Sunday, December sixth", "by_day": "by Friday", "on_day": "on Friday",
                "month": "by the end of the month"}


def test_every_window_key_has_its_pick_words():
    from factotum import dates as Dt
    assert set(WINDOWS) == set(Dt.WINDOW_KEYS)
    for key, w in WINDOWS.items():
        ww = WINDOW_WORDS[key]
        assert spoken.window_words(w, D) == ww, key                         # the list's head and the pick say a window one way
        assert due_pick(w, [3, 4, 5])["say"] == f"Send the consent form, due Thursday. Two more due {ww} after this one.", key
        assert due_pick(w, [3, 4])["say"] == f"Send the consent form, due Thursday. One more due {ww} after this one.", key
        assert due_pick(w, [3])["say"] == f"Send the consent form, due Thursday. That is the only one due {ww}.", key


def test_a_pick_on_due_says_its_span():
    out = due_pick(WEEK, [3, 4, 5], total=17)
    assert out["say"] == "Send the consent form, due Thursday. Sixteen more due in the next seven days after this one."
    assert out["keys_said"] == ["t:3"] and out["next_start"] == 1
    nw = due_pick(WINDOWS["next_week"], [3, 4])
    assert nw["say"] == "Send the consent form, due Thursday. One more due from Monday the thirtieth to Sunday, December sixth after this one."
    left = due_pick(WEEK, [3], left_out={"waits_person": [40, 41], "slipped": [6]})
    assert left["say"] == ("Send the consent form, due Thursday. That is the only one due in the next seven days. Two more wait on someone. "
                           "And one soft date has passed.")
    # a pick on a view with no window is as it was
    assert say(res("top", [3, 4, 5], reasons={"t:3": due_r("2026-11-26")}), DUE_ROWS, shape="pick") == "Send the consent form, due Thursday. Two more after this one."


def test_a_pick_on_due_that_is_overdue_says_the_overdue_first():
    out = due_pick(WEEK, [3, 4, 5], over=[1, 2], left_out={"waits_person": [40, 41]})
    assert out["say"] == ("Two overdue. Renew the parking permit, was due three days ago, firm. Then three due in the next seven days. "
                          "Two more wait on someone.")
    assert out["keys_said"] == ["t:1"] and out["next_start"] == 1 and out["from_others"] == ["names"]
    assert due_pick(WEEK, [3], over=[1])["say"] == ("One overdue. Renew the parking permit, was due three days ago, firm. "
                                                    "Then one due in the next seven days.")
    assert due_pick(WEEK, [], over=[1])["say"] == ("One overdue. Renew the parking permit, was due three days ago, firm. "
                                                   "Nothing is due in the next seven days.")
    assert due_pick(WINDOWS["by_day"], [], over=[1, 2])["say"] == ("Two overdue. Renew the parking permit, was due three days ago, firm. "
                                                                    "Nothing is due by Friday.")
    loose = due_pick(WEEK, [3], over=[1], said={"window": "week", "project": "Caltrans", "loose": True})
    assert loose["say"].startswith("I took that as Caltrans. Two open. One overdue. Renew the parking permit")


def test_a_search_says_its_words_and_its_count_apart():
    rows = {1: row(1, "Alpha"), 2: row(2, "Bravo"), 3: row(3, "Charlie")}
    s = lambda q, ids, **kw: say(res("search", ids, params={"q": q}, said={"q": q}, **kw), rows, shape="list")
    assert s("staged", [1, 2], total=6) == "I searched for staged. Six found. Alpha, and Bravo. And four more."
    assert s("staged", [1]) == "I searched for staged. One found. Alpha."
    assert s("staged", []) == "I searched for staged. Nothing open matches."
    assert s("six", [1, 2]) == "I searched for six. Two found. Alpha, and Bravo."        # never "Two match six."
    assert s("“lab” report?", [1]) == "I searched for lab report. One found. Alpha."       # its own quote marks and end out
    assert s("a; b: c", [1]) == "I searched for a, b, c. One found. Alpha."
    out = spoken.view_words(res("search", [1], params={"q": "staged"}), rows, D, {}, shape="pick")
    assert out["say"] == "Alpha, no date." and out["from_others"] == ["names"]


def test_days_are_separated_by_full_stops():
    rows = {i: row(i, n) for i, n in enumerate(["Alpha", "Bravo", "Charlie", "Delta"], 1)}
    reasons = {f"t:{i}": due_r(f"2026-11-{22 + i}") for i in range(1, 5)}
    d = lambda ids, **kw: say(res("due", ids, reasons=reasons, params={"window": WEEK}, **kw), rows)
    assert d([1]) == "One due in the next seven days. Alpha, tomorrow."
    assert d([1, 2]) == "Two due in the next seven days. Alpha, tomorrow. And Bravo, Tuesday."
    assert d([1, 2, 3]) == "Three due in the next seven days. Alpha, tomorrow. Bravo, Tuesday. And Charlie, Wednesday."
    assert d([1, 2, 3, 4]) == "Four due in the next seven days. Alpha, tomorrow. Bravo, Tuesday. And Charlie, Wednesday. And one more."
    assert d([1, 2, 3, 4], total=40) == "Forty due in the next seven days. Alpha, tomorrow. Bravo, Tuesday. And Charlie, Wednesday. And thirty-seven more."
    three = {1: row(1, "Alpha"), 2: row(2, "the plan"), 3: row(3, "2")}
    assert say(res("due", [1, 2, 3], reasons=reasons, params={"window": WEEK}), three) == \
        "Three due in the next seven days. Alpha, tomorrow. The plan, Tuesday. And the task 2, Wednesday."
    assert say(res("top", [1, 2, 3]), three) == "Three on your Top list. Alpha, the plan, and the task 2."
    named = {1: row(1, "the plan"), 2: row(2, "Buy milk; eggs")}
    assert d([1, 2]) and say(res("due", [1, 2], reasons=reasons, params={"window": WEEK}), named) == \
        "Two due in the next seven days. The plan, tomorrow. And Buy milk, eggs, Tuesday."
    assert spoken.task_line(named[2], due_r("2026-11-24"), D, {}) == "Buy milk, eggs, due Tuesday."
    frees = {"fact": "no_date", "why": "frees", "why_n": 1, "why_ref": 2}
    assert spoken.task_line(row(5, "Order the parts", project="A; B"), frees, D, {2: "Buy milk; eggs"}) == "Order the parts, no date. One task waits on it, Buy milk, eggs."
    assert spoken.why_words(row(5, "x", project="Lab; one"), {"fact": "no_date", "why": "weight"}, D, {}) == "Lab, one counts for more."


# --- fix round 3: a long pick sheds its clauses, then its why, never its span (Ruling 15); tails; colons and dashes ----

LONG_ROWS = {1: row(1, "Write up the extremely long results section", hard=1), 2: row(2, "x"), 3: row(3, "y"),
             90: row(90, "x", waiting_on="Dana Lee Okafor Smith Jones Brown")}
LONG_WHY = {"fact": "due", "fact_day": "2026-12-30", "why": "needed", "why_ref": 9, "why_day": "2026-12-31"}
LONG_NAMES = {9: "Build the very long robot arm assembly thing"}
LOOSE = {"project": "A very long project name with many words", "loose": True}
SPAN = {"key": "next_week", "start": "2026-12-28", "end": "2027-01-04", "starts_today": False}


def long_pick(window, over=(), main=(1, 2, 3, 4, 5), left=None, reasons=None):
    keys = [*over, *main]
    parts = ([{"part": "overdue", "keys": [f"t:{i}" for i in over]}] if over else []) + [{"part": "main", "keys": [f"t:{i}" for i in main]}]
    r = res("due", keys, parts=parts, reasons=reasons or {f"t:{keys[0]}": LONG_WHY}, params={"window": window},
            said={"window": window["key"], **LOOSE}, left_out=left or {"unsized": [7], "slipped": [8]})
    return spoken.view_words(r, LONG_ROWS, D, LONG_NAMES, shape="pick")


def test_a_long_pick_sheds_its_why_but_never_its_span_count_or_lead():
    """The re-review's 65 words: no set-aside clause to shed, so the why goes; the lead, the line, the span and its count stay."""
    out = long_pick(SPAN)
    assert out["say"] == ("I took that as A very long project name with many words. Five open. Write up the extremely long results section, "
                          "due December thirtieth, firm. Four more due from Monday, December twenty-eighth to Monday, January fourth, 2027 "
                          "after this one. One has no size yet. And one soft date has passed.")
    assert len(out["say"].split()) <= spoken.MAX_LIST_SAY
    # the overdue form of the same pick (62 words before): the overdue head, the line, the window's count; the why goes
    month = {"key": "month", "start": "2026-11-22", "end": "2026-11-30", "starts_today": True}
    od = dict(LONG_WHY, fact="overdue", fact_day="2026-11-19")
    out = long_pick(month, over=(1, 2), main=(3, 4, 5), reasons={"t:1": od})
    assert out["say"] == ("I took that as A very long project name with many words. Five open. Two overdue. Write up the extremely long results "
                          "section, was due three days ago, firm. Then three due by the end of the month. One has no size yet. "
                          "And one soft date has passed.")
    assert len(out["say"].split()) <= spoken.MAX_LIST_SAY


def test_a_long_pick_keeps_its_why_when_shedding_the_clauses_is_enough():
    friday = {"key": "by_day", "start": "2026-11-22", "end": "2026-11-27", "starts_today": True}
    out = long_pick(friday, left={"later": [91, 92], "waits_person": [90]})
    assert out["say"] == ("I took that as A very long project name with many words. Five open. Write up the extremely long results section, "
                          "due December thirtieth, firm. It's needed by December thirty-first, for Build the very long robot arm assembly thing. "
                          "Four more due by Friday after this one.")
    short_one = long_pick(friday, left={"later": [91]})                   # under sixty with everything: nothing goes
    assert short_one["say"].endswith("Four more due by Friday after this one. One more set for later.") and "It's needed by" in short_one["say"]


def test_the_worst_pick_that_can_be_built_stays_under_sixty():
    """What bounds a pick once its clauses and its why are gone: the lead (a project of at most eight words), a name of at most
    eight (`short`), the longest date fact (a time and another year), the longest span (next week across a new year, each end
    with its weekday and year), and the clauses a view can leave out that are never shed (`due`: slipped; `fits`: unsized and
    the next size, and `fits` has no span)."""
    worst_name = "Finish the quarterly grant budget spreadsheet for review today"
    rows = {1: row(1, worst_name, hard=1), 2: row(2, worst_name, hard=1)}
    why = {"why": "needed", "why_ref": 9, "why_day": "2027-12-31"}
    names = {9: "Build the very long robot arm assembly thing again"}
    far = {"key": "next_week", "start": "2027-01-02", "end": "2027-01-08", "starts_today": False}
    today = date(2026, 12, 25)
    lead = {"project": "Construction Diagram/Doc AI is a long project name", "loose": True}
    for over in ((), (1,)):
        main = tuple(range(2, 44))
        keys = [*over, *main]
        fact = {"fact": "overdue", "fact_day": "2025-12-23T23:30"} if over else {"fact": "due", "fact_day": "2027-01-03T23:30"}
        parts = ([{"part": "overdue", "keys": [f"t:{i}" for i in over]}] if over else []) + [{"part": "main", "keys": [f"t:{i}" for i in main]}]
        r = res("due", keys, parts=parts, reasons={f"t:{keys[0]}": {**fact, **why}}, params={"window": far}, said={"window": "next_week", **lead},
                left_out={"later": [91, 92], "waits_person": [93], "waits_task": [94], "slipped": list(range(100, 142))})
        out = spoken.view_words(r, {**rows, 93: row(93, "x", waiting_on="Bartholomew Montgomery Smithers")}, today, names, shape="pick")
        assert len(out["say"].split()) <= spoken.MAX_LIST_SAY, (len(out["say"].split()), out["say"])
        assert "after this one" in out["say"] or "Then forty-two due" in out["say"]
        assert out["say"].startswith("I took that as") and "January eighth, 2027" in out["say"]
    f = res("fits", list(range(1, 44)), reasons={"t:1": {"fact": "overdue", "fact_day": "2025-12-23T23:30", **why}}, params={"minutes": 90},
            said={"minutes": 90, **lead}, left_out={"later": [91, 92], "waits_person": [93], "unsized": list(range(100, 160))},
            next_size={"size": "XS", "count": 42})
    out = spoken.view_words(f, {1: row(1, worst_name, hard=1, effort="XS")}, today, names, shape="pick")
    assert len(out["say"].split()) <= spoken.MAX_LIST_SAY, (len(out["say"].split()), out["say"])


def test_a_pick_on_a_view_that_is_not_due_says_no_due_span():
    rows = {1: row(1, "Alpha"), 2: row(2, "Bravo"), 3: row(3, "Charlie")}
    for view in ("added", "freed"):
        r = res(view, [1, 2, 3], params={"window": BACK_WEEK}, said={"window": "back_week"})
        assert spoken.view_words(r, rows, D, {}, shape="pick")["say"] == "Alpha, no date. Two more after this one.", view
    r = res("top", [1, 2, 3], params={"window": WEEK})
    assert spoken.view_words(r, rows, D, {}, shape="pick")["say"] == "Alpha, no date. Two more after this one."


def test_a_days_list_whose_names_carry_no_day_is_a_comma_list():
    plain = {1: row(1, "Alpha"), 2: row(2, "Bravo"), 3: row(3, "Charlie")}
    assert say(res("freed", [1, 2, 3]), plain) == "Three free now. Alpha, Bravo, and Charlie."
    mixed = {**plain, 2: row(2, "Bravo", rel={"freed_at": "2026-11-22T18:00:00+00:00"})}
    assert say(res("freed", [1, 2, 3]), mixed) == "Three free now. Alpha. Bravo, free since today. And Charlie."
    assert say(res("freed", [1, 2]), plain, start=0) == "Two free now. Alpha, and Bravo."
    assert say(res("slipped", [1, 2, 3]), plain, start=1) == "Bravo, and Charlie."


def test_a_colon_or_a_dash_in_a_name_is_said_as_a_comma():
    nd = {"fact": "no_date", "why": None}
    for name, said in (("Plan Q4 — v2", "Plan Q4, v2"), ("Plan Q4 - v2", "Plan Q4, v2"), ("Plan Q4–v2", "Plan Q4, v2"),
                       ("Review: draft", "Review, draft"), ("Book the 10:30 room", "Book the 10:30 room"), ("Plan follow-up", "Plan follow up"),
                       ("Draft — ", "Draft"), (": Read", "Read")):
        assert spoken.task_line(row(1, name), nd, D, {}) == f"{said}, no date.", name
    assert spoken.why_words(row(1, "x", project="Lab: core"), {"fact": "no_date", "why": "weight"}, D, {}) == "Lab, core counts for more."
    frees = {"fact": "no_date", "why": "frees", "why_n": 1, "why_ref": 2}
    assert spoken.why_words(row(1, "x"), frees, D, {2: "Review: draft — final"}) == "One task waits on it, Review, draft, final."
    rows = {1: row(1, "Alpha")}
    q = lambda w: say(res("search", [1], params={"q": w}), rows, shape="list")
    assert q("plan — v2: draft") == "I searched for plan, v2, draft. One found. Alpha."
    assert q("— plan") == "I searched for plan. One found. Alpha."              # no comma said first
    assert q("plan — : v2") == "I searched for plan, v2. One found. Alpha."        # two marks together are one pause
    assert q("follow-up") == "I searched for follow up. One found. Alpha." or q("follow-up") == "I searched for follow-up. One found. Alpha."
    p = res("project", [1], said={"project": "Lab: core"}, params={"project": "Lab: core"})
    assert say(p, rows, shape="list") == "One open for Lab, core. Alpha."
    # Review's spoken card is untouched: `short` still says a colon in a name as it did
    assert spoken.short("Review: draft") == "Review: draft"


def test_a_pick_of_sixty_words_is_kept_whole_and_one_of_sixty_one_sheds():
    """Task 6 minor 1: the cap is at most sixty words (`<= MAX_LIST_SAY`). A pick of exactly sixty keeps its why and both
    set-aside clauses; one more word in a person's name makes it sixty-one, and the clauses go (then it is short enough)."""
    friday = {"key": "by_day", "start": "2026-11-22", "end": "2026-11-27", "starts_today": True}

    def pick(who):
        rows = {**LONG_ROWS, 1: row(1, "Write up the extremely long results section now", hard=1), 90: row(90, "x", waiting_on=who)}
        r = res("due", [1, 2, 3, 4, 5], reasons={"t:1": LONG_WHY}, params={"window": friday}, said={"window": "by_day", **LOOSE},
                left_out={"later": [91], "waits_person": [90]})
        return spoken.view_words(r, rows, D, LONG_NAMES, shape="pick")["say"]
    sixty = pick("Dana Lee Okafor")
    assert spoken.MAX_LIST_SAY == 60 and len(sixty.split()) == 60
    assert sixty.endswith("Four more due by Friday after this one. One more set for later. One more waits on Dana Lee Okafor.")
    assert "It's needed by December thirty-first" in sixty
    shed = pick("Dana Lee Okafor Smith")
    assert shed.endswith("Four more due by Friday after this one.") and "It's needed by" in shed and len(shed.split()) == 48


def test_a_project_name_cut_at_its_eighth_word_leaves_no_comma_before_the_full_stop():
    """Task 6 minor 2: `_project_words` cuts a name at NAME_WORDS and takes off a comma left at the cut."""
    long = "Alpha Beta Gamma Delta Epsilon Zeta Eta Theta, Iota Kappa"
    assert spoken._project_words(long) == "Alpha Beta Gamma Delta Epsilon Zeta Eta Theta"
    r = res("all_open", [1], said={"project": long})
    assert spoken.view_words(r, {1: row(1, "Alpha")}, D, {}, shape="list")["say"].startswith(
        "One open for Alpha Beta Gamma Delta Epsilon Zeta Eta Theta. ")


def test_a_goal_date_long_past_is_said_in_the_past():
    """Stage 2B, Task 3: a goal whose date has passed is said "It was needed by …"; a date today or ahead keeps today's
    sentence. View words only: Review's card never says a why (tests/test_spoken.py)."""
    t = row(5, "Draft the plan")
    names = {12: "Book the room"}
    w = lambda day: spoken.why_words(t, {"fact": "no_date", "why": "needed", "why_n": None, "why_ref": 12, "why_day": day}, D, names)  # noqa: E731
    assert T["v_w_needed_past"] == "It was needed by {day}, for {name}."
    assert w("2026-10-04") == "It was needed by October fourth, for Book the room."             # 49 days before D
    assert w("2026-11-21") == "It was needed by yesterday, for Book the room."
    assert w("2026-11-21T09:30") == "It was needed by yesterday, for Book the room."
    assert w("2026-11-22") == "It's needed by today, for Book the room."
    assert w("2026-11-23") == "It's needed by tomorrow, for Book the room."
    assert w("2027-01-05") == "It's needed by January fifth, 2027, for Book the room."
    for s in (w("2026-10-04"), w("2026-11-21")):
        assert review_mcp.speakable(s) == s and not FORBID.search(s) and not spoken.FORBIDDEN.search(s)


def test_a_goals_date_is_the_owners_day_on_the_boundary():
    """Fix round 1, M2: the day said for "needed by", and whether it has passed, is the OWNER's day of the goal's due
    (`definitions.due_day`), never the written date: a goal due 2026-11-24 at 23:30 at -08:00 falls on 2026-11-25 for an
    owner on UTC, so on 2026-11-25 it is "needed by today", not "was needed by yesterday". Through the real path
    (`relations.annotate` with the config, `definitions.reason`) and with a raw due handed to `reason` as it is."""
    from factotum import definitions as Df, relations
    from factotum.db import connect, init_db, now_iso
    from stage4_helpers import mk
    cfg, today = {"owner": {"timezone": "UTC"}}, date(2026, 11, 25)
    c = connect(":memory:")
    init_db(c)
    mk(c, 1, name="Goal thing", hard=1, due="2026-11-24T23:30:00-08:00")
    mk(c, 2, name="Step one")
    c.execute("INSERT INTO relations (src, dst, kind, source, created_at) VALUES (2, 1, 'part_of', 'ui', ?)", (now_iso(),))
    c.commit()
    t = next(x for x in relations.annotate(c, [dict(r) for r in c.execute("SELECT * FROM tasks")], cfg) if x["id"] == 2)
    r = Df.reason(t, today, cfg, None)
    assert r["why"] == "needed" and r["why_day"] == "2026-11-25"
    assert spoken.why_words(t, r, today, {1: "Goal thing"}) == "It's needed by today, for Goal thing."
    raw = dict(t, rel=dict(t["rel"], needed_by="2026-11-24T23:30:00-08:00"))
    r2 = Df.reason(raw, today, cfg, None)
    assert r2["why_day"] == "2026-11-25" and spoken.why_words(raw, r2, today, {1: "Goal thing"}) == "It's needed by today, for Goal thing."
    c.close()
