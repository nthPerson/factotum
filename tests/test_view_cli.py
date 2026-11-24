"""`python -m factotum view NAME …` and `view sizes` (stage 0 of the assistant, Task 6): read-only commands that print a
named view and what would be said for it, or how many open tasks carry each size. They never migrate and never create
a database (as `aloud-report`). The owner's day is fixed (no wall clock): DAY, a Wednesday."""
import json
from datetime import date, datetime

from conftest import FIXTURE
from factotum import reminders
from factotum.db import connect, init_db, set_setting, upsert_task
from screen_helpers import _projects

DAY = date(2026, 11, 25)


def _db(tmp_path, monkeypatch, cfg, more=()):
    p = tmp_path / "f.db"
    c = connect(p)
    init_db(c)
    plain = _projects(cfg)["plain"]
    base = dict(project=plain, status="open", hard=0, mentions=1, created_at="2026-10-01T08:00:00+00:00",
                edited_at="2026-10-01T08:00:00+00:00", last_mention_at="2026-11-20")
    assert upsert_task(c, dict(base, name="Order lab gloves", effort="XS", source="Plaud")) == 1
    assert upsert_task(c, dict(base, name="Call the plumber", source="Manual")) == 2
    assert upsert_task(c, dict(base, name="Renew the parking permit", source="Manual", due="2026-11-19", hard=1)) == 3
    upsert_task(c, dict(base, name="Old and done", source="Manual", effort="XS", status="done"))
    for kw in more:
        upsert_task(c, dict(base, **kw))
    c.commit()
    c.close()
    monkeypatch.setenv("FACTOTUM_DB", str(p))
    monkeypatch.setenv("FACTOTUM_CONFIG", str(FIXTURE))
    monkeypatch.setattr(reminders, "local_now", lambda c: datetime(DAY.year, DAY.month, DAY.day, 9, 0))
    return p


def test_view_reads_only_and_never_migrates(tmp_path, monkeypatch, capsys, cfg):
    from factotum import __main__ as M
    p = _db(tmp_path, monkeypatch, cfg)
    opened = []
    real = M._open_reading
    monkeypatch.setattr(M, "_open_reading", lambda path: opened.append(path) or real(path))
    before, names = p.read_bytes(), sorted(x.name for x in tmp_path.iterdir())
    argvs = (["view", "overdue"], ["view", "overdue", "--say"], ["view", "overdue", "--json"], ["view", "sizes"],
             ["view", "most_important", "--say"], ["view", "due", "--window", "this week", "--say"])
    for argv in argvs:
        assert M.main(argv) == 0, argv
    capsys.readouterr()
    assert len(opened) == len(argvs)                          # opened `query_only`, never through `connect` and `init_db`
    assert p.read_bytes() == before and sorted(x.name for x in tmp_path.iterdir()) == names
    assert not (tmp_path / "f.db-wal").exists() and not (tmp_path / "f.db-shm").exists()
    c = connect(p)
    c.execute("ALTER TABLE aloud_turns DROP COLUMN claude_ms")
    c.commit()
    c.close()
    before = p.read_bytes()
    for argv in (["view", "overdue"], ["view", "sizes"]):
        assert M.main(argv) == 1
        out = capsys.readouterr()
        assert out.out.strip().splitlines() == [
            "view reads only and this database is older than this code (it has no aloud_turns.claude_ms); run it on a copy made after a start of this release."]
    assert p.read_bytes() == before
    missing = tmp_path / "none.db"
    monkeypatch.setenv("FACTOTUM_DB", str(missing))
    for argv in (["view", "overdue"], ["view", "sizes"]):
        assert M.main(argv) == 2
        out = capsys.readouterr()
        assert out.out == "" and out.err.strip().splitlines() == [f"view: no database at {missing}; it reads only and never makes one"]
    assert not missing.exists()


def test_view_lists_and_says(tmp_path, monkeypatch, capsys, cfg):
    from factotum.__main__ import main
    _db(tmp_path, monkeypatch, cfg)
    assert main(["view", "overdue"]) == 0
    assert capsys.readouterr().out.splitlines() == ["overdue · 1 of 1", "1. Task-3 Renew the parking permit",
                                                    "   Renew the parking permit, was due six days ago, firm."]
    assert main(["view", "overdue", "--say"]) == 0                          # the owner's day, not the machine's
    assert capsys.readouterr().out.splitlines() == ["Renew the parking permit, was due six days ago, firm."]
    assert main(["view", "overdue", "--json"]) == 0
    j = json.loads(capsys.readouterr().out)
    assert j["keys"] == ["t:3"] and j["total"] == 1 and "rows" not in j and "names" not in j and j["today"] == DAY.isoformat()
    assert main(["view", "all_open"]) == 0
    assert capsys.readouterr().out.splitlines()[0] == "all_open · 3 of 3"
    assert main(["view", "fits", "--minutes", "10", "--say"]) == 0
    assert capsys.readouterr().out.splitlines() == ["Order lab gloves, no date, sized extra small. Two have no size yet."]
    assert main(["view", "fits", "--minutes", "10"]) == 0
    assert capsys.readouterr().out.splitlines() == ["fits · 1 of 1", "1. Task-1 Order lab gloves", "   Order lab gloves, no date, sized extra small.",
                                                    "left out: unsized 2"]
    assert main(["view", "review", "--say"]) == 1
    assert capsys.readouterr().out.splitlines() == ["view: the review view has no list words; Review says its own"]


def test_view_refuses_what_it_cannot_resolve(tmp_path, monkeypatch, capsys, cfg):
    from factotum.__main__ import main
    _db(tmp_path, monkeypatch, cfg)
    assert main(["view", "project", "--project", "quantum"]) == 1
    assert capsys.readouterr().out.splitlines() == ["view: no_project"]
    assert main(["view", "project", "--project", "bda"]) == 1
    assert capsys.readouterr().out.splitlines() == ["view: which_project (BDA M.S., BDA 696)"]
    assert main(["view", "due"]) == 1
    assert capsys.readouterr().out.splitlines() == ["view: no_window"]


def test_view_quick_says_it_has_no_list_and_exits_2(tmp_path, monkeypatch, capsys, cfg):
    """`quick` picks within the list a voice session heard (stage 3, Task 3): a terminal has none, so the command says so in
    one plain line and exits 2, never a traceback; with --say or --json as well."""
    from factotum.__main__ import main
    _db(tmp_path, monkeypatch, cfg)
    for argv in (["view", "quick"], ["view", "quick", "--say"], ["view", "quick", "--json"]):
        assert main(argv) == 2, argv
        out = capsys.readouterr()
        assert out.out.splitlines() == ["view: no_list (quick picks within the list a voice session heard; a terminal has none)"]
        assert out.err == ""


def test_view_sizes(tmp_path, monkeypatch, capsys, cfg):
    from factotum.__main__ import main
    _db(tmp_path, monkeypatch, cfg)
    assert main(["view", "sizes"]) == 0
    assert capsys.readouterr().out.splitlines() == ["XS       1  Plaud 1", "S        0", "M        0", "L        0", "none     2  Manual 2"]
    (tmp_path / "b").mkdir()
    _db(tmp_path / "b", monkeypatch, cfg, more=[dict(name="Quiz", source="Canvas", effort="S"), dict(name="Read", source="Manual", effort="S"),
                                               dict(name="Lab", source="Manual", effort="S"), dict(name="Odd", source="Plaud", effort="XL")])
    assert main(["view", "sizes"]) == 0                     # sources by count; a size the config does not list, before none
    assert capsys.readouterr().out.splitlines() == ["XS       1  Plaud 1", "S        3  Manual 2, Canvas 1", "M        0", "L        0",
                                                    "XL       1  Plaud 1", "none     2  Manual 2"]


def test_view_says_a_loose_match_first(tmp_path, monkeypatch, capsys, cfg):
    from factotum.__main__ import main
    _db(tmp_path, monkeypatch, cfg)
    assert main(["view", "project", "--project", "caltran", "--say"]) == 0
    assert capsys.readouterr().out.splitlines() == ["I took that as Caltrans. Nothing open for Caltrans."]
    assert main(["view", "project", "--project", "caltrans", "--say"]) == 0
    assert capsys.readouterr().out.splitlines() == ["Nothing open for Caltrans."]


def test_view_counts_beyond_the_cut(tmp_path, monkeypatch, capsys, cfg):
    from factotum.__main__ import main
    _db(tmp_path, monkeypatch, cfg, more=[dict(name=f"Filler {i}") for i in range(498)])
    assert main(["view", "all_open"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "all_open · 500 of 501" and len(out) == 101           # at most 50 rows printed, each with its line


def test_view_says_the_owners_day_and_reads_the_settings(tmp_path, monkeypatch, capsys, cfg):
    """A task added at 05:00 UTC on the 26th is the owner's 25th (Los Angeles): "today". And a Settings override (the
    project weights) is the config the view ranks with."""
    from factotum.__main__ import main
    ps = {p["name"]: p.get("weight") for p in cfg["taxonomy"]["projects"]}
    high = next(n for n, w in ps.items() if w == "high")
    low = next(n for n, w in ps.items() if w == "low")
    p = _db(tmp_path, monkeypatch, cfg, more=[dict(name="Late add", created_at="2026-11-26T05:00:00+00:00"),
                                              dict(name="Weighty one", project=high), dict(name="Light one", project=low)])
    assert main(["view", "added", "--window", "this week", "--say"]) == 0
    assert capsys.readouterr().out.splitlines() == ["One added in the last seven days. Late add, added today."]
    assert main(["view", "added", "--window", "next week", "--say"]) == 1
    assert capsys.readouterr().out.splitlines() == ["view: past_only", "I can say what was added today, yesterday, or in the last few days."]
    assert main(["view", "freed", "--window", "by friday"]) == 1
    assert capsys.readouterr().out.splitlines() == ["view: past_only"]
    order = lambda: [ln.split(" ", 1)[1] for ln in capsys.readouterr().out.splitlines()[1:] if ln.split(" ", 1)[1] in ("Task-6 Weighty one", "Task-7 Light one")]
    assert main(["view", "all_open"]) == 0
    assert order() == ["Task-6 Weighty one", "Task-7 Light one"]
    c = connect(p)
    set_setting(c, "scoring.project_weights", {"high": 0, "medium": 0, "low": 60})
    c.commit()
    c.close()
    assert main(["view", "all_open"]) == 0
    assert order() == ["Task-7 Light one", "Task-6 Weighty one"]
