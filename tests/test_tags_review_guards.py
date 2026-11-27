"""Task stats 1b, class test 5 (ADVERSARIAL): tags stay off Review's path. Review's recordings and the differential answer as
recorded with tags planted on every task of their worlds; only batches.py writes `task_tags`; no Review module names a tag
table. The protected files (tests/review_parity.py, tests/review_said.py, tests/golden/) are imported, never edited."""
import json
import re
from pathlib import Path

import review_parity as R
import review_said as S

from factotum.db import now_iso

ROOT = Path(__file__).resolve().parents[1]
TAG_TABLES = ("task_tags", "tag_attempts", "tag_suggestions", "tag_checks")
PLANT = (("type", "writing"), ("skill", "python"), ("signal", "decided"))


def _plant(conn) -> None:
    """One task_tags row of each list on every task of the world, tied to the world's first batch (the worlds hold none when
    built, so the first batch the script makes: id 1, and the rows are live from that Apply on). A database without the
    table is left as it is (none here: diff_run's old world is today's init_db with 00c6c5a's pass tables). Commits."""
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'task_tags'").fetchone() is None:
        return
    first = conn.execute("SELECT MIN(id) FROM batches").fetchone()[0] or 1
    for (tid,) in conn.execute("SELECT id FROM tasks ORDER BY id").fetchall():
        for lst, key in PLANT:
            conn.execute("INSERT INTO task_tags (task_id, list, key, by, batch_id, at) VALUES (?, ?, ?, 'model', ?, ?)",
                         (tid, lst, key, first, now_iso()))
    conn.commit()


def test_the_recordings_pass_with_tags_on_their_tasks(cfg, tmp_path, monkeypatch):
    orig_world, orig_said = R.parity_world, S.said_world
    planted: list[int] = []

    def world(conn, c):
        ids = orig_world(conn, c)
        _plant(conn)
        planted.append(conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE name = 'task_tags'").fetchone()[0])
        return ids

    def said(conn):
        orig_said(conn)
        _plant(conn)

    monkeypatch.setattr(R, "parity_world", world)
    monkeypatch.setattr(S, "said_world", said)

    steps, _ = R.golden_script(tmp_path / "golden", cfg, monkeypatch)
    golden = R.load_golden()
    assert len(steps) == golden["steps"] == len(golden["lines"])
    for got, want in zip(steps, golden["lines"]):
        assert json.loads(R.dump_step(got)) == want, f"step {want['n']} {want['call']}"
    from factotum.db import connect
    c = connect(tmp_path / "golden" / "golden.db")
    assert c.execute("SELECT COUNT(*) FROM task_tags").fetchone()[0] >= 30          # the rows were there through the run
    c.close()

    said_steps, _ = S.said_script(tmp_path / "said", cfg, monkeypatch)
    assert S.same_said(said_steps, S.load_said()["lines"]) == []

    assert R.diff_run(0, cfg, tmp_path / "diff") == []
    assert planted[-2:] == [1, 1]        # diff_run: both worlds planted (make_old_db runs today's init_db, then the frozen pass DDL)


def test_only_batches_writes_task_tags():
    write = re.compile(r"\b(INSERT\s+(OR\s+\w+\s+)?INTO|UPDATE|DELETE\s+FROM|REPLACE\s+INTO)\s+task_tags\b", re.I)
    found = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "factotum").rglob("*.py") if write.search(p.read_text(encoding="utf-8")))
    assert found == ["factotum/batches.py"]


def test_no_review_module_names_a_tag_table():
    f = ROOT / "factotum"
    files = sorted(f.glob("review_*.py")) + [f / "walk.py", f / "followups.py", f / "aloud" / "turns.py", f / "aloud" / "match.py"]
    named = re.compile(r"\b(" + "|".join(TAG_TABLES) + r")\b")
    imports = re.compile(r"^\s*(from\s+\.+\s+import\s+.*\btags\b|from\s+\.+tags\s+import|import\s+factotum\.tags)", re.M)
    assert len(files) > 6
    for p in files:
        text = p.read_text(encoding="utf-8")
        assert not named.search(text), p.name
        if p.name == "followups.py":
            continue                 # 1t: the rule reads tags.state and tags.lists (reads only); it still names no tag table
        assert not imports.search(text), p.name
