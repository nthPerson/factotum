"""Task stats 2, Task 3, ADVERSARIAL: each flag with its passing neighbour, and the flags hold AFTER the model: a stand-in that
writes a hidden name is flagged and cannot be approved unchanged, and an approved text holding one never reaches a bundle.
Every name is made up."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

import public_world as PW
from factotum import batches, highlights as H, stats_public as SP
from factotum.api import create_app
from test_highlights import NOW, Stand, close, goal, iso, make, ok, on, row, today
from test_highlights import _runs_dir  # noqa: F401  (the autouse fixture: run folders under tmp_path)


@pytest.fixture
def world(conn, cfg):
    c = on(PW.public_cfg(cfg))
    g = make(conn, c, "Spring beds goal")
    s = make(conn, c, "Rebuild the north raised bed")
    batches.apply(conn, [{"op": "link", "task_id": s, "fields": {"kind": "part_of", "other": g}}], "ui", today=today(c))
    close(conn, c, s)
    close(conn, c, g, iso(NOW - timedelta(hours=1)))
    make(conn, c, "Call Okonkwo about soil")
    make(conn, c, "Send Okonkwo the soil plan", PW.B)
    make(conn, c, "prep heron samples", PW.B)
    make(conn, c, "heron report draft", PW.B)
    make(conn, c, "Meet about the plots", PW.C, counterpart="Dana Whitcombe")
    conn.commit()
    return c, g


def found(conn, cfg, g, text, code):
    return [f["word"] for f in H.flags(conn, cfg, text, g) if f["code"] == code]


CASES = [
    # (text, code, word flagged, the passing neighbour)
    ("Okonkwo's beds were rebuilt.", "name_like", "Okonkwo", "Rebuilt the beds in good time."),         # a client opening it
    ("Finished the heron study.", "codename", "heron", "Finished the soil study."),                       # one project's word
    ("Managed to rebuild the north side.", "repeats", "rebuild the north", "Managed to rebuild a north side."),
    ("Wrote to me@example.org about it.", "address", "me@example.org", "Wrote about it."),
    ("Shared the plan at https://example.org/x today.", "address", "https://example.org/x", "Shared the plan today."),
    ("Put the plan on www.example.org today.", "address", "www.example.org", "Put the plan up today."),
    ("Put the plan on example.org today.", "address", "example.org", "Put the plan up today."),
    ("Counted 12345 samples.", "digits", "12345", "Counted 1234 samples."),
    ("Closed Task-12 early.", "task_number", "Task-12", "Closed the task early."),
    ("Shared results with Project B.", "project", "Project B", "Shared results with Garden Lab."),        # aggregate internal name
    ("Shared results with zqmark b alias.", "project", "zqmark b alias", "Shared results with Garden Lab."),  # its alias
    ("Shared results with Shadow Name.", "project", "Shadow Name", "Shared results with Garden Lab."),    # its public name
    ("Whitcombe approved the plan.", "person", "Whitcombe", "The plan was approved."),                   # a counterpart's surname
    ("Met Dana Whitcombe at last.", "person", "Dana Whitcombe", "Met at last."),                         # the whole value
]


@pytest.mark.parametrize("text,code,word,neighbour", CASES)
def test_each_flag_and_its_passing_neighbour(conn, world, text, code, word, neighbour):
    cfg, g = world
    assert word in found(conn, cfg, g, text, code), H.flags(conn, cfg, text, g)
    assert found(conn, cfg, g, neighbour, code) == [], H.flags(conn, cfg, neighbour, g)


def test_the_shape_rule():
    assert H.shape_ok("Rebuilt the beds before the frost.") and H.shape_ok("Rebuilt the beds, version 2.5 of the plan")
    for bad in ("", "   ", "Rebuilt the beds. Then rested.", "Rebuilt? Yes it was", "Two\nlines", " ".join(["w"] * 31), None, 7):
        assert not H.shape_ok(bad), bad


def test_a_model_that_writes_a_hidden_name_is_flagged_after_the_run(conn, world, tmp_path):
    cfg, g = world
    said = "Rebuilt the beds with zqmark b alias and Whitcombe."
    H.request(conn, cfg, g, datetime.now())
    conn.commit()
    H.job(conn, cfg, None, Stand(lambda p: ok(said)), now_utc=NOW)
    r = row(conn, g)
    assert r["state"] == "draft" and r["draft"] == said and r["text"] is None
    codes = {(f["code"], f["word"]) for f in H.flags(conn, cfg, said, g)}
    assert {("project", "zqmark b alias"), ("person", "Whitcombe")} <= codes
    conn.close()
    client = TestClient(create_app(cfg, db_path=str(tmp_path / "t.db")))
    url = f"/api/stats/highlights/{r['id']}/approve"
    res = client.post(url, json={"text": said, "rev": r["rev"], "ticked": [], "audiences": ["public"]})
    assert res.status_code == 409 and res.json()["detail"] == H.WORDS["flagged"]
    assert {("project", "zqmark b alias"), ("person", "Whitcombe")} <= {(f["code"], f["word"]) for f in res.json()["flags"]}
    res = client.post(url, json={"text": said, "rev": r["rev"], "ticked": ["Whitcombe"], "audiences": ["public"]})
    assert res.status_code == 409                                     # one tick is not every tick
    edited = "Rebuilt them before the frost."
    res = client.post(url, json={"text": edited, "rev": r["rev"], "ticked": [], "audiences": ["public"]})
    assert res.status_code == 200 and res.json()["row"]["state"] == "approved"
    t = client.get("/api/stats/highlights").json()
    assert [(x["text"], x["public_at"] is not None) for x in t["approved"]] == [(edited, True)]


def test_an_approved_text_with_a_hidden_name_never_reaches_a_bundle(conn, cfg):
    pcfg = on(PW.public_cfg(cfg))
    PW.build(conn, pcfg)
    close(conn, pcfg, PW.GOAL_ID, iso(NOW - timedelta(hours=1)))
    H.request(conn, pcfg, PW.GOAL_ID, datetime.now())
    conn.commit()
    H.job(conn, pcfg, None, Stand(lambda p: ok("Raised beds were finished.")), now_utc=NOW)
    r = row(conn, PW.GOAL_ID)
    clean = "Raised beds were finished."
    out = H.approve(conn, pcfg, r["id"], text=clean, rev=r["rev"], ticked=[f["word"] for f in H.flags(conn, pcfg, clean, PW.GOAL_ID)],
                    audiences=["public"])
    conn.commit()
    good = SP.bundle(conn, pcfg, today(pcfg))
    assert good.files and not good.reasons and clean.encode() in good.files["index.html"]
    hidden = "Raised beds finished with " + PW.MARKERS["counterpart_b"] + "."
    ticks = [f["word"] for f in H.flags(conn, pcfg, hidden, PW.GOAL_ID)]
    assert any(f["code"] == "person" for f in H.flags(conn, pcfg, hidden, PW.GOAL_ID))
    with pytest.raises(H.Refused) as e:                     # ticked: no longer approved for the public page (fix pass, item 2)
        H.approve(conn, pcfg, r["id"], text=hidden, rev=out["rev"], ticked=ticks, audiences=["public"])
    assert (e.value.status, e.value.why, str(e.value)) == (409, "hidden", H.WORDS["hidden"])
    conn.rollback()
    # the belt: such a text approved all the same (before the rule, or its project hidden since) still never reaches a bundle
    conn.execute("UPDATE highlights SET text = ? WHERE id = ?", (hidden, r["id"]))
    conn.commit()
    bad = SP.bundle(conn, pcfg, today(pcfg))
    assert bad.files == {} and bad.reasons[0] == SP.WORDS["walk_failed"] and any("hidden name" in x for x in bad.reasons), bad.reasons
    assert not any(PW.MARKERS["counterpart_b"].casefold() in x.casefold() for x in bad.reasons)


# --- fix round 1 ---------------------------------------------------------------------------------------------------------------

def test_format_characters_and_wide_letters_hide_nothing(conn, world):
    """The flags read the text as the bundle's walk does (NFKC, every Cf character dropped, white space collapsed); a draft
    or an approval that holds a Cf character is refused with the shape reason."""
    cfg, g = world
    for text in ("whit​combe approved the plan.", "Ｗhitcombe approved the plan.", "Whit­combe approved it."):
        assert "Whitcombe".casefold() in {w.casefold() for w in found(conn, cfg, g, text, "person")}, text
    assert not H.shape_ok("Rebuilt the beds​ before the frost.") and not H.shape_ok("Rebuilt⁠ the beds.")
    H.request(conn, cfg, g, datetime.now())
    conn.commit()
    H.job(conn, cfg, None, Stand(lambda p: ok("Rebuilt the beds​ before the frost.")), now_utc=NOW)
    r = row(conn, g)
    assert (r["state"], r["draft"]) == ("discarded", None) and '"shape"' in r["flags_json"]
    H.request(conn, cfg, g, datetime.now())
    conn.commit()
    H.job(conn, cfg, None, Stand(lambda p: ok("Rebuilt them before the frost.")), now_utc=NOW + timedelta(hours=2))
    r = row(conn, g)
    with pytest.raises(H.Refused) as e:
        H.approve(conn, cfg, r["id"], text="Rebuilt them​ before the frost.", rev=r["rev"], ticked=[], audiences=["public"])
    assert (e.value.status, str(e.value)) == (400, H.WORDS["shape"])


def test_a_hidden_projects_public_slug_is_flagged(conn, world):
    cfg, g = world
    c = PW.set_public(cfg, PW.B, "aggregate", public_slug="shade-bench")
    assert "shade-bench" in found(conn, c, g, "Shared results with shade-bench.", "project")
    assert found(conn, c, g, "Shared results with the bench.", "project") == []


def test_a_draft_seen_for_the_resume_flags_its_steps_words_for_the_public_page(conn, cfg):
    """A step detail for the resume only may have been shown to the run; approving for the public page flags each word of
    four letters or more of its name that the text holds (code `repeats`), so he ticks or edits it."""
    c = on(PW.set_public(PW.set_public(PW.public_cfg(cfg), PW.A, "detail", resume="detail"), PW.B, "aggregate", resume="detail",
                         resume_name="Bench Work"))
    g = goal(conn, c, "Field season goal", at=iso(NOW - timedelta(hours=1)), steps=((PW.B, True),))
    conn.execute("UPDATE tasks SET name = 'Calibrate the sensors' WHERE id = (SELECT src FROM relations WHERE dst = ? AND kind = 'part_of')", (g,))
    make(conn, c, "check sensors again", PW.C)                         # "sensors" in two projects: no codename
    conn.commit()
    H.request(conn, c, g, datetime.now())
    conn.commit()
    text = "Calibrated the sensors before spring."
    H.job(conn, c, None, Stand(lambda p: ok(text)), now_utc=NOW)
    r = row(conn, g)
    assert r["state"] == "draft" and H.flags(conn, c, text, g) == []
    out = H.approve(conn, c, r["id"], text=text, rev=r["rev"], ticked=[], audiences=["resume"])   # B is detail for the resume
    conn.commit()
    with pytest.raises(H.Refused) as e:
        H.approve(conn, c, r["id"], text=text, rev=out["rev"], ticked=[], audiences=["public"])
    assert e.value.status == 409 and {"code": "repeats", "word": "sensors"} in e.value.flags
    out = H.approve(conn, c, r["id"], text=text, rev=out["rev"], ticked=["sensors"], audiences=["public"])
    assert out["public_at"] and out["resume_at"]


# --- the fix pass (2026-11-27) ------------------------------------------------------------------------------------------------

def _drafted(conn, cfg, g, text="Rebuilt the beds before the frost."):
    H.request(conn, cfg, g, datetime.now())
    conn.commit()
    H.job(conn, cfg, None, Stand(lambda p: ok(text)), now_utc=NOW)
    return row(conn, g)


def test_a_ticked_hidden_name_is_refused_for_every_audience(conn, world):
    """Item 2: a text the bundle's walk would refuse (Project B's alias) is flagged; every flag ticked, an approval for the public
    page is still refused 409 `hidden` (nothing written, rev unchanged). Task stats 3 moved this pin on purpose (ruling a2):
    the same text for the resume only is refused too, B being hidden from the resume (no `resume:` line), as the export's
    walk would refuse it; renamed from `..._for_the_public_page_only`."""
    cfg, g = world
    both = PW.set_public(cfg, PW.A, "detail", resume="detail")
    r = _drafted(conn, both, g)
    text = "Shared the beds with " + PW.MARKERS["b_alias"] + "."
    fl = H.flags(conn, both, text, g, aud=["public"])
    assert any(f["code"] == "project" for f in fl)
    ticks = [f["word"] for f in fl]
    with pytest.raises(H.Refused) as e:
        H.approve(conn, both, r["id"], text=text, rev=r["rev"], ticked=ticks, audiences=["public"])
    assert (e.value.status, e.value.why, str(e.value), e.value.flags) == (409, "hidden", H.WORDS["hidden"], None)
    conn.rollback()
    after = row(conn, g)
    assert (after["rev"], after["text"], after["public_at"], after["state"]) == (r["rev"], None, None, "draft")
    with pytest.raises(H.Refused) as e:                                      # public with the resume: refused all the same
        H.approve(conn, both, r["id"], text=text, rev=r["rev"], ticked=ticks, audiences=["public", "resume"])
    assert e.value.why == "hidden"
    conn.rollback()
    ticks = [f["word"] for f in H.flags(conn, both, text, g, aud=["resume"])]
    with pytest.raises(H.Refused) as e:                                      # the resume alone: refused by its own hidden list
        H.approve(conn, both, r["id"], text=text, rev=r["rev"], ticked=ticks, audiences=["resume"])
    assert (e.value.status, e.value.why, str(e.value)) == (409, "hidden", H.WORDS["hidden_resume"])     # stage 3 fix pass, item 9
    conn.rollback()
    after = row(conn, g)
    assert (after["rev"], after["text"], after["resume_at"], after["state"]) == (r["rev"], None, None, "draft")


def test_the_routes_say_hidden_with_its_code(conn, world, tmp_path):
    cfg, g = world
    r = _drafted(conn, cfg, g)
    client = TestClient(create_app(cfg, db_path=str(tmp_path / "t.db")))
    text = "Shared the beds with " + PW.MARKERS["b_alias"] + "."
    ticks = [f["word"] for f in H.flags(conn, cfg, text, g, aud=["public"])]
    got = client.post(f"/api/stats/highlights/{r['id']}/approve", json={"text": text, "rev": r["rev"], "ticked": ticks, "audiences": ["public"]})
    assert got.status_code == 409 and got.json() == {"detail": H.WORDS["hidden"], "why": "hidden"}


def test_the_resume_words_are_a_name_on_the_public_page(conn, world):
    """Item 3: with A's resume name "Contract work for Orchid Ltd", its resume words are its own for a resume approval and a name
    for a public one: "Orchid" is `name_like` and the whole resume name `project`."""
    cfg, g = world
    both = PW.set_public(cfg, PW.A, "detail", resume="detail", resume_name="Contract work for Orchid Ltd")
    text = "Finished the beds for Orchid before the frost."
    codes = lambda aud, t=text: {(f["code"], f["word"]) for f in H.flags(conn, both, t, g, aud=aud)}
    assert ("name_like", "Orchid") in codes(["public"]) and ("name_like", "Orchid") in codes(["public", "resume"])
    assert ("name_like", "Orchid") not in codes(["resume"]) and ("name_like", "Orchid") not in codes(None)
    whole = "Did contract work for Orchid Ltd on the beds."
    assert any(c == "project" for c, _ in codes(["public"], whole)) and not any(c == "project" for c, _ in codes(["resume"], whole))
    r = _drafted(conn, both, g)
    with pytest.raises(H.Refused) as e:
        H.approve(conn, both, r["id"], text=text, rev=r["rev"], ticked=[w for c, w in codes(["resume"])], audiences=["public"])
    assert e.value.status == 409 and "Orchid" in [f["word"] for f in e.value.flags]
    conn.rollback()
    out = H.approve(conn, both, r["id"], text=text, rev=r["rev"], ticked=[w for c, w in codes(["resume"])], audiences=["resume"])
    conn.commit()
    assert out["resume_at"] and out["public_at"] is None
