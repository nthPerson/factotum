"""The assistant, stage 3, Task 3: stepping through a list by voice and by the model (design §5.5's Walk rows and "step
through them", §5.6's `assistant_view(step)` and the view `quick`; Planner's calls 4 to 10, 23). "Step through them" says the
count and the first task's line; next, skip and keep move on and stamp nothing (outside Review "keep" is "next", D15); a
decision moves on and the SERVER says the next line; Review's Items per sitting is the checkpoint; past the last the tray is
read back; a stale place or a press drops a walk turn and nothing moves; the model steps only lists and refs the server gave
it; the walk's two routes count a press; and Review mode is `turns.take`, untouched by the Walk rows."""
import copy
import json
import re
import shutil
import time

import pytest
from fastapi.testclient import TestClient

from aloud_fakes import FakeClaude, FakeClips  # noqa: F401
from test_aloud_assistant import done, texts  # noqa: F401
from test_aloud_turns import _reviews_day  # noqa: F401 — the autouse fixture by name
from test_assist_assistant import AW, _view_step, adb, aw_of, listed as aw_listed  # noqa: F401 — fixtures by name
from test_assist_turn import (D, NAMES, NOW, Sess, _days, _no_stamps, _snap, _tray_norm, db, expected, s, world)  # noqa: F401
from test_mcp_assist import call, claude, ctx_of, end_claude, seen_by_model, state

from factotum import mcp_server as M, review_mcp as RM, session_walks, spoken, tray, views, walk
from factotum.api import create_app
from factotum.aloud import assist as A, core, focus as F, match as MT, session as S, state as ST, turns as T
from factotum.db import begin_write, connect
from factotum.speech import Heard

OVERDUE = ["t:3", "t:1", "t:2"]           # "what's overdue" on the world: the firm dates passed, oldest first


def line(s, tid):
    return s.read(lambda c: views.say_task(c, s.cfg, tid, today=D))["say"]


def stepped(s):
    """A typed "what's overdue" (heard at once: the working list), then "step through them"."""
    keys = s.say("what's overdue").list["keys_said"]
    assert keys == OVERDUE
    out = s.say("step through them")
    return keys, out


def lst_row(s):
    return s.read(lambda c: dict(c.execute("SELECT * FROM walks WHERE id = (SELECT list_walk_id FROM aloud_sessions WHERE id = ?)",
                                           (s.sid,)).fetchone()))


def stamps(s):
    return s.read(lambda c: [tuple(r) for r in c.execute("SELECT id, last_offered_at, last_reviewed_at FROM tasks ORDER BY id")])


def passes(s, wid):
    return s.read(lambda c: {r[0]: r[1] for r in c.execute("SELECT key, passes FROM walk_items WHERE walk_id = ?", (wid,))})


def capped(cfg, n=2):
    c2 = copy.deepcopy(cfg)
    c2.setdefault("lifecycle", {})["review_cap"] = n
    return c2


# --- the fast path ---------------------------------------------------------------------------------------------------------

def test_step_through_them_reads_the_count_then_the_first_line(s, db, cfg):
    keys, out = stepped(s)
    assert out.reply == [A.SAID["step_start"].format(N="Three"), line(s, 3)]
    assert out.turn["how"] == "matched" and out.turn["what"] == "step"
    cur = s.cur()
    assert cur["kind"] == "list" and cur["key"] == "t:3" and cur["heard"]
    r = lst_row(s)
    assert r["stepping"] == 1 and r["looked"] == 1
    st = s.read(lambda c: ST.state_of(c, cfg, D, s.sid))
    assert st.stepping is True
    for words in ("go through them", "let's step through them", "Let's go through them."):
        assert MT.match_in(words, st, today=D, now=NOW) == MT.Ask("ref", "step", words=MT.normalise(words)), words


def test_next_skip_and_keep_move_on_and_stamp_nothing(s, db, cfg):
    stepped(s)
    wid = s.cur()["walk_id"]
    tray0, st0 = s.entries(), stamps(s)
    out = s.say("next")
    assert out.reply == [line(s, 1)] and s.cur()["key"] == "t:1"
    out = s.say("skip")
    assert out.reply == [line(s, 2)] and s.cur()["key"] == "t:2"
    out = s.say("keep")                                          # the last: it comes round to the ones passed
    assert out.reply == [A.SAID["came_round"], line(s, 3)] and s.cur()["key"] == "t:3"
    assert s.entries() == tray0 and stamps(s) == st0              # nothing staged, nothing stamped
    assert passes(s, wid) == {"t:3": 1, "t:1": 1, "t:2": 1}       # the passes counted on the walk's items only
    assert [x["what"] for x in [s.say("next").turn]] == ["next"]


def test_cursor_rev_rises_on_next_and_a_decision_that_moves_on_not_on_a_pin(s, db, cfg):
    """While a list steps, the focus token moves exactly with the task in front: `cursor_rev` rises on a "next" and on a
    decision that moves on, and stays on a Pin, which stays on the task."""
    stepped(s)
    s.heard_now()
    r0 = lst_row(s)["cursor_rev"]
    s.say("pin it")
    assert lst_row(s)["cursor_rev"] == r0 and s.cur()["key"] == "t:3"
    s.say("next")
    r1 = lst_row(s)["cursor_rev"]
    assert r1 == r0 + 1 and s.cur()["key"] == "t:1"
    s.heard_now()
    s.say("done")
    assert lst_row(s)["cursor_rev"] == r1 + 1 and s.cur()["key"] == "t:2"


def test_keep_outside_review_stamps_nothing(s, db, cfg):
    """D15, by name: "keep" outside Review is "next", it stages nothing and stamps nothing; "keep it" still takes back a
    staged close."""
    stepped(s)
    tray0, st0 = s.entries(), stamps(s)
    out = s.say("keep")
    assert out.turn["what"] == "next" and out.reply == [line(s, 1)]
    assert s.entries() == tray0 and stamps(s) == st0
    assert s.read(lambda c: c.execute("SELECT COUNT(*) FROM batches").fetchone()[0]) == 0
    s.say("back")
    assert s.cur()["key"] == "t:3"
    s.say("pin it")                                              # an edit: stays on the item
    assert s.cur()["key"] == "t:3"
    s.say("next")
    assert s.cur()["key"] == "t:1"
    c = connect(db)                                              # a close staged on the screen, on the task in front
    begin_write(c)
    tray.write(c, [{"put": "1", "entry": {"task_id": 1, "op": "done", "fields": {}}, "decides": "t:1"}], "page")
    c.commit()
    c.close()
    assert any(e.get("op") == "done" and e.get("task_id") == 1 for _, e, _ in s.entries())
    out = s.say("keep it")
    assert out.reply == [A.SAID["kept_back"].format(name=NAMES[1])]
    assert not any(e.get("op") == "done" and e.get("task_id") == 1 for _, e, _ in s.entries())


def test_a_decision_while_stepping_moves_on_and_says_the_next(s, db, cfg):
    stepped(s)
    s.heard_now()
    out = s.say("done", by="voice")                               # heard, said by voice: a close asks first? no: a view's focus
    if out.question is not None:                                 # (focus_how view: a plain done is staged at once)
        pytest.fail(f"asked: {out.reply}")
    assert out.reply == [A.SAID["staged"].format(name=NAMES[3], what="done"), line(s, 1)]
    assert s.cur()["key"] == "t:1"
    out = s.say("move it to friday")                             # an edit stays on the item
    assert out.reply[0].startswith(f"Staged for {NAMES[1]}") and len(out.reply) == 1
    assert s.cur()["key"] == "t:1"
    out = s.say("pin it")
    assert len(out.reply) == 1 and s.cur()["key"] == "t:1"


def test_the_checkpoint_and_keep_going(db, cfg):
    c2 = capped(cfg, 2)
    s = Sess(db, c2)
    stepped(s)
    assert s.say("next").reply == [line(s, 1)]
    out = s.say("next")                                          # the third: Items per sitting is two
    assert out.reply == [A.SAID["checkpoint"].format(N="two")]
    assert s.cur() is None and out.focus is None
    assert lst_row(s)["state"] == "checkpoint"
    out = s.say("keep going", front=None)                        # nothing in focus at the checkpoint
    assert out.reply == [line(s, 2)] and s.cur()["key"] == "t:2"


def test_the_end_reads_back_the_tray(db, cfg):
    s = Sess(db, cfg)
    stepped(s)
    s.say("next")
    s.say("next")
    s.heard_now()
    s.say("drop it")                                             # drop t:2: staged; it comes round to t:3 (passed)
    out = s.say("pin it")
    assert s.cur()["key"] == "t:3"
    s.say("done")                                                # t:3 decided: on to t:1
    out = s.say("done")                                          # the last undecided: past it, the end
    assert out.reply[0] == A.SAID["staged"].format(name=NAMES[1], what="done")
    c = connect(db)
    want = A._staged_words(c)
    c.close()
    assert out.reply[1:] == [A.SAID["step_end"], want, A.SAID["apply_hint"]]
    assert s.cur() is None
    t = Sess(db, cfg)                                            # nothing staged: the end alone
    c = connect(db)
    begin_write(c)
    tray.write(c, [{"del": k} for k, _, _ in tray.read(c)["entries"]], "page")
    c.commit()
    c.close()
    t.say("what's overdue")
    for i in (1, 2, 3):
        c = connect(db)
        from factotum import batches
        batches.apply(c, [{"op": "done", "task_id": i, "fields": {}}], "ui", D)
        c.close()
    out = t.say("step through them")
    assert out.reply == [A.SAID["step_end"]]


def test_before_stepping_next_is_the_next_place(s, db, cfg):
    out = s.say("next")
    assert out.reply == [A.SAID["no_list_step"]]
    out = s.say("step through them")
    assert out.reply == [A.SAID["no_list_step"]]
    s.say("what's overdue")
    wid = s.cur()["walk_id"]
    out = s.say("next")                                          # the next one: a place, no pass marked
    assert s.cur()["key"] == "t:1" and out.reply == [line(s, 1)]
    out = s.say("back")
    assert s.cur()["key"] == "t:3" and out.reply == [line(s, 3)]
    assert passes(s, wid) == {"t:3": 0, "t:1": 0, "t:2": 0}
    assert lst_row(s)["stepping"] == 0
    out = s.say("keep going")
    assert out.reply == [A.SAID["not_stepping"]]


def test_a_tapped_task_between_keeps_the_stepping(s, db, cfg):
    stepped(s)
    wid = s.cur()["walk_id"]
    c = connect(db)                                              # POST /api/assistant/focus {by: open}: a walk of one, a press
    begin_write(c)
    F.open_one(c, cfg, D, s.sid, 6, how="opened", by="page")
    S.pressed(c)
    c.commit()
    c.close()
    assert s.cur()["kind"] == "one"
    out = s.say("next")
    cur = s.cur()
    assert cur["walk_id"] == wid and cur["key"] == "t:1" and out.reply == [line(s, 1)]
    assert s.row()["focus_how"] == "view"


def test_next_from_a_stale_place_moves_nothing(app_client, db, cfg):
    s, client, ptok = app_client
    stepped(s)
    old = s.cur()["token"]
    wid = s.cur()["walk_id"]
    r = client.post(f"/api/assistant/walk/{wid}/move", json={"session_id": s.sid, "to": "next", "from": "t:3", "page_token": ptok})
    assert r.status_code == 200 and s.cur()["key"] == "t:1"
    before = lst_row(s)
    out = s.say("next", front=old)                               # the line was said under the old token
    assert out.turn["how"] == "dropped" and out.turn["what"] == "moved"
    after = lst_row(s)
    assert (after["cursor_key"], after["rev"], after["cursor_rev"]) == (before["cursor_key"], before["rev"], before["cursor_rev"])


def test_a_press_drops_a_walk_turn(s, db, cfg):
    stepped(s)
    before = lst_row(s)
    seq, presses, front = s.open("typed")
    c = connect(db)
    begin_write(c)
    S.pressed(c)
    c.commit()
    c.close()
    out = core.turn(s.db, cfg, D, session_id=s.sid, seq=seq, presses=presses, front=front, by="typed", text="next")
    assert out.turn["how"] == "dropped" and out.turn["what"] == "pressed" and out.reply == []
    after = lst_row(s)
    assert (after["cursor_key"], after["rev"]) == (before["cursor_key"], before["rev"])


# --- the model ---------------------------------------------------------------------------------------------------------

def test_the_model_steps_through_a_view(aw_of):
    w = aw_of([])
    args = {"view": "all_open", "step": True}
    w.fake.turns = [[_view_step(w, args), {"delta": "Here we go then."}, {"result": {}}]]
    aw_listed(w)
    r, out = w.say()
    s = w.s
    cur = s.cur()
    assert cur["kind"] == "list" and lst_row(s)["stepping"] == 0          # the working list is still the old one: the new is pending
    row = s.read(lambda c: dict(c.execute("SELECT * FROM walks WHERE id = ?", (cur["walk_id"],)).fetchone()))
    assert row["stepping"] == 1 and row["looked"] == 1 and cur["pending"]
    n = s.read(lambda c: c.execute("SELECT COUNT(*) FROM walk_items WHERE walk_id = ?", (cur["walk_id"],)).fetchone()[0])
    first = line(s, cur["task_id"])
    head = A.SAID["step_start"].format(N=spoken._ncap(n))
    assert texts(r) == [f"{head} {first}"]                        # the server's words, nothing of the model's after it
    sent = r.sentences[0]
    assert sent["list"]["token"] == cur["token"] and sent["list"]["keys_said"] == [cur["key"]]


def test_the_models_next_and_back_while_stepping(db, cfg, tmp_path):
    s = Sess(db, cfg)
    stepped(s)
    claude(s)
    ctx = ctx_of(s, tmp_path)
    err, res, _ = call(ctx, "walk_move", {"move": "next", "from": "t:1"})     # from is not the focus
    assert not err and res["status"] == "moved" and res["moved"] is False and s.cur()["key"] == "t:3"
    err, res, _ = call(ctx, "walk_move", {"move": "next", "from": "t:3"})
    assert not err and res["status"] == "ok" and res["ref"] == "t:1" and s.cur()["key"] == "t:1"
    err, res, _ = call(ctx, "walk_move", {"move": "back", "from": "t:3"})     # the turn's focus moved: its writes are refused
    assert err and s.cur()["key"] == "t:1"
    end_claude(s)
    claude(s)
    ctx = ctx_of(s, tmp_path)
    err, res, _ = call(ctx, "walk_move", {"move": "back", "from": "t:1"})
    assert not err and res["status"] == "ok" and res["ref"] == "t:3"
    end_claude(s)
    t = Sess(db, cfg)                                            # not stepping
    t.say("what's overdue")
    claude(t)
    ctx = ctx_of(t, tmp_path)
    before = state(t)
    for mv in ({"move": "next", "from": "t:3"}, {"move": "back", "from": "t:3"}, {"move": "repeat"}, {"move": "first_undecided"}):
        err, res, _ = call(ctx, "walk_move", mv)
        assert err and res == M.ASSISTANT_SAID["not_stepping"], mv
    assert state(t) == before


def test_the_models_move_is_said_by_the_server_at_the_turn_end(aw_of):
    w = aw_of([])
    w.fake.turns = [[{"tool": "walk_move", "input": {"move": "next", "from": "t:3"},
                      "run": lambda: w.tool("walk_move", {"move": "next", "from": "t:3"})}, {"delta": "Moving on."}, {"result": {}}]]
    stepped(w.s)
    r, out = w.say()
    assert w.s.cur()["key"] == "t:1"
    assert texts(r)[-1] == line(w.s, 1) and r.sentences[-1].get("focus") == w.s.cur()["token"]


def test_a_models_decision_while_stepping_says_the_next_line(aw_of):
    w = aw_of([])
    w.fake.turns = [[{"tool": "focus_decide", "input": {"ref": "t:3", "decision": "drop"},
                      "run": lambda: w.tool("focus_decide", {"ref": "t:3", "decision": "drop"})}, {"result": {}}]]
    stepped(w.s)
    r, out = w.say()
    s = w.s
    assert s.cur()["key"] == "t:1"
    assert any(e.get("op") == "drop" and e.get("task_id") == 3 for _, e, _ in s.entries())
    assert texts(r)[-1] == line(s, 1)                            # the server's line, after its read-back
    assert r.sentences[-1].get("focus") == s.cur()["token"]


def test_quick_within_the_working_list(db, cfg, tmp_path):
    from stage4_helpers import mk
    s = Sess(db, cfg)
    claude(s)                                                    # no list yet
    ctx = ctx_of(s, tmp_path)
    before = state(s)
    err, res, _ = call(ctx, "assistant_view", {"view": "quick"})
    assert not err and res["status"] == "refused" and res["problem"] == "no_list" and state(s) == before
    end_claude(s)
    c = connect(db)
    c.execute("UPDATE tasks SET effort = 'L' WHERE id = 3")
    c.execute("UPDATE tasks SET effort = 'XS' WHERE id = 2")
    c.execute("UPDATE tasks SET effort = 'XS' WHERE id IN (5, 6)")     # sized, open, and not on the working list
    c.commit()
    c.close()
    s.say("what's overdue")
    claude(s)
    ctx = ctx_of(s, tmp_path)
    err, res, _ = call(ctx, "assistant_view", {"view": "quick"})
    assert not err and res["status"] == "listed"
    assert [x["ref"] for x in res["refs"]] == ["t:2", "t:3"]       # sizes first, the working list's tasks only; t:1 unsized
    assert res["left_out"].get("unsized") == 1
    end_claude(s)
    claude(s)
    ctx = ctx_of(s, tmp_path)
    before = state(s)
    for words in ({"q": "t:6"}, {"q": "Task-6"}, {"project": "task 6"}):
        err, res, _ = call(ctx, "assistant_view", {"view": "quick", "words": words})
        assert err and res == M.ASSISTANT_SAID["not_a_view"], words
    for bad in ({"view": "quick", "ids": [6]}, {"view": "quick", "within_ids": [6]}, {"view": "quick", "step": "yes"}):
        err, res, _ = call(ctx, "assistant_view", bad)
        assert err and res == M.ASSISTANT_SAID["not_a_view"], bad
    assert state(s) == before


# --- the routes --------------------------------------------------------------------------------------------------------

@pytest.fixture
def app_client(cfg, tmp_path, monkeypatch):
    """The app on the world (test_assist_api's client: a stand-in voice and ear, sentences off), an Assist session started
    by the page with its page token, driven by Sess for the turns."""
    from factotum import speech
    from test_press_routes import FakeWorker
    monkeypatch.setattr(speech, "ready", lambda cfg: None)
    monkeypatch.setattr(speech, "ear_ready", lambda cfg: None)
    path = str(tmp_path / "api.db")
    app = create_app(cfg, db_path=path)
    app.state.voice, app.state.ear = FakeWorker(), FakeWorker()
    world(app.state.conn)
    app.state.conn.commit()
    client = TestClient(app)
    assert client.put("/api/settings", json={"values": {"review.aloud.enabled": True, "review.aloud.sentences": False}}).status_code == 200
    r = client.post("/api/aloud/start", json={"device": "Desk", "mode": "assist"})
    assert r.status_code == 200, r.text
    for t in list(app.state.aloud_jobs):
        t.join(10)
    body = r.json()
    s = Sess.__new__(Sess)
    s.db, s.cfg, s.seq = path, cfg, 0
    s.sid = body["session"]["id"]
    yield s, client, body["page_token"]
    app.state.keeper.stop()
    client.close()


def test_the_walk_routes_move_decide_and_count_a_press(app_client, db, cfg):
    s, client, ptok = app_client
    stepped(s)
    wid = s.cur()["walk_id"]
    p0 = s.row()["presses"]
    r = client.post(f"/api/assistant/walk/{wid}/move", json={"session_id": s.sid, "to": "next", "from": "t:3", "page_token": ptok})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["focus"]["key"] == "t:1"
    assert body["clips"] and all(x.get("focus") == body["focus"]["token"] for x in body["clips"])
    assert s.row()["presses"] == p0 + 1
    r = client.post(f"/api/assistant/walk/{wid}/move", json={"session_id": s.sid, "to": "next", "from": "t:3", "page_token": ptok})
    assert r.status_code == 409 and r.json()["why"] == "moved" and s.row()["presses"] == p0 + 1
    r = client.post(f"/api/assistant/walk/{wid}/move", json={"session_id": s.sid, "to": "next", "from": "t:1"})
    assert r.status_code == 200 and r.json()["remote"] is True and "clips" not in r.json()     # not the holder
    assert s.row()["presses"] == p0 + 2
    other = s.read(lambda c: c.execute("SELECT MAX(id) FROM walks").fetchone()[0]) + 50
    r = client.post(f"/api/assistant/walk/{other}/move", json={"session_id": s.sid, "to": "next", "from": "t:2"})
    assert r.status_code == 409 and r.json()["why"] == "not_session_walk"
    assert client.post("/api/review/pass", json={"device": "Desk"}).status_code == 200
    rv = s.read(lambda c: c.execute("SELECT id, cursor_key FROM walks WHERE kind = 'review' AND ended_at IS NULL").fetchone())
    for to in ("next", "end"):                                   # Review's pass is never a session's walk
        r = client.post(f"/api/assistant/walk/{rv[0]}/move", json={"session_id": s.sid, "to": to, "from": rv[1]})
        assert r.status_code == 409 and r.json()["why"] == "not_session_walk", to
    r = client.post(f"/api/assistant/walk/{rv[0]}/decide", json={"session_id": s.sid, "key": rv[1], "option": "done"})
    assert r.status_code == 409 and r.json()["why"] == "not_session_walk"
    assert s.read(lambda c: c.execute("SELECT ended_at FROM walks WHERE id = ?", (rv[0],)).fetchone()[0]) is None
    r = client.post(f"/api/assistant/walk/{wid}/decide", json={"session_id": s.sid, "key": "t:2", "option": "done", "page_token": ptok})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["advanced"] is True and body["keys"] and body["focus"]["key"] == "t:3" and body["clips"]
    assert any(e.get("op") == "done" and e.get("task_id") == 2 for _, e, _ in body["tray"]["entries"])
    assert s.row()["presses"] == p0 + 3
    t = Sess(s.db, cfg)                                          # a list that does not step (another session takes over)
    t.say("what's overdue")
    wid2 = t.cur()["walk_id"]
    r = client.post(f"/api/assistant/walk/{wid2}/move", json={"session_id": t.sid, "to": "next", "from": "t:3"})
    assert r.status_code == 409 and r.json()["why"] == "not_stepping"
    r = client.post(f"/api/assistant/walk/{wid2}/move", json={"session_id": s.sid, "to": "next", "from": "t:3"})
    assert r.status_code == 409 and r.json()["why"] == "not_live"


def test_the_walk_answer_says_stepping_and_counts(app_client, db, cfg):
    s, client, ptok = app_client
    s.say("what's overdue")
    b = client.get("/api/assistant/walk").json()
    assert b["stepping"] is False and b["state"] == "item"
    assert b["counts"] == {"total": 3, "left": 3, "looked": 1, "cap": 15}
    s.say("step through them")
    s.say("next")
    b = client.get("/api/assistant/walk").json()
    assert b["stepping"] is True and b["state"] == "item"
    assert b["counts"] == {"total": 3, "left": 3, "looked": 2, "cap": 15}


# --- Review mode ---------------------------------------------------------------------------------------------------------

def test_review_mode_is_unchanged_by_the_walk_rows(tmp_path, db, cfg):
    """A session that may leave Review, with a stepping working list kept, back in Review mode: "next", "keep", "keep
    going", "skip", "back" through core.turn give exactly what turns.take gives a Review-only session on a copy, and the
    stepping list is not touched."""
    a = Sess(db, cfg)
    stepped(a)
    a.say("back to review")
    assert a.row()["mode"] == "review"
    keep = lst_row(a)
    for n, words in enumerate(("next", "keep", "keep going", "skip", "back", "next", "keep going")):
        for by in ("typed", "voice"):
            pa, pb = tmp_path / f"a{n}{by}.db", tmp_path / f"b{n}{by}.db"
            shutil.copy(db, pa)
            shutil.copy(db, pb)
            sa = Sess.__new__(Sess)
            sa.db, sa.cfg, sa.seq, sa.sid = str(pa), cfg, a.seq, a.sid
            sb = Sess(pb, cfg, mode=None, review=False)
            qa, xa, fa = sa.open(by)
            qb, xb, fb = sb.open(by)
            assert fa == fb, words
            heard = Heard(words, -0.3, 900, 120) if by == "voice" else None
            text = words if by == "typed" else None
            got = core.turn(sa.db, cfg, D, session_id=sa.sid, seq=qa, presses=xa, front=fa, by=by, heard=heard, text=text)
            want = T.take(sb.db, cfg, D, session_id=sb.sid, seq=qb, presses=xb, front=fb, by=by, heard=heard, text=text)
            q = lambda x: {k: v for k, v in x.items() if k != "seq"} if isinstance(x, dict) else x      # noqa: E731 — seqs differ
            assert (got.turn["how"], got.turn["what"], got.reply, q(got.question), got.reread, got.pause, got.stop) == \
                (want["how"], want["what"], want["reply"], q(want["question"]), want["reread"], want["pause"], want["stop"]), (by, words)
            assert _tray_norm(got.tray) == _tray_norm(want["tray"]), (by, words)
            assert _no_stamps(got.pass_) == _no_stamps(want["pass"]), (by, words)
            assert sa.row()["mode"] == "review", (by, words)
            assert lst_row(sa) == keep, (by, words)              # the stepping list is not moved by Review's words
        out = a.say(words)                                       # and the session itself goes on, in Review
        assert a.row()["mode"] == "review"
    assert lst_row(a) == keep


def test_review_mode_never_tries_a_walk_row_whatever_reviews_table_answers():
    """In Review mode (a session that may leave Review, its working list stepping) the Walk rows are never tried, even where
    Review's own table answers nothing ("keep" and "keep going" with no item in front, or at an item without Keep): there
    match_in is match, word for word."""
    for state, opts in (("none", None), ("end", None), ("item", [{"id": "done"}, {"id": "drop"}])):
        st = ST.MatchState(mode="review", assist_ok=True, question=None, review={"state": state, "options": opts}, focus=None,
                           list={"n": 3, "read": 3, "page_left": False, "view": "overdue", "takes_window": False}, stepping=True,
                           card=None, projects={})
        for w in ("next", "skip", "keep", "back", "keep going", "step through them"):
            got = MT.match_in(w, st, today=D, now=NOW)
            assert got == MT.match(w, options=opts, state=state, question=False, today=D, now=NOW), (state, w, got)
            assert not isinstance(got, MT.Ask), (state, w)


# --- the words -------------------------------------------------------------------------------------------------------------

STEP_KEYS = ("step_start", "step_start_1", "checkpoint", "step_end", "apply_hint", "came_round", "not_stepping", "no_list_step",
             "at_first")


def test_the_walk_words_pass_the_checks():
    from test_mcp_assist import RM as _RM  # noqa: F401
    said = [A.SAID[k] for k in STEP_KEYS] + [M.ASSISTANT_SAID[k] for k in ("not_stepping", "step_wait", "step_end", "at_first")]
    for t in said:
        assert not re.search(r"\b(blocked|dependency|dependencies)\b", t, re.I), t
        assert not spoken.FORBIDDEN.search(t), t
        assert not re.search(r"[:;“”\"]|\s[-–—]\s", t), t
    for k in STEP_KEYS:
        if "{" not in A.SAID[k]:
            assert RM.speakable(A.SAID[k]) == A.SAID[k], k
    assert RM.speakable(A.SAID["step_start"].format(N="Three")) == "Three to go through."
    assert RM.speakable(A.SAID["checkpoint"].format(N="two")) == "That makes two. Say keep going to go on."
    for k in ("cannot_step", "cannot_walk"):
        assert k not in A.SAID
    assert "no_step" not in M.ASSISTANT_SAID and "not_yet" not in M.ASSISTANT_SAID
    assert M.ASSISTANT_SAID["not_stepping"] == ("The owner is not going through a list now, so only a move to a task of the "
                                                "list can be made. Nothing was changed.")
    assert MT.WALKS == {"next": "next", "skip": "next", "keep": "next", "back": "back", "keep going": "continue"}
    # card and capture: Task 4; stats: task stats 1v, Task 3 (the fixed stats questions and follow-ups), moved on purpose
    assert MT.ASSIST_KINDS == ("answer", "card", "session", "mode", "ref", "change", "walk", "view", "capture", "stats")
    assert "quick" in M.ASSIST_VIEWS
