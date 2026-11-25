"""The assistant, stage 2A, Task 10: what counts as a press (design §5.4, §5.16). Every POST / PUT / DELETE route under /api
is in exactly one of `api.PRESS_ROUTES` (a hand uses it) and `api.NOT_PRESS` (with the reason it must not drop a turn).
Each press route, with a live voice session, adds one to its `presses`, clears its standing question and that question's
confirm token, and a typed turn opened before the press writes nothing (`pressed`); with no live session nothing of a
voice session is written. Routes whose own write is inside a helper that commits count their press first (Planner's call
17). The voice routes never count. The suite never needs a speech worker: the voice is a stand-in."""
import json
from datetime import date, datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from stage4_helpers import mk
from test_review_groups import new

from factotum import api, batches, definitions, mailbird, review_mcp as RM, review_queue, speech, tray
from factotum.aloud import core, session as S, turns as T
from factotum.api import create_app
from factotum.db import begin_write, connect, now_iso, set_setting

D = date(2026, 11, 19)
NOW = datetime(2026, 11, 19, 8, 30)


@pytest.fixture(autouse=True)
def _days(monkeypatch):
    monkeypatch.setattr(review_queue, "today", lambda cfg: D)
    monkeypatch.setattr(definitions, "today", lambda cfg: D)
    monkeypatch.setattr(RM, "_local_now", lambda cfg: NOW)


class FakeWorker:
    """The reading voice and the ear, stood in: clips are bytes, nothing starts."""
    last_error = None

    def speak(self, text, name, fmt="wav"):
        return b"RIFF" + text.encode()

    def warm(self):
        return {}

    def stop(self):
        pass

    def touch(self):
        pass


def _app(cfg, tmp_path, monkeypatch, name="press.db"):
    monkeypatch.setattr(speech, "ready", lambda cfg: None)
    monkeypatch.setattr(speech, "ear_ready", lambda cfg: None)
    app = create_app(cfg, db_path=str(tmp_path / name))
    app.state.voice, app.state.ear = FakeWorker(), FakeWorker()
    c = app.state.conn
    for i, n in ((1, "Renew the parking permit"), (2, "Send the lab report"), (3, "Book the seminar room")):
        mk(c, i, name=n, hard=1, due="2026-11-17")
    for i in (4, 5, 6):
        new(c, i, rec="of_aaa", name=f"Recorded step {i}")
    c.execute("INSERT INTO evidence (id, task_id, kind, ref, label, excerpt, at) VALUES (77, NULL, 'proposal', ?, 'create: Plain', 'r', '2026-11-18')",
              (json.dumps({"op": "create", "fields": {"name": "Plain card"}}),))
    c.execute("INSERT INTO evidence (id, task_id, kind, ref, label, excerpt, at) VALUES (78, NULL, 'proposal', ?, 'create: Mail', 'r', '2026-11-18')",
              (json.dumps({"op": "create", "fields": {"name": "Mail card"}, "mail": {"ref": "conv-ask", "subject": "s"}}),))
    for label in ("apply me", "dismiss me"):
        c.execute("INSERT INTO proposals (source, label, changes_json, created_at) VALUES ('connector', ?, ?, ?)",
                  (label, json.dumps([{"op": "set", "task_id": 2, "fields": {"name": "Send the lab report today"}}]), now_iso()))
    c.commit()
    client = TestClient(app)
    assert client.put("/api/settings", json={"values": {"review.aloud.enabled": True, "review.aloud.sentences": False}}).status_code == 200
    monkeypatch.setattr(mailbird, "Client", lambda cfg: SimpleNamespace(call_write=lambda tool, args: None, close=lambda: None))
    return client


def _jobs(client):
    for t in list(client.app.state.aloud_jobs):
        t.join(10)


def _row(c, sid):
    cur = c.execute("SELECT * FROM aloud_sessions WHERE id = ?", (sid,))
    return dict(zip([d[0] for d in cur.description], cur.fetchone()))


def _chat_msg(c, proposals) -> int:
    from factotum import chat
    tid = chat.new_thread(c, "t")
    cur = c.execute("INSERT INTO chat_messages (thread_id, role, text, proposals_json, created_at) VALUES (?, 'assistant', 'ok', ?, ?)",
                    (tid, json.dumps(proposals), now_iso()))
    c.commit()
    return int(cur.lastrowid)


def _route_paths(app) -> set[tuple[str, str]]:
    out = set()
    for r in app.routes:
        path = getattr(r, "path", "")
        if not path.startswith("/api/"):
            continue
        for m in getattr(r, "methods", None) or ():
            if m in ("POST", "PUT", "DELETE", "PATCH"):
                out.add((m, path))
    return out


def test_every_write_route_is_classified(cfg, tmp_path):
    app = create_app(cfg, db_path=str(tmp_path / "c.db"))
    every = _route_paths(app)
    press, not_press = set(api.PRESS_ROUTES), set(api.NOT_PRESS)
    assert len(api.PRESS_ROUTES) == len(press), "a press route is listed twice"
    assert not press & not_press, press & not_press
    assert press | not_press == every, {"unclassified": every - press - not_press, "no such route": (press | not_press) - every}
    for k, why in api.NOT_PRESS.items():
        assert isinstance(why, str) and len(why.split()) >= 6 and why.endswith("."), k
    assert ("POST", "/api/assistant/heard") in not_press and ("POST", "/api/assistant/focus") in press
    assert ("POST", "/api/assistant/review") in press and ("POST", "/api/review/pass") in not_press


def _cursor(client):
    return client.post("/api/review/pass", json={"device": "Desk"}).json()["pass"]


def _bodies(client, c, sid):
    """(method, url, body, statuses accepted) of each press route, each built on the world as it is now."""
    p = _cursor(client)

    def tray_apply():
        begin_write(c)
        tray.write(c, [{"put": "3:edit-name", "entry": {"task_id": 3, "op": "set", "fields": {"name": "Book the big room"}, "label": "Rename"}}], "page")
        c.commit()
        return ("POST", "/api/tray/apply", {"seen_rev": tray.rev(c)}, (200,))

    def undo():
        bid = batches.apply(c, [{"op": "set", "task_id": 1, "fields": {"name": "Renew the permit"}}], "ui", D)["batch_id"]
        return ("POST", f"/api/batches/{bid}/undo", {}, (200,))

    def chat_create():
        mid = _chat_msg(c, [{"op": "create", "task_id": None, "fields": {"name": "From a chat"}}])
        return ("POST", "/api/chat/create", {"message_id": mid, "index": 0}, (200,))

    def group():
        g = next(x["key"] for x in p["list"] if x["key"].startswith("g:"))
        return ("POST", f"/api/review/pass/{p['id']}/group", {"key": g, "op": "take_out", "task_id": 5}, (200,))

    def walk_move():                                      # stage 3 (Task 3): a heard list of the session's, stepping
        from factotum import walk
        from factotum.aloud import focus as F
        cfg = client.app.state.cfg
        begin_write(c)
        b = F.begin_list(c, cfg, D, sid, {"keys": ["t:1", "t:2", "t:3"], "view": "all_open"}, by="page")
        F.heard(c, sid, b["token"])
        st = walk.step(c, cfg, D, b["walk_id"], by="page", kind="list")
        c.commit()
        return ("POST", f"/api/assistant/walk/{b['walk_id']}/move", {"session_id": sid, "to": "next", "from": st["cursor_key"]}, (200,))

    def walk_decide():                                    # stage 3 (Task 3): a task of the session's walk of one, pinned
        from factotum.aloud import focus as F
        begin_write(c)
        o = F.open_one(c, client.app.state.cfg, D, sid, 2, how="tap", by="page")
        c.commit()
        return ("POST", f"/api/assistant/walk/{o['walk_id']}/decide", {"session_id": sid, "key": "t:2", "option": "pin"}, (200,))

    def a_card():                                         # stage 3 (Task 4): a waiting card of the holding place
        from factotum import cards
        begin_write(c)
        cid = cards.make(c, "task", title="Order new toner", body={}, made_by="assistant", cfg=client.app.state.cfg, now=NOW)
        c.commit()
        return cid

    def card_undo():
        from factotum import cards
        cid = a_card()
        begin_write(c)
        cards.discard(c, cid, how="tap", rev=1)          # discarded here, not by the route: that would be a press of its own
        c.commit()
        return ("POST", f"/api/cards/{cid}/undo", {"rev": 2}, (200,))

    pid = {r[1]: r[0] for r in c.execute("SELECT id, label FROM proposals")}

    def lookup_confirm():
        # stage 4: his yes to a lookup question he edited on its card, with that lookup's own token
        from factotum import outside
        begin_write(c)
        lid = c.execute("INSERT INTO lookups (session_id, asked_at, question, qnorm, own_words, state, fetch, card_token_hash) "
                        "VALUES (?, ?, 'winter school deadline', 'winter school deadline', 0, 'asking', 1, ?)",
                        (sid, now_iso(), outside._sha("row-token"))).lastrowid
        set_setting(c, "assistant.web.enabled", True)          # the fix round: the switch is read at the yes, so it is on here
        c.commit()
        return ("POST", f"/api/lookups/{lid}/confirm", {"token": "row-token", "question": "winter school deadline"}, (200,))

    def finding_note():
        # stage 4 (Task 4): a finding added to a task as a note by a tap
        from factotum import cards
        begin_write(c)
        cid = cards.make(c, "finding", title="winter school deadline", body={"question": "winter school deadline", "answered": True,
                         "dropped": 0, "findings": [{"claim": "Applications close in March.", "host": "example.org", "path": "/",
                                                     "date": None, "confidence": "high", "disagree": False, "basis": "fetched"}]},
                         made_by="reader", cfg=client.app.state.cfg, task_id=2)
        c.commit()
        return ("POST", f"/api/cards/{cid}/note", {"rev": 1, "target": "asked"}, (200,))

    def a_handoff():
        # stage 5 (Task 4): a drafted hand-off as `handoff.draft` leaves one, hand-offs on, the machine the conftest's fake
        import conftest
        from factotum import config as C, handoff as H, handoff_machines as HM
        from factotum.db import get_settings
        assert client.put("/api/settings", json={"values": {"handoff.enabled": True}}).status_code == 200
        ecfg = C.effective(client.app.state.cfg, get_settings(c))
        m = next(x for x in HM.machines(ecfg) if x["route"] == "local")
        key, repo = m["folders"][0]["key"], m["folders"][0]["repo"]
        fm = conftest.FakeMachine()
        HM.RUN = fm                                        # put back by the conftest's own monkeypatch at teardown
        fm.answer("describe", conftest.v2_describe(where=("worktree",), max_budget=5.0))    # a version 2 wrapper (hand-off approval)
        fm.answer("check", conftest.v2_check(repo))
        fm.answer("request", {"ok": True, "challenge": "Y2hhbGxlbmdl", "expires_at": "2099-01-01T00:00:00Z", "summary": {}})
        fm.answer("approve", {"ok": True, "started": True, "worktree": None, "branch": "worktree-factotum-h1"})
        fm.answer("stop", {"stopped": True})
        begin_write(c)
        hid = c.execute("INSERT INTO handoffs (created_at, updated_at, fields_json, prompt, prompt_sha256, repo, folder_key, may_run_on_json, "
                        "where_, may, budget_usd, hours, read_json, state) VALUES (?, ?, '{}', 'Do the thing.', ?, ?, ?, ?, 'worktree', 'act', "
                        "5.0, 4, '{}', 'draft')", (now_iso(), now_iso(), H._sha("Do the thing."), repo, key, json.dumps([m["name"]]))).lastrowid
        c.commit()
        return hid, m["name"], ecfg

    def handoff_put():
        hid, _, _ = a_handoff()
        return ("PUT", f"/api/handoffs/{hid}", {"expect_sha256": H_sha("Do the thing."), "prompt": "Do the other thing."}, (200,))

    def handoff_confirm():
        hid, name, _ = a_handoff()
        return ("POST", f"/api/handoffs/{hid}/confirm", {"machine": name, "where": "worktree", "may": "act", "budget_usd": 5.0, "hours": 4,
                                                        "prompt_sha256": H_sha("Do the thing.")}, (200,))

    def handoff_send():
        from factotum import handoff as H, handoff_machines as HM
        hid, name, ecfg = a_handoff()
        begin_write(c)
        tok = H.confirm(c, ecfg, hid, machine=name, where="worktree", may="act", budget_usd=5.0, hours=4, prompt_sha256=H_sha("Do the thing."),
                        ready=HM.ready(ecfg, name, H.get(c, hid)["folder_key"], fresh=True))["token"]
        c.commit()
        return ("POST", f"/api/handoffs/{hid}/send", {"token": tok}, (200,))

    def an_awaiting():
        # hand-off approval: a request the machine answered with a challenge, waiting for his approval
        import uuid as uuidlib
        from factotum import handoff_machines as HM
        hid, name, ecfg = a_handoff()
        f = next(x for x in HM.machines(ecfg) if x["name"] == name)["folders"][0]     # what the confirm put on the row
        begin_write(c)
        rid = c.execute("INSERT INTO handoff_requests (handoff_id, uuid, made_at) VALUES (?, ?, ?)", (hid, str(uuidlib.uuid4()), now_iso())).lastrowid
        c.execute("UPDATE handoffs SET state = 'awaiting', machine = ?, request_id = ?, sent_at = ?, approve_json = ?, path = ?, default_branch = ?, "
                  "allow_json = ?, model = ? WHERE id = ?",
                  (name, rid, now_iso(), json.dumps({"challenge": "Y2hhbGxlbmdl", "expires_at": "2099-01-01T00:00:00+00:00", "summary": {},
                                                     "ids": [], "rp_id": None, "labels": {}}), f["path"], f["default_branch"],
                   json.dumps(list(f["allow"])), f["model"], hid))
        c.commit()
        return hid

    def handoff_approve():
        hid = an_awaiting()
        rid = c.execute("SELECT request_id FROM handoffs WHERE id = ?", (hid,)).fetchone()[0]
        return ("POST", f"/api/handoffs/{hid}/approve", {"id": "dGVzdC1rZXk", "authenticator_data": "YQ", "client_data_json": "Yg",
                                                         "signature": "Yw", "request_id": rid}, (200,))

    def handoff_refuse():
        return ("POST", f"/api/handoffs/{an_awaiting()}/refuse", {}, (200,))
    return {
        ("POST", "/api/tray/ops"): lambda: ("POST", "/api/tray/ops", {"ops": [{"put": "2:edit-name", "entry": {"task_id": 2, "op": "set",
                                                                                "fields": {"name": "Send it"}, "label": "Rename"}}]}, (200,)),
        ("POST", "/api/tray/apply"): tray_apply,
        ("POST", "/api/review/decide"): lambda: ("POST", "/api/review/decide", {"key": p["cursor_key"], "option": "keep"}, (200,)),
        ("POST", "/api/review/pass/{pass_id}/move"): lambda: ("POST", f"/api/review/pass/{p['id']}/move", {"to": "next", "from": p["cursor_key"]}, (200,)),
        ("POST", "/api/review/pass/{pass_id}/group"): group,
        ("POST", "/api/add"): lambda: ("POST", "/api/add", {"text": "Water the fern", "key": "k-press-1"}, (200,)),
        ("POST", "/api/batches/apply"): lambda: ("POST", "/api/batches/apply", {"source": "ui", "changes": [{"op": "set", "task_id": 1,
                                                                                                              "fields": {"name": "Renew it"}}]}, (200,)),
        ("POST", "/api/batches/{batch_id}/undo"): undo,
        ("POST", "/api/chat/create"): chat_create,
        ("POST", "/api/review/suggestions/{evidence_id}/create"): lambda: ("POST", "/api/review/suggestions/77/create", {}, (200,)),
        ("POST", "/api/review/suggestions/{evidence_id}/open"): lambda: ("POST", "/api/review/suggestions/78/open", {}, (200,)),
        ("POST", "/api/proposals/{pid}/apply"): lambda: ("POST", f"/api/proposals/{pid['apply me']}/apply", {}, (200,)),
        ("POST", "/api/proposals/{pid}/dismiss"): lambda: ("POST", f"/api/proposals/{pid['dismiss me']}/dismiss", {}, (200,)),
        ("POST", "/api/assistant/focus"): lambda: ("POST", "/api/assistant/focus", {"session_id": sid, "task_id": 2, "by": "open"}, (200,)),
        ("POST", "/api/assistant/review"): lambda: ("POST", "/api/assistant/review", {"session_id": sid}, (200,)),
        ("POST", "/api/assistant/walk/{walk_id}/move"): walk_move,
        ("POST", "/api/assistant/walk/{walk_id}/decide"): walk_decide,
        ("POST", "/api/cards/{card_id}/accept"): lambda: ("POST", f"/api/cards/{a_card()}/accept", {"rev": 1}, (200,)),
        ("POST", "/api/cards/{card_id}/discard"): lambda: ("POST", f"/api/cards/{a_card()}/discard", {"rev": 1}, (200,)),
        ("POST", "/api/cards/{card_id}/undo"): card_undo,
        ("POST", "/api/lookups/{lookup_id}/confirm"): lookup_confirm,
        ("POST", "/api/cards/{card_id}/note"): finding_note,
        ("PUT", "/api/handoffs/{hid}"): handoff_put,
        ("POST", "/api/handoffs/{hid}/confirm"): handoff_confirm,
        ("POST", "/api/handoffs/{hid}/send"): handoff_send,
        ("POST", "/api/handoffs/{hid}/approve"): handoff_approve,
        ("POST", "/api/handoffs/{hid}/refuse"): handoff_refuse,
    }


def H_sha(text):
    from factotum import handoff as H
    return H._sha(text)


def _asked(c, sid, seq):
    """A question standing on the session (as a turn stores one) with its confirm token."""
    begin_write(c)
    S.open_turn(c, sid, seq, "t:1", "typed")
    S.close_turn(c, sid, seq, how="asked", what="done", question={"kind": "decide", "args": {"ref": "t:1", "decision": "done"},
                                                                  "token": "tok", "front": "t:1", "ask": "Mark it done?"})
    set_setting(c, S.CONFIRM_KEY, {"token": "tok", "what": "decide"})
    c.execute("UPDATE aloud_sessions SET claude_asked = ? WHERE id = ?", (json.dumps({"front": "t:1", "at": now_iso()}), sid))
    c.commit()


@pytest.mark.parametrize("route", list(api.PRESS_ROUTES), ids=lambda r: f"{r[0]} {r[1]}")
def test_every_press_route_drops_a_turn_in_flight(cfg, tmp_path, monkeypatch, route):
    client = _app(cfg, tmp_path, monkeypatch)
    c = client.app.state.conn
    _cursor(client)
    sid = client.post("/api/aloud/start", json={"device": "Desk", "mode": "review"}).json()["session"]["id"]
    _jobs(client)
    _asked(c, sid, 1)
    begin_write(c)
    t = S.open_turn(c, sid, 2, T.front_seen(c, cfg, D), "typed")   # a typed turn opened before the press
    c.commit()
    before, entries0 = _row(c, sid), tray.read(c)
    method, url, body, ok = _bodies(client, c, sid)[route]()
    r = client.request(method, url, json=body)
    assert r.status_code in ok, (route, r.status_code, r.text[:300])
    after = _row(c, sid)
    assert after["presses"] == before["presses"] + 1, route
    assert after["question_json"] is None and after["claude_asked"] is None, route
    assert c.execute("SELECT COUNT(*) FROM settings WHERE key = ?", (S.CONFIRM_KEY,)).fetchone()[0] == 0, route
    assert not c.in_transaction
    mid = tray.read(c)
    out = core.turn(str(tmp_path / "press.db"), cfg, D, session_id=sid, seq=2, presses=t["presses"],
                    front=T.front_seen(c, cfg, D) if after["mode"] != "assist" else "t:1", by="typed", text="keep")
    assert out.turn["how"] == "dropped" and out.turn["what"] == "pressed", (route, out.turn)
    assert tray.read(c)["rev"] == mid["rev"], route                    # the dropped turn wrote nothing to the tray
    assert entries0 is not None


@pytest.mark.parametrize("route", [r for r in api.PRESS_ROUTES if not r[1].startswith("/api/assistant/")],     # a live session's own
                         ids=lambda r: f"{r[0]} {r[1]}")
def test_with_no_live_session_a_press_route_writes_nothing_of_a_session(cfg, tmp_path, monkeypatch, route):
    """The route behaves as before the table: no session row is written, no write lock is taken for the press."""
    client = _app(cfg, tmp_path, monkeypatch)
    c = client.app.state.conn
    _cursor(client)
    sid = client.post("/api/aloud/start", json={"device": "Desk"}).json()["session"]["id"]
    _jobs(client)
    client.post("/api/aloud/stop", json={"session_id": sid, "why": "stopped"})
    _jobs(client)
    before = _row(c, sid)
    method, url, body, ok = _bodies(client, c, sid)[route]()
    seen = []
    c.set_trace_callback(seen.append)
    try:
        r = client.request(method, url, json=body)
    finally:
        c.set_trace_callback(None)
    assert r.status_code in ok, (route, r.text[:300])
    assert _row(c, sid) == before and not c.in_transaction
    assert not any("UPDATE aloud_sessions" in s for s in seen), route
    assert not any("SAVEPOINT aloud_press" in s for s in seen), route


def test_a_tray_op_that_changed_nothing_counts_no_press(cfg, tmp_path, monkeypatch):
    """The page sends its unsent ops again after a lost answer (at load, by its retry, on `online`): an identical put changes
    nothing in the tray, so it is no hand on it: `presses` stays, the standing question and its token stay, and a turn opened
    before it is not dropped (the whole-stage review of 2A, finding 4). A put that changes a row is a press: one more, the
    question gone, the turn opened before it dropped."""
    client = _app(cfg, tmp_path, monkeypatch)
    c = client.app.state.conn
    _cursor(client)
    sid = client.post("/api/aloud/start", json={"device": "Desk", "mode": "review"}).json()["session"]["id"]
    _jobs(client)
    put = lambda name: {"ops": [{"put": "2:edit-name", "entry": {"task_id": 2, "op": "set", "fields": {"name": name}, "label": "Rename"}}]}  # noqa: E731
    first = client.post("/api/tray/ops", json=put("Send it"))
    assert first.status_code == 200 and first.json()["changed"] == ["2:edit-name"]
    _asked(c, sid, 1)
    begin_write(c)
    t = S.open_turn(c, sid, 2, T.front_seen(c, cfg, D), "typed")
    c.commit()
    before, rev = _row(c, sid), tray.rev(c)
    again = client.post("/api/tray/ops", json=put("Send it"))                 # the same op again: the page's replay
    assert again.status_code == 200 and again.json()["changed"] == [] and tray.rev(c) == rev
    after = _row(c, sid)
    assert after["presses"] == before["presses"] and after["question_json"] == before["question_json"] is not None
    assert c.execute("SELECT COUNT(*) FROM settings WHERE key = ?", (S.CONFIRM_KEY,)).fetchone()[0] == 1
    assert not c.in_transaction
    changed = client.post("/api/tray/ops", json=put("Send it today"))      # a real change: a press
    assert changed.status_code == 200 and changed.json()["changed"] == ["2:edit-name"]
    after = _row(c, sid)
    assert after["presses"] == before["presses"] + 1 and after["question_json"] is None
    assert c.execute("SELECT COUNT(*) FROM settings WHERE key = ?", (S.CONFIRM_KEY,)).fetchone()[0] == 0
    out = core.turn(str(tmp_path / "press.db"), cfg, D, session_id=sid, seq=2, presses=t["presses"],
                    front=T.front_seen(c, cfg, D), by="typed", text="keep")
    assert out.turn["how"] == "dropped" and out.turn["what"] == "pressed", out.turn


def test_an_identical_replay_leaves_a_turn_in_flight_to_write(cfg, tmp_path, monkeypatch):
    """The other half of the rule: a turn opened before an identical replay still acts (it is not dropped)."""
    client = _app(cfg, tmp_path, monkeypatch)
    c = client.app.state.conn
    _cursor(client)
    sid = client.post("/api/aloud/start", json={"device": "Desk", "mode": "review"}).json()["session"]["id"]
    _jobs(client)
    body = {"ops": [{"put": "2:edit-name", "entry": {"task_id": 2, "op": "set", "fields": {"name": "Send it"}, "label": "Rename"}}]}
    assert client.post("/api/tray/ops", json=body).json()["changed"] == ["2:edit-name"]
    begin_write(c)
    t = S.open_turn(c, sid, 1, T.front_seen(c, cfg, D), "typed")
    c.commit()
    assert client.post("/api/tray/ops", json=body).json()["changed"] == []
    out = core.turn(str(tmp_path / "press.db"), cfg, D, session_id=sid, seq=1, presses=t["presses"],
                    front=T.front_seen(c, cfg, D), by="typed", text="keep")
    assert out.turn["how"] == "matched" and out.turn["what"] == "keep", out.turn


def test_a_failing_press_never_fails_a_press_first_route(cfg, tmp_path, monkeypatch):
    client = _app(cfg, tmp_path, monkeypatch)
    c = client.app.state.conn
    sid = client.post("/api/aloud/start", json={"device": "Desk"}).json()["session"]["id"]
    _jobs(client)

    def boom(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(S, "pressed", boom)
    r = client.post("/api/add", json={"text": "Water the fern", "key": "k-boom"})
    assert r.status_code == 200 and r.json()["task_id"] and not c.in_transaction
    r = client.post("/api/batches/apply", json={"source": "ui", "changes": [{"op": "set", "task_id": 1, "fields": {"name": "Renewed"}}]})
    assert r.status_code == 200 and r.json()["batch_id"] and not c.in_transaction
    assert _row(c, sid)["presses"] == 0


def test_a_press_first_route_counts_before_its_helper_commits(cfg, tmp_path, monkeypatch):
    """Planner's call 17: the press is committed in a write of its own before by_hand.add / batches.apply run, so a turn in
    flight is dropped before the tap's effect lands (the helper sees the press already counted)."""
    from factotum import by_hand
    client = _app(cfg, tmp_path, monkeypatch)
    c = client.app.state.conn
    sid = client.post("/api/aloud/start", json={"device": "Desk"}).json()["session"]["id"]
    _jobs(client)
    seen = []
    real_add, real_apply = by_hand.add, batches.apply

    def add(conn, *a, **k):
        o = connect(tmp_path / "press.db")
        seen.append(("add", o.execute("SELECT presses FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()[0]))
        o.close()
        return real_add(conn, *a, **k)

    def apply(conn, *a, **k):
        o = connect(tmp_path / "press.db")
        seen.append(("apply", o.execute("SELECT presses FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()[0]))
        o.close()
        return real_apply(conn, *a, **k)
    monkeypatch.setattr(by_hand, "add", add)
    monkeypatch.setattr(batches, "apply", apply)
    assert client.post("/api/add", json={"text": "Water the fern", "key": "k-order"}).status_code == 200
    assert client.post("/api/batches/apply", json={"source": "ui", "changes": [{"op": "set", "task_id": 1, "fields": {"name": "x"}}]}).status_code == 200
    assert seen[0] == ("add", 1) and ("apply", 2) in seen


def test_the_voice_routes_never_count(cfg, tmp_path, monkeypatch):
    client = _app(cfg, tmp_path, monkeypatch)
    c = client.app.state.conn
    p = _cursor(client)
    sid = client.post("/api/aloud/start", json={"device": "Desk"}).json()["session"]["id"]
    _jobs(client)
    client.post("/api/aloud/speak", json={"session_id": sid, "key": p["cursor_key"]})
    client.post("/api/aloud/said", json={"session_id": sid, "key": p["cursor_key"]})
    client.post("/api/aloud/say", json={"session_id": sid, "seq": 1, "front": p["cursor_key"], "text": "what is this"})
    client.post("/api/commands", json={"text": "done 1"})
    client.post("/api/review/pass", json={"device": "Desk"})
    client.post("/api/tray/carry", json={"carry_id": "x1", "entries": []})
    assert _row(c, sid)["presses"] == 0


def test_with_no_live_session_a_press_first_route_takes_no_write_lock(cfg, tmp_path, monkeypatch):
    """`_press_first` with nothing live is one indexed read: no BEGIN, so no wait behind the scheduler's write lock."""
    client = _app(cfg, tmp_path, monkeypatch)
    c = client.app.state.conn
    seen = []
    c.set_trace_callback(seen.append)
    try:
        assert client.post("/api/review/suggestions/78/open", json={}).status_code == 200
    finally:
        c.set_trace_callback(None)
    assert not any(s.lstrip().upper().startswith("BEGIN") for s in seen) and any("aloud_sessions" in s for s in seen)


def test_a_press_that_cannot_take_the_write_lock_never_fails_its_route(cfg, tmp_path, monkeypatch):
    import sqlite3
    client = _app(cfg, tmp_path, monkeypatch)
    c = client.app.state.conn
    sid = client.post("/api/aloud/start", json={"device": "Desk"}).json()["session"]["id"]
    _jobs(client)

    def locked(conn):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(api, "begin_write", locked)
    r = client.post("/api/add", json={"text": "Water the fern", "key": "k-locked"})
    assert r.status_code == 200 and r.json()["task_id"] and not c.in_transaction and _row(c, sid)["presses"] == 0


@pytest.mark.parametrize("which", ["undo", "chat_create", "card_create"])
def test_a_helper_that_commits_sees_the_press_already_counted(cfg, tmp_path, monkeypatch, which):
    """Planner's call 17 for undo, a chat Create and a card's Create (M4, M5): the press is committed before the helper runs."""
    from factotum import chat
    client = _app(cfg, tmp_path, monkeypatch)
    c = client.app.state.conn
    sid = client.post("/api/aloud/start", json={"device": "Desk"}).json()["session"]["id"]
    _jobs(client)
    seen = []

    def spy(mod, name):
        real = getattr(mod, name)

        def wrapped(conn, *a, **k):
            o = connect(tmp_path / "press.db")
            seen.append(o.execute("SELECT presses FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()[0])
            o.close()
            return real(conn, *a, **k)
        monkeypatch.setattr(mod, name, wrapped)
    if which == "undo":
        bid = batches.apply(c, [{"op": "set", "task_id": 1, "fields": {"name": "Renew the permit"}}], "ui", D)["batch_id"]
        spy(batches, "undo")
        r = client.post(f"/api/batches/{bid}/undo", json={})
    elif which == "chat_create":
        mid = _chat_msg(c, [{"op": "create", "task_id": None, "fields": {"name": "From a chat"}}])
        spy(chat, "create_from_proposal")
        r = client.post("/api/chat/create", json={"message_id": mid, "index": 0})
    else:
        spy(batches, "apply")
        r = client.post("/api/review/suggestions/77/create", json={})
    assert r.status_code == 200, r.text[:200]
    assert seen and seen[0] == 1, (which, seen)


# --- a reminder's Done or Snooze (stage 2B, Task 3; Planner's call 15) ---------------------------------------------------
# GET /r/{token} sits outside /api, so `PRESS_ROUTES` does not list it (test_every_write_route_is_classified walks /api only):
# its Done and Snooze are a hand's change of a task and count a press FIRST, as /api/add does; Open counts none, and a token
# `reminders.act` would refuse (unknown, used, expired) counts none, so nobody who can reach the URL can drop a voice turn.

def _reminder(c, token, status="sent", sent_ago_h=1.0, task_id=3):    # Task-3: not the item in front of Review
    from datetime import timedelta, timezone
    sent = (datetime.now(timezone.utc) - timedelta(hours=sent_ago_h)).replace(microsecond=0).isoformat()
    c.execute("INSERT INTO reminders (task_id, fire_at, status, token, created_at, sent_at) VALUES (?, '2026-11-19T08:00', ?, ?, ?, ?)",
              (task_id, status, token, now_iso(), sent))
    c.commit()


def test_a_reminders_done_or_snooze_counts_a_press(cfg, tmp_path, monkeypatch):
    client = _app(cfg, tmp_path, monkeypatch)
    c = client.app.state.conn
    _cursor(client)
    sid = client.post("/api/aloud/start", json={"device": "Desk", "mode": "review"}).json()["session"]["id"]
    _jobs(client)
    for tok, st, ago in (("r-done", "sent", 1), ("r-snooze", "sent", 1), ("r-open", "sent", 1), ("r-used", "done", 1), ("r-old", "sent", 30)):
        _reminder(c, tok, st, ago)
    for tok, a, ok in (("r-open", "open", (307,)), ("r-used", "done", (410,)), ("r-old", "snooze", (410,)), ("r-none", "done", (404,)),
                       ("r-done", "bogus", (400,))):
        before = _row(c, sid)["presses"]
        r = client.get(f"/r/{tok}", params={"a": a}, follow_redirects=False)
        assert r.status_code in ok, (tok, a, r.status_code)
        assert _row(c, sid)["presses"] == before, (tok, a)                # Open, a bad token, an unknown action: no press
    for tok, a in (("r-done", "done"), ("r-snooze", "snooze")):
        _asked(c, sid, 1 if a == "done" else 3)
        seq = 2 if a == "done" else 4
        begin_write(c)
        front0 = T.front_seen(c, cfg, D)
        t = S.open_turn(c, sid, seq, front0, "typed")                       # a typed turn opened before the tap
        c.commit()
        before = _row(c, sid)
        r = client.get(f"/r/{tok}", params={"a": a})
        assert r.status_code == 200, (tok, r.text[:200])
        after = _row(c, sid)
        assert after["presses"] == before["presses"] + 1 and after["question_json"] is None, a
        out = core.turn(str(tmp_path / "press.db"), cfg, D, session_id=sid, seq=seq, presses=t["presses"],
                        front=front0, by="typed", text="keep")
        assert out.turn["how"] == "dropped" and out.turn["what"] == "pressed", (a, out.turn)
        assert not c.in_transaction
    assert c.execute("SELECT status FROM reminders WHERE token = 'r-done'").fetchone()[0] == "done"


def test_a_reminders_done_with_no_live_session_reads_nothing_of_a_session_on_the_shared_connection(cfg, tmp_path, monkeypatch):
    """With nothing live the route's statements on the shared connection are those it ran before (the check is on a
    connection of its own): no read of `aloud_sessions` there, no BEGIN of a press."""
    client = _app(cfg, tmp_path, monkeypatch)
    c = client.app.state.conn
    _reminder(c, "r-quiet")
    seen = []
    c.set_trace_callback(seen.append)
    try:
        assert client.get("/r/r-quiet", params={"a": "done"}).status_code == 200
    finally:
        c.set_trace_callback(None)
    assert not any("aloud_sessions" in s for s in seen) and not any("SAVEPOINT aloud_press" in s for s in seen)
    assert c.execute("SELECT status FROM reminders WHERE token = 'r-quiet'").fetchone()[0] == "done"
