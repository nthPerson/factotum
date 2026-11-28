"""The tray laid over the rows in Python (`views.overlay`, `views.as_applied`) is the page's own overlay (`view()` and
`overlayRel` in factotum/web/app.js) row for row: the page's code frozen at db5dfbc (tests/js/screen_db5dfbc.js) runs in
node over what GET /api/tasks and GET /api/tray answer, and Python's answer over the same database must equal it.

What this leaves out on purpose: the score and every order (the overlay never re-scores; Planner's call 2 re-scores in
`views.run` / `screen_lists`), `longterm_effective` (the page copies the server's, Python computes it after the overlay in
`screen_lists`, Planner's call 3, pinned there by `test_a_staged_long_term_moves_its_row`), where a staged date places a
row (grouping, Task 4's `test_a_staged_date_orders_by_its_new_date`), and a staged create (no row holds it).

What the row-for-row comparison reads (FIELDS, REL_KEYS, the links as `[kind, dir, other, staged]`, the suggestions'
evidence ids) and what it leaves out on purpose:
- a link's `id`: the server's rows carry their relation id, a staged link has none on either side (it is drawn, not stored);
- a suggestion's fields beside `evidence_id` (`kind`, `other`, `why`, `signal`, …): both sides keep or drop whole
  suggestions and never change one, so the id says which are there;
- the `rel` keys only `relations.annotate` makes (`waits_on_closed`, `freed_at`, `freed_by`, `neighbour_activity_at`,
  `merged_at`): the page never receives them (the API ships `relations.compact`), and neither overlay touches them;
- the row's other keys (`score`, `priority`, `tier`, `fade_at`, `reminders`, `links`, `created_at`, …): `view()` lays over
  only what the tray's entries set, and the world's and the tests' entries set nothing outside FIELDS."""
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
REL_KEYS = ("waits_on_open", "frees_open", "goal_id", "steps_open", "steps_total", "needed_by", "needed_by_id", "needed_by_via",
            "changed")      # `changed` is copied by both sides, never laid over: compared so a copy that lost it would show

# Every row's view(t), its rel (or emptyRel()) in the compared keys, as one JSON line.
OLD_BODY = f"""
const FIELDS = {json.dumps(FIELDS)}, REL_KEYS = {json.dumps(REL_KEYS)}, out = {{}};
for (const t of data.tasks) {{
  const v = view(t), r = v.rel || emptyRel(), o = {{}};
  for (const k of FIELDS) o[k] = v[k] === undefined ? null : v[k];
  for (const k of REL_KEYS) o['rel.' + k] = r[k] === undefined ? null : r[k];
  o['rel.links'] = (r.links || []).map(l => [l.kind, l.dir, l.other, !!l.staged]).sort();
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
    r = v.get("rel") or _hand_rel()                  # as OLD_BODY's `v.rel || emptyRel()`
    o = {k: v.get(k) for k in FIELDS}
    for k in REL_KEYS:
        o["rel." + k] = r.get(k)
    o["rel.links"] = sorted([l["kind"], l["dir"], l["other"], bool(l.get("staged"))] for l in r.get("links") or [])
    o["rel.suggestions"] = sorted(s["evidence_id"] for s in r.get("suggestions") or [])
    return o


def _compare(conn, data, entries, rows=None, status_of=None):
    """`rows` / `status_of` for hand-built rows (the same rows are `data["tasks"]` for the page); else the world's."""
    from factotum import views
    old = run_old(data, entries, OLD_BODY)
    rows = _open_rows(conn) if rows is None else rows
    new = {str(v["id"]): _compact(v) for v in views.overlay(rows, entries, status_of or _status_of(conn))}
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
    assert not [l for l in s("filler_5")["rel.links"] if l[2] == "m7-0"]
    assert s("filler_6")["longterm"] == 1 and s("filler_7")["longterm"] == 1 and s("filler_8")["longterm"] == 1
    assert s("firm_old_top")["top_rank"] is None and s("top_undated")["top_rank"] is None and s("filler_9")["top_rank"] == 3
    assert s("filler_10")["name"] == "renamed" and s("filler_10")["waiting_on"] == "someone" and s("filler_10")["hard"] == 1
    assert s("soft_day3")["rel.suggestions"] == [] and s("soft_day8")["rel.suggestions"] == []
    assert s("filler_12")["top_rank"] == 4 and s("filler_13")["top_rank"] == 5


@needs_node
def test_as_applied_matches_the_old_view_for_merged_suggestions_orders_and_closed_ends(conn, world_client):
    """More entries over the world's rows (its tray's own rows untouched, the judged suggestion left out so it is pending
    here): a merge of the suggestion's pair settles it on both ends (the duplicate's through `task_id`, the survivor's
    through `into`); a second task waiting on `puller` goes after the one it frees already, a second task
    `waiting_child` waits on goes before the one it waits on already; a link to the closed task waits on nothing open;
    Pin as the decision on a row with no rank; an unlink of a step that is not there takes nothing off the goal."""
    client, w = world_client
    data, entries = page_input(client)
    eid = w["suggested"]
    e = lambda key, tid, op, fields: [key, {"task_id": tid, "op": op, "fields": fields}, {}]   # noqa: E731
    more = [
        e(f"rel:{w['soft_day3']}:same_as:{w['soft_day8']}", w["soft_day3"], "merge", {"into": w["soft_day8"]}),
        e(f"rel:{w['filler_14']}:waits_on:{w['puller']}", w["filler_14"], "link", {"kind": "waits_on", "other": w["puller"]}),
        e(f"rel:{w['waiting_child']}:waits_on:{w['filler_15']}", w["waiting_child"], "link", {"kind": "waits_on", "other": w["filler_15"]}),
        e(f"rel:{w['filler_16']}:waits_on:{w['closed_done']}", w["filler_16"], "link", {"kind": "waits_on", "other": w["closed_done"]}),
        e(str(w["filler_17"]), w["filler_17"], "pin_top", {}),
        e(f"rel:{w['filler_19']}:part_of:{w['soft_day15']}", w["filler_19"], "link", {"kind": "part_of", "other": w["soft_day15"]}),
        e(f"rel:{w['filler_18']}:part_of:{w['soft_day15']}", w["filler_18"], "unlink", {"kind": "part_of", "other": w["soft_day15"]}),
    ]
    old, new = _compare(conn, data, [x for x in entries if x[0] != f"e:{eid}"] + more)
    s = lambda case: new[str(w[case])]        # noqa: E731
    assert old[str(w["soft_day3"])]["rel.suggestions"] == [] and s("soft_day8")["rel.suggestions"] == []
    assert s("soft_day3")["status"] == "dropped"
    assert s("puller")["rel.frees_open"] == [w["firm_needed"], w["filler_14"]]
    assert s("waiting_child")["rel.waits_on_open"] == [w["filler_15"], w["waiting_parent"]]
    assert s("filler_16")["rel.waits_on_open"] == [] and ["waits_on", "out", w["closed_done"], True] in s("filler_16")["rel.links"]
    assert s("filler_17")["top_rank"] == 99
    assert s("soft_day15")["rel.steps_total"] == 1 and s("soft_day15")["rel.steps_open"] == 1


def _hand_rel(**kw) -> dict:
    rel = {"links": [], "waits_on_open": [], "frees_open": [], "goal_id": None, "steps_open": 0, "steps_total": 0,
           "needed_by": None, "needed_by_id": None, "needed_by_via": None, "changed": None, "suggestions": []}
    rel.update(kw)
    return rel


@needs_node
def test_as_applied_matches_the_old_view_on_hand_built_rows(conn):
    """Arrangements the fixture world has no rows for, built by hand and given to both sides as they are (the page's
    `data.tasks` and `neighbours`, Python's rows and `status_of`): a goal taken back that is not the one in front (the
    next goal is the staged one, not the first link); a closed step taken off a goal (its open count stays); a step
    count that is already zero (it never goes below); a `needed_by` that comes from a goal (it stays when nothing is
    freed); Pin beside with fields of its own (they are not laid over); the first of two goals taken back (the other is
    the goal now). And two rows whose `rel` names a task they free with nothing in `frees_open` (no row annotate makes,
    but the page's rule is defined on it): a decision that is not a link change, and nothing staged at all, leave their
    `rel` as the server sent it, so `needed_by` stays."""
    L = lambda kind, d, other, i: {"id": i, "kind": kind, "dir": d, "other": other}      # noqa: E731
    rows = [
        {"id": 101, "status": "open", "name": "two goals", "rel": _hand_rel(links=[L("part_of", "out", 201, 1), L("part_of", "out", 202, 2)], goal_id=201)},
        {"id": 201, "status": "open", "name": "goal a", "rel": _hand_rel(links=[L("part_of", "in", 101, 1)], steps_open=1, steps_total=1)},
        {"id": 202, "status": "open", "name": "goal b", "rel": _hand_rel(links=[L("part_of", "in", 101, 2)], steps_open=1, steps_total=1)},
        {"id": 203, "status": "open", "name": "goal c"},
        {"id": 110, "status": "open", "name": "a goal", "rel": _hand_rel(links=[L("part_of", "in", 111, 3), L("part_of", "in", 112, 4)], steps_open=1, steps_total=2)},
        {"id": 111, "status": "open", "name": "an open step", "rel": _hand_rel(links=[L("part_of", "out", 110, 3)], goal_id=110)},
        {"id": 120, "status": "open", "name": "a count of zero", "rel": _hand_rel(links=[L("part_of", "in", 121, 5)])},
        {"id": 121, "status": "open", "name": "its step", "rel": _hand_rel(links=[L("part_of", "out", 120, 5)], goal_id=120)},
        {"id": 130, "status": "open", "name": "needed by its goal", "rel": _hand_rel(links=[L("part_of", "out", 131, 6)], goal_id=131,
                                                                                    needed_by="2026-11-25", needed_by_id=131, needed_by_via="goal")},
        {"id": 131, "status": "open", "name": "the goal", "hard": 1, "due": "2026-11-25", "rel": _hand_rel(links=[L("part_of", "in", 130, 6)], steps_open=1, steps_total=1)},
        {"id": 132, "status": "open", "name": "something to wait on"},
        {"id": 140, "status": "open", "name": "pinned beside"},
        {"id": 150, "status": "open", "name": "kept", "rel": _hand_rel(needed_by="2026-11-25", needed_by_id=131, needed_by_via="frees")},
        {"id": 151, "status": "open", "name": "nothing staged", "rel": _hand_rel(needed_by="2026-11-25", needed_by_id=131, needed_by_via="chain")},
        {"id": 160, "status": "open", "name": "first goal taken back", "rel": _hand_rel(links=[L("part_of", "out", 161, 7), L("part_of", "out", 162, 8)], goal_id=161)},
        {"id": 161, "status": "open", "name": "goal d", "rel": _hand_rel(links=[L("part_of", "in", 160, 7)], steps_open=1, steps_total=1)},
        {"id": 162, "status": "open", "name": "goal e", "rel": _hand_rel(links=[L("part_of", "in", 160, 8)], steps_open=1, steps_total=1)},
    ]
    closed = {112: {"id": 112, "name": "a closed step", "status": "done"}}
    entries = [
        ["rel:101:part_of:203", {"task_id": 101, "op": "link", "fields": {"kind": "part_of", "other": 203}}, {}],
        ["rel:101:part_of:202", {"task_id": 101, "op": "unlink", "fields": {"kind": "part_of", "other": 202}}, {}],
        ["rel:112:part_of:110", {"task_id": 112, "op": "unlink", "fields": {"kind": "part_of", "other": 110}}, {}],
        ["rel:121:part_of:120", {"task_id": 121, "op": "unlink", "fields": {"kind": "part_of", "other": 120}}, {}],
        ["rel:130:waits_on:132", {"task_id": 130, "op": "link", "fields": {"kind": "waits_on", "other": 132}}, {}],
        ["140:top", {"task_id": 140, "op": "pin_top", "fields": {"top_rank": 7}}, {}],
        ["150", {"task_id": 150, "op": "keep", "fields": {}}, {}],
        ["rel:160:part_of:161", {"task_id": 160, "op": "unlink", "fields": {"kind": "part_of", "other": 161}}, {}],
    ]
    data = {"today": "2026-11-22", "tasks": rows, "neighbours": {str(k): v for k, v in closed.items()}}
    old, new = _compare(conn, data, entries, rows=rows, status_of=lambda i: (closed.get(i) or {}).get("status"))
    assert new["101"]["rel.goal_id"] == 203
    assert new["110"]["rel.steps_total"] == 1 and new["110"]["rel.steps_open"] == 1
    assert new["120"]["rel.steps_total"] == 0 and new["120"]["rel.steps_open"] == 0
    assert new["130"]["rel.needed_by_via"] == "goal" and new["130"]["rel.waits_on_open"] == [132]
    assert new["140"]["top_rank"] == 99
    assert new["150"]["rel.needed_by_via"] == "frees" and new["151"]["rel.needed_by_via"] == "chain"
    assert new["160"]["rel.goal_id"] == 162


PLANNED_BODY = """
const out = {};
for (const t of data.tasks) { const v = view(t); out[t.id] = v.planned === undefined ? 'absent' : v.planned; }
console.log(JSON.stringify(out));
"""


@needs_node
def test_p1_a_staged_plan_is_the_one_declared_difference(conn):
    """P1 (the planned day, stage 1, design 2026-11-28 §5.3): a `<id>:plan` tray row is laid over its row by `views.overlay`
    (op `plan`, an ISO day sets `planned`, null takes it off) and by the page's `view()` from stage 1's Task 5; the frozen
    `view()` at db5dfbc knows no such key. That is the one declared difference: over hand-built rows and a tray holding
    `<id>:plan` rows beside other staged kinds, both sides agree on every FIELDS key and REL_KEYS, only `overlay` sets or
    removes `planned`, and with no `:plan` key the new rows carry no `planned` key the base rows lack."""
    from factotum import plans, views
    rows = [
        {"id": 301, "status": "open", "name": "planned by the tray", "rel": _hand_rel()},
        {"id": 302, "status": "open", "name": "stored plan, cleared in the tray", "planned": "2026-11-20", "rel": _hand_rel()},
        {"id": 303, "status": "open", "name": "stored plan, moved in the tray", "planned": "2026-11-20", "due": "2026-11-30", "rel": _hand_rel()},
        {"id": 304, "status": "open", "name": "plan and a due date staged", "rel": _hand_rel()},
        {"id": 305, "status": "open", "name": "plan and done staged", "rel": _hand_rel()},
        {"id": 306, "status": "open", "name": "stored plan, nothing staged", "planned": "2026-11-21", "rel": _hand_rel()},
        {"id": 307, "status": "open", "name": "not the plan op", "rel": _hand_rel()},
        {"id": 308, "status": "open", "name": "nothing at all", "rel": _hand_rel()},
    ]
    P = plans.SUFFIX
    entries = [
        [f"301{P}", {"task_id": 301, "op": "plan", "fields": {"day": "2026-11-24"}}, {}],
        [f"302{P}", {"task_id": 302, "op": "plan", "fields": {"day": None}}, {}],
        [f"303{P}", {"task_id": 303, "op": "plan", "fields": {"day": "2026-11-26"}}, {}],
        ["304:due", {"task_id": 304, "op": "set", "fields": {"due": "2026-11-29", "hard": 1}}, {}],
        [f"304{P}", {"task_id": 304, "op": "plan", "fields": {"day": "2026-11-23"}}, {}],
        ["305", {"task_id": 305, "op": "done", "fields": {}}, {}],
        [f"305{P}", {"task_id": 305, "op": "plan", "fields": {"day": "2026-11-23"}}, {}],
        [f"307{P}", {"task_id": 307, "op": "set", "fields": {"day": "2026-11-23", "planned": "2026-11-23"}}, {}],
    ]
    data = {"today": "2026-11-22", "tasks": rows, "neighbours": {}}
    _compare(conn, data, entries, rows=rows, status_of=lambda i: None)
    old = run_old(data, entries, PLANNED_BODY)
    new = {str(v["id"]): v.get("planned", "absent") for v in views.overlay(rows, entries, lambda i: None)}
    base = {str(t["id"]): t.get("planned", "absent") for t in rows}
    assert old == base                                   # the frozen page never lays a plan over
    assert new == dict(base, **{"301": "2026-11-24", "302": "absent", "303": "2026-11-26", "304": "2026-11-23",
                                "305": "2026-11-23"})
    assert {i for i in new if new[i] != old[i]} == {"301", "302", "303", "304", "305"}
    without = [x for x in entries if not x[0].endswith(P)]
    plain = {str(v["id"]): v for v in views.overlay(rows, without, lambda i: None)}
    assert all("planned" not in plain[str(t["id"])] for t in rows if "planned" not in t)
    assert {i: v.get("planned", "absent") for i, v in plain.items()} == base == run_old(data, without, PLANNED_BODY)


def test_a_task_outside_the_rows_is_asked_status_of():
    """The page holds every open task in its list; Python may be given fewer rows, and `status_of` answers for the rest."""
    from factotum import views
    row = {"id": 1, "status": "open", "rel": _hand_rel()}
    link = [("rel:1:waits_on:2", {"task_id": 1, "op": "link", "fields": {"kind": "waits_on", "other": 2}})]
    assert views.overlay([row], link, lambda i: "open")[0]["rel"]["waits_on_open"] == [2]
    assert views.overlay([row], link, lambda i: "done")[0]["rel"]["waits_on_open"] == []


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
        for d in [*(v.get("rel") or {}).get("links", []), *(v.get("rel") or {}).get("suggestions", []), *v.get("reminders", [])]:
            d["other"] = "x"                         # the link and suggestion dicts inside are copies too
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
