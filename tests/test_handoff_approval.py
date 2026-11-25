"""Hand-off approval, Task 3: the send, the approval and the routes (design §5, §6.2, §7). The send asks the machine to store a
REQUEST and starts nothing; the row is `awaiting` and a notification asks for his approval; Approve passes the page's passkey
assertion to the machine, which verifies it against its own file and only then starts the run; Refuse and a lapse make the
card a draft again; a draft sent again is a new number. Settings routes manage machines, folders and passkeys. The machine is
the conftest's FakeMachine (`fake_machine`, the verifier here: a test key signs nothing); no notification leaves (send_all is
replaced)."""
import base64
import json
import sqlite3
import subprocess
import threading
from datetime import datetime, timedelta, timezone

import pytest

import conftest
from test_assist_step import app_client  # noqa: F401 — the fixture by name
from test_assist_turn import D, NOW, Sess, _days, db, world  # noqa: F401 — fixtures by name
from test_handoff_send import (ASSERTION, STARTED, approve, drafted, egress_rows, hcfg, local, machine_ok, req_ok, row, sheet)

from factotum import app_push, cards, config as C, handoff as H, handoff_machines as HM
from factotum.db import begin_write, connect, get_settings


@pytest.fixture
def pushed(monkeypatch):
    """Every notice the app would push (app_push.send_all replaced: nothing leaves)."""
    got = []

    def send_all(conn, cfg, notice, *, transport=None):
        got.append(notice)
        return {"devices": 1, "sent": 1, "removed": 0, "failed": 0, "errors": []}
    monkeypatch.setattr(app_push, "send_all", send_all)
    return got


@pytest.fixture
def ho(app_client, cfg, fake_machine, pushed):
    s, client, ptok = app_client
    assert client.put("/api/settings", json={"values": {"handoff.enabled": True}}).status_code == 200
    machine_ok(fake_machine, cfg)
    return s, client, fake_machine


def verbs(fm):
    return [x["verb"] for x in fm.calls if x["verb"] in ("request", "approve", "stop")]


def sent(client, cfg, s, **over):
    hid, cid = drafted(s, cfg)
    tok = sheet(client, cfg, hid, **over).json()["token"]
    r = client.post(f"/api/handoffs/{hid}/send", json={"token": tok, "device": "Desk"})
    assert r.status_code == 200, r.text
    return hid, cid, r


def requests_of(s):
    return s.read(lambda c: [dict(x) for x in c.execute("SELECT * FROM handoff_requests ORDER BY id")])


def test_send_asks_the_machine_and_starts_nothing(ho, cfg, pushed):
    s, client, fm = ho
    hid, cid = drafted(s, cfg)
    tok = sheet(client, cfg, hid).json()["token"]
    seen = {}

    def request(cmd, kw):
        c = sqlite3.connect(s.db)
        seen["egress"] = c.execute("SELECT ok FROM egress WHERE kind = 'handoff'").fetchall()
        c.close()
        return req_ok(json.loads(kw["input"]))
    fm.answer("request", request)
    r = client.post(f"/api/handoffs/{hid}/send", json={"token": tok})
    assert r.status_code == 200 and r.json()["state"] == "awaiting" and r.json()["words"] == ["Waiting for your approval."]
    assert verbs(fm) == ["request"] and fm.calls[-1]["json"]["prompt"] == row(s, hid)["prompt"]
    assert seen["egress"] == [(None,)]                                                  # written and committed before the machine
    assert [e["ok"] for e in egress_rows(s)] == [1]
    assert row(s, hid)["state"] == "awaiting" and s.read(cards.get, cid)["state"] == "waiting"
    rid = row(s, hid)["request_id"]
    assert len(pushed) == 1
    n = pushed[0]
    assert (n["title"], n["actions"], n["path"], n["tag"], n["urgency"]) == ("Approve a hand-off?", [], f"/c/{cid}", f"ho-{rid}", "high")
    name, _ = local(cfg)
    repo = next(f["repo"] for f in C.get(cfg, "handoff.folders") if f["machine"] == name)       # read, never written in a test
    assert n["body"] == f"{name} · {repo} · act" and 540 <= n["ttl"] <= 600
    p = r.json()["handoff"]
    assert p["approval"]["challenge"] == "Y2hhbGxlbmdlLW9mLXRoZS10ZXN0" and p["approval"]["rp_id"] == "factotum.invalid"
    assert p["approval"]["ids"] == []                                                   # no passkey stored here: none both know
    assert set(p["approval"]) == {"challenge", "expires_at", "summary", "ids", "rp_id"}


def test_the_notice_lives_as_long_as_the_request():
    base = {"id": 3, "card_id": 9, "request_id": 12, "machine": "boxa", "repo": "example-org/app", "may": "plan"}
    at = datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc)

    def notice(seconds):
        a = json.dumps({"expires_at": (at + timedelta(seconds=seconds)).isoformat()})
        return H.approval_notice(dict(base, approve_json=a), now=at)
    assert notice(600)["ttl"] == 600 and notice(5)["ttl"] == 60 and notice(-30)["ttl"] == 60 and notice(9000)["ttl"] == 3600
    assert H.approval_notice(dict(base, approve_json=None), now=at)["ttl"] == 600
    n = notice(300)
    assert n == {"title": "Approve a hand-off?", "body": "boxa · example-org/app · plan", "path": "/c/9", "tag": "ho-12", "actions": [],
                 "urgency": "high", "ttl": 300}


def test_the_request_carries_exactly_the_card(ho, cfg):
    s, client, fm = ho
    name, key = local(cfg)
    r = client.put(f"/api/handoff/machines/{name}/folders/{key}", json={"allow": ["Bash(npm test *)", "Read"], "model": "claude-sonnet-4-5"})
    assert r.status_code == 200, r.text
    hid, _, _ = sent(client, cfg, s)
    rw = row(s, hid)
    q = [x for x in fm.calls if x["verb"] == "request"][0]
    assert q["args"] == [str(rw["request_id"])]
    folder = next(f for f in C.get(cfg, "handoff.folders") if f["machine"] == name)
    assert q["json"] == {"hid": rw["request_id"], "path": folder["path"], "default_branch": "main", "where": "worktree", "may": "act",
                         "budget": 5.0, "hours": 4.0, "uuid": requests_of(s)[0]["uuid"], "allow": ["Bash(npm test *)", "Read"],
                         "model": "claude-sonnet-4-5", "prompt": rw["prompt"]}
    assert rw["claude_session_id"] == requests_of(s)[0]["uuid"] and requests_of(s)[0]["handoff_id"] == hid


def test_approve_passes_the_assertion_on_and_runs(ho, cfg):
    s, client, fm = ho
    hid, cid, _ = sent(client, cfg, s)
    rid = row(s, hid)["request_id"]
    r = approve(client, hid)
    assert r.status_code == 200 and r.json()["state"] == "running", r.text
    a = [x for x in fm.calls if x["verb"] == "approve"][0]
    assert a["args"] == [str(rid)] and a["json"] == ASSERTION
    rw = row(s, hid)
    assert (rw["state"], rw["approved_by"], rw["worktree"], rw["error"]) == ("running", "Test phone", STARTED["worktree"], None)
    assert rw["last_event_at"] and rw["sent_at"] == rw["last_event_at"]
    c = s.read(cards.get, cid)
    assert (c["state"], c["decided_how"]) == ("accepted", "tap")
    assert requests_of(s)[0]["outcome"] == "approved" and r.json()["handoff"]["approval"] is None
    for bad in ({**ASSERTION, "id": "x" * 2049}, {**ASSERTION, "signature": "a+b"}, {k: v for k, v in ASSERTION.items() if k != "id"},
                {**ASSERTION, "extra": "x"}, {**ASSERTION, "id": 7}):
        assert client.post(f"/api/handoffs/{hid}/approve", json=bad).status_code == 400
    assert client.post("/api/handoffs/99999/approve", json=dict(ASSERTION, request_id=1)).status_code == 404
    assert client.post(f"/api/handoffs/{hid}/approve", json=ASSERTION).status_code == 400              # no request named
    assert client.post(f"/api/handoffs/{hid}/approve", json=dict(ASSERTION, request_id=True)).status_code == 400


def test_not_approved_leaves_it_waiting(ho, cfg):
    s, client, fm = ho
    hid, cid, _ = sent(client, cfg, s)
    fm.answer("approve", {"ok": False, "why": "not_approved", "touched": False})
    r = approve(client, hid)
    assert r.status_code == 200 and (r.json()["state"], r.json()["error"]) == ("awaiting", "not_approved")
    assert r.json()["handoff"]["approval"] is not None and s.read(cards.get, cid)["state"] == "waiting"
    fm.answer("approve", STARTED)                                                       # he tries again: it runs
    assert approve(client, hid).json()["state"] == "running"


def test_an_untouched_refusal_returns_the_draft_with_its_reason(ho, cfg):
    s, client, fm = ho
    hid, cid, _ = sent(client, cfg, s)
    fm.answer("approve", {"ok": False, "why": "dirty", "touched": False})
    r = approve(client, hid)
    name, _ = local(cfg)
    assert (r.json()["state"], r.json()["error"]) == ("draft", "dirty")
    assert r.json()["words"] == [HM.WORDS["r_dirty"].format(machine=name), H.SAID["not_sent"]]       # why, not "not sent"
    rw = row(s, hid)
    assert (rw["sent_at"], rw["claude_session_id"], rw["approve_json"]) == (None, None, None)
    assert s.read(cards.get, cid)["state"] == "waiting" and requests_of(s)[0]["outcome"] == "dirty"
    fm.answer("approve", {"ok": False, "why": "something the machine made up", "touched": False})
    hid2, _, _ = sent(client, cfg, s)
    assert approve(client, hid2).json()["error"] == "bad_reply"                        # never a machine's own words


def test_a_launch_that_had_begun_uses_the_card_up(ho, cfg):
    s, client, fm = ho
    hid, cid, _ = sent(client, cfg, s)
    fm.answer("approve", {"ok": False, "why": "worktree", "touched": True})
    r = approve(client, hid)
    assert (r.json()["state"], r.json()["error"]) == ("failed", "not_started")
    assert s.read(cards.get, cid)["state"] == "accepted" and requests_of(s)[0]["outcome"] == "worktree"
    assert s.read(lambda c: c.execute("SELECT COUNT(*) FROM runs WHERE kind = 'handoff'").fetchone()[0]) == 0


def test_a_lost_approve_answer_is_starting_for_the_poll(ho, cfg):
    s, client, fm = ho
    hid, cid, _ = sent(client, cfg, s)
    fm.answer("approve", subprocess.TimeoutExpired("x", 1))
    r = approve(client, hid)
    assert (r.json()["state"], r.json()["error"]) == ("starting", "unreachable")
    assert s.read(cards.get, cid)["state"] == "waiting" and requests_of(s)[0]["outcome"] == "unknown"     # not used up until known
    at = datetime.fromisoformat(row(s, hid)["sent_at"])
    fm.answer("status", {"state": "unknown"})                                          # the wrapper knows nothing of it
    H.poll(s.db, hcfg(cfg), now=at + timedelta(minutes=1))
    assert row(s, hid)["state"] == "starting"
    H.poll(s.db, hcfg(cfg), now=at + timedelta(minutes=2))
    assert (row(s, hid)["state"], row(s, hid)["error"]) == ("lost", "unreachable")    # lost track of, never "Nothing ran"
    assert s.read(cards.get, cid)["state"] == "accepted"                                # it may have run: the card is used up now
    assert [x["args"] for x in fm.calls if x["verb"] == "status"][-1] == [str(row(s, hid)["request_id"])]


def test_refuse_drops_the_request_and_returns_the_draft(ho, cfg):
    s, client, fm = ho
    hid, cid, _ = sent(client, cfg, s)
    rid = row(s, hid)["request_id"]
    fm.answer("stop", {"stopped": True})
    r = client.post(f"/api/handoffs/{hid}/refuse", json={})
    assert r.status_code == 200 and (r.json()["state"], r.json()["error"]) == ("draft", "not_approved")
    assert r.json()["words"] == ["Not approved. Nothing ran."]
    assert [x["args"] for x in fm.calls if x["verb"] == "stop"] == [[str(rid)]] and "approve" not in verbs(fm)
    assert s.read(cards.get, cid)["state"] == "waiting" and requests_of(s)[0]["outcome"] == "refused"
    r = client.post(f"/api/handoffs/{hid}/refuse", json={})                            # a draft is not waiting for anything
    assert r.status_code == 409 and r.json()["why"] == "not_awaiting"
    r = approve(client, hid)
    assert r.status_code == 200 and r.json()["already"] == "draft" and "approve" not in verbs(fm)
    fm.answer("stop", subprocess.TimeoutExpired("x", 1))                               # a machine that does not answer: still a draft
    hid2, _, _ = sent(client, cfg, s)
    assert client.post(f"/api/handoffs/{hid2}/refuse", json={}).json()["state"] == "draft"


def test_a_request_not_approved_in_time_lapses_to_a_draft(ho, cfg):
    s, client, fm = ho
    hid, cid, _ = sent(client, cfg, s)
    exp = datetime.fromisoformat(json.loads(row(s, hid)["approve_json"])["expires_at"])
    n = len(fm.calls)
    assert H.poll(s.db, hcfg(cfg), now=exp + timedelta(seconds=H.CLOCK_SLACK_S - 1)) == 0 and row(s, hid)["state"] == "awaiting"
    assert H.poll(s.db, hcfg(cfg), now=exp + timedelta(seconds=H.CLOCK_SLACK_S + 1)) == 1
    rw = row(s, hid)
    assert (rw["state"], rw["error"]) == ("draft", "lapsed") and len(fm.calls) == n     # no machine call
    assert H.state_words(None, hcfg(cfg), rw) == ["Not approved. Nothing ran."]
    assert requests_of(s)[0]["outcome"] == "lapsed" and s.read(cards.get, cid)["state"] == "waiting"
    c = connect(s.db)                                                                    # a request whose answer never came back
    begin_write(c)
    c.execute("UPDATE handoffs SET state = 'awaiting', approve_json = NULL, sent_at = ? WHERE id = ?", (exp.isoformat(), hid))
    c.commit()
    c.close()
    assert H.poll(s.db, hcfg(cfg), now=exp + timedelta(minutes=14)) == 0
    assert H.poll(s.db, hcfg(cfg), now=exp + timedelta(minutes=15)) == 1 and row(s, hid)["error"] == "unreachable"
    with H.held(hid):                                                                    # never while an approve is on its way
        c = connect(s.db)
        begin_write(c)
        c.execute("UPDATE handoffs SET state = 'awaiting', approve_json = NULL WHERE id = ?", (hid,))
        c.commit()
        c.close()
        assert H.poll(s.db, hcfg(cfg), now=exp + timedelta(hours=2)) == 0 and row(s, hid)["state"] == "awaiting"


def test_a_refused_or_lost_request_returns_the_draft_and_stops_the_number(ho, cfg, pushed):
    s, client, fm = ho
    fm.answer("request", {"ok": False, "why": "busy"})
    hid, cid, r = sent(client, cfg, s)
    name, _ = local(cfg)
    assert (r.json()["state"], r.json()["error"]) == ("draft", "busy")
    assert r.json()["words"] == [HM.WORDS["r_busy"].format(machine=name), H.SAID["not_sent"]]
    assert "stop" not in verbs(fm) and [e["ok"] for e in egress_rows(s)] == [0] and pushed == []
    fm.answer("request", b"not json")                                                   # unreadable: it may be stored there
    hid2, _, r = sent(client, cfg, s)
    assert (r.json()["state"], r.json()["error"]) == ("draft", "unreachable")
    rid = row(s, hid2)["request_id"]
    assert [x["args"] for x in fm.calls if x["verb"] == "stop"] == [[str(rid)]] and [e["ok"] for e in egress_rows(s)] == [0, None]
    fm.answer("request", {"ok": True, "challenge": "not base64url!", "expires_at": "2099-01-01T00:00:00Z", "summary": {}})
    hid3, _, r = sent(client, cfg, s)                                                   # an answer of another shape: the same
    assert (r.json()["state"], r.json()["error"]) == ("draft", "unreachable") and pushed == []
    assert [x["outcome"] for x in requests_of(s)] == ["busy", "unreachable", "unreachable"]


def test_a_draft_sent_again_is_a_new_number_and_uuid(ho, cfg):
    s, client, fm = ho
    hid, _, _ = sent(client, cfg, s)
    fm.answer("stop", {"stopped": True})
    client.post(f"/api/handoffs/{hid}/refuse", json={})
    tok = sheet(client, cfg, hid).json()["token"]
    assert client.post(f"/api/handoffs/{hid}/send", json={"token": tok}).json()["state"] == "awaiting"
    rq = requests_of(s)
    assert len(rq) == 2 and rq[0]["uuid"] != rq[1]["uuid"] and rq[0]["id"] != rq[1]["id"]
    assert [x["args"] for x in fm.calls if x["verb"] == "request"] == [[str(rq[0]["id"])], [str(rq[1]["id"])]]
    assert [x["json"]["uuid"] for x in fm.calls if x["verb"] == "request"] == [rq[0]["uuid"], rq[1]["uuid"]]
    assert len(egress_rows(s)) == 2 and row(s, hid)["request_id"] == rq[1]["id"] and row(s, hid)["claude_session_id"] == rq[1]["uuid"]


def test_a_second_approve_answers_the_state_the_first_left(ho, cfg):
    s, client, fm = ho
    hid, _, _ = sent(client, cfg, s)
    assert approve(client, hid).json()["state"] == "running"
    r = approve(client, hid)
    assert r.status_code == 200 and r.json()["already"] == "running"
    assert verbs(fm).count("approve") == 1
    hid2, _, _ = sent(client, cfg, s)
    with H.held(hid2):                                                                   # one on its way already: busy, nothing sent
        r = approve(client, hid2)
        assert r.status_code == 409 and r.json()["why"] == "busy"
        assert client.post(f"/api/handoffs/{hid2}/refuse", json={}).json()["why"] == "busy"
    assert verbs(fm).count("approve") == 1


def test_a_machine_switched_off_while_awaiting(ho, cfg):
    s, client, fm = ho
    hid, _, _ = sent(client, cfg, s)
    name, _ = local(cfg)
    fm.answer("stop", {"stopped": True})
    r = client.post(f"/api/handoff/machines/{name}/enabled", json={"on": False})
    assert r.status_code == 200 and next(m for m in r.json()["machines"] if m["name"] == name)["off"] is True
    r = approve(client, hid)
    assert r.status_code == 409 and r.json()["why"] == "machine_off" and r.json()["detail"] == HM.WORDS["machine_off"].format(machine=name)
    assert "approve" not in verbs(fm) and [x["args"] for x in fm.calls if x["verb"] == "stop"] == [[str(row(s, hid)["request_id"])]]
    assert (row(s, hid)["state"], row(s, hid)["error"]) == ("draft", "machine_off")
    assert client.post(f"/api/handoff/machines/{name}/enabled", json={"on": True}).status_code == 200
    assert next(m for m in client.get("/api/handoff/machines").json()["machines"] if m["name"] == name)["off"] is False


def test_a_folder_removed_or_changed_while_awaiting_is_never_approved(ho, cfg):
    """FIX 2 (Review Focus 4): the folder the request was confirmed against is gone from Settings, or its allow list is no
    longer what the request carries: Approve drops the request there with a stop, the card is a draft again "That folder
    changed in Settings. Nothing ran.", 409, and the machine's `approve` is never called."""
    s, client, fm = ho
    name, key = local(cfg)
    fm.answer("stop", {"stopped": True})
    for change in ("allow", "removed"):
        hid, cid, _ = sent(client, cfg, s)
        if change == "allow":
            r = client.put(f"/api/handoff/machines/{name}/folders/{key}", json={"allow": ["Bash(rm *)"]})
        else:
            r = client.request("DELETE", f"/api/handoff/machines/{name}/folders/{key}", json={})
        assert r.status_code == 200, r.text
        r = approve(client, hid)
        assert r.status_code == 409 and r.json()["why"] == "folder_changed" and r.json()["detail"] == "That folder changed in Settings. Nothing ran."
        assert "approve" not in verbs(fm) and [x["args"] for x in fm.calls if x["verb"] == "stop"][-1] == [str(row(s, hid)["request_id"])]
        assert (row(s, hid)["state"], row(s, hid)["error"]) == ("draft", "folder_changed") and s.read(cards.get, cid)["state"] == "waiting"
        assert r.json()["handoff"]["said"] == ["That folder changed in Settings. Nothing ran."]
        if change == "allow":
            assert client.put(f"/api/handoff/machines/{name}/folders/{key}", json={"allow": []}).status_code == 200


def test_approve_claims_the_row_before_the_machine(ho, cfg):
    """FIX 1: the row is `starting` (claimed, committed) by the time the machine is asked, so neither a Refuse nor a lapse
    can meet it, and Refuse on it answers busy."""
    s, client, fm = ho
    hid, _, _ = sent(client, cfg, s)
    seen = {}

    def approve_(cmd, kw):
        c = sqlite3.connect(s.db)
        seen["state"] = c.execute("SELECT state, error FROM handoffs WHERE id = ?", (hid,)).fetchone()
        c.close()
        seen["refuse"] = client.post(f"/api/handoffs/{hid}/refuse", json={}).json()
        return STARTED
    fm.answer("approve", approve_)
    assert approve(client, hid).json()["state"] == "running"
    assert seen["state"] == ("starting", "unreachable") and seen["refuse"]["why"] == "busy"
    hid2, _, _ = sent(client, cfg, s)
    c = connect(s.db)
    begin_write(c)
    c.execute("UPDATE handoffs SET state = 'starting' WHERE id = ?", (hid2,))
    c.commit()
    c.close()
    r = client.post(f"/api/handoffs/{hid2}/refuse", json={})
    assert r.status_code == 409 and r.json()["why"] == "busy"


def test_a_refuse_that_wins_the_race_means_the_approve_calls_no_machine(ho, cfg, monkeypatch):
    """FIX 1, the review's race: the approve read the row `awaiting`, then a Refuse (whose stop never reached the machine)
    made it a draft before the approve's claim: the claim finds a draft and the machine is never asked to approve."""
    s, client, fm = ho
    hid, _, _ = sent(client, cfg, s)
    real = H.changed_since

    def refuse_meanwhile(ecfg, row):                     # between the approve's read and its claim
        c = connect(s.db)
        begin_write(c)
        H._back_to_draft(c, H.get(c, hid), "not_approved", "2026-11-25T12:00:00+00:00", outcome="refused")
        c.commit()
        c.close()
        return real(ecfg, row)
    monkeypatch.setattr(H, "changed_since", refuse_meanwhile)
    r = approve(client, hid)
    assert r.status_code == 200 and r.json()["already"] == "draft"
    assert "approve" not in verbs(fm) and row(s, hid)["state"] == "draft"
    monkeypatch.setattr(H, "changed_since", real)
    hid2, _, _ = sent(client, cfg, s)                     # another request number than the one named: nothing sent
    r = client.post(f"/api/handoffs/{hid2}/approve", json=dict(ASSERTION, request_id=row(s, hid2)["request_id"] + 7))
    assert r.status_code == 409 and r.json()["why"] == "stale" and "approve" not in verbs(fm)
    c = connect(s.db)
    begin_write(c)
    assert H.claim(c, hid, row(s, hid)["request_id"]) == {"already": "draft"}
    c.rollback()
    c.close()


def test_a_failed_write_after_a_launch_leaves_starting_and_the_poll_finds_the_run(ho, cfg, monkeypatch):
    """FIX 1, carried: the machine launched but `approved` could not write: the row stays `starting` (never `awaiting`, which
    would lapse as "Nothing ran."), and the poll finds the run and uses the card up."""
    s, client, fm = ho
    hid, cid, _ = sent(client, cfg, s)

    def boom(*a, **k):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(H, "approved", boom)
    with pytest.raises(sqlite3.OperationalError):
        approve(client, hid)
    assert (row(s, hid)["state"], row(s, hid)["error"]) == ("starting", "unreachable") and s.read(cards.get, cid)["state"] == "waiting"
    assert H.lapse(None, row(s, hid), now=datetime.now(timezone.utc) + timedelta(hours=2)) is False    # a lapse never meets it
    fm.answer("status", {"state": "running", "alive": True, "last_event_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                         "supervisor": "alive"})
    H.poll(s.db, hcfg(cfg))
    assert row(s, hid)["state"] == "running" and s.read(cards.get, cid)["state"] == "accepted"


def test_a_starting_row_the_machine_still_holds_pending_waits_again(ho, cfg):
    """FIX 1: an approval whose answer was lost, while the machine still holds the request (`status` answers pending): the
    approval never took effect there, so the card is awaiting again (its own send time and the approval block back); once
    its time has passed, a draft "Not approved. Nothing ran." and a stop for that number. Never "lost"."""
    s, client, fm = ho
    hid, cid, _ = sent(client, cfg, s)
    made = row(s, hid)["sent_at"]
    exp = datetime.fromisoformat(json.loads(row(s, hid)["approve_json"])["expires_at"])
    fm.answer("approve", subprocess.TimeoutExpired("x", 1))
    assert approve(client, hid).json()["state"] == "starting"
    claimed = datetime.fromisoformat(row(s, hid)["sent_at"])

    def back():                                           # the card waits again, as a draft or an awaiting card does
        rw = row(s, hid)
        assert rw["approved_by"] is None and s.read(cards.get, cid)["state"] == "waiting"
        assert cid in [c["id"] for c in s.read(lambda c: cards.waiting(c, kinds=("prompt",)))]
        return rw
    assert row(s, hid)["approved_by"] == "Test phone" and s.read(cards.get, cid)["state"] == "waiting"
    fm.answer("status", {"state": "pending", "expires_at": exp.strftime("%Y-%m-%dT%H:%M:%SZ")})
    # the follow-up of the re-review: `pending` just after the claim is not believed (the wrapper may still be launching)
    assert H.poll(s.db, hcfg(cfg), now=claimed + H.NOT_STARTED_AFTER - timedelta(seconds=1)) == 0 and row(s, hid)["state"] == "starting"
    assert H.poll(s.db, hcfg(cfg), now=claimed + H.NOT_STARTED_AFTER) == 1
    rw = back()
    assert (rw["state"], rw["error"], rw["sent_at"]) == ("awaiting", None, made)
    assert client.get(f"/api/handoffs/{hid}").json()["approval"] is not None
    fm.answer("approve", subprocess.TimeoutExpired("x", 1))
    assert approve(client, hid).json()["state"] == "starting"
    fm.answer("stop", {"stopped": True})
    n = len([x for x in fm.calls if x["verb"] == "stop"])
    assert H.poll(s.db, hcfg(cfg), now=exp + timedelta(seconds=H.CLOCK_SLACK_S + 1)) == 1
    rw = back()
    assert (rw["state"], rw["error"]) == ("draft", "lapsed") and H.state_words(None, hcfg(cfg), rw) == ["Not approved. Nothing ran."]
    assert len([x for x in fm.calls if x["verb"] == "stop"]) == n + 1


def test_an_orphaned_folder_entry_never_jams_settings(ho, cfg):
    """FIX 5: an entry of a machine the file no longer names is kept, never offered, listed for Remove; the folder routes
    validate only the entry they touch; DELETE reaches the orphan by its stored machine text; PUT /api/settings stays
    strict; an entry naming a machine by its alias belongs to it."""
    s, client, fm = ho
    name, key = local(cfg)
    alias = next(m for m in C.get(cfg, "handoff.machines") if m["name"] == name)["aliases"][0]
    stored = [dict(f) for f in C.get(cfg, "handoff.folders")]
    orphan = {"machine": "GoneBox", "key": "oldone", "path": "/home/you/old", "repo": "example-org/old", "default_branch": "main"}
    c = connect(s.db)
    from factotum.db import set_setting
    set_setting(c, "handoff.folders", stored + [orphan])
    c.commit()
    c.close()
    got = client.get("/api/handoff/machines").json()
    assert got["orphans"] == [{"machine": "GoneBox", "key": "oldone", "path": "/home/you/old"}]
    assert client.get("/api/settings").json()["handoff"]["orphans"] == got["orphans"]
    assert all(f["key"] != "oldone" for m in got["machines"] for f in m["folders"])
    assert client.put(f"/api/handoff/machines/{name}/folders/{key}", json={"may": "plan"}).status_code == 200
    fm.answer("check", conftest.v2_check("example-org/another-repo", path="/home/you/work/another-repo"))
    r = client.post(f"/api/handoff/machines/{name}/folders", json={"path": "/home/you/work/another-repo"})
    assert r.status_code == 200, r.text
    assert orphan in s.read(get_settings)["handoff.folders"]                              # kept as it was
    r = client.put("/api/settings", json={"values": {"handoff.folders": s.read(get_settings)["handoff.folders"]}})
    assert r.status_code == 400 and r.json()["detail"] == HM.WORDS["folder_machine"]       # the generic PUT stays strict
    r = client.request("DELETE", "/api/handoff/machines/gonebox/folders/oldone", json={})
    assert r.status_code == 200 and r.json()["orphans"] == [] and orphan not in s.read(get_settings)["handoff.folders"]
    assert client.request("DELETE", "/api/handoff/machines/gonebox/folders/oldone", json={}).status_code == 404
    c = connect(s.db)
    set_setting(c, "handoff.folders", [dict(stored[0], machine=alias.upper())])                # named by its alias
    c.commit()
    c.close()
    m = next(x for x in client.get("/api/handoff/machines").json()["machines"] if x["name"] == name)
    assert [f["key"] for f in m["folders"]] == [key] and client.get("/api/handoff/machines").json()["orphans"] == []
    assert client.put(f"/api/handoff/machines/{name}/folders/{key}", json={"hours": 3}).status_code == 200


def test_the_folder_routes(ho, cfg):
    s, client, fm = ho
    name, key = local(cfg)
    fm.answer("check", conftest.v2_check("example-org/another-repo", path="/home/you/work/another-repo", default_branch="trunk"))
    r = client.post(f"/api/handoff/machines/{name}/folders/check", json={"path": "/home/you/work/another-repo/"})
    assert r.status_code == 200 and (r.json()["repo"], r.json()["default_branch"], r.json()["key"]) == ("example-org/another-repo", "trunk", "another-repo")
    assert fm.calls[-1]["json"] == {"path": "/home/you/work/another-repo/"}
    before = list(C.get(cfg, "handoff.folders"))
    r = client.post(f"/api/handoff/machines/{name}/folders", json={"path": "/home/you/work/another-repo/", "may": "plan", "hours": 2})
    assert r.status_code == 200, r.text
    f = r.json()["folder"]
    assert (f["machine"], f["key"], f["path"], f["repo"], f["default_branch"], f["may"], f["hours"]) == \
        (name, "another-repo", "/home/you/work/another-repo", "example-org/another-repo", "trunk", "plan", 2)
    saved = s.read(get_settings)["handoff.folders"]
    assert saved[:len(before)] == before and len(saved) == len(before) + 1
    m = next(x for x in client.get("/api/handoff/machines").json()["machines"] if x["name"] == name)
    assert set(m) >= {"name", "route", "off", "ready", "limits", "approvers", "folders", "file_folders"}
    assert [x["key"] for x in m["folders"]] == [key, "another-repo"]
    r = client.post(f"/api/handoff/machines/{name}/folders", json={"path": "/home/you/work/another-repo"})       # the same repo again
    assert r.status_code == 200 and r.json()["folder"]["key"] == "another-repo-2"
    for body, why in (({"path": "/x", "repo": "a/b"}, "fields"), ({"path": "/x", "default_branch": "main"}, "fields"),
                      ({"path": "relative"}, "path"), ({"may": "plan"}, "fields")):
        assert client.post(f"/api/handoff/machines/{name}/folders", json=body).json()["why"] == why, body
    n = len(s.read(get_settings)["handoff.folders"])
    fm.answer("check", conftest.v2_check("x", ok=False, why="not_a_checkout"))
    r = client.post(f"/api/handoff/machines/{name}/folders", json={"path": "/home/you/notes"})
    assert r.status_code == 400 and r.json()["why"] == "not_a_checkout" and r.json()["detail"] == HM.WORDS["r_not_a_checkout"].format(machine=name)
    fm.answer("check", dict(conftest.v2_check("example-org/nob"), default_branch=None))
    r = client.post(f"/api/handoff/machines/{name}/folders", json={"path": "/home/you/nob"})
    assert r.status_code == 400 and r.json()["why"] == "no_default_branch"
    assert len(s.read(get_settings)["handoff.folders"]) == n                            # nothing saved
    assert client.post("/api/handoff/machines/nowhere/folders", json={"path": "/x"}).status_code == 404
    r = client.put(f"/api/handoff/machines/{name}/folders/another-repo", json={"may": "edits", "default_branch": "release/2", "allow": ["Read"]})
    assert r.status_code == 200 and (r.json()["folder"]["may"], r.json()["folder"]["default_branch"], r.json()["folder"]["allow"]) == ("edits", "release/2", ["Read"])
    for body in ({"path": "/elsewhere"}, {"repo": "a/b"}, {"key": "x"}, {"machine": name}):
        assert client.put(f"/api/handoff/machines/{name}/folders/another-repo", json=body).status_code == 400, body
    for body in ({"default_branch": "-x"}, {"default_branch": "a..b"}, {"hours": 2.001}, {"may": "everything"}, {"allow": ["-rf"]}):
        r = client.put(f"/api/handoff/machines/{name}/folders/another-repo", json=body)
        assert r.status_code == 400 and r.json()["detail"] in HM.WORDS.values(), body
    assert client.put(f"/api/handoff/machines/{name}/folders/nope", json={"may": "plan"}).status_code == 404
    assert client.request("DELETE", f"/api/handoff/machines/{name}/folders/another-repo-2", json={}).status_code == 200
    assert client.request("DELETE", f"/api/handoff/machines/{name}/folders/another-repo-2", json={}).status_code == 404
    assert [x["key"] for x in s.read(get_settings)["handoff.folders"] if x["machine"] == name] == [key, "another-repo"]
    r = client.put("/api/settings", json={"values": {"handoff.folders": [{"machine": "nowhere"}], "handoff.enabled": False}})
    assert r.status_code == 400 and r.json()["detail"] == HM.WORDS["folder_machine"]
    assert s.read(get_settings)["handoff.enabled"] is True                              # nothing written, not even the other key
    r = client.put("/api/settings", json={"values": {"handoff.machines_off": ["nowhere"]}})
    assert r.status_code == 400 and r.json()["detail"] == HM.WORDS["off_unknown"]
    assert client.post(f"/api/handoff/machines/{name}/enabled", json={"on": "no"}).status_code == 400
    assert client.post("/api/handoff/machines/nowhere/enabled", json={"on": False}).status_code == 404
    assert "start" not in [x["verb"] for x in fm.calls]


def test_the_passkey_routes(ho, cfg):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    s, client, fm = ho
    pub = ec.generate_private_key(ec.SECP256R1()).public_key()
    spki = base64.urlsafe_b64encode(pub.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode().rstrip("=")
    assert client.get("/api/passkeys").json() == {"passkeys": [], "rp_id": None}
    r = client.post("/api/passkeys", json={"credential_id": conftest.TEST_APPROVER["id"], "spki": spki, "label": "  My  phone "})
    assert r.status_code == 200, r.text
    pk = r.json()["passkey"]
    assert pk["label"] == "My phone" and len(base64.urlsafe_b64decode(pk["public"] + "==")) == 65
    assert [x["id"] for x in client.get("/api/passkeys").json()["passkeys"]] == [pk["id"]]
    ed = base64.urlsafe_b64encode(b"\x30" * 44).decode().rstrip("=")
    for body, why in (({"credential_id": conftest.TEST_APPROVER["id"], "spki": spki, "label": "Again"}, "taken"),
                      ({"credential_id": "short", "spki": spki, "label": "x"}, "credential_id"),
                      ({"credential_id": "Y3JlZGVudGlhbC1pZC0y", "spki": ed, "label": "x"}, "key"),
                      ({"credential_id": "Y3JlZGVudGlhbC1pZC0y", "spki": "not base64!", "label": "x"}, "key"),
                      ({"credential_id": "Y3JlZGVudGlhbC1pZC0y", "spki": spki, "label": ""}, "label"),
                      ({"credential_id": "Y3JlZGVudGlhbC1pZC0y", "spki": spki, "label": "x", "public": "y"}, "key")):
        r = client.post("/api/passkeys", json=body)
        assert r.status_code == 400 and r.json()["why"] == why, (body, r.text)
    hid, _, _ = sent(client, cfg, s)
    assert client.get(f"/api/handoffs/{hid}").json()["approval"]["ids"] == [conftest.TEST_APPROVER["id"]]   # both know it
    assert client.request("DELETE", f"/api/passkeys/{pk['id']}", json={}).status_code == 200
    assert client.request("DELETE", f"/api/passkeys/{pk['id']}", json={}).status_code == 404
    assert client.get("/api/passkeys").json()["passkeys"] == []


def test_a_drafts_repository_is_compared_case_blind_at_confirm(ho, cfg):
    """7a: a draft made before folders moved to Settings may hold its repository in another case or with ".git"."""
    s, client, fm = ho
    hid, _ = drafted(s, cfg)
    c = connect(s.db)
    begin_write(c)
    repo = row(s, hid)["repo"]
    c.execute("UPDATE handoffs SET repo = ? WHERE id = ?", (repo.upper() + ".git", hid))
    c.commit()
    c.close()
    r = sheet(client, cfg, hid)
    assert r.status_code == 200, r.text
    assert client.post(f"/api/handoffs/{hid}/send", json={"token": r.json()["token"]}).json()["state"] == "awaiting"


def test_how_did_that_go_says_why_a_card_came_back(ho, cfg):
    """7b: "how did that go?" (`status_for`) answers for a draft that came back from a refused, lapsed or lost request with
    that reason, not as if nothing had been sent."""
    s, client, fm = ho
    fm.answer("request", {"ok": False, "why": "busy"})
    hid, cid, _ = sent(client, cfg, s)
    name, _ = local(cfg)
    c = s.c()
    out = H.status_for(c, hcfg(cfg), session_id=s.sid)
    assert out["status"] == "draft" and out["handoff"] == f"h:{hid}"
    assert out["say"] == [HM.WORDS["r_busy"].format(machine=name), H.SAID["not_sent"]]
    c.close()


def test_no_lock_is_held_across_the_request_the_approve_or_the_push(ho, cfg, monkeypatch):
    s, client, fm = ho
    lock = client.app.state.commit_lock
    seen = []

    def free():
        got = []

        def probe():
            ok = lock.acquire(blocking=False)
            got.append(ok)
            if ok:
                lock.release()
        th = threading.Thread(target=probe)
        th.start()
        th.join()
        other = sqlite3.connect(s.db, timeout=0.2)
        try:
            other.execute("BEGIN IMMEDIATE")
            other.rollback()
            begin = True
        except sqlite3.OperationalError:
            begin = False
        other.close()
        seen.append((got[0], begin))
    fm.answer("request", lambda cmd, kw: free() or req_ok(json.loads(kw["input"])))
    fm.answer("approve", lambda cmd, kw: free() or STARTED)

    def send_all(conn, c, notice, *, transport=None):
        free()
        return {"devices": 0, "sent": 0}
    monkeypatch.setattr(app_push, "send_all", send_all)
    hid, _, _ = sent(client, cfg, s)
    assert approve(client, hid).json()["state"] == "running"
    hid2, _, _ = sent(client, cfg, s)
    fm.answer("stop", lambda cmd, kw: free() or {"stopped": True})
    client.post(f"/api/handoffs/{hid2}/refuse", json={})
    assert seen == [(True, True)] * 6                                                   # request, push, approve, request, push, stop


def test_confirm_holds_the_sheet_to_the_machines_limits(ho, cfg):
    s, client, fm = ho
    name, key = local(cfg)
    assert client.put(f"/api/handoff/machines/{name}/folders/{key}", json={"may": "plan"}).status_code == 200
    ecfg = C.effective(hcfg(cfg), s.read(get_settings))
    s.seq += 1
    c = connect(s.db)
    begin_write(c)
    res = H.draft(c, ecfg, D, session_id=s.sid, seq=s.seq, fields={"goal": "Fix the README", "steps": ["Fix it"]})
    c.commit()
    c.close()
    hid = int(res["handoff"][2:])
    assert row(s, hid)["may"] == "plan"                                                 # the folder's default
    HM.forget()
    machine_ok(fm, cfg, most="edits")

    def put(**settings):
        p = client.get(f"/api/handoffs/{hid}").json()
        return client.put(f"/api/handoffs/{hid}", json={"expect_sha256": p["prompt_sha256"], "settings": dict(p["settings"], **settings)})
    assert put(may="edits").status_code == 200 and sheet(client, cfg, hid).status_code == 200      # raised to the machine's most
    assert put(may="act").status_code == 200
    r = sheet(client, cfg, hid)
    assert r.status_code == 400 and r.json()["why"] == "may"                            # and no further
    assert put(may="edits", budget_usd=6.0).status_code == 200
    r = sheet(client, cfg, hid)
    assert r.status_code == 400 and r.json()["why"] == "budget"
    assert put(budget_usd=0.001).status_code == 200
    assert sheet(client, cfg, hid).json()["why"] == "budget"                           # under a cent: the wrapper takes none
    p = client.get(f"/api/handoffs/{hid}").json()
    r = client.put(f"/api/handoffs/{hid}", json={"expect_sha256": p["prompt_sha256"], "settings": dict(p["settings"], allow=["Bash(*)"])})
    assert r.status_code == 400 and r.json()["why"] == "settings"
    r = client.put(f"/api/handoffs/{hid}", json={"expect_sha256": p["prompt_sha256"], "allow": ["Bash(*)"], "model": "x"})
    assert r.status_code == 200 and json.loads(row(s, hid)["allow_json"]) == [] and row(s, hid)["model"] is None     # the folder's


def test_confirm_judges_the_cards_own_where(ho, cfg):
    """Ruling 11: the card's OWN `where` decides what the checkout must be: a worktree run needs its worktrees folder
    ignored, a branch run a clean checkout; never the folder's default."""
    s, client, fm = ho
    hid, _ = drafted(s, cfg)
    repo = next(x for x in HM.machines(hcfg(cfg)) if x["route"] == "local")["folders"][0]["repo"]
    HM.forget()
    machine_ok(fm, cfg, where=("worktree", "branch"))
    fm.answer("check", conftest.v2_check(repo, clean=False, ignored=True))              # dirty: a worktree run is fine
    assert sheet(client, cfg, hid).status_code == 200
    p = client.get(f"/api/handoffs/{hid}").json()
    assert client.put(f"/api/handoffs/{hid}", json={"expect_sha256": p["prompt_sha256"], "settings": dict(p["settings"], where="branch")}).status_code == 200
    r = sheet(client, cfg, hid)
    assert r.status_code == 409 and r.json()["why"] == "not_ready" and HM.WORDS["f_dirty"] in r.json()["detail"]
    fm.answer("check", conftest.v2_check(repo, clean=True, ignored=False))              # clean, worktrees not ignored: a branch run is fine
    assert sheet(client, cfg, hid).status_code == 200


def test_the_push_failing_never_fails_the_send(ho, cfg, monkeypatch):
    s, client, fm = ho

    def boom(*a, **k):
        raise app_push.KeyFileError("the notification key file is missing")
    monkeypatch.setattr(app_push, "send_all", boom)
    hid, _, r = sent(client, cfg, s)
    assert r.status_code == 200 and r.json()["state"] == "awaiting" and r.json()["push"] == {"error": "KeyFileError"}
    got = s.read(lambda c: [tuple(x) for x in c.execute("SELECT kind, ok, error FROM runs WHERE kind = 'handoff-push'")])
    assert got == [("handoff-push", 0, "KeyFileError")]
    assert approve(client, hid).json()["state"] == "running"


def test_the_summary_is_kept_as_the_machine_read_it_or_refused_whole(ho, cfg, pushed):
    """FIX 4 of the whole-stage review: what he signs is what he is shown. The path, the remote and each allow entry are
    kept character for character (two spaces stay two); a summary where one of them holds a control character (a tab, an
    escape, a line break) is refused whole: the card is a draft again and the request is dropped there, never mended."""
    s, client, fm = ho

    def odd(cmd, kw):
        out = req_ok(json.loads(kw["input"]))
        out["summary"].update(path="/home/you/a  b", remote_url="https://x.invalid/two  spaces", allow=["Bash(npm  test *)"],
                              where="everywhere", budget=True, prompt_sha256="<script>", extra="dropped")
        return out
    fm.answer("request", odd)
    hid, _, r = sent(client, cfg, s)
    sm = r.json()["handoff"]["approval"]["summary"]
    assert (sm["path"], sm["remote_url"], sm["allow"]) == ("/home/you/a  b", "https://x.invalid/two  spaces", ["Bash(npm  test *)"])
    assert (sm["where"], sm["budget"], sm["prompt_sha256"]) == (None, None, None) and "extra" not in sm
    for bad in ({"path": "/home/you/a\tb"}, {"path": "/home/you/\x1b[31mred"}, {"remote_url": "https://x.invalid/a\nb"},
                {"allow": ["Read\x00"]}, {"remote_was": "x\u2028y"}, {"path": None}, {"remote_url": 7}, {"allow": "Read"}):
        def dirty(cmd, kw, bad=bad):
            out = req_ok(json.loads(kw["input"]))
            out["summary"].update(bad)
            return out
        fm.answer("request", dirty)
        n = len(pushed)
        hid2, _, r = sent(client, cfg, s)
        assert (r.json()["state"], r.json()["error"]) == ("draft", "unreachable"), bad
        assert [x["args"] for x in fm.calls if x["verb"] == "stop"][-1] == [str(row(s, hid2)["request_id"])] and len(pushed) == n
    assert H.clean_summary({"path": "/a\tb", "remote_url": "u"}) is None and H.clean_summary("x") is None
