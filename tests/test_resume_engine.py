"""Task stats stage 3, Task 1: the resume audience of the engine (`stats.select(…, "resume")` and `stats.compute(…,
audience="resume")`), on the marker world of tests/resume_world.py and two small hand-made worlds (made-up names only).

What Task 2 (the export's builder) may read of a resume compute, and what it must NOT read, is in the task's report; this file
pins the record and the figures underneath: nothing of a `none` project survives, unnamed work is counted by the one rule,
the page and the export agree before rounding, every private and public answer is the base engine's, and the resume's floors
and five additions are what the design says."""
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

import public_world as PW
import resume_world as RW
import stats_world as W
import tags_world as TW
from factotum import definitions as D, stats, visibility as V

ROOT = Path(__file__).resolve().parent.parent
TODAY = W.TODAY
BASE = "50b02ea"                                         # the commit stage 3 started from
WEEK = {"period": "custom", "from": "2026-11-20", "to": "2026-11-26"}
B_ONLY = {"period": "custom", "from": "2026-11-20", "to": "2026-11-21"}     # B's work in it, none of D's
SPANS = (WEEK, B_ONLY, {"period": "all"})


@pytest.fixture
def rcfg(cfg):
    return RW.resume_cfg(cfg)


@pytest.fixture
def world(conn, rcfg):
    return RW.build(conn, rcfg)


def resume(conn, cfg, params):
    return stats.compute(stats.select(stats.read(conn, cfg), cfg, "resume"), cfg, dict(params), TODAY, audience="resume")


def public(conn, cfg, params):
    return stats.compute(stats.select(stats.read(conn, cfg), cfg, "public"), cfg, dict(params), TODAY, audience="public")


def _ctx(rec, cfg, params, audience="private"):
    p = stats.normalise(dict(params), TODAY, cfg)
    return stats._Ctx(rec, stats.facts(rec, cfg, TODAY), cfg, p, TODAY, public=audience != "private", audience=audience)


# --- the audience ---------------------------------------------------------------------------------------------------------------

def test_compute_takes_resume_only_on_a_record_selected_for_it(conn, rcfg, world):
    rec = stats.read(conn, rcfg)
    with pytest.raises(ValueError, match="select the record first"):
        stats.compute(rec, rcfg, {"period": "all"}, TODAY, audience="resume")
    pub = stats.select(rec, rcfg, "public")
    with pytest.raises(ValueError, match="select the record first"):
        stats.compute(pub, rcfg, {"period": "all"}, TODAY, audience="resume")              # a public record is not the resume's
    sel = stats.select(rec, rcfg, "resume")
    with pytest.raises(ValueError, match="select the record first"):
        stats.compute(sel, rcfg, {"period": "all"}, TODAY, audience="public")
    with pytest.raises(ValueError):
        stats.compute(sel, rcfg, {"period": "all"}, TODAY, audience="everyone")
    assert sel.audience == "resume" and rec.audience == "private"
    out = stats.compute(sel, rcfg, {"period": "custom", "from": "2026-11-19", "to": "2026-11-20", "panels": ["people"],
                                    "split": "skill"}, TODAY, audience="resume")
    assert tuple(out["panels"]) == stats.RESUME_PANELS == stats.PUBLIC_PANELS and out["params"]["split"] == "project"
    assert out["range"] == {"from": "2026-11-19", "to": "2026-11-20", "before": None}                  # any span, two days
    assert {r["key"] for r in out["panels"]["flow"]["split_rows"]} <= {RW.RESUME_KEY_A, V.OTHER}
    assert out["panels"]["follow"]["split_rows"] is not None and out["panels"]["where"]["rows"]


# --- the scrub ------------------------------------------------------------------------------------------------------------------

def _row_ids(sel) -> dict[str, set]:
    out = {"tasks": {t["id"] for t in sel.tasks}}
    for t in ("changes", "links", "canvas", "time", "answers", "followups", "mentions", "tags"):
        out[t] = {r["task_id"] for r in getattr(sel, t)}
    out["relations"] = {r["src"] for r in sel.relations} | {r["dst"] for r in sel.relations}
    return out


READ = ("params", "range", "coverage", "tags_set", "panels")     # every key of a resume compute but `tag_names`


def test_select_for_the_resume_keeps_no_trace_of_a_none_project(conn, rcfg, world):
    """ADVERSARIAL. Project C is `none` for the resume (and the tasks with no project, the Canvas course's): no task of it, and
    no change, relation, link, recording, mention, record or tag naming one, survives `select(…, "resume")`; no RMARKERS value
    is in `repr` of the selected record, nor in any part of the resume compute the builder may read. `tag_names` is excepted
    and NEVER read by the builder: it holds the lists' private names (`skill_name` is in it, on purpose, below)."""
    rec = stats.read(conn, rcfg)
    hidden = {t["id"] for t in rec.tasks if t["project"] in (PW.C, None, W.CANVAS)}
    assert {world[k] for k in ("c_goal", "c_task", "a_step_c", "k1", "k5")} <= hidden
    full = _row_ids(rec)
    assert all(full[t] & hidden for t in ("tasks", "changes", "relations", "links", "time", "tags"))   # there was something to drop
    r = repr(rec)
    for k in ("project_b", "project_c", "project_d", "name_d_task", "counterpart_d", "name_b_renamed", "rec_ref_c", "person_a"):
        assert RW.RMARKERS[k] in r, k                                    # the record held them: their absence below is select's
    sel = stats.select(rec, rcfg, "resume")
    for table, ids in _row_ids(sel).items():
        assert not ids & hidden, table
    assert len(sel.recordings) == 3 and RW.RMARKERS["rec_ref_c"] not in repr(sel)    # never C's own recording
    out = repr(sel)
    for k, m in RW.RMARKERS.items():
        assert m not in out, k
    assert PW.A not in out                                             # A is named by its label only, never its internal name
    for t in rec.tasks:
        assert t["name"] not in out, t["id"]
    assert {t["project"] for t in sel.tasks} == {RW.RESUME_KEY_A, V.OTHER}
    assert world["d_task"] in {t["id"] for t in sel.tasks}                            # D is counted, as `other`
    for params in SPANS:
        res = stats.compute(sel, rcfg, dict(params), TODAY, audience="resume")
        text = repr({k: res[k] for k in READ})
        for k, m in RW.RMARKERS.items():
            assert m not in text, (params, k)
        assert PW.A not in text and PW.SLUG not in text, params                        # nor A's public slug: not its key here
        assert set(res) == set(READ) | {"tag_names"}
    assert RW.RMARKERS["skill_name"] in repr(res["tag_names"])             # why `tag_names` is never read by the builder


# --- unnamed work: class test 2's counting half, and 9's clause -----------------------------------------------------------------

def _rows(panel_rows) -> dict:
    return {r["key"]: r for r in panel_rows or []}


def _sum(rows: dict, keys, field_):
    return sum(rows[k][field_] for k in keys if k in rows)


FLOW = ("came", "finished", "dropped", "let_go", "open_now", "overdue")
FOLLOW = ("came", "resolved", "not_judged") + D.OUTCOMES


def test_unnamed_work_is_counted_by_the_one_rule(conn, rcfg, world):
    """ADVERSARIAL (class test 2, the counting half; D34). B and D are `aggregate` for the resume: their tasks are in
    finished work, commitments, effort and every kind, skill and signal row, all under the one key `other`, exactly as the
    private engine counts them per project, in a span of one week, a span whose only unnamed work is B's, and all time. A task
    worked on in a span and finished after it is counted in it; one neither finished nor worked on is not. Then B set to
    `detail` with a resume name (D set `none` in both): every count is equal and only the key changes."""
    W._act(conn, rcfg, [{"op": "start_mark", "task_id": world["b_only"]}], "ui", "2026-11-20", hh=17)   # done 11-24
    rec = stats.read(conn, rcfg)
    sel = stats.select(rec, rcfg, "resume")
    unnamed = (PW.B, RW.D)
    both = RW.set_resume(RW.set_resume(rcfg, PW.B, "detail", resume_name="Bench Notes"), RW.D, "detail")
    assert V.problems(both, "resume") == [] and V.public_key(both, "resume", RW.D) == RW.D_SLUG    # D: its public slug
    for params in SPANS:
        res = stats.compute(sel, rcfg, dict(params), TODAY, audience="resume")["panels"]
        priv = stats.run(conn, rcfg, dict(params, split="project", panels=["flow", "follow", "where"]), TODAY)["panels"]
        pf, rf = _rows(priv["flow"]["split_rows"]), _rows(res["flow"]["split_rows"])
        for fld in FLOW:
            assert rf.get(V.OTHER, {}).get(fld, 0) == _sum(pf, unnamed, fld), (params, fld)
        pc, rc = _rows(priv["follow"]["split_rows"]), _rows(res["follow"]["split_rows"])
        for cls in ("outside", "own"):
            for fld in FOLLOW:
                assert (rc[V.OTHER][cls][fld] if V.OTHER in rc else 0) == sum(pc[k][cls][fld] for k in unnamed if k in pc), (params, cls, fld)
        pw, rw = _rows(priv["where"]["rows"]), _rows(res["where"]["rows"])
        assert _sum(rw, (V.OTHER,), "tasks") + _sum(rw, (V.OTHER,), "large") == \
            _sum(pw, unnamed, "tasks") + _sum(pw, unnamed, "large"), params
        # every kind, skill and signal row: the resume's `other` is B's plus D's rows with both NAMED (B by a resume name, D by
        # its public name and slug), every row's tasks and every other figure the same. (Not the private engine's own rows: a
        # kept task's step in a `none` project is no step for the resume, as for the public page, so `c_step` differs there.)
        named = resume(conn, both, params)["panels"]
        fw, fn = _fw(res), _fw(named)
        assert fw["n"] == fn["n"] and all(fw[k] == fn[k] for k in fw if k.endswith("_tagged")), params
        for name in ("types", "skills", "signals"):
            got = {(r.get("kind"), r["key"]): r for r in fw[name]}
            want = {(r.get("kind"), r["key"]): r for r in fn[name]}
            assert set(got) == set(want), (params, name)
            for k, r in want.items():
                assert got[k]["tasks"] == r["tasks"], (params, name, k)
                assert got[k]["projects"].get(V.OTHER, 0) == sum(r["projects"].get(p, 0) for p in ("bench-notes", RW.D_SLUG)), (params, name, k)
                assert got[k]["projects"].get(RW.RESUME_KEY_A, 0) == r["projects"].get(RW.RESUME_KEY_A, 0), (params, name, k)
        fw = {**res["kinds"]["finished_or_worked"], **res["signals"]["finished_or_worked"]}
        pop = {f["id"] for f in stats._finished_or_worked(_ctx(sel, rcfg, params, "resume"))}
        assert world["m_past"] not in pop                                  # B's, open, never worked on: in no span
        if params is B_ONLY:
            assert world["b_only"] in pop                                  # marked 11-20, finished 11-24: counted in the span
            assert _sum(pf, (RW.D,), "finished") == 0 and _sum(pf, (PW.B,), "finished") > 0
        else:
            assert _sum(pf, (RW.D,), "finished") == 1 and rf[V.OTHER]["finished"] > _sum(pf, (PW.B,), "finished")
            writing = {r["key"]: r for r in fw["types"]}["writing"]
            assert writing["projects"][V.OTHER] >= 1                       # d_task, under `other`
    # B named: every count equal, only the key changes (D `none` in both, so `other` is B's alone)
    agg = RW.set_resume(rcfg, RW.D, "none")
    det = RW.set_resume(agg, PW.B, "detail", resume_name="Bench Notes")
    assert V.problems(det, "resume") == [] and V.public_key(det, "resume", PW.B) == "bench-notes"
    for params in SPANS:
        assert _swap(resume(conn, agg, params), V.OTHER, "bench-notes") == resume(conn, det, params), params


def _swap(v, a: str, b: str):
    if isinstance(v, dict):
        return {(b if k == a else k): _swap(x, a, b) for k, x in v.items()}
    if isinstance(v, list):
        return [_swap(x, a, b) for x in v]
    return b if v == a else v


def _fw(panels) -> dict:
    """`finished_or_worked` of Kinds and Signals, less the resume's own `tagged_by_project`."""
    out = {**panels["kinds"]["finished_or_worked"], **panels["signals"]["finished_or_worked"]}
    out.pop("tagged_by_project", None)
    return out


def _to_resume_keys(fw: dict, keys: dict) -> dict:
    """A public `finished_or_worked` with each project key mapped to the resume's (two keys may become one: summed)."""
    out = {}
    for k, v in fw.items():
        if not isinstance(v, list):
            out[k] = v
            continue
        rows = []
        for r in v:
            projects: dict[str, int] = {}
            for p, n in r["projects"].items():
                projects[keys[p]] = projects.get(keys[p], 0) + n
            rows.append({**r, "projects": dict(sorted(projects.items()))})
        out[k] = rows
    return out


def test_the_page_and_the_export_agree_before_rounding(conn, rcfg, world):
    """Class test 9's clause: for the same span, the public page's "finished or worked on" and the export's count the same
    tasks under every kind, skill and signal; each project is the same once its public key is read as its resume key (D's
    public key `night-shelf` and B's `other` are both the resume's `other`)."""
    keys = {PW.SLUG: RW.RESUME_KEY_A, RW.D_SLUG: V.OTHER, V.OTHER: V.OTHER}
    for period in ("all", "last_12_months"):
        pub = public(conn, rcfg, {"period": period})["panels"]
        res = resume(conn, rcfg, {"period": period})["panels"]
        assert RW.D_SLUG in {p for r in pub["kinds"]["finished_or_worked"]["types"] for p in r["projects"]}   # D is named there
        assert _to_resume_keys(_fw(pub), keys) == _fw(res), period


# --- nothing private or public moves --------------------------------------------------------------------------------------------

def _engine_before():
    """factotum/stats.py as stage 3 found it (BASE), loaded beside today's."""
    src = subprocess.run(["git", "show", f"{BASE}:factotum/stats.py"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    name = "factotum._stats_before_stage3"
    spec = importlib.util.spec_from_loader(name, loader=None)
    mod = importlib.util.module_from_spec(spec)
    mod.__package__ = "factotum"
    sys.modules[name] = mod
    exec(compile(src, "stats_before_stage3.py", "exec"), mod.__dict__)
    return mod


PRIVATE = ({}, {"period": "all"}, {"period": "last_12_months"}, {"period": "last_week"}, {"compare": True},
           {"split": "project"}, {"split": "area"}, {"split": "source", "compare": True}, {"split": "type"}, {"split": "skill"},
           {"split": "signal"}, {"period": "custom", "from": "2026-11-03", "to": "2026-11-09", "split": "project"},
           {"panels": ["months", "flow"]})


@pytest.mark.parametrize("which", ["stats_world", "tags_world", "public_world", "resume_world"])
def test_the_private_and_public_answers_are_unchanged(conn, cfg, which):
    """Every private answer of `stats.run`, and every public compute on the worlds with a public setting (both periods), is
    what the engine of the base commit gives, whole: the resume's floors and additions run under the resume alone."""
    if which == "stats_world":
        W.build(conn, cfg)
        c = cfg
    elif which == "tags_world":
        c = TW.tag_cfg(cfg)
        TW.build(conn, c)
    elif which == "public_world":
        c = PW.public_cfg(cfg)
        PW.build(conn, c)
    else:
        c = RW.resume_cfg(cfg)
        RW.build(conn, c)
    old = _engine_before()
    for p in PRIVATE:
        assert old.run(conn, c, dict(p), TODAY) == stats.run(conn, c, dict(p), TODAY), p
    if which in ("public_world", "resume_world"):
        for p in ({"period": "all"}, {"period": "last_12_months"}):
            was = old.compute(old.select(old.read(conn, c), c, "public"), c, dict(p), TODAY, audience="public")
            assert was == public(conn, c, p), p


# --- the resume's floors ----------------------------------------------------------------------------------------------------

SPAN = {"period": "custom", "from": "2026-11-10", "to": "2026-11-20"}


def _made(conn, cfg, n, size, bucket, day):
    """`n` tasks of Project A of `size`, made 2026-11-01, done on `day`, each answered `bucket` (None: unanswered)."""
    ids = W._act(conn, cfg, [{"op": "create", "fields": {"name": f"Made-up {size} row {i}", "project": PW.A, "effort": size}}
                             for i in range(n)], "ui", "2026-11-01")["created"]
    W._act(conn, cfg, [{"op": "done", "task_id": t} for t in ids], "ui", day)
    if bucket:
        W._act(conn, cfg, [{"op": "time_answer", "task_id": t, "fields": {"bucket": bucket, "how": "later"}} for t in ids], "ui", day)
    return ids


def _where(conn, cfg):
    sel = stats.select(stats.read(conn, cfg), cfg, "resume")
    x = _ctx(sel, cfg, SPAN, "resume")
    interval, _, floor = stats._estimator(x)
    return stats.compute(sel, cfg, dict(SPAN), TODAY, audience="resume")["panels"]["where"], interval, x, floor


def test_the_resume_floors(conn, rcfg):
    """§4.5.2 and ruling a4: under the resume a size is checked only at 10 answers of its own AND 30 live answers in all;
    below, its starting value ("start"); L stays beside the hours until it holds 10 (on the same rule). The private floor (5)
    is unchanged. Measured: 9 S answers: start; S 10, M 10 and XS 9 (29 in all): start; one more XS (30): checked; L 9: beside;
    L 10: in the hours."""
    _made(conn, rcfg, 9, "S", "hour", "2026-11-15")
    lone = _made(conn, rcfg, 1, "S", None, "2026-11-15")[0]                          # unanswered: its interval shows the rule
    where, interval, x, floor = _where(conn, rcfg)
    assert (floor, where["needed"], where["needed_total"], where["label"]) == (10, 10, 30, "start")
    assert interval(x.fx[lone])[2] == "start"
    priv = stats.run(conn, rcfg, dict(SPAN, panels=["where"]), TODAY)["panels"]["where"]
    assert (priv["needed"], priv["label"]) == (5, "checked") and "needed_total" not in priv      # the private floor
    _made(conn, rcfg, 1, "S", "hour", "2026-11-15")                                   # S: 10
    _made(conn, rcfg, 10, "M", "few_hours", "2026-11-16")                             # M: 10
    _made(conn, rcfg, 9, "XS", "under_30", "2026-11-05")                              # XS: 9, out of the span: 29 in all
    where, interval, x, _ = _where(conn, rcfg)
    assert (where["answers_given"], where["label"]) == (29, "start") and interval(x.fx[lone])[2] == "start"
    _made(conn, rcfg, 1, "XS", "under_30", "2026-11-05")                              # 30 in all
    where, interval, x, _ = _where(conn, rcfg)
    assert (where["answers_given"], where["label"]) == (30, "checked") and interval(x.fx[lone])[2] == "pooled"
    assert "checked" in where["notes"]
    _made(conn, rcfg, 8, "L", "few_days", "2026-11-05")
    big = _made(conn, rcfg, 1, "L", "few_days", "2026-11-17")[0]                      # L: 9, one in the span
    where, _, _, _ = _where(conn, rcfg)
    assert (where["large"], where["large_counted"], where["large_in_hours"]) == (1, False, 0) and "large_beside" in where["notes"]
    priv = stats.run(conn, rcfg, dict(SPAN, panels=["where"]), TODAY)["panels"]["where"]
    assert (priv["large"], priv["large_in_hours"]) == (0, 1)                          # privately L joined at 5
    _made(conn, rcfg, 1, "L", "few_days", "2026-11-05")                               # L: 10
    where, interval, x, _ = _where(conn, rcfg)
    assert (where["large"], where["large_counted"], where["large_in_hours"], where["label"]) == (0, True, 1, "checked")
    assert interval(x.fx[big])[2] == "own"


def test_an_answered_task_with_no_size_leaves_the_resume_label_checked(conn, rcfg):
    """Fix round 1: 15 answered S and 15 answered M tasks in the span are checked; one more answered task with no size counts
    its own answer and is no size to check, so the label stays `checked` (it read `start`), as the private one does."""
    _made(conn, rcfg, 15, "S", "hour", "2026-11-15")
    _made(conn, rcfg, 15, "M", "few_hours", "2026-11-16")
    assert _where(conn, rcfg)[0]["label"] == "checked"
    t = W._act(conn, rcfg, [{"op": "create", "fields": {"name": "Made-up unsized row", "project": PW.A}}], "ui", "2026-11-01")["created"][0]
    W._act(conn, rcfg, [{"op": "done", "task_id": t}], "ui", "2026-11-17")
    W._act(conn, rcfg, [{"op": "time_answer", "task_id": t, "fields": {"bucket": "hour", "how": "later"}}], "ui", "2026-11-17")
    where = _where(conn, rcfg)[0]
    assert where["sizes"]["none"] == 1 and where["base"] == 31 and where["label"] == "checked"
    assert stats.run(conn, rcfg, dict(SPAN, panels=["where"]), TODAY)["panels"]["where"]["label"] == "checked"


# --- the five additions -------------------------------------------------------------------------------------------------------

def _small(conn, cfg) -> dict:
    """A hand-made world: A (resume detail, key seed-ledger) and B (aggregate, `other`), made 2026-09-01.
      a1  A, M, done 10-05, "a few days"; type writing, skill python
      a2  A, M, due 11-08 firm; a start mark 10-25; done 11-10 (late, 2 days), "a few days"; type building
      a3  A, S, open; a start mark 11-15; skill sql
      b1  B, S, due 11-06 firm; done 11-05 (on time), "about an hour"; type writing, signal decided"""
    ids = {}
    for key, project, size, extra in (("a1", PW.A, "M", {}), ("a2", PW.A, "M", {"due": "2026-11-08", "hard": 1}),
                                      ("a3", PW.A, "S", {}), ("b1", PW.B, "S", {"due": "2026-11-06", "hard": 1})):
        ids[key] = W._act(conn, cfg, [{"op": "create", "fields": dict(name=f"Made-up {key}", project=project, effort=size, **extra)}],
                          "ui", "2026-09-01")["created"][0]
    step = lambda day, op, key, **f: W._act(conn, cfg, [dict({"op": op, "task_id": ids[key]}, **({"fields": f} if f else {}))], "ui", day)
    step("2026-10-05", "done", "a1")
    step("2026-10-05", "time_answer", "a1", bucket="few_days", how="later")
    step("2026-10-25", "start_mark", "a2")
    step("2026-11-05", "done", "b1")
    step("2026-11-05", "time_answer", "b1", bucket="hour", how="later")
    step("2026-11-10", "done", "a2")
    step("2026-11-10", "time_answer", "a2", bucket="few_days", how="later")
    step("2026-11-15", "start_mark", "a3")
    TW._tag(conn, ids, "2026-11-20", [("a1", {"type": ["writing"], "skill": ["python"]}), ("a2", {"type": ["building"]}),
                                      ("a3", {"skill": ["sql"]}), ("b1", {"type": ["writing"], "signal": ["decided"]})])
    return ids


def test_the_resume_additions(conn, rcfg):
    """The five additions on a world checked by hand (few_days is 540 to 2400 minutes with the fixture's day of 6 to 8 hours
    and five days; an hour 30 to 120): (1) the resume's floors (above); (2) `where.rows[]` `lo`, `hi`, `form` (and
    `at_least`) per key; (3) `months.active`; (4) `follow.lived_rows`; (5) `tagged_by_project`."""
    ids = _small(conn, rcfg)
    assert D.time_bounds(rcfg)["few_days"] == (540, 2400) and D.time_bounds(rcfg)["hour"] == (30, 120)
    out = resume(conn, rcfg, {"period": "all"})["panels"]
    rows = _rows(out["where"]["rows"])
    # A: a1 + a2, own answers: 1080 to 4800 minutes, 18 to 80 hours, said "about 20 to 80"; B: 30 to 120 minutes, under 10
    assert {k: (r["lo"], r["hi"], r["form"], r["at_least"], r["tasks"]) for k, r in rows.items()} == \
        {RW.RESUME_KEY_A: (20, 80, "about", False, 2), V.OTHER: (0, 0, "under_10", False, 1)}
    assert out["months"]["active"] == {RW.RESUME_KEY_A: ["2026-10", "2026-11"], V.OTHER: ["2026-11", "2026-11"]}
    lived = out["follow"]["lived_rows"]
    assert set(lived) == {RW.RESUME_KEY_A, V.OTHER}
    a, b = lived[RW.RESUME_KEY_A], lived[V.OTHER]
    assert (a["own"]["resolved"], a["own"]["late"], a["own"]["late_days_median"], a["outside"]["resolved"]) == (1, 1, 2, 0)
    assert (b["own"]["resolved"], b["own"]["on_time"], b["own"]["late_days_median"]) == (1, 1, None)
    assert out["kinds"]["finished_or_worked"]["tagged_by_project"] == {"types": {V.OTHER: 1, RW.RESUME_KEY_A: 2},
                                                                       "skills": {RW.RESUME_KEY_A: 2}}
    assert out["signals"]["finished_or_worked"]["tagged_by_project"] == {"signals": {V.OTHER: 1}}
    nov = resume(conn, rcfg, {"period": "custom", "from": "2026-11-01", "to": "2026-11-26"})["panels"]
    assert nov["months"]["active"] == {RW.RESUME_KEY_A: ["2026-11", "2026-11"], V.OTHER: ["2026-11", "2026-11"]}
    assert nov["kinds"]["finished_or_worked"]["tagged_by_project"] == {"types": {V.OTHER: 1, RW.RESUME_KEY_A: 1},
                                                                       "skills": {RW.RESUME_KEY_A: 1}}   # a2, b1; a3 worked 11-15
    assert _rows(nov["where"]["rows"])[RW.RESUME_KEY_A]["lo"] == 10                     # a2 alone: 9 to 40 hours
    late_oct = resume(conn, rcfg, {"period": "custom", "from": "2026-10-20", "to": "2026-10-31"})["panels"]
    assert late_oct["months"]["active"] == {RW.RESUME_KEY_A: ["2026-10", "2026-10"]}      # a2's start mark alone: worked on
    pub = public(conn, rcfg, {"period": "all"})["panels"]                                       # none of the five publicly
    assert "active" not in pub["months"] and "lived_rows" not in pub["follow"] and "needed_total" not in pub["where"]
    assert all("lo" not in r for r in pub["where"]["rows"]) and "tagged_by_project" not in pub["kinds"]["finished_or_worked"]
    assert ids["a3"] in {f["id"] for f in stats._finished_or_worked(_ctx(stats.select(stats.read(conn, rcfg), rcfg, "resume"),
                                                                          rcfg, {"period": "all"}, "resume"))}
