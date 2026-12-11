"""ntfy is removed (2026-12-11): the app's own notifications are the one way a reminder, the review nudge, the public page's
reminder and a failure alert go out. What an older install left behind is ignored quietly: a `notify.ntfy` block or a
`notify.provider` line in the config file, the Settings rows `notify.provider`, `notify.ntfy.enabled` and `notify.ntfy.topic`,
and `NTFY_TOKEN` in the environment. A stored provider of "ntfy" or "both" never switches the notifications off."""
from __future__ import annotations

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from factotum import batches, brief, config as C, definitions, reminders, sync_file
from factotum.api import create_app
from factotum.db import connect, get_settings, init_db, set_setting, upsert_task
from factotum.scheduler import Scheduler
from conftest import TODAY, Pushes, a_device, task

OLD = ("notify.provider", "notify.ntfy.enabled", "notify.ntfy.topic")
TOPIC = "old-topic-4c1e"


def _leftovers_in_file(cfg: dict, provider: str = "ntfy") -> dict:
    C.set_(cfg, "notify.provider", provider)
    C.set_(cfg, "notify.ntfy", {"enabled": True, "server": "https://ntfy.invalid", "topic": TOPIC, "tap_opens_app": True})
    return cfg


def _leftovers_in_db(conn, provider: str = "ntfy") -> None:
    set_setting(conn, "notify.provider", provider)
    set_setting(conn, "notify.ntfy.enabled", True)
    set_setting(conn, "notify.ntfy.topic", TOPIC)
    conn.commit()


def _due(conn, task_id=1):
    upsert_task(conn, task(id=task_id, name="Call the lab", due="2026-11-05")); conn.commit()
    batches.apply(conn, [{"task_id": task_id, "op": "add_reminder", "fields": {"fire_at": "2026-11-03T09:00"}}], "ui", TODAY)


def test_the_keys_are_gone_from_every_table_and_file():
    for k in OLD:
        assert k not in C.SETTINGS_KEYS and k not in C.DEFAULTS and k not in C.CHOICES and k not in C.MINIMA, k
    for path in (C.EXAMPLE_CONFIG, C.STARTER_CONFIG, C.ROOT / "tests" / "fixtures" / "factotum.fixture.yaml"):
        assert "ntfy" not in path.read_text(encoding="utf-8").lower(), path
        assert C.get(C.load(path), "notify.provider", "absent") == "absent"
    assert "NTFY_TOKEN" not in (C.ROOT / ".env.example").read_text()
    for py in (C.ROOT / "factotum").rglob("*.py"):
        assert "NTFY_TOKEN" not in py.read_text(encoding="utf-8"), py
    assert not (C.ROOT / "factotum" / "notify.py").exists()


@pytest.mark.parametrize("provider", ["ntfy", "both", "app"])
def test_a_left_provider_never_switches_reminders_off(conn, cfg, provider, monkeypatch):
    monkeypatch.setenv("NTFY_TOKEN", "left-in-env")
    _leftovers_in_file(cfg, provider); _leftovers_in_db(conn, provider)
    _due(conn); a_device(conn); p = Pushes()
    Scheduler(cfg, conn, device_push=p).tick(datetime(2026, 11, 3, 9, 0, 30))
    assert [n["path"] for n in p.notices] == ["/t/1"]
    assert conn.execute("SELECT status, ntfy_seq FROM reminders").fetchone()[:] == ("sent", None)    # the column stays, unwritten


def test_with_ntfy_on_in_the_file_and_no_device_a_reminder_waits(conn, cfg):
    _leftovers_in_file(cfg); _leftovers_in_db(conn)
    _due(conn); p = Pushes()
    Scheduler(cfg, conn, device_push=p).tick(datetime(2026, 11, 3, 9, 0, 30))
    assert p.notices == [] and conn.execute("SELECT status FROM reminders").fetchone()[0] == "pending"


def test_the_settings_routes_ignore_the_leftovers(cfg, tmp_path, monkeypatch):
    monkeypatch.setenv("NTFY_TOKEN", "left-in-env")
    app = create_app(_leftovers_in_file(cfg), db_path=str(tmp_path / "api.db"))
    _leftovers_in_db(app.state.conn, "both")
    c = TestClient(app)
    r = c.get("/api/settings"); j = r.json()
    assert r.status_code == 200 and TOPIC not in r.text
    assert not any(k in j["keys"] or k in j["overrides"] or k in j["effective"] for k in OLD)
    r = c.put("/api/settings", json={"values": {"notify.review_time": "20:15"}})
    assert r.status_code == 200 and r.json()["effective"]["notify.review_time"] == "20:15" and TOPIC not in r.text
    st = get_settings(app.state.conn)
    assert st["notify.provider"] == "both" and st["notify.ntfy.topic"] == TOPIC             # left as they were, never read
    r = c.get("/api/push")
    assert r.status_code == 200 and "provider" not in r.json()


def test_effective_ignores_the_leftovers_and_never_prints_a_left_topic(tmp_path, monkeypatch, capsys):
    from factotum.__main__ import main
    y = tmp_path / "old.yaml"
    y.write_text(f"owner: {{timezone: Europe/Berlin}}\nnotify:\n  provider: both\n  ntfy: {{enabled: true, topic: {TOPIC}}}\n")
    monkeypatch.setattr(C, "DEFAULT_CONFIG_PATHS", [y])
    db = tmp_path / "f.db"
    k = connect(db); init_db(k); _leftovers_in_db(k, "ntfy"); k.close()
    monkeypatch.setenv("FACTOTUM_DB", str(db))
    assert main(["effective"]) == 0
    out = capsys.readouterr().out
    assert TOPIC not in out and "ntfy" not in out and "notify.provider" not in out
    assert {l.split()[0] for l in out.splitlines()[2:] if l.strip()} == set(C.REPORT_KEYS)
    assert main(["effective", "notify.ntfy.topic"]) == 0                                       # named outright: still masked
    named = capsys.readouterr().out
    assert TOPIC not in named and named.splitlines()[-1].split()[1] == "set"


def test_an_old_notifications_open_link_still_answers(cfg, tmp_path):
    """ntfy's notification carried /r/<token>?a=open and the bare /r/<token>; the app's does not. A stale one on a phone
    still opens the task, an unknown or expired token gets its page, never a 500."""
    app = create_app(cfg, db_path=str(tmp_path / "api.db"))
    k = app.state.conn
    _due(k)
    reminders.fire(k, cfg, datetime(2026, 11, 3, 9, 0, 30), device_push=Pushes())
    tok = k.execute("SELECT token FROM reminders WHERE status = 'sent'").fetchone()[0]
    c = TestClient(app)
    for params in ({}, {"a": "open"}):
        r = c.get(f"/r/{tok}", params=params, follow_redirects=False)
        assert r.status_code in (302, 307) and r.headers["location"].endswith("/t/1"), params
    assert c.get("/r/gone-token", params={"a": "open"}).status_code == 404
    k.execute("UPDATE reminders SET sent_at = '2026-10-01T00:00:00+00:00' WHERE token = ?", (tok,)); k.commit()
    assert c.get(f"/r/{tok}").status_code == 410


def test_a_notifications_done_still_writes_the_source_history_reads(cfg, tmp_path):
    assert reminders.SOURCE == "ntfy" and "ntfy" in definitions.OWNER_BATCHES and definitions.NOT_TAKING_ON_REMINDER == ("ntfy",)
    app = create_app(cfg, db_path=str(tmp_path / "api.db"))
    k = app.state.conn
    _due(k)
    reminders.fire(k, cfg, datetime(2026, 11, 3, 9, 0, 30), device_push=Pushes())
    tok = k.execute("SELECT token FROM reminders WHERE status = 'sent'").fetchone()[0]
    assert TestClient(app).get(f"/r/{tok}", params={"a": "done"}).status_code == 200
    assert k.execute("SELECT source FROM batches ORDER BY id DESC LIMIT 1").fetchone()[0] == "ntfy"


@pytest.fixture
def mails(monkeypatch):
    got = []
    monkeypatch.setattr(brief, "smtp_mailer", lambda cfg, to, title, text, html_: got.append((to, title)))
    return got


def test_the_sync_failure_alert_goes_to_the_app_when_a_device_took_it(conn, cfg, mails):
    a_device(conn); p = Pushes()
    sync_file._alert(conn, cfg, device_push=p)("Plaud sync failed: a talk", "no recording matches")
    assert mails == [] and len(p.notices) == 1
    n = p.notices[0]
    assert n["title"] == "Plaud sync failed: a talk" and n["body"] == "no recording matches" and n["path"] == "/log" and n["tag"] == "sync"


def test_the_sync_failure_alert_falls_back_to_the_mail(conn, cfg, mails):
    to = C.get(cfg, "notify.morning_brief.to")
    assert to
    p = Pushes()
    sync_file._alert(conn, cfg, device_push=p)("Plaud sync failed: a", "why")             # no device: no push, the mail
    assert p.notices == [] and mails == [(to, "Plaud sync failed: a")]
    a_device(conn)
    sync_file._alert(conn, cfg, device_push=Pushes(sent=0))("Plaud sync failed: b", "why")   # no device took it
    def boom(*a, **k):
        raise RuntimeError("push service down")
    sync_file._alert(conn, cfg, device_push=boom)("Plaud sync failed: c", "why")            # the push raised
    assert [t for _, t in mails] == ["Plaud sync failed: a", "Plaud sync failed: b", "Plaud sync failed: c"]
    C.set_(cfg, "notify.morning_brief.to", "")
    sync_file._alert(conn, cfg, device_push=Pushes(sent=0))("Plaud sync failed: d", "why")  # nowhere to go: nothing, no error
    assert len(mails) == 3
