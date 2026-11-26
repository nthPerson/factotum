"""The assistant, stage 5, Task 4: the send (design §5.14, §6.1 B11, §6.4 L5; Review Focus 1), as hand-off approval made it. A
prompt reaches a machine ONLY on the owner's own tap of exactly what he read: the page's confirmation (a fresh readiness check,
the settings within the machine's own limits) makes a single-use, five-minute, tap-only token bound to the card; the send takes
it in ONE write that checks the binding against the card as it is now and writes the egress row, commits, and only then reaches
the machine with a REQUEST, with no lock held; the machine starts nothing until his passkey's approval (`approve`); a double
tap is one request. The machine is the conftest's FakeMachine (`fake_machine`): nothing is reached."""
import copy
import json
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

import conftest
from test_assist_step import app_client  # noqa: F401 — the fixture by name
from test_assist_turn import D, NOW, Sess, _days, db, world  # noqa: F401 — fixtures by name

from factotum import api, cards, config as C, handoff as H, handoff_machines as HM
from factotum.db import begin_write, connect

FIELDS = {"goal": "Fix the failing date test in the parser", "steps": ["Run the tests", "Fix the parser's date handling"],
          "done_when": "The tests pass"}


def hcfg(cfg):
    c = copy.deepcopy(cfg)
    C.set_(c, "handoff.enabled", True)
    return c


def local(cfg):
    """(the fixture's local machine, its folder key), read from the config: never written in a test."""
    m = next(x for x in HM.machines(hcfg(cfg)) if x["route"] == "local")
    return m["name"], m["folders"][0]["key"]


def describe(cfg, *, most="act", max_budget=5.0, uncapped=False, max_hours=4, logged_in=True, where=("worktree",)):
    """A version 2 wrapper's describe (hand-off approval): the machine's own limits and one passkey it trusts."""
    return conftest.v2_describe(most=most, max_budget=max_budget, uncapped=uncapped, max_hours=max_hours, logged_in=logged_in,
                                where=where)


def req_ok(q: dict) -> dict:
    """A version 2 wrapper's answer to `request`: a challenge, ten minutes, and the summary of what it read."""
    exp = (datetime.now(timezone.utc) + timedelta(seconds=600)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"ok": True, "challenge": "Y2hhbGxlbmdlLW9mLXRoZS10ZXN0", "expires_at": exp,
            "summary": {"path": q.get("path"), "remote_url": "https://git.example.invalid/x.git", "remote_was": None,
                        "default_branch": q.get("default_branch"), "where": q.get("where"), "may": q.get("may"), "budget": q.get("budget"),
                        "hours": q.get("hours"), "allow": q.get("allow"), "model": q.get("model"), "prompt_sha256": "0" * 64}}


STARTED = {"ok": True, "started": True, "worktree": "/w/.claude/worktrees/factotum-h1", "branch": "worktree-factotum-h1"}
ASSERTION = {"id": conftest.TEST_APPROVER["id"], "authenticator_data": "YXV0aGVudGljYXRvcg", "client_data_json": "Y2xpZW50",
             "signature": "c2lnbmF0dXJl"}                    # made up: the fake machine is the verifier here


def machine_ok(fm, cfg, start=None, **kw):
    repo = next(x for x in HM.machines(hcfg(cfg)) if x["route"] == "local")["folders"][0]["repo"]      # the fix pass's W2: the same repository
    fm.answer("describe", describe(cfg, **kw))
    fm.answer("check", conftest.v2_check(repo))
    fm.answer("request", lambda cmd, k: req_ok(json.loads(k["input"])))
    fm.answer("approve", start if start is not None else STARTED)


def approve(client, hid):
    """Approve as the page sends it: the assertion and the request it was made for (the fix pass: the route claims that one)."""
    rid = client.get(f"/api/handoffs/{hid}").json()["request_id"]
    return client.post(f"/api/handoffs/{hid}/approve", json=dict(ASSERTION, request_id=rid))


def drafted(s, cfg, fields=None):
    """A draft written as the model's tool writes it (`handoff.draft` inside a write), for the API's session."""
    s.seq += 1
    c = connect(s.db)
    begin_write(c)
    res = H.draft(c, hcfg(cfg), D, session_id=s.sid, seq=s.seq, fields=dict(fields or FIELDS))
    c.commit()
    c.close()
    assert res["status"] == "drafted", res
    return int(res["handoff"][2:]), int(res["card"][2:])


def enable(client):
    r = client.put("/api/settings", json={"values": {"handoff.enabled": True}})
    assert r.status_code == 200, r.text


def sheet(client, cfg, hid, **over):
    p = client.get(f"/api/handoffs/{hid}").json()
    body = {"machine": local(cfg)[0], **p["settings"], "prompt_sha256": p["prompt_sha256"]}
    body.update(over)
    return client.post(f"/api/handoffs/{hid}/confirm", json=body)


def row(s, hid):
    return s.read(H.get, hid)


def egress_rows(s):
    return s.read(lambda c: [dict(r) for r in c.execute("SELECT * FROM egress WHERE kind = 'handoff' ORDER BY id")])


def starts(fm):
    """What could start a run: request (the prompt leaves) and approve (the machine launches)."""
    return [x for x in fm.calls if x["verb"] in ("request", "approve")]


def requests(fm):
    return [x for x in fm.calls if x["verb"] == "request"]


@pytest.fixture
def ho(app_client, cfg, fake_machine):
    s, client, ptok = app_client
    enable(client)
    machine_ok(fake_machine, cfg)
    return s, client, fake_machine


def test_the_send_starts_exactly_what_the_sheet_named(ho, cfg):
    s, client, fm = ho
    hid, cid = drafted(s, cfg)
    assert egress_rows(s) == [] and starts(fm) == []
    r = sheet(client, cfg, hid)
    assert r.status_code == 200, r.text
    tok = r.json()["token"]
    name, key = local(cfg)
    assert r.json()["words"].startswith(f"Send to {name}, {key} folder, in a new worktree, acting without asking, capped at $5.00, 4 hours, the machine's default model?")
    assert s.read(lambda c: c.execute("SELECT token_hash FROM handoff_tokens").fetchone()[0]) != tok      # only its hash is stored
    seen = {}

    def request(cmd, kw):
        c = sqlite3.connect(s.db)
        seen["egress"] = c.execute("SELECT kind, dest, what, confirmed_by, ref, ok FROM egress").fetchall()
        seen["state"] = c.execute("SELECT state FROM handoffs WHERE id = ?", (hid,)).fetchone()[0]
        c.close()
        return req_ok(json.loads(kw["input"]))
    fm.answer("request", request)
    fm.answer("approve", dict(STARTED, worktree="/w/x"))
    before = row(s, hid)
    r = client.post(f"/api/handoffs/{hid}/send", json={"token": tok, "device": "Desk"})
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "awaiting"
    after = row(s, hid)
    call = starts(fm)
    assert [x["verb"] for x in call] == ["request"]                                    # nothing runs before his approval
    rid = after["request_id"]
    assert call[0]["args"] == [str(rid)] and call[0]["json"]["hid"] == rid and call[0]["json"]["uuid"] == after["claude_session_id"]
    assert call[0]["json"]["prompt"] == before["prompt"] == r.json()["handoff"]["prompt"]
    assert all(before["prompt"] not in a for a in call[0]["cmd"])                        # the prompt on stdin only
    sha = before["prompt_sha256"]
    assert seen["state"] == "awaiting" and seen["egress"] == [("handoff", f"{name}, {key} folder", f"h{hid} request {rid}, prompt {sha[:12]}",
                                                              "page_tap", f"h:{hid}", None)]
    assert [e["ok"] for e in egress_rows(s)] == [1] and s.read(cards.get, cid)["state"] == "waiting"
    r = approve(client, hid)
    assert r.status_code == 200 and r.json()["state"] == "running", r.text
    after = row(s, hid)
    assert (after["state"], after["sent_from"], after["worktree"], after["branch"]) == ("running", "Desk", "/w/x", "worktree-factotum-h1")
    assert [x["verb"] for x in starts(fm)] == ["request", "approve"] and starts(fm)[1]["args"] == [str(rid)]
    c = s.read(cards.get, cid)
    assert (c["state"], c["decided_how"]) == ("accepted", "tap")
    assert s.read(lambda c: c.execute("SELECT COUNT(*) FROM handoff_tokens WHERE used_at IS NULL").fetchone()[0]) == 0


def test_a_card_changed_after_confirm_is_not_sent(ho, cfg):
    s, client, fm = ho
    hid, _ = drafted(s, cfg)
    tok = sheet(client, cfg, hid).json()["token"]
    p = client.get(f"/api/handoffs/{hid}").json()
    r = client.put(f"/api/handoffs/{hid}", json={"expect_sha256": p["prompt_sha256"], "prompt": p["prompt"] + "\nAlso tidy the imports."})
    assert r.status_code == 200 and r.json()["handoff"]["prompt_edited"] is True
    r = client.post(f"/api/handoffs/{hid}/send", json={"token": tok})
    assert r.status_code == 409 and r.json()["why"] in ("stale", "token")                 # the edit dropped the token: nothing is sent
    assert starts(fm) == [] and row(s, hid)["state"] == "draft" and egress_rows(s) == []
    tok = sheet(client, cfg, hid).json()["token"]                                        # confirmed again; then the card changes under it
    c = connect(s.db)
    c.execute("UPDATE handoffs SET hours = 2 WHERE id = ?", (hid,))
    c.commit()
    c.close()
    r = client.post(f"/api/handoffs/{hid}/send", json={"token": tok})
    assert r.status_code == 409 and r.json()["why"] == "stale"
    assert starts(fm) == [] and row(s, hid)["state"] == "draft" and egress_rows(s) == []
    r = client.put(f"/api/handoffs/{hid}", json={"expect_sha256": "0" * 64, "prompt": "anything"})
    assert r.status_code == 409 and r.json()["why"] == "stale"


def test_a_token_is_single_use_tap_only_and_lapses(ho, cfg):
    s, client, fm = ho
    hid, _ = drafted(s, cfg)
    old = sheet(client, cfg, hid).json()["token"]
    tok = sheet(client, cfg, hid).json()["token"]                                        # a new confirmation: the old token is gone
    c = connect(s.db)
    for bad in (old, "x" * 43):
        with pytest.raises(H.Stale) as e:
            H.take(c, hid, bad, by="tap", device=None, cfg=hcfg(cfg))
        assert e.value.why == "token"
        c.rollback()
    with pytest.raises(H.Refused) as e:                                                  # never anything but a tap
        H.take(c, hid, tok, by="voice", device=None, cfg=hcfg(cfg))
    assert e.value.why == "by"
    c.rollback()
    made = datetime.fromisoformat(c.execute("SELECT made_at FROM handoff_tokens WHERE used_at IS NULL").fetchone()[0])
    with pytest.raises(H.Stale) as e:
        H.take(c, hid, tok, by="tap", device=None, cfg=hcfg(cfg), now=made + timedelta(seconds=301))
    assert e.value.why == "lapsed"
    c.rollback()
    assert H.take(c, hid, tok, by="tap", device=None, cfg=hcfg(cfg), now=made + timedelta(seconds=299))["row"]["state"] == "awaiting"
    c.rollback()
    c.close()
    assert starts(fm) == [] and row(s, hid)["state"] == "draft"
    r = client.post(f"/api/handoffs/{hid}/send", json={"token": tok})
    assert r.status_code == 200 and r.json()["state"] == "awaiting"
    r = client.post(f"/api/handoffs/{hid}/send", json={"token": tok})                    # a replay answers the state; nothing more
    assert r.status_code == 200 and r.json()["already"] == "awaiting"
    assert len(starts(fm)) == 1 and len(egress_rows(s)) == 1
    r = sheet(client, cfg, hid)                                                          # a sent card is confirmed no more
    assert r.status_code == 409 and r.json()["why"] == "not_draft"
    c = connect(s.db)                                                                    # even a row put back to draft: the token was used
    c.execute("UPDATE handoffs SET state = 'draft' WHERE id = ?", (hid,))
    c.commit()
    with pytest.raises(H.Stale) as e:
        H.take(c, hid, tok, by="tap", device=None, cfg=hcfg(cfg))
    assert e.value.why == "token"
    c.rollback()
    c.close()


def test_a_double_send_is_one_session(ho, cfg):
    s, client, fm = ho
    hid, _ = drafted(s, cfg)
    tok = sheet(client, cfg, hid).json()["token"]

    def slow(cmd, kw):
        time.sleep(0.3)
        return req_ok(json.loads(kw["input"]))
    fm.answer("request", slow)
    out = []

    def send():
        out.append(client.post(f"/api/handoffs/{hid}/send", json={"token": tok}).json())
    ts = [threading.Thread(target=send) for _ in range(3)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(20)
    assert len(starts(fm)) == 1 and len(egress_rows(s)) == 1
    assert sorted("already" in x for x in out) == [False, True, True]


def test_settings_outside_the_wrappers_limits_are_refused(ho, cfg):
    s, client, fm = ho
    hid, _ = drafted(s, cfg)
    for kw, why in (({"most": "plan"}, "may"), ({"max_hours": 2}, "hours"), ({"max_budget": 1.0}, "budget"), ({"where": ("branch",)}, "where")):
        HM.forget()
        machine_ok(fm, cfg, **kw)
        r = sheet(client, cfg, hid)
        assert r.status_code == 400 and r.json()["why"] == why, (kw, r.text)
    HM.forget()
    machine_ok(fm, cfg)
    p = client.get(f"/api/handoffs/{hid}").json()
    r = client.put(f"/api/handoffs/{hid}", json={"expect_sha256": p["prompt_sha256"], "settings": dict(p["settings"], budget_usd=None)})
    assert r.status_code == 200 and "no dollar cap" in r.json()["handoff"]["prompt"]          # the prompt built again: what he reads is what is sent
    r = sheet(client, cfg, hid)
    assert r.status_code == 400 and r.json()["why"] == "uncapped"
    HM.forget()
    machine_ok(fm, cfg, uncapped=True)
    assert sheet(client, cfg, hid).status_code == 200
    ssh = next(m["name"] for m in HM.machines(hcfg(cfg)) if m["route"] == "ssh")      # listed for the repo, but no key is set
    assert sheet(client, cfg, hid, machine=ssh).json()["why"] == "machine"
    assert sheet(client, cfg, hid, machine="nowhere").json()["why"] == "machine"
    r = sheet(client, cfg, hid, hours=3)                                                # not the card's: stale, nothing made
    assert r.status_code == 409 and r.json()["why"] == "stale"
    HM.forget()
    machine_ok(fm, cfg, logged_in=False)
    r = sheet(client, cfg, hid)
    assert r.status_code == 409 and r.json()["why"] == "not_ready" and "not signed in" in r.json()["detail"]
    assert client.put("/api/settings", json={"values": {"handoff.enabled": False}}).status_code == 200
    r = sheet(client, cfg, hid)
    assert r.status_code == 409 and r.json()["why"] == "off"
    assert starts(fm) == [] and egress_rows(s) == []


def test_no_lock_is_held_across_the_machine(ho, cfg):
    s, client, fm = ho
    hid, _ = drafted(s, cfg)
    tok = sheet(client, cfg, hid).json()["token"]
    lock = client.app.state.commit_lock
    seen = {}

    def start(cmd, kw):
        got = []

        def probe():
            ok = lock.acquire(blocking=False)              # from another thread: the request's own would re-enter an RLock
            got.append(ok)
            if ok:
                lock.release()
        th = threading.Thread(target=probe)
        th.start()
        th.join()
        other = sqlite3.connect(s.db, timeout=0.2)
        try:
            other.execute("BEGIN IMMEDIATE")                       # another writer takes SQLite's write lock while the machine works
            other.rollback()
            seen["begin"] = True
        except sqlite3.OperationalError:
            seen["begin"] = False
        other.close()
        seen["lock_free"] = got[0]
        return req_ok(json.loads(kw["input"]))
    fm.answer("request", start)
    assert client.post(f"/api/handoffs/{hid}/send", json={"token": tok}).json()["state"] == "awaiting"
    assert seen == {"begin": True, "lock_free": True}


def test_a_refused_request_is_a_draft_and_its_egress_row_says_so(ho, cfg):
    """Hand-off approval §7, a change to stage 5's Ruling 4: a request starts nothing, so one the machine refuses leaves the
    card a draft he can send again (its egress row not sent on); one whose answer was lost is a draft too, its egress row
    unknown and the number dropped there with a stop. No runs row either way."""
    s, client, fm = ho
    hid, cid = drafted(s, cfg)
    tok = sheet(client, cfg, hid).json()["token"]
    fm.answer("request", ("exit", 2))                                                   # the wrapper refused the command: nothing stored
    r = client.post(f"/api/handoffs/{hid}/send", json={"token": tok})
    assert r.status_code == 200 and (r.json()["state"], r.json()["error"]) == ("draft", "refused")
    assert [e["ok"] for e in egress_rows(s)] == [0] and row(s, hid)["state"] == "draft" and s.read(cards.get, cid)["state"] == "waiting"
    assert s.read(lambda c: c.execute("SELECT COUNT(*) FROM runs WHERE kind = 'handoff'").fetchone()[0]) == 0
    hid2, _ = drafted(s, cfg)
    tok = sheet(client, cfg, hid2).json()["token"]
    import subprocess
    fm.answer("request", subprocess.TimeoutExpired("x", 1))                             # it may be stored there: dropped with a stop
    r = client.post(f"/api/handoffs/{hid2}/send", json={"token": tok})
    assert (r.json()["state"], r.json()["error"]) == ("draft", "unreachable") and row(s, hid2)["state"] == "draft"
    assert [e["ok"] for e in egress_rows(s)] == [0, None]
    rid = s.read(lambda c: c.execute("SELECT MAX(id) FROM handoff_requests").fetchone()[0])
    assert [x["args"] for x in fm.calls if x["verb"] == "stop"] == [[str(rid)]]


def test_copy_and_stop_and_discard(ho, cfg):
    s, client, fm = ho
    hid, cid = drafted(s, cfg)
    before = row(s, hid)
    r = client.post(f"/api/handoffs/{hid}/copy", json={})
    after = row(s, hid)
    assert r.status_code == 200 and after["copied_at"] and {k: v for k, v in after.items() if k != "copied_at"} == \
        {k: v for k, v in before.items() if k != "copied_at"}
    assert fm.calls == [] and egress_rows(s) == []                                      # nothing left the machine
    hid2, cid2 = drafted(s, cfg)
    r = client.post(f"/api/cards/{cid2}/discard", json={"rev": 1})
    assert r.status_code == 200 and row(s, hid2)["state"] == "discarded"
    r = client.post(f"/api/cards/{cid2}/undo", json={"rev": 2})
    assert r.status_code == 200 and row(s, hid2)["state"] == "draft" and s.read(cards.get, cid2)["state"] == "waiting"
    r = client.post(f"/api/cards/{cid}/accept", json={"rev": 1})                        # accept keeps it and never sends
    assert r.status_code == 200 and r.json()["status"] == "kept" and row(s, hid)["state"] == "draft" and starts(fm) == []
    tok = sheet(client, cfg, hid).json()["token"]
    assert client.post(f"/api/handoffs/{hid}/send", json={"token": tok}).json()["state"] == "awaiting"
    assert approve(client, hid).json()["state"] == "running"
    fm.answer("stop", {"stopping": True})
    r = client.post(f"/api/handoffs/{hid}/stop", json={})
    assert r.status_code == 200 and r.json()["stopping"] is True
    assert [x["args"] for x in fm.calls if x["verb"] == "stop"] == [[str(row(s, hid)["request_id"])]]     # the machine knows the request
    r = client.post(f"/api/handoffs/{hid2}/stop", json={})
    assert r.status_code == 409 and r.json()["why"] == "not_live"
    hid3, cid3 = drafted(s, cfg)
    tok = sheet(client, cfg, hid3).json()["token"]
    client.post(f"/api/handoffs/{hid3}/send", json={"token": tok})
    approve(client, hid3)
    rev = s.read(cards.get, cid3)["rev"]
    c = connect(s.db)                                                                    # a sent card waiting again cannot be discarded
    c.execute("UPDATE cards SET state = 'waiting' WHERE id = ?", (cid3,))
    c.commit()
    c.close()
    r = client.post(f"/api/cards/{cid3}/discard", json={"rev": rev})
    assert r.status_code == 409 and r.json()["why"] == "sent" and row(s, hid3)["state"] == "running"


def test_every_new_route_is_classified(app_client):
    s, client, ptok = app_client
    routes = {(m, r.path) for r in client.app.routes for m in getattr(r, "methods", ()) or () if m in ("POST", "PUT", "DELETE")
              and r.path.startswith(("/api/handoffs", "/api/handoff/"))}
    settings = {("POST", "/api/handoff/machines/{name}/enabled"), ("POST", "/api/handoff/machines/{name}/folders/check"),
                ("POST", "/api/handoff/machines/{name}/folders"), ("PUT", "/api/handoff/machines/{name}/folders/{key}"),
                ("DELETE", "/api/handoff/machines/{name}/folders/{key}")}
    assert routes == {("PUT", "/api/handoffs/{hid}"), ("POST", "/api/handoffs/{hid}/confirm"), ("POST", "/api/handoffs/{hid}/send"),
                      ("POST", "/api/handoffs/{hid}/approve"), ("POST", "/api/handoffs/{hid}/refuse"),
                      ("POST", "/api/handoffs/{hid}/copy"), ("POST", "/api/handoffs/{hid}/stop"), ("POST", "/api/handoff/machines/{name}/check")} | settings
    press = set(api.PRESS_ROUTES)
    assert {("PUT", "/api/handoffs/{hid}"), ("POST", "/api/handoffs/{hid}/confirm"), ("POST", "/api/handoffs/{hid}/send"),
            ("POST", "/api/handoffs/{hid}/approve"), ("POST", "/api/handoffs/{hid}/refuse")} <= press
    for k in {("POST", "/api/handoffs/{hid}/copy"), ("POST", "/api/handoffs/{hid}/stop"), ("POST", "/api/handoff/machines/{name}/check"),
              ("POST", "/api/passkeys"), ("DELETE", "/api/passkeys/{pid}")} | settings:
        assert k in api.NOT_PRESS and k not in press
    for k, words in api.NOT_PRESS.items():
        assert words.endswith(".")


def test_the_gets_read_only_and_reach_no_machine(ho, cfg):
    s, client, fm = ho
    hid, _ = drafted(s, cfg)
    p = client.get(f"/api/handoffs/{hid}").json()
    assert p["state"] == "draft" and "token" not in json.dumps(p) and p["from_others"] == ["prompt", "fields", "report", "approval"]
    assert p["approval"] is None
    assert [m["ready"] for m in p["machines"]] == [None, None] and fm.calls == []     # never checked by a GET
    ms = client.get("/api/handoff/machines").json()["machines"]
    assert len(ms) == 2 and fm.calls == []
    r = client.post(f"/api/handoff/machines/{local(cfg)[0]}/check", json={})
    assert r.status_code == 200 and r.json()["ready"]["ok"] is True and [x["verb"] for x in fm.calls] == ["describe", "check"]
    assert client.get(f"/api/handoffs/{hid}").json()["machines"][0]["ready"]["ok"] is True      # the cache, once checked
    assert client.get("/api/handoffs/99999").status_code == 404
    t = client.get("/api/settings").json()["handoff"]
    assert t["enabled_problem"] is None and len(t["machines"]) == 2


def test_get_review_and_a_task_show_their_handoffs(ho, cfg):
    s, client, fm = ho
    labels = client.get("/api/review").json()["labels"]
    from factotum import lifecycle
    assert labels == lifecycle.REVIEW_LABELS and "handoff" not in labels             # byte for byte as before with no such item
    hid, _ = drafted(s, cfg)
    c = connect(s.db)
    c.execute("UPDATE handoffs SET task_id = 4, state = 'finished', result_text = 'Done.' WHERE id = ?", (hid,))
    c.execute("INSERT INTO evidence (task_id, kind, ref, account, label, excerpt, at) VALUES (4, 'handoff_finished', ?, 'handoff', 'x', 'Done.', ?)",
              (f"h:{hid}", "2026-11-19T08:00:00+00:00"))
    c.commit()
    c.close()
    assert client.get("/api/review").json()["labels"]["handoff"] == "A hand-off finished"
    t = client.get("/api/tasks/4?peek=1").json()
    assert [(x["id"], x["state"], x["ended"]) for x in t["handoffs"]] == [(hid, "finished", True)]


def test_handoff_check_prints_one_line_each(cfg, fake_machine, monkeypatch, capsys, tmp_path):
    """Hand-off approval: each machine's wrapper version, the passkeys it trusts by label and its limits, then each folder of
    handoff.folders, read from the database opened read only (never migrated); with no database the machines only."""
    import sqlite3
    import yaml
    from factotum import __main__ as MAIN
    from factotum.db import init_db, set_setting
    p = tmp_path / "h.yaml"
    p.write_text(yaml.safe_dump({k: v for k, v in cfg.items() if not k.startswith("_")}))
    monkeypatch.setenv("FACTOTUM_CONFIG", str(p))
    monkeypatch.setenv("FACTOTUM_DB", str(tmp_path / "never.db"))
    machine_ok(fake_machine, cfg)
    name, key = local(cfg)
    assert MAIN.main(["handoff-check", name]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("handoff-check: no database at ") and "only the machines are checked" in out[0]
    assert out[1] == f"{name} (local): ready, wrapper version 2, Claude Code 2.1.0" and out[2] == "  approved by: Test phone"
    assert out[3] == "  limits: where worktree; at most act; budget up to $5.00, a cap required; up to 4 hours" and len(out) == 4
    assert not (tmp_path / "never.db").exists() and [x["verb"] for x in fake_machine.calls] == ["describe"]
    assert MAIN.main(["handoff-check", name, "--folder", key]) == 2                  # no database: no folder to check
    capsys.readouterr()
    db = tmp_path / "f.db"                                                             # a database: the folders are Settings'
    c = connect(db)
    init_db(c)
    set_setting(c, "handoff.folders", C.get(cfg, "handoff.folders"))
    c.commit()
    c.execute("DROP TABLE passkeys")                                                  # an older file: never migrated by the check
    c.commit()
    c.close()
    monkeypatch.setenv("FACTOTUM_DB", str(db))
    fake_machine.calls.clear()
    assert MAIN.main(["handoff-check", name]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == f"{name} (local): ready, wrapper version 2, Claude Code 2.1.0" and out[3] == f"  {key}: ready"
    assert [x["verb"] for x in fake_machine.calls] == ["describe", "check"]
    path = next(f["path"] for f in C.get(cfg, "handoff.folders") if f["machine"] == name)
    assert fake_machine.calls[-1]["json"] == {"path": path}
    assert MAIN.main(["handoff-check"]) == 1                                         # the ssh machine has no key: not ready
    assert "No key is set for hand-offs." in capsys.readouterr().out
    assert MAIN.main(["handoff-check", "nowhere"]) == 2 and MAIN.main(["handoff-check", name, "--folder", "nope"]) == 2
    c = sqlite3.connect(db)
    assert "passkeys" not in {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    c.close()
    fake_machine.answer("describe", dict(describe(cfg), version="1"))
    HM.forget()
    assert MAIN.main(["handoff-check", name]) == 1
    assert "This machine's wrapper is older. Install the new one." in capsys.readouterr().out


# --- the fix round of Tasks 3-4: the send gate's checks (HOLD 3) and confirm before the machine ------------------------------

def test_a_token_dated_in_the_future_is_lapsed_at_the_send(ho, cfg):
    s, client, fm = ho
    hid, _ = drafted(s, cfg)
    tok = sheet(client, cfg, hid).json()["token"]
    c = connect(s.db)
    made = datetime.fromisoformat(c.execute("SELECT made_at FROM handoff_tokens WHERE used_at IS NULL").fetchone()[0])
    c.execute("UPDATE handoff_tokens SET made_at = ? WHERE used_at IS NULL", ((made + timedelta(minutes=10)).isoformat(),))
    c.commit()
    with pytest.raises(H.Stale) as e:                                                    # just past the clock's slack too
        H.take(c, hid, tok, by="tap", device=None, cfg=hcfg(cfg), now=made + timedelta(minutes=10) - timedelta(seconds=H.CLOCK_SLACK_S + 1))
    assert e.value.why == "lapsed"
    c.rollback()
    c.close()
    r = client.post(f"/api/handoffs/{hid}/send", json={"token": tok})
    assert r.status_code == 409 and r.json()["why"] == "lapsed"
    assert starts(fm) == [] and row(s, hid)["state"] == "draft" and egress_rows(s) == []


def test_a_folder_moved_in_the_config_after_confirm_is_refused_at_the_send(ho, cfg):
    s, client, fm = ho
    hid, _ = drafted(s, cfg)
    tok = sheet(client, cfg, hid).json()["token"]
    name, key = local(cfg)
    for f in cfg["handoff"]["folders"]:                                                  # the app's own config: the repo's folder renamed
        if f["machine"] == name and f["key"] == key:                                    # (hand-off approval: folders are the Settings key's)
            f["key"] = "movedfold"
    r = client.post(f"/api/handoffs/{hid}/send", json={"token": tok})
    assert r.status_code == 400 and r.json()["why"] == "machine"
    assert starts(fm) == [] and row(s, hid)["state"] == "draft" and egress_rows(s) == []


def test_hand_offs_switched_off_after_confirm_refuse_the_send(ho, cfg):
    s, client, fm = ho
    hid, _ = drafted(s, cfg)
    tok = sheet(client, cfg, hid).json()["token"]
    assert client.put("/api/settings", json={"values": {"handoff.enabled": False}}).status_code == 200
    r = client.post(f"/api/handoffs/{hid}/send", json={"token": tok})
    assert r.status_code == 409 and r.json()["why"] == "off"
    assert starts(fm) == [] and row(s, hid)["state"] == "draft" and egress_rows(s) == []
    assert s.read(lambda c: c.execute("SELECT COUNT(*) FROM handoff_tokens WHERE used_at IS NULL").fetchone()[0]) == 1


def test_confirm_reads_the_rows_state_and_hash_before_any_machine(ho, cfg):
    s, client, fm = ho
    hid, _ = drafted(s, cfg)
    r = sheet(client, cfg, hid, prompt_sha256="0" * 64)
    assert r.status_code == 409 and r.json()["why"] == "stale" and fm.calls == []
    r = sheet(client, cfg, hid, prompt_sha256="é" * 32)
    assert r.status_code == 409 and r.json()["why"] == "stale" and fm.calls == []
    tok = sheet(client, cfg, hid).json()["token"]
    assert client.post(f"/api/handoffs/{hid}/send", json={"token": tok}).json()["state"] == "awaiting"
    before = len(fm.calls)
    r = sheet(client, cfg, hid)
    assert r.status_code == 409 and r.json()["why"] == "not_draft" and len(fm.calls) == before
