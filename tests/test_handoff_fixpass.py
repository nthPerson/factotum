"""The assistant, stage 5: the fix pass of the whole-stage review (final-review.md). A prompt card's hand-off read by the
card's id and the hand-offs live or lost track of listed (S3: reads only, public fields only, 404 for what is not a prompt
card, never 401 or 403); the session's report with no terminal escape left (ANSI); a folder whose wrapper names another
repository is not ready (W2); his own task's text quoted under a label that says it is his (the `_quotes` label); a hand-off
Factotum lost track of brought to Review under its own label, every other item as before. The machine is the conftest's
FakeMachine (`fake_machine`): nothing is reached."""
import json

import pytest

from test_assist_step import app_client  # noqa: F401 — the fixture by name
from test_assist_turn import D, NOW, Sess, _days, db, world  # noqa: F401 — fixtures by name
from test_handoff_draft import FIELDS as DFIELDS, draft_call, rows, s, hc  # noqa: F401 — fixtures by name
from test_handoff_machines import LOCAL, cfg_of, check_of, rec  # noqa: F401 — the fixture by name
from test_handoff_review import DAY, _finished, _item
from test_handoff_send import approve, drafted, ho, sheet  # noqa: F401 — the fixture by name
from stage4_helpers import mk

from factotum import cards, handoff as H, handoff_machines as HM, lifecycle, recommend, review_pass, spoken
from factotum.aloud import focus as F
from factotum.db import begin_write, connect

TABLES = ("handoffs", "handoff_tokens", "cards", "egress", "settings", "runs", "evidence", "tray")


def _snapshot(s):
    return s.read(lambda c: {t: [tuple(r) for r in c.execute(f"SELECT * FROM {t} ORDER BY rowid")] for t in TABLES})


def _sent(client, cfg, s):
    hid, cid = drafted(s, cfg)
    tok = sheet(client, cfg, hid).json()["token"]
    r = client.post(f"/api/handoffs/{hid}/send", json={"token": tok, "device": "Desk"})
    assert r.status_code == 200 and r.json()["state"] == "awaiting", r.text
    r = approve(client, hid)                                                         # hand-off approval: his passkey starts it
    assert r.status_code == 200 and r.json()["state"] == "running", r.text
    return hid, cid, tok


def test_a_prompt_cards_handoff_is_read_by_the_card_id(ho, cfg):
    s, client, fm = ho
    hid, cid = drafted(s, cfg)
    r = client.get(f"/api/cards/{cid}/handoff")
    assert r.status_code == 200 and r.json() == client.get(f"/api/handoffs/{hid}").json() and r.json()["state"] == "draft"
    tok = sheet(client, cfg, hid).json()["token"]
    assert client.post(f"/api/handoffs/{hid}/send", json={"token": tok, "device": "Desk"}).json()["state"] == "awaiting"
    assert approve(client, hid).json()["state"] == "running"
    before = _snapshot(s)
    r = client.get(f"/api/cards/{cid}/handoff")
    assert r.status_code == 200 and r.json()["id"] == hid and r.json()["card_id"] == cid and r.json()["state"] == "running"
    assert _snapshot(s) == before                                                   # reads only
    text = json.dumps(r.json())
    assert tok not in text and "token" not in r.json() and "ssh_key" not in text and "/nonexistent/" not in text
    assert set(r.json()) == set(client.get(f"/api/handoffs/{hid}").json())          # handoff.public's fields, nothing more
    c = s.c()
    begin_write(c)
    fid = cards.make(c, "finding", title="a question", made_by="reader", cfg=s.cfg, session_id=s.sid,
                     body={"question": "a question", "answered": True, "dropped": 0, "findings": []})
    c.commit()
    c.close()
    for bad in (fid, 999999, 2 ** 63 + 5):
        g = client.get(f"/api/cards/{bad}/handoff")
        assert g.status_code == 404 and g.json()["why"] == "gone", bad
    assert client.get("/api/cards/x/handoff").status_code not in (401, 403)


def test_the_live_and_lost_track_handoffs_are_listed_with_public_fields_only(ho, cfg):
    s, client, fm = ho
    r = client.get("/api/handoff/live")
    assert r.status_code == 200 and r.json() == {"handoffs": [], "from_others": ["title"]}
    drafted(s, cfg)                                                                   # a draft is not listed
    assert client.get("/api/handoff/live").json()["handoffs"] == []
    hid, cid, tok = _sent(client, cfg, s)
    before = _snapshot(s)
    got = client.get("/api/handoff/live").json()["handoffs"]
    assert _snapshot(s) == before
    assert [x["id"] for x in got] == [hid]
    x = got[0]
    assert set(x) == {"id", "card_id", "state", "error", "machine", "folder", "task", "title", "sent_at", "said"}
    assert x["card_id"] == cid and x["state"] == "running" and x["task"] is None and x["error"] is None
    assert x["title"] == "Fix the failing date test in the parser" and x["said"] and x["machine"]
    assert tok not in json.dumps(got) and "prompt" not in x
    c = s.c()
    begin_write(c)
    c.execute("UPDATE handoffs SET state = 'lost', error = 'unreachable' WHERE id = ?", (hid,))
    c.commit()
    c.close()
    assert [(y["id"], y["state"]) for y in client.get("/api/handoff/live").json()["handoffs"]] == [(hid, "lost")]
    for st, err in (("lost", "not_started"), ("finished", None), ("stopped", None)):
        c = s.c()
        begin_write(c)
        c.execute("UPDATE handoffs SET state = ?, error = ? WHERE id = ?", (st, err, hid))
        c.commit()
        c.close()
        assert client.get("/api/handoff/live").json()["handoffs"] == [], st


def test_a_report_keeps_no_terminal_escape():
    raw = {"state": "ended", "result": {"text": "\x1b[31mred\x1b[0m and \x1b]0;a title\x07plain \x1b(B done"}}
    t = HM.clean_status(raw)["result"]["text"]
    assert t == "red and plain  done" and "[31m" not in t and "[0m" not in t
    assert HM.clean_text("a\x1b[1;32mb\x1b[0mc\x07") == "abc"


def test_a_folder_whose_wrapper_names_another_repository_is_not_ready(rec):
    """Hand-off approval: the version 2 wrapper's `check` names the checkout's origin; a folder whose origin is not the
    repository saved for it is not ready (W2 kept), the same repository written otherwise is."""
    cfg = cfg_of(LOCAL)
    rec.answers["check"] = check_of("example-org/elsewhere")
    r = HM.ready(cfg, "here", "app", fresh=True)
    assert r["ok"] is False and r["folders"]["app"]["ok"] is False
    assert r["why"] == HM.WORDS["folder"].format(folder="app", machine="here", why=HM.WORDS["f_other_repo"])
    assert r["folders"]["app"]["limits"] is not None
    rec.answers["check"] = check_of("Example-Org/App")                         # the same repository, written otherwise
    assert HM.ready(cfg, "here", "app", fresh=True)["ok"] is True
    for bad in ("blocked", "dependency"):
        assert bad not in HM.WORDS["f_other_repo"].lower()


def test_his_own_tasks_quote_is_labelled_his(s, tmp_path):
    c = s.c()
    begin_write(c)
    c.execute("UPDATE tasks SET source = 'Manual' WHERE id = 5")
    F.seen(c, s.sid, [5], how="tool:task_get")
    c.commit()
    c.close()
    _, err, res = draft_call(s, tmp_path, dict(DFIELDS, quote=["t:5"]))
    assert res["status"] == "drafted", res
    fence = rows(s, "handoffs")[0]["prompt"].split("\n---- QUOTED h", 1)[1]
    assert "[1] Task-5's name and notes, the owner's own task" in fence and "written by someone else" not in fence
    assert "| Call the plumber" in fence                                            # still inside the fence


def test_a_lost_handoff_has_its_own_label_on_review(conn, cfg):
    mk(conn, 1, name="Fix the export", last_reviewed_at="2026-11-10")
    mk(conn, 2, name="Fix the import", last_reviewed_at="2026-11-10")
    mk(conn, 3, name="Something new")
    _finished(conn, 1)
    _finished(conn, 2, state="lost")
    one, two = _item(conn, cfg, 1), _item(conn, cfg, 2)
    assert one["reasons"] == ["handoff"] and two["reasons"] == ["handoff_lost"] and two["flags"] == {"handoff": "lost"}
    assert lifecycle.label("handoff_lost") == "Factotum lost track of a hand-off" and lifecycle.label("handoff") == "A hand-off finished"
    assert two["recommendation"] is None and two["rec_held"] == recommend.TEXTS["handoff_held"]
    assert lifecycle.ORDER[-3:] == ["followup_took", "followup_dropped", "followup_tag"]   # 1f, 1t: the follow-ups' three reasons, last (1t moved this pin on purpose: the tag question's label joins at the end)
    assert [r for r in lifecycle.ORDER[:-3] if r != "handoff_lost"] ==(lifecycle.REVIEW_ORDER[:lifecycle.REVIEW_ORDER.index("new")] + ["handoff"]
                                                                       + lifecycle.REVIEW_ORDER[lifecycle.REVIEW_ORDER.index("new"):])
    v = review_pass.begin_or_resume(conn, cfg, DAY, by="page · test")
    assert v["labels"] == {**lifecycle.REVIEW_LABELS, "handoff": "A hand-off finished", "handoff_lost": "Factotum lost track of a hand-off"}
    why = {r["key"]: r["why"] for r in v["list"]}
    assert why["t:1"] == "A hand-off finished" and why["t:2"] == "Factotum lost track of a hand-off" and why["t:3"] == lifecycle.REVIEW_LABELS["new"]
    assert spoken.TEMPLATES["r_handoff_lost"] and "blocked" not in spoken.TEMPLATES["r_handoff_lost"]
    conn.rollback()
