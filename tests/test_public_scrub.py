"""Task stats stage 2, Task 2: the scrub of the public bundle (`factotum/stats_public.py`), on the marker world of
tests/public_world.py grown by `grow` (made-up names only). The two ADVERSARIAL tests read every byte of every file; the
walk's tests plant each fault the walk must refuse."""
import copy
import html
import json
import re
from datetime import date
from html.parser import HTMLParser

import pytest

import public_world as PW
import stats_world as W
import tags_world as TW
from factotum import batches, definitions, stats, stats_public as SP, tags as TG, visibility as V

TODAY = W.TODAY
GROWN_DAY = "2026-11-25"
DRAFT = "zqmark draft words of a highlight"
A_TEXT = "Raised beds finished on schedule"
FILES = {"index.html", "card.html", "stats.json", ".factotum-publish.json"}
HIGHLIGHTS = ("CREATE TABLE IF NOT EXISTS highlights (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, state TEXT, draft TEXT, "
              "flags_json TEXT, text TEXT, drafted_at TEXT, run_id INTEGER, public_at TEXT, resume_at TEXT, withdrawn_at TEXT, rev INTEGER)")


def tag_keys():
    return {lst: frozenset(ks) | ({PW.B_TYPE} if lst == "type" else {PW.B_SKILL} if lst == "skill" else frozenset())
            for lst, ks in TW.WRITE_KEYS.items()}


def grow(conn, cfg, *, n_a=30, n_b=25, day=GROWN_DAY, answers=False, b_signals=("decided",), a_signals=("deliverable",)) -> dict:
    """Made-up finished work in Project A (building, python) and Project B (fieldwork, the marker skill), tagged in one
    tagging batch, so the kinds floor (50 tagged) and the entry floor (5) are cleared; with `answers`, five time answers for
    each of XS, S and M. Returns {"a": [ids], "b": [ids]}."""
    sizes = ("XS", "S", "M")
    made = {}
    for key, project, n in (("a", PW.A, n_a), ("b", PW.B, n_b)):
        if not n:
            made[key] = []
            continue
        res = W._act(conn, cfg, [{"op": "create", "fields": {"name": f"Grown {key} task {i}", "project": project,
                                                             "effort": sizes[i % 3]}} for i in range(n)], "ui", day, hh=9)
        made[key] = list(res["created"])
        W._act(conn, cfg, [{"op": "done", "task_id": t} for t in made[key]], "ui", day, hh=10)
    ops = [{"op": "tag", "task_id": t, "fields": {"lists": {"type": ["building"], "skill": ["python"], "signal": list(a_signals)}}}
           for t in made["a"]]
    ops += [{"op": "tag", "task_id": t, "fields": {"lists": {"type": [PW.B_TYPE], "skill": [PW.B_SKILL], "signal": list(b_signals)}}}
            for t in made["b"]]
    if ops:
        res = batches.apply(conn, ops, "tagging", cause={"versions": {"type": "a" * 12, "skill": "b" * 12, "signal": "c" * 12}},
                            tag_keys=tag_keys())
        assert not res["skipped"], res["skipped"]
        conn.execute("UPDATE batches SET created_at = ?, applied_at = ? WHERE id = ?", (W.at(day, 11), W.at(day, 11), res["batch_id"]))
    if answers:
        pick = [t for i, t in enumerate(made["a"]) if i < 15]
        W._act(conn, cfg, [{"op": "time_answer", "task_id": t, "fields": {"bucket": "hour", "how": "close"}} for t in pick], "ui",
               day, hh=12)
    conn.commit()
    return made


def check_row(conn, signals: dict, n=10):
    conn.execute("INSERT INTO tag_checks (at, n, versions_json, type_right, skills_json, signals_json, type_asked, batch_id) "
                 "VALUES (?, ?, '{}', 0, '{}', ?, 0, NULL)", (W.at("2026-11-25", 13), n, json.dumps(signals)))
    conn.commit()


def highlight(conn, task_id, text, draft=DRAFT, public=True):
    """An approved highlight; its anchor is finished first when it is open (a highlight is of finished work, and `inputs`
    leaves out one whose anchor is not finished: Task 3's fix round 1)."""
    if conn.execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()[0] == "open":
        res = batches.apply(conn, [{"op": "done", "task_id": task_id}], "ui", today=date.fromisoformat("2026-11-25"))
        conn.execute("UPDATE batches SET created_at = ?, applied_at = ? WHERE id = ?", (W.at("2026-11-25", 14), W.at("2026-11-25", 14), res["batch_id"]))
    conn.execute(HIGHLIGHTS)
    conn.execute("INSERT INTO highlights (task_id, state, draft, text, public_at, rev) VALUES (?, 'approved', ?, ?, ?, 1)",
                 (task_id, draft, text, W.at("2026-11-25") if public else None))
    conn.commit()


@pytest.fixture
def pcfg(cfg):
    return PW.public_cfg(cfg)


@pytest.fixture
def world(conn, pcfg):
    ids = PW.build(conn, pcfg)
    ids["_grown"] = grow(conn, pcfg)
    check_row(conn, {"decided": [5, 5], "deliverable": [6, 6]})
    highlight(conn, PW.GOAL_ID, A_TEXT)
    highlight(conn, ids["b_goal"], PW.MARKERS["name_b_goal"] + " was reached")
    highlight(conn, ids["c_goal"], PW.MARKERS["name_c_goal"] + " was reached")
    highlight(conn, ids["b_only"], "Shadow work " + PW.MARKERS["counterpart_b"])
    return ids


def _hidden(ids) -> list[str]:
    return list(PW.MARKERS.values()) + [str(PW.GOAL_ID), PW.B_SKILL, DRAFT]


def _c_ids(conn) -> set:
    return {r[0] for r in conn.execute("SELECT id FROM tasks WHERE project = ?", (PW.C,))}


def assert_free(conn, cfg, ids):
    """Class tests 1 and 8: build; read every byte of every file (values, keys, ids, classes, hrefs, anchors)."""
    b = SP.bundle(conn, cfg, TODAY)
    assert not b.reasons, b.reasons
    assert set(b.files) == FILES
    for name, data in b.files.items():
        raw = data.decode("utf-8")
        for text in (raw, html.unescape(raw)):
            for h in _hidden(ids):
                assert h not in text, (name, h)
            assert "zqmark" not in text.lower(), name
    tree = json.loads(b.files["stats.json"])
    lines = tree["periods"]["all"]["goals"]["lines"]
    assert lines and all(ln["project"] == PW.SLUG for ln in lines)          # B has no line, nor its goals
    assert any((ln["steps"], ln["closed"]) == (2, 2) for ln in lines)        # A's goal counts its B step
    assert A_TEXT in b.files["index.html"].decode()                          # the approved text of a detail goal is shown
    assert not set(SP.inputs(conn, cfg, TODAY)["kept"]) & _c_ids(conn)       # C in no count
    return b


def test_every_byte_of_the_bundle_is_free_of_every_hidden_string(conn, pcfg, world):
    """ADVERSARIAL (class tests 1 and 8). Every marker, the B and C names, B's public name "Shadow Name", aliases, descriptions,
    the goal id 987654, the marker skill key and a highlight's draft are absent from every byte; B's long-term goal with an
    approved highlight has no line; the unnamed skill shows by its public name only, marked."""
    b = assert_free(conn, pcfg, world)
    page = b.files["index.html"].decode()
    assert PW.B_SKILL_PUBLIC in page and SP.WORDS["not_named"] in page        # Soil science, counted, named nowhere else
    assert "Fieldwork" in page
    tree = json.loads(b.files["stats.json"])
    assert set(tree["named"]) == {PW.SLUG}
    for pid, p in tree["periods"].items():
        assert set(p["projects"]) == {PW.SLUG}
        assert {r["key"] for r in p["effort"].get("rows", [])} <= {PW.SLUG, V.OTHER}


def test_each_planted_fault_is_caught(conn, pcfg, world, monkeypatch):
    """ADVERSARIAL. Each mutant alone, and the test above then fails: `inputs` reading the draft; `select` keeping C; a label
    from the internal name; the renderer handed the private record's tasks; a panel keyed by list key; a goal by task id."""
    orig_select, orig_render = stats.select, SP.render

    def render_with_tasks(tree, labels, cfg, **kw):
        files = orig_render(tree, labels, cfg, **kw)
        names = ", ".join(t["name"] for t in stats.read(conn, cfg).tasks)
        files["index.html"] = files["index.html"].replace(b"</body>", f"<p>{html.escape(names)}</p></body>".encode())
        return files

    mutants = {
        "draft": lambda m: m.setattr(SP, "HIGHLIGHT_SQL", SP.HIGHLIGHT_SQL.replace("SELECT task_id, text", "SELECT task_id, draft AS text")),
        "keep_c": lambda m: m.setattr(stats, "select", lambda rec, cfg, aud: orig_select(rec, PW.set_public(cfg, PW.C, "aggregate"), aud)),
        "internal_label": lambda m: m.setattr(SP, "_project_label", lambda s: s.name),
        "tasks": lambda m: m.setattr(SP, "render", render_with_tasks),
        "list_key": lambda m: m.setattr(SP, "_ordinals", lambda prefix, keys, names, allow: (
            {k: k for k in keys}, {k: allow.add(names[k]) for k in keys})),
        "goal_id": lambda m: m.setattr(SP, "_goal_key", lambda row, n: str(row["id"])),
    }
    assert_free(conn, pcfg, world)
    for name, plant in mutants.items():
        with monkeypatch.context() as m:
            plant(m)
            with pytest.raises(AssertionError):
                assert_free(conn, pcfg, world)
        assert_free(conn, pcfg, world)                                       # each mutant alone


def _refused(b):
    assert b.reasons and b.files == {}, b.reasons
    return b.reasons


def test_the_walk_fails_closed(conn, pcfg, world, monkeypatch):
    """Each planted fault is a reason and no file: an unknown object key, a number at an undeclared field, an unknown HTML id,
    a counterpart inside an approved highlight, an aggregate internal name inside an approved highlight, the page over 200 KB."""
    orig_build, orig_render = SP.build, SP.render
    with monkeypatch.context() as m:
        def extra_key(inp, cfg, **kw):
            t = orig_build(inp, cfg, **kw)
            t["periods"]["all"]["glance"]["zz_extra"] = SP.UNDER
            return t
        m.setattr(SP, "build", extra_key)
        assert any("unknown key" in r for r in _refused(SP.bundle(conn, pcfg, TODAY)))
    with monkeypatch.context() as m:
        def number(inp, cfg, **kw):
            t = orig_build(inp, cfg, **kw)
            t["coverage"]["from"] = 202611
            return t
        m.setattr(SP, "build", number)
        assert any("a number at coverage.from" in r for r in _refused(SP.bundle(conn, pcfg, TODAY)))
    with monkeypatch.context() as m:
        def an_id(tree, labels, cfg, **kw):
            files = orig_render(tree, labels, cfg, **kw)
            files["index.html"] = files["index.html"].replace(b'<header class="top">', b'<header class="top" id="zq1x">')
            return files
        m.setattr(SP, "render", an_id)
        assert any("an unknown id" in r for r in _refused(SP.bundle(conn, pcfg, TODAY)))
    with monkeypatch.context() as m:
        m.setattr(SP, "INDEX_MAX", 1000)
        assert _refused(SP.bundle(conn, pcfg, TODAY)) == [SP.WORDS["index_too_big"]]
    assert not SP.bundle(conn, pcfg, TODAY).reasons
    highlight(conn, PW.GOAL_ID, "Planted with " + PW.MARKERS["counterpart_b"] + " on the beds", draft=None)
    r = _refused(SP.bundle(conn, pcfg, TODAY))
    assert r[0] == SP.WORDS["walk_failed"] and any("hidden name" in x for x in r)
    assert not any(PW.MARKERS["counterpart_b"] in x for x in r)               # a reason never repeats the value
    conn.execute("DELETE FROM highlights WHERE draft IS NULL")
    highlight(conn, PW.GOAL_ID, "Shared beds with " + PW.B.lower() + " folk", draft=None)
    assert any("hidden name" in x for x in _refused(SP.bundle(conn, pcfg, TODAY)))


def _shipped_writing(conn, pcfg, world) -> dict:
    """A copy of the config whose kind `writing` is the SHIPPED entry (key and name Factotum's own), with the grown A tasks
    tagged `writing`, so the kind clears its floors and is shown by that name."""
    cfg = PW.set_public(pcfg, PW.A, "detail")
    cfg["taxonomy"]["task_types"] = [dict(t, name="Writing") if t["key"] == "writing" else t for t in cfg["taxonomy"]["task_types"]]
    res = batches.apply(conn, [{"op": "tag", "task_id": t, "fields": {"lists": {"type": ["writing"]}}} for t in world["_grown"]["a"]],
                        "tagging", cause={"versions": {"type": "d" * 12}}, tag_keys=tag_keys())
    assert not res["skipped"], res["skipped"]
    conn.commit()
    return cfg


def test_a_project_named_like_a_kind_still_builds(conn, pcfg, world):
    """An aggregate project whose internal name equals a shown SHIPPED kind's public name builds (Factotum's own word reveals
    nothing); the same words inside a highlight are refused. Moved on purpose in the fix pass (item 1, the lead's ruling): it
    used tags_world's configured kind "Building things", which a name slot now refuses (`test_a_name_slot_holding_a_hidden_name_refuses`)."""
    cfg = _shipped_writing(conn, pcfg, world)
    name = "Writing"
    assert next(t["name"] for t in _shipped_types() if t["key"] == "writing") == name
    cfg["taxonomy"]["projects"].append({"name": name, "public": "aggregate"})
    assert name in SP.forbidden(conn, cfg)
    b = SP.bundle(conn, cfg, TODAY)
    assert not b.reasons, b.reasons
    assert name in json.loads(b.files["stats.json"])["names"].values() and name in b.files["index.html"].decode()
    highlight(conn, PW.GOAL_ID, f"Raised beds: {name} all week", draft=None)
    assert any("hidden name" in x for x in _refused(SP.bundle(conn, cfg, TODAY)))


def _shipped_types():
    from factotum import tags
    return tags.TASK_TYPES


class _Count(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags, self.text = [], {}
        self._at = None

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self._at = tag

    def handle_endtag(self, tag):
        self._at = None

    def handle_data(self, data):
        self.text.setdefault(self._at, []).append(data)


def test_hostile_labels_are_escaped_in_every_context(conn, pcfg, world):
    """A title `</title><style>`, a public name with `"` and `<b>`, a highlight with `&`: drawn as text, the HTML parses with
    one title and one style, the JSON round-trips them."""
    title = '</title><style>body{x:1}</style><script>'
    label = 'Lab "Q" <b>bold</b>'
    cfg = PW.set_public(pcfg, PW.A, "detail", public_name=label, public_slug="garden-lab")
    cfg["stats"]["public"]["title"] = title
    conn.execute("DELETE FROM highlights")
    highlight(conn, PW.GOAL_ID, "Beds & paths <i>done</i>", draft=None)
    b = SP.bundle(conn, cfg, TODAY)
    assert not b.reasons, b.reasons
    for name in ("index.html", "card.html"):
        raw = b.files[name].decode()
        assert "</title><style>body" not in raw and "<script" not in raw and "<b>bold" not in raw and "<i>" not in raw
        p = _Count()
        p.feed(raw)
        assert p.tags.count("title") == 1 and p.tags.count("style") == 1 and "script" not in p.tags and "b" in p.tags
        assert "".join(p.text["title"]) == title
    page = b.files["index.html"].decode()
    assert html.escape(label, quote=True) in page and html.escape("Beds & paths <i>done</i>") in page
    data = json.loads(b.files["stats.json"])
    assert data["title"] == title and data["named"]["garden-lab"]["label"] == label
    assert "Beds & paths <i>done</i>" in json.dumps(data, ensure_ascii=False)


def _tree(b):
    return json.loads(b.files["stats.json"])


def test_floors_rounding_and_gates(conn, pcfg, cfg):
    """Each floor counts named and unnamed work alike; counts and percentages to the nearest 5, "under 5" below; no hours; the
    effort share absent until every size used has five answers; a model-read signal absent before a check, below 80 % or
    under 5 positives; "Delivered" only after `deliverable` passed; "Captured by hand" and "Someone was waiting" never."""
    assert [SP._count(n) for n in (0, 4, 5, 7, 8, 12, 13, 27)] == [SP.UNDER] * 2 + [5, 5, 10, 10, 15, 25]
    assert (SP._pct(1, 3), SP._pct(2, 3), SP._pct(0, 9), SP._pct(1, 0)) == (35, 65, 0, None)
    PW.build(conn, pcfg)
    t = _tree(SP.bundle(conn, pcfg, TODAY))["periods"]["all"]
    assert not t["kinds"]["shown"] and not t["effort"]["shown"] and not t["skills"]["shown"]
    grow(conn, pcfg, n_a=20, n_b=25, answers=False)                         # 11 + 45 tagged: kinds counts B's 25 too
    b = SP.bundle(conn, pcfg, TODAY)
    t = _tree(b)["periods"]["all"]
    assert t["kinds"]["shown"] and t["kinds"]["base"] == 55
    assert all(isinstance(r["share"], int) and r["share"] % 5 == 0 for r in t["kinds"]["rows"])
    assert "kinds_floor" not in b.withheld and "effort_answers" in b.withheld and not t["effort"]["shown"]
    skills = {_tree(b)["names"][r["key"]]: r for r in t["skills"]["rows"]}
    assert skills[PW.B_SKILL_PUBLIC]["band"] == "b20" and skills[PW.B_SKILL_PUBLIC]["unnamed"]
    assert skills["Python"]["band"] == "b20" and not skills["Python"]["unnamed"]
    assert set(skills) == {PW.B_SKILL_PUBLIC, "Python"}                      # sql and the others under 5 tasks
    sig = {r["key"]: r for r in t["signals"]["rows"]}
    assert t["signals"]["wait"] and "signals_unchecked" in b.withheld
    assert not any(k.startswith("g") for k in sig) and "c_delivered" not in sig
    assert "c_by_hand" not in sig and "c_waiting" not in sig
    for pos in ([3, 5], [4, 4]):                                             # 60 %; 100 % on 4 positives
        conn.execute("DELETE FROM tag_checks")
        check_row(conn, {"decided": pos, "deliverable": pos})
        t = _tree(SP.bundle(conn, pcfg, TODAY))["periods"]["all"]
        assert not any(k.startswith("g") for k in {r["key"] for r in t["signals"]["rows"]}) and t["signals"]["wait"]
    conn.execute("DELETE FROM tag_checks")
    check_row(conn, {"decided": [4, 5]})                                     # 80 % on 5: decided passes, deliverable not
    b = SP.bundle(conn, pcfg, TODAY)
    tree = _tree(b)
    sig = {r["key"]: r for r in tree["periods"]["all"]["signals"]["rows"]}
    assert "g1" in sig and tree["names"]["g1"] == "Made a decision" and sig["g1"]["tasks"] == 25 and sig["g1"]["unnamed"]
    assert "c_delivered" not in sig and tree["periods"]["all"]["signals"]["wait"]
    conn.execute("DELETE FROM tag_checks")
    check_row(conn, {"decided": [5, 5], "deliverable": [5, 5], "led_others": [5, 5]})     # every model-read signal checked
    b = SP.bundle(conn, pcfg, TODAY)
    sig = {r["key"]: r for r in _tree(b)["periods"]["all"]["signals"]["rows"]}
    assert sig["c_delivered"]["tasks"] == 20 and not _tree(b)["periods"]["all"]["signals"]["wait"]
    page = b.files["index.html"].decode()
    assert "Captured by hand" not in page and "Someone was waiting" not in page
    for name, data in b.files.items():
        assert "hour" not in data.decode().lower(), name
    grow(conn, pcfg, n_a=15, n_b=0, answers=True)                            # five answers for each of XS, S and M
    b = SP.bundle(conn, pcfg, TODAY)
    e = _tree(b)["periods"]["all"]["effort"]
    assert e["shown"] and "effort_answers" not in b.withheld
    assert {r["key"] for r in e["rows"]} == {PW.SLUG, V.OTHER} and e["rows"][-1]["key"] == V.OTHER
    assert all(r["share"] % 5 == 0 for r in e["rows"])
    page = b.files["index.html"].decode()
    assert SP.WORDS["other_work"] in page and html.escape("of the author's own answers") in page and "hour" not in page.lower()


def test_the_three_fixed_lines_are_on_every_build(conn, pcfg):
    """With and without an aggregate project, the three lines of §16.7 are in the method fold; the second names a switched-off
    panel, else "none"."""
    PW.build(conn, pcfg)
    lines = (SP.WORDS["left_out_projects"], SP.WORDS["may_include"])
    for cfg, sections in ((pcfg, "none"), (PW.set_public(pcfg, PW.B, "none"), "none")):
        page = SP.bundle(conn, cfg, TODAY).files["index.html"].decode()
        assert all(html.escape(x) in page for x in lines)
        assert html.escape(SP.WORDS["left_out_sections"].format(sections=sections)) in page
    off = PW.set_public(pcfg, PW.B, "none")
    off["stats"]["public"]["panels"] = dict(V.PANEL_SWITCHES, skills=False, signals=False)
    page = SP.bundle(conn, off, TODAY).files["index.html"].decode()
    assert html.escape(SP.WORDS["left_out_sections"].format(sections="Skills, Signals")) in page
    assert all(html.escape(x) in page for x in lines)


def test_detail_without_a_public_name_refuses_the_build(conn, pcfg):
    PW.build(conn, pcfg)
    cfg = PW.set_public(pcfg, PW.A, "detail", public_name=None)
    b = SP.bundle(conn, cfg, TODAY)
    assert b.files == {} and b.reasons == V.problems(cfg, "public")
    assert V.WORDS["no_name"].format(project=PW.A) in b.reasons


# ---- fix round 1 -------------------------------------------------------------------------------------------------------------------

def _with(pcfg, *, title=None, intro=None, description=None):
    cfg = PW.set_public(pcfg, PW.A, "detail", **({"public_description": description} if description else {}))
    if title:
        cfg["stats"]["public"]["title"] = title
    if intro:
        cfg["stats"]["public"]["intro"] = intro
    return cfg


def _hidden_refused(conn, cfg, slot: str, word: str):
    r = _refused(SP.bundle(conn, cfg, TODAY))
    assert r[0] == SP.WORDS["walk_failed"] and (not slot or any(x.endswith(f"a hidden name in {slot}") for x in r)), r
    assert not any(word.casefold() in x.casefold() for x in r), r                # never the word itself
    return r


def test_a_description_is_searched_whole(conn, pcfg):
    """A detail project's description is his prose: searched for hidden names whole, never cut out as a name slot."""
    PW.build(conn, pcfg)
    _hidden_refused(conn, _with(pcfg, description="Raised beds kept with Project B"), "the description of garden-lab", PW.B)
    b = SP.bundle(conn, _with(pcfg, description="Raised beds kept with care"), TODAY)
    assert not b.reasons and "Raised beds kept with care" in b.files["index.html"].decode()


def test_a_hidden_projects_own_public_words_are_hidden(conn, pcfg):
    """B (aggregate) has a configured public name, "Shadow Name": it is forbidden like its internal name, in a title, an
    intro, a description and a highlight; and its public_slug and resume_name too."""
    PW.build(conn, pcfg)
    shadow = PW.MARKERS["b_public_name"]
    cfg = PW.set_public(pcfg, PW.B, "aggregate", public_slug="shade-bench", resume_name="Bench of shade")
    assert {shadow, "shade-bench", "Bench of shade"} <= set(SP.forbidden(conn, cfg))
    assert PW.MARKERS["b_description"] not in SP.forbidden(conn, cfg)          # prose, not a name
    _hidden_refused(conn, _with(cfg, title=f"Work beside {shadow}"), "the title", shadow)
    _hidden_refused(conn, _with(cfg, intro=f"Some of it for {shadow}."), "the intro", shadow)
    _hidden_refused(conn, _with(cfg, description=f"Beds near the {shadow} bench"), "the description of garden-lab", shadow)
    _hidden_refused(conn, _with(cfg, intro="The shade-bench crew helped."), "the intro", "shade-bench")
    highlight(conn, PW.GOAL_ID, f"Beds shared with {shadow} crew", draft=None)
    r = _hidden_refused(conn, cfg, "", shadow)
    assert any(re.search(r"a hidden name in a highlight of garden-lab m\d+$", x) for x in r), r


def test_the_name_search_is_normalised(conn, pcfg):
    """A hidden name split by a line break, two spaces, a no-break space, a soft hyphen or a zero-width character is still
    found; a clean intro with a line break builds."""
    PW.build(conn, pcfg)
    for intro in ("Project\nB", "Project  B", "Project B", "Pro­ject B", "Pro​ject B", "Project‍ B",
                  "PROJECT b", "Project B's beds", "Project B-led"):
        _hidden_refused(conn, _with(pcfg, intro=intro), "the intro", PW.B)
    b = SP.bundle(conn, _with(pcfg, intro="Raised beds\nand their paths"), TODAY)
    assert not b.reasons, b.reasons


def test_an_alias_equal_to_its_own_label_is_not_hidden(conn, pcfg):
    """A detail project's alias that is its own public label (normalised) is not forbidden; a hidden project's alias is."""
    PW.build(conn, pcfg)
    cfg = PW.set_public(pcfg, PW.A, "detail", heard_as=["garden lab", "the plots"])
    got = SP.forbidden(conn, cfg)
    assert "garden lab" not in got and "the plots" in got and PW.MARKERS["b_alias"] in got
    highlight(conn, PW.GOAL_ID, "Garden Lab beds finished", draft=None)
    b = SP.bundle(conn, cfg, TODAY)
    assert not b.reasons, b.reasons


# ---- the fix pass (2026-11-27) ------------------------------------------------------------------------------------------------------

def _skill_named(cfg, public_name) -> dict:
    c = copy.deepcopy(cfg)
    c["taxonomy"]["skills"] = [dict(s, public_name=public_name) if s["key"] == PW.B_SKILL else s for s in c["taxonomy"]["skills"]]
    return c


def _slot_refused(conn, cfg, slot: str, name: str, hidden_word: str):
    """Refused with the slot's fixed sentence, no file, the label in `conflicts`, and no reason holding the hidden word."""
    b = SP.bundle(conn, cfg, TODAY)
    assert b.files == {} and b.reasons and b.reasons[0] == SP.WORDS["walk_failed"], b.reasons
    assert SP.WORDS["project_hidden" if slot == "project" else "name_hidden"] in b.reasons, b.reasons
    assert {"slot": slot, "name": name} in b.conflicts, b.conflicts
    assert all(set(c) == {"slot", "name"} and c["slot"] in ("kind", "skill", "signal", "project") for c in b.conflicts)
    assert not any(hidden_word.casefold() in r.casefold() for r in b.reasons), b.reasons
    return b


def test_a_name_slot_holding_a_hidden_name_refuses(conn, pcfg, world):
    """ADVERSARIAL (item 1). Each name slot is searched whole: a skill's public name holding Project B (aggregate) or its own
    name with words around it, a skill or a configured kind named exactly like an aggregate project, a detail project's public
    name holding a none project's alias or a counterpart: each refuses the build with its slot's sentence and the label in
    `conflicts`, and no file."""
    base = PW.set_public(pcfg, PW.A, "detail")
    for label in ("Soil work for Project B", f"Research notes for {PW.B}"):
        _slot_refused(conn, _skill_named(base, label), "skill", label, PW.B)
    py = copy.deepcopy(base)
    py["taxonomy"]["projects"].append({"name": "Python", "public": "aggregate"})
    _slot_refused(conn, py, "skill", "Python", "Python")
    kind = next(t["name"] for t in TW.TYPES if t["key"] == "building")          # tags_world's configured "Building things"
    kc = copy.deepcopy(base)
    kc["taxonomy"]["projects"].append({"name": kind, "public": "aggregate"})
    _slot_refused(conn, kc, "kind", kind, kind)
    for label, word in ((f"{PW.LABEL_A} and {PW.MARKERS['c_alias']}", PW.MARKERS["c_alias"]),
                        (f"{PW.LABEL_A} with {PW.MARKERS['counterpart_b']}", PW.MARKERS["counterpart_b"])):
        b = _slot_refused(conn, PW.set_public(pcfg, PW.A, "detail", public_name=label), "project", label, word)
        assert b.conflicts == [{"slot": "project", "name": label}]
    assert SP.bundle(conn, base, TODAY).conflicts == [] and not SP.bundle(conn, base, TODAY).reasons


def test_only_factotums_own_list_names_are_shipped(conn, pcfg, world):
    """A shipped name is a default's key AND its name, not accepted, shown by no other entry: a renamed default, a configured
    entry, an accepted one and every skill are not; and a shipped name is never refused, equal to a hidden name or holding one."""
    E = TG.Entry
    got = SP.shipped_names({"type": [E("writing", "Writing", ""), E("research", "Inquiry", ""), E("analysis", "Analysis", "", added=True),
                                     E("design", "Design", "", public_name="Look and feel"), E("study", "Studying", "", public_name="Study"),
                                     E("mine", "Planning and strategy", ""), E("planning", "Planning and strategy", "")],
                            "skill": [E("python", "Python", "")], "signal": [E("decided", "Made a decision", "")]})
    assert got == {"type": frozenset({"Writing", "Study"}), "skill": frozenset(), "signal": frozenset({"Made a decision"})}
    assert SP.name_conflicts([("kind", "Writing", True)], ["writing"]) == []
    assert SP.name_conflicts([("kind", "Writing", False)], ["writing"]) == [{"slot": "kind", "name": "Writing"}]
    assert SP.name_conflicts([("kind", "Meeting follow-up", True)], ["Meeting"]) == []                # Factotum's own words
    assert SP.name_conflicts([("kind", "Meeting follow-up", False)], ["Meeting"]) == [{"slot": "kind", "name": "Meeting follow-up"}]


def test_a_check_on_hidden_tasks_opens_no_gate(conn, pcfg):
    """Item 5: the signals' gate reads the newest check's answers on KEPT tasks only. A check whose only positives for
    `decided` sit on Project C's (none) tasks leaves its signals waiting; the same answers on B's (aggregate) tasks open it."""
    ids = PW.build(conn, pcfg)
    made = grow(conn, pcfg)
    cs = [r[0] for r in conn.execute("SELECT id FROM tasks WHERE project = ? ORDER BY id", (PW.C,))]
    c_more = W._act(conn, pcfg, [{"op": "create", "fields": {"name": f"Grown c task {i}", "project": PW.C, "effort": "S"}}
                                 for i in range(6)], "ui", GROWN_DAY, hh=9)["created"]
    detail = json.dumps({"signal": {"was": ["decided"], "now": ["decided"]}})

    def check_on(task_ids):
        conn.execute("DELETE FROM tag_checks")
        conn.execute("DELETE FROM task_answers WHERE kind = 'tag'")
        bid = conn.execute("INSERT INTO batches (created_at, applied_at, source, cause_json) VALUES (?, ?, 'ui', '{\"kind\": \"check\"}')",
                           (W.at(GROWN_DAY, 13), W.at(GROWN_DAY, 13))).lastrowid
        conn.executemany("INSERT INTO task_answers (task_id, kind, answer, detail_json, how, at, batch_id) VALUES (?, 'tag', 'right', ?, 'check', ?, ?)",
                         [(t, detail, W.at(GROWN_DAY, 13), bid) for t in task_ids])
        conn.execute("INSERT INTO tag_checks (at, n, versions_json, type_right, skills_json, signals_json, type_asked, batch_id) "
                     "VALUES (?, ?, '{}', 0, '{}', ?, 0, ?)", (W.at(GROWN_DAY, 13), len(task_ids), json.dumps({"decided": [len(task_ids), len(task_ids)]}), bid))
        conn.commit()
        tree = _tree(SP.bundle(conn, pcfg, TODAY))
        return tree["periods"]["all"]["signals"], tree["names"]

    hidden = (cs + list(c_more))[:6]
    sig, names = check_on(hidden)
    assert SP.inputs(conn, pcfg, TODAY)["check"]["signals"] == {} and sig["wait"]
    assert "Made a decision" not in names.values()
    sig, names = check_on(made["b"][:6])
    assert SP.inputs(conn, pcfg, TODAY)["check"]["signals"] == {"decided": [6, 6]} and "Made a decision" in names.values()


def test_at_a_glance_says_the_label_first(conn, pcfg):
    """Item 8: a class under its floor reads "Outside deadlines (coursework): Not enough records yet.", the label first, in
    fixed words only."""
    PW.build(conn, pcfg)
    page = SP.bundle(conn, pcfg, TODAY).files["index.html"].decode()
    glance = page[page.index('class="panel glance"'):page.index("</section>", page.index('class="panel glance"'))]
    assert html.escape("Outside deadlines (coursework): Not enough records yet.") in glance
    assert html.escape("The author's own commitments: Not enough records yet.") in glance
    assert "Not enough records yet. <span" not in glance
