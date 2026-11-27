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
