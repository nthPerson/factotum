"""The assistant, stage 5, Task 3: the two hand-off tables and `assistant_read.runs_json` (additive: user_version stays 3,
no backup, the stage-4 head runs beside them), the configuration (off when absent; the machines only in config), and the
suite's guard that no test reaches a machine."""
import io
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from factotum import config as C, db as DB, handoff_machines as HM
from factotum.db import connect, init_db

from conftest import FIXTURE

ROOT = Path(__file__).resolve().parent.parent
BASE = "3bc10b3"                                    # the stage 5 branch before this task (stage 4's Tasks 1-3 merged)
HANDOFF_COLS = ["id", "card_id", "task_id", "aloud_session", "created_at", "updated_at", "fields_json", "prompt", "prompt_sha256",
                "prompt_edited", "read_json", "copied_lines_json", "repo", "folder_key", "may_run_on_json", "machine", "where_", "may",
                "budget_usd", "hours", "state", "sent_at", "sent_from", "copied_at", "claude_session_id", "worktree", "branch",
                "last_event_at", "checked_at", "check_failures", "result_subtype", "result_text", "cost_usd", "denials",
                "remote_main_moved", "run_id", "evidence_id", "error",
                "path", "default_branch", "allow_json", "model", "request_id", "approve_json", "approved_by"]   # hand-off approval's, appended
NEW_HANDOFF_COLS = ["path", "default_branch", "allow_json", "model", "request_id", "approve_json", "approved_by"]
PASSKEY_COLS = ["id", "credential_id", "public", "label", "added_at"]
REQUEST_COLS = ["id", "handoff_id", "uuid", "made_at", "outcome"]
APPROVAL_BASE = "6cd94ac"                           # main before hand-off approval (stage 5 as deployed)
TOKEN_COLS = ["token_hash", "handoff_id", "binding", "by", "made_at", "used_at"]
FILE_KEYS = {"handoff.ssh_key": None, "handoff.known_hosts": "~/.ssh/known_hosts", "handoff.check_timeout_s": 8,
             "handoff.poll_seconds": 60, "handoff.stall_minutes": 20}


def _cols(c, t):
    return [r[1] for r in c.execute(f"PRAGMA table_info({t})")]


def _tables(c):
    return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def _check(path):
    c = sqlite3.connect(path)
    try:
        assert _cols(c, "handoffs") == HANDOFF_COLS and _cols(c, "handoff_tokens") == TOKEN_COLS
        info = {r[1]: r for r in c.execute("PRAGMA table_info(handoffs)")}
        assert {k for k, r in info.items() if r[3]} == {"created_at", "updated_at", "fields_json", "prompt", "prompt_sha256", "prompt_edited",
                                                         "state", "check_failures"}
        assert (info["state"][4], info["prompt_edited"][4], info["check_failures"][4]) == ("'draft'", "0", "0")
        assert (info["budget_usd"][2], info["hours"][2], info["cost_usd"][2]) == ("REAL", "REAL", "REAL")
        assert {r[1] for r in c.execute("PRAGMA table_info(handoff_tokens)") if r[3]} == {"handoff_id", "binding", "by", "made_at"}
        assert [r[1] for r in c.execute("PRAGMA table_info(handoff_tokens)") if r[5]] == ["token_hash"]
        idx = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
        assert {"idx_handoffs_state", "idx_handoffs_task"} <= idx
        assert "runs_json" in _cols(c, "assistant_read")
        assert _cols(c, "passkeys") == PASSKEY_COLS and _cols(c, "handoff_requests") == REQUEST_COLS
        assert {r[1] for r in c.execute("PRAGMA table_info(passkeys)") if r[3]} == {"credential_id", "public", "label", "added_at"}
        assert {r[1] for r in c.execute("PRAGMA table_info(handoff_requests)") if r[3]} == {"handoff_id", "uuid", "made_at"}
        assert c.execute("SELECT sql FROM sqlite_master WHERE name = 'handoff_requests'").fetchone()[0].count("id INTEGER PRIMARY KEY AUTOINCREMENT") == 1
        assert any(r[2] for r in c.execute("PRAGMA index_list(passkeys)"))          # credential_id UNIQUE
        assert DB.schema_version(c) == 3
    finally:
        c.close()


@pytest.fixture(scope="module")
def base_tree(tmp_path_factory) -> Path:
    if shutil.which("git") is None:
        pytest.skip("no git")
    r = subprocess.run(["git", "archive", BASE], cwd=ROOT, capture_output=True)
    if r.returncode != 0:
        pytest.skip(f"{BASE} is not in this repository")
    d = tmp_path_factory.mktemp("base")
    with tarfile.open(fileobj=io.BytesIO(r.stdout)) as t:
        t.extractall(d, filter="data")
    return d


def _base_init(tree: Path, path: Path) -> str:
    """The base's init_db on `path`, in a process of its own; its tables, one name a line."""
    code = ("import sys; from factotum.db import connect, init_db; c = connect(sys.argv[1]); init_db(c); "
            "print('\\n'.join(sorted(r[0] for r in c.execute(\"SELECT name FROM sqlite_master WHERE type = 'table'\")))); c.close()")
    env = {"PATH": "/usr/bin:/bin", "HOME": str(path.parent), "PYTHONPATH": str(tree), "FACTOTUM_CONFIG": str(FIXTURE)}
    r = subprocess.run([sys.executable, "-c", code, str(path)], cwd=str(tree), capture_output=True, text=True, timeout=120, env=env)
    assert r.returncode == 0, r.stderr
    return r.stdout


def test_handoffs_and_tokens_are_additive(tmp_path, base_tree):
    fresh = tmp_path / "fresh.db"
    for _ in range(2):
        c = connect(fresh); init_db(c); c.close()
    _check(fresh)
    old = tmp_path / "old" / "stage4.db"                         # what the base made: no hand-off tables, no runs_json
    old.parent.mkdir()
    tables = set(_base_init(base_tree, old).split())
    assert "handoffs" not in tables and "handoff_tokens" not in tables
    c = sqlite3.connect(old)
    assert "runs_json" not in _cols(c, "assistant_read")
    c.execute("INSERT INTO assistant_read (session_id, seq, kind, label, at) VALUES (1, 1, 'mail', 'a mail', '2026-11-24T10:00:00+00:00')")
    c.commit()
    before = {t: [tuple(r) for r in c.execute(f"SELECT * FROM {t}")] for t in _tables(c) if t != "sqlite_sequence"}
    c.close()
    for _ in range(2):
        c = connect(old); init_db(c); c.close()
    _check(old)
    c = sqlite3.connect(old)
    try:
        assert _tables(c) == tables | {"handoffs", "handoff_tokens", "passkeys", "handoff_requests", "stats_days", "stats_day_counts", "stats_day_tasks", "canvas_states", "task_time", "followups", "task_answers", "recordings", "assistant_stats",
                                       "task_tags", "tag_attempts", "tag_suggestions", "tag_checks",
                                       "highlights", "stats_publishes", "task_plans",   # assistant_stats: task stats 1v; the four tag tables: 1b; the two of 2; task_plans: the planned day (moved on purpose)
                                       "calendar_events",   # the Calendar tab, stage 2 (moved on purpose: a new additive table)
                                       "runs_open"}   # a Claude run in flight, claude/marks.py (moved on purpose: a new additive table)
        for t, rows in before.items():
            assert [tuple(r)[:len(rows[0])] if rows else tuple(r) for r in c.execute(f"SELECT * FROM {t}")] == rows, t
        assert c.execute("SELECT runs_json FROM assistant_read").fetchall() == [(None,)]
        c.execute("INSERT INTO handoffs (created_at, updated_at, fields_json, prompt, prompt_sha256, state) VALUES ('t', 't', '{}', 'p', 'h', 'running')")
        c.commit()
    finally:
        c.close()
    assert not any(p.name == "backups" for p in tmp_path.rglob("*"))
    assert "handoffs" in _base_init(base_tree, old).split()         # the base runs beside them and leaves the row
    c = sqlite3.connect(old)
    assert c.execute("SELECT state FROM handoffs").fetchall() == [("running",)]
    c.close()


def test_not_migrated_names_nine_and_still_reaches_the_mode_column(tmp_path):
    """Hand-off approval raised the count to eleven: passkeys and handoff_requests are named with the tables, and the mode
    column is still reached."""
    from factotum.__main__ import _not_migrated
    path = tmp_path / "f.db"
    c = connect(path); init_db(c)
    for t in ("assistant_seen", "assistant_read", "cards", "lookups", "egress", "handoffs", "handoff_tokens", "passkeys", "handoff_requests"):
        c.execute(f"DROP TABLE {t}")
    c.execute("ALTER TABLE chat_messages DROP COLUMN about")
    c.commit()
    c.execute("ALTER TABLE aloud_sessions DROP COLUMN mode")
    c.commit()
    assert _not_migrated(c) == ("it has no assistant_seen, assistant_read, cards, lookups, egress, handoffs, handoff_tokens, "
                                "passkeys, handoff_requests, chat_messages.about, aloud_sessions.mode")
    c.close()
    c = connect(tmp_path / "g.db"); init_db(c)
    c.execute("ALTER TABLE assistant_read DROP COLUMN runs_json")
    c.commit()
    assert _not_migrated(c) == "it has no assistant_read.runs_json"
    c.close()
    c = connect(tmp_path / "h.db"); init_db(c)
    for t in ("passkeys", "handoff_requests"):
        c.execute(f"DROP TABLE {t}")
    c.commit()
    for col in NEW_HANDOFF_COLS:
        c.execute(f"ALTER TABLE handoffs DROP COLUMN {col}")
        c.commit()
    assert _not_migrated(c) == ("it has no passkeys, handoff_requests, " + ", ".join(f"handoffs.{x}" for x in NEW_HANDOFF_COLS))
    c.close()


@pytest.fixture(scope="module")
def approval_base(tmp_path_factory) -> Path:
    if shutil.which("git") is None:
        pytest.skip("no git")
    r = subprocess.run(["git", "archive", APPROVAL_BASE], cwd=ROOT, capture_output=True)
    if r.returncode != 0:
        pytest.skip(f"{APPROVAL_BASE} is not in this repository")
    d = tmp_path_factory.mktemp("approval-base")
    with tarfile.open(fileobj=io.BytesIO(r.stdout)) as t:
        t.extractall(d, filter="data")
    return d


def test_passkeys_requests_and_the_handoffs_columns_are_additive(tmp_path, approval_base):
    """Hand-off approval's schema on a file stage 5 as deployed made: the two tables and seven nullable columns added, every
    row kept, user_version still 3, no backup; the build before runs beside them and leaves them."""
    old = tmp_path / "old" / "stage5.db"
    old.parent.mkdir()
    tables = set(_base_init(approval_base, old).split())
    assert "passkeys" not in tables and "handoff_requests" not in tables and "handoffs" in tables
    c = sqlite3.connect(old)
    assert not set(NEW_HANDOFF_COLS) & set(_cols(c, "handoffs"))
    c.execute("INSERT INTO handoffs (created_at, updated_at, fields_json, prompt, prompt_sha256, state) VALUES ('t', 't', '{}', 'p', 'h', 'draft')")
    c.commit()
    before = [tuple(r) for r in c.execute("SELECT * FROM handoffs")]
    c.close()
    for _ in range(2):
        c = connect(old); init_db(c); c.close()
    _check(old)
    c = sqlite3.connect(old)
    try:
        assert _tables(c) == tables | {"passkeys", "handoff_requests", "stats_days", "stats_day_counts", "stats_day_tasks", "canvas_states", "task_time", "followups", "task_answers", "recordings", "assistant_stats",
                                       "task_tags", "tag_attempts", "tag_suggestions", "tag_checks",
                                       "highlights", "stats_publishes", "task_plans",   # assistant_stats: task stats 1v; the four tag tables: 1b; the two of 2; task_plans: the planned day (moved on purpose)
                                       "calendar_events",   # the Calendar tab, stage 2 (moved on purpose: a new additive table)
                                       "runs_open"}   # a Claude run in flight, claude/marks.py (moved on purpose: a new additive table)
        assert [tuple(r)[:len(before[0])] for r in c.execute("SELECT * FROM handoffs")] == before
        assert c.execute(f"SELECT {', '.join(NEW_HANDOFF_COLS)} FROM handoffs").fetchall() == [(None,) * len(NEW_HANDOFF_COLS)]
        c.execute("INSERT INTO passkeys (credential_id, public, label, added_at) VALUES ('abc', 'p', 'l', 't')")
        c.execute("INSERT INTO handoff_requests (handoff_id, uuid, made_at) VALUES (1, 'u', 't')")
        c.commit()
    finally:
        c.close()
    assert not any(p.name == "backups" for p in tmp_path.rglob("*"))
    assert "passkeys" in _base_init(approval_base, old).split()       # the build before runs beside them and leaves the rows
    c = sqlite3.connect(old)
    assert c.execute("SELECT count(*) FROM passkeys").fetchone() == (1,) and DB.schema_version(c) == 3
    c.close()


def test_the_folder_and_machines_off_keys_and_their_defaults():
    """Hand-off approval's two Settings keys: lists, empty when absent, in neither PAID_SWITCHES nor ON_WHEN_NEW, read with
    C.value; the example and the starter carry `[]`, the fixture its folders (the tests' file default)."""
    for k in ("handoff.folders", "handoff.machines_off"):
        assert k in C.SETTINGS_KEYS and C.DEFAULTS[k] == [] and C.OLD_DEFAULTS[k] == []
        assert k not in C.PAID_SWITCHES and k not in C.ON_WHEN_NEW
        assert C.value({}, k) == [] and C.setting_problem(k, []) is None and C.setting_problem(k, "x")
        assert C.get(C.load(C.EXAMPLE_CONFIG), k, "absent") == [] and C.get(C.load(C.STARTER_CONFIG), k, "absent") == []
    fx = C.load(FIXTURE)
    assert C.get(fx, "handoff.machines_off") == [] and len(C.get(fx, "handoff.folders")) == 2
    assert all(HM.folder_entry(f, fx) is not None for f in C.get(fx, "handoff.folders"))
    for path in (C.EXAMPLE_CONFIG, C.STARTER_CONFIG, FIXTURE):                  # no machine keeps folders of its own in the file
        assert all("folders" not in m for m in C.get(C.load(path), "handoff.machines")), path


def test_the_new_keys_and_their_defaults(capsys, monkeypatch, tmp_path):
    from factotum import handoff as H
    k = "handoff.enabled"
    assert k in C.SETTINGS_KEYS and C.DEFAULTS[k] is False and C.OLD_DEFAULTS[k] is False
    assert k not in C.PAID_SWITCHES and k not in C.ON_WHEN_NEW
    assert C.value({}, k) is False and C.value({"handoff": {}}, k) is False
    assert C.setting_problem(k, "true") and C.setting_problem(k, True) is None
    assert not HM.enabled({}) and not HM.enabled({"handoff": {"enabled": "true"}}) and HM.enabled({"handoff": {"enabled": True}})
    assert (HM.KNOWN_HOSTS, HM.CHECK_TIMEOUT_S, H.POLL_SECONDS, H.STALL_MINUTES) == ("~/.ssh/known_hosts", 8, 60, 20)
    for path in (C.EXAMPLE_CONFIG, C.STARTER_CONFIG, FIXTURE):
        cfg = C.load(path)
        assert C.get(cfg, k, "absent") is False, path
        for key, v in FILE_KEYS.items():
            assert C.get(cfg, key, "absent") == v, (path, key)
        assert isinstance(C.get(cfg, "handoff.machines"), list), path
    assert C.get(C.load(C.STARTER_CONFIG), "handoff.machines") == []
    for m in C.get(C.load(C.EXAMPLE_CONFIG), "handoff.machines"):        # placeholders: the design's own names
        assert m["name"] in ("desk", "laptop") and m.get("host", "") in ("", "laptop") and m["route"] in HM.ROUTES
    monkeypatch.setattr(C, "DEFAULT_CONFIG_PATHS", [C.STARTER_CONFIG])
    monkeypatch.setenv("FACTOTUM_DB", str(tmp_path / "none.db"))
    from factotum.__main__ import main
    assert main(["effective"]) == 0
    shown = {l.split()[0]: l for l in capsys.readouterr().out.splitlines()[2:]}
    assert shown[k].split()[1:] == ["false", "file"]
    monkeypatch.setattr(C, "DEFAULT_CONFIG_PATHS", [tmp_path / "bare.yaml"])
    (tmp_path / "bare.yaml").write_text("owner: {timezone: UTC}\n")
    assert main(["effective", k]) == 0
    assert [l.split() for l in capsys.readouterr().out.splitlines()[2:]] == [[k, "false", "default"]]


def _fixture_names() -> set[str]:
    """The fixture's person-like facts: machine names, aliases, hosts, users, wrapper paths, folder keys, repositories."""
    out = set()
    for m in C.load(FIXTURE)["handoff"]["machines"]:
        out |= {m["name"], *m.get("aliases", []), *(m[k] for k in ("host", "user", "wrapper") if m.get(k))}
    for f in C.load(FIXTURE)["handoff"].get("folders") or []:               # hand-off approval: the folders are the Settings key's
        out |= {f["key"], f["repo"]}
    return {s for s in out if s}


def test_no_machine_or_host_name_in_code():
    names = _fixture_names()
    assert len(names) >= 6
    for n in names:
        assert len(n) >= 6, n                                            # distinctive enough that a hit is a real one
    pat = re.compile("|".join(re.escape(n.lower()) for n in sorted(names, key=len, reverse=True)))
    hits = []
    for top in ("factotum", "tools", "tests"):
        for p in (ROOT / top).rglob("*"):
            if not p.is_file() or p.resolve() == FIXTURE.resolve() or "__pycache__" in p.parts or p.suffix in (".onnx", ".wasm", ".png", ".bin", ".gz"):
                continue
            try:
                text = p.read_text(errors="ignore").lower()
            except OSError:
                continue
            hits += [(str(p.relative_to(ROOT)), m.group(0)) for m in pat.finditer(text)]
    assert hits == []
    ex = C.EXAMPLE_CONFIG.read_text().lower()
    assert not pat.search(ex)


def test_the_suite_cannot_reach_a_machine():
    cfg = C.load(FIXTURE)
    cfg["handoff"] = {**cfg["handoff"], "enabled": True, "ssh_key": "/nonexistent/fixture-key"}
    ms = HM.machines(cfg)
    local = next(m for m in ms if m["route"] == "local")
    ssh = next(m for m in ms if m["route"] == "ssh")
    assert local["problem"] is None and ssh["problem"] is None
    for m in (local, ssh):
        with pytest.raises(RuntimeError, match="never reaches a machine"):
            HM.call(cfg, m["name"], "describe")
        with pytest.raises(RuntimeError, match="never reaches a machine"):
            HM.call(cfg, m["name"], "status", ["1"])
    assert HM.ready(cfg, local["name"], fresh=True)["ok"] is False          # readiness never raises: it is not ready, nothing ran


def test_fake_machine_answers_by_verb_and_records(fake_machine):
    cfg = C.load(FIXTURE)
    cfg["handoff"] = {**cfg["handoff"], "enabled": True}
    name = next(m for m in HM.machines(cfg) if m["route"] == "local")["name"]
    fake_machine.answer("status", {"state": "running", "alive": True})
    assert HM.clean_status(HM.call(cfg, name, "status", ["4"]))["state"] == "running"
    assert fake_machine.calls[-1]["verb"] == "status" and fake_machine.calls[-1]["args"] == ["4"]
    assert "ANTHROPIC_API_KEY" not in fake_machine.calls[-1]["env"]
