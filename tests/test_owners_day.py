"""Task 2 of the assistant's stage 0 (S5): every place that means "today" for the owner reads definitions.today."""
import inspect
from datetime import date, datetime

from fastapi.testclient import TestClient

from conftest import task
from factotum import __main__ as cli, api, mcp_server as M, reminders
from factotum.api import create_app
from factotum.db import connect, upsert_task


def test_the_owners_day_rules_every_surface_across_midnight(cfg, tmp_path, monkeypatch):
    # the owner is already on 2026-11-23 at 00:30; the machine's date.today() is whatever it is
    monkeypatch.setattr(reminders, "local_now", lambda c: datetime(2026, 11, 23, 0, 30))
    db = tmp_path / "t.db"
    client = TestClient(create_app(cfg, db_path=str(db)))
    c = client.app.state.conn
    upsert_task(c, task(id=3, name="Open one"))
    upsert_task(c, task(id=4, name="Snoozed one", snoozed_until="2026-11-23"))
    c.commit()
    assert client.get("/api/tasks").json()["today"] == "2026-11-23"
    assert client.post("/api/commands", json={"text": "push 3 tomorrow"}).json()["changes"][0]["fields"]["due"] == "2026-11-24"
    assert client.get("/api/add/preview", params={"text": "Call the lab tomorrow"}).json()["change"]["fields"]["due"] == "2026-11-24"
    later = client.get("/api/search/advanced", params={"flags": ["later"], "status": ["open"]}).json()
    assert 4 not in [r["id"] for r in later["results"]]             # snoozed until his today: no longer Later
    assert M.Context(connect(db), cfg).today == date(2026, 11, 23)


def test_no_machine_day_in_the_routes():
    src = inspect.getsource(api).splitlines()
    assert [l for l in src if "date.today()" in l and "unavailable_today" not in l] == []
    assert "date.today()" not in inspect.getsource(M.Context) and "ctx.today = date.today()" not in inspect.getsource(M)
    assert "today = date.today()" not in inspect.getsource(cli.main)
