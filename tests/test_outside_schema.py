"""The assistant, stage 4, Task 1: the two new tables (additive), the new configuration keys and their defaults (off when
absent), the run kind `lookup`, `effective`'s lines, `_not_migrated`'s seven names and the nightly prune of `egress` and
`lookups`."""
import sqlite3
from datetime import datetime, timedelta, timezone

from factotum import config as C, db as DB, egress
from factotum.db import connect, init_db

from conftest import FIXTURE

LOOKUP_COLS = ["id", "session_id", "turn_seq", "asked_at", "question", "qnorm", "task_id", "own_words", "state", "confirmed_by",
               "confirmed_at", "fetch", "run_id", "searches", "fetches", "cost_usd", "started_at", "ended_at", "error", "card_id",
               "card_token_hash"]
EGRESS_COLS = ["id", "at", "kind", "dest", "what", "confirmed_by", "session_id", "ref", "ok"]
NEW_KEYS = {"assistant.web.enabled": False, "assistant.web.fetch": False, "claude.budgets_usd.lookup": 0.15,
            "claude.lookup.model": "sonnet", "assistant.allowed": {}}


def _cols(c, t):
    return [r[1] for r in c.execute(f"PRAGMA table_info({t})")]


def _tables(c):
    return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def _indexes(c):
    return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}


def _check(path):
    c = sqlite3.connect(path)
    try:
        assert _cols(c, "lookups") == LOOKUP_COLS and _cols(c, "egress") == EGRESS_COLS
        assert {"idx_lookups_state", "idx_lookups_session", "idx_egress_at"} <= _indexes(c)
        assert DB.schema_version(c) == 3
        notnull = {r[1] for r in c.execute("PRAGMA table_info(lookups)") if r[3]}
        assert notnull == {"asked_at", "question", "qnorm", "own_words", "state", "fetch"}
        notnull = {r[1] for r in c.execute("PRAGMA table_info(egress)") if r[3]}
        assert notnull == {"at", "kind", "dest", "what", "confirmed_by"}
    finally:
        c.close()


def test_lookups_and_egress_are_additive(tmp_path):
    fresh = tmp_path / "fresh.db"
    for _ in range(2):
        c = connect(fresh); init_db(c); c.close()
    _check(fresh)
    old = tmp_path / "old" / "stage3.db"                          # what 7e82b33 made: the same schema without the two tables
    c = connect(old); init_db(c)
    c.execute("DROP TABLE lookups"); c.execute("DROP TABLE egress")
    c.execute("INSERT INTO cards (kind, made_at, made_by, title, body_json) VALUES ('task', '2026-11-24T10:00:00+00:00', 'said', 'Call Ann', '{}')")
    c.commit()
    before = {t: [tuple(r) for r in c.execute(f"SELECT * FROM {t}")] for t in _tables(c) if t != "sqlite_sequence"}
    tables = _tables(c)
    c.close()
    for _ in range(2):
        c = connect(old); init_db(c); c.close()
    _check(old)
    c = sqlite3.connect(old)
    try:
        assert _tables(c) == tables | {"lookups", "egress"}
        for t, rows in before.items():
            assert [tuple(r) for r in c.execute(f"SELECT * FROM {t}")] == rows, t        # the cards row and every other row as they were
        assert c.execute("SELECT title FROM cards").fetchall() == [("Call Ann",)]
    finally:
        c.close()
    assert not any(p.name == "backups" for p in tmp_path.rglob("*"))          # nothing changed data, so no copy was made


def test_the_new_keys_and_their_defaults(capsys, monkeypatch, tmp_path):
    from factotum.claude import runner
    for k, v in NEW_KEYS.items():
        assert k in C.SETTINGS_KEYS and C.DEFAULTS[k] == v and type(C.DEFAULTS[k]) is type(v), k
        assert k not in C.PAID_SWITCHES and k not in C.ON_WHEN_NEW, k
        assert C.OLD_DEFAULTS[k] == v, k                                       # did not exist before: as-before shows the same
    for k in ("assistant.web.enabled", "assistant.web.fetch"):                 # off when absent (the plan's call 1)
        assert C.value({}, k) is False and C.value({"assistant": {}}, k) is False, k
    assert C.value({}, "assistant.allowed") == {}
    assert C.setting_problem("assistant.allowed", []) and C.setting_problem("assistant.allowed", {}) is None
    assert C.setting_problem("assistant.web.enabled", "yes") and C.setting_problem("claude.budgets_usd.lookup", 0.2) is None
    for path in (C.EXAMPLE_CONFIG, C.STARTER_CONFIG, FIXTURE):
        cfg = C.load(path)
        for k in NEW_KEYS:
            assert C.get(cfg, k, "absent") == NEW_KEYS[k], (path, k)
        assert C.get(cfg, "assistant.lookups.hourly_cap") == 20 and C.get(cfg, "assistant.lookups.daily_usd") == 2.0, path
    assert (runner.BUDGETS_USD["lookup"], runner.TIMEOUTS_S["lookup"], runner.MODELS["lookup"]) == (0.15, 90, "sonnet")
    monkeypatch.setattr(C, "DEFAULT_CONFIG_PATHS", [C.STARTER_CONFIG])
    monkeypatch.setenv("FACTOTUM_DB", str(tmp_path / "none.db"))
    from factotum.__main__ import main
    assert main(["effective"]) == 0
    lines = capsys.readouterr().out.splitlines()
    shown = {l.split()[0]: l for l in lines[2:]}
    for k in NEW_KEYS:
        assert k in shown, k
    assert shown["assistant.web.enabled"].split()[1:] == ["false", "file"]      # the starter names it, off
    assert main(["effective", "assistant.web.enabled", "assistant.web.fetch"]) == 0
    monkeypatch.setattr(C, "DEFAULT_CONFIG_PATHS", [tmp_path / "bare.yaml"])
    (tmp_path / "bare.yaml").write_text("owner: {timezone: UTC}\n")
    capsys.readouterr()
    assert main(["effective", "assistant.web.enabled", "assistant.web.fetch", "assistant.allowed"]) == 0
    out = [l.split() for l in capsys.readouterr().out.splitlines()[2:]]
    assert out == [["assistant.web.enabled", "false", "default"], ["assistant.web.fetch", "false", "default"], ["assistant.allowed", "{}", "default"]]


def test_not_migrated_still_names_the_mode_column(tmp_path):
    from factotum.__main__ import _not_migrated
    path = tmp_path / "f.db"
    c = connect(path); init_db(c)
    for t in ("assistant_seen", "assistant_read", "cards", "lookups", "egress"):
        c.execute(f"DROP TABLE {t}")
    c.execute("ALTER TABLE chat_messages DROP COLUMN about")
    c.commit()
    c.execute("ALTER TABLE aloud_sessions DROP COLUMN mode")
    c.commit()
    why = _not_migrated(c)
    c.close()
    assert why == "it has no assistant_seen, assistant_read, cards, lookups, egress, chat_messages.about, aloud_sessions.mode"


def test_the_nightly_prune_takes_egress_and_lookups_after_a_year(conn, cfg):
    from factotum.scheduler import Scheduler
    now = datetime.now(timezone.utc).replace(microsecond=0)
    old, new = (now - timedelta(days=400)).isoformat(), (now - timedelta(days=10)).isoformat()
    for at in (old, new):
        conn.execute("INSERT INTO egress (at, kind, dest, what, confirmed_by, ok) VALUES (?, 'source_call', 'Ctx', '{}', 'own_source', 1)", (at,))
    for at, state in ((old, "done"), (new, "done"), (old, "running")):
        conn.execute("INSERT INTO lookups (asked_at, question, qnorm, own_words, state, fetch) VALUES (?, 'q', 'q', 1, ?, 0)", (at, state))
    conn.commit()
    s = Scheduler(cfg, conn, push=lambda *a, **k: None, mailer=lambda *a, **k: None)
    s._expire(cfg, now.date())
    assert [r[0] for r in conn.execute("SELECT at FROM egress")] == [new]
    assert sorted(r[0] for r in conn.execute("SELECT state FROM lookups")) == ["done", "running"]    # a year old and still running is kept
    assert not conn.in_transaction


def test_a_failed_outside_prune_costs_that_prune_only(conn, cfg, monkeypatch, capsys):
    from factotum.scheduler import Scheduler
    old = (datetime.now(timezone.utc) - timedelta(days=400)).replace(microsecond=0).isoformat()
    conn.execute("INSERT INTO egress (at, kind, dest, what, confirmed_by, ok) VALUES (?, 'source_call', 'Ctx', '{}', 'own_source', 1)", (old,))
    conn.commit()

    def boom(*a, **k):
        raise sqlite3.OperationalError("nope")
    monkeypatch.setattr(egress, "prune", boom)
    s = Scheduler(cfg, conn, push=lambda *a, **k: None, mailer=lambda *a, **k: None)
    s._expire(cfg, datetime.now(timezone.utc).date())                          # no raise: the night's job goes on
    assert conn.execute("SELECT COUNT(*) FROM egress").fetchone()[0] == 1
    assert "what left the machine was not pruned" in capsys.readouterr().err
