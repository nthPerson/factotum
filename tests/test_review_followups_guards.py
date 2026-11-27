"""Task stats, stage 1f, class test 5's two guards (beside tests/test_review_walk_parity.py, which is not edited): neither
recording's world can hold a follow-up question, and only the scheduler's job and the toast's route write the table, so
no Review route, review tool, aloud turn or Apply can make one."""
import re
from pathlib import Path

from lookup_helpers import callers
from review_parity import diff_run, golden_script
from review_said import said_script

from factotum.db import connect

ROOT = Path(__file__).resolve().parents[1]


def _followups(path) -> int:
    c = connect(path)
    try:
        return c.execute("SELECT COUNT(*) FROM followups").fetchone()[0]
    finally:
        c.close()


def test_the_recorded_worlds_hold_no_followup(cfg, tmp_path, monkeypatch):
    golden_script(tmp_path / "golden", cfg, monkeypatch)
    assert _followups(tmp_path / "golden" / "golden.db") == 0
    said_script(tmp_path / "said", cfg, monkeypatch)
    assert _followups(tmp_path / "said" / "said.db") == 0
    assert diff_run(0, cfg, tmp_path / "diff") == []
    assert _followups(tmp_path / "diff" / "diff-0" / "new.db") == 0


def test_only_the_scheduler_and_the_toast_write_followups():
    write = re.compile(r"\b(INSERT\s+(OR\s+\w+\s+)?INTO|UPDATE|DELETE\s+FROM|REPLACE\s+INTO)\s+followups\b", re.I)
    found = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "factotum").rglob("*.py") if write.search(p.read_text(encoding="utf-8")))
    assert found == ["factotum/followups.py"]
    assert callers("make_rows", module="followups") == {("scheduler.py", "tick")}
    assert callers("toast_offer", module="followups") == {("api.py", "stats_time_ask")}
    assert callers("seed", module="followups") == {("followups.py", "make_rows")}
