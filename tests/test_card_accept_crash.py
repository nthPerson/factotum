"""An accepted card that no undo can find (the open point of the assistant's stage 3): `cards.accept` wrote the card as
accepted with `batch_id` NULL inside the batch's transaction, `batches.apply` committed it, and a second commit stored the
batch's id. A crash between the two left an accepted card whose own column named no batch. Now the card's `batch_id` rides
in the batch's own transaction (`batches.apply(before_commit=...)`), so after a crash or an exception at any point of an
accept either nothing happened (the card waits as it was, no task, no batch) or the card is accepted AND its `batch_id`
column names its batch. Also: a reopen after History's undo sets the card's reminder again."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta

import pytest

from conftest import FIXTURE
from factotum import batches, cards, config as C, ripple
from factotum.db import begin_write, connect, init_db, one, rows

TODAY = date(2026, 11, 24)
HERE = datetime(2026, 11, 24, 8, 0)
BODY = {"name": "Ring the locksmith", "due": "2026-11-27", "reminders": [{"fire_at": "2026-11-26T09:00"}]}


class Crash(BaseException):
    """The process ends: no handler of the code under test runs (it is not an Exception)."""


class Crashy:
    """The real connection, but its commit number `at` (0-based) ends the process before it commits."""

    def __init__(self, real, at: int):
        self._c, self._left = real, at

    def commit(self):
        if self._left == 0:
            raise Crash()
        self._left -= 1
        self._c.commit()

    def __getattr__(self, name):
        return getattr(self._c, name)


@pytest.fixture
def cfg():
    return C.load(FIXTURE)


def _db(tmp_path):
    c = connect(tmp_path / "t.db")
    init_db(c)
    return c


def _make(c, cfg, body=BODY):
    begin_write(c)
    cid = cards.make(c, "task", title=body["name"], body=body, made_by="assistant", cfg=cfg, now=HERE)
    c.commit()
    return cid


def _state(c, cid):
    """The card's raw row, the task its accept made, and every batch whose cause names the card."""
    raw = one(c, "SELECT state, batch_id, rev FROM cards WHERE id = ?", (cid,))
    task = one(c, "SELECT id, status FROM tasks WHERE source_key = ?", (f"card:{cid}",))
    named = [r["id"] for r in rows(c, "SELECT id, cause_json FROM batches") if r["cause_json"] and json.loads(r["cause_json"]).get("card") == cid]
    return dict(raw), (dict(task) if task else None), named


def _nothing_or_whole(c, cid):
    """The invariant: nothing happened, or the card is accepted and its own column names its batch."""
    raw, task, named = _state(c, cid)
    if raw["state"] == "waiting":
        assert (raw["batch_id"], raw["rev"], task, named) == (None, 1, None, []), (raw, task, named)
        assert cards.get(c, cid)["state"] == "waiting"
        return "nothing"
    assert raw["state"] == "accepted" and task is not None and task["status"] == "open"
    assert named == [raw["batch_id"]], (raw, named)
    return "whole"


def test_a_crash_at_any_commit_of_an_accept_leaves_nothing_or_the_whole_accept(tmp_path, cfg):
    seen = set()
    for at in range(6):
        path = tmp_path / f"a{at}"
        path.mkdir()
        c = _db(path)
        cid = _make(c, cfg)
        try:
            cards.accept(Crashy(c, at), cfg, cid, how="tap", rev=1, today=TODAY, now=HERE)
        except Crash:
            pass
        c.close()                                               # the process ended: what was not committed is gone
        c = connect(path / "t.db")
        got = _nothing_or_whole(c, cid)
        seen.add(got)
        if got == "whole":
            raw = _state(c, cid)[0]
            u = cards.undo_decision(c, cid, rev=raw["rev"])      # the card's own undo finds the batch by its column
            assert u["status"] == "undone" and cards.get(c, cid)["state"] == "waiting"
        c.close()
    assert seen == {"nothing", "whole"}


def test_a_crash_after_every_change_was_skipped_leaves_the_card_waiting(tmp_path, cfg, monkeypatch):
    """Every change skipped (here: the create refused): before, the card's accepted write was committed with no batch and a
    second commit put it back; a crash between them left an accepted card with no task. Now nothing is committed."""
    def refuse(conn, cur, ch, batch_id, source, today, undo, skipped, created, refs):
        skipped.append({"task_id": None, "why": "refused here"})
        return 0
    monkeypatch.setattr(batches, "_create", refuse)
    for at in range(3):
        path = tmp_path / f"s{at}"
        path.mkdir()
        c = _db(path)
        cid = _make(c, cfg)
        try:
            cards.accept(Crashy(c, at), cfg, cid, how="tap", rev=1, today=TODAY, now=HERE)
        except Crash:
            pass
        except ValueError as e:
            assert str(e) == "refused here"
        c.close()
        c = connect(path / "t.db")
        assert _nothing_or_whole(c, cid) == "nothing"
        c.close()


def test_every_change_skipped_raises_and_changes_nothing(tmp_path, cfg, monkeypatch):
    c = _db(tmp_path)
    cid = _make(c, cfg)
    monkeypatch.setattr(batches, "_create", lambda conn, cur, ch, *a: (a[4].append({"task_id": None, "why": "refused here"}), 0)[1])
    with pytest.raises(ValueError, match="refused here"):
        cards.accept(c, cfg, cid, how="tap", rev=1, today=TODAY, now=HERE)
    assert not c.in_transaction and _nothing_or_whole(c, cid) == "nothing"
    assert one(c, "SELECT COUNT(*) AS n FROM batches")["n"] == 0
    monkeypatch.undo()
    r = cards.accept(c, cfg, cid, how="tap", rev=1, today=TODAY, now=HERE)          # the same rev still accepts
    assert r["status"] == "made" and _nothing_or_whole(c, cid) == "whole"


@pytest.mark.parametrize("where", ["create", "ripple", "card_write"])
def test_an_exception_at_each_step_leaves_nothing(tmp_path, cfg, monkeypatch, where):
    c = _db(tmp_path)
    cid = _make(c, cfg)

    def boom(*a, **k):
        raise RuntimeError("boom")
    if where == "create":
        monkeypatch.setattr(batches, "_create", boom)
    elif where == "ripple":
        monkeypatch.setattr(ripple, "enqueue", boom)
    else:
        real = cards._link_batch
        monkeypatch.setattr(cards, "_link_batch", lambda *a, **k: (real(*a, **k), boom())[1])
    with pytest.raises(RuntimeError):
        cards.accept(c, cfg, cid, how="tap", rev=1, today=TODAY, now=HERE)
    assert not c.in_transaction and _nothing_or_whole(c, cid) == "nothing"
    assert one(c, "SELECT COUNT(*) AS n FROM tasks")["n"] == 0


def test_an_accept_its_history_undo_and_the_reopen_as_before(tmp_path, cfg):
    c = _db(tmp_path)
    cid = _make(c, cfg)
    r = cards.accept(c, cfg, cid, how="said", rev=1, today=TODAY, session_id=3, device="phone", now=HERE)
    assert r["status"] == "made" and r["reminder_not_set"] is False and not c.in_transaction
    raw = _state(c, cid)[0]
    assert (raw["state"], raw["batch_id"], raw["rev"]) == ("accepted", r["batch_id"], 2)
    assert json.loads(one(c, "SELECT cause_json FROM batches WHERE id = ?", (r["batch_id"],))["cause_json"]) == \
        {"card": cid, "applied_by": "said", "session": 3}
    assert batches.undo(c, r["batch_id"])["undone"]                                  # History's undo
    assert cards.get(c, cid)["state"] == "waiting"
    assert [x["status"] for x in rows(c, "SELECT status FROM reminders WHERE task_id = ?", (r["task_id"],))] == ["cancelled"]
    r2 = cards.accept(c, cfg, cid, how="tap", rev=2, today=TODAY, now=HERE)
    assert r2["status"] == "reopened" and r2["task_id"] == r["task_id"] and _state(c, cid)[0]["batch_id"] == r2["batch_id"]
    # the reopen sets the card's reminder again, so it no longer answers reminder_not_set
    assert r2["reminder_not_set"] is False
    rem = [dict(x) for x in rows(c, "SELECT fire_at, label, repeat, status FROM reminders WHERE task_id = ? ORDER BY id", (r["task_id"],))]
    assert rem == [{"fire_at": "2026-11-26T09:00", "label": None, "repeat": None, "status": "cancelled"},
                   {"fire_at": "2026-11-26T09:00", "label": None, "repeat": None, "status": "pending"}]
    u = cards.undo_decision(c, cid, rev=3)                                            # the card's own undo takes the reminder back too
    assert u["status"] == "undone" and cards.get(c, cid)["state"] == "waiting"
    assert [x["status"] for x in rows(c, "SELECT status FROM reminders WHERE task_id = ?", (r["task_id"],))] == ["cancelled", "cancelled"]
    assert one(c, "SELECT status FROM tasks WHERE id = ?", (r["task_id"],))["status"] == "dropped"


def test_a_reopen_after_the_reminders_time_passed_still_says_so(tmp_path, cfg):
    c = _db(tmp_path)
    cid = _make(c, cfg)
    r = cards.accept(c, cfg, cid, how="tap", rev=1, today=TODAY, now=HERE)
    batches.undo(c, r["batch_id"])
    r2 = cards.accept(c, cfg, cid, how="tap", rev=2, today=TODAY, now=datetime(2026, 11, 26, 9, 30))
    assert r2["status"] == "reopened" and r2["reminder_not_set"] is True
    assert [x["status"] for x in rows(c, "SELECT status FROM reminders WHERE task_id = ?", (r["task_id"],))] == ["cancelled"]


def test_other_callers_of_apply_commit_as_before(tmp_path):
    """`before_commit` is optional: without it apply commits exactly as it did."""
    c = _db(tmp_path)
    res = batches.apply(c, [{"op": "create", "fields": {"name": "A made-up task"}}], "ui", TODAY)
    assert res["batch_id"] is not None and not c.in_transaction
    seen = []
    res2 = batches.apply(c, [{"op": "set", "task_id": res["created"][0], "fields": {"name": "Renamed"}}], "ui", TODAY,
                         before_commit=lambda cur, bid, created, skipped: seen.append((c.in_transaction, bid, created)))
    assert seen == [(True, res2["batch_id"], [])] and not c.in_transaction
    seen.clear()
    res3 = batches.apply(c, [{"op": "set", "task_id": 999, "fields": {"name": "x"}}], "ui", TODAY,
                         before_commit=lambda cur, bid, created, skipped: seen.append(bid))
    assert res3["batch_id"] is None and seen == [None]
