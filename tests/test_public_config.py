"""Task stats stage 2, Task 1: visibility read from the config file (factotum/visibility.py), its fail-closed problems, the
file-only keys of the public page, and the nightly snapshot's config view keeping paths and the title out. Made-up names."""
import copy
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import public_world as PW
from factotum import config as C, stats_snapshot, visibility as V

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "factotum.fixture.yaml"
BASE = "889b7bb"


def cfg_with(*projects) -> dict:
    return {"taxonomy": {"projects": [dict(p) for p in projects]}}


def test_visibility_reads_both_audiences_and_absent_is_none():
    cfg = cfg_with({"name": "Alpha", "public": "detail", "public_name": "Garden Lab", "public_description": "Raised beds",
                    "resume": "aggregate"},
                   {"name": "Beta", "resume": "detail", "resume_name": "Bee Work", "resume_description": "Hives"},
                   {"name": "Gamma", "public": "aggregate", "public_name": "Never Shown"},
                   {"name": "Delta"},
                   {"name": "Eps", "public": "detail", "public_name": "Eps Public", "public_slug": "eps", "resume": "detail"})
    pub = V.of(cfg, "public")
    assert pub["Alpha"] == V.Shown("Alpha", "detail", "Garden Lab", "Raised beds", "garden-lab")
    assert pub["Beta"] == V.Shown("Beta", "none", None, None, None)                       # absent: none
    assert pub["Gamma"] == V.Shown("Gamma", "aggregate", None, None, None)                 # never named
    assert pub["Delta"].setting == "none" and pub["Eps"].slug == "eps"
    res = V.of(cfg, "resume")
    assert res["Alpha"].setting == "aggregate" and res["Gamma"].setting == "none"         # public implies nothing for the resume
    assert res["Beta"] == V.Shown("Beta", "detail", "Bee Work", "Hives", "bee-work")
    assert res["Eps"] == V.Shown("Eps", "detail", "Eps Public", None, "eps")              # resume_name absent: public_name
    assert V.setting(cfg, "public", None) == "none" and V.setting(cfg, "public", "No Longer Listed") == "none"
    assert V.setting(cfg, "public", "Gamma") == "aggregate"
    assert (V.public_key(cfg, "public", "Alpha"), V.public_key(cfg, "public", "Gamma"), V.public_key(cfg, "public", "Delta")) \
        == ("garden-lab", V.OTHER, None)
    assert V.of({}, "public") == {} and V.of(cfg_with({"name": "Typo", "public": "detial"}), "public")["Typo"].setting == "none"
    assert V.slugify("  Garden  Lab! ") == "garden-lab" and V.slugify("Ä-b") == "b" and V.slugify(None) == ""
    assert V.slugify("x" * 39 + " yz") == "x" * 39 and len(V.slugify("a" * 80)) == 40
    with pytest.raises(ValueError):
        V.of(cfg, "everyone")


def test_each_problem_refuses():
    """ADVERSARIAL. Each reason is said, verbatim, and each makes the build refuse; a bad setting reads `none` everywhere
    else, and a detail project whose slug cannot be used is never named by it."""
    cases = [
        ({"name": "Alpha", "public": "detail"}, "Alpha is set to detail and has no public name."),
        ({"name": "Beta", "public": "detial"}, "Beta has public: detial; use detail, aggregate or none."),
        ({"name": "Beta", "public": False}, "Beta has public: False; use detail, aggregate or none."),
        ({"name": "Gamma", "public": "detail", "public_name": "Gamma", "public_slug": "other"}, "Gamma's public slug other cannot be used."),
        ({"name": "Delta", "public": "detail", "public_name": "Delta", "public_slug": "Bad Slug"},
         "Delta's public slug Bad Slug cannot be used."),
        ({"name": "Eta", "public": "detail", "public_name": "E" * 201}, "Eta's public name is over 200 characters."),
        ({"name": "Theta", "public": "detail", "public_name": "Theta", "public_description": "one\ntwo"},
         "Theta's public description holds a line break."),
        ({"name": "Kappa", "public": "detail", "public_name": "!!! ???"},                 # fix round 1: no empty gap
         "Kappa's public name has no letter or digit a slug can use; give it a public_slug."),
    ]
    for project, sentence in cases:
        assert V.problems(cfg_with(project), "public") == [sentence], project
    same = cfg_with({"name": "Eps", "public": "detail", "public_name": "Same Name"},
                    {"name": "Zeta", "public": "detail", "public_name": "same  name"})
    assert V.problems(same, "public") == ["Eps and Zeta have the same public slug."]
    assert V.problems(cfg_with({"name": "Beta", "resume": "x"}), "resume") == ["Beta has resume: x; use detail, aggregate or none."]
    # task stats 3 moved this one line on purpose (design §11.1 line 2117, the plan's "Found in the spec" 6): the resume's own words
    assert V.problems(cfg_with({"name": "Iota", "resume": "detail"}), "resume") == \
        ["Iota is set to resume: detail and has neither a resume_name nor a public_name."]
    reserved = cfg_with({"name": "Gamma", "public": "detail", "public_name": "Gamma", "public_slug": "other"})
    assert V.public_key(reserved, "public", "Gamma") == V.OTHER                          # fail closed: counted, never named
    assert V.problems(cfg_with({"name": "Ok", "public": "detail", "public_name": "Ok"}, {"name": "No"}), "public") == []
    assert V.problems(PW.public_cfg(C.load(FIXTURE)), "public") == []
    for s in V.WORDS.values():
        assert not any(w in s.lower() for w in ("worked", "logged", "spent", "blocked", "dependency"))


def test_the_file_only_keys_are_equal_in_code_and_the_three_files():
    want = {"stats.public.lang": V.LANG, "stats.public.indexable": V.INDEXABLE, "stats.public.panels": V.PANEL_SWITCHES,
            "stats.publish.theme": V.THEME}
    assert want == {"stats.public.lang": "en", "stats.public.indexable": False,
                    "stats.public.panels": {n: True for n in ("glance", "effort", "kinds", "skills", "follow_through", "goals",
                                                              "signals", "months", "projects")},
                    "stats.publish.theme": V.THEME}
    example = C.ROOT / "config" / ("factotum." + "example.yaml")
    for f in (example, C.ROOT / "config" / "factotum.starter.yaml", FIXTURE):
        cfg = yaml.safe_load(f.read_text(encoding="utf-8"))
        for k, v in want.items():
            assert C.get(cfg, k, "MISSING") == v, (f.name, k)
        for k in ("stats.public.title", "stats.public.intro", "stats.publish.folder", "stats.publish.repo", "stats.publish.label",
                  "stats.publish.site_url"):
            assert C.get(cfg, k, "MISSING") == "MISSING", (f.name, k)                    # absent: off
        assert not any(isinstance(p, dict) and ("public" in p or "resume" in p) for p in C.get(cfg, "taxonomy.projects", []))
    text = example.read_text(encoding="utf-8")
    for line in ("# title:", "# intro:", "# folder:", "# repo:", "# label:", "# site_url:", "# public: detail", "# public_name:",
                 "# public_description:", "# public_slug:", "# resume:", "# resume_name:", "# resume_description:",
                 "absent = none: not counted anywhere", "aggregate: counted, never named",
                 "detail needs a public_name: the internal name is never shown"):
        assert line in text, line


def _config_view_before():
    """factotum/stats_snapshot.py's config_view as stage 2 found it (BASE)."""
    src = subprocess.run(["git", "show", f"{BASE}:factotum/stats_snapshot.py"], cwd=ROOT, capture_output=True, text=True,
                         check=True).stdout
    name = "factotum._stats_snapshot_before_stage2"
    spec = importlib.util.spec_from_loader(name, loader=None)
    mod = importlib.util.module_from_spec(spec)
    mod.__package__ = "factotum"
    sys.modules[name] = mod
    exec(compile(src, "stats_snapshot_before_stage2.py", "exec"), mod.__dict__)
    return mod.config_view


def test_the_nightly_config_view_holds_no_path(cfg):
    """`stats_days.config_json` never holds the publish folder, the repository, the site's address, the label or the
    page's title and intro (stats.md: no path or URL in the nightly row); a config without them gives the view as before."""
    c = copy.deepcopy(cfg)
    c["stats"]["publish"].update(folder="/x/zq-folder/y", repo="/x/zq-repo", label="zq label", site_url="https://zq-site.invalid/w")
    c["stats"]["public"].update(title="Zq Title Words", intro="Zq intro words")
    view = json.dumps(stats_snapshot.config_view(c))
    for s in ("zq-folder", "zq-repo", "zq label", "zq-site", "Zq Title", "Zq intro", "theme", "publish"):
        assert s not in view, s
    assert stats_snapshot.config_view(c)["stats"]["public"] == {"lang": "en", "indexable": False, "panels": V.PANEL_SWITCHES}
    before = _config_view_before()
    plain = copy.deepcopy(cfg)
    for k in ("public", "publish"):
        plain["stats"].pop(k)
    assert stats_snapshot.config_view(plain) == before(plain)                          # as before for a config without them
    assert stats_snapshot.config_view(cfg) == dict(before(cfg), stats={k: v for k, v in cfg["stats"].items() if k != "publish"})
