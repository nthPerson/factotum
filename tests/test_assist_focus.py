"""The assistant, stage 2A, Task 5: Assist mode's focus (`factotum/aloud/focus.py`): the cursor of the session's current
walk named by a token of the walk and its cursor revision; the guard that drops a spoken or model change whose focus
moved, ended or was not yet heard (W1, W2, W11) while Review mode keeps today's guard word for word; a new list pending
until its first page is heard so a place he heard keeps its meaning (W3, W8); the session's walks ended at every end of
a session and at start-up; and the tray's Apply telling the session's walks, never for a Review-only session."""
import inspect
import json
import re
import sqlite3
import sys
from datetime import date, datetime, timedelta, timezone

import pytest

from stage4_helpers import mk
from test_assist_schema import NEW_SESSION_COLS, SESSION_DEFAULTS

from factotum import batches, review_decide as RD, review_mcp as RM, review_pass as P, review_queue, session_walks as SW, tray, walk
from factotum.aloud import focus as F, session as S, turns as T
from factotum.db import begin_write, connect, get_task

D = date(2026, 11, 19)
BY = "aloud"
START = "2026-11-19T08:00:00+00:00"


@pytest.fixture(autouse=True)
def _reviews_day(monkeypatch):
    monkeypatch.setattr(review_queue, "today", lambda cfg: D)
    monkeypatch.setattr(RM, "_local_now", lambda cfg: datetime(2026, 11, 19, 8, 30))


def tasks(c, n=9):
    for i in range(1, n + 1):
        mk(c, i, name=f"Task number {i}")


def assist(c, device="Desk") -> int:
    s, _ = S.start(c, device, mode="assist")
    c.commit()
    return s["id"]


def inw(c, fn, *a, **kw):
    """`fn` inside a write this test began, committed."""
    begin_write(c)
    try:
        out = fn(c, *a, **kw)
    except BaseException:
        c.rollback()
        raise
    c.commit()
    return out


def row(c, sid) -> dict:
    return dict(c.execute("SELECT * FROM aloud_sessions WHERE id = ?", (sid,)).fetchone())


def cur(c, cfg, sid):
    return F.current(c, cfg, D, sid)


def one(c, cfg, sid, tid, how="tap"):
    return inw(c, F.open_one, cfg, D, sid, tid, how=how, by=BY)


def listed(c, cfg, sid, ids, **extra):
    return inw(c, F.begin_list, cfg, D, sid, dict({"view": "due", "keys": [f"t:{i}" for i in ids], "tray_rev": tray.rev(c)}, **extra), by=BY)


def turn(c, sid, front):
    seq = row(c, sid)["turn_seq"] + 1
    t = S.open_turn(c, sid, seq, front, "voice")
    c.commit()
    return seq, t["presses"]


def dropped(c, sid, seq, presses, front, **kw):
    """The guard inside a write; the Dropped reason, or None when the turn may act."""
    begin_write(c)
    try:
        S.guard(c, sid, seq, presses, front, **kw)
        return None
    except S.Dropped as e:
        return e.why
    finally:
        c.rollback()


def press(c):
    begin_write(c)
    S.pressed(c)
    c.commit()


def entries(c):
    return {k: (e, m["decides"]) for k, e, m in tray.read(c)["entries"]}


# --- the token ----------------------------------------------------------------------------------------------------------

def test_the_focus_token_is_the_walk_and_its_cursor_revision(conn, cfg):
    tasks(conn)
    sid = assist(conn)
    assert cur(conn, cfg, sid) is None                                                     # nothing in focus yet
    got = one(conn, cfg, sid, 5)
    r = walk.row(conn, got["walk_id"])
    assert got == {"status": "ok", "walk_id": r["id"], "key": "t:5", "token": f"{r['id']}.{r['cursor_rev']}", "into": None}
    assert F.token(r) == got["token"] == cur(conn, cfg, sid)["token"]
    assert cur(conn, cfg, sid) == {"walk_id": r["id"], "kind": "one", "key": "t:5", "task_id": 5, "token": got["token"], "how": "tap",
                                   "heard": False, "n": 1, "pending": False}
    lst = listed(conn, cfg, sid, [1, 2, 3])
    assert lst["token"] != got["token"] and cur(conn, cfg, sid)["key"] == "t:1"
    t1 = cur(conn, cfg, sid)["token"]
    walk.decide(conn, cfg, D, lst["walk_id"], "t:1", "done", origin="said", by=BY)          # a decision on the focus: the token stays
    conn.commit()
    assert cur(conn, cfg, sid)["token"] == t1
    walk.decide(conn, cfg, D, lst["walk_id"], "t:1", "undecide", origin="said", by=BY)      # taken back on the focus: it stays too
    conn.commit()
    assert cur(conn, cfg, sid)["token"] == t1 and cur(conn, cfg, sid)["key"] == "t:1"
    walk.decide(conn, cfg, D, lst["walk_id"], "t:3", "done", origin="said", by=BY)
    conn.commit()
    assert cur(conn, cfg, sid)["token"] == t1
    seq, presses = turn(conn, sid, "t:1")
    walk.decide(conn, cfg, D, lst["walk_id"], "t:3", "undecide", origin="said", by=BY)      # taken back elsewhere: the focus moves there
    conn.commit()
    now = cur(conn, cfg, sid)
    assert now["key"] == "t:3" and now["token"] != t1 and now["n"] == 3
    assert dropped(conn, sid, seq, presses, "t:1", token=t1) == "moved"                    # a turn in flight on the old token


# --- the guard: heard, moved, pressed, ended ---------------------------------------------------------------------------

def test_a_spoken_change_waits_until_the_focus_was_heard(conn, cfg):
    tasks(conn)
    sid = assist(conn)
    t = one(conn, cfg, sid, 5)["token"]
    seq, presses = turn(conn, sid, "t:5")
    assert row(conn, sid)["focus_heard"] is None
    assert dropped(conn, sid, seq, presses, "t:5", token=t, need_heard=True) == "unheard"
    assert dropped(conn, sid, seq, presses, "t:5", token=t) is None                        # a write that needs no hearing passes
    assert not F.read_out(conn, cfg, D, sid, 5)
    assert inw(conn, F.heard, sid, "999.1") is False and inw(conn, F.heard, sid, t + "0") is False   # another walk, another revision
    assert row(conn, sid)["focus_heard"] is None
    assert inw(conn, F.heard, sid, t) is True
    assert row(conn, sid)["focus_heard"] == t and cur(conn, cfg, sid)["heard"] is True and F.read_out(conn, cfg, D, sid, 5)
    assert dropped(conn, sid, seq, presses, "t:5", token=t, need_heard=True) is None
    assert not F.read_out(conn, cfg, D, sid, 6) and not F.read_out(conn, cfg, D, sid, True)


def test_heard_takes_only_the_current_token(conn, cfg):
    """A stale token (the cursor moved since) or another session's marks nothing."""
    tasks(conn)
    sid = assist(conn)
    lst = listed(conn, cfg, sid, [1, 2, 3])
    assert inw(conn, F.heard, sid, lst["token"]) is True                                  # the list's first page: working now
    inw(conn, F.goto, cfg, D, sid, 2, by=BY)
    assert inw(conn, F.heard, sid, lst["token"]) is False                                 # the cursor moved: that token is old
    assert row(conn, sid)["focus_heard"] == lst["token"]
    other = assist(conn, "Phone")                                                          # takes over: the first session ends
    assert inw(conn, F.heard, sid, cur(conn, cfg, other) or "1.1") is False
    assert inw(conn, F.heard, other, F.token(walk.row(conn, lst["walk_id"]))) is False    # not that session's walk
    with pytest.raises(ValueError):
        F.heard(conn, other, "1.1")                                                        # outside a write: refused


def test_a_tap_elsewhere_moves_the_focus_and_drops_a_turn_in_flight(conn, cfg, tmp_path):
    tasks(conn)
    sid = assist(conn)
    t = one(conn, cfg, sid, 5)["token"]
    inw(conn, F.heard, sid, t)
    seq, presses = turn(conn, sid, "t:5")
    desk = connect(tmp_path / "t.db")                                                      # another device's route, its own connection
    begin_write(desk)
    F.open_one(desk, cfg, D, sid, 9, how="tap", by="page")
    S.pressed(desk)
    desk.commit()
    assert dropped(conn, sid, seq, presses, "t:5", token=t, need_heard=True) == "pressed"   # a press and a token change: pressed wins
    seq, presses = turn(conn, sid, "t:5")                                                  # a turn opened after the press, on the old token
    assert dropped(conn, sid, seq, presses, "t:5", token=t, need_heard=True) == "moved"
    assert dropped(conn, sid, seq, presses, None, token=t) == "moved"
    t9 = cur(conn, cfg, sid)["token"]
    assert dropped(conn, sid, seq, presses, "t:9", token=t9, need_heard=True) == "unheard"   # the new focus, not yet said
    assert entries(conn) == {}


def test_an_ended_walk_never_passes_the_guard_even_with_its_revision(conn, cfg, tmp_path):
    tasks(conn)
    sid = assist(conn)
    t = one(conn, cfg, sid, 5)["token"]
    inw(conn, F.heard, sid, t)
    seq, presses = turn(conn, sid, "t:5")
    stale = walk.row(conn, int(t.split(".")[0]))                                          # a row read before the end
    other = connect(tmp_path / "t.db")
    inw(other, lambda w: walk.end_session(w, sid))
    assert F.token(stale) == t and F.token(walk.row(conn, stale["id"])) != t              # the end raised cursor_rev
    assert dropped(conn, sid, seq, presses, "t:5", token=t) == "moved"                     # read inside the write, not the stale row
    conn.execute("UPDATE walks SET cursor_rev = ? WHERE id = ?", (stale["cursor_rev"], stale["id"]))   # the revision put back
    conn.commit()
    assert F.token(walk.row(conn, stale["id"])) == t
    assert dropped(conn, sid, seq, presses, "t:5", token=t) == "moved"                     # ended is never live, whatever its token
    assert dropped(conn, sid, seq, presses, None, token=t) == "moved"
    assert cur(conn, cfg, sid) is None


def test_moved_is_judged_on_the_cursor_as_drawn(conn, cfg):
    """A cursor the stored row has not caught up with (here a list stored at its end, drawn on its first task) is not a
    move when the caller asks the drawn front; without it the stored cursor decides."""
    tasks(conn)
    sid = assist(conn)
    lst = listed(conn, cfg, sid, [1, 2, 3])
    t = lst["token"]
    seq, presses = turn(conn, sid, "t:1")
    assert dropped(conn, sid, seq, presses, "t:1", token=t) is None
    conn.execute("UPDATE walks SET state = 'end', cursor_key = NULL WHERE id = ?", (lst["walk_id"],))   # cursor_rev untouched
    conn.commit()
    assert walk.front(conn, lst["walk_id"]) == "end" and walk.front_seen(conn, cfg, D, lst["walk_id"]) == "t:1"
    seen = lambda: walk.front_seen(conn, cfg, D, lst["walk_id"])          # noqa: E731
    assert dropped(conn, sid, seq, presses, "t:1", token=t, seen_front=seen) is None
    assert dropped(conn, sid, seq, presses, "t:1", token=t) == "moved"
    assert dropped(conn, sid, seq, presses, "t:2", token=t, seen_front=seen) == "moved"
    asked = []
    dropped(conn, sid, seq, presses, "t:1", token=t + "9", seen_front=lambda: asked.append(1) or "t:1")
    assert asked == []                                                                     # a token that moved is moved: no drawing asked


def test_the_model_cannot_change_what_it_brought_into_focus_this_turn(conn, cfg):
    """W11: a Claude turn opened on focus T; the model brings t:9 into focus (how model); its next write is dropped."""
    tasks(conn)
    sid = assist(conn)
    t = one(conn, cfg, sid, 5)["token"]
    inw(conn, F.heard, sid, t)
    conn.execute("UPDATE aloud_sessions SET claude_nonce = 'n1' WHERE id = ?", (sid,))
    seq, presses = turn(conn, sid, "t:5")
    inw(conn, S.open_claude, sid, seq, presses, "t:5", focus=t)
    assert row(conn, sid)["claude_focus"] == t

    def ag(**kw):
        begin_write(conn)
        try:
            S.assistant_guard(conn, sid, nonce="n1", **kw)
            return None
        except S.Dropped as e:
            return e.why
        finally:
            conn.rollback()
    assert ag(front_bound=True, need_heard=True) is None
    inw(conn, F.open_one, cfg, D, sid, 9, how="model", by=BY)
    assert ag(front_bound=True, need_heard=True) == "moved"
    assert ag(front_bound=False, need_heard=False) == "moved"
    assert entries(conn) == {}
    with pytest.raises(ValueError):
        S.open_claude(conn, sid, seq, presses, "t:5", focus="")


def test_a_closed_claude_turn_leaves_no_focus_for_a_later_turn(conn, cfg, world_review):
    """A turn opened on a focus and closed clears claude_focus and claude_viewed; after the focus moved, a turn opened
    without one (Review mode) is held by today's guard alone, never by the old token."""
    sid = assist(conn)
    t = one(conn, cfg, sid, 5)["token"]
    conn.execute("UPDATE aloud_sessions SET claude_nonce = 'n1', claude_viewed = 3 WHERE id = ?", (sid,))
    seq, presses = turn(conn, sid, "t:5")
    inw(conn, S.open_claude, sid, seq, presses, "t:5", focus=t)
    begin_write(conn)
    S.close_claude(conn, sid, seq)
    conn.commit()
    r = row(conn, sid)
    assert r["claude_focus"] is None and r["claude_viewed"] is None and r["claude_seq"] is None
    one(conn, cfg, sid, 9)                                                                  # the focus moved
    inw(conn, F.to_review, sid)
    seq, presses = turn(conn, sid, S.front_of(conn))
    inw(conn, S.open_claude, sid, seq, presses, S.front_of(conn))
    assert row(conn, sid)["claude_focus"] is None
    begin_write(conn)
    S.assistant_guard(conn, sid, front_bound=True, nonce="n1", need_heard=True)            # today's guard on Review's front: passes
    conn.rollback()


# --- Review mode is today's ----------------------------------------------------------------------------------------------

def _trip(monkeypatch, allowed=()):
    """Every public function of walk (but from walk itself, Review's facade, and the three raw reads of Review's walk),
    every function of session_walks and of focus replaced by a tripwire; the trips are returned."""
    trips = []
    ok = {("factotum.review_mcp", "started_at"), ("factotum.review_mcp", "arrived"), ("factotum.aloud.turns", "members")} | set(allowed)

    def wire(mod, name, fn, gate):
        def w(*a, **kw):
            caller = sys._getframe(1).f_globals.get("__name__")
            if gate(caller, name):
                trips.append(f"{mod.__name__}.{name} from {caller}")
            return fn(*a, **kw)
        monkeypatch.setattr(mod, name, w)
    for name, fn in list(vars(walk).items()):
        if inspect.isfunction(fn) and fn.__module__ == "factotum.walk" and not name.startswith("_"):
            wire(walk, name, fn, lambda caller, n: caller not in ("factotum.walk", "factotum.review_pass") and (caller, n) not in ok)
    for mod in (SW, F):
        for name, fn in list(vars(mod).items()):
            if inspect.isfunction(fn) and fn.__module__ == mod.__name__:
                wire(mod, name, fn, lambda caller, n: True)
    return trips


@pytest.fixture
def world_review(conn, cfg):
    for i in range(1, 10):
        mk(conn, i, name=f"Task number {i}", created_at="2026-11-18T20:00:00+00:00", last_mention_at="2026-11-18")
    v = P.begin_or_resume(conn, cfg, D, by="page · Desk")
    conn.commit()
    return v


def test_review_mode_guard_is_todays(conn, cfg, world_review, tmp_path, monkeypatch):
    """token None: tests/test_aloud_session.py's cases give today's answers whatever `need_heard` and `focus_heard` say,
    and no function of walk (but Review's facade's), session_walks or focus is called."""
    trips = _trip(monkeypatch)
    sid = S.start(conn, "Desk")[0]["id"]
    conn.commit()
    seq, presses = turn(conn, sid, "t:1")
    for nh in (False, True):
        assert dropped(conn, sid, seq, presses, "t:1", need_heard=nh) is None
        assert dropped(conn, sid, seq, presses, None, need_heard=nh) is None
        assert dropped(conn, sid, seq, presses, "t:2", need_heard=nh) == "moved"
        assert dropped(conn, sid, seq, presses, "t:2", seen_front=lambda: "t:2", need_heard=nh) is None
        assert dropped(conn, sid, seq - 1, presses, None, need_heard=nh) == "newer"
    conn.execute("UPDATE aloud_sessions SET focus_heard = 'x.1' WHERE id = ?", (sid,))      # a focus_heard means nothing here
    conn.commit()
    assert dropped(conn, sid, seq, presses, "t:1", need_heard=True) is None
    press(connect(tmp_path / "t.db"))
    assert dropped(conn, sid, seq, presses, "t:1", need_heard=True) == "pressed"
    conn.execute("UPDATE aloud_sessions SET claude_nonce = 'n1' WHERE id = ?", (sid,))
    seq, presses = turn(conn, sid, "t:1")
    inw(conn, S.open_claude, sid, seq, presses, "t:9")
    begin_write(conn)
    with pytest.raises(S.Dropped, match="moved"):
        S.assistant_guard(conn, sid, front_bound=True, nonce="n1", need_heard=True)
    conn.rollback()
    begin_write(conn)
    S.assistant_guard(conn, sid, front_bound=False, nonce="n1", need_heard=True)
    conn.rollback()
    S.stop(conn, sid, "stopped")
    conn.commit()
    assert dropped(conn, sid, seq, presses, None, need_heard=True) == "ended"
    assert trips == []


def test_a_review_only_session_never_touches_the_walks(conn, cfg, world_review, tmp_path, monkeypatch):
    """The whole of Review aloud on a session started with no mode (typed turns, a Claude turn opened and closed, a
    decision, the tray's Apply, a stop, a start, end_live and a restart): no public walk function but through Review's
    facade, no session_walks or focus function; afterwards every session's sixteen stage-2 columns at their defaults and
    every walk Review's with no own record."""
    trips = _trip(monkeypatch)
    db = str(tmp_path / "t.db")
    sid = S.start(conn, "Desk")[0]["id"]
    conn.commit()
    for text in ("keep", "next", "later friday"):
        seq, presses = turn(conn, sid, T.front_seen(conn, cfg, D))
        T.take(db, cfg, D, session_id=sid, seq=seq, front=T.front_seen(conn, cfg, D), presses=presses, by="typed", text=text)
    conn.execute("UPDATE aloud_sessions SET claude_nonce = 'n1' WHERE id = ?", (sid,))
    conn.commit()
    seq, presses = turn(conn, sid, T.front_seen(conn, cfg, D))
    inw(conn, S.open_claude, sid, seq, presses, T.front_seen(conn, cfg, D))
    begin_write(conn)
    S.assistant_guard(conn, sid, front_bound=True, nonce="n1", need_heard=True)
    conn.rollback()
    begin_write(conn)
    S.close_claude(conn, sid, seq)
    conn.commit()
    p = P.live(conn)
    P.decide(conn, cfg, D, p["id"], T.front_seen(conn, cfg, D), "done", origin="page", by="page · Desk")
    S.pressed(conn)
    conn.commit()
    tray.apply(conn, cfg, D, cause={"applied_by": "page"})
    S.stop(conn, sid, "stopped")
    conn.commit()
    S.start(conn, "Phone")
    conn.commit()
    S.start(conn, "Desk")                                                                    # a takeover
    conn.commit()
    S.end_live(conn, "restart")
    conn.commit()
    from factotum.api import create_app
    create_app(cfg, db_path=db)                                                              # a service start
    assert trips == []
    for r in conn.execute("SELECT * FROM aloud_sessions").fetchall():
        assert {c: r[c] for c in NEW_SESSION_COLS} == SESSION_DEFAULTS, dict(r)
    assert conn.execute("SELECT COUNT(*) FROM aloud_sessions").fetchone()[0] == 3
    ws = conn.execute("SELECT kind, own_json FROM walks").fetchall()
    assert ws and all(w["kind"] == "review" and w["own_json"] is None for w in ws)


# --- lists, places, pending ---------------------------------------------------------------------------------------------

def test_a_new_list_is_pending_until_heard_and_places_resolve_against_the_list_before(conn, cfg):
    tasks(conn)
    sid = assist(conn)
    assert inw(conn, F.goto, cfg, D, sid, 1, by=BY)["status"] == "none"                    # no list at all
    a = listed(conn, cfg, sid, [1, 2, 3])
    assert cur(conn, cfg, sid)["pending"] is True
    assert inw(conn, F.goto, cfg, D, sid, 2, by=BY)["status"] == "none"                    # the first list's places mean nothing yet
    assert inw(conn, F.heard, sid, a["token"], keys=["t:1", "t:2"]) is True
    r = row(conn, sid)
    assert (r["list_walk_id"], r["pending_walk_id"], r["list_prev_walk_id"]) == (a["walk_id"], None, None)
    assert [bool(i["read_at"]) for i in walk.items(conn, a["walk_id"])] == [True, True, False]
    walk.seen(conn, a["walk_id"], "aloud", said={"t:1": {}})                               # A holds drivers and an own record
    walk.decide(conn, cfg, D, a["walk_id"], "t:3", "pin", origin="said", by=BY)
    conn.commit()
    assert walk.row(conn, a["walk_id"])["drivers_json"] and walk.row(conn, a["walk_id"])["own_json"]
    b = listed(conn, cfg, sid, [7, 8, 9])                                                  # B: current, pending
    r = row(conn, sid)
    assert (r["walk_id"], r["list_walk_id"], r["pending_walk_id"]) == (b["walk_id"], a["walk_id"], b["walk_id"])
    assert walk.row(conn, a["walk_id"])["end_why"] == "replaced"
    got = inw(conn, F.goto, cfg, D, sid, 2, by=BY)
    assert got == {"status": "ok", "key": "t:2", "name": "Task number 2", "into": None}
    c = cur(conn, cfg, sid)
    assert (c["kind"], c["key"], c["how"], c["pending"]) == ("one", "t:2", "view", False)    # A's second, as a one
    made = walk.row(conn, c["walk_id"])
    assert made["parent_id"] == a["walk_id"] and made["drivers_json"] is None and made["own_json"] is None
    assert walk.row(conn, b["walk_id"])["ended_at"] is None and row(conn, sid)["pending_walk_id"] == b["walk_id"]
    assert inw(conn, F.heard, sid, b["token"], keys=["t:7"]) is True                       # B's first page heard after all
    r = row(conn, sid)
    assert (r["list_walk_id"], r["list_prev_walk_id"], r["pending_walk_id"]) == (b["walk_id"], a["walk_id"], None)
    assert r["focus_heard"] != b["token"]                                                  # the focus was the one, not B
    got = inw(conn, F.goto, cfg, D, sid, 2, by=BY)
    assert got["key"] == "t:8"
    c = cur(conn, cfg, sid)
    assert (c["walk_id"], c["key"], c["n"], c["kind"]) == (b["walk_id"], "t:8", 2, "list")
    assert walk.row(conn, made["id"])["end_why"] == "replaced"                             # the one ended when the list came back


def test_a_place_keeps_its_task_and_a_closed_or_merged_one_comes_to_nothing(conn, cfg):
    """W8: read three, close the first elsewhere: "the second one" is the task read second; a closed or merged place
    answers its name and brings nothing into focus; out of range is none."""
    tasks(conn)
    sid = assist(conn)
    a = listed(conn, cfg, sid, [1, 2, 3, 4])
    inw(conn, F.heard, sid, a["token"])
    batches.apply(conn, [{"op": "done", "task_id": 1}], "ui", D)
    batches.apply(conn, [{"op": "merge", "task_id": 3, "fields": {"into": 4}}], "ui", D)
    before = cur(conn, cfg, sid)
    assert inw(conn, F.goto, cfg, D, sid, 1, by=BY) == {"status": "closed", "key": "t:1", "name": "Task number 1", "into": None}
    assert inw(conn, F.goto, cfg, D, sid, 3, by=BY) == {"status": "merged", "key": "t:3", "name": "Task number 3", "into": 4}
    assert inw(conn, F.goto, cfg, D, sid, 5, by=BY)["status"] == "none"
    assert inw(conn, F.goto, cfg, D, sid, 0, by=BY)["status"] == "none"
    assert cur(conn, cfg, sid) == before
    got = inw(conn, F.goto, cfg, D, sid, 2, by=BY)
    assert got["status"] == "ok" and cur(conn, cfg, sid)["key"] == "t:2" and cur(conn, cfg, sid)["n"] == 2
    assert not any(ch.isdigit() for v in got.values() if isinstance(v, str) and v != got["key"] for ch in v.replace("Task number 2", ""))
    with pytest.raises(ValueError):
        inw(conn, F.goto, cfg, D, sid, "2", by=BY)


def test_begin_list_keeps_each_key_once_at_most_five_hundred_and_the_tray_it_was_built_on(conn, cfg):
    tasks(conn, 600)
    sid = assist(conn)
    before = conn.total_changes
    assert inw(conn, F.begin_list, cfg, D, sid, {"view": "due", "keys": ["s:4", "x"]}, by=BY) is None     # no task key: nothing
    assert inw(conn, F.begin_list, cfg, D, sid, {"view": "due", "keys": []}, by=BY) is None
    assert conn.total_changes == before and row(conn, sid)["walks_open"] == 0
    keys = [f"t:{i}" for i in range(1, 600)] + ["t:2", "t:1"]
    got = inw(conn, F.begin_list, cfg, D, sid, {"view": "due", "keys": keys, "cut": 3, "parts": [{"part": "main", "keys": keys}],
                                                 "tray_rev": 7, "rows": {1: {}}, "names": {1: "x"}, "total": 604}, by=BY)
    assert got["count"] == 500 and got["cut"] == 99
    assert [i["key"] for i in walk.items(conn, got["walk_id"])] == [f"t:{i}" for i in range(1, 501)]
    view = json.loads(walk.row(conn, got["walk_id"])["view_json"])
    assert view["tray_rev"] == 7 and view["cut"] == 102 and view["total"] == 604 and "rows" not in view and "names" not in view
    assert view["keys"] == [f"t:{i}" for i in range(1, 501)] and view["parts"][0]["keys"] == view["keys"]
    tray.write(conn, [{"put": "1:due", "entry": {"task_id": 1, "op": "set", "fields": {"due": "2026-11-30"}, "label": "due"}}], "page")
    conn.commit()
    got = listed(conn, cfg, sid, [2, 2, 3], tray_rev=None)
    assert json.loads(walk.row(conn, got["walk_id"])["view_json"])["tray_rev"] == tray.rev(conn)     # none given: the tray's now
    assert [i["key"] for i in walk.items(conn, got["walk_id"])] == ["t:2", "t:3"]


def test_open_one_takes_a_task_that_exists_and_was_not_merged_away(conn, cfg):
    tasks(conn, 4)
    sid = assist(conn)
    assert inw(conn, F.open_one, cfg, D, sid, 404, how="tap", by=BY)["status"] == "none"
    assert inw(conn, F.open_one, cfg, D, sid, "3", how="tap", by=BY)["status"] == "none"
    batches.apply(conn, [{"op": "merge", "task_id": 3, "fields": {"into": 4}}], "ui", D)
    assert inw(conn, F.open_one, cfg, D, sid, 3, how="tap", by=BY) == {"status": "merged", "walk_id": None, "key": None, "token": None,
                                                                        "into": 4}
    assert row(conn, sid)["walks_open"] == 0 and walk.of_session(conn, sid) == []
    batches.apply(conn, [{"op": "done", "task_id": 2}], "ui", D)
    got = inw(conn, F.open_one, cfg, D, sid, 2, how="opened", by=BY)                     # a closed task may be focused
    assert got["status"] == "ok" and cur(conn, cfg, sid)["key"] == "t:2"
    r = row(conn, sid)
    assert (r["mode"], r["walks_open"], r["walk_id"], r["focus_how"]) == ("assist", 1, got["walk_id"], "opened")
    with pytest.raises(ValueError):
        inw(conn, F.open_one, cfg, D, sid, 1, how="guess", by=BY)
    with pytest.raises(ValueError):
        F.open_one(conn, cfg, D, sid, 1, how="tap", by=BY)                                 # outside a write


def test_a_review_only_session_has_no_focus_to_move(conn, cfg):
    tasks(conn, 3)
    sid = S.start(conn, "Desk")[0]["id"]
    conn.commit()
    for fn, a in ((F.open_one, (1,)), (F.goto, (1,))):
        with pytest.raises(ValueError):
            inw(conn, fn, cfg, D, sid, *a, **({"how": "tap"} if fn is F.open_one else {}), by=BY)
    with pytest.raises(ValueError):
        inw(conn, F.begin_list, cfg, D, sid, {"keys": ["t:1"]}, by=BY)
    assert row(conn, sid)["walks_open"] == 0 and cur(conn, cfg, sid) is None
    assert inw(conn, F.heard, sid, "1.1") is False
    S.stop(conn, sid, "stopped")
    conn.commit()
    sid = assist(conn)
    S.stop(conn, sid, "stopped")
    conn.commit()
    with pytest.raises(ValueError):
        inw(conn, F.open_one, cfg, D, sid, 1, how="tap", by=BY)                           # an ended session


def test_back_to_review_keeps_the_working_list_and_ends_the_walk_of_one(conn, cfg):
    tasks(conn)
    sid = assist(conn)
    a = listed(conn, cfg, sid, [1, 2, 3])
    inw(conn, F.heard, sid, a["token"])
    o = one(conn, cfg, sid, 7)
    inw(conn, F.to_review, sid)
    r = row(conn, sid)
    assert (r["mode"], r["walk_id"], r["list_walk_id"], r["walks_open"]) == ("review", None, a["walk_id"], 1)
    assert walk.row(conn, o["walk_id"])["end_why"] == "replaced" and walk.row(conn, a["walk_id"])["ended_at"] is None
    assert cur(conn, cfg, sid) is None and F.task_id(conn, cfg, D, sid) is None
    got = inw(conn, F.goto, cfg, D, sid, 3, by=BY)                                         # coming back: the working list's place
    assert got["key"] == "t:3" and cur(conn, cfg, sid)["walk_id"] == a["walk_id"] and row(conn, sid)["mode"] == "assist"


def test_focus_reads_never_write(conn, cfg, tmp_path):
    tasks(conn)
    sid = assist(conn)
    a = listed(conn, cfg, sid, [1, 2, 3])
    inw(conn, F.heard, sid, a["token"])
    ro = connect(tmp_path / "t.db")
    ro.execute("PRAGMA query_only = ON")
    before = conn.total_changes
    assert F.current(ro, cfg, D, sid) == F.current(conn, cfg, D, sid) and F.current(ro, cfg, D, sid)["heard"]
    assert F.task_id(ro, cfg, D, sid) == 1 and F.read_out(ro, cfg, D, sid, 1) is True
    assert F.current(ro, cfg, D, 4242) is None and not ro.in_transaction
    assert conn.total_changes == before


# --- the ends of a session's walks --------------------------------------------------------------------------------------

def _ago(minutes):
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).replace(microsecond=0).isoformat()


def _walking(conn, cfg) -> tuple[int, list[int]]:
    sid = assist(conn)
    a = listed(conn, cfg, sid, [1, 2, 3])
    o = one(conn, cfg, sid, 5)
    return sid, [a["walk_id"], o["walk_id"]]


def _ended(conn, sid, wids):
    assert row(conn, sid)["walks_open"] == 0
    assert [walk.row(conn, w)["end_why"] for w in wids] == ["session_ended"] * len(wids)


def test_every_end_of_a_session_ends_its_walks(conn, cfg, tmp_path):
    tasks(conn)
    sid, wids = _walking(conn, cfg)                                                          # stop
    assert S.stop(conn, sid, "stopped")
    assert conn.in_transaction
    conn.commit()
    _ended(conn, sid, wids)
    sid, wids = _walking(conn, cfg)                                                          # a start taking over
    S.start(conn, "Phone")
    conn.commit()
    _ended(conn, sid, wids)
    S.stop(conn, S.live(conn)["id"], "stopped")
    conn.commit()
    sid, wids = _walking(conn, cfg)                                                          # a start after idle
    conn.execute("UPDATE aloud_sessions SET last_at = ? WHERE id = ?", (_ago(31), sid))
    conn.commit()
    S.start(conn, "Desk")
    conn.commit()
    assert row(conn, sid)["end_why"] == "idle"
    _ended(conn, sid, wids)
    S.stop(conn, S.live(conn)["id"], "stopped")
    conn.commit()
    sid, wids = _walking(conn, cfg)                                                          # a service start
    from factotum.api import create_app
    create_app(cfg, db_path=str(tmp_path / "t.db"))
    assert row(conn, sid)["end_why"] == "restart"
    _ended(conn, sid, wids)
    sid, wids = _walking(conn, cfg)                                                          # an orphan: ended, walks left open
    conn.execute("UPDATE aloud_sessions SET ended_at = ?, end_why = 'stopped' WHERE id = ?", (_ago(1), sid))
    conn.commit()
    assert row(conn, sid)["walks_open"] == 1
    assert S.end_live(conn, "restart") == 0
    conn.commit()
    _ended(conn, sid, wids)
    assert inw(conn, F.end_walks, sid) == 0                                                # idempotent
    assert S.stop(conn, sid, "stopped") is False


def test_the_end_of_the_walks_is_in_the_sessions_own_transaction(conn, cfg):
    tasks(conn)
    sid, wids = _walking(conn, cfg)
    begin_write(conn)
    assert S.stop(conn, sid, "stopped")
    conn.rollback()                                                                         # the caller's rollback takes both back
    r = row(conn, sid)
    assert r["ended_at"] is None and r["walks_open"] == 1 and all(walk.row(conn, w)["ended_at"] is None for w in wids[1:])
    with pytest.raises(ValueError):
        F.end_walks(conn, sid)                                                              # outside a write


def test_end_live_on_a_database_with_no_session_or_only_defaults(conn, cfg, tmp_path):
    assert S.end_live(conn, "restart") == 0
    conn.commit()
    S.start(conn, "Desk")
    conn.commit()
    n = []
    conn.set_trace_callback(n.append)
    try:
        assert S.end_live(conn, "restart") == 1
    finally:
        conn.set_trace_callback(None)
    conn.commit()
    assert sum("FROM aloud_sessions WHERE walks_open = 1" in x for x in n) == 1 and not any(re.search(r"\bwalks\b", x) for x in n)


# --- the tray's Apply ----------------------------------------------------------------------------------------------------

def test_a_list_item_set_for_later_stays_decided_after_an_apply(conn, cfg):
    """Design §9.3, through tray.apply end to end: the Later decided in the list stays decided once applied, an own Pin
    of the list reads not changed, and the one of the same session is told too (both kinds)."""
    tasks(conn)
    sid = assist(conn)
    a = listed(conn, cfg, sid, [1, 2, 3])
    conn.execute("UPDATE walks SET started_at = ? WHERE id = ?", (START, a["walk_id"]))
    conn.commit()
    walk.decide(conn, cfg, D, a["walk_id"], "t:2", "later", args={"until": "2026-11-23"}, origin="said", by=BY)
    walk.decide(conn, cfg, D, a["walk_id"], "t:3", "pin", origin="said", by=BY)
    conn.commit()
    o = one(conn, cfg, sid, 7)
    walk.decide(conn, cfg, D, o["walk_id"], "t:7", "done", origin="said", by=BY)
    conn.commit()
    res = tray.apply(conn, cfg, D, cause={"applied_by": "page"})
    conn.execute("UPDATE batches SET applied_at = '2026-11-19T09:00:00+00:00' WHERE id = ?", (res["batch_id"],))
    conn.commit()
    assert get_task(conn, 2)["snoozed_until"] == "2026-11-23" and get_task(conn, 3)["top_rank"]
    snap = walk.snapshot(conn, cfg, D, a["walk_id"])
    assert [(i["key"], i["state"], i["changed"]) for i in snap["items"]] == \
        [("t:1", "waiting", False), ("t:2", "decided", False), ("t:3", "waiting", False)]
    assert {i["key"]: i["done_batch_id"] for i in walk.items(conn, o["walk_id"])} == {"t:7": res["batch_id"]}
    batches.undo(conn, res["batch_id"])
    conn.commit()
    assert walk.snapshot(conn, cfg, D, a["walk_id"])["items"][1]["state"] == "waiting"


def test_an_apply_tells_reviews_walk_even_when_a_session_walk_fails(conn, cfg, world_review, monkeypatch, capsys):
    """Each in its own savepoint: a session walk that fails is passed over with one line and Review's follow-up stands;
    Review's that fails leaves the session walks told. Neither fails the Apply."""
    sid = assist(conn)
    a = listed(conn, cfg, sid, [8, 9])
    walk.decide(conn, cfg, D, a["walk_id"], "t:8", "later", args={"until": "2026-11-23"}, origin="said", by=BY)
    conn.commit()
    p = P.live(conn)
    P.decide(conn, cfg, D, p["id"], "t:1", "keep", origin="page", by="page · Desk")
    conn.commit()

    def boom(*a, **k):
        raise RuntimeError("Task number 8 is secret")
    real = SW.source
    monkeypatch.setattr(SW, "source", boom)
    res = tray.apply(conn, cfg, D, cause={"applied_by": "page"})
    assert res["batch_id"] and not conn.in_transaction
    assert {i["key"]: i["done_batch_id"] for i in walk.items(conn, p["id"])}["t:1"] == res["batch_id"]
    assert {i["key"]: i["done_batch_id"] for i in walk.items(conn, a["walk_id"])}["t:8"] is None
    err = capsys.readouterr().err
    assert "RuntimeError" in err and "secret" not in err
    monkeypatch.setattr(SW, "source", real)
    walk.decide(conn, cfg, D, a["walk_id"], "t:9", "later", args={"until": "2026-11-24"}, origin="said", by=BY)
    P.decide(conn, cfg, D, p["id"], "t:2", "keep", origin="page", by="page · Desk")
    conn.commit()
    monkeypatch.setattr(P, "after_apply", boom)
    res2 = tray.apply(conn, cfg, D, cause={"applied_by": "page"})
    assert {i["key"]: i["done_batch_id"] for i in walk.items(conn, a["walk_id"])}["t:9"] == res2["batch_id"]
    assert {i["key"]: i["done_batch_id"] for i in walk.items(conn, p["id"])}["t:2"] is None


def test_an_apply_tells_no_session_walk_when_no_session_has_walks_open(conn, cfg, world_review, monkeypatch):
    sid = assist(conn)
    a = listed(conn, cfg, sid, [8, 9])
    walk.decide(conn, cfg, D, a["walk_id"], "t:8", "later", args={"until": "2026-11-23"}, origin="said", by=BY)
    conn.commit()
    conn.execute("UPDATE aloud_sessions SET walks_open = 0")                               # as if nothing were open
    conn.commit()
    calls = []
    real = walk.after_apply
    monkeypatch.setattr(walk, "after_apply", lambda *a, **k: calls.append(k.get("kinds")) or real(*a, **k))
    tray.apply(conn, cfg, D, cause={"applied_by": "page"})
    assert calls == [("review",)]
    conn.execute("UPDATE aloud_sessions SET walks_open = 1")
    conn.commit()
    walk.decide(conn, cfg, D, a["walk_id"], "t:9", "later", args={"until": "2026-11-24"}, origin="said", by=BY)
    conn.commit()
    tray.apply(conn, cfg, D, cause={"applied_by": "page"})
    assert calls[1:] == [("review",), SW.KINDS] and SW.KINDS == ("list", "one")


def test_end_walks_on_a_session_with_no_walks_open_calls_no_walk_function(conn, cfg, monkeypatch):
    tasks(conn, 3)
    sid = assist(conn)
    a = listed(conn, cfg, sid, [1, 2])
    conn.execute("UPDATE aloud_sessions SET walks_open = 0 WHERE id = ?", (sid,))           # a live list, but nothing says so
    conn.commit()
    calls = []
    for name in ("end_session", "of_session", "live", "end"):
        real = getattr(walk, name)
        monkeypatch.setattr(walk, name, lambda *x, _n=name, _r=real, **k: calls.append(_n) or _r(*x, **k))
    assert inw(conn, F.end_walks, sid) == 0 and calls == []
    assert walk.row(conn, a["walk_id"])["ended_at"] is None
    conn.execute("UPDATE aloud_sessions SET walks_open = 1 WHERE id = ?", (sid,))
    conn.commit()
    assert inw(conn, F.end_walks, sid) == 1 and calls == ["end_session"] and row(conn, sid)["walks_open"] == 0


# --- fix round 1 ----------------------------------------------------------------------------------------------------------

def _ag(conn, sid, **kw):
    begin_write(conn)
    try:
        S.assistant_guard(conn, sid, nonce="n1", **kw)
        return None
    except S.Dropped as e:
        return e.why
    finally:
        conn.rollback()


def test_assist_mode_fails_closed_when_a_caller_forgets_the_token(conn, cfg, world_review):
    """Important 1: the measured sequence (a Claude turn opened WITHOUT focus=, the model then bringing t:9 into focus) and a
    guard with no token are `moved` in Assist mode; Review mode on an assist-capable row keeps today's answers."""
    sid = assist(conn)
    t = one(conn, cfg, sid, 5)["token"]
    inw(conn, F.heard, sid, t)
    conn.execute("UPDATE aloud_sessions SET claude_nonce = 'n1' WHERE id = ?", (sid,))
    seq, presses = turn(conn, sid, "t:5")
    inw(conn, S.open_claude, sid, seq, presses, "t:5")                                      # focus= forgotten
    inw(conn, F.open_one, cfg, D, sid, 9, how="model", by=BY)
    assert _ag(conn, sid, front_bound=False, need_heard=True) == "moved"
    assert _ag(conn, sid, front_bound=True, need_heard=False) == "moved"
    assert dropped(conn, sid, seq, presses, None) == "moved" and dropped(conn, sid, seq, presses, "t:9") == "moved"
    assert dropped(conn, sid, seq - 1, presses, None) == "newer"                             # the earlier checks still come first
    inw(conn, F.to_review, sid)                                                              # Review mode, assist_ok 1: today's guard
    assert (row(conn, sid)["mode"], row(conn, sid)["assist_ok"]) == ("review", 1)
    front = S.front_of(conn)
    seq, presses = turn(conn, sid, front)
    assert dropped(conn, sid, seq, presses, front) is None and dropped(conn, sid, seq, presses, None) is None
    assert dropped(conn, sid, seq, presses, "t:404") == "moved"
    inw(conn, S.open_claude, sid, seq, presses, front)
    assert _ag(conn, sid, front_bound=True, need_heard=True) is None


def _statements(conn, fn) -> list[str]:
    n = []
    begin_write(conn)
    conn.set_trace_callback(n.append)
    try:
        fn()
    finally:
        conn.set_trace_callback(None)
        conn.rollback()
    return n


def test_review_modes_guard_runs_the_statements_it_ran_before(conn, cfg, world_review):
    """The token-None path for a Review-mode row is 66b5005's (bb3ab54's) statement for statement: measured there, 3 with a
    front and 1 without; `assistant_guard` 6 and 4. The fail-closed check reads `mode` from the row in hand."""
    for mode in (None, "review"):
        sid = S.start(conn, "Desk", mode=mode)[0]["id"]
        conn.execute("UPDATE aloud_sessions SET claude_nonce = 'n1' WHERE id = ?", (sid,))
        conn.commit()
        seq, presses = turn(conn, sid, "t:1")
        inw(conn, S.open_claude, sid, seq, presses, "t:1")
        assert len(_statements(conn, lambda: S.guard(conn, sid, seq, presses, "t:1"))) == 3
        assert len(_statements(conn, lambda: S.guard(conn, sid, seq, presses, None))) == 1
        assert len(_statements(conn, lambda: S.assistant_guard(conn, sid, front_bound=True, nonce="n1"))) == 6
        assert len(_statements(conn, lambda: S.assistant_guard(conn, sid, front_bound=False, nonce="n1"))) == 4


def test_the_models_change_waits_until_its_focus_was_heard(conn, cfg):
    """Important 3 (M12): `assistant_guard` passes `need_heard` on: a turn opened on T with T not yet heard is `unheard`."""
    tasks(conn)
    sid = assist(conn)
    t = one(conn, cfg, sid, 5)["token"]
    conn.execute("UPDATE aloud_sessions SET claude_nonce = 'n1' WHERE id = ?", (sid,))
    seq, presses = turn(conn, sid, "t:5")
    inw(conn, S.open_claude, sid, seq, presses, "t:5", focus=t)
    assert row(conn, sid)["focus_heard"] is None
    assert _ag(conn, sid, front_bound=True, need_heard=True) == "unheard"
    assert _ag(conn, sid, front_bound=True, need_heard=False) is None
    inw(conn, F.heard, sid, t)
    assert _ag(conn, sid, front_bound=True, need_heard=True) is None


def _fault(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("Task number 5 is a secret")
    monkeypatch.setattr(walk, "end_session", boom)


def test_a_session_ends_even_when_its_walks_cannot(conn, cfg, tmp_path, monkeypatch, capsys):
    """Important 2: with `walk.end_session` failing, stop, a takeover and end_live still end the session (one type-only
    line each, `walks_open` left 1); a later start works; the next end_live with the fault gone ends the walks."""
    tasks(conn)
    real = walk.end_session
    sid, wids = _walking(conn, cfg)
    _fault(monkeypatch)
    assert S.stop(conn, sid, "stopped") is True
    conn.commit()
    r = row(conn, sid)
    assert r["ended_at"] and r["walks_open"] == 1 and all(walk.row(conn, w)["ended_at"] is None for w in wids[:1])
    err = capsys.readouterr().err
    assert err.count("\n") == 1 and "RuntimeError" in err and "secret" not in err
    assert cur(conn, cfg, sid) is None                                                     # an ended session has no focus
    two, wids2 = _walking(conn, cfg)
    s3, took = S.start(conn, "Phone")                                                      # a takeover
    conn.commit()
    assert took["id"] == two and row(conn, two)["ended_at"] and S.live(conn)["id"] == s3["id"]
    assert S.end_live(conn, "restart") == 1                                                # the orphans fail again: it still returns
    conn.commit()
    assert S.live(conn) is None and S.start(conn, "Desk")[0]["id"]                         # a later start works
    conn.commit()
    capsys.readouterr()
    monkeypatch.setattr(walk, "end_session", real)
    S.end_live(conn, "restart")
    conn.commit()
    _ended(conn, sid, wids)
    _ended(conn, two, wids2)
    from factotum.api import create_app
    sid4, wids4 = _walking(conn, cfg)
    _fault(monkeypatch)
    create_app(cfg, db_path=str(tmp_path / "t.db"))                                       # a service start with the fault: it starts
    assert row(conn, sid4)["end_why"] == "restart" and row(conn, sid4)["walks_open"] == 1
    assert "secret" not in capsys.readouterr().err


def test_a_one_live_before_a_list_ends_replaced(conn, cfg):
    """M15: begin_list ends the session's live one."""
    tasks(conn)
    sid = assist(conn)
    o = one(conn, cfg, sid, 5)
    listed(conn, cfg, sid, [1, 2])
    assert walk.row(conn, o["walk_id"])["end_why"] == "replaced"


def test_a_token_can_come_back_and_only_a_press_drops_the_turn_on_it(conn, cfg, tmp_path):
    """Minor 1 (ABA), the documented behaviour: a tap elsewhere, then the place the working list's cursor already holds,
    gives the list's old token, still heard; a turn in flight on it passes unless a press was counted."""
    tasks(conn)
    sid = assist(conn)
    a = listed(conn, cfg, sid, [1, 2, 3])
    inw(conn, F.heard, sid, a["token"])
    seq, presses = turn(conn, sid, "t:1")
    one(conn, cfg, sid, 7)
    assert cur(conn, cfg, sid)["token"] != a["token"]
    inw(conn, F.goto, cfg, D, sid, 1, by=BY)
    back = cur(conn, cfg, sid)
    assert back["token"] == a["token"] and back["heard"] is True
    assert dropped(conn, sid, seq, presses, "t:1", token=a["token"], need_heard=True) is None
    press(connect(tmp_path / "t.db"))                                                      # the routes that moved it count a press
    assert dropped(conn, sid, seq, presses, "t:1", token=a["token"], need_heard=True) == "pressed"


def test_begin_list_leaves_out_tasks_that_do_not_exist(conn, cfg):
    tasks(conn, 3)
    sid = assist(conn)
    before = conn.total_changes
    assert inw(conn, F.begin_list, cfg, D, sid, {"view": "due", "keys": ["t:404", "t:405"]}, by=BY) is None
    assert conn.total_changes == before and row(conn, sid)["walks_open"] == 0
    n = []
    begin_write(conn)
    conn.set_trace_callback(n.append)
    got = F.begin_list(conn, cfg, D, sid, {"view": "due", "keys": ["t:404", "t:2", "t:405", "t:1"], "tray_rev": 0}, by=BY)
    conn.set_trace_callback(None)
    conn.commit()
    assert sum("FROM tasks WHERE id IN" in x for x in n) == 1                                # one statement for every key
    assert got["count"] == 2 and got["missing"] == 2 and got["key"] == "t:2"
    assert [i["key"] for i in walk.items(conn, got["walk_id"])] == ["t:2", "t:1"]
    assert json.loads(walk.row(conn, got["walk_id"])["view_json"])["missing"] == 2


def test_back_to_review_on_an_ended_session_writes_nothing(conn, cfg):
    tasks(conn)
    sid = assist(conn)
    one(conn, cfg, sid, 5)
    S.stop(conn, sid, "stopped")
    conn.commit()
    before = (conn.total_changes, row(conn, sid))
    with pytest.raises(ValueError):
        inw(conn, F.to_review, sid)
    with pytest.raises(ValueError):
        inw(conn, F.to_review, 4242)
    assert (conn.total_changes, row(conn, sid)) == before


def test_heard_drops_keys_the_list_does_not_hold(conn, cfg):
    """Minor 2, pinned for Task 7: the pending list is promoted on its token; a key it does not hold is dropped silently."""
    tasks(conn)
    sid = assist(conn)
    a = listed(conn, cfg, sid, [1, 2, 3])
    assert inw(conn, F.heard, sid, a["token"], keys=["t:2", "t:9", "x", 5]) is True
    assert row(conn, sid)["list_walk_id"] == a["walk_id"] and row(conn, sid)["pending_walk_id"] is None
    assert [bool(i["read_at"]) for i in walk.items(conn, a["walk_id"])] == [False, True, False]


def test_an_applys_cost_does_not_grow_with_the_walks_of_ended_sessions(conn, cfg):
    """Item 6: an Apply reads one statement for the ended walks, and a walk only when its own record still holds a row
    in the tray; walks of ended sessions are never read, however many."""
    tasks(conn)

    def apply_count():
        sid = assist(conn)
        a = listed(conn, cfg, sid, [1, 2])
        walk.decide(conn, cfg, D, a["walk_id"], "t:2", "pin", origin="said", by=BY)
        conn.commit()
        n = []
        conn.set_trace_callback(n.append)
        try:
            tray.apply(conn, cfg, D, keys=["2:top"], cause={"applied_by": "page"})      # the list's own row only
        finally:
            conn.set_trace_callback(None)
        batches.undo(conn, conn.execute("SELECT MAX(id) FROM batches").fetchone()[0])
        conn.commit()
        S.stop(conn, sid, "stopped")
        conn.commit()
        return len(n)
    base = apply_count()
    for _ in range(50):                                                                    # ended sessions, each with ended ones holding records
        sid = assist(conn)
        for t in (3, 4, 5):
            o = one(conn, cfg, sid, t)
            walk.decide(conn, cfg, D, o["walk_id"], f"t:{t}", "longterm", origin="said", by=BY)
            conn.commit()
        S.stop(conn, sid, "stopped")
        conn.commit()
    assert conn.execute("SELECT COUNT(*) FROM walks WHERE ended_at IS NOT NULL AND own_json IS NOT NULL").fetchone()[0] >= 150
    assert {k for k, _, _ in tray.read(conn)["entries"]} == {"3:lt", "4:lt", "5:lt"}     # rows of ended sessions, still staged
    assert apply_count() == base
    sid = assist(conn)                                                                      # in a live session: ended ones applied already cost nothing
    for t in (3, 4, 5, 6):
        o = one(conn, cfg, sid, t)
        walk.decide(conn, cfg, D, o["walk_id"], f"t:{t}", "longterm", origin="said", by=BY)
        conn.commit()
    tray.apply(conn, cfg, D, cause={"applied_by": "page"})
    a = listed(conn, cfg, sid, [1, 2])
    walk.decide(conn, cfg, D, a["walk_id"], "t:2", "pin", origin="said", by=BY)
    conn.commit()
    n = []
    conn.set_trace_callback(n.append)
    tray.apply(conn, cfg, D, keys=["2:top"], cause={"applied_by": "page"})
    conn.set_trace_callback(None)
    assert len(n) == base                                                                   # four ended ones with nothing staged: free


# --- fix round 2: three tests the re-review's mutants asked for ----------------------------------------------------------

def test_a_fresh_assist_session_with_nothing_in_focus_fails_closed(conn, cfg, world_review):
    """F01: in Assist mode with no walk begun yet (`walk_id` NULL) a guard with no token is `moved` all the same."""
    sid = assist(conn)
    assert row(conn, sid)["mode"] == "assist" and row(conn, sid)["walk_id"] is None
    conn.execute("UPDATE aloud_sessions SET claude_nonce = 'n1' WHERE id = ?", (sid,))
    front = S.front_of(conn)
    seq, presses = turn(conn, sid, front)
    assert dropped(conn, sid, seq, presses, front) == "moved" and dropped(conn, sid, seq, presses, None) == "moved"
    inw(conn, S.open_claude, sid, seq, presses, front)
    assert _ag(conn, sid, front_bound=True, need_heard=False) == "moved"
    assert _ag(conn, sid, front_bound=False, need_heard=False) == "moved"


def _second_close_fails(monkeypatch):
    real, calls = walk._close, []

    def close(conn, walk_id, why):
        calls.append(walk_id)
        if len(calls) == 2:
            raise RuntimeError("Task number 5 is a secret")
        return real(conn, walk_id, why)
    monkeypatch.setattr(walk, "_close", close)
    return calls


def test_a_walks_end_that_fails_halfway_keeps_none_of_it(conn, cfg, monkeypatch):
    """F04: the end of the first walk is rolled back with the second's failure: both stay live, walks_open 1."""
    tasks(conn)
    sid, wids = _walking(conn, cfg)
    assert [walk.row(conn, w)["ended_at"] for w in wids] == [None, None]
    calls = _second_close_fails(monkeypatch)
    assert S.stop(conn, sid, "stopped") is True
    conn.commit()
    assert len(calls) == 2 and row(conn, sid)["ended_at"] and row(conn, sid)["walks_open"] == 1
    assert [walk.row(conn, w)["ended_at"] for w in wids] == [None, None]


def test_a_failed_walks_end_releases_its_savepoint(conn, cfg, monkeypatch):
    """F02: after the rollback the savepoint is released (a second RELEASE has nothing to release), and the caller's
    transaction goes on: a further write in it commits."""
    tasks(conn)
    sid, wids = _walking(conn, cfg)
    _second_close_fails(monkeypatch)
    begin_write(conn)
    assert S.stop(conn, sid, "stopped") is True
    with pytest.raises(sqlite3.OperationalError, match="no such savepoint"):
        conn.execute("RELEASE aloud_end_walks")
    assert conn.in_transaction
    conn.execute("UPDATE tasks SET name = 'Written after' WHERE id = 1")
    conn.commit()
    assert get_task(conn, 1)["name"] == "Written after" and row(conn, sid)["ended_at"] and row(conn, sid)["walks_open"] == 1
