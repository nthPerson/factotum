"""The assistant, stage 3, Task 1: a session's `list` walk steps as Review's pass does once asked (`walk.step`), through a
per-row hook (`Kind.steps_when`) that Review's kind never has, so Review's path never reads it (Planner's calls 1 to 3, 7)."""
import dataclasses
import re

import pytest

from stage4_helpers import mk
from test_walk_engine import BY as RBY, review_world

import review_parity as RP
from factotum import batches, kinds, review_pass, session_walks as S, tray, walk  # noqa: F401  (kinds: every kind registered)
from factotum.db import now_iso

from test_session_walks import TODAY, BY, begin, decide, put, rows_of


def tasks(conn, n=4):
    for i in range(1, n + 1):
        mk(conn, i, name=f"Task number {i}")


def row(conn, wid):
    return walk.row(conn, wid)


def front(conn, wid):
    return walk.front(conn, wid)


def step(conn, cfg, wid, **kw):
    out = walk.step(conn, cfg, TODAY, wid, by=BY, **kw)
    conn.commit()
    return out


def move(conn, cfg, wid, to, **kw):
    out = walk.move(conn, cfg, TODAY, wid, to, by=BY, **kw)
    conn.commit()
    return out


def done_put(conn, tid):
    put(conn, str(tid), {"task_id": tid, "op": "done", "fields": {}, "label": "done"}, f"t:{tid}")


def test_a_list_does_not_step_until_asked(conn, cfg):
    tasks(conn, 3)
    wid = begin(conn, cfg, "list", ["t:1", "t:2", "t:3"])
    assert row(conn, wid)["stepping"] == 0
    for to in ("next", "back", "first", "continue"):
        before = (row(conn, wid)["rev"], conn.total_changes)
        with pytest.raises(walk.Refused) as e:
            walk.move(conn, cfg, TODAY, wid, to, from_key="t:1", by=BY)
        conn.rollback()
        assert str(e.value) == S.WORDS["no_move"] and (row(conn, wid)["rev"], conn.total_changes) == before
    out = decide(conn, cfg, wid, "t:1", "done")                    # a decision before stepping leaves the cursor
    assert out["advanced"] is False and front(conn, wid) == "t:1"


def test_step_brings_the_first_undecided_in_front(conn, cfg):
    tasks(conn, 3)
    done_put(conn, 2)                                              # b decided in the tray
    wid = begin(conn, cfg, "list", ["t:1", "t:2", "t:3"])
    move(conn, cfg, wid, "goto", key="t:2")                        # the focus on b, the decided one
    r0 = row(conn, wid)
    out = step(conn, cfg, wid)
    r = row(conn, wid)
    assert out == {"stepping": True, "state": "item", "cursor_key": "t:1", "left": 2, "total": 3}
    assert (r["stepping"], r["looked"], r["lap"], r["cursor_key"], r["state"]) == (1, 1, 0, "t:1", "item")
    assert r["cursor_rev"] == r0["cursor_rev"] + 1 and r["rev"] == r0["rev"] + 1
    assert S.LIST.moves(r) == ("goto", "end", "next", "back", "first", "continue")
    # a decided too: step again from the top skips a and b and lands on c
    done_put(conn, 1)
    out = step(conn, cfg, wid)
    assert out["cursor_key"] == "t:3" and out["left"] == 1 and front(conn, wid) == "t:3"
    # step with the first undecided already in front: the cursor does not move, so cursor_rev does not rise
    r1 = row(conn, wid)
    step(conn, cfg, wid)
    r2 = row(conn, wid)
    assert r2["cursor_rev"] == r1["cursor_rev"] and r2["rev"] == r1["rev"] + 1
    # nothing undecided: the end
    done_put(conn, 3)
    out = step(conn, cfg, wid)
    assert out == {"stepping": True, "state": "end", "cursor_key": None, "left": 0, "total": 3}
    assert row(conn, wid)["state"] == "end"


def test_step_starts_from_the_top_not_at_the_focus(conn, cfg):
    tasks(conn, 3)
    wid = begin(conn, cfg, "list", ["t:1", "t:2", "t:3"])
    move(conn, cfg, wid, "goto", key="t:3")                        # the focus on an undecided task further down
    assert step(conn, cfg, wid)["cursor_key"] == "t:1" and front(conn, wid) == "t:1"


def test_step_passes_over_closed_items(conn, cfg):
    tasks(conn, 3)
    batches.apply(conn, [{"op": "drop", "task_id": 1}], "ui", TODAY)
    wid = begin(conn, cfg, "list", ["t:1", "t:2", "t:3"])
    assert front(conn, wid) == "t:1"                               # first_in_front: the closed first key
    assert step(conn, cfg, wid)["cursor_key"] == "t:2"


def test_next_marks_passed_and_comes_round(conn, cfg):
    tasks(conn, 3)
    wid = begin(conn, cfg, "list", ["t:1", "t:2", "t:3"])
    step(conn, cfg, wid)
    assert move(conn, cfg, wid, "next", from_key="t:1") == {"moved": True}
    assert front(conn, wid) == "t:2"
    move(conn, cfg, wid, "next", from_key="t:2")
    assert front(conn, wid) == "t:3"
    out = move(conn, cfg, wid, "next", from_key="t:3")            # the last undecided: round to the passed ones
    assert out == {"moved": True, "came_round": True, "left": 3}
    r = row(conn, wid)
    assert r["lap"] == 1 and r["cursor_key"] == "t:1"
    assert [i["passes"] for i in walk.items(conn, wid)] == [1, 1, 1]
    snap = walk.snapshot(conn, cfg, TODAY, wid)
    assert [i["state"] for i in snap["items"]] == ["passed", "passed", "passed"] and snap["stepping"] is True
    for t in (1, 2, 3):
        done_put(conn, t)
    move(conn, cfg, wid, "next", from_key="t:1")
    assert row(conn, wid)["state"] == "end" and front(conn, wid) == "end"


def test_back_and_goto_while_stepping(conn, cfg):
    tasks(conn, 3)
    wid = begin(conn, cfg, "list", ["t:1", "t:2", "t:3"])
    step(conn, cfg, wid)
    move(conn, cfg, wid, "next", from_key="t:1")
    move(conn, cfg, wid, "next", from_key="t:2")
    batches.apply(conn, [{"op": "done", "task_id": 2}], "ui", TODAY)   # b closed meanwhile: back still reaches it
    looked = row(conn, wid)["looked"]
    assert move(conn, cfg, wid, "back", from_key="t:3") == {"moved": True} and front(conn, wid) == "t:2"
    assert row(conn, wid)["looked"] == looked                       # back is not a forward move
    assert move(conn, cfg, wid, "goto", key="t:1") == {"moved": True} and front(conn, wid) == "t:1"
    r0 = row(conn, wid)
    assert move(conn, cfg, wid, "back", from_key="t:1") == {"moved": False, "why": "first"}
    assert row(conn, wid)["rev"] == r0["rev"]


def test_a_decision_while_stepping_moves_on_and_an_edit_does_not(conn, cfg):
    tasks(conn, 3)
    wid = begin(conn, cfg, "list", ["t:1", "t:2", "t:3"])
    step(conn, cfg, wid)
    out = decide(conn, cfg, wid, "t:1", "done")
    assert out["advanced"] is True and front(conn, wid) == "t:2"
    out = decide(conn, cfg, wid, "t:2", "pin")                      # Pin stays on the item
    assert out["advanced"] is False and front(conn, wid) == "t:2" and "2:top" in rows_of(conn)
    out = decide(conn, cfg, wid, "t:2", "later", args={"until": "2026-11-23"})
    assert out["advanced"] is True and front(conn, wid) == "t:3"
    out = decide(conn, cfg, wid, "t:3", "drop")                     # the last: the end
    assert out["advanced"] is True and row(conn, wid)["state"] == "end"
    # an item reached again with back after its decision: a decision there does not move on (moves_on says no)
    move(conn, cfg, wid, "back", from_key=None)
    assert front(conn, wid) == "t:3"
    out = decide(conn, cfg, wid, "t:3", "done")
    assert out["advanced"] is False and front(conn, wid) == "t:3"


def test_the_checkpoint_after_items_per_sitting(conn, cfg):
    cfg.setdefault("lifecycle", {})["review_cap"] = 2
    assert S.LIST.cap(cfg) == review_pass._cap(cfg) == 2 and S.ONE.cap(cfg) is None
    tasks(conn, 4)
    wid = begin(conn, cfg, "list", ["t:1", "t:2", "t:3", "t:4"])
    step(conn, cfg, wid)                                            # one looked at
    move(conn, cfg, wid, "next", from_key="t:1")                    # two
    out = move(conn, cfg, wid, "next", from_key="t:2")              # the third forward move: the checkpoint
    r = row(conn, wid)
    assert out == {"moved": True} and (r["state"], r["cursor_key"], r["looked"]) == ("checkpoint", "t:3", 2)
    assert walk.snapshot(conn, cfg, TODAY, wid)["state"] == "checkpoint"
    move(conn, cfg, wid, "continue")
    r = row(conn, wid)
    assert (r["state"], r["cursor_key"], r["looked"]) == ("item", "t:3", 1)
    # a decision at the cap reaches the checkpoint too
    out = decide(conn, cfg, wid, "t:3", "done")
    assert out["advanced"] is True and row(conn, wid)["state"] == "item" and row(conn, wid)["looked"] == 2
    decide(conn, cfg, wid, "t:4", "done")                           # round to the passed ones: past the cap again
    r = row(conn, wid)
    assert (r["state"], r["cursor_key"]) == ("checkpoint", "t:1")


def test_the_checkpoint_is_reached_only_while_stepping(conn, cfg):
    cfg.setdefault("lifecycle", {})["review_cap"] = 1
    tasks(conn, 3)
    wid = begin(conn, cfg, "list", ["t:1", "t:2", "t:3"])
    for k in ("t:2", "t:3", "t:1", "t:2"):                          # goto is never a forward move: no checkpoint
        move(conn, cfg, wid, "goto", key=k)
        assert row(conn, wid)["state"] == "item"
    decide(conn, cfg, wid, "t:2", "done")
    assert row(conn, wid)["state"] == "item" and front(conn, wid) == "t:2"


def test_next_names_the_item_it_moves_from(conn, cfg):
    tasks(conn, 3)
    wid = begin(conn, cfg, "list", ["t:1", "t:2", "t:3"])
    step(conn, cfg, wid)
    r0, n0 = row(conn, wid), conn.total_changes
    for to in ("next", "back"):
        out = walk.move(conn, cfg, TODAY, wid, to, from_key="t:2", by=BY)
        conn.rollback()
        assert out == {"moved": False, "why": "moved", "by": BY}
    assert row(conn, wid)["rev"] == r0["rev"] and conn.total_changes == n0 and front(conn, wid) == "t:1"
    assert [i["passes"] for i in walk.items(conn, wid)] == [0, 0, 0]


def test_step_refuses_a_walk_that_cannot_step(conn, cfg):
    tasks(conn, 2)
    ow = begin(conn, cfg, "one", ["t:1"])
    before = (row(conn, ow)["rev"], conn.total_changes)
    with pytest.raises(ValueError, match="does not step"):
        walk.step(conn, cfg, TODAY, ow, by=BY)
    assert not conn.in_transaction and (row(conn, ow)["rev"], conn.total_changes) == before
    assert row(conn, ow)["stepping"] == 0
    with pytest.raises(walk.NoWalk):
        walk.step(conn, cfg, TODAY, 9999, by=BY)
    with pytest.raises(walk.NoWalk):                                # a one asked for as a list
        walk.step(conn, cfg, TODAY, ow, by=BY, kind="list")
    lw = begin(conn, cfg, "list", ["t:1", "t:2"], sid=8)
    walk.end(conn, lw, "finished", kind="list")
    conn.commit()
    with pytest.raises(walk.Ended):
        walk.step(conn, cfg, TODAY, lw, by=BY)
    conn.rollback()


def test_step_refuses_reviews_walk(conn, cfg):
    pcfg, v = review_world(conn, cfg)
    before = (conn.execute("SELECT rev, stepping FROM walks WHERE id = ?", (v["id"],)).fetchone(), conn.total_changes)
    with pytest.raises(ValueError, match="does not step"):
        walk.step(conn, pcfg, RP.D, v["id"], by=RBY)
    assert not conn.in_transaction
    assert (conn.execute("SELECT rev, stepping FROM walks WHERE id = ?", (v["id"],)).fetchone(), conn.total_changes) == before
    with pytest.raises(ValueError, match="does not step"):         # named by its kind too
        walk.step(conn, pcfg, RP.D, v["id"], by=RBY, kind="review")


def test_step_loses_a_race_as_stale(conn, cfg, monkeypatch):
    tasks(conn, 2)
    wid = begin(conn, cfg, "list", ["t:1", "t:2"])
    real = walk._Write.save

    def lose(self, moved=True):
        self.conn.execute("UPDATE walks SET rev = rev + 1 WHERE id = ?", (self.row["id"],))
        return real(self, moved)
    monkeypatch.setattr(walk._Write, "save", lose)
    with pytest.raises(walk.Stale, match=re.escape(S.WORDS["moved_meanwhile"])):
        walk.step(conn, cfg, TODAY, wid, by=BY)
    conn.rollback()
    assert row(conn, wid)["stepping"] == 0


def test_stepping_stamps_no_task(conn, cfg):
    tasks(conn, 4)
    put(conn, "3:top", {"task_id": 3, "op": "pin_top", "fields": {}, "label": "pin"}, None)
    cols = "SELECT id, last_offered_at, last_reviewed_at, edited_at FROM tasks ORDER BY id"
    tray_q = "SELECT * FROM tray ORDER BY key"
    before = (conn.execute(cols).fetchall(), conn.execute(tray_q).fetchall(), tray.read(conn)["rev"])
    cfg.setdefault("lifecycle", {})["review_cap"] = 2
    wid = begin(conn, cfg, "list", ["t:1", "t:2", "t:3", "t:4"])
    step(conn, cfg, wid)
    move(conn, cfg, wid, "next", from_key="t:1")
    move(conn, cfg, wid, "next", from_key="t:2")                    # the checkpoint
    move(conn, cfg, wid, "continue")
    with pytest.raises(walk.Refused):                               # keep is Review's: refused here, nothing staged
        walk.decide(conn, cfg, TODAY, wid, "t:3", "keep", origin="said", by=BY)
    conn.rollback()
    move(conn, cfg, wid, "back", from_key="t:3")
    move(conn, cfg, wid, "next", from_key="t:2")
    move(conn, cfg, wid, "next", from_key="t:3")
    move(conn, cfg, wid, "first")
    move(conn, cfg, wid, "next", from_key=front(conn, wid))
    step(conn, cfg, wid)
    assert (conn.execute(cols).fetchall(), conn.execute(tray_q).fetchall(), tray.read(conn)["rev"]) == before


def test_reviews_kind_never_reads_the_stepping_hook(conn, cfg, monkeypatch):
    assert review_pass.REVIEW.steps_when is None and review_pass.REVIEW.steps is True
    assert S.ONE.steps_when is None and S.LIST.steps_when is not None and S.LIST.steps is False
    assert S.LIST.steps_when({"stepping": 1}) is True and S.LIST.steps_when({"stepping": 0}) is False
    calls = []

    def spy(r):
        calls.append(r)
        return True
    copy = dataclasses.replace(review_pass.REVIEW, steps_when=spy)
    monkeypatch.setitem(walk.KINDS, "review", copy)
    assert walk.step in RP.live_functions()                          # the parity tripwire covers the new public function
    n0 = len(RP.TRIPPED)
    with RP.tripwired([walk.step]):
        pcfg, v = review_world(conn, cfg)
        pid = v["id"]
        for _ in range(4):
            k = review_pass.view(conn, pcfg, RP.D)["cursor_key"]
            if not k or not k.startswith("t:"):
                break
            out = review_pass.decide(conn, pcfg, RP.D, pid, k, "keep", origin="page", by=RBY)
            conn.commit()
            assert out["advanced"] is True
            k2 = review_pass.view(conn, pcfg, RP.D)["cursor_key"]
            if k2:
                review_pass.decide(conn, pcfg, RP.D, pid, k2, "pin", origin="page", by=RBY)
                conn.commit()
                review_pass.move(conn, pcfg, RP.D, pid, "next", from_key=k2, by=RBY)
                conn.commit()
        assert "factotum.walk.step" not in RP.TRIPPED[n0:]
    assert calls == []
