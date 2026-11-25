"""The assistant, stage 4, Task 3: the lookup routes (design §5.16; Planner's call 6). The long poll answers when the state
moves; the edited question's token only for the page that holds the session, single-use, its text checked again, its yes a
press; Cancel stops a reader's whole group; the routes are classified; Usage counts the lookups; lookups and egress are
pruned after a year. The voice and the reader are stand-ins."""
import json
import os
import time

import pytest
from fastapi.testclient import TestClient

from lookup_helpers import Reader, good_events, pub, queue, wait_state, web_cfg
from test_press_routes import FakeWorker

from factotum import api, cards, egress, outside, review_queue, speech, usage
from factotum.api import create_app
from factotum.db import begin_write, connect


@pytest.fixture
def client(cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(speech, "ready", lambda cfg: None)
    monkeypatch.setattr(speech, "ear_ready", lambda cfg: None)
    app = create_app(web_cfg(cfg), db_path=str(tmp_path / "api.db"))
    app.state.voice, app.state.ear = FakeWorker(), FakeWorker()
    c = TestClient(app)
    assert c.put("/api/settings", json={"values": {"review.aloud.enabled": True, "review.aloud.sentences": False}}).status_code == 200
    c.db = str(tmp_path / "api.db")
    c.reader = Reader({"events": good_events()})
    app.state.lookups = outside.Lookups(c.db, lambda: web_cfg(cfg), popen_=c.reader, resolve=pub,
                                        run_root=tmp_path)
    yield c
    app.state.keeper.stop()
    app.state.lookups.stop()


def _start(client):
    r = client.post("/api/aloud/start", json={"device": "Desk", "mode": "assist"})
    for t in list(client.app.state.aloud_jobs):
        t.join(10)
    assert r.status_code == 200, r.text
    return r.json()["session"]["id"], r.json()["page_token"]


def _asking(client, sid, question="registration deadline for the winter school"):
    """A lookup asked of him, as `outside.request` leaves one when a word is not his (nothing heard for the turn)."""
    c = connect(client.db)
    try:
        begin_write(c)
        res = outside.request(c, web_cfg(client.app.state.cfg), review_queue.today(client.app.state.cfg), session_id=sid, seq=7,
                              question=question, about="none")
        c.commit()
    finally:
        c.close()
    assert res["status"] == "asking", res
    return res["lookup"]


def _row(client, lid):
    c = connect(client.db)
    try:
        return dict(c.execute("SELECT * FROM lookups WHERE id = ?", (lid,)).fetchone())
    finally:
        c.close()


def _presses(client, sid):
    c = connect(client.db)
    try:
        return c.execute("SELECT presses FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()[0]
    finally:
        c.close()


def test_the_long_poll_answers_when_the_state_moves(client, monkeypatch):
    lid = queue(client.db, "when does the library open")
    r = client.get(f"/api/lookups/{lid}")
    assert r.status_code == 200 and r.json()["state"] == "queued" and r.json()["said"] == ["Looking up “when does the library open”."]
    assert set(r.json()) == {"id", "state", "question", "task", "card_id", "error", "at_once", "said", "from_others"}
    monkeypatch.setattr(api, "LOOKUP_WAIT_S", 0.4)
    t0 = time.monotonic()
    assert client.get(f"/api/lookups/{lid}", params={"after": "queued"}).json()["state"] == "queued"   # nothing moved: at the bound
    assert 0.35 < time.monotonic() - t0 < 5
    monkeypatch.setattr(api, "LOOKUP_WAIT_S", 10)
    client.app.state.lookups.wake()
    got = client.get(f"/api/lookups/{lid}", params={"after": "queued"}).json()
    assert got["state"] in ("running", "done")
    wait_state(client.db, lid, ("done",))
    c = connect(client.db)                                       # stamps set by hand: this machine's wall clock steps 12.8 s now and then
    c.execute("UPDATE lookups SET confirmed_at = '2026-11-24T10:00:00+00:00'")
    c.execute("UPDATE cards SET made_at = '2026-11-24T10:00:07+00:00'")
    c.commit()
    got = client.get(f"/api/lookups/{lid}").json()
    assert got["state"] == "done" and got["card_id"] and got["at_once"] is True and got["said"] == []
    c.execute("UPDATE cards SET made_at = '2026-11-24T10:00:09+00:00'")
    c.commit()
    c.close()
    assert client.get(f"/api/lookups/{lid}").json()["at_once"] is False         # a card later than 8 s after the yes
    assert client.get("/api/lookups/999").status_code == 404 and client.get(f"/api/lookups/{lid}", params={"after": "x"}).status_code == 400


def test_edit_and_confirm_only_from_the_holding_page(client):
    sid, tok = _start(client)
    lid = _asking(client, sid)
    r = client.post(f"/api/lookups/{lid}/edit", json={"session_id": sid, "page_token": "not-the-page"})
    assert r.status_code == 409 and r.json()["why"] == "not_holder"
    edit = client.post(f"/api/lookups/{lid}/edit", json={"session_id": sid, "page_token": tok})
    assert edit.status_code == 200 and set(edit.json()) == {"token"}
    t = edit.json()["token"]
    assert _row(client, lid)["card_token_hash"] == outside._sha(t) != t
    p0 = _presses(client, sid)
    bad = client.post(f"/api/lookups/{lid}/confirm", json={"token": t, "question": "see https://example.org/x"})
    assert bad.status_code == 400 and bad.json()["why"] == "not_sendable" and _row(client, lid)["state"] == "asking"
    assert _presses(client, sid) == p0
    wrong = client.post(f"/api/lookups/{lid}/confirm", json={"token": "x" * 32, "question": "deadline for the winter school"})
    assert wrong.status_code == 409 and wrong.json()["why"] == "stale"
    ok = client.post(f"/api/lookups/{lid}/confirm", json={"token": t, "question": "deadline for the winter school 2027"})
    assert ok.status_code == 200 and ok.json()["status"] == "sent" and ok.json()["lookup"]["id"] == lid
    r = _row(client, lid)
    assert (r["state"] in ("queued", "running", "done"), r["confirmed_by"], r["question"], r["own_words"]) == \
        (True, "tap", "deadline for the winter school 2027", 1)
    assert _presses(client, sid) == p0 + 1                       # his tap: a press
    again = client.post(f"/api/lookups/{lid}/confirm", json={"token": t, "question": "deadline for the winter school 2027"})
    assert again.status_code == 409 and again.json()["why"] == "not_asking"   # single-use
    assert client.post(f"/api/lookups/{lid}/edit", json={"session_id": sid, "page_token": tok}).json()["why"] == "not_asking"
    wait_state(client.db, lid, ("done",))
    c = connect(client.db)
    e = [dict(x) for x in c.execute("SELECT * FROM egress")]
    c.close()
    assert len(e) == 1 and e[0]["confirmed_by"] == "tap" and e[0]["what"] == "deadline for the winter school 2027" and e[0]["ok"] == 1


def test_the_edited_yes_after_web_lookups_were_switched_off_sends_nothing(client):
    """H1: he edits the question on the card, then unticks Web lookups before his tap: the confirm route refuses with the
    words that lookups are off (409, why off), the lookup fails `off`, and no reader starts, no egress row is written."""
    sid, tok = _start(client)
    lid = _asking(client, sid)
    t = client.post(f"/api/lookups/{lid}/edit", json={"session_id": sid, "page_token": tok}).json()["token"]
    assert client.put("/api/settings", json={"values": {"assistant.web.enabled": False}}).status_code == 200
    r = client.post(f"/api/lookups/{lid}/confirm", json={"token": t, "question": "deadline for the winter school 2027"})
    assert r.status_code == 409 and r.json() == {"detail": outside.SAID["off"], "why": "off"}
    row = _row(client, lid)
    assert (row["state"], row["error"], row["card_token_hash"]) == ("failed", "off", None)
    time.sleep(0.3)
    c = connect(client.db)
    try:
        assert c.execute("SELECT COUNT(*) FROM egress").fetchone()[0] == 0
    finally:
        c.close()
    assert client.reader.starts == []


def test_the_edit_route_refuses_a_lookup_of_another_session(client):
    """Mutant B: a lookup asked in an earlier session (still asking) is not the live session's: its holder gets no token."""
    sid, _ = _start(client)
    lid = _asking(client, sid)
    sid2, tok2 = _start(client)                                  # a new session takes over (the first one's lookup lapses)
    assert sid2 != sid and _row(client, lid)["state"] == "lapsed"
    c = connect(client.db)
    c.execute("UPDATE lookups SET state = 'asking', ended_at = NULL WHERE id = ?", (lid,))       # as if it still waited
    c.commit()
    c.close()
    r = client.post(f"/api/lookups/{lid}/edit", json={"session_id": sid2, "page_token": tok2})
    assert r.status_code == 409 and r.json()["why"] == "not_asking" and _row(client, lid)["card_token_hash"] is None


def test_cancel_stops_the_reader(client, tmp_path):
    pidfile = tmp_path / "grandchild.pid"
    client.reader.script = {"mode": "hang", "grandchild": str(pidfile)}
    lid = queue(client.db, "when does the library open")
    client.app.state.lookups.wake()
    wait_state(client.db, lid, ("running",))
    end = time.monotonic() + 10
    while not pidfile.exists() and time.monotonic() < end:
        time.sleep(0.05)
    grand = int(pidfile.read_text())
    r = client.post(f"/api/lookups/{lid}/cancel", json={})
    assert r.status_code == 200 and r.json() == {"state": "failed"}
    row = _row(client, lid)
    assert row["error"] == "cancelled" and row["card_id"] is None
    end = time.monotonic() + 5
    while time.monotonic() < end:
        try:
            os.kill(grand, 0)
            with open(f"/proc/{grand}/stat") as f:
                if f.read().rsplit(")", 1)[1].split()[0] == "Z":
                    break
        except (ProcessLookupError, FileNotFoundError):
            break
        time.sleep(0.05)
    else:
        raise AssertionError("the reader's group was not killed")
    c = connect(client.db)
    assert c.execute("SELECT COUNT(*) FROM cards").fetchone()[0] == 0
    assert [tuple(x) for x in c.execute("SELECT kind, ok FROM egress")] == [("lookup", 0)]
    run = dict(c.execute("SELECT * FROM runs WHERE kind = 'lookup'").fetchone())
    c.close()
    assert run["ok"] == 0
    lid2 = queue(client.db, "a queued one")
    client.app.state.lookups._stopping = True                    # nothing takes it: cancelled while queued
    assert client.post(f"/api/lookups/{lid2}/cancel", json={}).json() == {"state": "failed"}
    assert client.post("/api/lookups/999/cancel", json={}).status_code == 404


def test_every_new_write_route_is_classified(client):
    paths = {(m, r.path) for r in client.app.routes for m in getattr(r, "methods", ()) if r.path.startswith("/api/lookups")}
    assert paths >= {("GET", "/api/lookups/{lookup_id}"), ("POST", "/api/lookups/{lookup_id}/edit"),
                     ("POST", "/api/lookups/{lookup_id}/confirm"), ("POST", "/api/lookups/{lookup_id}/cancel")}
    assert ("POST", "/api/lookups/{lookup_id}/confirm") in api.PRESS_ROUTES
    assert api.NOT_PRESS[("POST", "/api/lookups/{lookup_id}/edit")].startswith("It hands the holding page the token")
    assert api.NOT_PRESS[("POST", "/api/lookups/{lookup_id}/cancel")] == "It stops a reader he asked for; no task, no item."


def test_the_usage_line_counts_lookups_searches_and_fetches(client):
    c = connect(client.db)
    now = outside._now_iso()
    c.execute("INSERT INTO runs (kind, started_at, duration_ms, ok, cost_usd, claude, input_tokens, output_tokens) VALUES ('lookup', ?, 9000, 1, 0.03, 1, 10, 20)", (now,))
    c.execute("INSERT INTO runs (kind, started_at, duration_ms, ok, cost_usd, claude, input_tokens, output_tokens) VALUES ('lookup', ?, 9000, 0, 0.01, 1, 10, 20)", (now,))
    for s_, f_ in ((2, 1), (1, 3)):
        c.execute("INSERT INTO lookups (asked_at, question, qnorm, own_words, state, fetch, started_at, searches, fetches) "
                  "VALUES (?, 'q', 'q', 1, 'done', 1, ?, ?, ?)", (now, now, s_, f_))
    c.commit()
    got = usage.summary(c, client.app.state.cfg, 7)
    c.close()
    row = next(f for f in got["features"] if f["feature"] == "Web lookups")
    assert (row["runs"], row["failed"], round(row["cost_usd"], 2), row["searches"], row["fetches"], row["note"]) == (2, 1, 0.04, 3, 4, "search_fee_unknown")
    assert usage.FEATURES["lookup"] == "Web lookups"
    assert all("searches" not in f for f in got["features"] if f["feature"] != "Web lookups")


def test_lookups_and_egress_are_pruned_after_a_year(client):
    c = connect(client.db)
    old = "2020-01-01T00:00:00+00:00"
    for st in ("done", "failed", "asking"):
        c.execute("INSERT INTO lookups (asked_at, question, qnorm, own_words, state, fetch) VALUES (?, 'q', 'q', 1, ?, 1)", (old, st))
    c.execute("INSERT INTO lookups (asked_at, question, qnorm, own_words, state, fetch) VALUES (?, 'q', 'q', 1, 'done', 1)", (outside._now_iso(),))
    c.execute("INSERT INTO egress (at, kind, dest, what, confirmed_by, ok) VALUES (?, 'lookup', 'web search', 'q', 'own_words', 1)", (old,))
    c.execute("INSERT INTO egress (at, kind, dest, what, confirmed_by, ok) VALUES (?, 'lookup', 'web search', 'q', 'own_words', 1)", (outside._now_iso(),))
    c.commit()
    from factotum.scheduler import Scheduler
    k = connect(client.db)
    assert Scheduler(client.app.state.cfg, k)._prune_outside() == 3      # the nightly job's own step (a savepoint, then its commit)
    k.commit()
    k.close()
    assert sorted(r[0] for r in c.execute("SELECT state FROM lookups")) == ["asking", "done"]      # a live one is never pruned
    assert c.execute("SELECT COUNT(*) FROM egress").fetchone()[0] == 1
    c.close()
