"""Task 2 of the assistant's stage 0 (S5): every place that means "today" for the owner reads definitions.today."""
import inspect
import json
from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient

from conftest import task
from factotum import __main__ as cli, api, batches, mcp_server as M, notion_mirror as NM, reminders, relations
from factotum.api import create_app
from factotum.db import connect, one, upsert_task


def _owner_day():
    """The machine's date read ONCE, and the owner two days on: a real midnight during a test cannot make them equal."""
    machine = date.today()
    owner = machine + timedelta(days=2)
    assert owner != machine
    return machine, owner


def _own(monkeypatch, owner):
    monkeypatch.setattr(reminders, "local_now", lambda c: datetime(owner.year, owner.month, owner.day, 0, 30))


def test_the_owners_day_rules_every_surface_across_midnight(cfg, tmp_path, monkeypatch):
    machine, owner = _owner_day()
    _own(monkeypatch, owner)
    db = tmp_path / "t.db"
    client = TestClient(create_app(cfg, db_path=str(db)))
    c = client.app.state.conn
    upsert_task(c, task(id=3, name="Open one"))
    upsert_task(c, task(id=4, name="Snoozed one", snoozed_until=owner.isoformat()))
    c.commit()
    assert client.get("/api/tasks").json()["today"] == owner.isoformat()
    due = client.post("/api/commands", json={"text": "push 3 tomorrow"}).json()["changes"][0]["fields"]["due"]
    assert due == (owner + timedelta(days=1)).isoformat()
    prev = client.get("/api/add/preview", params={"text": "Call the lab tomorrow"}).json()["change"]["fields"]["due"]
    assert prev == (owner + timedelta(days=1)).isoformat()
    later = client.get("/api/search/advanced", params={"flags": ["later"], "status": ["open"]}).json()
    assert 4 not in [r["id"] for r in later["results"]]             # snoozed until his today: no longer Later
    assert M.Context(connect(db), cfg).today == owner


def test_tasks_query_through_the_mcp_dispatch_scores_on_the_owners_day(cfg, tmp_path, monkeypatch):
    machine, owner = _owner_day()
    _own(monkeypatch, owner)
    db = tmp_path / "q.db"
    client = TestClient(create_app(cfg, db_path=str(db)))
    c = client.app.state.conn
    upsert_task(c, task(id=3, name="Firm one", due=(owner - timedelta(days=1)).isoformat(), hard=1))   # overdue for him, due in the future for the machine
    c.commit()
    ctx = M.Context(connect(db), cfg)
    res = M.dispatch(ctx, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "tasks_query", "arguments": {}}})
    got = json.loads(res["result"]["content"][0]["text"])["tasks"][0]
    t = one(c, "SELECT * FROM tasks WHERE id = 3")
    want = relations.score_one(dict(t, rel={}), owner, cfg)[0]
    other = relations.score_one(dict(t, rel={}), machine, cfg)[0]
    assert want != other                                              # the day matters to this task's score
    assert got["score"] == want


def test_no_machine_day_in_the_routes():
    src = inspect.getsource(api).splitlines()
    assert [l for l in src if "date.today()" in l and "unavailable_today" not in l] == []
    assert "date.today()" not in inspect.getsource(M.Context) and "ctx.today = date.today()" not in inspect.getsource(M)
    assert "today = date.today()" not in inspect.getsource(cli.main)
    main_src = inspect.getsource(cli).splitlines()
    assert [l for l in main_src if "sync_file.run(" in l and "today=" not in l] == []      # the trigger's recording and the subcommand
    assert "date.today()" not in inspect.getsource(NM.sweep) and "date.today()" not in inspect.getsource(reminders)


def test_a_recording_from_the_trigger_gets_the_owners_day(cfg, tmp_path, monkeypatch):
    from factotum import plaud_trigger, sync_file
    machine, owner = _owner_day()
    _own(monkeypatch, owner)
    conn = connect(tmp_path / "p.db")
    from factotum.db import init_db
    init_db(conn)
    seen, handlers = {}, []
    monkeypatch.setattr(cli, "connect", lambda p: conn)
    monkeypatch.setattr(plaud_trigger, "imap_settings", lambda: {"user": "me@example.com"})
    monkeypatch.setattr(sync_file, "run", lambda c, e, **kw: (seen.update(kw), {"line": "ok"})[1])

    class FakeTrigger:
        def __init__(self, cfg, conn, handle, account=None):
            handlers.append(handle)
        def start(self, imap):
            pass
    monkeypatch.setattr(plaud_trigger, "PlaudTrigger", FakeTrigger)
    on = dict(cfg, sources=dict(cfg.get("sources") or {}, plaud=dict((cfg.get("sources") or {}).get("plaud") or {}, enabled=True)))
    cli._start_plaud_trigger(on)
    handlers[0]("[Plaud-AutoFlow] x", "2026-11-02T05:42:09+00:00")
    assert seen["today"] == owner


def _reminder(conn, tid=5):
    upsert_task(conn, task(id=tid, name="Ping"))
    conn.execute("INSERT INTO reminders (task_id, fire_at, label, status, created_by, created_at, token, sent_at) VALUES (?, '2026-11-04T09:00', 'ping', 'sent', 'ui', 'now', 'tok1', ?)",
                 (tid, datetime.now(timezone.utc).isoformat()))
    conn.commit()


def test_an_ntfy_done_and_snooze_write_the_owners_day(cfg, conn, monkeypatch):
    machine, owner = _owner_day()
    _own(monkeypatch, owner)
    _reminder(conn)
    days = []
    real = batches.apply
    monkeypatch.setattr(batches, "apply", lambda c, ch, src, today=None, **kw: (days.append(today), real(c, ch, src, today, **kw))[1])
    reminders.act(conn, cfg, "tok1", "done")
    assert days == [owner]
    assert one(conn, "SELECT completed_at FROM tasks WHERE id = 5")["completed_at"] == owner.isoformat()
    _reminder(conn, 6)
    conn.execute("UPDATE reminders SET token = 'tok2' WHERE task_id = 6")
    conn.commit()
    reminders.act(conn, cfg, "tok2", "snooze")
    assert days == [owner, owner]


def test_an_outcome_saved_from_a_reminder_link_writes_the_owners_day(cfg, conn, monkeypatch):
    machine, owner = _owner_day()
    _own(monkeypatch, owner)
    _reminder(conn)
    reminders.act(conn, cfg, "tok1", "done")
    days = []
    real = batches.apply
    monkeypatch.setattr(batches, "apply", lambda c, ch, src, today=None, **kw: (days.append(today), real(c, ch, src, today, **kw))[1])
    assert reminders.save_outcome(conn, cfg, "tok1", "Sent it")["saved"]
    assert days == [owner]


def test_the_notion_mirror_scores_on_the_owners_day(cfg, conn, monkeypatch):
    from test_phase6 import FakeNotion
    machine, owner = _owner_day()
    _own(monkeypatch, owner)
    monkeypatch.setenv("NOTION_TOKEN", "secret_x")
    upsert_task(conn, task(id=7, name="Mirror me"))
    conn.commit()
    days = []
    real = NM.properties
    monkeypatch.setattr(NM, "properties", lambda cfg, t, sch, notes, today: (days.append(today), real(cfg, t, sch, notes, today))[1])
    NM.sweep(conn, cfg, transport=FakeNotion().transport(), pause=0)
    assert days and set(days) == {owner}
