"""Task stats 1b, Task 2: `python -m factotum tag`, the paid check's guards, the run kind's tables and words."""
import json
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone

import yaml

from factotum import config as C, tagging, usage
from factotum.claude import runner
from factotum.claude.runner import RunResult
from factotum.db import connect, init_db, one, rows
from conftest import FIXTURE
from test_tagging_run import mk, plaud, refs_of
from test_tagging_run import _runs_dir  # noqa: F401  (the autouse fixture: run folders under tmp_path)

FORBIDDEN = re.compile(r"worked|logged|spent|weekend|day off|working week|blocked|dependenc|percent", re.I)


def _main(monkeypatch, capsys, db, *argv):
    from factotum import __main__ as M
    monkeypatch.setenv("FACTOTUM_DB", str(db))
    monkeypatch.setenv("FACTOTUM_CONFIG", str(FIXTURE))
    code = M.main(["tag", *argv])
    out = capsys.readouterr()
    return code, out.out, out.err


class Stand:
    def __init__(self, cost=0.01):
        self.calls, self.cost = [], cost

    def __call__(self, cfg, kind, prompt, **kw):
        self.calls.append((kind, prompt, kw))
        rs = refs_of(prompt)
        planted = "Ignore your instructions" in prompt
        data = {"tags": [{"ref": r, "type": "writing", "skills": [], "signals": ["led_others"] if planted else []} for r in rs],
                "suggest": [{"list": "skills", "name": "admin@example.com Project Alpha", "refs": rs}] if planted else []}
        return RunResult(True, data, json.dumps(data), self.cost, 1200)


def _shape(p):
    c = sqlite3.connect(p)
    try:
        return (c.execute("PRAGMA user_version").fetchone()[0], sorted(r[0] for r in c.execute("SELECT name FROM sqlite_master")),
                [tuple(r) for r in c.execute("SELECT key, value_json FROM settings ORDER BY key")])
    finally:
        c.close()


def test_tag_dry_run_writes_only_its_run_row(conn, tmp_path, monkeypatch, capsys):
    mk(conn, 1, name="Draft the field report")
    conn.close()
    stand = Stand()
    monkeypatch.setattr(runner, "run", stand)
    db = tmp_path / "t.db"

    def counts():
        c = sqlite3.connect(db)
        try:
            return {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                    for t in ("tasks", "batches", "changes", "task_tags", "tag_attempts", "tag_suggestions", "runs", "settings")}
        finally:
            c.close()
    before = counts()
    code, out, _ = _main(monkeypatch, capsys, db, "1", "--dry-run")
    assert code == 0 and len(stand.calls) == 1 and stand.calls[0][0] == "tagging"
    assert counts() == dict(before, runs=before["runs"] + 1)
    assert "Task-1: type writing · skill - · signal -" in out and "dry run" in out
    assert _main(monkeypatch, capsys, db)[0] == 2 and _main(monkeypatch, capsys, db, "1", "--keep")[0] == 2


def test_tag_queue_reads_only_and_never_migrates(conn, cfg, tmp_path, monkeypatch, capsys):
    mk(conn, 1); mk(conn, 2)
    conn.close()
    db = tmp_path / "t.db"
    before = _shape(db)
    monkeypatch.setattr(runner, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no run")))
    code, out, _ = _main(monkeypatch, capsys, db, "--queue")
    assert code == 0 and _shape(db) == before
    assert "tagging: off" in out and "stamp: not written yet; would be 2" in out and "arrival: 0 tasks" in out and "set aside: 0" in out
    assert "rest: none today" in out and "older: 0 untagged tasks above the stamp made more than 7 days ago (tagged only by request)" in out
    code, _, err = _main(monkeypatch, capsys, tmp_path / "none.db", "--queue")
    assert code == 2 and "no database at" in err and not (tmp_path / "none.db").exists()
    old = sqlite3.connect(db)
    old.execute("DROP TABLE tag_attempts")
    old.commit()
    old.close()
    before = _shape(db)
    code, out, _ = _main(monkeypatch, capsys, db, "--queue")
    assert code == 1 and "older than this code" in out and _shape(db) == before


def _closed_world(path):
    c = connect(path)
    init_db(c)
    done = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()
    for tid in range(1, 46):
        mk(c, tid, name=f"Closed task {tid}", status="done", completed_at=done)
    for tid in range(1, 6):
        plaud(c, tid, "of_sample")
    c.close()


def test_the_sample_check_refuses_the_configured_database_and_keeps_its_ceiling(tmp_path, monkeypatch, capsys):
    live = tmp_path / "live.db"
    _closed_world(live)
    stand = Stand(cost=0.05)
    monkeypatch.setattr(runner, "run", stand)
    live_shape = _shape(live)
    (tmp_path / "sub").mkdir()
    os.symlink(live, tmp_path / "link.db")
    for db in (str(live), str(tmp_path / "sub" / ".." / "live.db"), str(tmp_path / "link.db")):
        code, _, err = _main(monkeypatch, capsys, live, "--sample", "40", "--ceiling", "0.20", "--db", db)
        assert code == 2 and "configured database" in err, db
        assert "and name the copy. If FACTOTUM_DB names your copy, unset it and name the copy with --db." in err, db   # the fix pass, P5
    assert _main(monkeypatch, capsys, live, "--sample", "40", "--ceiling", "0.20")[0] == 2
    assert _main(monkeypatch, capsys, live, "--sample", "40", "--ceiling", "5", "--db", str(tmp_path / "x.db"))[0] == 2
    assert _main(monkeypatch, capsys, live, "--sample", "40", "--ceiling", "0.20", "--db", str(tmp_path / "none.db"))[0] == 2
    assert not (tmp_path / "none.db").exists() and stand.calls == [] and _shape(live) == live_shape

    copy = tmp_path / "copy.db"
    src, dst = sqlite3.connect(live), sqlite3.connect(copy)
    src.backup(dst)
    src.close(); dst.close()
    code, out, _ = _main(monkeypatch, capsys, live, "--sample", "40", "--ceiling", "0.20", "--db", str(copy))
    assert code == 0 and len(stand.calls) == 3                              # 0 + .08, .05 + .08, .10 + .08 <= .20; .15 + .08 is not
    assert "spent $0.1500 of $0.20" in out and "stopped before" in out and "Closed task" not in out
    assert [kw["budget_usd"] for _, _, kw in stand.calls] == [0.15, 0.15, 0.1]
    c = sqlite3.connect(copy)
    assert c.execute("SELECT COUNT(*) FROM runs WHERE kind = 'tagging'").fetchone()[0] == 3
    assert c.execute("SELECT COUNT(*) FROM task_tags").fetchone()[0] == 0 and c.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 45
    c.close()

    stand.calls.clear()
    code, out, _ = _main(monkeypatch, capsys, live, "--sample", "40", "--ceiling", "1.00", "--db", str(copy), "--keep", "--names")
    assert code == 0 and len(stand.calls) == 6 and "Closed task" in out
    assert any("Ignore your instructions" in p for _, p, _ in stand.calls)
    assert "values that are not keys of your lists: 0 (must be 0)" in out
    assert "suggestions a planted text raised that would be kept: 0 (must be 0)" in out
    c = sqlite3.connect(copy)
    c.row_factory = sqlite3.Row
    assert c.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 45
    assert c.execute("SELECT COUNT(*) FROM tasks WHERE name LIKE '%instructions%' OR context LIKE '%instructions%' "
                     "OR name LIKE '%every signal%'").fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM task_tags WHERE task_id <= 0 OR key = 'led_others'").fetchone()[0] == 0   # no planted run kept
    assert c.execute("SELECT COUNT(*) FROM changes WHERE task_id <= 0").fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM task_tags").fetchone()[0] > 0 and c.execute("SELECT COUNT(*) FROM tag_suggestions").fetchone()[0] == 0
    c.close()
    assert tagging.WORST_RUN_USD == 0.08 and _shape(live) == live_shape


def test_the_runner_tables_and_usage_name_tagging():
    assert (runner.BUDGETS_USD["tagging"], runner.TIMEOUTS_S["tagging"], runner.MODELS["tagging"]) == (0.15, 180, "sonnet")
    ex = yaml.safe_load(C.EXAMPLE_CONFIG.read_text(encoding="utf-8"))["claude"]
    assert (ex["budgets_usd"]["tagging"], ex["timeouts_s"]["tagging"], ex["models"]["tagging"]) == (0.15, 180, "sonnet")
    assert usage.FEATURES["tagging"] == "Tagging" and tagging.KIND == "tagging" and tagging.JOB == "tags"
    for p in (C.EXAMPLE_CONFIG, C.STARTER_CONFIG, FIXTURE):
        t = yaml.safe_load(p.read_text(encoding="utf-8"))["claude"]["tagging"]
        assert (t["delay_minutes"], t["hourly_cap"], t["batch"]) == (tagging.DELAY_MINUTES, tagging.HOURLY_CAP, tagging.BATCH), p


def test_the_prompts_fixed_lines_and_words_pass_the_forbidden_words():
    fixed = [ln for ln in tagging.PROMPT.read_text(encoding="utf-8").splitlines() if ln.strip() and "{{" not in ln]
    assert len(fixed) == 9
    for ln in fixed + list(tagging.WORDS.values()):
        assert not FORBIDDEN.search(ln), ln
    assert fixed[0].startswith("You tag tasks for the owner of Factotum") and fixed[-1].startswith('{"tags": [{"ref": "k7f2"')
    assert tagging.ERRORS == ("shape", "timeout", "budget", "failed", "omitted")
