"""The assistant, stage 3, Task 4: the holding place's routes (design §5.12, §5.16; Planner's calls 15, 16, 21, 22). Accept,
discard and their undo are a hand's presses, compare-and-set on the card's `rev` (409 when stale); the heard report comes
only from the page that holds the session (409 not_holder) and is no press; the list and `next` read only; `/c/<id>` is the
page; `revs.cards` moves when a card does; and no tool on any surface reaches a card's decision."""
import inspect
import json
import re
from pathlib import Path

import pytest

from test_assist_step import app_client  # noqa: F401 — the fixture by name
from test_assist_api import client  # noqa: F401 — the fixture by name
from test_assist_turn import D, NOW, Sess, _days, db, world  # noqa: F401 — fixtures by name

from factotum import api, batches, cards, mcp_server as M
from factotum.db import begin_write, connect


def make_card(s, title="Draft the budget table", *, due=None, said=False):
    c = connect(s.db)
    begin_write(c)
    cid = cards.make(c, "task", title=title, body={"name": title, **({"due": due} if due else {})}, made_by="assistant",
                     cfg=s.cfg, session_id=s.sid, turn_seq=1, now=NOW)
    if said:
        c.execute("UPDATE aloud_sessions SET card_said_json = ? WHERE id = ?", (json.dumps({"id": cid, "seq": 1, "say": "carded"}), s.sid))
    c.commit()
    c.close()
    return cid


def presses(s):
    return s.row()["presses"]


def card(s, cid):
    return s.read(cards.get, cid)


def test_accept_route_is_one_batch_and_counts_a_press_first(app_client, monkeypatch):
    s, client, ptok = app_client
    cid = make_card(s, due="2026-11-20")
    p0 = presses(s)
    seen = []
    real = cards.accept

    def spy(*a, **kw):
        seen.append(presses(s))                                  # the press is counted before the batch is written
        return real(*a, **kw)
    monkeypatch.setattr(cards, "accept", spy)
    b0 = s.read(lambda c: c.execute("SELECT COUNT(*) FROM batches").fetchone()[0])
    r = client.post(f"/api/cards/{cid}/accept", json={"rev": 1})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "made" and seen == [p0 + 1] and presses(s) == p0 + 1
    assert body["card"]["state"] == "accepted" and body["from_others"] == ["title", "body"]
    assert s.read(lambda c: c.execute("SELECT COUNT(*) FROM batches").fetchone()[0]) == b0 + 1
    t = s.read(lambda c: dict(c.execute("SELECT * FROM tasks WHERE id = ?", (body["task_id"],)).fetchone()))
    assert t["name"] == "Draft the budget table" and t["due"] == "2026-11-20" and t["source"] == "Assistant"
    cause = json.loads(s.read(lambda c: c.execute("SELECT cause_json FROM batches WHERE id = ?", (body["batch_id"],)).fetchone()[0]))
    assert cause == {"card": cid, "applied_by": "tap", "session": s.sid}
    r = client.post(f"/api/cards/{cid}/accept", json={"rev": body["card"]["rev"]})
    assert r.status_code == 409 and r.json()["why"] == "not_waiting"
    cid2 = make_card(s, title="Book the van")
    r = client.post(f"/api/cards/{cid2}/accept", json={"rev": 7})
    assert r.status_code == 409 and r.json()["why"] == "stale" and card(s, cid2)["state"] == "waiting"
    r = client.post(f"/api/cards/{cid2}/accept", json={"rev": 1, "draft": {"name": "Book the big van", "effort": "S"}})
    assert r.status_code == 200
    t = s.read(lambda c: dict(c.execute("SELECT * FROM tasks WHERE id = ?", (r.json()["task_id"],)).fetchone()))
    assert t["name"] == "Book the big van" and t["effort"] == "S"                     # the owner's draft, through clean_draft
    assert client.post("/api/cards/9999/accept", json={"rev": 1}).status_code == 404


def test_discard_and_undo_routes(app_client):
    s, client, ptok = app_client
    cid = make_card(s)
    p0 = presses(s)
    r = client.post(f"/api/cards/{cid}/discard", json={"rev": 1})
    assert r.status_code == 200 and r.json()["card"]["state"] == "discarded" and presses(s) == p0 + 1
    assert client.post(f"/api/cards/{cid}/discard", json={"rev": 2}).json()["why"] == "not_waiting"
    r = client.post(f"/api/cards/{cid}/undo", json={"rev": 1})
    assert r.status_code == 409 and r.json()["why"] == "stale"
    r = client.post(f"/api/cards/{cid}/undo", json={"rev": 2})
    assert r.status_code == 200 and r.json()["card"]["state"] == "waiting" and r.json()["undone_batch"] is None
    assert presses(s) >= p0 + 3                                  # each a press, the refused ones too (counted first)
    r = client.post(f"/api/cards/{cid}/undo", json={"rev": 3})
    assert r.status_code == 409 and r.json()["why"] == "nothing_to_undo"
    acc = client.post(f"/api/cards/{cid}/accept", json={"rev": 3}).json()
    r = client.post(f"/api/cards/{cid}/undo", json={"rev": acc["card"]["rev"]})
    assert r.status_code == 200 and r.json()["undone_batch"] == acc["batch_id"] and r.json()["card"]["state"] == "waiting"
    assert s.read(lambda c: c.execute("SELECT status FROM tasks WHERE id = ?", (acc["task_id"],)).fetchone()[0]) == "dropped"


def test_heard_only_from_the_holding_page(app_client):
    s, client, ptok = app_client
    _seq0(s)
    cid = make_card(s)
    _say_v(client, s, "what's waiting")                            # said to this page in a tagged clip
    other = make_card(s, title="Not said")
    p0 = presses(s)
    r = client.post(f"/api/cards/{cid}/heard", json={"session_id": s.sid, "page_token": "x" * 40})
    assert r.status_code == 409 and r.json()["why"] == "not_holder" and card(s, cid)["heard_at"] is None
    r = client.post(f"/api/cards/{other}/heard", json={"session_id": s.sid, "page_token": ptok})
    assert r.status_code == 409 and r.json()["why"] == "not_said" and card(s, other)["heard_at"] is None
    r = client.post(f"/api/cards/{cid}/heard", json={"session_id": s.sid, "page_token": ptok})
    assert r.status_code == 200 and r.json() == {"heard": True, "why": None} and card(s, cid)["heard_at"] is not None
    assert presses(s) == p0                                      # not a press
    client.post("/api/aloud/stop", json={"session_id": s.sid, "why": "stopped"})
    cid3 = make_card(s, said=True)
    r = client.post(f"/api/cards/{cid3}/heard", json={"session_id": s.sid, "page_token": ptok})
    assert r.status_code == 409 and card(s, cid3)["heard_at"] is None


def _traced(monkeypatch):
    """Every statement run on a connection the routes open (`api.connect`) and on the shared one."""
    seen = []
    real = api.connect

    def connect_(*a, **kw):
        c = real(*a, **kw)
        c.set_trace_callback(seen.append)
        return c
    monkeypatch.setattr(api, "connect", connect_)
    return seen


def test_cards_list_marks_the_card_just_said_and_others(app_client, monkeypatch):
    s, client, ptok = app_client
    a = make_card(s, title="Book the van")
    b = make_card(s, title="Order the cake", said=True)
    seen = _traced(monkeypatch)
    client.app.state.conn.set_trace_callback(seen.append)
    try:
        r = client.get("/api/cards")
    finally:
        client.app.state.conn.set_trace_callback(None)
    assert r.status_code == 200
    body = r.json()
    assert body["from_others"] == ["title", "body"]
    assert [(x["id"], x["title"], x["just_said"], x["state"], x["said"]) for x in body["cards"]] == \
        [(a, "Book the van", False, "waiting", False), (b, "Order the cake", True, "waiting", False)]
    assert set(body["cards"][0]) == {"id", "kind", "state", "title", "body", "made_at", "rev", "said", "just_said"}
    assert seen and not any(re.match(r"\s*(INSERT|UPDATE|DELETE|BEGIN)", x, re.I) for x in seen), seen
    assert client.get("/api/cards?state=discarded").status_code == 400


def test_next_reads_only(app_client, monkeypatch):
    """Stage 4 (Planner's call 11): `next` answers findings only, of the session, not yet said; a task card is said by the turn
    that makes it, never at a gap (the pin changed from stage 3's "what's waiting" over task cards)."""
    from test_findings import make_finding
    s, client, ptok = app_client
    a = make_card(s, title="Book the van")
    f = make_finding(s)
    before = (s.row()["card_said_json"], card(s, a), card(s, f))
    seen = _traced(monkeypatch)
    r = client.get(f"/api/cards/next?session_id={s.sid}")
    assert r.status_code == 200
    body = r.json()
    assert body["card"]["id"] == f and body["from_others"] == ["title", "say"]
    assert body["say"].startswith("Your lookup about ") and all(x["card"] == f for x in body["clips"])
    assert (s.row()["card_said_json"], card(s, a), card(s, f)) == before
    assert not any(re.match(r"\s*(INSERT|UPDATE|DELETE|BEGIN)", x, re.I) for x in seen), seen
    assert client.get("/api/cards/next?session_id=abc").status_code == 400
    assert client.get(f"/api/cards/next?session_id={s.sid + 50}").status_code == 409


def test_the_card_page_is_served_and_routes_are_classified(app_client):
    s, client, ptok = app_client
    r = client.get("/c/5")
    assert r.status_code == 200 and r.text == client.get("/t/5").text and "<html" in r.text.lower()
    for route in (("POST", "/api/cards/{card_id}/accept"), ("POST", "/api/cards/{card_id}/discard"), ("POST", "/api/cards/{card_id}/undo")):
        assert route in api.PRESS_ROUTES and route not in api.NOT_PRESS, route
    assert ("POST", "/api/cards/{card_id}/heard") in api.NOT_PRESS and ("POST", "/api/cards/{card_id}/heard") not in api.PRESS_ROUTES


def test_revs_cards_moves_when_a_card_changes(app_client):
    s, client, ptok = app_client

    def now():
        return client.get("/api/assistant/now").json()
    n0 = now()
    assert n0["revs"]["cards"] == 0 and n0["card"] is None
    cid = make_card(s, said=True)
    n1 = now()
    assert n1["revs"]["cards"] not in (0, n0["revs"]["cards"]) and n1["card"] == {"id": cid}
    acc = client.post(f"/api/cards/{cid}/accept", json={"rev": 1}).json()
    n2 = now()
    assert n2["revs"]["cards"] != n1["revs"]["cards"] and n2["card"] is None
    c = connect(s.db)
    batches.undo(c, acc["batch_id"])                             # History's undo: the card waits again, with no write to it
    c.close()
    assert now()["revs"]["cards"] != n2["revs"]["cards"]


def test_nothing_reaches_a_card_but_the_owner():
    """No tool on any surface (the aloud mode, the connector, the skill, a chat turn) accepts, discards or takes back a card:
    no tool names a card, and the only callers of `cards.accept`, `cards.discard` and `cards.undo_decision` are the page's
    routes and the owner's own words in a voice turn (`aloud.assist`); `add_task` only makes one."""
    for t in M.TOOLS:
        assert "card" not in t["name"], t["name"]
        assert not re.search(r"\b(accept|discard|take back|undo)\w*\W+(?:\w+\W+){0,2}cards?\b", t["description"], re.I), t["name"]
    root = Path(api.__file__).resolve().parent
    callers = set()
    for p in root.rglob("*.py"):
        src = p.read_text(encoding="utf-8")
        if re.search(r"\bcards\.(accept|discard|undo_decision)\(", src):
            callers.add(p.relative_to(root).as_posix())
    assert callers == {"api.py", "aloud/assist.py"}, callers
    src = inspect.getsource(M.add_task) + inspect.getsource(__import__("factotum.aloud.assist", fromlist=["x"]).model_add)
    assert not re.search(r"cards\.(accept|discard|undo_decision)", src)


def test_the_undo_route_keeps_a_task_changed_since_the_accept(app_client):
    """Follow-up item 2: the card's undo route asks the voice's own check (`assist.card_changed`): an accepted card whose task
    was renamed since is not taken back (409 changed, nothing dropped); once the rename is undone in History, it is."""
    s, client, ptok = app_client
    cid = make_card(s)
    acc = client.post(f"/api/cards/{cid}/accept", json={"rev": 1}).json()
    c = connect(s.db)
    bid = batches.apply(c, [{"op": "set", "task_id": acc["task_id"], "fields": {"name": "Draft the big budget table"}}], "ui", D)["batch_id"]
    c.close()
    r = client.post(f"/api/cards/{cid}/undo", json={"rev": acc["card"]["rev"]})
    assert r.status_code == 409 and r.json()["why"] == "changed" and r.json()["detail"]
    assert card(s, cid)["state"] == "accepted"
    assert s.read(lambda x: x.execute("SELECT status FROM tasks WHERE id = ?", (acc["task_id"],)).fetchone()[0]) == "open"
    assert not client.app.state.conn.in_transaction
    c = connect(s.db)
    batches.undo(c, bid)
    c.close()
    r = client.post(f"/api/cards/{cid}/undo", json={"rev": acc["card"]["rev"]})
    assert r.status_code == 200 and r.json()["status"] == "undone" and card(s, cid)["state"] == "waiting"


# --- the card tag (the page's heard report of a card said by voice) --------------------------------------------------------

CARD_TAGGED = {"id", "part", "text", "card"}


def _say_v(client, s, words):
    """A spoken turn through the say route (the ear stood in): nothing is counted heard by it."""
    s.seq += 1
    cur = s.cur()
    client.app.state.ear = _Ear(words)
    return client.post("/api/aloud/say", json={"session_id": s.sid, "seq": s.seq, "front": cur["token"] if cur else "none", "pcm": _pcm()})


def _seq0(s):
    s.seq = s.read(lambda c: c.execute("SELECT turn_seq FROM aloud_sessions WHERE id = ?", (s.sid,)).fetchone()[0])


def test_whats_waiting_tags_the_cards_clips_and_heard_lets_accept_act(app_client):
    s, client, ptok = app_client
    _seq0(s)
    a = make_card(s, title="Book the van")
    make_card(s, title="Order the cake")
    r = _say_v(client, s, "what's waiting")
    assert r.status_code == 200, r.text
    clips = r.json()["reply"]
    assert card(s, a)["heard_at"] is None
    said = cards_words(s, a, "waiting")
    mine = [x for x in clips if x["text"] in said]
    assert mine and all(x.get("card") == a for x in mine)
    assert all("card" not in x for x in clips if x not in mine) and any(x not in mine for x in clips)      # "One more is waiting."
    assert all(set(x) <= CARD_TAGGED for x in mine)
    assert _say_v(client, s, "accept").json()["reply"][0]["text"] == "A card is waiting."     # not heard yet: said again
    assert card(s, a)["state"] == "waiting"
    r = client.post(f"/api/cards/{a}/heard", json={"session_id": s.sid, "page_token": ptok})
    assert r.status_code == 200 and r.json() == {"heard": True, "why": None} and card(s, a)["heard_at"] is not None
    r = _say_v(client, s, "accept")
    assert r.json()["turn"]["what"] == "accept" and card(s, a)["state"] == "accepted"
    assert not any("card" in x for x in r.json()["reply"])                  # the read-back says no card


def test_a_card_not_said_to_this_session_cannot_be_heard(app_client):
    s, client, ptok = app_client
    a = make_card(s, said=True)                                  # on the session row, but never said in a clip here
    r = client.post(f"/api/cards/{a}/heard", json={"session_id": s.sid, "page_token": ptok})
    assert r.status_code == 409 and r.json()["why"] == "not_said" and card(s, a)["heard_at"] is None


def test_a_spoken_accept_before_heard_says_the_card_again_tagged(app_client):
    s, client, ptok = app_client
    _seq0(s)
    a = make_card(s, title="Book the van")
    _say_v(client, s, "what's waiting")
    r = _say_v(client, s, "accept")
    assert r.status_code == 200, r.text
    clips = r.json()["reply"]
    assert clips and all(x.get("card") == a for x in clips) and card(s, a)["state"] == "waiting"


def cards_words(s, cid, say):
    from factotum.aloud import assist as A, clips as K
    return {t for _, t in K.reply_parts([A.card_words(card(s, cid), say)])}


def _pcm(n=3200):
    import base64
    return base64.b64encode(bytes(n)).decode("ascii")


class _Ear:
    """The listening model, stood in: every clip is heard as `words`, clearly."""
    last_error = None

    def __init__(self, words):
        self.words = words

    def hear(self, pcm):
        from factotum.speech import Heard
        return Heard(self.words, -0.2, 600, 120)

    def touch(self):
        pass

    def stop(self):
        pass


def test_the_models_card_is_tagged_on_the_reply_and_heard_lets_accept_act(client, tmp_path):
    """Through the reply route: the stand-in model calls add_task with words he did not say; the card's sentence comes tagged
    {card: id} (no other sentence is), the holding page reports it heard, and a spoken "accept" then makes the task."""
    from test_assist_page_api import _assistant, _done, _end, _tool
    from test_assist_api import _say, _start
    fake = _assistant(client, [])
    try:
        a = _start(client, mode="assist").json()
        sid, ptok = a["session"]["id"], a["page_token"]
        args = {"name_words": "Order new toner"}
        fake.turns = [[{"tool": "add_task", "input": args, "run": lambda: _tool(client, tmp_path, sid, "add_task", args)},
                       {"delta": "I added it."}, {"result": {}}]]
        out = _say(client, sid, 1, "none", text="we are out of toner so sort that out for me").json()
        rep = _done(client, sid, out["claude"]["seq"])
        cid = int(json.loads(client.get("/api/cards").text)["cards"][0]["id"])
        assert [x.get("card") for x in rep["sentences"]] == [cid]
        assert rep["sentences"][0]["text"] == "I've put that on a card. “Order new toner”. Say accept to add it."
        r = client.post(f"/api/cards/{cid}/heard", json={"session_id": sid, "page_token": ptok})
        assert r.status_code == 200 and r.json()["heard"] is True
        client.app.state.ear = _Ear("accept")
        cur = client.get("/api/assistant/now").json()
        tok = (_cur_token(client, sid) or "none")
        r = client.post("/api/aloud/say", json={"session_id": sid, "seq": 2, "front": tok, "pcm": _pcm()})
        assert r.status_code == 200 and r.json()["turn"]["what"] == "accept", r.text
        assert cards.get(client.app.state.conn, cid)["state"] == "accepted" and cur["card"] == {"id": cid}
    finally:
        _end(client, fake)


def test_a_card_sentence_not_said_is_not_tagged_and_cannot_be_heard(client, tmp_path):
    """A press while the model's turn runs: the turn is passed, the card's sentence is never said, so no clip is tagged and the
    page cannot report it heard (409 not_said)."""
    from test_assist_page_api import _assistant, _done, _end, _tool
    from test_assist_api import _say, _start
    fake = _assistant(client, [])
    try:
        a = _start(client, mode="assist").json()
        sid, ptok = a["session"]["id"], a["page_token"]
        args = {"name_words": "Order new toner"}

        def add_then_tap():
            got = _tool(client, tmp_path, sid, "add_task", args)
            c = connect(client.db)
            begin_write(c)
            from factotum.aloud import session as S
            S.pressed(c)
            c.commit()
            c.close()
            return got
        fake.turns = [[{"tool": "add_task", "input": args, "run": add_then_tap}, {"result": {}}]]
        out = _say(client, sid, 1, "none", text="we are out of toner so sort that out for me").json()
        rep = _done(client, sid, out["claude"]["seq"])
        assert not any("card" in x for x in rep["sentences"])
        cid = int(json.loads(client.get("/api/cards").text)["cards"][0]["id"])
        r = client.post(f"/api/cards/{cid}/heard", json={"session_id": sid, "page_token": ptok})
        assert r.status_code == 409 and r.json()["why"] == "not_said"
        assert cards.get(client.app.state.conn, cid)["heard_at"] is None
    finally:
        _end(client, fake)


def _cur_token(client, sid):
    from factotum.aloud import focus as F
    c = connect(client.db)
    try:
        cur = F.current(c, client.app.state.cfg, D, sid)
        return cur["token"] if cur else None
    finally:
        c.close()
