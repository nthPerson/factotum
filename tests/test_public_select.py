"""Task stats stage 2, Task 1: `stats.select` and the public audience of the engine, on the marker world of
tests/public_world.py (made-up names only).

What `select` does to each table of the Record (kept, mapped, blanked or emptied; "kept" values are checked for their
shape, a code, a day, a number or an id, else None):
  tasks         kept only when the project is detail or aggregate for the audience; id, status, longterm, due, hard, effort,
                created_at, completed_at, closed_by kept; project mapped (slug or "other"); source mapped (a name the figures
                read, else "(other)"); name "", area None; counterpart / waiting_on "x" when set, else None
  changes       rows of kept tasks; field, ids, at, source, void kept, cause the batch's (cut); old / new kept for the fields the
                figures read (TAKING_ON but `created` and `reminder`, status, effort, project mapped, tags keys, time, answer,
                snoozed_until, completed_at), None for every other field (name, context, outcome, people, why_now, notes...)
  batches       every row; cause cut to applied_by, by, staged_by {origin: count}, card (present)
  relations     rows whose src and dst are both kept
  links         rows of kept tasks; ref an ordinal ("r1"...)
  recordings    those a kept task is linked to; ref the same ordinal
  mentions      rows of kept tasks; source_ref the same ordinal
  canvas        rows of kept tasks; state None, the flags and days kept
  time, answers, followups, tags      rows of kept tasks (codes, numbers, days)
  evidence, runs, sessions, walks, handoffs, requests, cards_activity, counts, days      emptied
  tags_added    the accepted entries' key, name and public_name (no description)"""
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

import public_world as PW
import stats_world as W
import tags_world as TW
from factotum import stats, visibility as V

ROOT = Path(__file__).resolve().parent.parent
TODAY = W.TODAY
BASE = "889b7bb"                                         # the commit stage 2 started from
TABLES = ("tasks", "changes", "relations", "links", "canvas", "time", "answers", "followups", "mentions", "tags")
COMPARED = ("flow", "follow", "where", "kinds", "signals", "multi")
PUBLIC_ONLY = ("type_grid", "finished_or_worked",       # the additions a public compute makes to Kinds and Signals
               "lived", "longterm_goals")               # and to Follow-through and Multi-step work (Task 2's fix round)
PERIODS = ({"period": "all"}, {"period": "last_12_months"}, {"period": "this_month"}, {"period": "last_week"},
           {"period": "custom", "from": "2026-11-10", "to": "2026-11-20"}, {"period": "this_month", "compare": True})


@pytest.fixture
def pcfg(cfg):
    return PW.public_cfg(cfg)


@pytest.fixture
def world(conn, pcfg):
    return PW.build(conn, pcfg)


def public(conn, cfg, params):
    return stats.compute(stats.select(stats.read(conn, cfg), cfg, "public"), cfg, dict(params), TODAY, audience="public")


def task_ids(rec, project):
    return {t["id"] for t in rec.tasks if t["project"] == project}


def _row_ids(sel) -> dict[str, set]:
    """Every task id each table of a record names."""
    out = {t: set() for t in TABLES}
    out["tasks"] = {t["id"] for t in sel.tasks}
    for t in ("changes", "links", "canvas", "time", "answers", "followups", "mentions", "tags"):
        out[t] = {r["task_id"] for r in getattr(sel, t)}
    out["relations"] = {r["src"] for r in sel.relations} | {r["dst"] for r in sel.relations}
    return out


def test_select_keeps_no_trace_of_a_none_project(conn, pcfg, world):
    """ADVERSARIAL. Project C is `none`: no task of it, and no change, relation, link, mention, record or tag row naming one,
    survives; its recording is gone with it; its goal's step in Project A is counted, as a task that is no step of anything
    (ruling 7), and Project A's goal counts its step in B and not its step in C."""
    rec = stats.read(conn, pcfg)
    hidden = task_ids(rec, PW.C) | {t["id"] for t in rec.tasks if t["project"] in (None, W.CANVAS)}
    assert {world[k] for k in ("c_goal", "c_task", "a_step_c", "k1", "k5")} <= hidden
    # the C rows the record held, so the test below is about something
    full = _row_ids(rec)
    assert all(full[t] & hidden for t in ("tasks", "changes", "relations", "links", "time", "tags"))
    sel = stats.select(rec, pcfg, "public")
    for table, ids in _row_ids(sel).items():
        assert not ids & hidden, table
    assert not any(r["src"] in hidden or r["dst"] in hidden for r in sel.relations)
    assert len(sel.recordings) == 3 and len(rec.recordings) == 4          # rec_a, rec_b, B's; never C's own
    assert PW.C not in repr(sel) and PW.MARKERS["rec_ref_c"] not in repr(sel)
    fx = stats.facts(sel, pcfg, TODAY)
    step = fx[world["c_step_a"]]
    assert step["counted"] and step["finished"] and step["goal_of"] is None and "c_step" not in step["counted_signals"]
    assert "c_step" in stats.facts(rec, pcfg, TODAY)[world["c_step_a"]]["counted_signals"]       # privately it is a step
    rows = {r["id"]: r for r in public(conn, pcfg, {"period": "all"})["panels"]["multi"]["rows"]}
    assert world["c_goal"] not in rows
    assert (rows[PW.GOAL_ID]["steps"], rows[PW.GOAL_ID]["closed"]) == (2, 2)

    # Fix round 1: a task of A merged into a C task stays uncounted, as it is privately; the relation keeps its `src` (what
    # `facts` reads as merged away) and names no hidden task (`dst` None). Before it existed and after: the same public panels.
    before = public(conn, pcfg, {"period": "all"})["panels"]
    make = lambda name, **f: W._act(conn, pcfg, [{"op": "create", "fields": dict(name=name, project=PW.A, **f)}], "ui", "2026-11-19")["created"][0]
    merged = make("Made-up merged row", due="2026-11-23", hard=1)                    # firm, his own: it would come due
    W._act(conn, pcfg, [{"op": "merge", "task_id": merged, "fields": {"into": world["c_goal"]}}], "ui", "2026-11-21")
    rec = stats.read(conn, pcfg)
    sel = stats.select(rec, pcfg, "public")
    after = public(conn, pcfg, {"period": "all"})["panels"]
    for p in ("flow", "follow", "where", "kinds", "signals", "multi", "months"):
        assert after[p] == before[p], p                                              # counted nowhere: zero, as privately
    assert stats.facts(rec, pcfg, TODAY)[merged]["counted"] is False and stats.facts(sel, pcfg, TODAY)[merged]["counted"] is False
    assert [(r["kind"], r["dst"]) for r in sel.relations if r["src"] == merged] == [("same_as", None)]
    for table, ids in _row_ids(sel).items():
        assert not ids & hidden, table
    # a goal in A whose only step was merged into a C task: its row is the private one (it still has steps: none counted)
    goal, step = make("Made-up goal row"), make("Made-up step row")
    W._act(conn, pcfg, [{"op": "link", "task_id": step, "fields": {"kind": "part_of", "other": goal}}], "ui", "2026-11-19", hh=21)
    W._act(conn, pcfg, [{"op": "merge", "task_id": step, "fields": {"into": world["c_goal"]}}], "ui", "2026-11-22")
    priv = {r["id"]: r for r in stats.run(conn, pcfg, {"period": "all"}, TODAY)["panels"]["multi"]["rows"]}[goal]
    pub = {r["id"]: r for r in public(conn, pcfg, {"period": "all"})["panels"]["multi"]["rows"]}[goal]
    assert {k: v for k, v in pub.items() if k not in ("name", "project", "types", "skills")} == \
        {k: v for k, v in priv.items() if k != "name"} and pub["steps"] == 0
    # merged into an AGGREGATE task: both ends are kept, so the relation is kept whole and the task uncounted, as privately
    into_b = make("Made-up row merged into B")
    W._act(conn, pcfg, [{"op": "merge", "task_id": into_b, "fields": {"into": world["b_goal"]}}], "ui", "2026-11-22", hh=21)
    sel = stats.select(stats.read(conn, pcfg), pcfg, "public")
    assert [(r["kind"], r["dst"]) for r in sel.relations if r["src"] == into_b] == [("same_as", world["b_goal"])]
    assert stats.facts(sel, pcfg, TODAY)[into_b]["counted"] is False


def test_select_refuses_a_config_with_a_problem(conn, pcfg, world):
    """Fix round 1: `select` fails closed for any caller, with the first problem's sentence."""
    bad = PW.set_public(pcfg, PW.B, "detail", public_name=None)
    with pytest.raises(ValueError, match="^Project B is set to detail and has no public name.$"):
        stats.select(stats.read(conn, bad), bad, "public")


def test_the_imported_era_is_carried_when_every_notion_link_is_hidden(conn, pcfg, world):
    """Fix round 1: every `notion_page` link sits on a hidden task (stats_world's imports have no project); a kept task made
    before the history with no link of its own is imported publicly as it is privately, and no hidden task is named."""
    old = W._task(conn, 950, "Made-up old row", source="Manual", project=PW.A, status="done", created_at=W.at("2026-10-10"),
                  completed_at="2026-10-30")
    conn.commit()
    rec = stats.read(conn, pcfg)
    sel = stats.select(rec, pcfg, "public")
    assert not any(l["kind"] == "notion_page" and l["task_id"] is not None for l in sel.links)
    assert [l for l in sel.links if l["kind"] == "notion_page"] == [{"task_id": None, "kind": "notion_page", "ref": ""}]
    fp, fq = stats.facts(rec, pcfg, TODAY)[old], stats.facts(sel, pcfg, TODAY)[old]
    assert fp["imported"] is True and fq["imported"] is True and fq["close_day"] == fp["close_day"]
    assert public(conn, pcfg, {"period": "all"})["panels"]["months"]["imported_until"] == "2026-10"


def test_select_blanks_every_text_and_maps_projects(conn, pcfg, world):
    """ADVERSARIAL. No marker and no task's name survives `select` anywhere in the record; every kept project is `garden-lab`
    or `other`; areas are None, names "", people "x"; and the input record is untouched."""
    rec = stats.read(conn, pcfg)
    before = repr(rec)
    r = repr(rec)
    # the markers the record does read are in it, so their absence below is the scrub's doing
    for k in ("project_b", "project_c", "name_b_renamed", "counterpart_b", "waiting_a", "context_b", "outcome_b", "reminder_label",
              "link_ref", "rec_ref", "mention_ref", "person_a", "name_c_task", "cause_what", "cause_from", "cause_noted",
              "cause_session", "cause_applied_by", "cause_by", "cause_staged_key", "added_description"):
        assert PW.MARKERS[k] in r, k
    sel = stats.select(rec, pcfg, "public")
    out = repr(sel)
    for k, m in PW.MARKERS.items():
        assert m not in out, k
    for t in rec.tasks:
        assert t["name"] not in out, t["id"]
    assert repr(rec) == before                                              # a NEW record; the input untouched
    assert sel.audience == "public" and rec.audience == "private"
    assert {t["project"] for t in sel.tasks} == {PW.SLUG, V.OTHER}
    assert all(t["area"] is None and t["name"] == "" and t["counterpart"] in (None, "x") and t["waiting_on"] in (None, "x")
               for t in sel.tasks)
    for c in sel.changes:
        if c["field"] == "project":
            assert c["old"] in (None, PW.SLUG, V.OTHER) and c["new"] in (None, PW.SLUG, V.OTHER)
        if c["field"] in ("name", "context", "outcome", "why_now", "counterpart", "waiting_on", "created", "reminder"):
            assert c["old"] is None and c["new"] is None, c
    assert not (sel.evidence or sel.runs or sel.sessions or sel.walks or sel.handoffs or sel.requests or sel.cards_activity
                or sel.counts or sel.days)


def _mapped(v, names: dict):
    """A compute result with every internal project name replaced by its slug and every `name` key left out."""
    if isinstance(v, dict):
        return {names.get(k, k): _mapped(x, names) for k, x in v.items() if k != "name"}
    if isinstance(v, list):
        return [_mapped(x, names) for x in v]
    return names.get(v, v) if isinstance(v, str) else v


def _private_part(panel: str, p: dict) -> dict:
    """A public panel less the public additions."""
    p = {k: v for k, v in p.items() if k not in PUBLIC_ONLY}
    if panel == "multi":
        p["rows"] = [{k: v for k, v in r.items() if k not in ("project", "types", "skills")} for r in p["rows"]]
    return p


def test_public_numbers_equal_private_with_every_project_shown(conn, pcfg, world):
    """Class test 4. Every task filed under one of the three projects and all three `detail`: every number of Flow,
    Follow-through, Where it went, Kinds, Signals and Multi-step work of a public compute equals the private compute's, the
    project keys mapped to their slugs, in six periods; and every task's facts are equal but the text. So `select` blanked
    nothing `facts` reads."""
    conn.execute("UPDATE tasks SET project = ? WHERE project IS NULL OR project NOT IN (?, ?, ?)", (PW.A, PW.A, PW.B, PW.C))
    conn.commit()
    cfg = PW.set_public(PW.set_public(pcfg, PW.B, "detail", public_slug="shadow-name"), PW.C, "detail")
    assert V.problems(cfg, "public") == []
    names = {PW.A: PW.SLUG, PW.B: "shadow-name", PW.C: V.slugify(PW.MARKERS["c_public_name"])}
    assert sorted(names) == sorted(names, key=names.get)                     # the same order, so ties sort alike
    rec = stats.read(conn, cfg)
    sel = stats.select(rec, cfg, "public")
    assert len(sel.tasks) == len(rec.tasks)
    fp, fq = stats.facts(rec, cfg, TODAY), stats.facts(sel, cfg, TODAY)
    text = ("name", "project", "area", "counterpart", "waiting_on", "canvas")
    for tid, f in fp.items():
        assert {k: v for k, v in f.items() if k not in text} == {k: v for k, v in fq[tid].items() if k not in text}, tid
        assert (f["canvas"] is None) == (fq[tid]["canvas"] is None)
    for params in PERIODS:
        priv = stats.compute(rec, cfg, dict(params, panels=list(COMPARED)), TODAY)
        pub = stats.compute(sel, cfg, dict(params), TODAY, audience="public")
        assert pub["range"] == priv["range"] and pub["coverage"]["from"] == priv["coverage"]["from"], params
        for panel in COMPARED:
            assert _mapped(_private_part(panel, pub["panels"][panel]), {}) == _mapped(priv["panels"][panel], names), (params, panel)
        # Task 2's fix round: the public additions that have a private counterpart
        split = stats.compute(rec, cfg, dict(params, panels=["flow"], split="project"), TODAY)["panels"]["flow"]["split_rows"]
        by_project = {names[r["key"]]: r["finished"] for r in split if r["finished"]}
        assert {k: v["finished"] for k, v in pub["panels"]["months"]["projects"].items() if v["finished"]} == by_project, params
        multi = pub["panels"]["multi"]
        assert sorted(g["id"] for g in multi["longterm_goals"] if g["open"]) == sorted(r["id"] for r in priv["panels"]["multi"]["longterm_alone"])
        lived = pub["panels"]["follow"]["lived"]
        if not pub["coverage"]["imported"]:                  # no imported task: the lived era is the period from the history on
            for c in ("outside", "own"):
                assert lived[c]["resolved"] <= priv["panels"]["follow"][c]["resolved"], (params, c)


def _engine_before():
    """factotum/stats.py as stage 2 found it (BASE), loaded beside today's."""
    src = subprocess.run(["git", "show", f"{BASE}:factotum/stats.py"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    name = "factotum._stats_before_stage2"
    spec = importlib.util.spec_from_loader(name, loader=None)
    mod = importlib.util.module_from_spec(spec)
    mod.__package__ = "factotum"
    sys.modules[name] = mod
    exec(compile(src, "stats_before_stage2.py", "exec"), mod.__dict__)
    return mod


@pytest.mark.parametrize("which", ["stats_world", "tags_world", "public_world"])
def test_the_private_answer_is_unchanged(conn, cfg, which):
    """Every private answer of `stats.run` is what the engine of the base commit gives, whole, on the three worlds: the
    public additions are computed only under the public audience (ruling 8)."""
    if which == "stats_world":
        W.build(conn, cfg)
        c = cfg
    elif which == "tags_world":
        c = TW.tag_cfg(cfg)
        TW.build(conn, c)
    else:
        c = PW.public_cfg(cfg)
        PW.build(conn, c)
    old = _engine_before()
    for p in ({}, {"period": "all"}, {"period": "last_12_months"}, {"period": "last_week"}, {"compare": True},
              {"split": "project"}, {"split": "area"}, {"split": "source", "compare": True}, {"split": "type"}, {"split": "skill"},
              {"split": "signal"}, {"period": "custom", "from": "2026-11-03", "to": "2026-11-09", "split": "project"},
              {"panels": ["months", "flow"]}):
        assert old.run(conn, c, dict(p), TODAY) == stats.run(conn, c, dict(p), TODAY), p


def test_compute_refuses_public_on_a_record_not_selected(conn, pcfg, world):
    rec = stats.read(conn, pcfg)
    with pytest.raises(ValueError, match="select the record first"):
        stats.compute(rec, pcfg, {"period": "all"}, TODAY, audience="public")
    sel = stats.select(rec, pcfg, "public")
    with pytest.raises(ValueError):
        stats.compute(sel, pcfg, {"period": "all"}, TODAY, audience="resume")         # stage 3
    with pytest.raises(ValueError):
        stats.select(rec, pcfg, "everyone")
    out = stats.compute(sel, pcfg, {"period": "all", "panels": ["people", "claude"], "split": "project"}, TODAY, audience="public")
    assert tuple(out["panels"]) == stats.PUBLIC_PANELS and out["params"]["split"] == "none"
    assert "months" not in stats.run(conn, pcfg, {"panels": ["months"]}, TODAY)["panels"]   # no private panel


def _population(sel, cfg, frm=None, to=None) -> set:
    params = stats.normalise({"period": "custom", "from": frm, "to": to} if frm else {"period": "all"}, TODAY, cfg)
    x = stats._Ctx(sel, stats.facts(sel, cfg, TODAY), cfg, params, TODAY, public=True)
    return {f["id"] for f in stats._finished_or_worked(x)}


def test_worked_on_is_a_start_mark_or_a_step_finished_in_the_span(conn, pcfg, world):
    """"Finished or worked on" (§11.5): a span counts a task finished in it, and one with a start mark or a finished step in
    it; All time counts the finished ones and the open ones worked on. A task finished after a span and marked in it counts
    in both spans; one neither finished nor worked on counts in none."""
    W._act(conn, pcfg, [{"op": "start_mark", "task_id": world["b_only"]}], "ui", "2026-11-20", hh=17)   # done 11-24
    sel = stats.select(stats.read(conn, pcfg), pcfg, "public")
    first, second = _population(sel, pcfg, "2026-11-19", "2026-11-21"), _population(sel, pcfg, "2026-11-22", "2026-11-26")
    assert world["b_only"] in first and world["b_only"] in second               # marked in the first, finished in the second
    assert world["b_step1"] in first and world["b_step1"] not in second          # finished 11-20
    assert world["b_goal"] in first and world["b_goal"] not in second            # its step finished 11-20
    assert world["b_step2"] not in first and world["b_step2"] in second          # open, a start mark on 11-24
    assert PW.GOAL_ID in first and PW.GOAL_ID in second                          # steps finished 11-21 and 11-22
    ever = _population(sel, pcfg)
    assert {world["b_step2"], world["b_goal"], PW.GOAL_ID, world["b_only"]} <= ever
    assert world["m_xs4"] not in first | second | ever                           # open, never marked, no step
    assert world["m_bike"] not in ever                                           # dropped, never worked on
    kinds = public(conn, pcfg, {"period": "custom", "from": "2026-11-22", "to": "2026-11-26"})["panels"]["kinds"]
    rows = {r["key"]: r for r in kinds["finished_or_worked"]["types"]}
    assert rows[PW.B_TYPE]["tasks"] == 2 and rows[PW.B_TYPE]["projects"] == {V.OTHER: 2}     # b_only and b_step2


def test_the_months_panel(conn, pcfg, world):
    """Finished work by month: the imported tasks' months and the import's last month, a changeover close and a finished task
    with no close day counted apart and in no row, every month to the period's end."""
    conn.execute("UPDATE tasks SET project = ? WHERE id BETWEEN 1 AND 8", (PW.A,))            # stats_world's imported tasks
    conn.execute("UPDATE tasks SET completed_at = NULL WHERE id = ?", (world["m_xs3"],))       # done, its day lost
    conn.commit()
    sel = stats.select(stats.read(conn, pcfg), pcfg, "public")
    fx = stats.facts(sel, pcfg, TODAY)
    out = stats.compute(sel, pcfg, {"period": "all"}, TODAY, audience="public")
    m = out["panels"]["months"]
    nov = sum(1 for f in fx.values() if f["counted"] and f["finished"] and f["close_day"] and f["close_day"].month == 11)
    assert m["rows"] == [{"month": "2026-10", "finished": 2}, {"month": "2026-11", "finished": nov}]   # imp_done, imp_canvas
    assert (m["imported_until"], m["changeover"], m["no_close_day"]) == ("2026-10", 1, 1)               # imp_change_done; m_xs3
    assert m["base"] == 2 + nov and {"changeover", "no_close_day", "imported_days"} <= set(m["notes"])
    last = stats.compute(sel, pcfg, {"period": "last_week"}, TODAY, audience="public")["panels"]["months"]
    assert [r["month"] for r in last["rows"]] == ["2026-11"] and last["no_close_day"] == 0 and last["changeover"] == 0


def test_a_step_in_a_none_project_does_not_exist_and_in_aggregate_counts(conn, pcfg, world):
    """§20's definitions: a step in a `none` project is no step (not counted, not dated); a step in an `aggregate` project is
    one of a named goal's steps, unnamed; an aggregate goal is counted with its project key `other`."""
    priv = {r["id"]: r for r in stats.run(conn, pcfg, {"period": "all"}, TODAY)["panels"]["multi"]["rows"]}
    pub = public(conn, pcfg, {"period": "all"})["panels"]["multi"]
    rows = {r["id"]: r for r in pub["rows"]}
    assert (priv[PW.GOAL_ID]["steps"], rows[PW.GOAL_ID]["steps"]) == (3, 2)
    assert rows[PW.GOAL_ID]["project"] == PW.SLUG and rows[PW.GOAL_ID]["name"] == ""
    assert rows[PW.GOAL_ID]["types"] == ["building"] and rows[PW.GOAL_ID]["skills"] == ["python", "sql"]   # sql: its B step's
    assert rows[world["b_goal"]]["project"] == V.OTHER and rows[world["b_goal"]]["longterm"] is True
    assert rows[world["b_goal"]]["types"] == [PW.B_TYPE] and rows[world["b_goal"]]["skills"] == [PW.B_SKILL]
    fx = stats.facts(stats.select(stats.read(conn, pcfg), pcfg, "public"), pcfg, TODAY)
    assert "c_step" in fx[world["a_step_b"]]["counted_signals"] and world["a_step_c"] not in fx


def _swap(v, a: str, b: str):
    if isinstance(v, dict):
        return {(b if k == a else k): _swap(x, a, b) for k, x in v.items()}
    if isinstance(v, list):
        return [_swap(x, a, b) for x in v]
    return b if v == a else v


def test_unnamed_work_is_counted_everywhere(conn, pcfg, world):
    """Class test 7 (D35). Project B, `aggregate`, is counted as it is done in every public figure, in All time and in the
    last 12 months: its tasks move Flow, Follow-through, Where it went (as the row `other`), Kinds and skills (its own kind
    and skill appear), the model-read and counted signals (a step toward a goal among them), the months, the coverage and
    Multi-step work's counts; one B task alone is counted; and with B set to `detail` every count is the same, only the key
    is its slug."""
    none_cfg = PW.set_public(pcfg, PW.B, "none")
    detail_cfg = PW.set_public(pcfg, PW.B, "detail", public_slug="shadow-name")
    for period in ("all", "last_12_months"):
        p = {"period": period}
        agg, wo = public(conn, pcfg, p)["panels"], public(conn, none_cfg, p)["panels"]
        assert agg["flow"]["figures"]["finished"] > wo["flow"]["figures"]["finished"]
        assert agg["flow"]["figures"]["came"] > wo["flow"]["figures"]["came"]
        own = lambda x: x["own"]["came"]
        assert own(agg["follow"]) > own(wo["follow"])                                            # m_move, m_drop...
        other = {r["key"]: r for r in agg["where"]["rows"]}[V.OTHER]
        assert other["tasks"] > 0 and V.OTHER not in {r["key"] for r in wo["where"]["rows"]}
        types = {r["key"]: r for r in agg["kinds"]["types"]}
        skills = {r["key"]: r for r in agg["kinds"]["skills"]}
        assert types[PW.B_TYPE]["finished"] == 2 and skills[PW.B_SKILL]["finished"] == 2 and skills[PW.B_SKILL]["projects"] == [V.OTHER]
        assert PW.B_TYPE not in {r["key"] for r in wo["kinds"]["types"]} and agg["kinds"]["type_grid"][V.OTHER][PW.B_TYPE] == 2
        sig = {(r["kind"], r["key"]): r["finished"] for r in agg["signals"]["rows"]}
        sig_wo = {(r["kind"], r["key"]): r["finished"] for r in wo["signals"]["rows"]}
        assert sig[("model", "decided")] > sig_wo.get(("model", "decided"), 0)                # b_only
        assert sig[("counted", "c_step")] > sig_wo[("counted", "c_step")]                       # b_step1
        fw = {r["key"]: r["tasks"] for r in agg["kinds"]["finished_or_worked"]["types"]}
        assert fw[PW.B_TYPE] == 3                                                               # b_step2: open, marked 11-24
        assert sum(r["finished"] for r in agg["months"]["rows"]) > sum(r["finished"] for r in wo["months"]["rows"])
        assert agg["multi"]["tasks"] > wo["multi"]["tasks"] and agg["multi"]["marked"] > wo["multi"]["marked"]   # b_goal
        assert agg["multi"]["steps_total"] > wo["multi"]["steps_total"]
        shown = public(conn, detail_cfg, p)
        assert _swap(public(conn, pcfg, p), V.OTHER, "shadow-name") == shown, period          # only the key differs
    cov = public(conn, pcfg, {"period": "all"})["coverage"]
    assert cov == public(conn, detail_cfg, {"period": "all"})["coverage"]
    # one B task alone is counted: every other B task moved to C (`none`)
    alone = public(conn, pcfg, {"period": "all"})["panels"]["flow"]["figures"]["finished"]
    base = public(conn, none_cfg, {"period": "all"})["panels"]["flow"]["figures"]["finished"]
    conn.execute("UPDATE tasks SET project = ? WHERE project = ? AND id != ?", (PW.C, PW.B, world["b_only"]))
    conn.commit()
    one = public(conn, pcfg, {"period": "all"})["panels"]
    assert one["flow"]["figures"]["finished"] == base + 1 < alone
    assert {r["key"]: r["finished"] for r in one["kinds"]["types"]}[PW.B_TYPE] == 1
    assert {r["key"]: r for r in one["where"]["rows"]}[V.OTHER]["tasks"] == 1
