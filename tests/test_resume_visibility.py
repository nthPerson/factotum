"""Task stats stage 3, Task 1: what the resume hides, said in the resume's own words (`visibility.problems(cfg, "resume")`),
the resume's hidden list (`stats_public.forbidden(conn, cfg, "resume")`, stage 2's one rule read for the other audience), and
a resume approval answering to that list (ruling a2). Every name is made up."""
import importlib.util
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest

import public_world as PW
import resume_world as RW
import stats_world as W
from factotum import batches, config as C, highlights as H, stats_public as SP, visibility as V
from test_highlights import NOW, close, iso, make, on, row
from test_highlights import _runs_dir  # noqa: F401  (the autouse fixture: run folders under tmp_path)
from test_highlights_flags import _drafted

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "factotum.fixture.yaml"
BASE = "50b02ea"                                         # the commit stage 3 started from


def cfg_with(*projects) -> dict:
    return {"taxonomy": {"projects": list(projects)}}


def test_the_resume_problems_say_resume_words():
    """Each resume sentence verbatim (design §11.1 line 2117 for the first, the plan's for the rest), the public ones
    unchanged for the same lines read for the public page, and none says a forbidden word."""
    resume = [
        ({"name": "Iota", "resume": "detail"}, "Iota is set to resume: detail and has neither a resume_name nor a public_name."),
        ({"name": "Kappa", "resume": "detail", "resume_name": "!!! ???"},
         "Kappa's resume name has no letter or digit Factotum can use as a key; give it a public_slug."),
        ({"name": "Eta", "resume": "detail", "resume_name": "E" * 201}, "Eta's resume name is over 200 characters."),
        ({"name": "Theta", "resume": "detail", "resume_name": "Theta", "resume_description": "one\ntwo"},
         "Theta's resume description holds a line break."),
        ({"name": "Mu", "resume": "detail", "public_name": "Mu", "public_description": "D" * 201},     # the fallback is held too
         "Mu's resume description is over 200 characters."),
        ({"name": "Beta", "resume": "detial"}, "Beta has resume: detial; use detail, aggregate or none."),
        ({"name": "Gamma", "resume": "detail", "resume_name": "Gamma", "public_slug": "other"}, "Gamma's public slug other cannot be used."),
        ({"name": "Omega", "resume": "detail", "resume_name": "Stats"},                              # fix round 1: a key he never set
         "Omega's resume name gives the key stats, which cannot be used; give it a public_slug."),
    ]
    for project, sentence in resume:
        assert V.problems(cfg_with(project), "resume") == [sentence], project
    same = cfg_with({"name": "Eps", "resume": "detail", "resume_name": "Same Name"},
                    {"name": "Zeta", "resume": "detail", "public_name": "same  name"})          # a resume name and a fallback
    assert V.problems(same, "resume") == ["Eps and Zeta have resume names that read the same; give one of them a public_slug."]
    assert V.problems(cfg_with({"name": "Nu", "resume": "detail", "public_name": "Nu Label"}), "resume") == []   # public_name: a label
    public = [
        ({"name": "Iota", "public": "detail"}, "Iota is set to detail and has no public name."),
        ({"name": "Kappa", "public": "detail", "public_name": "!!! ???"},
         "Kappa's public name has no letter or digit a slug can use; give it a public_slug."),
        ({"name": "Eta", "public": "detail", "public_name": "E" * 201}, "Eta's public name is over 200 characters."),
        ({"name": "Theta", "public": "detail", "public_name": "Theta", "public_description": "one\ntwo"},
         "Theta's public description holds a line break."),
        ({"name": "Omega", "public": "detail", "public_name": "Stats"}, "Omega's public slug stats cannot be used."),
    ]
    for project, sentence in public:
        assert V.problems(cfg_with(project), "public") == [sentence], project
    same = cfg_with({"name": "Eps", "public": "detail", "public_name": "Same Name"},
                    {"name": "Zeta", "public": "detail", "public_name": "same  name"})
    assert V.problems(same, "public") == ["Eps and Zeta have the same public slug."]
    assert V.problems(RW.resume_cfg(C.load(FIXTURE)), "resume") == []
    for s in list(V.WORDS.values()) + list(V.WHAT_RESUME.values()):
        assert not any(w in s.lower() for w in ("worked", "logged", "spent", "blocked", "dependency", "weekend", "verified"))


def _forbidden_before():
    """factotum/stats_public.py as stage 3 found it (BASE), loaded beside today's."""
    src = subprocess.run(["git", "show", f"{BASE}:factotum/stats_public.py"], cwd=ROOT, capture_output=True, text=True,
                         check=True).stdout
    name = "factotum._stats_public_before_stage3"
    spec = importlib.util.spec_from_loader(name, loader=None)
    mod = importlib.util.module_from_spec(spec)
    mod.__package__ = "factotum"
    sys.modules[name] = mod
    exec(compile(src, "stats_public_before_stage3.py", "exec"), mod.__dict__)
    return mod.forbidden


def test_forbidden_for_the_resume(conn, cfg):
    """ADVERSARIAL. The resume's hidden list is stage 2's rule read for the resume: every word that could name a project that
    is not resume-`detail` is in it (D's internal name, public name and public slug, the case the public page never had; B's
    internal, public and resume names and alias; C's names; a project only on a task; an aggregate project with a resume_name
    alone; every counterpart and waiting-on), and nothing that would refuse a resume-`detail` project's own label (A's resume
    name and description, its alias equal to its label once normalised; a project named by its public_name alone). The public
    list is byte for byte the base commit's, called with and without the argument."""
    rcfg = RW.resume_cfg(cfg)
    rcfg = RW.set_resume(rcfg, PW.A, "detail", heard_as=["seed  ledger", "zqmark a codename"])
    rcfg["taxonomy"]["projects"] += [
        {"name": "Project E", "resume": "aggregate", "resume_name": "zqmark E resume name"},           # a resume_name alone
        {"name": "Project F", "resume": "detail", "public_name": "Fern Room", "public": "none"},        # public none, resume by public_name
        {"name": "Project G", "resume": "detail", "resume_name": "Grove Notes"}]                        # a resume_name alone, named
    RW.build(conn, rcfg)
    W._act(conn, rcfg, [{"op": "create", "fields": {"name": "Made-up orphan row", "project": "Made-up Orphan Project"}}], "ui", "2026-11-19")
    assert V.problems(rcfg, "resume") == [] and V.public_key(rcfg, "resume", "Project G") == "grove-notes"
    hidden = SP.forbidden(conn, rcfg, "resume")
    must = [RW.D, RW.D_PUBLIC_NAME, RW.D_SLUG, PW.B, PW.MARKERS["b_public_name"], RW.B_RESUME_NAME, PW.MARKERS["b_alias"],
            PW.C, PW.MARKERS["c_public_name"], PW.MARKERS["c_alias"], "zqmark a codename", "zqmark E resume name", "Project E",
            "Made-up Orphan Project", RW.D_COUNTERPART, PW.MARKERS["counterpart_b"], PW.MARKERS["counterpart_c"],
            PW.MARKERS["waiting_a"], PW.MARKERS["waiting_b"]]
    for word in must:
        assert word in hidden, word
    for word in (RW.LABEL_A, RW.DESC_A, "seed  ledger", "Fern Room", "Grove Notes", "Project F", "Project G"):
        assert word not in hidden, word
    for text in (f"Kept the {RW.LABEL_A} going.", "Wrote up the Fern Room.", "Wrote the Grove Notes."):
        assert not SP.hidden_in(text, hidden), text                                     # a detail label passes the walk
    for text in ("Shared it with Night Shelf.", "Shared it with the night-shelf team.", "Helped zqmark E resume name."):
        assert SP.hidden_in(text, hidden), text
    # each audience its own: D is named on the public page, F is hidden from it
    pub = SP.forbidden(conn, rcfg, "public")
    assert RW.D_PUBLIC_NAME not in pub and RW.D not in pub and "Fern Room" in pub and "Project F" in pub
    old = _forbidden_before()
    for c in (rcfg, PW.public_cfg(cfg)):
        assert old(conn, c) == SP.forbidden(conn, c) == SP.forbidden(conn, c, "public")
    with pytest.raises(ValueError):
        SP.forbidden(conn, rcfg, "everyone")
    # fix round 1: a slug the public page MADE from a public name (no public_slug set) is hidden from the resume too
    made = RW.set_resume(rcfg, RW.D, "aggregate", public_slug=None)
    made["taxonomy"]["projects"].append({"name": "Kappa Int", "public": "detail", "public_name": "Ember Wharf", "resume": "aggregate"})
    assert V.of(made, "public")[RW.D].slug == RW.D_SLUG and V.of(made, "public")["Kappa Int"].slug == "ember-wharf"
    hidden = SP.forbidden(conn, made, "resume")
    assert RW.D_SLUG in hidden and "ember-wharf" in hidden
    for text in ("Wrote the notes at example.org/ember-wharf", "See example.org/night-shelf for the notes."):
        assert SP.hidden_in(text, hidden), text
    assert "ember-wharf" not in SP.forbidden(conn, made, "public") and old(conn, made) == SP.forbidden(conn, made, "public")


@pytest.fixture
def hworld(conn, cfg):
    c = on(RW.resume_cfg(cfg))
    g = make(conn, c, "Spring beds goal")
    s = make(conn, c, "Rebuild the north raised bed")
    batches.apply(conn, [{"op": "link", "task_id": s, "fields": {"kind": "part_of", "other": g}}], "ui", today=W.TODAY)
    close(conn, c, s)
    close(conn, c, g, iso(NOW - timedelta(hours=1)))
    make(conn, c, "Shelve the night samples", RW.D)
    conn.commit()
    return c, g


def test_a_resume_approval_answers_to_the_resume_walk(conn, hworld):
    """Ruling a2: an approval naming the resume answers 409 `hidden` when the resume's walk would refuse the text, every flag
    ticked, as a public one does for the public list. D's public name is named on the public page and hidden from the
    resume: for the public page alone it is taken; for the resume, alone or with the public page, it is refused. A's own
    resume label passes for the resume."""
    cfg, g = hworld
    r = _drafted(conn, cfg, g)
    text = f"Shared the beds with {RW.D_PUBLIC_NAME}."

    def ticks(aud):
        return [f["word"] for f in H.flags(conn, cfg, text, g, aud=aud)]
    for aud in (["resume"], ["public", "resume"]):
        with pytest.raises(H.Refused) as e:
            H.approve(conn, cfg, r["id"], text=text, rev=r["rev"], ticked=ticks(aud), audiences=aud)
        # the fix pass (item 9) moved this pin on purpose: only the resume's list refuses D's public name, so the sentence
        # says the resume, alone or with the public page
        assert (e.value.status, e.value.why, str(e.value)) == (409, "hidden", H.WORDS["hidden_resume"]), aud
        conn.rollback()
        after = row(conn, g)
        assert (after["rev"], after["text"], after["public_at"], after["resume_at"]) == (r["rev"], None, None, None), aud
    out = H.approve(conn, cfg, r["id"], text=text, rev=r["rev"], ticked=ticks(["public"]), audiences=["public"])
    conn.commit()
    assert out["public_at"] and out["resume_at"] is None
    own = f"Kept the {RW.LABEL_A} beds going."
    fl = [f["word"] for f in H.flags(conn, cfg, own, g, aud=["resume"])]
    out = H.approve(conn, cfg, r["id"], text=own, rev=out["rev"], ticked=fl, audiences=["resume"])
    conn.commit()
    assert out["resume_at"] and out["public_at"] is None and row(conn, g)["text"] == own


def test_the_refusal_names_the_audience_whose_list_refused(conn, hworld):
    """Stage 3 fix pass, item 9: B's alias is hidden from both lists. Refused for the public page alone, the public page's
    sentence; for the resume alone, the resume's; for both, the public page's. The code is `hidden` every time."""
    cfg, g = hworld
    r = _drafted(conn, cfg, g)
    text = "Shared the beds with " + PW.MARKERS["b_alias"] + "."
    for aud, want in ((["public"], "hidden"), (["resume"], "hidden_resume"), (["public", "resume"], "hidden")):
        ticks = [f["word"] for f in H.flags(conn, cfg, text, g, aud=aud)]
        with pytest.raises(H.Refused) as e:
            H.approve(conn, cfg, r["id"], text=text, rev=r["rev"], ticked=ticks, audiences=aud)
        assert (e.value.status, e.value.why, str(e.value)) == (409, "hidden", H.WORDS[want]), aud
        conn.rollback()
    assert H.WORDS["hidden_resume"] == "That sentence holds a name that cannot go in the resume: edit it out."
