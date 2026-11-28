"""Task stats stage 2, Task 2: the public bundle's shape (`factotum/stats_public.py`) on the marker world (made-up names only):
deterministic bytes, class test 9 (two builds a month apart), the periods, a switched-off panel, the fingerprint, the card
and the fixed words."""
import json
import re
from datetime import date, timedelta
from html.parser import HTMLParser

import public_world as PW
import stats_world as W
import pytest

from factotum import batches, stats_public as SP, visibility as V
from test_public_scrub import check_row, grow, tag_keys

TODAY = W.TODAY
FORBIDDEN = re.compile(r"worked|logged|spent|weekend|day off|working week|blocked|dependenc|verified|accurate", re.I)
PRONOUNS = re.compile(r"\b(i|me|my|you|your|yours|he|him|his|she|her|hers|we|us|our)\b", re.I)
RANKING = re.compile(r"\b(best|worst|top|rank|ranked|ranking|score|better|worse|leader)\b", re.I)


@pytest.fixture
def pcfg(cfg):
    return PW.public_cfg(cfg)


def _tree(b):
    return json.loads(b.files["stats.json"])


def _raw(conn, cfg, today=TODAY) -> dict:
    """The unrounded figures behind the tree, from the one reader: finished (all time) and each signal row's tasks."""
    inp = SP.inputs(conn, cfg, today)
    p = inp["results"]["all"]["panels"]
    return {"finished": p["flow"]["figures"]["finished"],
            "signals": {r["key"]: r["tasks"] for r in p["signals"]["finished_or_worked"]["signals"]},
            "kept": inp["kept"]}


def test_the_bundle_is_deterministic(conn, pcfg):
    PW.build(conn, pcfg)
    grow(conn, pcfg)
    a, b = SP.bundle(conn, pcfg, TODAY), SP.bundle(conn, pcfg, TODAY)
    assert not a.reasons and a.files == b.files and a.sha == b.sha and a.fp == b.fp
    assert len(a.sha) == 64 and len(a.fp) == 64
    for name in ("index.html", "card.html", "stats.json"):
        assert "/tmp" not in a.files[name].decode() and str(PW.GOAL_ID) not in a.files[name].decode()
    data = _tree(a)
    assert data["format"] == 1 and list(data) == sorted(data)


def test_two_builds_a_month_apart_differ_by_the_work(conn, pcfg):
    """Class test 9: B (aggregate) busy in between: the totals, the months and B's signal go up by exactly that work after
    rounding, with no tap; a tag corrected moves its figure; B set to none is then counted nowhere."""
    PW.build(conn, pcfg)
    grow(conn, pcfg)
    check_row(conn, {"decided": [5, 5], "deliverable": [5, 5], "led_others": [5, 5]})
    before, raw0 = _tree(SP.bundle(conn, pcfg, TODAY)), _raw(conn, pcfg)
    later = TODAY + timedelta(days=30)
    made = grow(conn, pcfg, n_a=0, n_b=10, day="2026-12-20")["b"]
    b = SP.bundle(conn, pcfg, later)
    after, raw1 = _tree(b), _raw(conn, pcfg, later)
    assert raw1["finished"] == raw0["finished"] + 10
    g0, g1 = before["periods"]["all"]["glance"], after["periods"]["all"]["glance"]
    assert g1["finished"] == SP._count(raw1["finished"]) and g0["finished"] == SP._count(raw0["finished"])
    rows = {r["month"]: r["finished"] for r in after["periods"]["all"]["months"]["rows"]}
    assert rows["2026-12"] == 10 and g1["months"] == g0["months"] + 1
    sig = lambda t: {r["key"]: r["tasks"] for r in t["periods"]["all"]["signals"]["rows"]}
    assert sig(after)["g1"] == SP._count(raw1["signals"]["decided"]) and raw1["signals"]["decided"] == raw0["signals"]["decided"] + 10
    # a tag he corrects moves it at the next build, like any other
    res = batches.apply(conn, [{"op": "tag", "task_id": t, "fields": {"lists": {"signal": []}}} for t in made[:7]], "ui", later,
                        tag_keys=tag_keys())
    assert not res["skipped"]
    raw2 = _raw(conn, pcfg, later)
    assert raw2["signals"]["decided"] == raw1["signals"]["decided"] - 7
    assert sig(_tree(SP.bundle(conn, pcfg, later)))["g1"] == SP._count(raw2["signals"]["decided"])
    # B set to none: counted nowhere
    cfg = PW.set_public(pcfg, PW.B, "none")
    b_ids = {r[0] for r in conn.execute("SELECT id FROM tasks WHERE project = ?", (PW.B,))}
    raw3 = _raw(conn, cfg, later)
    assert not raw3["kept"] & b_ids
    nb = SP.bundle(conn, cfg, later)
    t = _tree(nb)
    assert t["periods"]["all"]["glance"]["finished"] == SP._count(raw3["finished"]) and raw3["finished"] < raw2["finished"]
    page = nb.files["index.html"].decode()
    assert PW.B_SKILL_PUBLIC not in page and "Fieldwork" not in page and "g1" not in t["names"]


def test_the_periods_and_coverage(conn, pcfg):
    """Last 12 months is not drawn under twelve months of counted work and the page says "Since …"; with older work it is."""
    PW.build(conn, pcfg)
    b = SP.bundle(conn, pcfg, TODAY)
    page, t = b.files["index.html"].decode(), _tree(b)
    assert set(t["periods"]) == {"all"} and not t["coverage"]["last12"]
    assert 'id="last12"' not in page and 'href="#last12"' not in page and "Since November 2026" in page
    assert "Covers November 2026 to November 2026. Built 2026-11-26." in page
    res = W._act(conn, pcfg, [{"op": "create", "fields": {"name": "Old made-up task", "project": PW.A, "effort": "S"}}], "ui",
                 "2025-10-01")
    W._act(conn, pcfg, [{"op": "done", "task_id": res["created"][0]}], "ui", "2025-10-03")
    b = SP.bundle(conn, pcfg, TODAY)
    page, t = b.files["index.html"].decode(), _tree(b)
    assert set(t["periods"]) == {"all", "last12"} and t["coverage"] == dict(t["coverage"], **{"from": "2025-10", "last12": True})
    assert 'id="last12"' in page and 'href="#last12"' in page and "Covers October 2025 to November 2026." in page
    assert page.index('id="last12"') < page.index('id="all"')            # `#last12:target ~ #all` needs this order
    months = [r["month"] for r in t["periods"]["all"]["months"]["rows"]]
    assert months[0] == "2025-10" and months[-1] == "2026-11"
    assert [r["month"] for r in t["periods"]["last12"]["months"]["rows"]][0] == "2026-11"


def test_a_switched_off_panel_is_absent_from_page_and_data(conn, pcfg):
    PW.build(conn, pcfg)
    pcfg["stats"]["public"]["panels"] = dict(V.PANEL_SWITCHES, months=False)
    b = SP.bundle(conn, pcfg, TODAY)
    t = _tree(b)
    assert "months" not in t["periods"]["all"] and t["switched_off"] == ["months"]
    page = b.files["index.html"].decode()
    assert 'class="panel months"' not in page and SP.WORDS["h_months"] not in page.split("<footer")[0]
    assert "Sections the author chose not to show: Finished tasks by month." in page


def test_the_fingerprint_ignores_the_built_day(conn, pcfg):
    PW.build(conn, pcfg)
    tree = SP.bundle(conn, pcfg, TODAY).tree
    moved = json.loads(json.dumps(tree))
    moved["built"], moved["coverage"]["to"] = "2026-12-31", "2026-12"
    assert SP.fingerprint(moved) == SP.fingerprint(tree)
    moved["periods"]["all"]["glance"]["finished"] = 30
    assert SP.fingerprint(moved) != SP.fingerprint(tree)


class _Card(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tiles, self.links = 0, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "tile" in (a.get("class") or "").split():
            self.tiles += 1
        if tag == "a":
            self.links.append(a)


def test_the_card_has_four_tiles_and_a_top_link(conn, pcfg):
    PW.build(conn, pcfg)
    b = SP.bundle(conn, pcfg, TODAY)
    p = _Card()
    p.feed(b.files["card.html"].decode())
    assert p.tiles == 4 and p.links == [{"class": "card", "href": "index.html", "target": "_top"}]
    card = b.files["card.html"].decode()
    assert "max-height:260px" in card and "<script" not in card and "http" not in card


def test_the_words_pass_the_forbidden_list():
    for k, v in SP.WORDS.items():
        assert not FORBIDDEN.search(v) and not PRONOUNS.search(v) and not RANKING.search(v), k
    for k in ("check", "check_says", "covers", "since", "not_enough", "signals_wait", "not_named", "other_work", "other_kinds",
              "left_out_projects", "left_out_sections", "may_include", "method", "method_check", "imported", "effort_label",
              "outside_course", "outside_course_cal", "own", "within_day", "of_about", "about", "under", "longterm",
              "index_too_big", "walk_failed"):
        assert k in SP.WORDS
    assert SP.WORDS["check"] == "Check build. Not published."
    assert SP.WORDS["may_include"] == "These figures may include work in projects that are not named here."
    assert SP.THEME == V.THEME


# ---- fix round 1 -------------------------------------------------------------------------------------------------------------------

def _all_bytes(b) -> str:
    return "".join(v.decode() for v in b.files.values())


def _contiguous(names: dict) -> bool:
    for prefix in "ksg":
        got = sorted(int(k[1:]) for k in names if k[0] == prefix)
        if got != list(range(1, len(got) + 1)):
            return False
    return True


def test_a_switched_off_panels_names_are_nowhere(conn, pcfg):
    """Kinds and skills switched off: their names are in no byte and not among the new names (the data file never says more
    than the page); with only kinds off, a skill drawn on a goal line is named, numbered from s1."""
    PW.build(conn, pcfg)
    grow(conn, pcfg)
    on = SP.bundle(conn, pcfg, TODAY)
    assert "Fieldwork" in _all_bytes(on) and PW.B_SKILL_PUBLIC in _all_bytes(on)
    cfg = PW.set_public(pcfg, PW.A, "detail")
    cfg["stats"]["public"]["panels"] = dict(V.PANEL_SWITCHES, kinds=False, skills=False)
    b = SP.bundle(conn, cfg, TODAY)
    assert not b.reasons and "Fieldwork" not in _all_bytes(b) and PW.B_SKILL_PUBLIC not in _all_bytes(b)
    assert "Fieldwork" not in b.new_names and PW.B_SKILL_PUBLIC not in b.new_names and _contiguous(_tree(b)["names"])
    cfg["stats"]["public"]["panels"] = dict(V.PANEL_SWITCHES, kinds=False)
    t = _tree(SP.bundle(conn, cfg, TODAY))
    line = next(ln for ln in t["periods"]["all"]["goals"]["lines"] if ln["skills"])
    assert t["names"][line["skills"][0]] == "Python" and "s1" in t["names"] and _contiguous(t["names"])
    assert "Fieldwork" not in t["names"].values()                            # a B kind is on no goal line and no project


def test_the_projects_panel_has_months_and_finished(conn, pcfg):
    """Each detail project's finished tasks and its months, rounded as every count; `other` gets no line of its own."""
    PW.build(conn, pcfg)
    grow(conn, pcfg)
    inp = SP.inputs(conn, pcfg, TODAY)
    mine = inp["results"]["all"]["panels"]["months"]["projects"]
    assert set(mine) == {PW.SLUG, V.OTHER}
    t = _tree(SP.bundle(conn, pcfg, TODAY))
    pr = t["periods"]["all"]["projects"]
    assert set(pr) == {PW.SLUG}
    assert pr[PW.SLUG]["finished"] == SP._count(mine[PW.SLUG]["finished"]) and mine[PW.SLUG]["finished"] >= 30
    assert pr[PW.SLUG]["months"] == [{"month": "2026-11", "finished": SP._count(mine[PW.SLUG]["rows"][0]["finished"])}]


def test_long_term_goals_without_steps_are_listed(conn, pcfg):
    """A long-term goal without steps in a detail project has a line (no steps, the words long-term goal); one in an
    aggregate project is counted and has none."""
    PW.build(conn, pcfg)
    res = W._act(conn, pcfg, [{"op": "create", "fields": {"name": "Made-up long aim of A", "project": PW.A, "longterm": 1}},
                              {"op": "create", "fields": {"name": "Made-up long aim of B", "project": PW.B, "longterm": 1}}],
                 "ui", "2026-11-10")
    a_aim, b_aim = res["created"]
    multi = SP.inputs(conn, pcfg, TODAY)["results"]["all"]["panels"]["multi"]
    rows = {g["id"]: g for g in multi["longterm_goals"]}
    assert rows[a_aim]["project"] == PW.SLUG and rows[b_aim]["project"] == V.OTHER and rows[a_aim]["open"]
    b = SP.bundle(conn, pcfg, TODAY)
    g = _tree(b)["periods"]["all"]["goals"]
    alone = [ln for ln in g["lines"] if ln["steps"] == 0]
    assert len(alone) == 1 and alone[0]["project"] == PW.SLUG and alone[0]["longterm"] and alone[0]["recorded"] == "2026-11"
    assert g["longterm_alone"] == SP._count(2) and all(ln["project"] == PW.SLUG for ln in g["lines"])


def test_usual_days_late_and_the_lived_era(conn, pcfg):
    """Follow-through's lived era (public only) leaves every imported task out and counts from the history's start; each
    class carries the median days late of its late items, shown only when the class clears its floor."""
    from factotum import stats
    assert (stats._median_days([]), stats._median_days([3]), stats._median_days([1, 2, 3, 10]), stats._median_days([1, 2])) == \
        (None, 3, 3, 2)
    PW.build(conn, pcfg)
    conn.execute("UPDATE tasks SET project = ? WHERE id BETWEEN 1 AND 8", (PW.A,))        # stats_world's imported tasks
    conn.commit()
    sel = stats.select(stats.read(conn, pcfg), pcfg, "public")
    out = stats.compute(sel, pcfg, {"period": "all"}, TODAY, audience="public")
    fx = stats.facts(sel, pcfg, TODAY)
    hist = date.fromisoformat(out["coverage"]["history_since"])
    lived = out["panels"]["follow"]["lived"]
    for c, classes in (("outside", stats.OUTSIDE_CLASS), ("own", stats.OWN_CLASS)):
        items = [f for f in fx.values() if f["counted"] and f["commitment"] in classes and not f["not_real"] and not f["imported"]
                 and f["due"]["day"] is not None and f["due"]["day"] >= hist]
        assert lived[c]["came"] == len(items) and lived[c]["imported"] == 0, c
        late = [f["days_late"] for f in items if f["outcome"] == "late"]
        assert lived[c]["late_days_median"] == stats._median_days(late), c
    assert any(f["imported"] for f in fx.values())
    assert "lived" not in stats.run(conn, pcfg, {"period": "all"}, TODAY)["panels"]["follow"]     # public only
    shown = SP._cls(dict(lived["own"], resolved=30, late=4, late_days_median=2), True)
    assert shown["late_days"] == 2 and SP._cls(dict(lived["own"], resolved=29), True) == {"shown": False}
    assert SP._cls(dict(lived["own"], resolved=30, late=0, late_days_median=None), True)["late_days"] is None


def test_last_12_months_keeps_only_its_goals(conn, pcfg):
    """Last 12 months lists a goal open now or reached inside it; one reached before it is in All time only."""
    PW.build(conn, pcfg)
    res = W._act(conn, pcfg, [{"op": "create", "fields": {"name": "Made-up old goal", "project": PW.A}},
                              {"op": "create", "fields": {"name": "Made-up old step", "project": PW.A}}], "ui", "2025-09-01")
    goal, step = res["created"]
    W._act(conn, pcfg, [{"op": "link", "task_id": step, "fields": {"kind": "part_of", "other": goal}}], "ui", "2025-09-01", hh=21)
    W._act(conn, pcfg, [{"op": "done", "task_id": step}, {"op": "done", "task_id": goal}], "ui", "2025-09-20")
    t = _tree(SP.bundle(conn, pcfg, TODAY))
    old = [ln for ln in t["periods"]["all"]["goals"]["lines"] if ln["reached"] == "2025-09"]
    assert len(old) == 1
    last = t["periods"]["last12"]["goals"]["lines"]
    assert not any(ln["reached"] == "2025-09" for ln in last) and len(last) == len(t["periods"]["all"]["goals"]["lines"]) - 1


def test_the_check_sentence_counts_kept_tasks_only(conn, pcfg):
    """n and k of "A sample of {n} tags … {k} were corrected" count the tasks `select` kept (a C task is in neither); a check
    of none but hidden tasks gives no sentence."""
    ids = PW.build(conn, pcfg)
    bid = conn.execute("SELECT MAX(id) FROM batches").fetchone()[0]
    rows = [(ids["c_task"], "not_right"), (ids["a_step_a"], "right"), (ids["b_only"], "not_right")]
    conn.executemany("INSERT INTO task_answers (task_id, kind, answer, detail_json, how, at, batch_id) VALUES (?, 'tag', ?, '{}', "
                     "'check', ?, ?)", [(t, a, W.at("2026-11-25"), bid) for t, a in rows])
    conn.execute("INSERT INTO tag_checks (at, n, versions_json, type_right, skills_json, signals_json, type_asked, batch_id) "
                 "VALUES (?, 3, '{}', 0, '{}', '{}', 0, ?)", (W.at("2026-11-25", 13), bid))
    conn.commit()
    chk = SP.inputs(conn, pcfg, TODAY)["check"]
    assert (chk["n"], chk["corrected"]) == (2, 1)
    assert _tree(SP.bundle(conn, pcfg, TODAY))["method"]["check"] == {"n": SP.UNDER, "day": "2026-11-25", "corrected": SP.UNDER}
    conn.execute("DELETE FROM task_answers WHERE task_id != ? AND how = 'check'", (ids["c_task"],))
    conn.commit()
    b = SP.bundle(conn, pcfg, TODAY)
    assert _tree(b)["method"] == {} and "A sample of" not in b.files["index.html"].decode()


def test_the_footnotes_show_from_one(conn, pcfg):
    """A changeover close and a finished task with no close day: a footnote from one task ("under 5"), none for none."""
    assert (SP._footnote(0), SP._footnote(3), SP._footnote(7)) == (None, SP.UNDER, 5)
    ids = PW.build(conn, pcfg)
    t = _tree(SP.bundle(conn, pcfg, TODAY))["periods"]["all"]["months"]
    assert (t["changeover"], t["no_close_day"]) == (None, None)
    conn.execute("UPDATE tasks SET project = ? WHERE id BETWEEN 1 AND 8", (PW.A,))
    conn.execute("UPDATE tasks SET completed_at = NULL WHERE id = ?", (ids["m_xs3"],))
    conn.commit()
    b = SP.bundle(conn, pcfg, TODAY)
    t = _tree(b)["periods"]["all"]["months"]
    assert (t["changeover"], t["no_close_day"]) == (SP.UNDER, SP.UNDER)
    page = b.files["index.html"].decode()
    assert "Closed during the move and not drawn: under 5." in page and "Finished on an unknown day and not drawn: under 5." in page


def test_a_reopened_goals_highlight_leaves_the_bundle_and_returns(conn, pcfg):
    """§12 (Task 3's fix round 1): an approved highlight shows only while its anchor is finished (the engine's `finished`);
    reopened, it is in no byte of the bundle; finished again, it is back. The `highlights` row stays as it is."""
    from test_public_scrub import highlight
    PW.build(conn, pcfg)
    text = "Raised beds were finished."
    highlight(conn, PW.GOAL_ID, text)                         # closes the open goal first, then the approved row

    def shown():
        b = SP.bundle(conn, pcfg, TODAY)
        assert b.files and not b.reasons, b.reasons
        return any(text.encode() in v for v in b.files.values())

    assert shown()
    batches.apply(conn, [{"op": "reopen", "task_id": PW.GOAL_ID}], "ui", today=TODAY)
    conn.commit()
    assert not shown() and SP.inputs(conn, pcfg, TODAY)["highlights"] == []
    assert conn.execute("SELECT state, text FROM highlights WHERE task_id = ?", (PW.GOAL_ID,)).fetchone()[:] == ("approved", text)
    batches.apply(conn, [{"op": "done", "task_id": PW.GOAL_ID}], "ui", today=TODAY)
    conn.commit()
    assert shown()
