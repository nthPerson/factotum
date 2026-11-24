"""The assistant, stage 3, Task 2: `by_hand.add`'s two new arguments for a task added by voice (design §5.7, Planner's calls 17
and 18). `reminders=` rides on the create, so the task and its reminder are one batch and one undo; `cause=` is stored on
that batch. Without them a typed add writes exactly what it wrote before. `_ADD_LOCK` is an RLock, so a voice add that holds it
before its own write can still call `add`."""
import json
import threading

import pytest

from conftest import TODAY
from factotum import batches, by_hand
from factotum.db import one, rows


def _counts(conn):
    return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("tasks", "batches", "changes", "reminders")}


def test_a_voice_add_is_one_batch_with_its_reminder(conn, cfg):
    before = _counts(conn)
    r = by_hand.add(conn, cfg, fields={"name": "Take the bins out"}, key="voice-3-7", today=TODAY,
                    reminders=[{"fire_at": "2026-11-01T19:00"}], cause={"by": "said", "session": 3})
    after = _counts(conn)
    assert after["batches"] == before["batches"] + 1 and after["tasks"] == before["tasks"] + 1 and after["reminders"] == before["reminders"] + 1
    b = one(conn, "SELECT * FROM batches WHERE id = ?", (r["batch_id"],))
    assert b["source"] == "ui" and json.loads(b["cause_json"]) == {"by": "said", "session": 3}
    t = one(conn, "SELECT * FROM tasks WHERE id = ?", (r["task_id"],))
    assert (t["name"], t["source"], t["source_key"], t["status"]) == ("Take the bins out", "Manual", "add:voice-3-7", "open")
    rem = rows(conn, "SELECT * FROM reminders WHERE task_id = ?", (r["task_id"],))
    assert [(x["fire_at"], x["status"]) for x in rem] == [("2026-11-01T19:00", "pending")]
    assert not r["already"] and r["skipped"] == []
    u = batches.undo(conn, r["batch_id"])
    assert u["undone"]
    t = one(conn, "SELECT status, closed_by FROM tasks WHERE id = ?", (r["task_id"],))
    assert (t["status"], t["closed_by"]) == ("dropped", "undo")
    assert one(conn, "SELECT status FROM reminders WHERE task_id = ?", (r["task_id"],))["status"] == "cancelled"


def test_a_bad_reminder_writes_nothing(conn, cfg):
    before = _counts(conn)
    for bad in ([{"fire_at": "at seven"}], [{"label": "x"}], [{"fire_at": "2026-11-01T19:00", "repeat": "hourly"}], ["2026-11-01T19:00"], {"fire_at": "2026-11-01T19:00"}):
        with pytest.raises(ValueError):
            by_hand.add(conn, cfg, fields={"name": "Take the bins out"}, key="voice-3-8", today=TODAY, reminders=bad)
    assert _counts(conn) == before


def _typed(conn, cfg, **extra):
    r = by_hand.add(conn, cfg, text="Email the lab #personal ~S fri", key="typed01", today=TODAY, **extra)
    t = dict(one(conn, "SELECT * FROM tasks WHERE id = ?", (r["task_id"],)))
    b = dict(one(conn, "SELECT * FROM batches WHERE id = ?", (r["batch_id"],)))
    ch = [dict(x) for x in rows(conn, "SELECT task_id, field, old, new, note FROM changes WHERE batch_id = ?", (r["batch_id"],))]
    drop = ("created_at", "edited_at", "applied_at")
    return ({k: v for k, v in r.items()}, {k: v for k, v in t.items() if k not in drop}, {k: v for k, v in b.items() if k not in drop}, ch)


def test_the_typed_add_is_unchanged(conn, cfg, tmp_path):
    from factotum.db import connect, init_db
    a = _typed(conn, cfg)
    other = connect(tmp_path / "other.db")
    init_db(other)
    b = _typed(other, cfg, reminders=None, cause=None)                          # the two arguments at their defaults: the same rows
    assert a == b
    assert a[2]["cause_json"] is None and a[2]["source"] == "ui"
    assert one(conn, "SELECT COUNT(*) AS n FROM reminders")["n"] == 0
    assert a[1]["name"] == "Email the lab" and a[1]["project"] == "Personal" and a[1]["source"] == "Manual"


def test_the_add_lock_is_reentrant(conn, cfg):
    got, err = [], []

    def run():
        try:
            with by_hand._ADD_LOCK:
                got.append(by_hand.add(conn, cfg, fields={"name": "Ring the vet"}, key="voice-4-1", today=TODAY))
        except Exception as e:                                                # noqa: BLE001
            err.append(e)
    th = threading.Thread(target=run, daemon=True)
    th.start()
    th.join(2)
    assert not th.is_alive(), "add() deadlocked under a held _ADD_LOCK"
    assert not err and got and got[0]["task_id"]


def test_a_key_makes_a_retry_the_same_task(conn, cfg):
    kw = dict(fields={"name": "Call the dentist", "due": "2026-11-05"}, key="voice-5-2", today=TODAY,
              reminders=[{"fire_at": "2026-11-02T09:00"}], cause={"by": "said", "session": 5})
    a = by_hand.add(conn, cfg, **kw)
    b = by_hand.add(conn, cfg, **kw)
    assert not a["already"] and b["already"] and b["task_id"] == a["task_id"] and b["batch_id"] is None
    assert one(conn, "SELECT COUNT(*) AS n FROM tasks WHERE source_key = 'add:voice-5-2'")["n"] == 1
    assert one(conn, "SELECT COUNT(*) AS n FROM reminders")["n"] == 1 and one(conn, "SELECT COUNT(*) AS n FROM batches")["n"] == 1
