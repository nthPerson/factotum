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
    H.approve(conn, pcfg, r["id"], text=hidden, rev=out["rev"], ticked=ticks, audiences=["public"])   # ticked and approved anyway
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
