"""The assistant, stage 2A, Task 10: the voice's routes for Assist mode (design §5.3, §5.10, §5.16). A start that names no
mode is today's Review-only start; a stage-2 start hands its page a token only it can report "heard" with (the row keeps its
hash); the say route is `core.turn` and gains walk, focus and revs for such a session, tagging a focus line's clips and a
list page's; `speak` says the focus or a page; `/api/assistant/focus | heard | review | now | strip | walk`; the switch
`assistant.enabled`; and the carried items 5a-5i. The voice is a stand-in: no speech worker, no Claude run."""
import json
import sqlite3
import threading
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from stage4_helpers import mk
from test_press_routes import FakeWorker

from factotum import api, chat, config as C, definitions, review_mcp as RM, review_queue, speech, tray, walk
from factotum.aloud import assist as A, core, focus as F, session as S, turns as T
from factotum.api import create_app
from factotum.db import begin_write, connect, init_db

D = date(2026, 11, 19)
NOW = datetime(2026, 11, 19, 8, 30)
NAMES = {1: "Renew the parking permit", 2: "Send the lab report", 3: "Book the seminar room", 4: "Draft the consent form",
         5: "Call the plumber", 6: "Water the plants", 7: "Old soft thing"}


@pytest.fixture(autouse=True)
def _days(monkeypatch):
    monkeypatch.setattr(review_queue, "today", lambda cfg: D)
    monkeypatch.setattr(definitions, "today", lambda cfg: D)
    monkeypatch.setattr(RM, "_local_now", lambda cfg: NOW)


def world(c):
    mk(c, 1, name=NAMES[1], hard=1, due="2026-11-17")
    mk(c, 2, name=NAMES[2], hard=1, due="2026-11-18")
    mk(c, 3, name=NAMES[3], hard=1, due="2026-11-16")
    mk(c, 4, name=NAMES[4], due="2026-11-20")
    mk(c, 5, name=NAMES[5], due="2026-11-23")
    mk(c, 6, name=NAMES[6])
    mk(c, 7, name=NAMES[7], due="2026-11-10")
    for i in (8, 9):
        mk(c, i, name=f"New task {i}", created_at="2026-11-18T20:00:00+00:00", last_mention_at="2026-11-18")


@pytest.fixture
def client(cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(speech, "ready", lambda cfg: None)
    monkeypatch.setattr(speech, "ear_ready", lambda cfg: None)
    app = create_app(cfg, db_path=str(tmp_path / "api.db"))
    app.state.voice, app.state.ear = FakeWorker(), FakeWorker()
    world(app.state.conn)
    app.state.conn.commit()
    c = TestClient(app)
    assert c.put("/api/settings", json={"values": {"review.aloud.enabled": True, "review.aloud.sentences": False}}).status_code == 200
    c.post("/api/review/pass", json={"device": "Desk"})
    c.db = str(tmp_path / "api.db")
    yield c
    app.state.keeper.stop()              # a session left live keeps its keeper ticking every 30 s for the rest of the process


def _jobs(client):
    for t in list(client.app.state.aloud_jobs):
        t.join(10)


def _start(client, **body):
    r = client.post("/api/aloud/start", json=dict({"device": "Desk"}, **body))
    _jobs(client)
    return r


def _row(client, sid):
    c = connect(client.db)
    try:
        return dict(c.execute("SELECT * FROM aloud_sessions WHERE id = ?", (sid,)).fetchone())
    finally:
        c.close()


def _say(client, sid, seq, front, **what):
    return client.post("/api/aloud/say", json=dict({"session_id": sid, "seq": seq, "front": front}, **what))


def _cur(client, sid):
    c = connect(client.db)
    try:
        return F.current(c, client.app.state.cfg, D, sid)
    finally:
        c.close()


REVIEW_SAY_KEYS = {"turn", "reply", "question", "reread", "pause", "stop", "applied", "tray", "pass", "claude"}


# --- the start, the page token ----------------------------------------------------------------------------------------

def test_a_start_with_no_mode_is_review_only_and_gets_no_page_token(client):
    r = _start(client)
    a = r.json()
    assert r.status_code == 200 and set(a) == {"session", "took_over", "voice"}
    sid = a["session"]["id"]
    row = _row(client, sid)
    assert row["assist_ok"] == 0 and row["mode"] == "review" and row["page_token_hash"] is None
    p = client.get("/api/review/pass").json()["pass"]
    out = _say(client, sid, 1, p["cursor_key"], text="what's overdue").json()      # a stage-2 row is never reached
    assert set(out) == REVIEW_SAY_KEYS and out["turn"]["how"] == "not_understood" and _row(client, sid)["mode"] == "review"
    for path in ("/api/assistant/focus",):
        rr = client.post(path, json={"session_id": sid, "task_id": 1, "by": "open"})
        assert rr.status_code == 409 and rr.json()["why"] == "review_only"
    assert client.post("/api/assistant/review", json={"session_id": sid}).status_code == 409
    sp = client.post("/api/aloud/speak", json={"session_id": sid, "say": "focus"})
    assert sp.status_code == 400 and sp.json() == {"detail": api.SPEAK_REVIEW}


def test_a_start_hands_its_page_a_token_and_keeps_only_its_hash(client, capsys):
    a = _start(client, mode="assist").json()
    tok, sid = a["page_token"], a["session"]["id"]
    assert isinstance(tok, str) and len(tok) >= 32 and set(a) >= {"session", "took_over", "voice", "page_token"}
    row = _row(client, sid)
    assert row["assist_ok"] == 1 and row["mode"] == "assist" and row["page_token_hash"] == api._token_hash(tok) != tok
    c = connect(client.db)
    try:
        dump = "\n".join(c.iterdump())
    finally:
        c.close()
    assert tok not in dump                                   # no row, no turn, no setting holds the token itself
    seen = [client.get("/api/aloud").text, client.get("/api/assistant/now").text, client.get("/api/review/pass/now").text,
            _say(client, sid, 1, "none", text="what's overdue").text, client.get("/api/assistant/strip").text,
            client.get("/api/assistant/walk").text]
    assert all(tok not in s for s in seen)
    out, err = capsys.readouterr()
    assert tok not in out and tok not in err
    b = _start(client, mode="review").json()                 # a takeover: a new token, the old page's is dead
    assert b["page_token"] != tok and b["took_over"]["id"] == sid and _row(client, b["session"]["id"])["mode"] == "review"


def test_a_start_with_a_task_brings_it_into_focus_and_says_its_line(client):
    a = _start(client, mode="assist", task_id=6, tab="today").json()
    assert a["status"] == "ok" and a["focus"]["task_id"] == 6 and a["focus"]["how"] == "opened"
    assert a["clips"] and all(x["focus"] == a["focus"]["token"] for x in a["clips"]) and NAMES[6] in a["clips"][0]["text"]
    assert _start(client, mode="review", task_id=6).status_code == 400
    assert _start(client, mode="assist", tab="nowhere").status_code == 400
    assert _start(client, mode="talk").json() == {"detail": api.START_MODE}
    gone = _start(client, mode="assist", task_id=999).json()
    assert gone["status"] == "none" and gone["focus"] is None and gone["clips"] == []


# --- heard ------------------------------------------------------------------------------------------------------------

def test_heard_from_a_page_that_does_not_hold_the_session_is_409(client):
    a = _start(client, mode="assist", task_id=6).json()
    sid, tok, ft = a["session"]["id"], a["page_token"], a["focus"]["token"]
    for bad in ("x" * 43, "", tok + "x"):
        r = client.post("/api/assistant/heard", json={"session_id": sid, "page_token": bad, "token": ft})
        assert r.status_code == 409 and r.json()["why"] == "not_holder", bad
    assert _cur(client, sid)["heard"] is False
    b = _start(client, mode="assist", task_id=6).json()      # a second start (a takeover): the first page's token is dead
    sid2, ft2 = b["session"]["id"], b["focus"]["token"]
    r = client.post("/api/assistant/heard", json={"session_id": sid2, "page_token": tok, "token": ft2})
    assert r.status_code == 409 and r.json()["why"] == "not_holder" and _cur(client, sid2)["heard"] is False
    r = client.post("/api/assistant/heard", json={"session_id": sid, "page_token": tok, "token": ft})
    assert r.status_code == 409 and r.json()["why"] == "taken_over"     # the old session is not live
    r = client.post("/api/assistant/heard", json={"session_id": sid2, "page_token": b["page_token"], "token": ft2})
    assert r.status_code == 200 and r.json()["heard"] is True and r.json()["focus"] is True and _cur(client, sid2)["heard"] is True


def test_heard_with_a_token_that_moved_marks_nothing_and_says_so(client):
    a = _start(client, mode="assist", task_id=6).json()
    sid, tok, ft = a["session"]["id"], a["page_token"], a["focus"]["token"]
    client.post("/api/assistant/focus", json={"session_id": sid, "task_id": 5, "by": "open", "page_token": tok})
    r = client.post("/api/assistant/heard", json={"session_id": sid, "page_token": tok, "token": ft})
    assert r.status_code == 200 and r.json() == {"heard": False, "focus": False, "keys": [], "why": "moved"}
    assert _cur(client, sid)["heard"] is False and _cur(client, sid)["task_id"] == 5
    never = f"{_cur(client, sid)['walk_id']}.99"
    r = client.post("/api/assistant/heard", json={"session_id": sid, "page_token": tok, "token": never})
    assert r.json()["why"] == "not_said" and r.json()["heard"] is False
    assert client.post("/api/assistant/heard", json={"session_id": sid, "page_token": tok, "token": "t:5"}).status_code == 400


def test_heard_marks_only_keys_the_server_said_on_that_page(client):
    a = _start(client, mode="assist").json()
    sid, tok = a["session"]["id"], a["page_token"]
    out = _say(client, sid, 1, "none", pcm=None, text="what's overdue").json()
    clips = out["reply"]
    lst = clips[0]["list"]
    assert all(x["list"] == lst and x["row"] == 1 for x in clips) and lst["token"] == out["focus"]["token"]
    assert _row(client, sid)["pending_walk_id"] is None      # typed: the page was counted heard at once (a typed turn's rule)
    # by voice the page is reported: build a pending list through the model path's equivalent, a speak of the page
    c = connect(client.db)
    wid = lst["walk_id"]
    c.execute("UPDATE walk_items SET read_at = NULL WHERE walk_id = ?", (wid,))
    c.commit()
    c.close()
    invented = "t:9"
    r = client.post("/api/assistant/heard", json={"session_id": sid, "page_token": tok, "token": lst["token"],
                                                   "keys": lst["keys_said"][:2] + [invented]})
    assert r.status_code == 200 and r.json()["heard"] is True and r.json()["keys"] == lst["keys_said"][:2]
    c = connect(client.db)
    read = {k for (k,) in c.execute("SELECT key FROM walk_items WHERE walk_id = ? AND read_at IS NOT NULL", (wid,))}
    c.close()
    assert read == set(lst["keys_said"][:2])


def test_more_says_page_two_with_its_token_and_heard_marks_its_rows(client):
    """Item 5c: a "more" page carries its walk's token, so the heard report for page two counts and the next "more" goes on."""
    c = connect(client.db)
    for i in range(10, 16):
        mk(c, i, name=f"Overdue errand {i}", hard=1, due="2026-11-15")
    c.commit()
    c.close()
    a = _start(client, mode="assist").json()
    sid, tok = a["session"]["id"], a["page_token"]
    first = _say(client, sid, 1, "none", text="what's overdue").json()
    lst = first["reply"][0]["list"]
    cur = first["focus"]["token"]
    more = _say(client, sid, 2, cur, text="more").json()
    two = more["reply"][0]["list"]
    assert two["token"] and two["walk_id"] == lst["walk_id"] and not set(two["keys_said"]) & set(lst["keys_said"])
    assert more["reply"][0]["row"] == len(lst["keys_said"]) + 1
    # what a voice page reports for page two: its rows read, the focus untouched
    c = connect(client.db)
    c.execute("UPDATE walk_items SET read_at = NULL WHERE walk_id = ? AND key IN (SELECT value FROM json_each(?))",
              (two["walk_id"], json.dumps(two["keys_said"])))
    c.commit()
    c.close()
    r = client.post("/api/assistant/heard", json={"session_id": sid, "page_token": tok, "token": two["token"], "keys": two["keys_said"]})
    assert r.json()["heard"] is True and r.json()["keys"] == two["keys_said"]


# --- the focus route: a tap here, a tap on the desk ---------------------------------------------------------------------

def test_a_tap_on_the_desk_sets_the_focus_the_phone_must_say(client):
    phone = _start(client, mode="assist", device="iPhone").json()
    sid, tok = phone["session"]["id"], phone["page_token"]
    presses = _row(client, sid)["presses"]
    desk = client.post("/api/assistant/focus", json={"session_id": sid, "task_id": 4, "by": "row"}).json()
    assert desk["remote"] is True and desk["status"] == "ok" and "clips" not in desk
    assert desk["focus"] == {"id": 4, "name": NAMES[4], "n": 1, "said_here": False} and "token" not in json.dumps(desk["focus"])
    assert _row(client, sid)["presses"] == presses + 1 and _cur(client, sid)["how"] == "tap"
    now = client.get("/api/assistant/now").json()
    assert now["focus"] == {"id": 4, "name": NAMES[4], "n": 1, "said_here": False} and now["live"]["device"] == "iPhone"
    sp = client.post("/api/aloud/speak", json={"session_id": sid, "say": "focus"}).json()       # the phone asks for the line
    ft = sp["focus"]["token"]
    assert sp["clips"] and all(x["focus"] == ft for x in sp["clips"])
    assert client.post("/api/assistant/heard", json={"session_id": sid, "page_token": tok, "token": ft}).json()["heard"] is True
    assert client.get("/api/assistant/now").json()["focus"]["said_here"] is True
    mine = client.post("/api/assistant/focus", json={"session_id": sid, "task_id": 5, "by": "open", "page_token": tok}).json()
    assert "remote" not in mine and mine["focus"]["task_id"] == 5 and mine["clips"][0]["focus"] == mine["focus"]["token"]


def test_the_focus_route_answers_every_status_in_words_and_never_fails(client):
    a = _start(client, mode="assist").json()
    sid, tok = a["session"]["id"], a["page_token"]
    c = connect(client.db)
    c.execute("UPDATE tasks SET status = 'done' WHERE id = 7")
    c.execute("INSERT INTO relations (src, dst, kind, source, created_at) VALUES (7, 6, 'same_as', 'test', '2026-11-18')")
    c.commit()
    c.close()
    p0 = _row(client, sid)["presses"]
    assert client.post("/api/assistant/focus", json={"session_id": sid, "task_id": 999, "by": "open"}).json() == {"status": "none", "into": None}
    assert client.post("/api/assistant/focus", json={"session_id": sid, "task_id": 7, "by": "open"}).json() == {"status": "merged", "into": 6}
    assert _row(client, sid)["presses"] == p0                # nothing done: no press
    for bad in ({"by": "list"}, {"by": "tap"}, {"by": "row", "n": 2}, {"by": "list", "n": 0}):
        assert client.post("/api/assistant/focus", json=dict({"session_id": sid, "task_id": 1}, **bad)).status_code == 400, bad
    first = _say(client, sid, 1, "none", text="what's overdue").json()
    keys = first["reply"][0]["list"]["keys_said"]
    second = int(keys[1][2:])
    ok = client.post("/api/assistant/focus", json={"session_id": sid, "task_id": second, "by": "list", "n": 2, "page_token": tok}).json()
    assert ok["status"] == "ok" and ok["focus"]["task_id"] == second and ok["focus"]["n"] == 2
    moved = client.post("/api/assistant/focus", json={"session_id": sid, "task_id": second, "by": "list", "n": 1})
    assert moved.status_code == 409 and moved.json()["why"] == "moved" and _cur(client, sid)["task_id"] == second
    client.post("/api/aloud/stop", json={"session_id": sid, "why": "stopped"})
    r = client.post("/api/assistant/focus", json={"session_id": sid, "task_id": 1, "by": "open"})
    assert r.status_code == 409 and r.json()["why"] == "stopped"


# --- now, strip, walk: reads only, the live session only ------------------------------------------------------------------

def _traced(client, monkeypatch):
    """Every statement run on the connections the routes open for themselves."""
    seen, real = [], api.connect

    def tracing(path, *a, **k):
        c = real(path, *a, **k)
        c.set_trace_callback(seen.append)
        return c
    monkeypatch.setattr(api, "connect", tracing)
    return seen


def _writes(stmts):
    return [s for s in stmts if s.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE", "REPLACE", "BEGIN", "SAVEPOINT"))]


def test_now_reads_only_and_carries_no_token(client, monkeypatch):
    assert client.get("/api/assistant/now").json() == {"live": None, "revs": None, "claude": None, "focus": None, "card": None}   # card: stage 3
    a = _start(client, mode="assist", task_id=6).json()
    sid = a["session"]["id"]
    seen = _traced(client, monkeypatch)
    shared = []
    client.app.state.conn.set_trace_callback(shared.append)
    try:
        now = client.get("/api/assistant/now").json()
    finally:
        client.app.state.conn.set_trace_callback(None)
    assert _writes(seen) == [] and _writes(shared) == []
    assert any("query_only" in s for s in seen)
    assert set(now) == {"live", "revs", "claude", "focus", "card"} and now["live"] == {"id": sid, "device": "Desk", "mode": "assist"}
    assert set(now["revs"]) == {"strip", "walk", "focus", "cards"} and now["revs"]["cards"] == 0
    text = json.dumps(now)
    assert a["page_token"] not in text and a["focus"]["token"] not in text and "nonce" not in text and "question" not in text
    assert not any("say_page" in s or "review_pass" in s for s in seen)
    assert len([s for s in seen if not s.startswith("PRAGMA")]) <= 40, len(seen)
    r0 = now["revs"]
    client.post("/api/assistant/heard", json={"session_id": sid, "page_token": a["page_token"], "token": a["focus"]["token"]})
    r1 = client.get("/api/assistant/now").json()["revs"]
    assert r1["focus"] != r0["focus"] and r1["strip"] == r0["strip"]
    _say(client, sid, 1, a["focus"]["token"], text="what's overdue")
    r2 = client.get("/api/assistant/now").json()["revs"]
    assert r2["strip"] != r1["strip"] and r2["walk"] != r1["walk"]


def test_strip_and_walk_read_only_and_never_an_ended_session(client, monkeypatch):
    for path in ("/api/assistant/strip", "/api/assistant/walk"):
        r = client.get(path)
        assert r.status_code == 409 and r.json()["why"] == "none"
    a = _start(client, mode="assist").json()
    sid = a["session"]["id"]
    _say(client, sid, 1, "none", text="what's overdue")
    seen = _traced(client, monkeypatch)
    st = client.get("/api/assistant/strip").json()
    wk = client.get("/api/assistant/walk").json()
    assert _writes(seen) == []
    assert st["session_id"] == sid and st["strip"][-1]["heard"] == "what's overdue"
    assert wk["kind"] == "list" and wk["title"] == "overdue" and wk["cursor_n"] == 1 and wk["working"]["id"] == wk["id"]
    row0 = wk["working"]["rows"][0]
    assert set(row0) == {"n", "task_id", "key", "name", "fact", "state", "read", "staged", "changed"} and row0["n"] == 1
    assert row0["fact"]["class"] == "overdue" and row0["name"] == NAMES[row0["task_id"]]
    assert wk["front_options"][:3] == ["done", "drop", "later"]
    client.post("/api/aloud/stop", json={"session_id": sid, "why": "stopped"})
    for path in ("/api/assistant/strip", "/api/assistant/walk"):
        assert client.get(path).status_code == 409
    assert client.get("/api/assistant/now").json()["live"] is None


# --- the say route ---------------------------------------------------------------------------------------------------------

def test_the_say_route_answers_walk_focus_and_revs_and_tags_the_focus_clip(client):
    a = _start(client, mode="assist").json()
    sid = a["session"]["id"]
    out = _say(client, sid, 1, "none", text="what's overdue").json()
    assert set(out) == REVIEW_SAY_KEYS | {"mode", "walk", "focus", "revs"}
    assert out["walk"]["kind"] == "list" and out["walk"]["cursor_n"] == 1 and out["focus"]["n"] == 1
    assert set(out["revs"]) == {"strip", "walk", "focus", "cards"} and out["pass"] is None        # item 5d: no Review View
    tok = out["focus"]["token"]
    nxt = _say(client, sid, 2, tok, text="the second one").json()
    assert nxt["reply"] and all(x.get("focus") == nxt["focus"]["token"] for x in nxt["reply"]) and nxt["focus"]["n"] == 2
    back = _say(client, sid, 3, nxt["focus"]["token"], text="back to review").json()
    assert back["reread"] is True and back["pass"] is not None and back["focus"] is None      # Review mode again: the View the page reads


def test_a_review_only_session_says_exactly_todays_keys(client):
    sid = _start(client).json()["session"]["id"]
    p = client.get("/api/review/pass").json()["pass"]
    for i, words in enumerate(("keep", "back", "what's this about", "pause"), start=1):
        out = _say(client, sid, i, T.front_seen(connect(client.db), client.app.state.cfg, D), text=words).json()
        assert set(out) == REVIEW_SAY_KEYS, words
        assert all(set(x) == {"id", "part", "text"} for x in out["reply"]), words
    assert p is not None


def test_a_token_front_in_review_mode_is_moved_and_stages_nothing(client):
    """Item 5b: a line said under an Assist focus that reaches a session switched to Review (by a path that counted no
    press) is dropped `moved` in Assist's fixed words; an item key reaching Assist mode the same, in Review's."""
    a = _start(client, mode="assist", task_id=6).json()
    sid, ft = a["session"]["id"], a["focus"]["token"]
    c = connect(client.db)
    begin_write(c)
    F.to_review(c, sid)
    c.commit()
    c.close()
    rev = tray.read(client.app.state.conn)["rev"]
    out = _say(client, sid, 1, ft, text="mark it done").json()
    assert out["turn"]["how"] == "dropped" and out["turn"]["what"] == "moved" and " ".join(x["text"] for x in out["reply"]) == A.SAID["moved"]
    assert out["pass"] is not None and tray.read(client.app.state.conn)["rev"] == rev
    p = client.get("/api/review/pass").json()["pass"]
    client.post("/api/assistant/focus", json={"session_id": sid, "task_id": 6, "by": "open"})    # Assist again (a press)
    out = _say(client, sid, 2, p["cursor_key"], text="done").json()
    assert out["turn"]["what"] == "moved" and " ".join(x["text"] for x in out["reply"]) == T.SAID["moved"] and tray.read(client.app.state.conn)["rev"] == rev
    out = _say(client, sid, 3, p["cursor_key"], answer="yes", question=1).json()
    assert out["turn"]["what"] == "moved" and out["reply"] == []


# --- 5a: a mode switch never lets a Review yes answer an Assist question (and the mirror) ------------------------------------

def _stage(client):
    c = client.app.state.conn
    begin_write(c)
    tray.write(c, [{"put": "4:edit-name", "entry": {"task_id": 4, "op": "set", "fields": {"name": "Draft the consent forms"}, "label": "Rename"}}], "page")
    c.commit()


def _batches(client):
    return client.app.state.conn.execute("SELECT COUNT(*) FROM batches").fetchone()[0]


@pytest.mark.parametrize("how", ["to_review", "route"])
def test_a_switch_to_review_clears_a_standing_assist_apply_question(client, how):
    a = _start(client, mode="assist", task_id=6).json()
    sid, ft = a["session"]["id"], a["focus"]["token"]
    _stage(client)
    asked = _say(client, sid, 1, ft, text="apply").json()
    q = asked["question"]
    assert q and q["kind"] == "apply" and S.question(client.app.state.conn, sid)["assist"] is True
    assert client.app.state.conn.execute("SELECT COUNT(*) FROM settings WHERE key = ?", (S.CONFIRM_KEY,)).fetchone()[0] == 1
    p0 = _row(client, sid)["presses"]
    if how == "to_review":                                   # a path that counts no press
        c = connect(client.db)
        begin_write(c)
        F.to_review(c, sid)
        c.commit()
        c.close()
        assert _row(client, sid)["presses"] == p0
    else:
        r = client.post("/api/assistant/review", json={"session_id": sid})
        assert r.status_code == 200 and r.json()["mode"] == "review" and _row(client, sid)["presses"] == p0 + 1
    assert S.question(client.app.state.conn, sid) is None
    assert client.app.state.conn.execute("SELECT COUNT(*) FROM settings WHERE key = ?", (S.CONFIRM_KEY,)).fetchone()[0] == 0
    n0, last = _batches(client), client.app.state.conn.execute("SELECT value_json FROM settings WHERE key = 'state.last_review_at'").fetchone()
    front = T.front_seen(connect(client.db), client.app.state.cfg, D)
    out = _say(client, sid, 2, front, text="yes", showing=q["seq"]).json()
    assert out["applied"] is None and _batches(client) == n0 and tray.read(client.app.state.conn)["entries"]
    assert client.app.state.conn.execute("SELECT value_json FROM settings WHERE key = 'state.last_review_at'").fetchone() == last


def test_a_review_question_standing_when_the_session_goes_to_assist_is_never_answered_there(client):
    """The mirror: a Review question (an Apply asked in Review mode) standing when the focus is set without a press (the
    model's or a test's own write) is not Assist's: a yes there lapses and applies nothing; the focus route's press clears it."""
    a = _start(client, mode="review").json()
    sid = a["session"]["id"]
    _stage(client)
    front = T.front_seen(connect(client.db), client.app.state.cfg, D)
    q = _say(client, sid, 1, front, text="apply").json()["question"]
    assert q and q["kind"] == "apply"
    c = connect(client.db)
    begin_write(c)
    F.open_one(c, client.app.state.cfg, D, sid, 6, how="model", by="aloud")
    c.commit()
    c.close()
    n0 = _batches(client)
    ft = _cur(client, sid)["token"]
    out = _say(client, sid, 2, ft, text="yes", showing=q["seq"]).json()
    assert out["applied"] is None and _batches(client) == n0 and out["turn"]["what"] in ("lapsed", "yes")
    out = _say(client, sid, 3, ft, answer="yes", question=q["seq"]).json()
    assert out["applied"] is None and _batches(client) == n0
    q2 = _say(client, sid, 4, ft, text="back to review").json()
    assert q2["reread"] is True
    front = T.front_seen(connect(client.db), client.app.state.cfg, D)
    q3 = _say(client, sid, 5, front, text="apply").json()["question"]
    assert q3 and client.post("/api/assistant/focus", json={"session_id": sid, "task_id": 6, "by": "open"}).status_code == 200
    assert S.question(client.app.state.conn, sid) is None    # the tap's press cleared it


# --- the speak route in Assist mode --------------------------------------------------------------------------------------

def test_speak_says_the_focus_and_a_page_and_review_mode_is_refused(client):
    a = _start(client, mode="assist").json()
    sid = a["session"]["id"]
    nothing = client.post("/api/aloud/speak", json={"session_id": sid, "say": "focus"}).json()
    assert nothing == {"say": "focus", "focus": None, "clips": []}
    assert client.post("/api/aloud/speak", json={"session_id": sid, "say": "page"}).json() == {"say": "page", "list": None, "clips": []}
    first = _say(client, sid, 1, "none", text="what's overdue").json()
    pg = client.post("/api/aloud/speak", json={"session_id": sid, "say": "page", "start": 0}).json()
    assert [x["text"] for x in pg["clips"]] == [x["text"] for x in first["reply"]] and pg["list"]["keys_said"] == first["reply"][0]["list"]["keys_said"]
    assert all(x["row"] == 1 for x in pg["clips"])
    fc = client.post("/api/aloud/speak", json={"session_id": sid, "say": "focus"}).json()
    assert fc["clips"] and fc["focus"]["n"] == 1 and all(x["focus"] == fc["focus"]["token"] for x in fc["clips"])
    assert client.post("/api/aloud/speak", json={"session_id": sid, "say": "page", "start": -1}).status_code == 400
    assert client.post("/api/aloud/speak", json={"session_id": sid, "key": "t:1", "start": 0}).status_code == 400
    client.post("/api/assistant/review", json={"session_id": sid})
    r = client.post("/api/aloud/speak", json={"session_id": sid, "say": "focus"})
    assert r.status_code == 400 and r.json() == {"detail": api.SPEAK_REVIEW}
    p = client.get("/api/review/pass").json()["pass"]
    ok = client.post("/api/aloud/speak", json={"session_id": sid, "key": p["cursor_key"]}).json()      # Review's own speak, as today
    assert set(ok) == {"key", "clips"} and all(set(x) == {"id", "part", "text"} for x in ok["clips"])


# --- GET /api/aloud and the switch ------------------------------------------------------------------------------------------

def test_get_aloud_says_whether_assist_mode_is_on(client):
    got = client.get("/api/aloud").json()
    assert got["assist"] is True and got["assist_why"] is None
    assert client.put("/api/settings", json={"values": {"assistant.enabled": False}}).status_code == 200
    got = client.get("/api/aloud").json()
    assert got["assist"] is False and got["assist_why"] == api.ASSIST_OFF
    r = _start(client, mode="assist")
    assert r.status_code == 400 and r.json() == {"detail": api.ASSIST_OFF}
    a = _start(client, mode="review").json()
    assert a["page_token"] is None and _row(client, a["session"]["id"])["assist_ok"] == 0
    assert client.put("/api/settings", json={"values": {"assistant.enabled": True, "review.aloud.enabled": False}}).status_code == 200
    got = client.get("/api/aloud").json()
    assert got["assist"] is False and got["assist_why"] == S.OFF


def test_a_live_assist_session_goes_on_when_the_switch_is_turned_off(client):
    """Decided: the switch is read at a start; a session started while it was on keeps Assist mode until it ends."""
    a = _start(client, mode="assist").json()
    sid = a["session"]["id"]
    assert client.put("/api/settings", json={"values": {"assistant.enabled": False}}).status_code == 200
    out = _say(client, sid, 1, "none", text="what's overdue").json()
    assert out["turn"]["how"] == "matched" and out["focus"]["n"] == 1
    assert client.post("/api/assistant/focus", json={"session_id": sid, "task_id": 6, "by": "open"}).json()["status"] == "ok"


def test_assistant_enabled_is_a_settings_key_on_when_absent(capsys, monkeypatch, tmp_path):
    import yaml
    from pathlib import Path
    from factotum import __main__ as M
    k = "assistant.enabled"
    assert k in C.SETTINGS_KEYS and C.DEFAULTS[k] is True and C.value({}, k) is True
    assert k in C.ON_WHEN_NEW and k not in C.PAID_SWITCHES and C.OLD_DEFAULTS[k] is False
    root = Path(__file__).resolve().parent.parent
    for p in ("config/factotum.starter.yaml", "tests/fixtures/factotum.fixture.yaml"):     # the example: test_stage3 checks every key
        assert yaml.safe_load((root / p).read_text())["assistant"]["enabled"] is True, p
    assert C.setting_problem(k, "yes") is not None and C.setting_problem(k, False) is None
    y = tmp_path / "mine.yaml"
    y.write_text("owner: {timezone: UTC}\n")
    monkeypatch.setattr(C, "DEFAULT_CONFIG_PATHS", [y])
    monkeypatch.delenv("FACTOTUM_CONFIG", raising=False)
    monkeypatch.setenv("FACTOTUM_DB", str(tmp_path / "none.db"))
    M.main(["effective", k])
    now = capsys.readouterr().out
    M.main(["effective", k, "--as-before"])
    before = capsys.readouterr().out
    line = lambda s: next(x for x in s.splitlines() if x.startswith(k))     # noqa: E731
    assert line(now).split()[1:] == ["true", "default"] and line(before).split()[1:] == ["false", "default"]


# --- the reply route, a choice question, the chat routes ----------------------------------------------------------------------

def test_the_reply_route_passes_the_assistants_tags_on_and_notes_them(client):
    from factotum.aloud.assistant import Reply
    a = _start(client, mode="assist", task_id=6).json()
    sid, tok, ft = a["session"]["id"], a["page_token"], a["focus"]["token"]
    r = Reply(5)
    r.add({"text": "The plants.", "id": None, "part": "reply", "focus": ft})
    r.add({"text": "Plain words.", "id": None, "part": "reply"})
    r.final = {"question": None, "tray": None, "pass": None}
    r.done = True

    class Fake:
        def reply(self, s, q):
            return r if (s, q) == (sid, 5) else None
    client.app.state.assistant = Fake()
    got = client.get("/api/aloud/reply", params={"session_id": sid, "seq": 5}).json()
    assert got["sentences"] == [{"id": None, "part": "reply", "text": "The plants.", "focus": ft},
                                {"id": None, "part": "reply", "text": "Plain words."}]
    api_said = client.app.state.aloud_said
    assert api_said["sid"] == sid and api_said["tokens"][ft]["focus"] is True


def test_a_choice_question_is_sent_with_its_names_marked_and_no_yes_or_no(client):
    a = _start(client, mode="assist").json()
    sid = a["session"]["id"]
    c = connect(client.db)
    begin_write(c)
    q = A.ask_choice(c, client.app.state.cfg, sid, 7, [{"task": 5}, {"task": 6}])
    c.commit()
    c.close()
    from factotum.aloud.assistant import Reply
    r = Reply(7)
    r.final = {"question": {"seq": 7, "ask": q["ask"], "kind": "choice"}, "tray": None, "pass": None}
    r.done = True

    class Fake:
        def reply(self, s, n):
            return r
    client.app.state.assistant = Fake()
    got = client.get("/api/aloud/reply", params={"session_id": sid, "seq": 7}).json()
    assert got["question"] == {"seq": 7, "ask": q["ask"], "kind": "choice", "from_others": ["names"]}


def test_a_voice_sessions_thread_cannot_be_deleted_through_chat(client):
    """Item 5e: the session's own thread is read-only on every Chat route that names a thread."""
    a = _start(client, mode="assist").json()
    sid = a["session"]["id"]
    _say(client, sid, 1, "none", text="what's overdue")
    tid = _row(client, sid)["thread_id"]
    assert tid is not None
    r = client.delete(f"/api/chat/threads/{tid}", headers={"Content-Type": "application/json"})
    assert r.status_code == 409 and client.app.state.conn.execute("SELECT COUNT(*) FROM chat_messages WHERE thread_id = ?", (tid,)).fetchone()[0] > 0
    assert client.post("/api/chat/turn", json={"thread_id": tid, "text": "hi"}).status_code == 409
    assert client.get(f"/api/chat/threads/{tid}").status_code == 200          # reading it is fine
    assert all(t["id"] != tid for t in client.get("/api/chat/threads").json()["threads"])
    other = chat.new_thread(client.app.state.conn, "plain")
    client.app.state.conn.commit()
    assert client.delete(f"/api/chat/threads/{other}", headers={"Content-Type": "application/json"}).status_code == 200


# --- 5h: the turn's token reaches Assistant.begin ------------------------------------------------------------------------------

def test_a_claude_turn_holds_the_token_the_line_was_said_under(cfg, tmp_path, monkeypatch):
    p = tmp_path / "h.db"
    c = connect(p)
    init_db(c)
    world(c)
    sid = S.start(c, "Desk", mode="assist")[0]["id"]
    c.commit()
    begin_write(c)
    F.open_one(c, cfg, D, sid, 6, how="tap", by="page")
    c.commit()
    tok = F.current(c, cfg, D, sid)["token"]
    begin_write(c)
    t = S.open_turn(c, sid, 1, tok, "typed")
    c.commit()
    real = A.hand_off

    def hand_then_tap(*a, **k):
        h = real(*a, **k)
        w = connect(p)
        begin_write(w)
        F.open_one(w, cfg, D, sid, 5, how="tap", by="page")      # the focus moves before begin runs (no press: the worst case)
        w.commit()
        w.close()
        return h
    monkeypatch.setattr(A, "hand_off", hand_then_tap)
    got = {}

    class Asst:
        def why_not(self, *a, **k):
            return None

        def begin(self, **kw):
            got.update(kw)

        def running(self, *a):
            return False
    out = core.turn(str(p), cfg, D, session_id=sid, seq=1, presses=t["presses"], front=tok, by="typed",
                    text="tell me something about the weather tomorrow", sentences=True, assistant=Asst())
    assert out.claude == {"seq": 1} and got["token"] == tok != F.current(c, cfg, D, sid)["token"]
    c.close()


def test_the_say_route_holds_no_lock_across_the_turn(client, monkeypatch):
    """The say route holds commit_lock only to open the turn: a tap on another thread while core.turn runs lands at once."""
    import threading
    import time
    sid = _start(client, mode="assist").json()["session"]["id"]
    real, seen = core.turn, {}

    def during(*a, **k):
        got = {}
        t = threading.Thread(target=lambda: got.setdefault("r", client.post("/api/tray/ops", json={"ops": [
            {"put": "6:edit-name", "entry": {"task_id": 6, "op": "set", "fields": {"name": "Water the ferns"}, "label": "Rename"}}]})))
        t0 = time.monotonic()
        t.start()
        t.join(4)
        seen["tap"] = (got["r"].status_code if "r" in got else None, time.monotonic() - t0)
        return real(*a, **k)
    monkeypatch.setattr(api.aloud_core, "turn", during)
    r = _say(client, sid, 1, "none", text="what's overdue")
    assert seen["tap"][0] == 200 and seen["tap"][1] < 4
    assert r.status_code == 200 and r.json()["turn"]["what"] == "pressed"    # the tap counted a press: the turn wrote nothing


def test_heard_for_a_list_page_whose_cursor_moved_marks_nothing(client):
    a = _start(client, mode="assist").json()
    sid, tok = a["session"]["id"], a["page_token"]
    c = connect(client.db)
    c.execute("UPDATE aloud_sessions SET pending_walk_id = NULL WHERE id = ?", (sid,))
    c.commit()
    c.close()
    first = _say(client, sid, 1, "none", text="what's overdue").json()
    lst = first["reply"][0]["list"]
    c = connect(client.db)
    c.execute("UPDATE walk_items SET read_at = NULL WHERE walk_id = ?", (lst["walk_id"],))
    c.commit()
    c.close()
    _say(client, sid, 2, first["focus"]["token"], text="the second one")          # the list's cursor moves: its token is stale
    r = client.post("/api/assistant/heard", json={"session_id": sid, "page_token": tok, "token": lst["token"], "keys": lst["keys_said"]})
    assert r.json() == {"heard": False, "focus": False, "keys": [], "why": "moved"}
    c = connect(client.db)
    read = {k for (k,) in c.execute("SELECT key FROM walk_items WHERE walk_id = ? AND read_at IS NOT NULL", (lst["walk_id"],))}
    assert read == {lst["keys_said"][1]}                     # only what the typed "second one" counted itself, nothing of the report
    c.close()


def test_core_gives_a_more_page_its_walks_token(cfg, tmp_path):
    """Item 5c at its source: `assist.take`'s answer for "more" names the working list's token (the route never fills it)."""
    p = tmp_path / "m.db"
    c = connect(p)
    init_db(c)
    world(c)
    for i in range(10, 16):
        mk(c, i, name=f"Overdue errand {i}", hard=1, due="2026-11-15")
    sid = S.start(c, "Desk", mode="assist")[0]["id"]
    c.commit()

    def say(seq, words):
        cur = F.current(c, cfg, D, sid)
        front = cur["token"] if cur else "none"
        begin_write(c)
        t = S.open_turn(c, sid, seq, front, "typed")
        c.commit()
        return core.turn(str(p), cfg, D, session_id=sid, seq=seq, presses=t["presses"], front=front, by="typed", text=words)
    say(1, "what's overdue")
    out = say(2, "more")
    w = c.execute("SELECT id, cursor_rev FROM walks WHERE id = ?", (out.list["walk_id"],)).fetchone()
    assert out.list["token"] == f"{w[0]}.{w[1]}"
    c.close()


# --- fix round 1 ------------------------------------------------------------------------------------------------------------

def test_a_dropped_say_in_assist_mode_carries_no_review_view(client):
    """Item 5d on every answer: an old seq (a retry) of a session in Assist mode answers no Review View; in Review mode it
    does, and a Review-only session's answer is today's."""
    a = _start(client, mode="assist").json()
    sid = a["session"]["id"]
    _say(client, sid, 1, "none", text="what's overdue")
    again = _say(client, sid, 1, "none", text="what's overdue").json()
    assert again["turn"]["what"] == "old" and again["pass"] is None and again["focus"]["n"] == 1 and set(again) >= {"walk", "revs"}
    client.post("/api/assistant/review", json={"session_id": sid})
    old = _say(client, sid, 1, "t:1", text="keep").json()
    assert old["turn"]["what"] == "old" and old["pass"] is not None
    sid2 = _start(client).json()["session"]["id"]
    _say(client, sid2, 1, "t:1", text="keep")
    plain = _say(client, sid2, 1, "t:1", text="keep").json()
    assert set(plain) == REVIEW_SAY_KEYS and plain["pass"] is not None


FOREIGN = ("aloud-keeper", "aloud-job")       # threads that are not the request's: a keeper's look, a warm or a stop of an earlier answer


def _counting(monkeypatch, client):
    """Connections opened and statements run by the threads that serve a request, from now on. A connection opened on a
    thread named in FOREIGN is not counted, nor are its statements: a keeper (this app's, or an earlier test's still ticking
    in this process) looks on its own connection every `tick_s` while a session is live, and before this fix a look that fell
    inside the counted say tipped the pin (the whole-stage review measured 43 and 30 connections). The jobs an earlier answer
    started are joined first."""
    for t in list(client.app.state.aloud_jobs):
        t.join(10)
    stats = {"conns": 0, "stmts": 0, "jobs": []}      # jobs: names of aloud-job threads that opened a connection (never counted)
    real = sqlite3.connect

    def counting(*a, **k):
        c = real(*a, **k)
        name = threading.current_thread().name
        if name in FOREIGN:
            if name == "aloud-job":
                stats["jobs"].append(name)
            return c
        stats["conns"] += 1
        c.set_trace_callback(lambda s: stats.__setitem__("stmts", stats["stmts"] + 1))
        return c
    monkeypatch.setattr(sqlite3, "connect", counting)
    return stats


def _busy_keepers(client):
    """This app's keeper replaced by one that looks every 5 ms, and a second one on the same file as an earlier test's would
    be: both tick through the counted says (each look opens a connection), which the count must not see."""
    from factotum.aloud import keep
    client.app.state.keeper.stop()
    ks = [keep.Keeper(client.db, lambda: [client.app.state.voice, client.app.state.ear], lambda: client.app.state.cfg, tick_s=0.005)
          for _ in range(2)]
    for k in ks:
        k.begin()
    client.app.state.keeper = ks[0]
    return ks


def test_a_review_only_say_pays_only_for_the_session_thread(client, monkeypatch):
    """Item 4: a say of a session started with no mode reads no strip, opens no connection for Assist mode's extras and does
    not read the session's mode again; what it costs beyond 1926a2c is the session thread's record write (one connection:
    its three pragmas, BEGIN, two reads, two inserts, COMMIT). Pinned on this world against counts measured at 1926a2c."""
    from factotum.aloud import convo
    sid = _start(client).json()["session"]["id"]
    strips, reads = [], []
    monkeypatch.setattr(convo, "strip", lambda *a, **k: strips.append(1) or [])
    monkeypatch.setattr(core, "_mode", lambda *a, **k: reads.append(1) or ("review", False))
    _say(client, sid, 1, T.front_seen(connect(client.db), client.app.state.cfg, D), text="keep")      # the thread is made here
    front = T.front_seen(connect(client.db), client.app.state.cfg, D)
    keepers = _busy_keepers(client)
    looks = []
    monkeypatch.setattr(keepers[1], "tick", lambda real=keepers[1].tick: looks.append(1) or real())
    stats = _counting(monkeypatch, client)
    n0 = len(looks)
    out = _say(client, sid, 2, front, text="keep").json()
    assert out["turn"]["how"] == "matched" and strips == [] and reads == []
    _jobs(client)                                                      # a job the say started has opened its connection by now
    typed = dict(stats)
    assert stats["jobs"] == [], "a Review-only typed say did database work on an aloud-job thread"
    typed.pop("jobs")
    assert typed == {"conns": 6, "stmts": TYPED_STMTS}, typed          # 1926a2c: 5 connections, 9 statements fewer
    ear = client.app.state.ear = type("E", (), {"hear": lambda self, pcm, rate=16000: __import__("factotum.speech", fromlist=["Heard"]).Heard("keep", -0.2, 600, 120),
                                              "touch": lambda self: None, "warm": lambda self: {}, "stop": lambda self: None, "last_error": None})()
    assert ear is not None
    front = T.front_seen(connect(client.db), client.app.state.cfg, D)
    stats.update(conns=0, stmts=0, jobs=[])
    import base64
    out = _say(client, sid, 3, front, pcm=base64.b64encode(bytes(3200)).decode()).json()
    assert out["turn"]["how"] == "matched" and {k: v for k, v in stats.items() if k != "jobs"} == {"conns": 6, "stmts": VOICE_STMTS}, dict(stats)
    for k in keepers:
        k.stop()
    assert len(looks) > n0                                             # the keepers did look while the says were counted


TYPED_STMTS = 265                        # this test's own path; the same say at 1926a2c costs 9 fewer and one connection fewer (the record write)
                                         # +10: Review's source and counts each read `followups` once (1f, Task 1; 255 before)
VOICE_STMTS = 155                        # likewise: 9 more than 1926a2c, one connection more
                                         # +6: Review's source and counts each read `followups` once (1f, Task 1; 149 before)


def test_a_tap_or_a_switch_drops_the_open_claude_turn(client, monkeypatch):
    """M9: a focus tap and the switch back to Review drop the session's open Claude turn (the process first), after the
    route's commit, outside every lock; the tap answers at once."""
    from aloud_fakes import FakeClaude
    from factotum.aloud import assistant as AS
    assert client.put("/api/settings", json={"values": {"review.aloud.sentences": True}}).status_code == 200
    for route in ("focus", "review"):
        fake = FakeClaude([[{"delta": "Let me look"}, {"hang": True}]])
        client.app.state.assistant = AS.Assistant(client.db, lambda: client.app.state.cfg, lambda: None, lambda: "af_test",
                                                  popen_=fake, killpg_=fake.killpg)
        a = _start(client, mode="assist", task_id=6).json()
        sid = a["session"]["id"]
        out = _say(client, sid, 1, a["focus"]["token"], text="tell me something about the weather tomorrow").json()
        assert out["claude"] == {"seq": 1}
        assert _wait(lambda: fake.lines and fake.procs)
        body = {"session_id": sid, "task_id": 5, "by": "open"} if route == "focus" else {"session_id": sid}
        assert client.post(f"/api/assistant/{route}", json=body).status_code == 200
        _jobs(client)
        assert fake.procs[0].returncode is not None, route                 # the process went
        assert S.claude_turn(client.app.state.conn, sid) is None, route    # and the turn on the row
        client.app.state.assistant.end("closed", final=True)
        client.app.state.assistant = None


def _wait(fn, limit=20.0):
    import time
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if fn():
            return True
        time.sleep(0.05)
    return False


def test_the_twin_is_said_once_per_session_in_assist_mode(client):
    """M3: a model turn that failed for a dead login says the twin at its end; the next sentence the model cannot take goes
    to the ladder's ordinary words, not the twin again."""
    from aloud_fakes import FakeClaude
    from factotum.aloud import assistant as AS
    assert client.put("/api/settings", json={"values": {"review.aloud.sentences": True}}).status_code == 200
    fake = FakeClaude([[{"auth": True}]])
    client.app.state.assistant = AS.Assistant(client.db, lambda: client.app.state.cfg, lambda: None, lambda: "af_test",
                                              popen_=fake, killpg_=fake.killpg)
    try:
        a = _start(client, mode="assist", task_id=6).json()
        sid = a["session"]["id"]
        out = _say(client, sid, 1, a["focus"]["token"], text="tell me something about the weather tomorrow").json()
        r = client.app.state.assistant.reply(sid, 1)
        assert _wait(lambda: r.wait(0, 0.1)["done"])
        got = client.get("/api/aloud/reply", params={"session_id": sid, "seq": 1}).json()
        assert AS.SAID["no_claude_assist"] in [x["text"] for x in got["sentences"]]
        assert _wait(lambda: _row(client, sid)["claude_seq"] is None and connect(client.db).execute(
            "SELECT what FROM aloud_turns WHERE session_id = ? AND seq = 1", (sid,)).fetchone()[0] == "no_claude")
        tok = _cur(client, sid)["token"]
        nxt = _say(client, sid, 2, tok, text="and what about the day after tomorrow").json()
        said = " ".join(x["text"] for x in nxt["reply"])
        assert AS.SAID["no_claude_assist"] not in said and nxt["turn"]["what"] in ("missed_a", "missed_b"), nxt["turn"]
    finally:
        client.app.state.assistant.end("closed", final=True)
        client.app.state.assistant = None


def test_rejected_is_always_a_list_and_not_said_has_its_own_key(client, monkeypatch):
    """Item 7a: a session-thread row whose `rejected` holds {seq, not_said} reaches no reader as an object."""
    from factotum.aloud import convo
    c = client.app.state.conn
    tid = chat.new_thread(c, "Spoken session", origin="assistant")
    c.execute("INSERT INTO chat_messages (thread_id, role, text, rejected_json, created_at, via) VALUES (?, 'assistant', 'x', ?, '2026-11-19', 'aloud')",
              (tid, json.dumps({"seq": 3, "not_said": ["Held back."]})))
    c.execute("INSERT INTO chat_messages (thread_id, role, text, rejected_json, created_at) VALUES (?, 'assistant', 'y', ?, '2026-11-19')",
              (tid, json.dumps([{"op": "done", "why": "no"}])))
    c.commit()
    msgs = client.get(f"/api/chat/threads/{tid}").json()["messages"]
    assert msgs[0]["rejected"] == [] and msgs[0]["not_said"] == ["Held back."]
    assert msgs[1]["rejected"] == [{"op": "done", "why": "no"}] and "not_said" not in msgs[1]
    sid = _start(client, mode="assist").json()["session"]["id"]
    monkeypatch.setattr(convo, "strip", lambda conn, s, n=4: [{"seq": 1, "said": "z", "others": True,
                                                              "rejected": {"seq": 1, "not_said": ["Held."]}},
                                                             {"seq": 2, "said": "w", "others": False}])
    st = client.get("/api/assistant/strip").json()
    assert st["session_id"] == sid and st["strip"][0]["rejected"] == [] and st["strip"][0]["not_said"] == ["Held."]
    assert "rejected" not in st["strip"][1] and st["from_others"] == ["said"]


def test_the_focus_route_builds_its_clips_after_the_commit(client, monkeypatch):
    """M7: the line's clips are asked for with no transaction open on the shared connection (after the commit)."""
    seen = []
    real = api.aloud_clips.reply_parts

    def watch(texts):
        seen.append(client.app.state.conn.in_transaction)
        return real(texts)
    monkeypatch.setattr(api.aloud_clips, "reply_parts", watch)
    a = _start(client, mode="assist").json()
    r = client.post("/api/assistant/focus", json={"session_id": a["session"]["id"], "task_id": 6, "by": "open", "page_token": a["page_token"]})
    assert r.json()["clips"] and seen and not any(seen)        # never while the route's write is open


def test_the_said_record_is_bounded_and_goes_with_its_session(client):
    """M11: at most api.SAID_TOKENS_KEPT (64) tokens of the live session, the newest; a new start (a takeover) and the
    session's stop clear it; one session's record never marks another's keys."""
    a = _start(client, mode="assist").json()
    sid = a["session"]["id"]
    first = _say(client, sid, 1, "none", text="what's overdue").json()["reply"][0]["list"]
    note = client.app.state.aloud_note_said
    for i in range(2000):
        note(sid, f"{900000 + i}.0", keys=[f"t:{i}"])
    rec = client.app.state.aloud_said
    assert api.SAID_TOKENS_KEPT == 64 and rec["sid"] == sid and len(rec["tokens"]) == 64
    assert list(rec["tokens"])[-1] == "901999.0" and first["token"] not in rec["tokens"]
    b = _start(client, mode="assist").json()                  # a takeover: the old record is gone
    sid2 = b["session"]["id"]
    assert client.app.state.aloud_said == {}
    note(sid, first["token"], keys=first["keys_said"])         # a late note for the old session ...
    note(sid2, "1.0")
    r = client.post("/api/assistant/heard", json={"session_id": sid2, "page_token": b["page_token"],
                                                   "token": first["token"], "keys": first["keys_said"]})
    assert r.json()["heard"] is False and r.json()["why"] == "not_said"     # ... never marks the new one's keys
    client.post("/api/aloud/stop", json={"session_id": sid2, "why": "stopped"})
    assert client.app.state.aloud_said == {}


def test_a_page_token_over_200_characters_is_refused_unhashed(client, monkeypatch):
    a = _start(client, mode="assist", task_id=6).json()
    hashed = []
    real = api._token_hash
    monkeypatch.setattr(api, "_token_hash", lambda t: hashed.append(len(t)) or real(t))
    r = client.post("/api/assistant/heard", json={"session_id": a["session"]["id"], "page_token": "x" * 201, "token": a["focus"]["token"]})
    assert r.status_code == 409 and r.json()["why"] == "not_holder" and hashed == []


def test_a_session_with_no_hash_is_held_by_no_page(client):
    """M16: a session started with a mode but no page token's hash (the terminal's) is held by no page: heard is refused and a
    focus tap answers as remote whatever token it sends."""
    c = client.app.state.conn
    begin_write(c)
    sid = S.start(c, "terminal", mode="assist")[0]["id"]
    c.commit()
    for t in ("", "anything", "x" * 43):
        r = client.post("/api/assistant/heard", json={"session_id": sid, "page_token": t, "token": "1.0"})
        assert r.status_code == 409 and r.json()["why"] == "not_holder", t
    f = client.post("/api/assistant/focus", json={"session_id": sid, "task_id": 6, "by": "open", "page_token": "anything"}).json()
    assert f["remote"] is True


# --- survivors F15 and F16 of stage 2A's reviews (stage 2B, Task 4) ----------------------------------------------------------

def test_the_walk_marks_task_names_as_others_text(client):
    """F15: `GET /api/assistant/walk` carries `from_others: ["names"]` when a list's rows are drawn (a task's name may be a
    stranger's mail subject) and `[]` when none are."""
    a = _start(client, mode="assist").json()
    sid = a["session"]["id"]
    assert client.get("/api/assistant/walk").json()["from_others"] == []            # no walk yet: no rows
    out = _say(client, sid, 1, "none", text="what's overdue").json()
    wk = client.get("/api/assistant/walk").json()
    assert wk["working"]["rows"] and wk["from_others"] == ["names"], wk
    client.post("/api/aloud/stop", json={"session_id": sid, "why": "stopped"})
    b = _start(client, mode="assist", task_id=6).json()                              # a walk of one task: no list rows
    wk = client.get("/api/assistant/walk").json()
    assert wk["kind"] == "one" and not (wk["working"] or {}).get("rows") and not (wk["pending"] or {}).get("rows") and wk["from_others"] == []
    assert out["walk"]["kind"] == "list" and b["session"]["id"] != sid


def test_the_said_record_keeps_at_most_max_items_keys_a_token(client):
    """F16: one token's noted keys are cut at `walk.MAX_ITEMS` (500): a heard report for a key past the cap is not marked
    (answered `moved`, nothing read), one inside it is."""
    a = _start(client, mode="assist").json()
    sid, tok = a["session"]["id"], a["page_token"]
    page = _say(client, sid, 1, "none", text="what's overdue").json()["reply"][0]["list"]
    real = page["keys_said"]
    assert real and walk.MAX_ITEMS == 500
    note = client.app.state.aloud_note_said
    note(sid, page["token"], keys=real + [f"x:{i}" for i in range(700)])
    kept = client.app.state.aloud_said["tokens"][page["token"]]["keys"]
    assert len(kept) <= walk.MAX_ITEMS and "x:600" not in kept and "x:0" in kept, len(kept)
    r = client.post("/api/assistant/heard", json={"session_id": sid, "page_token": tok, "token": page["token"], "keys": ["x:600"]}).json()
    assert r == {"heard": False, "focus": False, "keys": [], "why": "moved"}
    r = client.post("/api/assistant/heard", json={"session_id": sid, "page_token": tok, "token": page["token"], "keys": real[:1]}).json()
    assert r["heard"] is True and r["keys"] == real[:1]
