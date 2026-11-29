"""The planned day's stage 1, Task 3: the morning brief's "Planned today" section and its one line about passed plans."""
import importlib.util
import re
import shutil
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

from factotum import batches, brief, config as C, lifecycle, plans, review_queue
from factotum.db import connect, init_db, rows, upsert_task

ROOT = Path(__file__).resolve().parent.parent
BASE = "866f23c"      # on main; factotum/brief.py there is byte for byte the planned day's base (8e9a256)
TODAY = date(2026, 11, 1)


@pytest.fixture
def cfg():
    return C.load(Path(__file__).parent / "fixtures" / "factotum.fixture.yaml")


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "t.db")
    init_db(c)
    return c


def task(**kw):
    base = dict(id=1, name="x", project="COMPE 510", status="open", hard=0, mentions=1,
                created_at="2026-10-01T00:00:00+00:00", edited_at="2026-10-01T00:00:00+00:00", last_mention_at="2026-10-01")
    base.update(kw)
    return base


def plan(conn, tid, day, today=TODAY):
    r = batches.apply(conn, [{"op": "plan", "task_id": tid, "fields": {"day": day}}], "ui", today)
    assert r["skipped"] == [], r
    conn.commit()


def _before():
    """factotum/brief.py as the planned day's base commit left it, loaded beside today's; a skip where git or that commit is
    missing (a shallow clone, a history rewritten at release)."""
    if shutil.which("git") is None:
        pytest.skip("no git")
    got = subprocess.run(["git", "show", f"{BASE}:factotum/brief.py"], cwd=ROOT, capture_output=True, text=True)
    if got.returncode != 0:
        pytest.skip(f"{BASE} is not in this repository: the brief before the planned day cannot be read")
    src = got.stdout
    name = "factotum._brief_before_planned"
    spec = importlib.util.spec_from_loader(name, loader=None)
    mod = importlib.util.module_from_spec(spec)
    mod.__package__ = "factotum"
    sys.modules[name] = mod
    exec(compile(src, "brief_before_planned.py", "exec"), mod.__dict__)
    return mod


def _world(conn):
    upsert_task(conn, task(id=1, name="Overdue open", due="2026-10-29", hard=1))
    upsert_task(conn, task(id=2, name="Today open", due="2026-11-01"))
    upsert_task(conn, task(id=3, name="Tomorrow open", due="2026-11-02"))
    upsert_task(conn, task(id=4, name="Undated backlog"))
    upsert_task(conn, task(id=5, name="Later one", snoozed_until="2026-11-05"))
    conn.commit()


def section_lines(text: str, title: str) -> list[str]:
    body = text.split(f"\n{title}\n{'-' * len(title)}\n")[1]
    return body.split("\n\n")[0].split("\n")


def test_with_no_plans_the_brief_is_byte_for_byte_as_before(conn, cfg):
    _world(conn)
    old = _before().build(conn, cfg, TODAY)
    new = brief.build(conn, cfg, TODAY)
    assert (new["subject"], new["text"], new["html"]) == (old["subject"], old["text"], old["html"])
    assert "Planned today" not in new["text"]


def test_the_old_brief_is_skipped_not_an_error_where_its_commit_is_missing(monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], "BASE", "0" * 40)
    with pytest.raises(pytest.skip.Exception, match="is not in this repository"):
        _before()


def test_planned_today_follows_top_with_the_earlier_line(conn, cfg):
    _world(conn)
    upsert_task(conn, task(id=6, name="Planned open"))
    upsert_task(conn, task(id=7, name="Planned before"))
    upsert_task(conn, task(id=8, name="Planned before too"))
    conn.commit()
    plan(conn, 6, TODAY.isoformat())
    plan(conn, 7, "2026-10-30", today=date(2026, 10, 30))
    plan(conn, 8, "2026-10-29", today=date(2026, 10, 29))
    t = brief.build(conn, cfg, TODAY)["text"]
    assert t.index("\nTop\n") < t.index("\nPlanned today\n")
    assert t.index("\nPlanned today\n") < t.index("\nOverdue · hard deadlines\n")
    lines = section_lines(t, "Planned today")
    assert lines[0].startswith("  Task-6 Planned open") and lines[1:] == ["  Two planned earlier and still open."]
    plan(conn, 8, None, today=TODAY)
    t = brief.build(conn, cfg, TODAY)["text"]
    assert section_lines(t, "Planned today")[1:] == ["  One planned earlier and still open."]
    plan(conn, 6, None, today=TODAY)
    t = brief.build(conn, cfg, TODAY)["text"]
    assert section_lines(t, "Planned today") == ["  One planned earlier and still open."]


def test_a_task_due_today_and_planned_today_is_listed_once(conn, cfg):
    _world(conn)
    plan(conn, 2, TODAY.isoformat())
    plan(conn, 1, TODAY.isoformat())
    t = brief.build(conn, cfg, TODAY)["text"]
    assert "Planned today" not in t
    assert t.count("Task-2 ") == 1 and "Task-2 Today open" in section_lines(t, "Due today")[0]
    assert t.count("Task-1 ") == 1


def test_a_later_task_is_not_listed(conn, cfg):
    _world(conn)
    plan(conn, 5, TODAY.isoformat())
    t = brief.build(conn, cfg, TODAY)["text"]
    assert "Task-5 " not in t and "Planned today" not in t


def fading_world(conn):
    quiet = (TODAY - timedelta(days=30)).isoformat()
    upsert_task(conn, task(id=5, name="Fading", created_at=quiet + "T00:00:00+00:00", edited_at=quiet + "T00:00:00+00:00",
                           last_mention_at=quiet, last_reviewed_at=quiet, last_offered_at=(TODAY - timedelta(days=10)).isoformat()))
    conn.commit()


def foot_n(b):
    m = re.search(r"Review holds (\d+) item", b["text"])
    return int(m.group(1)) if m else 0


def test_the_foot_counts_as_review_does_with_a_planned_fading_task(conn, cfg):
    fading_world(conn)
    n = review_queue.count(conn, cfg, TODAY)
    assert n >= 1 and foot_n(brief.build(conn, cfg, TODAY)) == n
    plan(conn, 5, TODAY.isoformat())
    m = review_queue.count(conn, cfg, TODAY)
    assert m == n - 1 and foot_n(brief.build(conn, cfg, TODAY)) == m


def test_every_plan_word_passes_the_forbidden_words():
    said = list(brief.PLAN_WORDS.values()) + [brief.earlier_line(n) for n in (1, 2, 12)]
    assert brief.earlier_line(1) == "One planned earlier and still open."
    assert brief.earlier_line(12) == "Twelve planned earlier and still open."
    for s in said:
        for w in ("overdue", "slipped", "late", "blocked", "dependency"):
            assert w not in s.lower(), (w, s)
