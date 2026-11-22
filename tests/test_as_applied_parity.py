"""The tray laid over the rows in Python (`views.overlay`, `views.as_applied`) is the page's own overlay (`view()` and
`overlayRel` in factotum/web/app.js) row for row: the page's code frozen at db5dfbc (tests/js/screen_db5dfbc.js) runs in
node over what GET /api/tasks and GET /api/tray answer, and Python's answer over the same database must equal it.

What this leaves out on purpose: the score and every order (the overlay never re-scores; Planner's call 2 re-scores in
`views.run` / `screen_lists`), `longterm_effective` (the page copies the server's, Python computes it after the overlay in
`screen_lists`, Planner's call 3, pinned there by `test_a_staged_long_term_moves_its_row`), where a staged date places a
row (grouping, Task 4's `test_a_staged_date_orders_by_its_new_date`), and a staged create (no row holds it)."""
import copy
import json
import sqlite3
import shutil
import subprocess

import pytest

from factotum import relations, tray
from screen_helpers import (FROZEN, FROZEN_COMMIT, FROZEN_NAMES, FROZEN_SOURCE, cut, frozen_body, frozen_code, page_input,
                            run_old, world, world_client)  # noqa: F401  (pytest fixtures)

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")

FIELDS = ("status", "due", "hard", "top_rank", "longterm", "snoozed_until", "name", "project", "effort", "counterpart",
          "waiting_on", "why_now", "context")
REL_KEYS = ("waits_on_open", "frees_open", "goal_id", "steps_open", "steps_total", "needed_by", "needed_by_id", "needed_by_via")

# Every row's view(t), its rel (or emptyRel()) in the compared keys, as one JSON line.
OLD_BODY = f"""
const FIELDS = {json.dumps(FIELDS)}, REL_KEYS = {json.dumps(REL_KEYS)}, out = {{}};
for (const t of data.tasks) {{
  const v = view(t), r = v.rel || emptyRel(), o = {{}};
  for (const k of FIELDS) o[k] = v[k] === undefined ? null : v[k];
  for (const k of REL_KEYS) o['rel.' + k] = r[k] === undefined ? null : r[k];
  o['rel.links'] = (r.links || []).map(l => [l.kind, l.dir, l.other]).sort();
  o['rel.suggestions'] = (r.suggestions || []).map(s => s.evidence_id).sort((a, b) => a - b);
  out[t.id] = o;
}}
console.log(JSON.stringify(out));
"""


def _open_rows(conn) -> list[dict]:
    """The open rows of the world's database, annotated (what every reader that ranks starts from)."""
    return relations.annotate(conn, [dict(r) for r in conn.execute("SELECT * FROM tasks WHERE status = 'open' ORDER BY id")])


def _status_of(conn):
    return lambda i: (lambda r: r[0] if r else None)(conn.execute("SELECT status FROM tasks WHERE id = ?", (i,)).fetchone())


def _compact(v: dict) -> dict:
    r = v.get("rel") or {}
    o = {k: v.get(k) for k in FIELDS}
    for k in REL_KEYS:
        o["rel." + k] = r.get(k)
    o["rel.links"] = sorted([l["kind"], l["dir"], l["other"]] for l in r.get("links") or [])
    o["rel.suggestions"] = sorted(s["evidence_id"] for s in r.get("suggestions") or [])
    return o


def _compare(conn, data, entries):
    from factotum import views
    old = run_old(data, entries, OLD_BODY)
    new = {str(v["id"]): _compact(v) for v in views.overlay(_open_rows(conn), entries, _status_of(conn))}
    assert set(old) == set(new)
    bad = {i: {k: (old[i][k], new[i][k]) for k in old[i] if old[i][k] != new[i][k]} for i in old if old[i] != new[i]}
    assert not bad, bad
    return old, new


@needs_node
def test_as_applied_matches_the_old_view_for_every_row(conn, world_client):
    client, w = world_client
    data, entries = page_input(client)
    assert len(entries) == 10
    old, new = _compare(conn, data, entries)
    # the staged kinds really reached the rows (a parity of two no-ops would prove nothing)
    s = lambda case: new[str(w[case])]        # noqa: E731
    assert s("staged_date")["due"] == "2026-11-29"
    assert s("staged_done")["status"] == "done" and s("staged_drop")["status"] == "dropped"
    assert s("staged_merge")["status"] == "dropped" and s("merge_target")["status"] == "open"
    assert s("staged_link_a")["rel.waits_on_open"] == [w["staged_link_b"]]
    assert s("staged_link_b")["rel.frees_open"] == [w["staged_link_a"]]
    assert s("staged_later")["snoozed_until"] == "2026-11-24"
    assert s("staged_pin")["top_rank"] == 99
    assert s("staged_edit")["effort"] == "XS" and s("staged_edit")["project"] != s("soft_day3")["project"]
    assert s("soft_day3")["rel.suggestions"] == [] and s("soft_day8")["rel.suggestions"] == []
    assert s("puller")["rel.needed_by_id"] == w["firm_needed"]


@needs_node
def test_as_applied_matches_the_old_view_for_unlinks_steps_and_refs(conn, world_client):
    """The kinds the world's tray does not hold, laid over the same rows in node and in Python: an unlink that frees its
    task's `needed_by`, an unlink of a waiting child, steps of a goal (one to an open task, one to a closed one), a goal
    taken back, a link already there and an unlink of none (both skipped), a link to a staged create's ref (ignored), a
    staged create, a suggestion judged through `ev`, Long-term and Unpin beside, Long-term and Unpin as the decision,
    and every editor field."""
    client, w = world_client
    data, entries = page_input(client)
    eid = w["suggested"]
    e = lambda key, tid, op, fields, **kw: [key, dict({"task_id": tid, "op": op, "fields": fields}, **kw), {}]   # noqa: E731
    more = [
        e(f"rel:{w['firm_needed']}:waits_on:{w['puller']}", w["firm_needed"], "unlink", {"kind": "waits_on", "other": w["puller"]}),
        e(f"rel:{w['waiting_child']}:waits_on:{w['waiting_parent']}", w["waiting_child"], "unlink", {"kind": "waits_on", "other": w["waiting_parent"]}),
        e(f"rel:{w['soft_day14']}:part_of:{w['soft_day15']}", w["soft_day14"], "link", {"kind": "part_of", "other": w["soft_day15"]}),
        e(f"rel:{w['closed_done']}:part_of:{w['soft_day15']}", w["closed_done"], "link", {"kind": "part_of", "other": w["soft_day15"]}),
        e(f"rel:{w['filler_1']}:part_of:{w['filler_2']}", w["filler_1"], "link", {"kind": "part_of", "other": w["filler_2"]}),
        e(f"rel:{w['filler_1']}:part_of:{w['filler_2']}:back", w["filler_1"], "unlink", {"kind": "part_of", "other": w["filler_2"]}),
        e(f"rel:{w['freed']}:waits_on:{w['closed_done']}", w["freed"], "link", {"kind": "waits_on", "other": w["closed_done"]}),
        e(f"rel:{w['filler_3']}:waits_on:{w['filler_4']}", w["filler_3"], "unlink", {"kind": "waits_on", "other": w["filler_4"]}),
        e(f"rel:{w['filler_5']}:waits_on:m7-0", w["filler_5"], "link", {"kind": "waits_on", "other": "m7-0"}),
        e("new:1", None, "create", {"name": "a task that does not exist yet"}),
        e(f"{w['soft_day8']}:note", w["soft_day8"], "add_note", {"note": "x"}, ev=eid),
        e(f"{w['filler_6']}:lt", w["filler_6"], "longterm", {}),
        e(f"{w['firm_old_top']}:top", w["firm_old_top"], "unpin", {}),
        e(str(w["filler_7"]), w["filler_7"], "longterm", {}),
        e(str(w["top_undated"]), w["top_undated"], "unpin", {}),
        e(f"{w['filler_8']}:lt", w["filler_8"], "set", {"longterm": 1}),
        e(f"{w['filler_9']}:top", w["filler_9"], "set", {"top_rank": 3}),
        *[e(f"{w['filler_10']}:edit-{f}", w["filler_10"], "set", v) for f, v in (
            ("name", {"name": "renamed"}), ("context", {"context": "more"}), ("why_now", {"why_now": "because"}),
            ("project", {"project": data["tasks"][0]["project"]}), ("effort", {"effort": "M"}), ("hard", {"hard": 1}),
            ("who", {"waiting_on": "someone"}))],
        e(f"{w['filler_11']}:edit-who", w["filler_11"], "set", {"counterpart": "someone else"}),
        e(f"{w['filler_12']}:top", w["filler_12"], "set", {"top_rank": 4}),
        e(str(w["filler_12"]), w["filler_12"], "pin_top", {}),
        e(str(w["filler_13"]), w["filler_13"], "set", {"top_rank": 5}),
        e(f"{w['filler_13']}:top", w["filler_13"], "pin_top", {}),
    ]
    judged = [x for x in entries if x[0] == f"e:{eid}"]
    assert len(judged) == 1                          # judged here through `ev` instead (suggestionStaged's second way)
    old, new = _compare(conn, data, [x for x in entries if x not in judged] + more)
    s = lambda case: new[str(w[case])]        # noqa: E731
    assert s("puller")["rel.needed_by"] is None and s("puller")["rel.frees_open"] == []
    assert s("waiting_parent")["rel.frees_open"] == [] and s("waiting_child")["rel.waits_on_open"] == []
    assert s("soft_day15")["rel.steps_total"] == 2 and s("soft_day15")["rel.steps_open"] == 1
    assert s("soft_day14")["rel.goal_id"] == w["soft_day15"] and s("filler_1")["rel.goal_id"] is None
    assert ["waits_on", "out", "m7-0"] not in s("filler_5")["rel.links"]
    assert s("filler_6")["longterm"] == 1 and s("filler_7")["longterm"] == 1 and s("filler_8")["longterm"] == 1
    assert s("firm_old_top")["top_rank"] is None and s("top_undated")["top_rank"] is None and s("filler_9")["top_rank"] == 3
    assert s("filler_10")["name"] == "renamed" and s("filler_10")["waiting_on"] == "someone" and s("filler_10")["hard"] == 1
    assert s("soft_day3")["rel.suggestions"] == [] and s("soft_day8")["rel.suggestions"] == []
    assert s("filler_12")["top_rank"] == 4 and s("filler_13")["top_rank"] == 5


def test_as_applied_reads_the_servers_tray(conn, world):
    from factotum import views
    rows = _open_rows(conn)
    entries = [(k, e) for k, e, _ in tray.read(conn)["entries"]]
    assert views.as_applied(conn, rows) == views.overlay(rows, entries, _status_of(conn))
    assert views.as_applied(conn, rows, entries=[]) == views.overlay(rows, [], _status_of(conn))


def test_overlay_never_changes_its_rows(conn, world):
    from factotum import views
    rows = _open_rows(conn)
    before = copy.deepcopy(rows)
    entries = [(k, e) for k, e, _ in tray.read(conn)["entries"]]
    out = views.overlay(rows, entries, _status_of(conn))
    assert rows == before
    assert all(a is not b for a, b in zip(rows, out))
    for v in out:                                    # changing the answer leaves the rows alone, nested lists included
        v["status"] = "x"
        for k in ("links", "waits_on_open", "frees_open", "suggestions"):
            (v.get("rel") or {}).get(k, []).append("x")
    assert rows == before


def test_as_applied_reads_only(world, tmp_path):
    """On a `query_only` connection, and nothing written: no change counted, the tray's revision as it was."""
    from factotum import views
    from factotum.db import connect
    c = connect(tmp_path / "t.db")
    c.execute("PRAGMA query_only = ON")
    before = (c.total_changes, tray.rev(c))
    rows = _open_rows(c)
    out = views.as_applied(c, rows)
    assert len(out) == len(rows) and (c.total_changes, tray.rev(c)) == before
    assert not c.in_transaction
    with pytest.raises(sqlite3.OperationalError):
        c.execute("UPDATE tasks SET name = name")


def test_a_staged_create_is_in_no_row_and_its_ref_links_nothing(conn, world):
    from factotum import views
    rows = _open_rows(conn)
    a = rows[0]["id"]
    out = views.overlay(rows, [("new:5", {"task_id": None, "op": "create", "fields": {"name": "new"}}),
                               (f"rel:{a}:waits_on:m1-0", {"task_id": a, "op": "link", "fields": {"kind": "waits_on", "other": "m1-0"}})],
                        _status_of(conn))
    assert [v["id"] for v in out] == [r["id"] for r in rows]
    assert out[0] == rows[0] and out[0] is not rows[0]


def test_the_frozen_copy_is_db5dfbc():
    """tests/js/screen_db5dfbc.js is the page's code at db5dfbc, cut by `screen_helpers.cut`, and nothing else."""
    git = shutil.which("git")
    if git is None:
        pytest.skip("git is not installed, so the frozen copy cannot be checked against db5dfbc")
    got = subprocess.run([git, "show", f"{FROZEN_COMMIT}:{FROZEN_SOURCE}"], capture_output=True, text=True, cwd=FROZEN.parent)
    if got.returncode != 0:
        pytest.skip(f"commit {FROZEN_COMMIT} is not in this checkout, so the frozen copy cannot be checked against it")
    src = got.stdout
    code = frozen_code()
    assert code == frozen_body(src)
    for name in FROZEN_NAMES:
        assert cut(code, name) == cut(src, name), name
    head = FROZEN.read_text(encoding="utf-8").split("\n\n", 1)[0]
    assert all(line.startswith("// ") for line in head.splitlines())
    assert "db5dfbc" in head and "never edit" in head.lower()


@needs_node
def test_the_frozen_copy_runs_on_the_three_names_run_old_gives():
    """The frozen code needs only `data`, `staged` and `linkView` (and node's own names) to group an empty list."""
    out = subprocess.run([NODE, "-e", "let data = {today: '2026-11-22', tasks: [], neighbours: {}}; let staged = new Map(); let linkView = 'all';\n"
                          + frozen_code() + "\nconsole.log(JSON.stringify({t: todayGroups().groups.length, l: timelineGroups().length, top: topList().length}));"],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == {"t": 5, "l": 8, "top": 0}
