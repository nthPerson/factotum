"""factotum/handoff_machines.py (the assistant, stage 5, Task 2): machines from the config file only, and the ONE function
that reaches a machine. RUN is replaced by a recorder in every test here: nothing runs `ssh` or the wrapper. The machine
names, hosts and paths below are made up for these tests and are no one's."""
import json
import os
import subprocess

import pytest

from factotum import handoff_machines as H

KEY = "/srv/keys/handoff_test_key"
KNOWN = "/srv/keys/known_hosts_test"


def cfg_of(*machines, enabled=True, **handoff):
    h = {"enabled": enabled, "ssh_key": KEY, "known_hosts": KNOWN, "check_timeout_s": 8, "machines": list(machines)}
    h.update(handoff)
    return {"handoff": h}


def folder(key="app", repo="example-org/app", **kw):
    f = {"key": key, "repo": repo}
    f.update(kw)
    return f


SSH = {"name": "boxa", "route": "ssh", "host": "boxa.invalid", "user": "someone", "pool": True, "folders": [folder()]}
LOCAL = {"name": "here", "route": "local", "wrapper": "/opt/test/factotum-handoff", "folders": [folder(), folder("site", "example-org/site")]}
COPY = {"name": "paper", "route": "copy", "folders": [folder()]}

DESCRIBE = {"version": "1", "folders": {"app": {"where": ["worktree", "branch"], "most": "act", "max_budget_usd": 5.0,
                                                "uncapped": True, "max_hours": 4.0, "remote": "example-org/app"},
                                        "site": {"where": ["worktree"], "most": "plan", "max_budget_usd": 2.0,
                                                 "uncapped": False, "max_hours": 2.0, "remote": "example-org/site"}},
            "max_running": 2, "detach": "systemd",
            "claude": {"version": "2.1.400 (Claude Code)", "auth_method": "claude.ai",
                       "login_expires_at": "2099-01-01T00:00:00Z", "logged_in": True}}


class Recorder:
    def __init__(self, answers=None):
        self.calls = []
        self.answers = answers or {}

    def __call__(self, argv, **kw):
        self.calls.append((argv, kw))
        verb = next((v for v in H.VERBS if v in argv[-8:]), None)
        a = self.answers.get(verb, {"ok": True, "why": None})
        if isinstance(a, BaseException):
            raise a
        if isinstance(a, tuple):
            rc, out = a
        else:
            rc, out = 0, json.dumps(a).encode()
        return subprocess.CompletedProcess(argv, rc, out, b"")


@pytest.fixture
def rec(monkeypatch):
    r = Recorder({"describe": DESCRIBE, "check": {"ok": True, "why": None, "clean": True, "warn": None},
                  "start": {"started": True, "worktree": "/x", "branch": "worktree-factotum-h7"}, "status": {"state": "unknown"}})
    monkeypatch.setattr(H, "RUN", r)
    H.forget()
    yield r
    H.forget()


UUID = "0f8fad5b-d9cb-469f-a165-70867728950e"


def test_call_builds_only_validated_tokens_and_puts_the_prompt_on_stdin(rec):
    cfg = cfg_of(SSH, LOCAL)
    prompt = "PROMPTWORD do this; rm -rf ~ $(id)\nline two".encode()
    out = H.call(cfg, "boxa", "start", ["7", "app", "worktree", "act", "0.50", "4", UUID], stdin=prompt)
    assert out["started"] is True
    argv, kw = rec.calls[-1]
    assert argv == ["ssh", "-T", "-i", KEY, "-o", "IdentitiesOnly=yes", "-o", "IdentityAgent=none", "-o", "BatchMode=yes",
                    "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={KNOWN}", "-o", "ConnectTimeout=8",
                    "-o", "ClearAllForwardings=yes", "-o", "RequestTTY=no", "-o", "PermitLocalCommand=no", "-o", "ControlPath=none",
                    "-l", "someone", "--", "boxa.invalid", "start", "7", "app", "worktree", "act", "0.50", "4", UUID]
    assert kw["input"] == prompt and kw.get("shell") is False and kw["timeout"] > 0
    assert not any("PROMPTWORD" in a or "rm -rf" in a for a in argv)
    H.call(cfg, "here", "status", ["7"])
    argv, kw = rec.calls[-1]
    assert argv == [H.LOCAL_PYTHON, "-I", "/opt/test/factotum-handoff", "status", "7"] and kw["input"] == b""
    n = len(rec.calls)
    bad_host = dict(SSH, name="evil", host="-oProxyCommand=x")
    cfg2 = cfg_of(SSH, bad_host)
    for args in ((cfg2, "evil", "describe", []), (cfg, "boxa", "check", ["a b"]), (cfg, "boxa", "status", ["1;ls"]),
                 (cfg, "boxa", "supervise", ["7"]), (cfg, "boxa", "check", ["../x"]), (cfg, "boxa", "status", [7]),
                 (cfg, "boxa", "describe", ["extra"]), (cfg, "boxa", "status", ["7", "8"]), (cfg, "boxa", "check", ["-o"]),
                 (cfg, "boxa", "start", ["7", "app", "worktree", "act", "0.50", "4", UUID.upper()])):
        with pytest.raises(H.MachineError):
            H.call(*args, stdin=b"x" if args[2] == "start" else None)
    for stdin in (None, b"", b"x" * (H.PROMPT_MAX + 1), b"a\0b", b"\xff\xfe", "text"):
        with pytest.raises(H.MachineError):
            H.call(cfg, "boxa", "start", ["7", "app", "worktree", "act", "0.50", "4", UUID], stdin=stdin)
    with pytest.raises(H.MachineError):
        H.call(cfg, "boxa", "status", ["7"], stdin=b"x")                 # stdin only for start
    assert len(rec.calls) == n
    assert H.call(cfg, "boxa", "start", ["7", "app", "worktree", "act", "none", "4", UUID], stdin=b"x" * H.PROMPT_MAX)


def test_the_argv_never_takes_an_option_from_outside_the_config(rec):
    for host in ("-oProxyCommand=x", "-oProxyCommand", "-x", "a b", "host;id", "", "x" * 101, "$(id)", "host\n",
                 "user@boxa.invalid", "u@-oProxyCommand"):
        cfg = cfg_of(dict(SSH, host=host))
        assert H.machines(cfg)[0]["problem"] == "no_route"
        with pytest.raises(H.MachineError) as e:
            H.argv(cfg, "boxa", "describe", [])
        assert e.value.why == "no_route"
    for user in ("-oProxyCommand", "root;id", "a b", "", "Root", "x" * 40, 7):
        cfg = cfg_of(dict(SSH, user=user))
        assert H.machines(cfg)[0]["problem"] == "no_route", user
    a = H.argv(cfg_of({k: v for k, v in SSH.items() if k != "user"}), "boxa", "describe", [])
    assert "-l" not in a and a[a.index("--") + 1] == "boxa.invalid"
    for key in ("relative/key", "/k ey", "/key%h", "/a/../b"):
        with pytest.raises(H.MachineError):
            H.argv(cfg_of(SSH, ssh_key=key), "boxa", "describe", [])
    with pytest.raises(H.MachineError):
        H.argv(cfg_of(SSH, known_hosts="/a b"), "boxa", "describe", [])
    a = H.argv(cfg_of(SSH, check_timeout_s="8; id"), "boxa", "describe", [])
    assert "ConnectTimeout=8" in a
    assert rec.calls == []


def test_the_environment_is_the_allowlist(rec, monkeypatch):
    monkeypatch.setenv("FAKE_SECRET", "topsecret")
    monkeypatch.setenv("SSH_AUTH_SOCK", "/tmp/agent.sock")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setenv("XDG_RUNTIME_DIR", "/run/user/1000")
    cfg = cfg_of(SSH, LOCAL)
    H.call(cfg, "boxa", "describe")
    H.call(cfg, "here", "describe")
    (_, ssh_kw), (_, local_kw) = rec.calls
    for kw in (ssh_kw, local_kw):
        env = kw["env"]
        assert "FAKE_SECRET" not in env and "SSH_AUTH_SOCK" not in env and "ANTHROPIC_API_KEY" not in env
        assert "topsecret" not in json.dumps(env)
        assert set(env) <= set(H.ENV_KEEP) | set(H.ENV_LOCAL)
    assert "XDG_RUNTIME_DIR" not in ssh_kw["env"] and local_kw["env"]["XDG_RUNTIME_DIR"] == "/run/user/1000"
    assert ssh_kw["env"].get("PATH") == os.environ.get("PATH")


def test_machines_refuse_what_is_not_written(rec):
    ms = {m["name"]: m for m in H.machines(cfg_of(dict(SSH, route=None, name="noroute"), dict(SSH, route="telnet", name="odd"),
                                                   {"name": "bare"}, SSH, COPY, LOCAL, dict(SSH, name="BOXA"), {"route": "ssh"},
                                                   dict(LOCAL, name="localbad", wrapper="relative"), "not a dict"))}
    assert set(ms) == {"noroute", "odd", "bare", "boxa", "paper", "here", "localbad"}
    assert ms["noroute"]["problem"] == ms["odd"]["problem"] == ms["bare"]["problem"] == "no_route"
    assert ms["localbad"]["problem"] == "no_route"
    assert ms["boxa"]["problem"] is None and ms["paper"]["problem"] is None and ms["here"]["problem"] is None
    assert ms["bare"]["pool"] is False and ms["bare"]["context_indexed"] is False and ms["here"]["pool"] is False
    assert ms["boxa"]["pool"] is True
    with pytest.raises(H.MachineError) as e:
        H.call(cfg_of(COPY), "paper", "describe")
    assert e.value.why == "copy_only"
    with pytest.raises(H.MachineError) as e:
        H.call(cfg_of(SSH, ssh_key=None), "boxa", "describe")
    assert e.value.why == "no_key"
    assert H.machines(cfg_of(SSH, ssh_key=None))[0]["problem"] == "no_key"
    with pytest.raises(H.MachineError) as e:
        H.call(cfg_of(dict(SSH, route=None)), "boxa", "describe")
    assert e.value.why == "no_route"
    with pytest.raises(H.MachineError) as e:
        H.call(cfg_of(SSH), "nobody", "describe")
    assert e.value.why == "no_route"
    assert H.machines({}) == [] and H.machines({"handoff": {"machines": "desk"}}) == []
    assert rec.calls == []
    # folders: a value outside its set is not offered, the defaults are the design's
    m = H.machines(cfg_of(dict(SSH, folders=[folder(), folder("b", where="everywhere"), folder("c", may="root"),
                                              folder("d", budget_usd=-1), folder("e", look_first=["../x"]), folder("Bad"),
                                              folder("g", budget_usd=None), folder("h", hours=0)])))[0]
    keys = [f["key"] for f in m["folders"]]
    assert keys == ["app", "g"]
    app = m["folders"][0]
    assert (app["where"], app["may"], app["budget_usd"], app["hours"], app["only_here"], app["look_first"], app["projects"]) == \
        ("worktree", "act", 5.0, 4.0, False, [], [])
    assert m["folders"][1]["budget_usd"] is None


def test_may_run_on_follows_only_here_and_the_pool(rec):
    a = dict(SSH, name="a", pool=True, folders=[folder()])
    b = dict(SSH, name="b", pool=False, folders=[folder("app2", "example-org/app")])
    c = dict(SSH, name="c", pool=True, folders=[folder("other", "example-org/app")])
    d = dict(SSH, name="d", pool=True, folders=[folder("x", "example-org/other")])
    e = dict(SSH, name="e", pool=True, folders=[folder("solo", "example-org/app", only_here=True)])
    cfg = cfg_of(a, b, c, d, e)
    assert H.may_run_on(cfg, "a", "app") == ["a", "c", "e"]
    assert H.may_run_on(cfg, "b", "app2") == ["a", "b", "c", "e"]
    assert H.may_run_on(cfg, "e", "solo") == ["e"]
    assert H.may_run_on(cfg, "d", "x") == ["d"]
    assert H.may_run_on(cfg, "a", "nope") == [] and H.may_run_on(cfg, "zz", "app") == []
    assert H.folder_on(cfg, "c", "example-org/app") == "other" and H.folder_on(cfg, "d", "example-org/app") is None
    cfg2 = cfg_of(dict(a, folders=[folder(projects=["Side project"])]), dict(c, folders=[folder("site", "o/s", projects=["side PROJECT", "X"])]))
    assert H.folder_for(cfg2, "Side Project") == ["app", "site"] and H.folder_for(cfg2, None) == [] and H.folder_for(cfg2, "Y") == []


def test_clean_status_bounds_everything():
    text = ("a" * 100 + "\x1b[31m" + " " + "\r\n" + "\x00") * 100
    raw = {"state": "pwned", "last_event_at": "yesterday", "alive": "yes", "exit_code": 10 ** 20, "ended_by": "magic",
           "session_id": "not-a-uuid; rm", "remote_main_moved": "true", "worktree": "/w\x1b", "branch": "-x", "extra": "drop me",
           "result": {"subtype": "success; evil", "is_error": 1, "total_cost_usd": "1e999", "usage": {"input_tokens": -5, "x": 3},
                      "modelUsage": {"m;x": {"costUSD": 1}, "claude-x": {"costUSD": float("inf"), "outputTokens": 3.5}},
                      "num_turns": True, "permission_denials": [1], "text": text, "more": 1}}
    s = H.clean_status(raw)
    assert set(s) == {"state", "why", "last_event_at", "alive", "exit_code", "ended_by", "session_id", "result",
                      "remote_main_moved", "default_moved", "default_heads", "supervisor", "worktree", "branch"}
    assert s["default_moved"] is None and s["default_heads"] == {"before": None, "after": None} and s["supervisor"] is None
    assert s["state"] == "unknown" and s["last_event_at"] is None and s["alive"] is False and s["exit_code"] is None
    assert s["ended_by"] is None and s["session_id"] is None and s["remote_main_moved"] is None and s["branch"] is None
    assert s["worktree"] == "/w"
    r = s["result"]
    assert set(r) == {"subtype", "is_error", "text_cut", "total_cost_usd", "usage", "modelUsage", "num_turns",
                      "permission_denials", "text"}
    assert r["subtype"] is None and r["is_error"] is False and r["total_cost_usd"] is None and r["num_turns"] is None
    assert r["usage"] == {k: 0 for k in H.USAGE_KEYS} and r["permission_denials"] == 0
    assert list(r["modelUsage"]) == ["claude-x"] and r["modelUsage"]["claude-x"]["costUSD"] == 0
    assert len(r["text"]) == 4000 and "\x1b" not in r["text"] and " " not in r["text"] and "\r" not in r["text"]
    assert "\x00" not in r["text"]
    for cost, want in ((12.5, 12.5), (1000, 1000.0), (1000.01, None), (-1, None), (float("nan"), None), (True, None)):
        assert H.clean_status({"result": {"total_cost_usd": cost}})["result"]["total_cost_usd"] == want
    good = H.clean_status({"state": "ended", "ended_by": "time_limit", "session_id": UUID, "exit_code": 0, "alive": True,
                           "last_event_at": "2026-11-24T10:00:00Z", "branch": "worktree-factotum-h7", "remote_main_moved": True})
    assert (good["state"], good["ended_by"], good["session_id"], good["exit_code"], good["alive"], good["branch"],
            good["remote_main_moved"], good["result"]) == ("ended", "time_limit", UUID, 0, True, "worktree-factotum-h7", True, None)
    assert H.clean_status("junk")["state"] == "unknown"
    assert H.clean_status({"state": "unknown", "why": "identity"})["why"] == "identity"
    assert H.clean_status({"state": "ended", "ended_by": "reboot", "why": "pwned"})["why"] is None
    assert H.clean_status({"state": "ended", "ended_by": "reboot"})["ended_by"] == "reboot"
    head = "a" * 40
    kept = H.clean_status({"default_moved": True, "default_heads": {"before": head, "after": "", "x": 1}, "supervisor": "gone",
                           "result": {"text_cut": True}})
    assert kept["default_moved"] is True and kept["default_heads"] == {"before": head, "after": ""}
    assert kept["supervisor"] == "gone" and kept["result"]["text_cut"] is True
    odd = H.clean_status({"default_moved": "yes", "default_heads": {"before": "zz;rm"}, "supervisor": "pwned"})
    assert odd["default_moved"] is None and odd["default_heads"] == {"before": None, "after": None} and odd["supervisor"] is None


def test_ready_never_raises_and_caches(rec):
    cfg = cfg_of(SSH)
    t = 1_000_000.0
    r = H.ready(cfg, "boxa", now=t)
    assert r["ok"] is True and r["why"] is None and r["warn"] is None
    assert r["folders"]["app"]["ok"] is True and r["folders"]["app"]["limits"]["most"] == "act"
    assert r["claude"] == {"version": "2.1.400 (Claude Code)", "auth_method": "claude.ai", "login_expires_at": "2099-01-01T00:00:00Z"}
    n = len(rec.calls)
    assert H.ready(cfg, "boxa", now=t + 119) == r and len(rec.calls) == n          # within 120 s: no RUN
    H.ready(cfg, "boxa", now=t + 119, fresh=True)
    assert len(rec.calls) > n
    n = len(rec.calls)
    H.ready(cfg, "boxa", now=t + 300)
    assert len(rec.calls) > n

    def answer(**a):
        H.forget()
        rec.answers.update(a)
        return H.ready(cfg, "boxa", now=t)

    r = answer(describe=subprocess.TimeoutExpired(["ssh"], 8))
    assert r["ok"] is False and r["why"] == "boxa did not answer in 8 seconds."
    r = answer(describe=(2, b""))
    assert r["ok"] is False and r["why"] == "boxa refused that."
    r = answer(describe=(0, b"not json"))
    assert r["ok"] is False and r["why"] == "boxa gave an answer Factotum cannot read."
    r = answer(describe=(0, b"[1, 2]"))
    assert r["why"] == "boxa gave an answer Factotum cannot read."
    r = answer(describe=(255, b""))
    assert r["ok"] is False
    r = answer(describe=OSError("no ssh"))
    assert r["ok"] is False
    r = answer(describe=dict(DESCRIBE, claude=dict(DESCRIBE["claude"], logged_in=False)))
    assert r["ok"] is False and r["why"] == "Claude Code is not signed in on boxa."
    r = answer(describe=dict(DESCRIBE, claude=dict(DESCRIBE["claude"], login_expires_at=None)))
    assert r["ok"] is True and r["warn"] == "boxa did not say when its Claude Code login ends."
    soon = "1970-01-12T14:00:00Z"                          # t is 1970-01-12T13:46:40Z
    r = answer(describe=dict(DESCRIBE, claude=dict(DESCRIBE["claude"], login_expires_at=soon)))
    assert r["ok"] is True and r["warn"] == "Claude Code on boxa needs signing in again within a day."
    r = answer(describe=dict(DESCRIBE, claude=dict(DESCRIBE["claude"], login_expires_at="1970-01-01T00:00:00Z")))
    assert r["ok"] is False and r["why"] == "Claude Code is not signed in on boxa."
    r = answer(describe=DESCRIBE, check={"ok": False, "why": "dirty"})
    assert r["ok"] is True and r["folders"]["app"] == {"ok": False, "limits": r["folders"]["app"]["limits"],
                                                        "why": "The app folder on boxa is not ready. It has changes that are not committed."}
    H.forget()
    r = H.ready(cfg, "boxa", "app", now=t)
    assert r["ok"] is False and r["why"] == "The app folder on boxa is not ready. It has changes that are not committed."
    r = answer(describe=dict(DESCRIBE, folders={}), check={"ok": True})
    assert r["folders"]["app"]["ok"] is False and "does not list it" in r["folders"]["app"]["why"]
    r = answer(describe=dict(DESCRIBE, claude="x", folders=[1]))
    assert r["ok"] is False
    H.forget()
    assert H.ready(cfg_of(COPY), "paper")["why"] == "paper is for copying only."
    assert H.ready(cfg_of(dict(SSH, route=None)), "boxa")["why"] == "That machine has no route in the config file."
    assert H.ready(cfg_of(SSH, ssh_key=None), "boxa")["why"] == "No key is set for hand-offs."
    assert H.ready(cfg_of(SSH), "nobody")["ok"] is False
    assert H.ready({"handoff": {"machines": "junk", "enabled": True}}, "x")["ok"] is False
    assert H.ready(None, "boxa")["ok"] is False


def test_off_reaches_nothing(rec):
    for cfg in (cfg_of(SSH, enabled=False), {"handoff": {"machines": [SSH], "ssh_key": KEY}}, cfg_of(SSH, enabled="yes"),
                cfg_of(SSH, enabled="true"), cfg_of(SSH, enabled=1)):
        with pytest.raises(H.MachineError) as e:
            H.call(cfg, "boxa", "describe")
        assert e.value.why == "off"
        assert H.ready(cfg, "boxa", fresh=True)["why"] == "Hand-offs are off. They can be switched on in Settings."
    assert rec.calls == []


def test_the_tokens_the_wrapper_takes():
    assert H.budget_token(None) == "none" and H.budget_token(5) == "5.00" and H.budget_token(0.5) == "0.50"
    assert H.hours_token(4) == "4" and H.hours_token(2.5) == "2.5" and H.hours_token(0.25) == "0.25"
    for bad in (0, -1, 10000, float("inf"), True, "5"):
        with pytest.raises(H.MachineError):
            H.budget_token(bad)
    for bad in (0, 100, True, "4"):
        with pytest.raises(H.MachineError):
            H.hours_token(bad)
    import re
    assert re.fullmatch(H.PATTERNS["budget"], H.budget_token(9999.99)) and re.fullmatch(H.PATTERNS["hours"], H.hours_token(99.99))


def test_the_patterns_are_the_wrappers():
    import ast
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / "tools" / "factotum-handoff").read_text()
    tree = ast.parse(src)
    found = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and node.targets[0].id in ("PATTERNS", "VERBS", "ARGS", "MAYS", "WHERES"):
            found[node.targets[0].id] = ast.literal_eval(node.value)
    assert found["PATTERNS"] == H.PATTERNS and tuple(found["VERBS"]) == H.VERBS and found["ARGS"] == H.ARGS
    assert tuple(found["MAYS"]) == H.MAYS and tuple(found["WHERES"]) == H.WHERES

