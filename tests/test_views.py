"""The named views (stage 0 of the assistant, Task 5): `views.resolve` (the words a person said → a view's parameters),
`views.run` (the ordered keys, a reason per key, what was left out and counted) and `views.still` (a stored list read
now). Python answers them one way, over the tray as applied, reading only. Where a view and a group of the screen are
the same question (`overdue` and Overdue, `added` and Recently added, `top` and the Top list, `later` and Today's
Later-only list) the two are compared on the world. No test reads the wall clock: the day is the fixed D, and project
and person names come from the tests' fixture config or are made up here."""
import copy
from datetime import datetime, timedelta

import pytest

from factotum import batches, config as C, definitions, relations, reminders, review_queue, tray, views
from factotum.db import connect, upsert_task
from screen_helpers import D, _projects, world  # noqa: F401  (pytest fixture)


def _iso(n: int) -> str:
    return (D + timedelta(days=n)).isoformat()


def P(cfg) -> dict:
    return _projects(cfg)


def mk(conn, cfg, name: str, **kw) -> int:
    row = dict(name=name, project=P(cfg)["plain"], status="open", hard=0, mentions=1, created_at="2026-10-01T08:00:00+00:00",
               edited_at="2026-10-01T08:00:00+00:00", last_mention_at="2026-11-20")
    row.update(kw)
    return upsert_task(conn, row)


def ids_of(keys) -> list[int]:
    return [int(k[2:]) for k in keys]


def run(conn, cfg, name, params=None, **kw):
    kw.setdefault("today", D)
    return views.run(conn, cfg, name, params or {}, **kw)


@pytest.fixture
def owners_day(monkeypatch):
    monkeypatch.setattr(reminders, "local_now", lambda c: datetime(D.year, D.month, D.day, 9, 0))


def project_names(cfg) -> list[str]:
    return [p["name"] for p in C.get(cfg, "taxonomy.projects", [])]


# --- resolve ------------------------------------------------------------------------------------------------------

def test_resolve_projects(conn, cfg):
    names = project_names(cfg)
    assert {"DiCE Lab", "Caltrans", "BDA M.S.", "BDA 696"} <= set(names), "the names below are the fixture config's"
    r = views.resolve(conn, cfg, "project", {"project": "dice lab"})
    assert (r.params["project"], r.said, r.problem) == ("DiCE Lab", {"project": "DiCE Lab", "loose": False}, None)    # exact, case-insensitive
    r = views.resolve(conn, cfg, "project", {"project": "caltran"})
    assert (r.params["project"], r.said["loose"]) == ("Caltrans", True)
    r = views.resolve(conn, cfg, "project", {"project": "bda"})
    assert (r.problem, r.candidates, r.params) == ("which_project", ["BDA M.S.", "BDA 696"], {})
    assert views.resolve(conn, cfg, "project", {"project": "quantum"}).problem == "no_project"
    assert views.resolve(conn, cfg, "project", {}).problem == "no_project"
    assert views.resolve(conn, cfg, "project", {"project": "  "}).problem == "no_project"
    assert views.resolve(conn, cfg, "project", {"project": "bda m.s."}).params["project"] == "BDA M.S."          # dots as spaces, whole
    c = copy.deepcopy(cfg)
    next(p for p in c["taxonomy"]["projects"] if p["name"] == "DiCE Lab")["heard_as"] = ["dyce"]
    r = views.resolve(conn, c, "project", {"project": "Dyce"})
    assert (r.params["project"], r.said["loose"]) == ("DiCE Lab", False)
    assert views.resolve(conn, cfg, "project", {"project": "Dyce"}).problem == "no_project"          # not without the alias
    r = views.resolve(conn, c, "project", {"project": "dyce lab"})          # each heard word close to a word of the name or an alias
    assert (r.params["project"], r.said["loose"]) == ("DiCE Lab", True)
    assert views.resolve(conn, cfg, "project", {"project": "caltrxnz"}).problem == "no_project"          # closeness 0.75: not close enough
    # a loose match needs every heard word close to a word of ONE name or alias
    r = views.resolve(conn, cfg, "project", {"project": "caltran lab"})
    assert r.problem == "no_project"
    # a project is optional for most_important, and understood when given
    r = views.resolve(conn, cfg, "most_important", {})
    assert (r.params, r.problem) == ({}, None)
    assert views.resolve(conn, cfg, "most_important", {"project": "dice lab"}).params == {"project": "DiCE Lab"}
    assert views.resolve(conn, cfg, "ready", {"project": "quantum"}).problem == "no_project"


def test_resolve_minutes_windows_and_names(conn, cfg, owners_day):
    m = lambda w: views.resolve(conn, cfg, "fits", {"minutes": w})          # noqa: E731
    assert m("ten").params == {"minutes": 10} and m("ten").said == {"minutes": 10}
    assert m("an hour").params["minutes"] == 60
    assert m("half an hour").params["minutes"] == 30
    assert m("two hours").params["minutes"] == 120
    assert m("forty-five").params["minutes"] == 45
    assert m("twenty").params["minutes"] == 20
    assert m("ninety").params["minutes"] == 90
    assert m("15").params["minutes"] == 15
    assert m(25).params["minutes"] == 25
    assert m("ten minutes").params["minutes"] == 10
    assert m("480").params["minutes"] == 480 and m(1).params["minutes"] == 1
    for bad in ("0", "500", "481", "lots", 0, 481, True, "-5", "twenty one", "", "5.5", None):
        assert m(bad).problem == "no_minutes", bad
    assert views.resolve(conn, cfg, "fits", {}).problem == "no_minutes"
    r = views.resolve(conn, cfg, "due", {"window": "this week"})
    assert r.params["window"] == {"key": "week", "start": _iso(0), "end": _iso(7), "starts_today": True} and r.said == {"window": "week"}
    assert views.resolve(conn, cfg, "due", {"window": "next week"}).params["window"]["key"] == "next_week"
    assert views.resolve(conn, cfg, "due", {"window": "whenever"}).problem == "no_window"
    assert views.resolve(conn, cfg, "due", {}).problem == "no_window"
    assert views.resolve(conn, cfg, "due", {"window": "this week"}, today=D + timedelta(days=1)).params["window"]["start"] == _iso(1)
    r = views.resolve(conn, cfg, "added", {})
    assert r.params["window"] == {"key": "today", "start": _iso(0), "end": _iso(0), "starts_today": True}
    assert views.resolve(conn, cfg, "added", {"window": "whenever"}).problem == "no_window"
    r = views.resolve(conn, cfg, "nonsense", {})
    assert (r.name, r.problem) == ("nonsense", "unknown_view")
    assert views.resolve(conn, cfg, "search", {}).problem == "no_words"
    assert views.resolve(conn, cfg, "search", {"q": "   "}).problem == "no_words"
    assert views.resolve(conn, cfg, "search", {"q": " the  recorder "}).params == {"q": "the recorder"}
    # a view reads only what it needs or takes
    assert views.resolve(conn, cfg, "overdue", {"window": "whenever", "minutes": "lots"}) == views.Resolved("overdue", {}, {}, None, None)
    # moved on purpose (calendar edit and Talk, 2026-11-28): the view `day` (18 became 19)
    assert set(views.NAMES) == set(views.VIEWS) and len(views.NAMES) == 19          # the plan by voice added `planned`
    # moved on purpose (calendar edit and Talk, 2026-11-28): a window in the calendar's screen words has three problems of its own
    assert set(views.PROBLEMS) == {"unknown_view", "no_window", "no_project", "which_project", "no_person", "which_person", "no_minutes", "no_words",
                                   "past_only", "no_list", "no_screen", "no_screen_day", "day_passed"}


def test_resolve_people_never_by_address(conn, cfg):
    mk(conn, cfg, "Address only", counterpart="dana@x.org")
    assert views.resolve(conn, cfg, "owed", {"person": "dana"}).problem == "no_person"
    assert views.resolve(conn, cfg, "owed", {"person": "dana@x.org"}).problem == "no_person"
    mk(conn, cfg, "Named", counterpart="Dana Lee <d@x.org>")
    r = views.resolve(conn, cfg, "owed", {"person": "dana"})
    assert (r.params, r.said, r.problem) == ({"person": "Dana Lee"}, {"person": "Dana Lee", "loose": True}, None)
    r = views.resolve(conn, cfg, "waiting", {"person": "dana lee"})
    assert (r.params, r.said["loose"]) == ({"person": "Dana Lee"}, False)
    mk(conn, cfg, "Another", waiting_on="Dana Moss")
    r = views.resolve(conn, cfg, "waiting", {"person": "dana"})
    assert (r.problem, r.candidates) == ("which_person", ["Dana Lee", "Dana Moss"])
    assert views.resolve(conn, cfg, "waiting", {"person": "Quentin"}).problem == "no_person"
    mk(conn, cfg, "Closed one", counterpart="Ola Brandt", status="done")
    assert views.resolve(conn, cfg, "owed", {"person": "ola"}).problem == "no_person"          # open rows only
    assert views.resolve(conn, cfg, "owed", {}).problem is None


# --- run: the world -----------------------------------------------------------------------------------------------

def test_most_important_is_top_then_score_and_counts_what_it_leaves_out(conn, cfg, world):
    r = run(conn, cfg, "most_important")
    k = ids_of(r["keys"])
    assert k[:3] == [world["top_undated"], world["firm_old_top"], world["staged_pin"]]          # Top 1, Top 2, a staged pin (99)
    assert set(r["left_out"]["later"]) == {world["later_today"], world["staged_later"]}
    assert r["left_out"]["waits_person"] == [world["firm_tomorrow_waiting"]]
    assert set(r["left_out"]["waits_task"]) == {world["waiting_child"], world["firm_needed"], world["firm_waiting_child"], world["staged_link_a"]}
    assert set(r["left_out"]["staged"]) == {world["staged_done"], world["staged_drop"], world["staged_merge"]}
    left = {i for v in r["left_out"].values() for i in v}
    assert not left & set(k)
    assert world["closed_done"] not in k
    rows = run(conn, cfg, "all_open", keep_rows=True)["rows"]
    rest = [rows[i] for i in k[3:]]
    assert [x["id"] for x in rest] == [x["id"] for x in sorted(rest, key=definitions.orders(cfg)["important"])]
    assert all(rest[n]["score"] >= rest[n + 1]["score"] for n in range(len(rest) - 1))
    assert r["parts"] == [{"part": "main", "keys": r["keys"]}] and r["total"] == len(k) and r["cut"] == 0
    assert r["view"] == "most_important" and r["today"] == D.isoformat() and r["tray_rev"] == tray.rev(conn) and r["next_size"] is None
    assert r["reasons"][f"t:{world['top_undated']}"]["why"] == "top" and r["reasons"][f"t:{world['top_undated']}"]["why_n"] == 1
    assert r["reasons"][f"t:{world['staged_pin']}"]["why_n"] == 3
    assert r["reasons"][f"t:{world['firm_old_top']}"] == definitions.reason(rows[world["firm_old_top"]], D, cfg, 2)
    # ready is the same question in another shape
    assert run(conn, cfg, "ready")["keys"] == r["keys"] and views.VIEWS["ready"]["shape"] == "list" and views.VIEWS["most_important"]["shape"] == "pick"


def test_a_project_narrows_the_offered_views(conn, cfg, world):
    p = P(cfg)
    for name in ("most_important", "ready", "project", "all_open"):
        r = run(conn, cfg, name, {"project": p["heavy"]}, keep_rows=True)
        assert r["keys"] and all(r["rows"][i]["project"] == p["heavy"] for i in ids_of(r["keys"])), name
        assert world["soft_today_heavy"] in ids_of(r["keys"])
    r = run(conn, cfg, "project", {"project": p["other"]})
    assert ids_of(r["keys"]) == [world["staged_edit"]]          # a staged project edit moves the task into its project
    assert run(conn, cfg, "project", {"project": p["plain"]})["left_out"]["waits_person"] == [world["firm_tomorrow_waiting"]]


def test_all_open_leaves_nothing_out(conn, cfg, world):
    r = run(conn, cfg, "all_open")
    sl = views.screen_lists(conn, cfg, today=D)
    assert set(ids_of(r["keys"])) == {i for g in sl["timeline"]["all"] for i in g["ids"]}
    assert len(r["keys"]) == sl["open"]
    assert set(r["left_out"]) == {"staged"}
    assert world["later_today"] in ids_of(r["keys"]) and world["firm_tomorrow_waiting"] in ids_of(r["keys"])


def test_overdue_is_firm_and_counts_slipped(conn, cfg):
    a, b = mk(conn, cfg, "Soft past", due=_iso(-1)), mk(conn, cfg, "Soft older", due=_iso(-4))
    mk(conn, cfg, "Soft past but later", due=_iso(-2), snoozed_until=_iso(2))
    mk(conn, cfg, "Soft today", due=_iso(0))
    r = run(conn, cfg, "overdue")
    assert (r["keys"], r["total"], r["cut"], r["parts"]) == ([], 0, 0, [{"part": "main", "keys": []}])
    assert r["left_out"] == {"slipped": [a, b]}          # due newest first; the Later one is not counted as slipped
    f = mk(conn, cfg, "Firm past", due=_iso(-1), hard=1)
    r = run(conn, cfg, "overdue")
    assert ids_of(r["keys"]) == [f] and r["left_out"]["slipped"] == [a, b] and r["reasons"][f"t:{f}"]["fact"] == "overdue"


def test_a_firm_overdue_task_waiting_on_someone_is_counted_not_offered(conn, cfg):
    w = mk(conn, cfg, "Firm and waiting", due=_iso(-2), hard=1, waiting_on="Ines Varga")
    old = mk(conn, cfg, "Firm and waiting the old way", due=_iso(-3), hard=1, legacy_status="Waiting")
    lt = mk(conn, cfg, "Firm and set aside", due=_iso(-3), hard=1, snoozed_until=_iso(1))
    goal = mk(conn, cfg, "Something first", due=_iso(3))
    t = mk(conn, cfg, "Firm and waiting on a task", due=_iso(-1), hard=1)
    relations.add(conn, t, goal, "waits_on", None, "ui", None, at="2026-11-15T08:00:00+00:00")
    conn.commit()
    for name, params in (("overdue", {}), ("most_important", {}), ("due", {"window": {"key": "week", "start": _iso(0), "end": _iso(7), "starts_today": True}})):
        r = run(conn, cfg, name, params)
        assert not {w, old, lt, t} & set(ids_of(r["keys"])), name
        assert set(r["left_out"]["waits_person"]) == {w, old}, name
        assert r["left_out"]["later"] == [lt] and r["left_out"]["waits_task"] == [t], name
    sl = views.screen_lists(conn, cfg, today=D)
    assert w in sl["today"]["all"][0]["ids"]          # the screen keeps it in Overdue


def test_due_this_week_says_overdue_first(conn, cfg, world):
    week = views.resolve(conn, cfg, "due", {"window": "this week"}).params
    r = run(conn, cfg, "due", week)
    od = [world["firm_old_top"], world["firm_yesterday"], world["reminded_overdue"]]
    rows = run(conn, cfg, "all_open", keep_rows=True)["rows"]
    od_sorted = [i for i in sorted(od, key=lambda i: definitions.group_order("urgent", cfg)(rows[i]))]
    main = [world[c] for c in ("soft_today_heavy", "firm_today_at_five", "reminded_today", "soft_tomorrow", "staged_pin",
                               "freed", "merge_target", "soft_day3", "staged_link_b", "staged_edit", "puller", "waiting_parent", "soft_day7", "staged_date")]
    main_sorted = sorted(main, key=lambda i: definitions.orders(cfg)["due"](rows[i]))
    assert [p["part"] for p in r["parts"]] == ["overdue", "main"]
    assert ids_of(r["parts"][0]["keys"]) == od_sorted and od_sorted[0] == world["firm_old_top"]
    assert ids_of(r["parts"][1]["keys"]) == main_sorted
    assert r["keys"] == r["parts"][0]["keys"] + r["parts"][1]["keys"] and r["total"] == len(od) + len(main)
    assert r["left_out"]["slipped"] == [world["soft_yesterday"]]
    assert set(r["left_out"]["later"]) == {world["later_today"], world["staged_later"]}
    assert r["left_out"]["waits_person"] == [world["firm_tomorrow_waiting"]]
    assert set(r["left_out"]["waits_task"]) == {world["firm_needed"], world["waiting_child"], world["firm_waiting_child"], world["staged_link_a"]}
    assert set(r["left_out"]["staged"]) == {world["staged_done"], world["staged_drop"], world["staged_merge"]}
    assert world["soft_day8"] not in ids_of(r["keys"]) and world["soft_day7"] in ids_of(r["keys"])          # days 0 to 7, both ends
    nw = run(conn, cfg, "due", views.resolve(conn, cfg, "due", {"window": "next week"}).params)
    assert [p["part"] for p in nw["parts"]] == ["main"] and ids_of(nw["keys"]) == [world["soft_day8"], world["soft_day14"]]
    assert "slipped" not in nw["left_out"] and world["soft_day15"] not in ids_of(nw["keys"])
    stored = {"window": {"key": "week", "start": _iso(-1), "end": _iso(7), "starts_today": True}}          # a list made yesterday, run today
    r2 = run(conn, cfg, "due", stored)
    assert ids_of(r2["parts"][0]["keys"]) == od_sorted and not set(od) & set(ids_of(r2["parts"][1]["keys"]))
    assert world["soft_yesterday"] not in ids_of(r2["keys"]) and r2["left_out"]["slipped"] == [world["soft_yesterday"]]
    tm = run(conn, cfg, "due", views.resolve(conn, cfg, "due", {"window": "tomorrow"}).params)
    assert [p["part"] for p in tm["parts"]] == ["main"] and world["soft_tomorrow"] in ids_of(tm["keys"]) and world["soft_today_heavy"] not in ids_of(tm["keys"])
    assert tm["left_out"]["waits_person"] == [world["firm_tomorrow_waiting"]] and tm["left_out"]["waits_task"] == [world["firm_needed"]]
    td = run(conn, cfg, "due", views.resolve(conn, cfg, "due", {"window": "today"}).params)
    assert ids_of(td["parts"][0]["keys"]) == od_sorted and world["soft_tomorrow"] not in ids_of(td["keys"]) and td["left_out"]["slipped"] == [world["soft_yesterday"]]


def test_a_window_reads_the_owners_day_of_a_due(conn, cfg):
    late = mk(conn, cfg, "Late tonight", due=f"{_iso(8)}T06:30:00+00:00")          # 10:30 pm on day 7 where the owner is
    week = {"window": {"key": "week", "start": _iso(0), "end": _iso(7), "starts_today": True}}
    assert ids_of(run(conn, cfg, "due", week)["keys"]) == [late]


def test_fits_ten_minutes_is_xs_and_counts_the_unsized(conn, cfg):
    xs = mk(conn, cfg, "Quick one", effort="XS", due=_iso(1))
    s = mk(conn, cfg, "Small one", effort="S")
    no = mk(conn, cfg, "No size")
    big = mk(conn, cfg, "Large one", effort="L")
    xs_later = mk(conn, cfg, "Quick but later", effort="XS", snoozed_until=_iso(2))
    no_waiting = mk(conn, cfg, "No size and waiting", waiting_on="Ines Varga")
    r = run(conn, cfg, "fits", {"minutes": 10})
    assert ids_of(r["keys"]) == [xs] and r["next_size"] is None
    assert r["left_out"] == {"later": [xs_later], "unsized": [no]}
    assert s not in r["left_out"].get("unsized", []) and big not in r["left_out"]["unsized"] and no_waiting not in r["left_out"]["unsized"]
    r = run(conn, cfg, "fits", {"minutes": 60})
    assert set(ids_of(r["keys"])) == {xs, s}
    r = run(conn, cfg, "fits", {"minutes": 480})
    assert set(ids_of(r["keys"])) == {xs, s} and big not in ids_of(r["keys"])          # L has no minutes: it never fits
    other = P(cfg)["other"]
    xs_other = mk(conn, cfg, "Quick elsewhere", effort="XS", project=other)
    mk(conn, cfg, "No size elsewhere", project=other)
    r = run(conn, cfg, "fits", {"minutes": 10, "project": other})
    assert ids_of(r["keys"]) == [xs_other] and len(r["left_out"]["unsized"]) == 1


def test_fits_with_no_sizes_anywhere(conn, cfg):
    a, b = mk(conn, cfg, "One"), mk(conn, cfg, "Two", due=_iso(1))
    r = run(conn, cfg, "fits", {"minutes": 10})
    assert r["keys"] == [] and r["total"] == 0 and r["next_size"] is None
    assert set(r["left_out"]["unsized"]) == {a, b} and set(r["left_out"]) == {"unsized"}


def test_fits_counts_the_next_size_when_nothing_fits(conn, cfg):
    s1, s2 = mk(conn, cfg, "Small one", effort="S"), mk(conn, cfg, "Small two", effort="S")
    mk(conn, cfg, "Small and later", effort="S", snoozed_until=_iso(3))
    mk(conn, cfg, "Medium", effort="M")
    r = run(conn, cfg, "fits", {"minutes": 10})
    assert r["keys"] == [] and r["next_size"] == {"size": "S", "count": 2}
    r = run(conn, cfg, "fits", {"minutes": 60})
    assert set(ids_of(r["keys"])) == {s1, s2} and r["next_size"] is None          # something fits: no next size
    for t in (s1, s2):
        conn.execute("UPDATE tasks SET effort = 'L' WHERE id = ?", (t,))
    conn.commit()
    assert run(conn, cfg, "fits", {"minutes": 10})["next_size"] is None          # no open S task offered: None, not a count of 0
    r = run(conn, cfg, "fits", {"minutes": 300})
    assert r["keys"] and r["next_size"] is None
    conn.execute("DELETE FROM tasks WHERE effort = 'M'")
    conn.commit()
    assert run(conn, cfg, "fits", {"minutes": 300})["next_size"] == {"size": "L", "count": 2}          # the size after M is L
    c = copy.deepcopy(cfg)
    c["taxonomy"]["efforts"] = ["XS", "S", "M"]
    assert run(conn, c, "fits", {"minutes": 300})["next_size"] is None          # no size after the largest
    p = P(cfg)["other"]
    assert run(conn, cfg, "fits", {"minutes": 300, "project": p})["next_size"] is None


def test_views_read_the_tray_as_applied(conn, cfg, world):
    od = lambda: ids_of(run(conn, cfg, "overdue")["keys"])          # noqa: E731
    week = views.resolve(conn, cfg, "due", {"window": "this week"}).params
    assert world["firm_yesterday"] in od()
    tray.write(conn, [{"put": f"{world['firm_yesterday']}:due",
                       "entry": {"task_id": world["firm_yesterday"], "op": "set", "fields": {"due": _iso(4)}, "label": "due"}}], "page")
    conn.commit()
    assert world["firm_yesterday"] not in od()
    r = run(conn, cfg, "due", week)
    assert world["firm_yesterday"] in ids_of(r["parts"][1]["keys"]) and world["firm_yesterday"] not in ids_of(r["parts"][0]["keys"])
    assert world["staged_done"] in r["left_out"]["staged"] and world["staged_later"] in r["left_out"]["later"]
    assert world["staged_date"] in ids_of(r["keys"])          # undated in the database, D+7 in the tray
    assert world["staged_link_a"] in r["left_out"]["waits_task"]          # a staged link: it waits on an open task
    n = run(conn, cfg, "all_open")["total"]
    tray.write(conn, [{"put": "new:1", "entry": {"task_id": None, "op": "create", "fields": {"name": "A new one", "due": _iso(0)}, "label": "create"}}], "page")
    conn.commit()
    held = {r[0] for r in conn.execute("SELECT id FROM tasks")}
    for name in views.NAMES:
        if name == "review":
            continue
        r = run(conn, cfg, name, _params_for(conn, cfg, name), **_within_for(conn, name))
        assert set(ids_of(r["keys"])) <= held, name
    assert run(conn, cfg, "all_open")["total"] == n
    r = run(conn, cfg, "due", week, entries=[])          # given entries are laid over instead of the tray
    assert r["tray_rev"] is None and world["staged_done"] in ids_of(r["keys"]) and "staged" not in r["left_out"]
    assert world["firm_yesterday"] in ids_of(r["parts"][0]["keys"])


def test_a_view_keeps_at_most_500_keys_and_counts_the_cut(conn, cfg):
    for n in range(600):
        mk(conn, cfg, f"Task number {n}", due=_iso(n % 5))
    for name, params in (("all_open", {}), ("most_important", {}), ("due", {"window": {"key": "week", "start": _iso(0), "end": _iso(7), "starts_today": True}})):
        r = run(conn, cfg, name, params)
        assert (len(r["keys"]), r["total"], r["cut"]) == (500, 600, 100), name
        assert sum(len(p["keys"]) for p in r["parts"]) == 500 and len(r["reasons"]) == 500, name
    r = run(conn, cfg, "search", {"q": "task number"})
    assert (len(r["keys"]), r["total"], r["cut"]) == (500, 600, 100)
    assert views.VIEW_CAP == 500


def test_the_due_view_cuts_its_parts_in_order(conn, cfg, monkeypatch):
    od = [mk(conn, cfg, f"Firm past {n}", due=_iso(-1 - n), hard=1) for n in range(3)]
    soon = [mk(conn, cfg, f"Soon {n}", due=_iso(1)) for n in range(3)]
    monkeypatch.setattr(views, "VIEW_CAP", 4)
    r = run(conn, cfg, "due", {"window": {"key": "week", "start": _iso(0), "end": _iso(7), "starts_today": True}})
    assert [len(p["keys"]) for p in r["parts"]] == [3, 1] and (r["total"], r["cut"]) == (6, 2)
    assert ids_of(r["parts"][1]["keys"]) == soon[:1] and set(ids_of(r["parts"][0]["keys"])) == set(od)
    monkeypatch.setattr(views, "VIEW_CAP", 2)
    r = run(conn, cfg, "due", {"window": {"key": "week", "start": _iso(0), "end": _iso(7), "starts_today": True}})
    assert [len(p["keys"]) for p in r["parts"]] == [2, 0]


def test_the_review_view_is_reviews_own_order(conn, cfg, world):
    conn.execute("INSERT INTO evidence (task_id, kind, ref, label, excerpt, at) VALUES (NULL, 'proposal', ?, 'create: Card', 'r', ?)",
                 ('{"op": "create", "fields": {"name": "A card", "due": "%s"}}' % _iso(1), "2026-11-21T08:00:00+00:00"))
    conn.commit()
    items = review_queue.items(conn, cfg, D)
    want = [e["key"] for e in sorted(items["tasks"] + items["cards"], key=lambda e: review_queue.order_key(e, D, cfg))]
    assert any(k.startswith("s:") for k in want) and any(k.startswith("t:") for k in want)
    r = run(conn, cfg, "review")
    assert r["keys"] == want and r["total"] == len(want) and r["cut"] == 0 and r["left_out"] == {} and r["reasons"] == {}
    assert r["parts"] == [{"part": "main", "keys": want}]
    some = [int(k[2:]) for k in want if k.startswith("t:")][:2]
    assert run(conn, cfg, "review", within_ids=some)["keys"] == [k for k in want if k in {f"t:{i}" for i in some}]


def test_still_reports_closed_merged_and_changed(conn, cfg):
    a, b, c, d, e = (mk(conn, cfg, n) for n in ("Done one", "Merged one", "Kept one", "Undone one", "Earlier one"))
    since = "2026-11-21T00:00:00+00:00"

    def at(res, stamp):
        conn.execute("UPDATE batches SET applied_at = ? WHERE id = ?", (stamp, res["batch_id"]))
        conn.commit()

    at(batches.apply(conn, [{"op": "set", "task_id": e, "fields": {"due": _iso(3)}}], "ui", D), "2026-11-20T10:00:00+00:00")
    at(batches.apply(conn, [{"op": "done", "task_id": a}], "ui", D), "2026-11-21T09:00:00+00:00")
    at(batches.apply(conn, [{"op": "merge", "task_id": b, "fields": {"into": c}}], "ui", D), "2026-11-21T10:00:00+00:00")
    at(batches.apply(conn, [{"op": "set", "task_id": c, "fields": {"due": _iso(2)}}], "ui", D), "2026-11-21T11:00:00+00:00")
    res = batches.apply(conn, [{"op": "set", "task_id": d, "fields": {"effort": "S"}}], "ui", D)
    at(res, "2026-11-21T12:00:00+00:00")
    batches.undo(conn, res["batch_id"])
    s = views.still(conn, cfg, [a, b, c, d, e, 99999], since=since)
    assert s[a]["status"] == "done" and s[a]["name"] == "Done one" and "status" in s[a]["changed"]
    assert s[b]["merged_into"] == c and s[b]["status"] != "open"
    assert s[c] == {"status": "open", "name": "Kept one", "merged_into": None, "changed": ["link", "due"]}          # the merge linked it, then its date
    assert s[d]["changed"] == [] and s[d]["status"] == "open"
    assert s[e]["changed"] == []          # applied before `since`
    assert s[99999] == {"status": None, "name": None, "merged_into": None, "changed": []}
    assert all(v["changed"] == [] for v in views.still(conn, cfg, [a, c], since=None).values())
    assert views.still(conn, cfg, [c], since="2026-11-21T11:00:00+00:00")[c]["changed"] == []          # strictly after
    assert views.still(conn, cfg, [c], since="2026-11-21T10:30:00+00:00")[c]["changed"] == ["due"]
    assert views.still(conn, cfg, [c], since="2026-11-21T02:59:00-08:00")[c]["changed"] == ["due"]          # 10:59 UTC, read as an instant
    assert list(views.still(conn, cfg, [c, a])) == [c, a]


def _params_for(conn, cfg, name) -> dict:
    return {"due": {"window": views.resolve(conn, cfg, "due", {"window": "this week"}, today=D).params["window"]},
            "project": {"project": P(cfg)["plain"]}, "fits": {"minutes": 10}, "search": {"q": "soft"},
            # moved on purpose (calendar edit and Talk, 2026-11-28): the view `day` needs one day
            "day": {"window": views.resolve(conn, cfg, "day", {"window": "friday"}, today=D).params.get("window")}}.get(name, {})


def _within_for(conn, name) -> dict:
    """`quick` (stage 3) picks from a list Python holds: every task here, as its `within_ids`."""
    return {"within_ids": [r[0] for r in conn.execute("SELECT id FROM tasks ORDER BY id")]} if name == "quick" else {}


def test_views_never_write(conn, cfg, world, tmp_path):
    ro = connect(tmp_path / "t.db")
    ro.execute("PRAGMA query_only = 1")
    before = ro.total_changes
    for name in views.NAMES:
        r = views.run(ro, cfg, name, _params_for(ro, cfg, name), today=D, keep_rows=True, **_within_for(ro, name))
        assert isinstance(r["keys"], list), name
        views.resolve(ro, cfg, name, {"project": "dice lab", "person": "dana", "window": "this week", "minutes": "ten", "q": "x"}, today=D)
    views.still(ro, cfg, [world["staged_done"], world["closed_done"]], since="2026-11-01T00:00:00+00:00")
    assert ro.total_changes == before and not ro.in_transaction


def test_s2_switch_moves_the_overdue_view_too(conn, cfg, world, monkeypatch):
    rows = run(conn, cfg, "all_open", keep_rows=True)["rows"]
    for switch in ("important", "due"):
        monkeypatch.setattr(definitions, "URGENT_ORDER", switch)
        r = run(conn, cfg, "overdue")
        k = ids_of(r["keys"])
        assert k == sorted(k, key=lambda i: definitions.orders(cfg)[switch](rows[i])), switch
    monkeypatch.setattr(definitions, "URGENT_ORDER", "due")
    assert ids_of(run(conn, cfg, "overdue")["keys"])[0] == world["firm_old_top"]          # the oldest date first (D-5)
    k = ids_of(run(conn, cfg, "overdue")["keys"])
    assert k == [world["firm_old_top"], world["reminded_overdue"], world["firm_yesterday"]]


def test_the_owners_day_is_the_default(conn, cfg, world, monkeypatch):
    r = views.run(conn, cfg, "due", {"window": {"key": "today", "start": _iso(1), "end": _iso(1), "starts_today": True}})
    assert r["today"] == D.isoformat()
    monkeypatch.setattr(reminders, "local_now", lambda c: datetime(D.year, D.month, D.day, 9, 0) + timedelta(days=1))
    r = views.run(conn, cfg, "overdue", {})
    assert r["today"] == _iso(1) and world["soft_tomorrow"] not in ids_of(r["keys"])
    assert world["soft_today_heavy"] in r["left_out"]["slipped"]          # yesterday's soft date, on the owner's new day


# --- a view and the screen's group that ask the same question are in one order ----------------------------------

def _offered(conn, cfg, ids):
    rows = run(conn, cfg, "all_open", keep_rows=True)["rows"]
    return [i for i in ids if i in rows and definitions.offered(rows[i], D) is None]


@pytest.mark.parametrize("switch", ["important", "due"])
def test_the_overdue_view_is_the_screens_overdue_group(conn, cfg, world, monkeypatch, switch):
    monkeypatch.setattr(definitions, "URGENT_ORDER", switch)
    sl = views.screen_lists(conn, cfg, today=D)
    want = _offered(conn, cfg, sl["today"]["all"][0]["ids"])
    assert sl["today"]["all"][0]["key"] == "today:overdue" and len(want) == 3
    assert ids_of(run(conn, cfg, "overdue")["keys"]) == want
    tl = next(g for g in sl["timeline"]["all"] if g["key"] == "timeline:overdue")
    assert ids_of(run(conn, cfg, "overdue")["keys"]) == _offered(conn, cfg, tl["ids"])


@pytest.mark.parametrize("switch", ["important", "due"])
def test_the_overdue_view_is_the_screens_overdue_group_on_the_edge_world(conn, cfg, monkeypatch, switch):
    from test_screen_parity import _edge_world
    monkeypatch.setattr(reminders, "local_now", lambda c: datetime(D.year, D.month, D.day, 9, 0))
    _edge_world(conn, cfg)
    monkeypatch.setattr(definitions, "URGENT_ORDER", switch)
    sl = views.screen_lists(conn, cfg, today=D, keep_rows=True)
    tl = next(g for g in sl["timeline"]["all"] if g["key"] == "timeline:overdue")["ids"]
    assert len(tl) == 4
    assert ids_of(run(conn, cfg, "overdue")["keys"]) == _offered(conn, cfg, tl)


def test_the_added_view_is_recently_added(conn, cfg, world):
    sl = views.screen_lists(conn, cfg, today=D)
    recent = next(g for g in sl["timeline"]["all"] if g["key"] == "timeline:recent")["ids"]
    every = {"window": {"key": "by_day", "start": "2026-09-01", "end": _iso(0), "starts_today": True}}
    r = run(conn, cfg, "added", every)
    assert ids_of(r["keys"])[:len(recent)] == recent and len(recent) == 30 and r["total"] == sl["open"]
    assert run(conn, cfg, "added", {})["keys"] == []          # nothing was made today in the world
    assert "later" not in r["left_out"] and world["later_today"] in ids_of(r["keys"])


def test_the_added_window_reads_the_owners_day_and_its_ends(conn, cfg):
    a = mk(conn, cfg, "Made late yesterday where the owner is", created_at=f"{_iso(0)}T07:30:00+00:00")
    b = mk(conn, cfg, "Made this morning", created_at=f"{_iso(0)}T17:00:00+00:00")
    c = mk(conn, cfg, "Made tomorrow", created_at=f"{_iso(1)}T17:00:00+00:00")
    d = mk(conn, cfg, "Made the day before", created_at=f"{_iso(-1)}T17:00:00+00:00")
    assert ids_of(run(conn, cfg, "added", {})["keys"]) == [b]
    two = {"window": {"key": "by_day", "start": _iso(-1), "end": _iso(0), "starts_today": False}}
    assert ids_of(run(conn, cfg, "added", two)["keys"]) == [b, a, d]
    assert c not in ids_of(run(conn, cfg, "added", two)["keys"])


def test_the_top_view_is_the_top_list(conn, cfg, world):
    sl = views.screen_lists(conn, cfg, today=D, keep_rows=True)
    r = run(conn, cfg, "top")
    assert ids_of(r["keys"]) == [i for i in sl["top"] if not definitions.is_later(sl["rows"][i], D)]
    assert ids_of(r["keys"]) == [world["top_undated"], world["firm_old_top"], world["staged_pin"]]
    lt = mk(conn, cfg, "Pinned and set aside", top_rank=3, snoozed_until=_iso(2))
    w = mk(conn, cfg, "Pinned and waiting", top_rank=4, waiting_on="Ines Varga")
    conn.commit()
    r = run(conn, cfg, "top")
    assert r["left_out"] == {"later": [lt]}
    assert ids_of(r["keys"]) == [world["top_undated"], world["firm_old_top"], w, world["staged_pin"]]          # waiting on someone: still on Top
    sl = views.screen_lists(conn, cfg, today=D, keep_rows=True)
    assert ids_of(r["keys"]) == [i for i in sl["top"] if not definitions.is_later(sl["rows"][i], D)]


def test_the_top_view_is_the_top_list_on_the_edge_world(conn, cfg, monkeypatch):
    from test_screen_parity import _edge_world
    monkeypatch.setattr(reminders, "local_now", lambda c: datetime(D.year, D.month, D.day, 9, 0))
    w = _edge_world(conn, cfg)
    sl = views.screen_lists(conn, cfg, today=D, keep_rows=True)
    k = ids_of(run(conn, cfg, "top")["keys"])
    assert k == [i for i in sl["top"] if not definitions.is_later(sl["rows"][i], D)]
    assert k[-2:] == [w["pinned_sooner_date"], w["pinned_later_date"]]          # two staged pins (99 each): by due, as the screen


def test_the_later_view_is_todays_later_only_list(conn, cfg, world):
    """`later_only` is a set of ids (sorted by id, no order of its own on the screen), so the two are compared as sets
    over Today's groups, and the view's own order is by the date set aside to."""
    sl = views.screen_lists(conn, cfg, today=D)
    r = run(conn, cfg, "later")
    assert set(sl["today"]["later_only"]["all"]) == set(ids_of(r["keys"])) == {world["later_today"], world["staged_later"]}
    assert ids_of(r["keys"]) == [world["staged_later"], world["later_today"]]          # D+2 before D+3
    assert r["left_out"] == {}
    far = mk(conn, cfg, "Set aside, no date", snoozed_until=_iso(9))
    mk(conn, cfg, "Set aside until today", snoozed_until=_iso(0))          # a date alone of today is no longer aside
    timed = mk(conn, cfg, "Set aside until three today", snoozed_until=f"{_iso(0)}T15:00")
    assert ids_of(run(conn, cfg, "later")["keys"]) == [timed, world["staged_later"], world["later_today"], far]


# --- the other views ------------------------------------------------------------------------------------------------

def test_waiting_owed_slipped_and_freed(conn, cfg):
    w1 = mk(conn, cfg, "Waits on Ines", waiting_on="Ines Varga", waiting_since="2026-11-10")
    w2 = mk(conn, cfg, "Waits on Omar", waiting_on="Omar Haddad <o@x.org>", waiting_since="2026-11-05")
    w3 = mk(conn, cfg, "Waits the old way", legacy_status="Waiting", created_at="2026-11-12T08:00:00+00:00")
    wl = mk(conn, cfg, "Waits but later", waiting_on="Ines Varga", snoozed_until=_iso(2))
    o1 = mk(conn, cfg, "Owed to Omar", counterpart="Omar Haddad")
    o2 = mk(conn, cfg, "Owed to an address", counterpart="x@y.org", top_rank=1)
    ol = mk(conn, cfg, "Owed but later", counterpart="Omar Haddad", snoozed_until=_iso(2))
    r = run(conn, cfg, "waiting")
    assert ids_of(r["keys"]) == [w2, w1, w3] and r["left_out"] == {"later": [wl]}
    r = run(conn, cfg, "waiting", {"person": "Ines Varga"})
    assert ids_of(r["keys"]) == [w1] and r["left_out"] == {"later": [wl]}
    assert ids_of(run(conn, cfg, "waiting", {"person": "Omar Haddad"})["keys"]) == [w2]          # the name, not the address
    r = run(conn, cfg, "owed")
    assert ids_of(r["keys"]) == [o2, o1] and r["left_out"] == {"later": [ol]}
    assert ids_of(run(conn, cfg, "owed", {"person": "Omar Haddad"})["keys"]) == [o1]
    assert run(conn, cfg, "owed")["reasons"][f"t:{o1}"]["why"] == "owed"
    s1, s2 = mk(conn, cfg, "Soft long ago", due=_iso(-9)), mk(conn, cfg, "Soft just passed", due=_iso(-1))
    sl = mk(conn, cfg, "Soft and later", due=_iso(-3), snoozed_until=_iso(1))
    mk(conn, cfg, "Firm passed", due=_iso(-2), hard=1)
    r = run(conn, cfg, "slipped")
    assert ids_of(r["keys"]) == [s2, s1] and r["left_out"] == {"later": [sl]}
    # freed: the task it waited on closed within the last seven days (0 to 6 back), and it waits on nothing open now
    goals = {}
    for n, closed_at in ((0, f"{_iso(0)}T08:00:00+00:00"), (6, f"{_iso(-6)}T20:00:00+00:00"), (7, f"{_iso(-7)}T20:00:00+00:00"), (2, f"{_iso(-2)}T08:00:00+00:00")):
        goals[n] = mk(conn, cfg, f"Closed {n} ago", status="done", completed_at=closed_at)
    f0, f6, f7 = (mk(conn, cfg, f"Freed {n}") for n in (0, 6, 7))
    f2l = mk(conn, cfg, "Freed but later", snoozed_until=_iso(3))
    still_waits = mk(conn, cfg, "Still waits")
    other_open = mk(conn, cfg, "Open still")
    for t, g in ((f0, 0), (f6, 6), (f7, 7), (f2l, 2), (still_waits, 2)):
        relations.add(conn, t, goals[g], "waits_on", None, "ui", None, at="2026-11-10T08:00:00+00:00")
    relations.add(conn, still_waits, other_open, "waits_on", None, "ui", None, at="2026-11-10T08:00:00+00:00")
    conn.commit()
    r = run(conn, cfg, "freed")
    assert ids_of(r["keys"]) == [f0, f6] and r["left_out"] == {"later": [f2l]}


def test_search_is_fuzzy_over_open_tasks_and_follows_the_tray(conn, cfg, world):
    r = run(conn, cfg, "search", {"q": "puler"})          # one slip: fuzzy
    assert ids_of(r["keys"]) == [world["puller"]] and r["view"] == "search"
    r = run(conn, cfg, "search", {"q": "staged"})
    k = ids_of(r["keys"])
    assert world["staged_date"] in k and world["staged_done"] not in k and world["staged_done"] in r["left_out"]["staged"]
    assert world["closed_done"] not in ids_of(run(conn, cfg, "search", {"q": "closed done"})["keys"])
    assert ids_of(run(conn, cfg, "search", {"q": "staged"}, within_ids=[world["staged_date"]])["keys"]) == [world["staged_date"]]


def test_within_ids_keeps_only_those(conn, cfg, world):
    want = [world["firm_yesterday"], world["later_today"], world["soft_tomorrow"], world["staged_done"]]
    r = run(conn, cfg, "most_important", within_ids=want + ["7", True])
    assert set(ids_of(r["keys"])) == {world["firm_yesterday"], world["soft_tomorrow"]}
    r = run(conn, cfg, "most_important", within_ids=[world["staged_pin"]])
    assert r["reasons"][f"t:{world['staged_pin']}"]["why_n"] == 3          # its place on the whole Top list, not in the few kept
    r = run(conn, cfg, "most_important", within_ids=want + ["7", True])
    assert r["left_out"] == {"later": [world["later_today"]], "staged": [world["staged_done"]]}
    assert run(conn, cfg, "most_important", within_ids=[])["keys"] == []


def test_keep_rows_names_every_id_it_mentions(conn, cfg, world):
    r = run(conn, cfg, "due", views.resolve(conn, cfg, "due", {"window": "this week"}, today=D).params, keep_rows=True)
    mentioned = set(ids_of(r["keys"])) | {i for v in r["left_out"].values() for i in v}
    refs = {x["why_ref"] for x in r["reasons"].values() if x.get("why_ref")}
    assert refs and set(r["names"]) == mentioned | refs and set(r["rows"]) == mentioned
    assert r["names"][world["staged_edit"]] == "Staged edit" and r["rows"][world["staged_edit"]]["project"] == P(cfg)["other"]
    assert "rows" not in run(conn, cfg, "due", r["params"]) and "names" not in run(conn, cfg, "due", r["params"])
    assert run(conn, cfg, "review", keep_rows=True)["names"] == {}


def test_run_refuses_a_view_it_cannot_answer(conn, cfg):
    for name, params, problem in (("nonsense", {}, "unknown_view"), ("due", {}, "no_window"), ("project", {}, "no_project"),
                                  ("fits", {}, "no_minutes"), ("fits", {"minutes": 0}, "no_minutes"), ("search", {"q": " "}, "no_words")):
        with pytest.raises(ValueError, match=problem):
            run(conn, cfg, name, params)


def test_an_empty_database_answers_every_view_with_nothing(conn, cfg):
    for name in views.NAMES:
        r = run(conn, cfg, name, _params_for(conn, cfg, name), **_within_for(conn, name))
        assert (r["keys"], r["total"], r["cut"], r["left_out"], r["reasons"]) == ([], 0, 0, {}, {}), name
        assert all(p["keys"] == [] for p in r["parts"]), name


# --- orders and references a world of its own pins ------------------------------------------------------------------

@pytest.mark.parametrize("switch", ["important", "due"])
def test_the_due_views_overdue_part_follows_the_switch(conn, cfg, monkeypatch, switch):
    """On the edge world the pinned overdue task is the newest date, so Top-then-score and date order differ."""
    from test_screen_parity import _edge_world
    monkeypatch.setattr(reminders, "local_now", lambda c: datetime(D.year, D.month, D.day, 9, 0))
    _edge_world(conn, cfg)
    monkeypatch.setattr(definitions, "URGENT_ORDER", switch)
    week = {"window": {"key": "week", "start": _iso(0), "end": _iso(7), "starts_today": True}}
    part = ids_of(run(conn, cfg, "due", week)["parts"][0]["keys"])
    assert part == ids_of(run(conn, cfg, "overdue")["keys"]) and len(part) == 4
    rows = run(conn, cfg, "all_open", keep_rows=True)["rows"]
    assert part == sorted(part, key=lambda i: definitions.orders(cfg)[switch](rows[i]))
    assert part != sorted(part, key=lambda i: definitions.orders(cfg)["due" if switch == "important" else "important"](rows[i]))


def test_fits_and_all_open_are_top_then_score(conn, cfg):
    heavy = P(cfg)["heavy"]
    late_pinned = mk(conn, cfg, "Pinned, due late", effort="XS", due=_iso(9), top_rank=1)
    soon = mk(conn, cfg, "Due soon", effort="XS", due=_iso(1))
    weighty = mk(conn, cfg, "Weighty, no date", effort="XS", project=heavy, mentions=6)
    r = run(conn, cfg, "fits", {"minutes": 10})
    rows = run(conn, cfg, "all_open", keep_rows=True)["rows"]
    assert ids_of(r["keys"])[0] == late_pinned
    assert ids_of(r["keys"]) == sorted([late_pinned, soon, weighty], key=lambda i: definitions.orders(cfg)["important"](rows[i]))
    assert ids_of(r["keys"]) != sorted([late_pinned, soon, weighty], key=lambda i: definitions.orders(cfg)["due"](rows[i]))
    assert ids_of(run(conn, cfg, "all_open")["keys"]) == ids_of(r["keys"])


def test_the_top_view_breaks_equal_ranks_by_due_not_by_score(conn, cfg):
    heavy = P(cfg)["heavy"]
    later_but_weighty = mk(conn, cfg, "Pinned, weighty, due later", top_rank=5, due=_iso(6), project=heavy, mentions=6)
    sooner = mk(conn, cfg, "Pinned, due sooner", top_rank=5, due=_iso(5))
    rows = run(conn, cfg, "all_open", keep_rows=True)["rows"]
    assert rows[later_but_weighty]["score"] > rows[sooner]["score"]
    assert ids_of(run(conn, cfg, "top")["keys"]) == [sooner, later_but_weighty]
    assert ids_of(run(conn, cfg, "top")["keys"]) == views.screen_lists(conn, cfg, today=D)["top"]


def test_a_staged_link_takes_a_task_out_of_freed(conn, cfg):
    done = mk(conn, cfg, "Closed yesterday", status="done", completed_at=f"{_iso(-1)}T08:00:00+00:00")
    freed = mk(conn, cfg, "Free now")
    other = mk(conn, cfg, "Open other")
    relations.add(conn, freed, done, "waits_on", None, "ui", None, at="2026-11-10T08:00:00+00:00")
    conn.commit()
    assert ids_of(run(conn, cfg, "freed")["keys"]) == [freed]
    tray.write(conn, [{"put": f"rel:{freed}:waits_on:{other}", "entry": {"task_id": freed, "op": "link", "fields": {"kind": "waits_on", "other": other}, "label": "link"}}], "page")
    conn.commit()
    assert run(conn, cfg, "freed")["keys"] == []


def test_names_cover_a_task_a_reason_points_to(conn, cfg):
    p, q = P(cfg)["plain"], P(cfg)["other"]
    x = mk(conn, cfg, "Do this first", project=p)
    y = mk(conn, cfg, "Then this, elsewhere", project=q)
    relations.add(conn, y, x, "waits_on", None, "ui", None, at="2026-11-10T08:00:00+00:00")
    conn.commit()
    r = run(conn, cfg, "project", {"project": p}, keep_rows=True)
    assert ids_of(r["keys"]) == [x] and r["reasons"][f"t:{x}"]["why"] == "frees" and r["reasons"][f"t:{x}"]["why_ref"] == y
    assert r["names"] == {x: "Do this first", y: "Then this, elsewhere"} and set(r["rows"]) == {x}


def test_search_takes_close_spellings_beside_exact_ones(conn, cfg):
    a = mk(conn, cfg, "Grant report")
    b = mk(conn, cfg, "Grnat budget")
    assert set(ids_of(run(conn, cfg, "search", {"q": "grant"})["keys"])) == {a, b}


def test_which_project_names_the_first_two_in_config_order(conn, cfg):
    names = project_names(cfg)
    first, second = names.index("BDA M.S."), names.index("BDA 696")
    between = names[first + 1]
    assert first + 1 < second
    c = copy.deepcopy(cfg)
    next(p for p in c["taxonomy"]["projects"] if p["name"] == between)["heard_as"] = ["bda course"]
    r = views.resolve(conn, c, "project", {"project": "bda"})
    assert (r.problem, r.candidates) == ("which_project", ["BDA M.S.", between])
    r = views.resolve(conn, cfg, "project", {"project": "bda m s"})          # the dots of a name are spaces
    assert (r.params["project"], r.said["loose"]) == ("BDA M.S.", False)


def test_a_person_only_on_a_task_the_tray_closes_is_not_heard(conn, cfg):
    t = mk(conn, cfg, "Owed to Ola", counterpart="Ola Brandt")
    assert views.resolve(conn, cfg, "owed", {"person": "ola brandt"}).params == {"person": "Ola Brandt"}
    tray.write(conn, [{"put": str(t), "entry": {"task_id": t, "op": "done", "fields": {}, "label": "done"}}], "page")
    conn.commit()
    assert views.resolve(conn, cfg, "owed", {"person": "ola brandt"}).problem == "no_person"


def test_still_after_a_reopen_and_a_field_changed_twice(conn, cfg):
    a, b = mk(conn, cfg, "Duplicate"), mk(conn, cfg, "Survivor")
    batches.apply(conn, [{"op": "merge", "task_id": a, "fields": {"into": b}}], "ui", D)
    assert views.still(conn, cfg, [a])[a]["merged_into"] == b
    batches.apply(conn, [{"op": "reopen", "task_id": a}], "ui", D)
    assert views.still(conn, cfg, [a])[a] == {"status": "open", "name": "Duplicate", "merged_into": None, "changed": []}
    conn.execute("UPDATE batches SET applied_at = '2026-11-20T00:00:00+00:00'")          # the merge and the reopen: before `since`
    for due in (_iso(2), _iso(3)):
        res = batches.apply(conn, [{"op": "set", "task_id": b, "fields": {"due": due}}], "ui", D)
        conn.execute("UPDATE batches SET applied_at = ? WHERE id = ?", ("2026-11-21T12:00:00+00:00", res["batch_id"]))
    conn.commit()
    assert views.still(conn, cfg, [b], since="2026-11-21T11:00:00+00:00")[b]["changed"] == ["due"]


def test_the_next_size_steps_up_by_minutes_whatever_order_the_config_lists(conn, cfg):
    c = copy.deepcopy(cfg)
    c["taxonomy"]["efforts"] = ["L", "XS", "S", "M"]          # a size with no minutes listed first: it is still the largest
    mk(conn, cfg, "Large", effort="L")
    assert run(conn, c, "fits", {"minutes": 300})["next_size"] == {"size": "L", "count": 1}
    c["taxonomy"]["efforts"] = ["S", "XS", "M", "L"]          # listed out of order: the size after XS is S, not M
    mk(conn, cfg, "Small", effort="S")
    mk(conn, cfg, "Medium", effort="M")
    assert run(conn, c, "fits", {"minutes": 10})["next_size"] == {"size": "S", "count": 1}


# --- fix round 1 ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("said, project", [
    ("the DiCE Lab", "DiCE Lab"), ("for the DiCE Lab", "DiCE Lab"), ("my dice lab", "DiCE Lab"), ("our DiCE Lab", "DiCE Lab"),
    ("the caltrans", "Caltrans"), ("dice labs", "DiCE Lab"), ("Caltrans project", "Caltrans"), ("Caltrans tasks", "Caltrans"),
    ("DiCE Lab!", "DiCE Lab"), ("DiCE Lab?", "DiCE Lab"), ("DiCE Lab,", "DiCE Lab"), ("“DiCE Lab”", "DiCE Lab"),
    ("the DiCE Lab's", "DiCE Lab"), ("DiCE Lab’s stuff", "DiCE Lab"), ("your caltrans work", "Caltrans"), ("BDA MS", "BDA M.S."),
    ("the bda m.s. ones", "BDA M.S."), ("DICE LAB", "DiCE Lab")])
def test_resolve_reads_a_project_as_it_is_said(conn, cfg, said, project):
    assert project in project_names(cfg)
    r = views.resolve(conn, cfg, "project", {"project": said})
    assert (r.problem, r.params.get("project"), r.said.get("loose")) == (None, project, False), said


@pytest.mark.parametrize("said", ["dice lap", "my cal", "quantum lab", "the", "cal", "the work", "labor"])
def test_resolve_does_not_stretch_a_near_miss_into_a_project(conn, cfg, said):
    r = views.resolve(conn, cfg, "project", {"project": said})
    assert r.problem == "no_project" and r.params == {}, said


def test_two_projects_are_asked_about_never_chosen(conn, cfg):
    for said in ("the bda tasks", "my bda", "bda!"):
        r = views.resolve(conn, cfg, "project", {"project": said})
        assert (r.problem, r.candidates, r.params) == ("which_project", ["BDA M.S.", "BDA 696"], {}), said
    c = copy.deepcopy(cfg)          # the same alias on two projects: two exact matches, still a question
    for name in ("DiCE Lab", "Caltrans"):
        next(p for p in c["taxonomy"]["projects"] if p["name"] == name)["heard_as"] = ["field study"]
    r = views.resolve(conn, c, "project", {"project": "the field study"})
    assert (r.problem, r.candidates) == ("which_project", ["DiCE Lab", "Caltrans"])


def test_resolve_reads_a_person_as_it_is_said(conn, cfg):
    mk(conn, cfg, "Owed to Dana", counterpart="Dana Lee <d@x.org>")
    mk(conn, cfg, "Waits on the other Dana", waiting_on="Dana Moss")
    for said in ("the dana lee", "Dana Lee's", "dana lee?", "DANA LEE"):
        r = views.resolve(conn, cfg, "owed", {"person": said})
        assert (r.params, r.said["loose"]) == ({"person": "Dana Lee"}, False), said
    for said in ("dana", "danas", "my dana"):
        r = views.resolve(conn, cfg, "owed", {"person": said})
        assert (r.problem, r.candidates) == ("which_person", ["Dana Lee", "Dana Moss"]), said
    for said in ("dan", "d@x.org", "the"):
        assert views.resolve(conn, cfg, "owed", {"person": said}).problem == "no_person", said
    mk(conn, cfg, "Owed to Al", counterpart="Al Brandt")
    assert views.resolve(conn, cfg, "owed", {"person": "al brandt's"}).params == {"person": "Al Brandt"}
    assert views.resolve(conn, cfg, "owed", {"person": "als brandt"}).problem == "no_person"          # a short word is not made a plural of


def test_the_fullest_reading_decides_a_loose_match(conn, cfg):
    """"fieldd work" is close to one project's alias "field work"; without the trailing "work" it would be close to two."""
    c = copy.deepcopy(cfg)
    next(p for p in c["taxonomy"]["projects"] if p["name"] == "DiCE Lab")["heard_as"] = ["field work"]
    next(p for p in c["taxonomy"]["projects"] if p["name"] == "Caltrans")["heard_as"] = ["field"]
    r = views.resolve(conn, c, "project", {"project": "fieldd work"})
    assert (r.params, r.said["loose"]) == ({"project": "DiCE Lab"}, True)
    r = views.resolve(conn, c, "project", {"project": "fieldd"})
    assert (r.problem, r.candidates) == ("which_project", ["DiCE Lab", "Caltrans"])


@pytest.mark.parametrize("said, n", [("an hour", 60), ("one hour", 60), ("1 hour", 60), ("2 hours", 120), ("two hours", 120),
                                     ("half an hour", 30), ("a half hour", 30), ("half hour", 30), ("an hour and a half", 90),
                                     ("one and a half hours", 90), ("1 hour and a half", 90), ("an hour.", 60), ("10 min", 10),
                                     ("forty five minutes", 45), ("a minute", 1), ("eight hours", 480)])
def test_minutes_read_hours_too(conn, cfg, said, n):
    assert views.resolve(conn, cfg, "fits", {"minutes": said}).params == {"minutes": n}


@pytest.mark.parametrize("said", ["1.5 hours", "-1 hour", "nine hours", "an hour or so", "a while", "hours", "half", "a"])
def test_minutes_refuse_what_they_cannot_read(conn, cfg, said):
    assert views.resolve(conn, cfg, "fits", {"minutes": said}).problem == "no_minutes"


def test_fits_between_two_sizes_offers_only_the_smaller(conn, cfg):
    xs, s = mk(conn, cfg, "Quick", effort="XS"), mk(conn, cfg, "An hour's work", effort="S")
    assert ids_of(run(conn, cfg, "fits", {"minutes": 55})["keys"]) == [xs]
    assert set(ids_of(run(conn, cfg, "fits", {"minutes": 60})["keys"])) == {xs, s}


def test_owed_reads_a_counterpart_that_carries_an_address_and_leaves_out_a_waiting_one(conn, cfg):
    o = mk(conn, cfg, "Owed to Omar", counterpart="Omar Haddad <o@x.org>")
    both = mk(conn, cfg, "Owed to Omar, waiting on Ines", counterpart="Omar Haddad", waiting_on="Ines Varga")
    r = run(conn, cfg, "owed", {"person": "Omar Haddad"})
    assert ids_of(r["keys"]) == [o] and r["left_out"] == {"waits_person": [both]}


def test_freed_reads_the_owners_day_of_the_close(conn, cfg):
    """06:00 UTC on day -6 is the evening of day -7 where the owner is (the fixture's zone): seven days back, not freed."""
    assert C.get(cfg, "owner.timezone") == "America/Los_Angeles"
    edge = mk(conn, cfg, "Closed at the edge", status="done", completed_at=f"{_iso(-6)}T06:00:00+00:00")
    inside = mk(conn, cfg, "Closed inside", status="done", completed_at=f"{_iso(-6)}T09:00:00+00:00")
    a, b = mk(conn, cfg, "Waited on the edge one"), mk(conn, cfg, "Waited on the inside one")
    relations.add(conn, a, edge, "waits_on", None, "ui", None, at="2026-11-10T08:00:00+00:00")
    relations.add(conn, b, inside, "waits_on", None, "ui", None, at="2026-11-10T08:00:00+00:00")
    conn.commit()
    assert ids_of(run(conn, cfg, "freed")["keys"]) == [b]


def test_staged_counts_a_closed_row_the_view_would_have_set_aside(conn, cfg):
    aside = mk(conn, cfg, "Set aside, then staged done", snoozed_until=_iso(3))
    waits = mk(conn, cfg, "Waiting, then staged dropped", waiting_on="Ines Varga")
    listed = mk(conn, cfg, "Listed, then staged done")
    tray.write(conn, [{"put": str(t), "entry": {"task_id": t, "op": op, "fields": {}, "label": op}}
                      for t, op in ((aside, "done"), (waits, "drop"), (listed, "done"))], "page")
    conn.commit()
    r = run(conn, cfg, "most_important")
    assert r["keys"] == [] and r["left_out"] == {"staged": [aside, waits, listed]}


def test_the_overdue_views_slipped_count_is_newest_first(conn, cfg):
    old, new, mid = (mk(conn, cfg, n, due=_iso(d)) for n, d in (("Oldest", -9), ("Newest", -1), ("Middle", -4)))
    assert run(conn, cfg, "overdue")["left_out"]["slipped"] == [new, mid, old]


def test_a_later_task_on_top_keeps_its_place_so_the_top_view_lists_the_other_two_said_second_and_third(conn, cfg):
    aside = mk(conn, cfg, "First on Top, set aside", top_rank=1, snoozed_until=_iso(2))
    second, third = mk(conn, cfg, "Second on Top", top_rank=2), mk(conn, cfg, "Third on Top", top_rank=3)
    top = run(conn, cfg, "top")
    assert ids_of(top["keys"]) == [second, third] and top["left_out"] == {"later": [aside]}
    for name in ("most_important", "top", "all_open"):
        r = run(conn, cfg, name)
        assert (r["reasons"][f"t:{second}"]["why_n"], r["reasons"][f"t:{third}"]["why_n"]) == (2, 3), name
    assert run(conn, cfg, "all_open")["reasons"][f"t:{aside}"]["why"] != "top"


# still: each way a task stops being what it was, staged in the tray and applied in a batch

SINCE = "2026-11-21T00:00:00+00:00"


def _ways(conn, cfg) -> dict:
    other = mk(conn, cfg, "Another open task")
    into = mk(conn, cfg, "The survivor")
    t = {w: mk(conn, cfg, f"Will be {w}", due=_iso(2)) for w in ("done", "drop", "merge", "later", "due", "name", "person", "task")}
    return {"tasks": t, "other": other, "into": into}


def _change(w: str, t: int, other: int, into: int) -> tuple[str, dict]:
    """(tray key, entry) for one way, the page's shapes."""
    return {"done": (str(t), {"task_id": t, "op": "done", "fields": {}}),
            "drop": (str(t), {"task_id": t, "op": "drop", "fields": {}}),
            "merge": (f"rel:{t}:same_as:{into}", {"task_id": t, "op": "merge", "fields": {"into": into}}),
            "later": (str(t), {"task_id": t, "op": "set", "fields": {"snoozed_until": _iso(5)}}),
            "due": (f"{t}:due", {"task_id": t, "op": "set", "fields": {"due": _iso(6)}}),
            "name": (f"{t}:edit-name", {"task_id": t, "op": "set", "fields": {"name": "A new name"}}),
            "person": (f"{t}:edit-who", {"task_id": t, "op": "set", "fields": {"waiting_on": "Ines Varga"}}),
            "task": (f"rel:{t}:waits_on:{other}", {"task_id": t, "op": "link", "fields": {"kind": "waits_on", "other": other}})}[w]


WANT = {"done": ("done", "status"), "drop": ("dropped", "status"), "merge": ("dropped", None), "later": ("open", "snoozed_until"),
        "due": ("open", "due"), "name": ("open", "name"), "person": ("open", "waiting_on"), "task": ("open", "link")}


def test_still_sees_what_was_staged_after_the_list(conn, cfg):
    w = _ways(conn, cfg)
    ids = list(w["tasks"].values())
    made_at = tray.rev(conn)
    assert all(v["changed"] == [] for v in views.still(conn, cfg, ids, since=SINCE, since_rev=made_at).values())
    tray.write(conn, [{"put": k, "entry": dict(e, label=n)} for n, t in w["tasks"].items()
                      for k, e in [_change(n, t, w["other"], w["into"])]], "page")
    conn.commit()
    s = views.still(conn, cfg, ids, since=SINCE, since_rev=made_at)
    for n, t in w["tasks"].items():
        status, field = WANT[n]
        assert s[t]["status"] == status, n
        assert s[t]["changed"], n
        if field:
            assert field in s[t]["changed"], (n, s[t]["changed"])
    assert s[w["tasks"]["merge"]]["merged_into"] == w["into"] and "status" in s[w["tasks"]["merge"]]["changed"]
    assert s[w["tasks"]["name"]]["name"] == "A new name"
    assert s[w["tasks"]["later"]]["changed"] == ["snoozed_until"] and s[w["tasks"]["due"]]["changed"] == ["due"]
    # rows staged before the list was made are what the list saw: nothing changed since
    later = views.still(conn, cfg, ids, since=SINCE, since_rev=tray.rev(conn))
    assert all(v["changed"] == [] for v in later.values())
    assert later[w["tasks"]["done"]]["status"] == "done"          # but the status is the one the views read
    # with no revision, the row's own time is the clock
    assert views.still(conn, cfg, ids, since="2000-01-01T00:00:00+00:00")[w["tasks"]["name"]]["changed"] == ["name"]
    assert views.still(conn, cfg, ids, since="2999-01-01T00:00:00+00:00")[w["tasks"]["name"]]["changed"] == []
    assert all(v["changed"] == [] for v in views.still(conn, cfg, ids).values())


def test_still_sees_what_was_applied_after_the_list(conn, cfg):
    w = _ways(conn, cfg)
    ids = list(w["tasks"].values())
    for n, t in w["tasks"].items():
        k, e = _change(n, t, w["other"], w["into"])
        ch = {"op": e["op"], "task_id": t, "fields": e["fields"]}
        res = batches.apply(conn, [ch], "ui", D)
        assert res["batch_id"], n
        conn.execute("UPDATE batches SET applied_at = ? WHERE id = ?", ("2026-11-21T12:00:00+00:00", res["batch_id"]))
    conn.commit()
    s = views.still(conn, cfg, ids, since=SINCE, since_rev=tray.rev(conn))
    for n, t in w["tasks"].items():
        status, field = WANT[n]
        assert s[t]["status"] == status and s[t]["changed"], n
        if field:
            assert field in s[t]["changed"], (n, s[t]["changed"])
    assert s[w["tasks"]["merge"]]["merged_into"] == w["into"]
    assert s[w["tasks"]["name"]]["name"] == "A new name"
    assert all(v["changed"] == [] for v in views.still(conn, cfg, ids, since="2026-11-21T13:00:00+00:00", since_rev=tray.rev(conn)).values())


# --- fix round 1 (Task 6, Ruling 10c): `added` and `freed` look back ------------------------------------------------

def test_added_and_freed_read_a_window_backward(conn, cfg):
    """"today" and "yesterday" are those days; "this week", "the last week", "the last seven days" are the seven days
    ending today (0 to 6 back, as `freed` always read); "the last N days" the N ending today; a window that only looks
    forward is refused with `past_only`; every other view's windows are as they were."""
    back = lambda n, k="back_days": {"key": k, "start": _iso(-(n - 1)), "end": _iso(0), "starts_today": False}
    for name in ("added", "freed"):
        r = lambda w: views.resolve(conn, cfg, name, {"window": w}, today=D)
        assert r("today").params["window"] == {"key": "today", "start": _iso(0), "end": _iso(0), "starts_today": True}
        assert r("yesterday").params["window"] == {"key": "yesterday", "start": _iso(-1), "end": _iso(-1), "starts_today": False}
        assert r("yesterday").said == {"window": "yesterday"}
        for w in ("this week", "the last week", "the past week", "this past week", "the last seven days", "in the last seven days",
                  "In the last 7 days?", "over the past seven days", "the last-seven days"):
            assert r(w).params["window"] == back(7, "back_week"), w
        assert r("the last three days").params["window"] == back(3)
        assert r("in the last 10 days").params["window"] == back(10)
        assert r("the past eight days").params["window"] == back(8)
        assert r("the last 1 day").params["window"] == {"key": "today", "start": _iso(0), "end": _iso(0), "starts_today": True}
        for w in ("tomorrow", "next week", "by friday", "on friday", "this month", "the next seven days", "the next ten days"):
            assert r(w).problem == "past_only", (name, w)
        for w in ("whenever", "the last forty days", "the last zero days"):
            assert r(w).problem == "no_window", (name, w)
    assert views.resolve(conn, cfg, "freed", {}, today=D).params == {}
    assert views.resolve(conn, cfg, "due", {"window": "this week"}, today=D).params["window"]["key"] == "week"
    assert views.resolve(conn, cfg, "due", {"window": "yesterday"}, today=D).problem == "no_window"
    assert views.VIEWS["freed"]["takes"] == ("window",) and views.VIEWS["added"]["takes"] == ("window",)


def test_the_backward_windows_edges(conn, cfg):
    """Made (or freed) today, yesterday, six, seven and eight days back, at noon where the owner is (20:00 UTC)."""
    made = {n: mk(conn, cfg, f"Made {n} back", created_at=f"{_iso(-n)}T20:00:00+00:00") for n in (0, 1, 6, 7, 8)}
    goals = {n: mk(conn, cfg, f"Closed {n} back", status="done", completed_at=f"{_iso(-n)}T20:00:00+00:00") for n in (0, 1, 6, 7, 8)}
    freed = {}
    for n in (0, 1, 6, 7, 8):
        freed[n] = mk(conn, cfg, f"Freed {n} back")
        relations.add(conn, freed[n], goals[n], "waits_on", None, "ui", None, at="2026-11-01T08:00:00+00:00")
    conn.commit()
    for name, ids in (("added", made), ("freed", freed)):
        got = lambda w: set(ids_of(run(conn, cfg, name, views.resolve(conn, cfg, name, {"window": w}, today=D).params)["keys"]))
        assert got("today") == {ids[0]}
        assert got("yesterday") == {ids[1]}
        assert got("the last seven days") == {ids[0], ids[1], ids[6]}
        assert got("the last eight days") == {ids[0], ids[1], ids[6], ids[7]}
        assert got("the last two days") == {ids[0], ids[1]}
    assert set(ids_of(run(conn, cfg, "freed")["keys"])) == {freed[0], freed[1], freed[6]}        # no window: as before
    assert set(ids_of(run(conn, cfg, "added")["keys"])) == {made[0]}                               # no window: today's, as before


@pytest.mark.parametrize("view, key, value", [("project", "project", ","), ("project", "project", " .. "), ("waiting", "person", "!"),
                                              ("owed", "person", "—")])
def test_a_project_or_person_of_punctuation_only_is_no_match(conn, cfg, view, key, value):
    """Task 9, fix round 2 (R5): a value with no word in it is no match, as an unknown name, never an IndexError."""
    r = views.resolve(conn, cfg, view, {key: value})
    assert r.problem == f"no_{key}" and r.params == {}
    assert views._variants(value) == []


def test_punctuation_only_answers_in_words_from_the_cli_the_tools_and_the_aloud_tool(tmp_path, monkeypatch, capsys, cfg):
    from factotum import __main__ as M, mcp_server as MS
    from test_view_cli import _db
    p = _db(tmp_path, monkeypatch, cfg)
    assert M.main(["view", "project", "--project", ",", "--say"]) in (0, 1)
    out = capsys.readouterr()
    assert "Traceback" not in out.out + out.err and "IndexError" not in out.out + out.err and out.out.strip()
    c = connect(p)
    ctx = MS.Context(c, cfg, run_dir=tmp_path)
    try:
        res = next(t for t in MS.TOOLS if t["name"] == "tasks_query")["fn"](ctx, {"project": ","})
    finally:
        c.close()
    assert isinstance(res, dict) and "tasks" in res
