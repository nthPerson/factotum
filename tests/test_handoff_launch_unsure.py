"""W1 (carried from stage 5's reviews): a `systemd-run` that times out may still have started its unit. The wrapper then keeps
the run's folder and ends `approve` with exit 1 (an answer Factotum cannot read), never `{why: detach, touched: true}`, which
Factotum says as "It did not start. Nothing ran."; Factotum keeps such a hand-off `starting` with the marker `unreachable`, the
poll follows it and Stop reaches it. A `systemd-run` that answers a failure is still the refusal it was. Each slow case waits
out the wrapper's own bound on `systemd-run` (TOOL_WAIT_S, 15 s)."""
import json
import os
import subprocess
import time

import pytest

from test_assist_turn import D, Sess, _days, db, world  # noqa: F401 — fixtures by name
from test_handoff_surfaces import hcfg
from test_handoff_wrapper import World, answer, unb64, why

from factotum import handoff as H, handoff_machines as HM
from factotum.aloud import focus as F
from factotum.db import begin_write

SLOW_S = 60                                                  # the fake systemd-run's own wait, far past the wrapper's bound


@pytest.fixture
def w(tmp_path):
    world = World(tmp_path)
    yield world
    world.kill_all()


def _systemd_run(w, name: str, *, launches: bool, slow: bool) -> str:
    """A stand-in for systemd-run: it may start the supervisor in a session of its own (as a unit would), then either answer at
    once or hang past the wrapper's bound (its process group is killed at the timeout; the supervisor's is not)."""
    sysbin = w.tmp / "sysbin"
    sysbin.mkdir(exist_ok=True)
    sysbin.chmod(0o755)
    f = sysbin / name
    body = "#!/bin/sh\n"
    if launches:
        body += ('while [ "$#" -gt 0 ] && [ "$1" != "--" ]; do shift; done\nshift\n'
                 '/usr/bin/setsid "$@" </dev/null >/dev/null 2>&1 &\n')
    body += f"exec sleep {SLOW_S}\n" if slow else "exit 0\n"
    f.write_text(body)
    f.chmod(0o755)
    return str(f)


def _unsure(r):
    """Exit 1, one line naming no caller's word, nothing on stdout: an answer Factotum reads as `bad_reply`."""
    assert r.returncode == 1, (r.returncode, r.stdout, r.stderr)
    assert r.stdout == b""
    err = r.stderr.decode()
    assert err.startswith("factotum-handoff: error: ") and err.count("\n") == 1, err
    return err


def test_a_timed_out_systemd_run_whose_unit_started_keeps_its_folder_and_stop_reaches_it(w):
    w.config(detach="systemd", systemd_run=_systemd_run(w, "systemd-run-slow", launches=True, slow=True), test_route=False,
             hour_s=60)                                                    # a time limit far past the wrapper's 15 s wait
    r, sid = w.start(7, script={"sleep": SLOW_S})
    _unsure(r)
    d = w.state / "7"
    assert (d / "job.json").exists() and (d / "prompt").exists()            # the folder the supervisor reads is kept
    w.run_of(sid)                                                            # the session did start
    assert w.status(7)["state"] == "running"
    assert w.ok("stop", "7")["stopping"] is True
    assert w.ended(7, timeout=30)["ended_by"] == "stop"


def test_a_timed_out_systemd_run_whose_unit_never_started_ends_once_that_is_known(w):
    w.config(detach="systemd", systemd_run=_systemd_run(w, "systemd-run-hangs", launches=False, slow=True), test_route=False)
    r, _ = w.start(8)
    _unsure(r)
    d = w.state / "8"
    assert (d / "job.json").exists() and w.runs() == []
    assert w.status(8)["state"] == "running"                                 # a prepared job, young: it may still be claimed
    old = time.time() - 600
    os.utime(d / "job.json", (old, old))                                     # no supervisor claimed it in time
    s = w.status(8)
    assert (s["state"], s["ended_by"]) == ("ended", "gone") and w.runs() == []


def test_a_systemd_run_that_answers_a_failure_is_still_the_refusal_it_was(w):
    sysbin = w.tmp / "sysbin"
    sysbin.mkdir(exist_ok=True)
    sysbin.chmod(0o755)
    failing = sysbin / "systemd-run-fails"
    failing.write_text("#!/bin/sh\nexit 1\n")
    failing.chmod(0o755)
    w.config(detach="systemd", systemd_run=str(failing), test_route=False)
    r, _ = w.start(11)
    assert why(r, touched=True) == "detach" and not (w.state / "11").exists()
    w.config(detach="systemd", systemd_run=_systemd_run(w, "systemd-run-quick", launches=True, slow=False), test_route=False)
    r, _ = w.start(12, script={"sleep": 0.2})
    assert answer(r)["started"] is True
    w.ended(12)


# --- Factotum against the real wrapper: never "Nothing ran" for a launch whose answer was lost -------------------------------

def _factotum(db, cfg, w, monkeypatch, systemd_run: str):
    on = hcfg(cfg)
    m = next(x for x in on["handoff"]["machines"] if x["route"] == "local")
    m["wrapper"] = str(w.wrapper)
    on["handoff"]["folders"] = [dict(f, path=str(w.repo), repo="origin") if f["machine"] == m["name"] else f
                                for f in on["handoff"]["folders"]]
    key = next(f["key"] for f in on["handoff"]["folders"] if f["machine"] == m["name"])
    w.config(detach="systemd", systemd_run=systemd_run, test_route=False, hour_s=60)
    real = subprocess.run

    def run(cmd, **kw):                                      # the real wrapper, its HOME and PATH the World's (no ssh is ever built)
        assert cmd[0] == HM.LOCAL_PYTHON and cmd[2] == str(w.wrapper)
        return real(cmd, **dict(kw, env=w.env()))
    monkeypatch.setattr(HM, "RUN", run)
    s = Sess(db, on)
    c = s.c()
    begin_write(c)
    got = F.open_one(c, on, D, s.sid, 4, how="opened", by="page")
    F.heard(c, s.sid, got["token"], keys=[got["key"]])
    res = H.draft(c, on, D, session_id=s.sid, seq=1, fields={"goal": "Fix the README", "steps": ["Fix the README"]}, task="focus")
    c.commit()
    hid = int(res["handoff"][2:])
    row = H.get(c, hid)
    ready = HM.ready(on, m["name"], key, fresh=True)
    assert ready["ok"] is True, ready
    begin_write(c)
    tok = H.confirm(c, on, hid, machine=m["name"], ready=ready, prompt_sha256=row["prompt_sha256"], **{
        "where": row["where_"], "may": row["may"], "budget_usd": row["budget_usd"], "hours": row["hours"]})["token"]
    got = H.take(c, hid, tok, by="tap", device="Desk", cfg=on)
    c.commit()
    out = H.requested(c, hid, H.request(on, got["row"]), cfg=on, request_id=got["request"])
    c.commit()
    assert out["state"] == "awaiting", out
    appr = H.approval_public(H.get(c, hid))
    mine = w.assertion(unb64(appr["challenge"]))
    begin_write(c)
    assert H.claim(c, hid, got["request"]) == {"claimed": True}
    c.commit()
    try:
        res = H.approve(on, H.get(c, hid), mine)
    except HM.MachineError as e:
        res = e
    out = H.approved(c, hid, res, credential_id=mine["id"], request_id=got["request"])
    c.commit()
    return on, s, c, hid, res, out


def _said(c, on, hid) -> str:
    return " ".join(H.state_words(c, on, H.get(c, hid)))


def test_factotum_keeps_a_lost_launch_starting_and_follows_it_to_running_and_stop(db, cfg, tmp_path, monkeypatch):
    w = World(tmp_path)
    w.script({"sleep": SLOW_S})
    try:
        on, s, c, hid, res, out = _factotum(db, cfg, w, monkeypatch, _systemd_run(w, "systemd-run-slow", launches=True, slow=True))
        assert isinstance(res, HM.MachineError) and res.why == "bad_reply"
        assert out == {"state": "starting", "error": "unreachable", "stop": False}
        assert "Nothing ran" not in _said(c, on, hid) and H.stoppable(H.get(c, hid))
        assert (w.state / str(hid) / "job.json").exists()
        end = time.monotonic() + 20
        while H.get(c, hid)["state"] == "starting" and time.monotonic() < end:
            H.poll(s.db, on)
            time.sleep(0.2)
        assert H.get(c, hid)["state"] == "running" and "Nothing ran" not in _said(c, on, hid)
        assert H.stop(on, s.db, hid)["stopping"] is True
        end = time.monotonic() + 30
        while H.get(c, hid)["state"] not in H.ENDS and time.monotonic() < end:
            H.poll(s.db, on)
            time.sleep(0.2)
        assert H.get(c, hid)["state"] == "stopped" and "Nothing ran" not in _said(c, on, hid)
        c.close()
    finally:
        w.kill_all()


def test_factotum_still_says_nothing_ran_for_a_launch_the_machine_refused(db, cfg, tmp_path, monkeypatch):
    """The old wrapper's answer and the new wrapper's to a systemd-run that failed: read exactly as before."""
    w = World(tmp_path)
    sysbin = w.tmp / "sysbin"
    sysbin.mkdir()
    sysbin.chmod(0o755)
    failing = sysbin / "systemd-run-fails"
    failing.write_text("#!/bin/sh\nexit 1\n")
    failing.chmod(0o755)
    try:
        on, s, c, hid, res, out = _factotum(db, cfg, w, monkeypatch, str(failing))
        assert res == {"ok": False, "why": "detach", "touched": True}
        assert out == {"state": "failed", "error": "not_started", "stop": False}
        c.close()
    finally:
        w.kill_all()
