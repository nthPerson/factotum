"""The assistant, stage 1, Task 5: one reading of a Top rank (`definitions.top_rank`) wherever a reader outside Review orders
by it or decides Top membership, and the Top number said is the rail's (`definitions.top_places`, Later rows kept in place)."""
import re
from datetime import date, timedelta
from pathlib import Path

import pytest

from factotum import brief, definitions as Df, mcp_server as M, planner, search, summary, views
from factotum.db import rows, upsert_task

from conftest import task

TODAY = date(2026, 11, 1)
FACTOTUM = Path(__file__).resolve().parent.parent / "factotum"


def D(n):
    return (TODAY + timedelta(days=n)).isoformat()


def put(conn, i, rank, **kw):
    upsert_task(conn, task(id=i, name=f"Task number {i}", **kw))
    conn.execute("UPDATE tasks SET top_rank = ? WHERE id = ?", (rank, i))      # a hand edit: any value SQLite keeps
    conn.commit()


def q(ctx, **args):
    return next(t for t in M.TOOLS if t["name"] == "tasks_query")["fn"](ctx, args)


def top_section(text):
    m = re.search(r"\nTop\n---\n(.*?)(?:\n\n|\Z)", text, re.S)
    return m.group(1) if m else ""


def read_rank(conn, i):
    return Df.top_rank(rows(conn, "SELECT * FROM tasks WHERE id = ?", (i,))[0])


STORED = ["x", "", "2", 2.0, 2.5, True, 0, -1, 10 ** 15, 2 ** 62]


@pytest.mark.parametrize("value", STORED, ids=repr)
def test_a_stored_rank_is_read_the_same_everywhere_outside_review(conn, cfg, tmp_path, value):
    put(conn, 1, value)
    put(conn, 2, 1)
    real = read_rank(conn, 1) is not None
    b = brief.build(conn, cfg, TODAY)
    assert ("Task-1 " in top_section(b["text"])) == real
    assert "Task-2 " in top_section(b["text"])
    pb = planner.bundle(conn, cfg, TODAY)
    ranked = [r["id"] for r in pb["rows"] if r["id"] in (1, 2)]
    r1 = read_rank(conn, 1)
    assert ranked == ([1, 2] if r1 is not None and r1 < 1 else [2, 1]) or (r1 == 1 and sorted(ranked) == [1, 2])      # a tie is the score's
    assert (" top " in planner.sections(pb, TODAY, cfg)["rows"].split("Task-1 ")[1].split("\n")[0]) == real
    ctx = M.Context(conn, cfg, run_dir=tmp_path, today=TODAY)
    by = {t["id"]: t for t in q(ctx)["tasks"]}
    assert ("Top list" in by[1].get("why", "")) == real
    assert "Top list" in by[2]["why"]
    lists = views.screen_lists(conn, cfg, today=TODAY)
    top_ids = [2] if not real else sorted([1, 2], key=lambda i: read_rank(conn, i))
    assert lists["top"] == top_ids
    assert [int(k[2:]) for k in views.run(conn, cfg, "top", {}, today=TODAY)["keys"]] == top_ids
    mi = views.run(conn, cfg, "most_important", {}, today=TODAY)
    assert [int(k[2:]) for k in mi["keys"]][:len(top_ids)] == top_ids
    focus = summary.focus(rows(conn, "SELECT * FROM tasks"), TODAY, cfg)
    assert (1 in focus) == real
    found = {t["id"] for t in search.run(conn, cfg, TODAY, flags=["top"])["results"]}
    assert found == set(top_ids)


def test_the_brief_with_a_text_rank_is_the_brief_without_that_rank(conn, cfg):
    put(conn, 1, "x")
    put(conn, 2, 2)
    put(conn, 3, 1)
    with_text = brief.build(conn, cfg, TODAY)
    conn.execute("UPDATE tasks SET top_rank = NULL WHERE id = 1")
    conn.commit()
    without = brief.build(conn, cfg, TODAY)
    assert with_text == without
    assert [m for m in re.findall(r"Task-(\d+)", top_section(with_text["text"]))] == ["3", "2"]


def test_tasks_query_with_a_text_rank_sorts_it_as_unranked_and_cuts_nothing_new(conn, cfg, tmp_path):
    put(conn, 1, "x")
    put(conn, 2, 3)
    put(conn, 3, 1)
    ctx = M.Context(conn, cfg, run_dir=tmp_path, today=TODAY)
    res = q(ctx)
    assert [t["id"] for t in res["tasks"]][:2] == [3, 2] and res["total"] == 3 and res["cut"] == 0
    assert "Top" not in res["tasks"][-1].get("why", "") and res["tasks"][-1]["id"] == 1


def _four(conn, third_later):
    for i in (1, 2, 3, 4):
        put(conn, i, i, **({"snoozed_until": D(3)} if i == 3 and third_later else {}))


def test_the_top_number_said_is_the_rails(conn, cfg, tmp_path):
    _four(conn, third_later=True)
    ctx = M.Context(conn, cfg, run_dir=tmp_path, today=TODAY)
    by = {t["id"]: t for t in q(ctx)["tasks"]}
    assert by[4]["why"] == "It's fourth on your Top list." and "Top" not in by[3].get("why", "")
    v = views.run(conn, cfg, "most_important", {}, today=TODAY)
    assert v["reasons"]["t:4"]["why_n"] == 4 and v["reasons"]["t:2"]["why_n"] == 2 and v["reasons"].get("t:3", {}).get("why") != "top"
    assert re.findall(r"Task-(\d+)", top_section(brief.build(conn, cfg, TODAY)["text"]))[:2] == ["1", "2"]


def test_a_later_task_asked_for_with_offered_false_is_left_out_later_with_no_top_sentence_and_the_fourth_says_fourth(conn, cfg, tmp_path):
    """Ruling 6: ranks 1 to 4 with the third set for Later, asked for with `offered=False`: the Later row is listed with
    `left_out: later` and no Top sentence of its own (its why is its next reason, or none), and keeps its place, so the
    fourth is still said fourth."""
    _four(conn, third_later=True)
    ctx = M.Context(conn, cfg, run_dir=tmp_path, today=TODAY)
    by = {t["id"]: t for t in q(ctx, offered=False)["tasks"]}
    assert by[3]["left_out"] == "later" and "Top" not in (by[3].get("why") or "")
    assert [by[i].get("left_out") for i in (1, 2, 4)] == [None, None, None]
    assert by[1]["why"] == "It's first on your Top list." and by[2]["why"] == "It's second on your Top list."
    assert by[4]["why"] == "It's fourth on your Top list."


def test_a_staged_pin_is_numbered_in_a_view_as_applied_and_in_the_tool_as_stored(conn, cfg, tmp_path):
    for i in (1, 2, 3, 4):
        put(conn, i, i)
    put(conn, 5, None)
    entries = [("5:top", {"task_id": 5, "op": "pin_top", "fields": {}})]
    v = views.run(conn, cfg, "most_important", {}, today=TODAY, entries=entries)
    assert v["reasons"]["t:5"]["why_n"] == 5                                  # as applied: pin_top takes rank 99, the last place
    ctx = M.Context(conn, cfg, run_dir=tmp_path, today=TODAY)
    by = {t["id"]: t for t in q(ctx)["tasks"]}
    assert "Top" not in by[5].get("why", "") and by[4]["why"] == "It's fourth on your Top list."      # as stored: nothing staged is read


def test_top_places_is_the_rails_order():
    rows_ = [dict(id=10, top_rank=3, snoozed_until=D(3)), dict(id=11, top_rank=1), dict(id=12, top_rank=2), dict(id=13, top_rank=None),
             dict(id=14, top_rank="x"), dict(id=15, top_rank=0)]
    assert Df.top_places(rows_) == {11: 1, 12: 2, 10: 3}                  # the Later row keeps its number
    ties = [dict(id=21, top_rank=1, due=D(5)), dict(id=22, top_rank=1, due=D(2)), dict(id=20, top_rank=1)]
    assert Df.top_places(ties) == {22: 1, 21: 2, 20: 3}                   # equal ranks: due, then id (the rail's order of the API's rows)
    assert Df.top_places([dict(id=1, top_rank=-1), dict(id=2, top_rank=1)]) == {1: 1, 2: 2}
    assert Df.top_places([]) == {}


# Every raw read of a rank that is left, counted per file (each match of READ, two on one line count two): Review's own (it
# keeps its reads in this stage; the walk's kinds move them in stage 2), the writers, and the readers of a staged entry or of
# the row that are not orders or membership. A file not listed holds none. One more read anywhere fails; a read taken out
# fails too, until its count here is lowered (so the room it left cannot be reused unseen).
ALLOWED = {
    "lifecycle.py": (3, "Review's order and the fade rules (stage 2 moves them with the walk's kinds)"),
    "review_queue.py": (1, "Review's queue (stage 2)"),
    "review_pass.py": (3, "Review's pass (stage 2)"),
    "review_decide.py": (2, "Review's decision rule (stage 2)"),
    "batches.py": (1, "the writer: the fields a batch writes"),
    "views.py": (7, "overlay and LAID_OVER, the tray laid over a row (a staged entry, not a read of the stored rank)"),
    "spoken.py": (1, "change words of a staged field"),
    "sync_file.py": (2, "the recording prompt's own row text and SQL order (a text rank is flattened, never numeric)"),
}
READ = re.compile(r"""\.get\(\s*["']top_rank["']|\[\s*["']top_rank["']\s*\]|(?<!definitions)(?<!Df)\.top_rank\b(?!\()""")


def _reads():
    """{file: how many raw reads of a rank it holds}."""
    out = {}
    for p in sorted(list(FACTOTUM.glob("*.py")) + list(FACTOTUM.glob("aloud/*.py"))):
        if p.name == "definitions.py":
            continue
        n = sum(len(READ.findall(line)) for line in p.read_text().splitlines())
        if n:
            out[p.name] = n
    return out


def _hits():
    out = {}
    for p in sorted(list(FACTOTUM.glob("*.py")) + list(FACTOTUM.glob("aloud/*.py"))):
        if p.name == "definitions.py":
            continue
        for n, line in enumerate(p.read_text().splitlines(), 1):
            if READ.search(line):
                out.setdefault(p.name, []).append(n)
    return out


def test_no_reader_reads_a_top_rank_by_itself():
    allowed = {f: n for f, (n, _) in ALLOWED.items()}
    found = _reads()
    off = {f: (found.get(f, 0), allowed.get(f, 0)) for f in set(found) | set(allowed) if found.get(f, 0) != allowed.get(f, 0)}
    assert not off, ("raw reads of top_rank (found, allowed) differ from ALLOWED: use definitions.top_rank; when a read is "
                     f"taken out, lower its count; lines: { {f: _hits().get(f) for f in off} }: {off}")


def test_the_readers_that_were_moved_hold_no_raw_read():
    hits = _hits()
    for f in ("brief.py", "planner.py", "summary.py", "search.py"):
        assert f not in hits, (f, hits[f])
    assert not [n for n in hits.get("mcp_server.py", []) if "Df.top_rank" not in (FACTOTUM / "mcp_server.py").read_text().splitlines()[n - 1]]


def test_nothing_but_tests_reads_definitions_ORDERS():
    pat = re.compile(r"(?:definitions|Df|Defs?|D)\.ORDERS\b|\bORDERS\[")
    for p in sorted(list(FACTOTUM.glob("*.py")) + list(FACTOTUM.glob("*/*.py"))):
        if p.name == "definitions.py":
            continue
        for n, line in enumerate(p.read_text().splitlines(), 1):
            assert not pat.search(line), f"{p.name}:{n} reads the zone-less ORDERS: use orders(cfg)"
