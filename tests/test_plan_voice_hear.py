"""The plan by voice, stage 3, Task 1 (design 2026-11-28 §7): hearing a plan. A task's spoken line names its planned day
after its date ("planned for Thursday"; a day that has passed, "it was planned for Tuesday", never said as late), Review's
spoken card says it for a task that has one, and Assist mode answers "what's planned" (today, tomorrow, this week) through
the view `planned`. With no plan every line, card and view answer is word for word what it was (`spoken.py` at BASE loaded
beside today's); Review mode never takes the new asking phrases. The day is the fixed D, a Wednesday; made-up names only."""
import importlib.util
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from factotum import batches, definitions, mcp_server as MS, plans, review_mcp as RM, review_pass as P, review_queue, spoken, tray, views, walk
from factotum.aloud import core, focus as F, guide as G, match as M, session as S, state as ST
from factotum.db import connect, init_db

from screen_helpers import D as SD, _projects, world  # noqa: F401  (pytest fixture)
from stage4_helpers import mk
import test_spoken as TS

ROOT = Path(__file__).resolve().parent.parent
BASE = "866f23c"                         # spoken.py there is the one this branch started from (byte for byte)
D = date(2026, 11, 18)                   # a Wednesday
NOW = datetime(2026, 11, 18, 8, 30)
T = spoken.TEMPLATES
NEW_TEMPLATES = ("v_f_planned", "v_f_planned_past", "v_h_planned", "v_h_planned_1", "v_none_planned", "v_d_planned")
NEW_GUIDE = ("d_planned", "d_planned_today")
ASKS = ("what's planned", "what's planned this week", "what's planned for tomorrow")


def _iso(n: int, on: date = D) -> str:
    return (on + timedelta(days=n)).isoformat()


def _base_spoken():
    """factotum/spoken.py as BASE has it, loaded beside today's (skipped where that commit is missing)."""
    r = subprocess.run(["git", "show", f"{BASE}:factotum/spoken.py"], cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        pytest.skip(f"{BASE} is not in this clone")
    name = "factotum._spoken_before_plan_voice"
    spec = importlib.util.spec_from_loader(name, loader=None)
    mod = importlib.util.module_from_spec(spec)
    mod.__package__ = "factotum"
    sys.modules[name] = mod
    exec(compile(r.stdout, "spoken_before_plan_voice.py", "exec"), mod.__dict__)
    return mod


def plan(conn, tid: int, day, on: date = D) -> None:
    r = batches.apply(conn, [{"op": "plan", "task_id": tid, "fields": {"day": day}}], "ui", on)
    assert r["applied"] == 1, r
    conn.commit()


def stage_plan(conn, tid: int, day) -> None:
    tray.write(conn, [{"put": f"{tid}{plans.SUFFIX}", "entry": {"task_id": tid, "op": "plan", "fields": {"day": day}, "label": "plan"}}],
               "page")
    conn.commit()


@pytest.fixture
def days(monkeypatch):
    monkeypatch.setattr(review_queue, "today", lambda cfg: D)
    monkeypatch.setattr(definitions, "today", lambda cfg: D)
    monkeypatch.setattr(RM, "_local_now", lambda cfg: NOW)


# --- a task's line -----------------------------------------------------------------------------------------------------

def test_a_task_line_names_its_plan_after_its_date():
    poster = {"id": 1, "name": "Draft the poster", "status": "open", "due": _iso(2), "hard": 0}
    due = {"fact": "due", "fact_day": _iso(2), "why": None}
    none = {"fact": "no_date", "fact_day": None, "why": None}
    line = lambda t, r: spoken.task_line(t, r, D, {})                                         # noqa: E731
    said = [line(dict(poster, planned=_iso(1)), due), line(dict(poster, planned=_iso(1), hard=1), due)]
    assert said == ["Draft the poster, due Friday, planned for tomorrow.", "Draft the poster, due Friday, firm, planned for tomorrow."]
    undated = dict(poster, due=None)
    for n, want in ((0, "planned for today"), (1, "planned for tomorrow"), (2, "planned for Friday"), (12, "planned for the thirtieth"),
                    (16, "planned for December fourth"), (-1, "it was planned for yesterday"), (-2, "it was planned for Monday"),
                    (-6, "it was planned for Thursday"), (-10, "it was planned for November eighth")):
        s = line(dict(undated, planned=_iso(n)), none)
        assert s == f"Draft the poster, no date, {want}.", (n, s)
        said.append(s)
    for bad in ("fri", "", None, 20261120, "2026-13-01", "2026-11-18T09:00"):
        assert line(dict(undated, planned=bad), none) == "Draft the poster, no date.", bad
        assert spoken.plan_fact(dict(undated, planned=bad), D) == ""
    assert line(undated, none) == "Draft the poster, no date."
    for s in said:
        assert not any(w in s.lower() for w in ("overdue", "slipped", "late", "missed")), s


def test_a_task_with_no_plan_is_said_word_for_word_as_before(conn, cfg, world):  # noqa: F811
    from zoneinfo import ZoneInfo
    old = _base_spoken()
    words = {"due": {"window": "this week"}, "project": {"project": _projects(cfg)["plain"]}, "fits": {"minutes": 60}, "search": {"q": "a"}}
    lines = pages = 0
    for name in views.NAMES:
        if name in ("review", "planned", "day"):            # Review says its own; `planned` is new (no plan in the world); moved
            continue                                        # on purpose (calendar edit and Talk, 2026-11-28): `day` is new too
        r = views.resolve(conn, cfg, name, words.get(name, {}), today=SD)
        assert r.problem is None, (name, r.problem)
        within = {"within_ids": [x[0] for x in conn.execute("SELECT id FROM tasks ORDER BY id")]} if name == "quick" else {}
        res = views.run(conn, cfg, name, r.params, today=SD, keep_rows=True, **within)
        for k in res["keys"]:
            t = res["rows"][int(k[2:])]
            assert plans.FIELD not in t
            for extra in (None, spoken.EXTRA.get(name)):
                assert spoken.task_line(t, res["reasons"].get(k), SD, res["names"], extra=extra) == \
                    old.task_line(t, res["reasons"].get(k), SD, res["names"], extra=extra), (name, k)
                lines += 1
        for shape in ("pick", "list"):
            for start in (0, 1):
                kw = dict(start=start, shape=shape, tz=ZoneInfo("America/Los_Angeles"))
                assert spoken.view_words(res, res["rows"], SD, res["names"], **kw) == old.view_words(res, res["rows"], SD, res["names"], **kw), (name, shape, start)
                pages += 1
    assert lines > 20 and pages > 50
    for e in [TS.LINKS, TS.CARD, TS.MAIL, TS.FOLLOW, TS.GROUP, TS.FADING] + TS._dirty_entries():
        assert spoken.entry(e, TS.D, TS.NAMES) == old.entry(e, TS.D, TS.NAMES), e["key"]
        assert spoken.entry(e, TS.D, TS.NAMES, tz=ZoneInfo("America/Los_Angeles")) == old.entry(e, TS.D, TS.NAMES, tz=ZoneInfo("America/Los_Angeles"))


# --- Review's card -----------------------------------------------------------------------------------------------------

def test_reviews_card_names_a_plan_only_when_the_task_has_one():
    old = _base_spoken()
    for e in (TS.LINKS, TS.MAIL, TS.FOLLOW, TS.FADING, TS.task_entry(TS.task(5, "Draft the poster", due="2026-11-20"), ["new"]),
              TS.task_entry(TS.task(6, "Book the hall"), ["snooze_over"]), TS.task_entry(TS.task(7, "Call the venue", due="2026-11-24"), ["slipped"])):
        t = e["item"]["task"]
        name = spoken.short(t["name"], names=TS.NAMES, own=t["id"])
        nd = name + spoken._task_due(t, TS.D)
        base = old.entry(e, TS.D, TS.NAMES)
        assert spoken.entry(e, TS.D, TS.NAMES) == base, e["key"]                # without the key: the base build's card
        planned = dict(e, item=dict(e["item"], task=dict(t, planned=_iso(2, TS.D))))
        got = spoken.entry(planned, TS.D, TS.NAMES)
        if e["item"]["primary"] == "fading":                                    # a planned task has no fade day (C6): left as it is
            assert got == base
            continue
        assert nd + ", planned for Saturday" in got["say"], (e["key"], got["say"])         # where the card names the task
        if e["item"]["primary"] in ("new", "link_suggested", "snooze_over", "slipped"):      # a card that opens with its name
            assert nd + ", planned for Saturday" in spoken._SENTENCES.split(got["say"])[0], (e["key"], got["say"])
        assert got["say"].replace(", planned for Saturday", "", 1) == base["say"], e["key"]          # the one change: the plan's words
        assert {k: v for k, v in got.items() if k != "say"} == {k: v for k, v in base.items() if k != "say"}
        assert len(got["say"].split()) <= spoken.MAX_SAY


def test_the_longest_cards_with_a_plan_are_said_as_pinned_here():
    """Fix round: the longest card fixtures with a plan, said whole, so a later change shows. At the cap the plan's three
    words push the card's last sentence out (the dirty card's link sentence), as `_fit` cuts any card."""
    sat = _iso(2, TS.D)
    links = dict(TS.LINKS, item=dict(TS.LINKS["item"], task=dict(TS.LINKS["item"]["task"], planned=sat)))
    assert spoken.entry(links, TS.D, TS.NAMES)["say"] == (
        "New from yesterday's project meeting: Send Tahoe simulator scenery screenshots, due today, firm, planned for Saturday. "
        "Two links suggested. The first: Apply selected scenery to the simulator waits on it. The second: it is a step of Complete "
        "Tahoe ODA IRB initial submission.")
    e = TS._dirty_entries()[0]
    names = TS.NAMES
    assert len(spoken.entry(e, TS.D, names)["say"].split()) == 44
    dirty = dict(e, item=dict(e["item"], task=dict(e["item"]["task"], planned=sat)))
    got = spoken.entry(dirty, TS.D, names)["say"]
    assert got == ("New mail on Fix the build Call Dana re this task, due Tuesday at 2 PM, firm, planned for Saturday. "
                   "Call Dana re at or by wrote about “Call Dana re at or by November twenty-fourth”."), got
    assert len(got.split()) <= spoken.MAX_SAY and not TS.FORBID.search(got)


def _review_world(c):
    mk(c, 1, name="Draft the poster", hard=1, due="2026-11-18", created_at="2026-11-17T20:00:00+00:00", last_mention_at="2026-11-17")
    mk(c, 2, name="Book the hall", created_at="2026-11-17T20:00:00+00:00", last_mention_at="2026-11-17")
    mk(c, 3, name="Order the banner", due="2026-11-23", created_at="2026-11-17T20:00:00+00:00", last_mention_at="2026-11-17")


def test_review_start_says_a_planned_items_plan(cfg, tmp_path, days, monkeypatch):
    old = _base_spoken()
    db = tmp_path / "r.db"
    c = connect(db)
    init_db(c)
    _review_world(c)
    plan(c, 1, _iso(2))
    c.close()
    ctx = MS.Context(connect(db), cfg, writer=lambda: connect(db), source="assistant", driver="aloud", today=D)
    item = RM.start(ctx, {})["item"]
    assert item["ref"] == "t:1" and "Draft the poster, due today, firm, planned for Friday" in item["say"], item
    c = connect(db)
    keys = [k for k in ("t:1", "t:2", "t:3") if P.entry(c, cfg, D, k, spoken=False) is not None]
    new = {k: P.entry(c, cfg, D, k)["spoken"] for k in keys}
    monkeypatch.setattr(P, "spoken_words", old)
    was = {k: P.entry(c, cfg, D, k)["spoken"] for k in keys}
    c.close()
    assert set(keys) >= {"t:1", "t:2", "t:3"}
    for k in keys:
        if k == "t:1":
            assert new[k]["say"].replace(", planned for Friday", "", 1) == was[k]["say"] and new[k] != was[k]
        else:
            assert new[k] == was[k], k


# --- say_task and a page ---------------------------------------------------------------------------------------------------

def _assist_world(c):
    mk(c, 1, name="Draft the poster", due="2026-11-20")
    mk(c, 2, name="Book the hall")
    mk(c, 3, name="Order the banner", hard=1, due="2026-11-16")
    mk(c, 4, name="Water the plants")


def test_say_task_and_a_list_page_name_the_plan(cfg, tmp_path, days):
    db = tmp_path / "a.db"
    c = connect(db)
    init_db(c)
    _assist_world(c)
    plan(c, 1, _iso(1))
    plan(c, 3, _iso(0))
    plan(c, 4, _iso(2))
    batches.apply(c, [{"op": "done", "task_id": 4, "fields": {}}], "ui", D)       # closed, its plan row kept
    c.commit()
    assert views.say_task(c, cfg, 1, today=D)["say"].startswith("Draft the poster, due Friday, planned for tomorrow.")
    assert "planned" not in views.say_task(c, cfg, 2, today=D)["say"]
    assert "planned" not in views.say_task(c, cfg, 4, today=D)["say"]
    rows = views._rows_now(c, cfg, [1, 2, 3, 4])
    assert (rows[1][plans.FIELD], rows[3][plans.FIELD]) == (_iso(1), _iso(0))
    assert plans.FIELD not in rows[2] and plans.FIELD not in rows[4]
    c.close()
    s = Sess(db, cfg)
    out = s.say("top overdue")
    assert out.reply[0].startswith("Order the banner, was due two days ago, firm, planned for today."), out.reply
    c = connect(db)
    page = views.say_page(c, cfg, walk.snapshot(c, cfg, D, s.cur()["walk_id"]), today=D)
    c.close()
    assert page["say"].startswith("Order the banner, was due two days ago, firm, planned for today."), page


# --- the view `planned` ----------------------------------------------------------------------------------------------------

def test_whats_planned_lists_a_window(conn, cfg):
    a = mk(conn, 11, name="Draft the poster", due="2026-11-30")
    b = mk(conn, 12, name="Book the hall", top_rank=1)
    later3 = mk(conn, 13, name="Order the banner")
    aside = mk(conn, 14, name="Water the plants", snoozed_until=_iso(5))
    closed = mk(conn, 15, name="Return the keys")
    staged = mk(conn, 16, name="Call the venue")
    for tid, n in ((a, 0), (b, 0), (later3, 3), (aside, 0), (closed, 0)):
        plan(conn, tid, _iso(n))
    batches.apply(conn, [{"op": "done", "task_id": closed, "fields": {}}], "ui", D)
    conn.commit()
    stage_plan(conn, staged, _iso(1))

    def run(words):
        r = views.resolve(conn, cfg, "planned", words, today=D)
        assert r.problem is None, r
        return views.run(conn, cfg, "planned", r.params, today=D, keep_rows=True)

    res = run({})
    assert res["params"]["window"]["key"] == "today" and [p["part"] for p in res["parts"]] == ["main"]
    assert res["keys"] == [f"t:{b}", f"t:{a}"] and res["left_out"] == {"later": [aside]}       # the pinned one first
    say = spoken.view_words(res, res["rows"], D, res["names"], shape="list")["say"]
    assert say.startswith("Two planned today. Book the hall, and Draft the poster.") and "set for later" in say, say
    res = run({"window": "tomorrow"})
    assert res["keys"] == [f"t:{staged}"]
    assert spoken.view_words(res, res["rows"], D, res["names"], shape="list")["say"].startswith("One planned tomorrow. Call the venue.")
    res = run({"window": "this week"})
    assert res["keys"] == [f"t:{b}", f"t:{a}", f"t:{staged}", f"t:{later3}"]
    assert spoken.view_words(res, res["rows"], D, res["names"], shape="list")["say"].startswith("Four planned in the next seven days.")
    res = run({"window": "next week"})
    assert res["keys"] == [] and res["total"] == 0
    say = spoken.view_words(res, res["rows"], D, res["names"], shape="list")["say"]
    assert say == T["v_none_planned"].format(window=spoken.window_words(res["params"]["window"], D))
    assert say == "Nothing is planned from Thursday the twenty-sixth to Wednesday, December second."
    empty = spoken.view_words({"view": "planned", "params": {}, "keys": [], "total": 0, "left_out": {}}, {}, D, {})["say"]
    assert empty == "Nothing is planned today."
    plan(conn, a, _iso(-2, D), on=D - timedelta(days=2))                               # a passed plan is in no forward window
    assert f"t:{a}" not in run({"window": "this week"})["keys"]
    assert views.VIEWS["planned"] == {"shape": "list", "needs": (), "takes": ("window",)} and "planned" not in views.BACKWARD
    assert views.NAMES.index("planned") == views.NAMES.index("added") + 1
    assert "planned" in MS.ASSIST_VIEWS and "planned (what he planned" in MS._VIEW_DESC


class Sess:
    """A typed Assist-mode session on a world, as the say route drives it (tests/test_assist_turn.py's, on this file's D)."""

    def __init__(self, db, cfg):
        self.db, self.cfg, self.seq = str(db), cfg, 0
        c = connect(db)
        self.sid = S.start(c, "Desk", mode="assist")[0]["id"]
        c.commit()
        c.close()

    def cur(self):
        c = connect(self.db)
        try:
            return F.current(c, self.cfg, D, self.sid)
        finally:
            c.close()

    def say(self, words):
        self.seq += 1
        cur = self.cur()
        front = cur["token"] if cur else None
        c = connect(self.db)
        t = S.open_turn(c, self.sid, self.seq, front, "typed")
        c.commit()
        c.close()
        return core.turn(self.db, self.cfg, D, session_id=self.sid, seq=self.seq, presses=t["presses"], front=front, by="typed",
                         heard=None, text=words)


def test_whats_planned_by_voice_in_assist_mode_only(cfg, tmp_path, days):
    db = tmp_path / "v.db"
    c = connect(db)
    init_db(c)
    _assist_world(c)
    for tid, n in ((1, 0), (2, 0), (4, 3)):
        plan(c, tid, _iso(n))
    c.close()
    s = Sess(db, cfg)
    out = s.say("what's planned this week")
    assert out.reply[0].startswith("Three planned in the next seven days."), out.reply
    today_out = s.say("What's planned?")
    assert today_out.reply[0].startswith("Two planned today."), today_out.reply
    assert s.say("what's planned for tomorrow").reply[0] == "Nothing is planned tomorrow."
    a = ST.MatchState(mode="assist", assist_ok=True, question=None, review=None, focus=None, list=None, stepping=False, card=None, projects={})
    for p in ASKS:
        got = M.match_in(p, a, today=D, now=NOW)
        assert (got.kind, got.view, got.shape) == ("view", "planned", "list"), p
    assert M.match_in("what's planned for this week", a, today=D, now=NOW).window == "this week"
    opts = [{"id": "done", "words": "done"}, {"id": "keep", "words": "keep"}, {"id": "later", "words": "later, with a day"},
            {"id": "drop", "words": "drop"}, {"id": "pin", "words": "pin it to Top"}, {"id": "longterm", "words": "long-term"}]
    for ok in (True, False):
        rv = ST.MatchState(mode="review", assist_ok=ok, question=None, review={"state": "item", "options": opts}, focus=None, list=None,
                           stepping=False, card=None, projects={})
        for p in ASKS + ("so what's planned today", "and what's planned", "what's planned today"):
            assert M.match_in(p, rv, today=D, now=NOW) is None, (ok, p)
    for p in ("whats planned", "whats planned <window>", "whats planned for <window>"):
        assert M.VIEW_ASKS[p] == ("planned", "list") and p in M._NOT_IN_REVIEW


# --- fix round: a staged close is not planned; a list of several days says each day -----------------------------------------

def _put(conn, key, entry) -> None:
    tray.write(conn, [{"put": key, "entry": entry}], "page")
    conn.commit()


def test_a_task_staged_closed_is_not_said_or_listed_as_planned(cfg, tmp_path, days):
    db = tmp_path / "s.db"
    c = connect(db)
    init_db(c)
    _assist_world(c)
    plan(c, 1, _iso(1))                                                              # a live plan, then a staged done
    _put(c, "1", {"task_id": 1, "op": "done", "fields": {}, "label": "done"})
    stage_plan(c, 2, _iso(2))                                                        # a staged plan, then a staged drop
    _put(c, "2", {"task_id": 2, "op": "drop", "fields": {}, "label": "drop"})
    plan(c, 4, _iso(3))                                                              # a plan row on a closed task, then a staged reopen
    batches.apply(c, [{"op": "done", "task_id": 4, "fields": {}}], "ui", D)
    c.commit()
    _put(c, "4", {"task_id": 4, "op": "reopen", "fields": {}, "label": "reopen"})
    plan(c, 3, _iso(1))
    rows = views._rows_now(c, cfg, [1, 2, 3, 4])
    assert (rows[1]["status"], rows[2]["status"], rows[4]["status"]) == ("done", "dropped", "done")      # overlay lays no reopen
    for tid in (1, 2):
        s = views.say_task(c, cfg, tid, today=D)["say"]
        assert s and "planned" not in s, (tid, s)
        assert spoken.plan_fact(rows[tid], D) == ""
    assert views.say_task(c, cfg, 1, today=D)["say"].startswith("Draft the poster, due Friday.")
    # a staged reopen: `views.overlay` lays no reopen over a row, so the task is still closed as applied, and its plan row is
    # read only for a task open in the database (plans.attach): nothing is said of the plan until the reopen is applied (C8)
    assert "planned" not in views.say_task(c, cfg, 4, today=D)["say"] and plans.FIELD not in rows[4]
    res = views.run(c, cfg, "planned", views.resolve(c, cfg, "planned", {"window": "this week"}, today=D).params, today=D, keep_rows=True)
    assert res["keys"] == ["t:3"], res["keys"]
    assert spoken.plan_fact({"id": 9, "name": "x", "status": "done", "planned": _iso(1)}, D) == ""
    assert spoken.plan_fact({"id": 9, "name": "x", "status": "open", "planned": _iso(1)}, D) == ", planned for tomorrow"
    tray.write(c, [{"del": "4"}], "page")
    batches.apply(c, [{"op": "reopen", "task_id": 4, "fields": {}}], "ui", D)
    c.commit()
    assert views.say_task(c, cfg, 4, today=D)["say"].startswith("Water the plants, no date, planned for Saturday.")
    c.close()


def test_a_list_over_several_days_says_each_plans_day(conn, cfg):
    names = ("Draft the poster", "Book the hall", "Order the banner", "Call the venue", "Return the keys")
    ids = [mk(conn, 21 + i, name=n) for i, n in enumerate(names)]
    for tid, n in zip(ids, (0, 0, 3, 1, 9)):
        plan(conn, tid, _iso(n))

    def said(words, start=0, ids_=None):
        r = views.resolve(conn, cfg, "planned", words, today=D)
        res = views.run(conn, cfg, "planned", r.params, today=D, keep_rows=True, within_ids=ids_)
        return res, spoken.view_words(res, res["rows"], D, res["names"], shape="list", start=start)["say"]

    three = ids[:3]
    _, say = said({"window": "this week"}, ids_=three)
    assert say == "Three planned in the next seven days. Draft the poster, today. Book the hall, today. And Order the banner, on Saturday.", say
    _, say = said({}, ids_=three)
    assert say == "Two planned today. Draft the poster, and Book the hall.", say
    _, say = said({"window": "tomorrow"})
    assert say == "One planned tomorrow. Call the venue.", say
    res, say = said({"window": "the next ten days"})
    assert [int(k[2:]) for k in res["keys"]] == [ids[0], ids[1], ids[3], ids[2], ids[4]]           # by plan day, then as before
    assert say.startswith("Five planned ") and say.endswith(
        "Draft the poster, today. Book the hall, today. And Call the venue, tomorrow. And two more."), say
    more = spoken.view_words(res, res["rows"], D, res["names"], shape="list", start=3)["say"]
    assert more == "Order the banner, on Saturday. And Return the keys, on the twenty-seventh.", more
    for x in (say, more):
        assert not spoken.FORBIDDEN.search(x) and RM.speakable(x) == x


def test_stepping_through_a_planned_list_names_one_task_at_a_time(cfg, tmp_path, days):
    db = tmp_path / "w.db"
    c = connect(db)
    init_db(c)
    _assist_world(c)
    for tid, n in ((1, 0), (2, 0), (4, 3)):
        plan(c, tid, _iso(n))
    c.close()
    s = Sess(db, cfg)
    keys = s.say("what's planned this week").list["keys_said"]
    out = s.say("step through them")
    c = connect(db)
    first = views.say_task(c, cfg, int(keys[0][2:]), today=D)["say"]
    c.close()
    assert out.reply == ["Three to go through.", first], out.reply
    assert "planned for today" in first and first.count("planned") == 1

# --- the words -------------------------------------------------------------------------------------------------------------

def test_the_new_words_pass_the_checks():
    filled = [T["v_f_planned"].format(day="Thursday"), T["v_f_planned_past"].format(day="Tuesday"),
              T["v_h_planned"].format(n="Two", window="today"), T["v_h_planned_1"].format(window="in the next seven days"),
              T["v_none_planned"].format(window="tomorrow"), G.WORDS["d_planned"], G.WORDS["d_planned_today"]]
    for k in NEW_TEMPLATES:
        assert not k.startswith("o_")
    for x in [T[k] for k in NEW_TEMPLATES] + [G.WORDS[k] for k in NEW_GUIDE] + filled:
        assert not spoken.FORBIDDEN.search(x), x
        assert not any(ch in x for ch in ":;/()[]—–“”"), x
        assert not any(w in x.lower() for w in ("overdue", "slipped", "late", "missed")), x
    for x in filled:
        assert RM.speakable(x.lstrip(", ")) == x.lstrip(", "), x
    shown = {e.say: e for e in G.ENTRIES if e.src and e.src[0] == "VIEW_ASKS" and e.src[1].startswith("whats planned")}
    # moved on purpose (calendar edit and Talk, 2026-11-28): the guide also lists the row with the calendar's screen words
    assert set(shown) == {"what's planned", "what's planned this week", "what's planned on screen"}
    assert G.NOT_LISTED["VIEW_ASKS:whats planned for <window>"] == "the same as what's planned, with for"
