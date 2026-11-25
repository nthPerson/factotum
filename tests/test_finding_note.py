"""The assistant, stage 4, Task 4: a finding added to a task as a note (design §5.11, §6.1 B7, §6.2 W9, §6.3; Planner's calls 13
to 15; Review Focus 4). "Add that to the task" means the LOOKUP's task (the one in focus when he asked), "add it to this one" the
focus now; each staged at once only when that task counts as read out, else its line is said and the note asked. Only Python
builds the note ("Looked up 2026-11-19: … (host)."), only as `add_note` in the tray, undone by "undo", applied only by his
Apply, never an evidence row. The model's `finding_note` takes only the card just said; the page's route is a press."""
import json

import pytest

from lookup_helpers import web_cfg
from test_assist_step import app_client  # noqa: F401 — the fixture by name
from test_assist_turn import D, NAMES, Sess, _days, db, world  # noqa: F401 — fixtures by name
from test_findings import CLAIM, TASK, count, finding, heard, make_finding
from test_mcp_assist import NONCE, call, claude, ctx_of, end_claude  # noqa: F401

from factotum import cards, mcp_server as M, outside, review_mcp as RM, tray
from factotum.aloud import assist as A, focus as F, session as S
from factotum.db import begin_write, connect

A_ID, B_ID = TASK, 5                                     # A: in focus when he asked; B: the focus after


@pytest.fixture
def wcfg(cfg):
    return web_cfg(cfg)


@pytest.fixture
def s(db, wcfg):
    return Sess(db, wcfg)


def focus_on(s, tid, *, heard_=True):
    c = s.c()
    begin_write(c)
    got = F.open_one(c, s.cfg, D, s.sid, tid, how="opened", by="page")
    if heard_:
        F.heard(c, s.sid, got["token"], keys=[got["key"]])
    c.commit()
    c.close()


def rows(s):
    return {k: (e, m) for k, e, m in s.read(lambda c: tray.read(c)["entries"])}


def staged_words(s, cid, tid):
    return s.read(lambda c: outside.note_words(c, cards.get(c, cid), tid))


def asked(s, tid):
    from factotum import views
    line = s.read(lambda c: views.say_task(c, s.cfg, tid, today=D))["say"]
    return [line, outside.SAID["note_ask"].format(name=NAMES[tid])]


def voice(s, words, **kw):
    return s.say(words, by="voice", **kw)


def test_add_that_to_the_task_stages_on_the_lookups_task_and_this_one_on_the_focus(s):
    focus_on(s, A_ID)                                    # he asked with A in focus: the lookup's task is A
    cid = make_finding(s, task_id=A_ID)
    focus_on(s, B_ID, heard_=False)                      # then the focus moved to B, not yet heard
    heard(s, cid)                                        # the finding said at a gap and heard to its end
    out = voice(s, "add that to the task")
    key = outside.note_key(A_ID, cid)
    assert out.reply == [staged_words(s, cid, A_ID)] and out.reply[0] == f"Note staged on {NAMES[A_ID]}. Looked up today, from example org."
    assert list(rows(s)) == [key] and rows(s)[key][0]["task_id"] == A_ID and rows(s)[key][1]["origin"] == "said"
    out = voice(s, "add it to this one")                 # B not heard: its line, and the question
    assert out.reply == asked(s, B_ID) and out.question["kind"] == "note" and list(rows(s)) == [key]
    s.heard_now()                                        # B's line heard
    out = voice(s, "add it to this one")
    keyb = outside.note_key(B_ID, cid)
    assert out.reply == [staged_words(s, cid, B_ID)] and set(rows(s)) == {key, keyb}
    assert rows(s)[keyb][0] == {"task_id": B_ID, "op": "add_note", "fields": {"text": rows(s)[key][0]["fields"]["text"]},
                                "label": rows(s)[keyb][0]["label"]}


def test_add_that_to_the_task_asks_when_the_announcement_was_not_heard(s):
    focus_on(s, A_ID)
    cid = make_finding(s, task_id=A_ID)
    heard(s, cid, cut=True)                              # a press cut it short: said, not heard
    out = voice(s, "add that to the task")
    assert out.reply == asked(s, A_ID) and out.question == {"seq": s.seq, "ask": asked(s, A_ID)[1], "kind": "note"} and rows(s) == {}
    out = voice(s, "yes", showing=out.question["seq"])
    assert out.reply == [staged_words(s, cid, A_ID)] and list(rows(s)) == [outside.note_key(A_ID, cid)]
    s.say("undo")
    cid2 = make_finding(s, task_id=A_ID, title="when does the library open")
    heard(s, cid2)                                       # heard whole, then a turn named something since
    s.say("what's overdue")
    out = voice(s, "add that to the task")
    assert out.reply == asked(s, A_ID) and rows(s) == {}
    q = out.question
    assert voice(s, "no", showing=q["seq"]).reply == [A.SAID["left_as_is"]] and rows(s) == {}
    out = voice(s, "add that to the task")
    q = out.question
    out = s.say("yes", by="voice", lp=-3.0, showing=q["seq"])             # a faint yes asks again
    assert out.reply == [q["ask"]] and rows(s) == {}


def test_a_note_yes_needs_its_own_token(s):
    focus_on(s, A_ID)
    cid = make_finding(s, task_id=A_ID)
    heard(s, cid, cut=True)
    q = voice(s, "add that to the task").question
    stored = s.question()
    assert stored["kind"] == "note" and stored["card"] == cid and stored["task"] == A_ID
    c = connect(s.db)
    try:
        for bad in (dict(stored, token="not-it"), dict(stored, task=B_ID)):
            begin_write(c)
            with pytest.raises(outside.Stale):
                outside.note_yes(c, s.cfg, D, session_id=s.sid, q=bad, origin="said")
            c.rollback()
        begin_write(c)                                   # the finding changed since he was asked: not what he said yes to
        c.execute("UPDATE cards SET body_json = ? WHERE id = ?", (json.dumps({"question": "q", "findings": [finding(claim="Closes in March.")],
                                                                              "answered": True, "dropped": 0}), cid))
        with pytest.raises(outside.Stale):
            outside.note_yes(c, s.cfg, D, session_id=s.sid, q=stored, origin="said")
        c.rollback()
    finally:
        c.close()
    assert rows(s) == {} and voice(s, "yes", showing=q["seq"]).reply == [staged_words(s, cid, A_ID)]


def test_the_note_is_pythons_text_and_undo_takes_it_back(s):
    focus_on(s, A_ID)
    cid = make_finding(s, task_id=A_ID, findings=[finding(), finding(claim="Late fees start after that.", host="news.example.net")])
    heard(s, cid)
    s.say("add that to the task")
    key = outside.note_key(A_ID, cid)
    text = rows(s)[key][0]["fields"]["text"]
    assert text == outside.note_text("2026-11-19", cards.get(connect(s.db), cid)["body"]["findings"])
    assert text == f"Looked up 2026-11-19: {CLAIM[:-1]} (example.org). Looked up 2026-11-19: Late fees start after that (news.example.net)."
    assert s.say("undo").reply == [A.SAID["undone"].format(name=NAMES[A_ID], what=A.SAID["s_note"])] and rows(s) == {}
    q = s.say("add that to the task").question                  # "undo" was said since: the task is asked first
    assert q["kind"] == "note" and rows(s) == {}
    s.say("yes", showing=q["seq"])
    assert list(rows(s)) == [key]
    b0, ctx0 = count(s, "batches"), s.read(lambda c: c.execute("SELECT context FROM tasks WHERE id = ?", (A_ID,)).fetchone()[0])
    q = s.say("apply").question
    s.say("yes", showing=q["seq"])
    assert count(s, "batches") == b0 + 1 and rows(s) == {}
    ch = s.read(lambda c: [tuple(r) for r in c.execute("SELECT task_id, field FROM changes WHERE batch_id = (SELECT MAX(id) FROM batches)")])
    assert {t for t, _ in ch} == {A_ID} and {f for _, f in ch} <= {"context"}
    ctx1 = s.read(lambda c: c.execute("SELECT context FROM tasks WHERE id = ?", (A_ID,)).fetchone()[0])
    assert text in ctx1 and (ctx0 or "") in ctx1


def test_finding_note_takes_only_the_card_just_said(s, tmp_path):
    focus_on(s, A_ID)
    cid = make_finding(s, task_id=A_ID)
    never = make_finding(s, task_id=A_ID, title="when does the library open")       # never said
    heard(s, cid)
    claude(s)
    ctx = ctx_of(s, tmp_path)
    try:
        for args in ({"card": f"c:{never}", "target": "asked"}, {"card": "c:999", "target": "asked"},
                     {"card": f"c:{cid}", "target": "asked", "text": "a note of the model's"}, {"card": f"c:{cid}", "target": "task"}):
            err, res, _ = call(ctx, "finding_note", args)
            assert err and res == M.ASSISTANT_SAID["not_this_card"], args
        assert rows(s) == {}
        err, res, _ = call(ctx, "finding_note", {"card": f"c:{cid}", "target": "asked"})
        assert not err and res == {"status": "staged", "card": f"c:{cid}", "task": f"t:{A_ID}", "say": M.ASSISTANT_SAID["note_staged"]}
        key = outside.note_key(A_ID, cid)
        assert list(rows(s)) == [key] and rows(s)[key][1]["origin"] == "assistant"
        assert ("finding", "a web finding added as a note") in {(r["kind"], r["label"]) for r in S.read_record(connect(s.db), s.sid)}
    finally:
        ctx.conn.close()
        end_claude(s)
    review = Sess(s.db, s.cfg, mode=None, review=False)                    # a session for Review only: it never has the tool
    claude(review)
    ctx = ctx_of(review, tmp_path / "r")
    try:
        err, res, _ = call(ctx, "finding_note", {"card": f"c:{cid}", "target": "asked"})
        assert err and res == "finding_note is not available in this run"      # a Review-only session never has it
    finally:
        ctx.conn.close()


def test_finding_note_in_review_mode_answers_outside_review(s, tmp_path):
    cid = make_finding(s, task_id=A_ID)
    heard(s, cid)
    claude(s)
    ctx = ctx_of(s, tmp_path)
    c = connect(s.db)
    c.execute("UPDATE aloud_sessions SET mode = 'review' WHERE id = ?", (s.sid,))       # the session switched to Review since its start
    c.commit()
    c.close()
    try:
        err, res, _ = call(ctx, "finding_note", {"card": f"c:{cid}", "target": "asked"})
        assert err and res == M.ASSISTANT_SAID["outside_review"] and rows(s) == {}
    finally:
        ctx.conn.close()


def test_the_page_note_route_stages_with_origin_page(app_client, monkeypatch):
    sa, client, ptok = app_client
    cid = make_finding(sa, task_id=A_ID)
    p0 = sa.row()["presses"]
    seen = []
    real = outside.stage_note

    def spy(*a, **kw):
        seen.append(sa.row()["presses"])                              # the press is counted before the note is staged
        return real(*a, **kw)
    monkeypatch.setattr(outside, "stage_note", spy)
    r = client.post(f"/api/cards/{cid}/note", json={"rev": 1, "target": "asked"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "staged" and body["key"] == outside.note_key(A_ID, cid) and body["task"] == {"id": A_ID, "name": NAMES[A_ID]}
    assert seen == [p0 + 1]
    entries = {k: m for k, _, m in sa.read(lambda c: tray.read(c)["entries"])}
    assert entries[body["key"]]["origin"] == "page"
    r = client.post(f"/api/cards/{cid}/note", json={"rev": 1, "target": "task", "task_id": B_ID})
    assert r.json()["key"] == outside.note_key(B_ID, cid)
    assert client.post(f"/api/cards/{cid}/note", json={"rev": 7, "target": "asked"}).json()["why"] == "stale"
    c = connect(sa.db)
    begin_write(c)
    tc = cards.make(c, "task", title="Book the van", body={"name": "Book the van"}, made_by="assistant", cfg=sa.cfg, session_id=sa.sid, turn_seq=1)
    c.commit()
    c.close()
    r = client.post(f"/api/cards/{tc}/note", json={"rev": 1, "target": "asked"})
    assert r.status_code == 409 and r.json()["why"] == "not_finding"
    assert client.post("/api/cards/9999/note", json={"rev": 1, "target": "asked"}).status_code == 404
    assert client.post(f"/api/cards/{cid}/note", json={"rev": 1, "target": "focus"}).status_code == 400
    from factotum import api
    assert ("POST", "/api/cards/{card_id}/note") in api.PRESS_ROUTES


def test_a_note_writes_no_evidence_row(s, tmp_path):
    focus_on(s, A_ID)
    cid = make_finding(s, task_id=A_ID)
    heard(s, cid)
    s.say("add that to the task")
    q = s.say("apply").question
    s.say("yes", showing=q["seq"])
    cid2 = make_finding(s, task_id=A_ID, title="when does the library open")
    heard(s, cid2)
    claude(s)
    ctx = ctx_of(s, tmp_path)
    try:
        assert not call(ctx, "finding_note", {"card": f"c:{cid2}", "target": "asked"})[0]
    finally:
        ctx.conn.close()
        end_claude(s)
    assert count(s, "evidence") == 0



# --- the fix round of Tasks 3 and 4: the survivors' tests -----------------------------------------------------------------

def test_the_models_note_asks_unless_the_task_was_read_out(s, tmp_path):
    """Mutant E (Review Focus 4): the MODEL's `finding_note` is not his word. On the focus not yet heard it stages nothing:
    the task's line and the note question; on the lookup's task when the card was said but its announcement not heard to the
    end, the same."""
    focus_on(s, A_ID)
    cid = make_finding(s, task_id=A_ID)
    heard(s, cid)                                        # said at a gap and heard
    focus_on(s, B_ID, heard_=False)                      # the focus moved to B, its line not heard
    claude(s, by="voice")                                # a voice turn marks nothing heard (a typed one would)
    ctx = ctx_of(s, tmp_path)
    try:
        err, res, _ = call(ctx, "finding_note", {"card": f"c:{cid}", "target": "focus"})
        assert not err and res == {"status": "asking", "card": f"c:{cid}", "task": f"t:{B_ID}", "say": M.ASSISTANT_SAID["asking"]}
        q = s.question()
        assert (q["kind"], q["card"], q["task"], q["target"]) == ("note", cid, B_ID, "focus") and rows(s) == {}
    finally:
        ctx.conn.close()
        end_claude(s)
    c = s.c()                                            # the card named last, its announcement not heard to its end
    c.execute("UPDATE cards SET heard_at = NULL WHERE id = ?", (cid,))
    c.execute("UPDATE aloud_sessions SET card_said_json = ? WHERE id = ?", (json.dumps({"id": cid, "kind": "finding", "heard": False}), s.sid))
    c.commit()
    c.close()
    claude(s, by="voice")
    ctx = ctx_of(s, tmp_path / "2")
    try:
        err, res, _ = call(ctx, "finding_note", {"card": f"c:{cid}", "target": "asked"})
        assert not err and res["status"] == "asking" and res["task"] == f"t:{A_ID}" and rows(s) == {}
    finally:
        ctx.conn.close()
        end_claude(s)


def test_a_note_yes_on_a_task_closed_meanwhile_stages_nothing(s):
    """Mutant F: he is asked to add the finding to a task, the task is closed before his yes: the yes is refused in words and
    nothing is staged."""
    focus_on(s, A_ID)
    cid = make_finding(s, task_id=A_ID)
    heard(s, cid, cut=True)
    q = voice(s, "add that to the task").question
    assert q["kind"] == "note" and rows(s) == {}
    c = s.c()
    c.execute("UPDATE tasks SET status = 'done' WHERE id = ?", (A_ID,))
    c.commit()
    c.close()
    out = voice(s, "yes", showing=q["seq"])
    assert out.reply == [outside.SAID["note_closed"]] and rows(s) == {}
