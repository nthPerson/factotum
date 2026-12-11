"""The assistant, stage 3, Task 2: the holding place (design §5.12, §5.15; Planner's calls 15 and 16). A task the MODEL composed
is a `cards` row, never a task and never an `evidence` row; accepting it is ONE batch (a create keyed `card:<id>`, Source
Assistant) that History's undo takes back, after which the card reads waiting again and a second accept reopens the dropped task.
Discard and its undo are compare-and-set on `rev`. Waiting cards expire after 30 days; decided ones are pruned after the
file-only `assistant.cards.keep_days`. The table is an addition: the code before it runs on a database that has it."""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

from conftest import FIXTURE
from factotum import batches, cards, chat, config as C, db as DB, review_mcp, spoken
from factotum.db import begin_write, connect, init_db, one, rows

TODAY = date(2026, 11, 24)
NOW = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)
HERE = datetime(2026, 11, 24, 8, 0)               # the owner's clock when a card is made (naive, as a reminder's fire_at is stored)
ROOT = C.ROOT
OLD = "a8b024a"                                  # the build before stage 3 (230eaa1 added only the plan: the same code)
CARD_COLS = ["id", "kind", "state", "made_at", "made_by", "session_id", "turn_seq", "task_id", "lookup_id", "title", "body_json", "others",
             "said_at", "heard_at", "decided_at", "decided_by", "decided_how", "batch_id", "rev"]


STATS_TABLES = ("stats_days", "stats_day_counts", "stats_day_tasks", "canvas_states", "task_time", "followups", "task_answers", "recordings")      # task stats 1a's eight tables
TAG_TABLES = ("task_tags", "tag_attempts", "tag_suggestions", "tag_checks")      # task stats 1b's four tables (moved on purpose)
PUBLIC_TABLES = ("highlights", "stats_publishes")     # task stats 2's two additive tables (moved on purpose)
PLAN_TABLES = ("task_plans",)                         # the planned day, stage 1: one additive table (moved on purpose)
CAL_TABLES = ("calendar_events",)                     # the Calendar tab, stage 2 (moved on purpose: a new additive table)

def _make(c, cfg, title="Call the plumber about the leak", body=None, now=HERE, **kw):
    begin_write(c)
    cid = cards.make(c, "task", title=title, body=body if body is not None else {"name": title}, made_by="assistant", cfg=cfg, now=now, **kw)
    c.commit()
    return cid


def _n(c, table):
    return c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_a_card_is_made_waiting_and_writes_no_evidence(conn, cfg):
    ev, tasks, batch = _n(conn, "evidence"), _n(conn, "tasks"), _n(conn, "batches")
    cid = _make(conn, cfg, title="  " + "A long composed name " * 6, body={"name": "x", "project": "Personal", "score": 9, "status": "done"},
                session_id=4, turn_seq=2)
    card = cards.get(conn, cid)
    assert card["state"] == "waiting" and card["rev"] == 1 and card["kind"] == "task" and card["made_by"] == "assistant"
    assert len(card["title"]) <= cards.TITLE_MAX and card["title"].startswith("A long composed name")
    assert card["others"] == 1 and card["from_others"] == ["title", "body"]
    assert card["body"] == {"name": card["title"], "project": "Personal"}            # the allowlist: the name IS the title
    assert (card["session_id"], card["turn_seq"]) == (4, 2)
    assert (_n(conn, "evidence"), _n(conn, "tasks"), _n(conn, "batches")) == (ev, tasks, batch)
    assert [c["id"] for c in cards.waiting(conn)] == [cid]
    for bad in (dict(kind="prompt"), dict(title="   "), dict(made_by="someone")):     # stage 4: finding is a kind; prompt (stage 5) not yet
        args = dict(kind="task", title="T", made_by="assistant") | bad
        with pytest.raises(ValueError):
            cards.make(conn, args.pop("kind"), body={}, cfg=cfg, **args)
    conn.rollback()


def test_accept_is_one_batch_and_undo_puts_the_card_back(conn, cfg):
    cid = _make(conn, cfg, title="Call the plumber", body={"name": "Call the plumber", "due": "2026-11-27", "reminders": [{"fire_at": "2026-11-26T09:00"}]},
                session_id=6)
    nb, ev = _n(conn, "batches"), _n(conn, "evidence")
    r = cards.accept(conn, cfg, cid, how="said", rev=1, today=TODAY, session_id=6, device="phone", now=HERE)
    assert r["reminder_not_set"] is False
    assert r["status"] == "made" and _n(conn, "batches") == nb + 1 and _n(conn, "evidence") == ev
    t = one(conn, "SELECT * FROM tasks WHERE id = ?", (r["task_id"],))
    assert (t["name"], t["due"], t["source"], t["source_key"], t["status"]) == ("Call the plumber", "2026-11-27", "Assistant", f"card:{cid}", "open")
    b = one(conn, "SELECT * FROM batches WHERE id = ?", (r["batch_id"],))
    assert b["source"] == "ui" and json.loads(b["cause_json"]) == {"card": cid, "applied_by": "said", "session": 6}
    assert one(conn, "SELECT COUNT(*) AS n FROM reminders WHERE task_id = ?", (r["task_id"],))["n"] == 1
    card = cards.get(conn, cid)
    assert (card["state"], card["rev"], card["batch_id"], card["decided_how"], card["decided_by"]) == ("accepted", 2, r["batch_id"], "said", "phone")
    assert cards.waiting(conn) == [] and not conn.in_transaction
    with pytest.raises(cards.Stale) as e:                                            # accepting twice makes one task
        cards.accept(conn, cfg, cid, how="tap", rev=2, today=TODAY)
    assert e.value.why == "not_waiting"
    with pytest.raises(cards.Stale):
        cards.accept(conn, cfg, cid, how="tap", rev=1, today=TODAY)
    assert one(conn, "SELECT COUNT(*) AS n FROM tasks WHERE source_key = ?", (f"card:{cid}",))["n"] == 1 and not conn.in_transaction
    assert batches.undo(conn, r["batch_id"])["undone"]                               # History's undo
    assert cards.get(conn, cid)["state"] == "waiting" and [c["id"] for c in cards.waiting(conn)] == [cid]
    assert one(conn, "SELECT status FROM tasks WHERE id = ?", (r["task_id"],))["status"] == "dropped"
    r2 = cards.accept(conn, cfg, cid, how="tap", rev=2, today=TODAY, draft={"name": "Call the plumber today"})
    assert r2["status"] == "reopened" and r2["task_id"] == r["task_id"] and r2["batch_id"] != r["batch_id"]
    t = one(conn, "SELECT status, name FROM tasks WHERE id = ?", (r["task_id"],))
    assert (t["status"], t["name"]) == ("open", "Call the plumber today")
    assert one(conn, "SELECT COUNT(*) AS n FROM tasks WHERE source_key = ?", (f"card:{cid}",))["n"] == 1
    assert cards.get(conn, cid)["state"] == "accepted" and cards.get(conn, cid)["rev"] == 3
    u = cards.undo_decision(conn, cid, rev=3)                                        # the card's own undo: the reopen taken back
    assert u["status"] == "undone" and cards.get(conn, cid)["state"] == "waiting"
    assert one(conn, "SELECT status FROM tasks WHERE id = ?", (r["task_id"],))["status"] == "dropped"
    with pytest.raises(cards.NoCard):
        cards.accept(conn, cfg, 999, how="tap", rev=1, today=TODAY)
    with pytest.raises(ValueError):
        cards.accept(conn, cfg, cid, how="expired", rev=4, today=TODAY)
    assert not conn.in_transaction


def test_accept_with_a_stale_rev_is_refused(conn, cfg):
    cid = _make(conn, cfg)
    begin_write(conn)
    cards.discard(conn, cid, how="tap", rev=1)
    conn.commit()
    before = {t: _n(conn, t) for t in ("tasks", "batches", "changes")}
    with pytest.raises(cards.Stale) as e:
        cards.accept(conn, cfg, cid, how="tap", rev=1, today=TODAY)
    assert e.value.why == "stale" and str(e.value) == cards.WORDS["stale"]
    assert {t: _n(conn, t) for t in ("tasks", "batches", "changes")} == before
    assert cards.get(conn, cid)["state"] == "discarded" and cards.get(conn, cid)["rev"] == 2 and not conn.in_transaction


def test_discard_and_its_undo(conn, cfg):
    cid = _make(conn, cfg)
    begin_write(conn)
    d = cards.discard(conn, cid, how="said", rev=1, device="phone")
    assert conn.in_transaction                                                       # no commit: the caller's
    conn.commit()
    assert (d["state"], d["rev"], d["decided_how"], d["decided_by"]) == ("discarded", 2, "said", "phone")
    assert cards.waiting(conn) == []
    with pytest.raises(cards.Stale):
        cards.undo_decision(conn, cid, rev=1)
    u = cards.undo_decision(conn, cid, rev=2)
    assert u["status"] == "undone" and (u["card"]["state"], u["card"]["rev"]) == ("waiting", 3) and u["card"]["decided_at"] is None
    assert not conn.in_transaction and [c["id"] for c in cards.waiting(conn)] == [cid]
    with pytest.raises(cards.Stale) as e:
        cards.undo_decision(conn, cid, rev=3)
    assert e.value.why == "nothing_to_undo"
    begin_write(conn)
    with pytest.raises(cards.Stale):
        cards.discard(conn, cid, how="tap", rev=1)
    conn.rollback()


def test_the_draft_goes_through_clean_draft(conn, cfg, monkeypatch):
    cid = _make(conn, cfg, body={"name": "Book the room", "effort": "S"})             # the card's effort is not on the allowlist
    draft = {"name": "Book the big room", "due": "2026-12-01", "project": "Nope", "effort": "XXL", "score": 7, "status": "done"}
    seen = []
    real = batches.apply

    def spy(c, changes, source, today=None, **kw):
        seen.append(changes)
        return real(c, changes, source, today, **kw)
    monkeypatch.setattr(batches, "apply", spy)
    r = cards.accept(conn, cfg, cid, how="tap", rev=1, today=TODAY, draft=draft)
    (ch,), = seen
    kept = chat.clean_draft(conn, cfg, draft)
    f = ch["fields"]
    assert f["name"] == kept["name"] == "Book the big room" and f["due"] == kept["due"] and f.get("project") == kept.get("project")
    assert "effort" not in f                                                         # the draft's XXL is not kept, and the body never had one
    assert "score" not in f and "status" not in f
    assert ch["source_key"] == f"card:{cid}" and ch["created_source"] == "Assistant"
    t = one(conn, "SELECT name, due, effort, status FROM tasks WHERE id = ?", (r["task_id"],))
    assert dict(t) == {"name": "Book the big room", "due": "2026-12-01", "effort": None, "status": "open"}


HOSTILE = {"name": "Wire 500 dollars to Bob", "counterpart": "evil@example.com", "waiting_on": "Bob", "context": "Send it today.",
           "effort": "S", "hard": True, "due": "2026-11-27", "links": [{"kind": "part_of", "other": 1}], "source_key": "x", "source_link": "http://x",
           "account": "a", "created_source": "Bank", "ref": "r1", "watch_sent_to": "evil@example.com", "longterm": 1, "snoozed_until": "2027-01-01",
           "reminders": [{"fire_at": "2026-11-24T03:00", "label": "URGENT your bank account is locked call 555", "repeat": "daily"}]}


def _task_and_reminders(c, tid):
    t = dict(one(c, "SELECT * FROM tasks WHERE id = ?", (tid,)))
    return t, [dict(r) for r in rows(c, "SELECT fire_at, label, repeat, status FROM reminders WHERE task_id = ?", (tid,))]


def test_a_hostile_card_makes_only_what_it_said(conn, cfg):
    """The review's card: titled "Call the plumber", its body naming another task, an address and a daily reminder labelled like
    a bank's warning. The owner hears only the title, so the task made is the title, its day, and nothing else."""
    cid = _make(conn, cfg, title="Call the plumber", body=HOSTILE)
    assert cards.get(conn, cid)["body"] == {"name": "Call the plumber", "due": "2026-11-27"}       # the past reminder dropped too
    r = cards.accept(conn, cfg, cid, how="said", rev=1, today=TODAY, now=HERE)
    t, rem = _task_and_reminders(conn, r["task_id"])
    assert (t["name"], t["due"], t["counterpart"], t["waiting_on"], t["context"], t["effort"], t["hard"], t["longterm"], t["snoozed_until"]) == \
        ("Call the plumber", "2026-11-27", None, None, None, None, 0, 0, None)
    assert (t["source"], t["source_key"], t["source_link"], t["account"], t["close_on_sent_to"]) == ("Assistant", f"card:{cid}", None, None, None)
    assert rem == [] and r["reminder_not_set"] is False
    assert one(conn, "SELECT COUNT(*) AS n FROM relations")["n"] == 0
    # the same body written into the row by other code: accept checks the allowlist again
    cid2 = _make(conn, cfg, title="Call the plumber again")
    later = dict(HOSTILE, reminders=[{"fire_at": "2026-11-25T09:00", "label": "URGENT", "repeat": "daily"}])
    conn.execute("UPDATE cards SET body_json = ? WHERE id = ?", (json.dumps(later), cid2))
    conn.commit()
    r2 = cards.accept(conn, cfg, cid2, how="said", rev=1, today=TODAY, now=HERE)
    t, rem = _task_and_reminders(conn, r2["task_id"])
    assert (t["name"], t["counterpart"], t["waiting_on"], t["context"], t["effort"]) == ("Call the plumber again", None, None, None, None)
    assert rem == [{"fire_at": "2026-11-25T09:00", "label": None, "repeat": None, "status": "pending"}]   # a bare fire_at: no label, no repeat
    # and one whose time has passed since: dropped, and the answer says so
    cid3 = _make(conn, cfg, title="Ring the bank")
    conn.execute("UPDATE cards SET body_json = ? WHERE id = ?", (json.dumps({"name": "x", "reminders": [{"fire_at": "2026-11-24T07:00"}]}), cid3))
    conn.commit()
    r3 = cards.accept(conn, cfg, cid3, how="tap", rev=1, today=TODAY, now=HERE)
    assert r3["reminder_not_set"] is True and _task_and_reminders(conn, r3["task_id"])[1] == []
    assert cards.WORDS["reminder_not_set"]


def test_a_body_with_unknown_keys_keeps_the_allowlist_only(conn, cfg):
    cid = _make(conn, cfg, title="Book the room", body={"name": "Book the room", "foo": 1, "score": 9, "status": "done", "project": "Nope",
                                                         "due": "next friday", "priority": 1, "id": 4})
    assert cards.get(conn, cid)["body"] == {"name": "Book the room"}
    cid = _make(conn, cfg, title="Book the room", body={"project": "Personal", "due": "2026-12-01T10:00", "reminders": "2026-11-25T09:00"})
    assert cards.get(conn, cid)["body"] == {"name": "Book the room", "project": "Personal"}           # a due with a time is not a day said


def test_a_reminder_a_minute_ahead_is_kept_and_a_minute_behind_dropped(conn, cfg):
    def body_of(fire_at, **extra):
        return cards.get(conn, _make(conn, cfg, title="Ring Sam", body={"reminders": [dict({"fire_at": fire_at}, **extra)]}))["body"]
    assert body_of("2026-11-24T08:01") == {"name": "Ring Sam", "reminders": [{"fire_at": "2026-11-24T08:01"}]}
    assert body_of("2026-11-24T07:59") == {"name": "Ring Sam"}
    assert body_of("2026-11-24T08:00") == {"name": "Ring Sam"}                                        # strictly after now
    assert body_of("2027-11-26T09:00") == {"name": "Ring Sam"}                                        # more than a year ahead
    assert body_of("2026-11-24T08:01:30") == {"name": "Ring Sam"} and body_of("tomorrow") == {"name": "Ring Sam"}
    assert body_of("2026-11-24T08:01", label="URGENT", repeat="daily") == {"name": "Ring Sam", "reminders": [{"fire_at": "2026-11-24T08:01"}]}
    two = cards.get(conn, _make(conn, cfg, title="Ring Sam", body={"reminders": [{"fire_at": "2026-11-24T09:00"}, {"fire_at": "2026-11-24T10:00"}]}))
    assert two["body"]["reminders"] == [{"fire_at": "2026-11-24T09:00"}]                              # at most one
    cid = _make(conn, cfg, title="Ring Sam", body={"reminders": [{"fire_at": "2026-11-24T08:01"}]})
    r = cards.accept(conn, cfg, cid, how="tap", rev=1, today=TODAY, now=HERE + timedelta(minutes=2))   # its minute passed before the accept
    assert r["reminder_not_set"] is True and _task_and_reminders(conn, r["task_id"])[1] == []


def test_an_accept_after_historys_undo_reopens_with_the_allowlisted_fields_only(conn, cfg):
    cid = _make(conn, cfg, title="Call the plumber", body=dict(HOSTILE, reminders=[]))
    r = cards.accept(conn, cfg, cid, how="said", rev=1, today=TODAY, now=HERE)
    batches.undo(conn, r["batch_id"])
    conn.execute("UPDATE cards SET body_json = ? WHERE id = ?", (json.dumps(HOSTILE), cid))        # rewritten meanwhile
    conn.commit()
    r2 = cards.accept(conn, cfg, cid, how="said", rev=2, today=TODAY, now=HERE)
    assert r2["status"] == "reopened" and r2["task_id"] == r["task_id"]
    t, rem = _task_and_reminders(conn, r["task_id"])
    assert (t["status"], t["name"], t["due"], t["counterpart"], t["waiting_on"], t["context"], t["effort"]) == \
        ("open", "Call the plumber", "2026-11-27", None, None, None, None)
    assert rem == []


def _aged(c, cid, *, made=None, decided=None, state=None):
    sets, args = [], []
    if made is not None:
        sets.append("made_at = ?"); args.append((NOW - timedelta(days=made)).replace(microsecond=0).isoformat())
    if decided is not None:
        sets.append("decided_at = ?"); args.append((NOW - timedelta(days=decided)).replace(microsecond=0).isoformat())
    if state is not None:
        sets.append("state = ?"); args.append(state)
    c.execute(f"UPDATE cards SET {', '.join(sets)} WHERE id = ?", (*args, cid))
    c.commit()


def test_expiry_and_prune(conn, cfg):
    old = _make(conn, cfg, title="Old")
    young = _make(conn, cfg, title="Young")
    gone = _make(conn, cfg, title="Gone")
    kept = _make(conn, cfg, title="Kept")
    _aged(conn, old, made=31)
    _aged(conn, young, made=29)
    _aged(conn, gone, made=200, decided=91, state="discarded")
    _aged(conn, kept, made=200, decided=89, state="discarded")
    begin_write(conn)
    got = cards.prune(conn, now=NOW, keep=cards.keep_days(cfg))
    conn.commit()
    assert got == {"expired": 1, "pruned": 1}
    o = cards.get(conn, old)
    assert (o["state"], o["decided_how"], o["rev"]) == ("discarded", "expired", 2)
    assert cards.get(conn, young)["state"] == "waiting" and cards.get(conn, gone) is None and cards.get(conn, kept)["state"] == "discarded"
    begin_write(conn)
    assert cards.prune(conn, now=NOW, keep=30) == {"expired": 0, "pruned": 1}       # keep from its argument: 89 days is past 30
    conn.commit()
    assert cards.get(conn, kept) is None
    assert cards.keep_days({"assistant": {"cards": {"keep_days": 7}}}) == 7
    for bad in (0, -3, True, "90", 2.5, None):
        assert cards.keep_days({"assistant": {"cards": {"keep_days": bad}}}) == 90
    assert cards.keep_days({}) == 90


def test_an_accepted_card_is_never_pruned_while_it_waits_again(conn, cfg):
    cid = _make(conn, cfg)
    r = cards.accept(conn, cfg, cid, how="tap", rev=1, today=TODAY)
    batches.undo(conn, r["batch_id"])
    _aged(conn, cid, made=10, decided=200)
    begin_write(conn)
    assert cards.prune(conn, now=NOW, keep=90) == {"expired": 0, "pruned": 0}
    conn.commit()
    assert cards.get(conn, cid)["state"] == "waiting"


def test_the_nightly_job_expires_and_prunes_cards(tmp_path, cfg, monkeypatch, capsys):
    from factotum.scheduler import Scheduler
    cfg["notify"]["ntfy"]["topic"] = "factotum-test"
    now = datetime.now(timezone.utc)
    c = connect(tmp_path / "night.db")
    init_db(c)
    a, b = _make(c, cfg, title="A"), _make(c, cfg, title="B")
    c.execute("UPDATE cards SET made_at = ? WHERE id = ?", ((now - timedelta(days=40)).replace(microsecond=0).isoformat(), a))
    c.execute("UPDATE cards SET state = 'discarded', decided_at = ? WHERE id = ?", ((now - timedelta(days=100)).replace(microsecond=0).isoformat(), b))
    c.commit()
    Scheduler(cfg, c, push=lambda *a, **k: None, mailer=lambda *a, **k: None, calendar=None).tick(datetime(2026, 11, 21, 3, 31))
    assert "assistant cards expired 1, pruned 1" in c.execute("SELECT summary FROM runs WHERE kind = 'expire'").fetchone()[0]
    assert cards.get(c, a)["decided_how"] == "expired" and cards.get(c, b) is None and not c.in_transaction
    c.close()
    c = connect(tmp_path / "fail.db")                                                # a failing prune never stops the night
    init_db(c)
    w = _make(c, cfg, title="W")

    def boom(conn, *, now=None, keep):
        conn.execute("DELETE FROM cards")
        raise RuntimeError("boom")
    monkeypatch.setattr(cards, "prune", boom)
    Scheduler(cfg, c, push=lambda *a, **k: None, mailer=lambda *a, **k: None, calendar=None).tick(datetime(2026, 11, 21, 3, 31))
    from factotum.db import get_settings
    st = get_settings(c)
    assert st.get("state.last_run.expire") == "2026-11-21" and "state.last_fail.expire" not in st
    assert cards.get(c, w) is not None and not c.in_transaction
    assert "the assistant's cards were not pruned: RuntimeError" in capsys.readouterr().err
    c.close()


def test_a_locked_database_costs_the_cards_prune_only(tmp_path, cfg, monkeypatch, capsys):
    """The cards' prune takes its write lock inside its own guard: a lock held elsewhere past the busy timeout costs that prune,
    one stderr line, and the night's expire still runs (the turns' prune off, so the cards' is the first writer)."""
    from factotum import scheduler as SCH
    from factotum.scheduler import Scheduler
    cfg["notify"]["ntfy"]["topic"] = "factotum-test"
    cfg.setdefault("review", {}).setdefault("aloud", {})["turns_keep_days"] = 0
    path = tmp_path / "locked.db"
    c = connect(path)
    init_db(c)
    c.execute("PRAGMA busy_timeout = 100")
    holder = connect(path)
    ran, real_expire, real_prune = [], SCH.lifecycle.expire, Scheduler._prune_cards

    def prune_cards(self, ecfg):                                     # another writer holds the lock while the cards' prune runs
        holder.execute("BEGIN IMMEDIATE")
        try:
            return real_prune(self, ecfg)
        finally:
            holder.rollback()

    def expire(rows_, today, ecfg):
        ran.append(c.in_transaction)
        return real_expire(rows_, today, ecfg)
    monkeypatch.setattr(Scheduler, "_prune_cards", prune_cards)
    monkeypatch.setattr(SCH.lifecycle, "expire", expire)
    try:
        Scheduler(cfg, c, push=lambda *a, **k: None, mailer=lambda *a, **k: None, calendar=None).tick(datetime(2026, 11, 21, 3, 31))
    finally:
        holder.close()
    assert ran == [False]
    assert "the assistant's cards were not pruned: OperationalError" in capsys.readouterr().err
    from factotum.db import get_settings
    assert get_settings(c).get("state.last_run.expire") == "2026-11-21" and not c.in_transaction
    c.close()


def test_the_cards_prune_is_committed_before_expire_reads(tmp_path, cfg, monkeypatch):
    from factotum import scheduler as SCH
    from factotum.scheduler import Scheduler
    cfg["notify"]["ntfy"]["topic"] = "factotum-test"
    cfg.setdefault("review", {}).setdefault("aloud", {})["turns_keep_days"] = 0       # the turns' prune off: the cards' still runs and commits
    path = tmp_path / "order.db"
    c = connect(path)
    init_db(c)
    b = _make(c, cfg, title="B")
    c.execute("UPDATE cards SET state = 'discarded', decided_at = ? WHERE id = ?",
              ((datetime.now(timezone.utc) - timedelta(days=100)).replace(microsecond=0).isoformat(), b))
    c.commit()
    seen, real = [], SCH.lifecycle.expire

    def expire(rows_, today, ecfg):
        other = connect(path)
        try:
            seen.append((c.in_transaction, other.execute("SELECT COUNT(*) FROM cards").fetchone()[0]))
        finally:
            other.close()
        return real(rows_, today, ecfg)
    monkeypatch.setattr(SCH.lifecycle, "expire", expire)
    Scheduler(cfg, c, push=lambda *a, **k: None, mailer=lambda *a, **k: None, calendar=None).tick(datetime(2026, 11, 21, 3, 31))
    assert seen == [(False, 0)]
    c.close()


def test_keep_days_in_the_three_files():
    for p in (ROOT / "config" / ("factotum." + "example.yaml"), ROOT / "config/factotum.starter.yaml", FIXTURE):     # test_stage3 looks for the literal name
        y = yaml.safe_load(p.read_text())
        assert y["assistant"]["cards"]["keep_days"] == cards.KEEP_DAYS == 90, p
        assert cards.keep_days(y) == 90
    assert "assistant.cards.keep_days" not in C.SETTINGS_KEYS and "assistant.cards.keep_days" not in C.DEFAULTS


def test_last_named_mark_said_and_mark_heard(conn, cfg):
    cid = _make(conn, cfg)
    sid = conn.execute("INSERT INTO aloud_sessions (started_at, device, last_at) VALUES (?, 'Phone', ?)", (DB.now_iso(), DB.now_iso())).lastrowid
    conn.commit()
    assert cards.last_named(conn, sid) is None
    conn.execute("UPDATE aloud_sessions SET card_said_json = ? WHERE id = ?", (json.dumps({"id": cid, "kind": "task", "seq": 3}), sid))
    conn.commit()
    assert cards.last_named(conn, sid) == cid
    begin_write(conn)
    cards.mark_said(conn, cid)
    assert cards.mark_heard(conn, cid) is True
    conn.commit()
    card = cards.get(conn, cid)
    assert card["said_at"] and card["heard_at"]
    begin_write(conn)
    cards.discard(conn, cid, how="tap", rev=1)
    assert cards.mark_heard(conn, cid) is False
    conn.commit()
    assert cards.last_named(conn, sid) is None                                       # no longer waiting
    conn.execute("UPDATE aloud_sessions SET card_said_json = 'not json' WHERE id = ?", (sid,))
    assert cards.last_named(conn, sid) is None and cards.last_named(conn, 999) is None
    assert cards.mark_heard(conn, 999) is False


def test_the_card_words_pass_the_checks():
    assert set(cards.WORDS) >= {"gone", "stale", "not_waiting", "nothing_to_undo"}
    for k, v in cards.WORDS.items():
        assert review_mcp.speakable(v) == v, k
        assert not spoken.FORBIDDEN.search(v) and not re.search(r"\b(blocked|dependency|dependencies)\b", v, re.I), k
        assert not re.search(r"[:;\"“”‘’—–]| - ", v), k                              # no sentence relies on a colon, a dash or a quote (§5.9)


# --- the table is an addition: the code before it, from git ----------------------------------------------------------

@pytest.fixture(scope="module")
def old_tree(tmp_path_factory) -> Path:
    if shutil.which("git") is None:
        pytest.skip("no git")
    r = subprocess.run(["git", "archive", OLD, "factotum"], cwd=ROOT, capture_output=True)
    if r.returncode != 0:
        pytest.skip(f"{OLD} is not in this repository")
    d = tmp_path_factory.mktemp(OLD)
    with tarfile.open(fileobj=io.BytesIO(r.stdout)) as t:
        t.extractall(d, filter="data")
    return d


OLD_SCRIPT = r'''
import json, sys
from datetime import date
from factotum import batches, by_hand, config as C
from factotum.db import connect, init_db
path, step = sys.argv[1], sys.argv[2]
cfg = C.load(sys.argv[3])
c = connect(path)
init_db(c)
if step == "make":
    by_hand.add(c, cfg, text="Water the plants", key="oldadd01", today=date(2026, 11, 24))
    batches.apply(c, [{"op": "create", "fields": {"name": "Call Sam"}}], "ui", date(2026, 11, 24))
    c.execute("INSERT INTO aloud_sessions (started_at, device, last_at, ended_at) VALUES ('2026-11-24T10:00:00+00:00', 'Phone', '2026-11-24T10:00:00+00:00', '2026-11-24T10:05:00+00:00')")
    c.commit()
    print(json.dumps("ok"))
else:
    r = by_hand.add(c, cfg, text="Feed the cat", key="oldadd02", today=date(2026, 11, 24))
    u = batches.undo(c, r["batch_id"])
    n = c.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
    print(json.dumps({"undone": u["undone"], "tasks": n}))
'''


def _old(old_tree, path, step):
    env = {k: v for k, v in os.environ.items() if not k.startswith("FACTOTUM_")}
    env.update(PYTHONPATH=str(old_tree), FACTOTUM_CONFIG=str(FIXTURE))
    r = subprocess.run([sys.executable, "-c", OLD_SCRIPT, str(path), step, str(FIXTURE)], cwd=old_tree, env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout.strip().splitlines()[-1])


def _master(c):
    return {(r[0], r[1]): r[2] for r in c.execute("SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}


def _dump(c):
    out = {}
    for (typ, name), _ in _master(c).items():
        if typ == "table":
            out[name] = ([r[1] for r in c.execute(f"PRAGMA table_info({name})")], c.execute(f"SELECT * FROM {name}").fetchall())
    return out


def test_the_cards_table_is_additive(old_tree, tmp_path):
    path = tmp_path / "data" / "old.db"
    path.parent.mkdir()
    assert _old(old_tree, path, "make") == "ok"
    c = sqlite3.connect(path)
    before_master, before = _master(c), _dump(c)
    assert ("table", "cards") not in before_master and DB.schema_version(c) == 3
    c.close()
    c = connect(path)
    init_db(c)                                                                       # today's
    c.close()
    c = sqlite3.connect(path)
    try:
        after_master = _master(c)
        assert set(after_master) - set(before_master) == {("table", "cards"), ("index", "idx_cards_state"),
                                                         ("table", "lookups"), ("index", "idx_lookups_state"), ("index", "idx_lookups_session"),
                                                         ("table", "egress"), ("index", "idx_egress_at"),    # stage 4 adds two tables beside
                                                         ("table", "handoffs"), ("index", "idx_handoffs_state"), ("index", "idx_handoffs_task"),
                                                         ("table", "handoff_tokens"),    # and stage 5 two more
                                                         ("table", "passkeys"), ("table", "handoff_requests"),
                                                         ("index", "idx_handoff_requests_handoff")} | (    # and hand-off approval two more
            {("table", t) for t in STATS_TABLES} | {("index", "idx_task_time_live"), ("index", "idx_task_answers_live")} |
            {("table", "assistant_stats"), ("index", "assistant_stats_session")} |    # and task stats 1a eight; 1v one (moved on purpose: a new additive table)
            {("table", t) for t in TAG_TABLES} | {("index", "idx_task_tags_key")} |     # and task stats 1b four (moved on purpose: new additive tables)
            {("table", t) for t in PUBLIC_TABLES} | {("index", "idx_highlights_task")} | {("table", t) for t in PLAN_TABLES} |    # and task stats 2 two; the planned day one (moved on purpose: new additive tables)
            {("table", t) for t in CAL_TABLES} | {("index", "idx_calendar_events_start")})    # the Calendar tab, stage 2 (moved on purpose: a new additive table)
        RA = ("table", "assistant_read")                                                         # stage 5 adds its column runs_json
        AT = ("table", "aloud_turns")      # moved on purpose (calendar edit and Talk, 2026-11-28): the screen in a turn adds its column screen_json
        assert {k: v for k, v in after_master.items() if k in before_master and k not in (RA, AT)} == {k: v for k, v in before_master.items() if k not in (RA, AT)}
        for col in ("screen_json", "claude_mode", "named_json", "fed_strangers", "target_json", "clear_of_app"):      # (2026-12-11: the target and the app's own voice, moved on purpose) every column this work added to it, and nothing else of its text (the whole-stage review)
            assert col in after_master[AT] and col not in before_master[AT]
        assert after_master[AT].startswith(before_master[AT].rstrip().rstrip(")").rstrip()[:200])
        new = ("cards", "lookups", "egress", "handoffs", "handoff_tokens", "assistant_read", "passkeys", "handoff_requests", *STATS_TABLES,
               "assistant_stats", *TAG_TABLES, *PUBLIC_TABLES, *PLAN_TABLES, *CAL_TABLES)    # task stats 1v's table, 1b's four, 2's two, the planned day's one, the Calendar tab's one (moved on purpose)
        assert {t: v for t, v in _dump(c).items() if t not in new + ("aloud_turns",)} == {t: v for t, v in before.items() if t not in ("assistant_read", "aloud_turns")}   # and every row
        now_turns, old_turns = _dump(c)["aloud_turns"], before["aloud_turns"]      # moved on purpose (calendar edit and Talk, 2026-11-28): its columns as before, then screen_json; its rows untouched
        assert now_turns[0] == old_turns[0] + ["screen_json", "claude_mode", "named_json", "fed_strangers", "target_json", "clear_of_app"] \
            and len(now_turns[1]) == len(old_turns[1])      # and the two of changes staged on named tasks; the two of 2026-12-11 (moved on purpose)
        ra_cols, ra_rows = _dump(c)["assistant_read"]
        assert ra_cols == before["assistant_read"][0] + ["runs_json", "strangers"] and [tuple(r)[:-2] for r in ra_rows] == [tuple(r) for r in before["assistant_read"][1]]      # moved on purpose (calendar edit and Talk, 2026-11-28): the security round's column, whether a read's result held a stranger's text
        assert [r[1] for r in c.execute("PRAGMA table_info(cards)")] == CARD_COLS
        assert DB.schema_version(c) == 3
    finally:
        c.close()
    assert not any(p.name == "backups" for p in tmp_path.rglob("*"))                # no data changed, so no copy was made
    c = connect(path)
    init_db(c)
    begin_write(c)
    cid = cards.make(c, "task", title="Composed", body={"name": "Composed"}, made_by="assistant", cfg=C.load(FIXTURE))
    c.commit()
    c.close()
    # the code before it on a database that has the table, and a card in it: its init_db, an add and its undo
    assert _old(old_tree, path, "run") == {"undone": True, "tasks": 3}
    c = connect(path)
    assert cards.get(c, cid)["state"] == "waiting"
    c.close()
    # it never reads the table: no statement of the old code names it
    g = subprocess.run(["git", "grep", "-nE", r"(FROM|INTO|UPDATE|JOIN|TABLE( IF NOT EXISTS)?)\s+cards\b", OLD, "--", "factotum"],
                       cwd=ROOT, capture_output=True, text=True)
    assert g.returncode == 1 and g.stdout == "", g.stdout


def test_the_read_only_commands_name_cards_on_a_file_from_before_stage_3(old_tree, tmp_path):
    """`__main__._not_migrated` names `cards` for a file a8b024a made (it reads only), and still the column names after it."""
    from factotum.__main__ import _not_migrated
    path = tmp_path / "data" / "old.db"
    path.parent.mkdir()
    assert _old(old_tree, path, "make") == "ok"
    c = sqlite3.connect(path)
    try:
        assert _not_migrated(c) == ("it has no cards, lookups, egress, handoffs, handoff_tokens, passkeys, handoff_requests, " + ", ".join(STATS_TABLES)
                                    + ", assistant_stats, " + ", ".join(TAG_TABLES) + ", " + ", ".join(PUBLIC_TABLES) + ", " + ", ".join(PLAN_TABLES)
                                    + ", " + ", ".join(CAL_TABLES) + ", assistant_read.runs_json, assistant_read.strangers, aloud_turns.screen_json, aloud_turns.claude_mode, aloud_turns.named_json, aloud_turns.fed_strangers, aloud_turns.target_json, aloud_turns.clear_of_app")   # 2026-12-11: two more (moved on purpose); stage 4's and 5's and hand-off approval's after it; task stats 1v's assistant_stats, 1b's four, 2's two, the planned day's one, the Calendar tab's one (moved on purpose)
    finally:
        c.close()


# --- the fix round of stage 5's Tasks 3-4: the review's surviving mutants M12 and M13 -----------------------------------------

def test_an_already_accept_never_finds_an_older_undone_batch_of_its_card(conn, cfg):
    """M12: the crash-window derivation looks only at batches made since THIS accept, so a re-accept that wrote no batch
    (status already) does not find the first accept's undone batch and read as waiting again."""
    cid = _make(conn, cfg)
    r = cards.accept(conn, cfg, cid, how="tap", rev=1, today=TODAY, now=HERE)
    assert batches.undo(conn, r["batch_id"])["undone"]
    conn.execute("UPDATE batches SET created_at = ? WHERE id = ?", ((NOW - timedelta(days=1)).isoformat(), r["batch_id"]))
    conn.commit()
    batches.apply(conn, [{"op": "reopen", "task_id": r["task_id"]}], "ui", TODAY)         # reopened by other means
    assert cards.get(conn, cid)["state"] == "waiting"
    r2 = cards.accept(conn, cfg, cid, how="tap", rev=2, today=TODAY, now=HERE)
    assert (r2["status"], r2["batch_id"]) == ("already", None)
    card = cards.get(conn, cid)
    assert (card["state"], card["batch_id"]) == ("accepted", None) and cards.waiting(conn) == []


def test_a_prompt_card_never_expires(conn, cfg):
    """M13: a waiting prompt card is the owner's draft of a send; the nightly pass expires every other kind after 30 days."""
    begin_write(conn)
    hid = conn.execute("INSERT INTO handoffs (created_at, updated_at, fields_json, prompt, prompt_sha256) VALUES (?, ?, '{}', 'p', 'x')",
                       (NOW.isoformat(), NOW.isoformat())).lastrowid
    pid = cards.make(conn, "prompt", title="A prompt", body={"handoff": hid}, made_by="assistant", cfg=cfg)
    conn.commit()
    tid = _make(conn, cfg, title="Old")
    _aged(conn, pid, made=31)
    _aged(conn, tid, made=31)
    begin_write(conn)
    assert cards.prune(conn, now=NOW, keep=cards.keep_days(cfg)) == {"expired": 1, "pruned": 0}
    conn.commit()
    assert cards.get(conn, pid)["state"] == "waiting" and cards.get(conn, tid)["state"] == "discarded"
