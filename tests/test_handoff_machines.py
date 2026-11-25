"""factotum/handoff_machines.py (the assistant, stage 5, Task 2; hand-off approval, Task 2): machines from the config file,
folders from the Settings value `handoff.folders`, and the ONE function that reaches a machine, speaking the version 2
wrapper. RUN is replaced by a recorder in every test here: nothing runs `ssh` or the wrapper. The machine names, hosts and
paths below are made up for these tests and are no one's."""
import ast
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

from factotum import handoff_machines as H

KEY = "/srv/keys/handoff_test_key"
KNOWN = "/srv/keys/known_hosts_test"
WRAPPER_SRC = (Path(__file__).resolve().parent.parent / "tools" / "factotum-handoff").read_text()


def folder(machine, key="app", repo="example-org/app", path=None, **kw):
    f = {"machine": machine, "key": key, "path": path or f"/srv/test/{machine}/{key}", "repo": repo, "default_branch": "main"}
    f.update(kw)
    return f


SSH = {"name": "boxa", "route": "ssh", "host": "boxa.invalid", "user": "someone", "pool": True}
LOCAL = {"name": "here", "route": "local", "wrapper": "/opt/test/factotum-handoff"}
COPY = {"name": "paper", "route": "copy"}
FOLDERS = [folder("boxa"), folder("here"), folder("here", "site", "example-org/site"), folder("paper")]


def cfg_of(*machines, enabled=True, folders=None, **handoff):
    names = {m.get("name") for m in machines if isinstance(m, dict)}
    fs = [f for f in FOLDERS if f["machine"] in names] if folders is None else folders
    h = {"enabled": enabled, "ssh_key": KEY, "known_hosts": KNOWN, "check_timeout_s": 8, "machines": list(machines), "folders": fs}
    h.update(handoff)
    return {"handoff": h}


APPROVER = {"id": "dGVzdC1rZXktb25lLWlk", "label": "Test phone"}
DESCRIBE = {"version": "2", "limits": {"where": ["worktree", "branch"], "most": "act", "max_budget_usd": 5.0, "uncapped": True,
                                       "max_hours": 4.0},
            "max_running": 2, "detach": "systemd", "approvers": [APPROVER], "rp_id": "factotum.invalid", "wait_s": 600,
            "warnings": [],
            "claude": {"version": "2.1.400 (Claude Code)", "auth_method": "claude.ai",
                       "login_expires_at": "2099-01-01T00:00:00Z", "logged_in": True}}


def check_of(repo=None, **kw):
    """A version 2 `check` answer, as a callable: the origin holds `repo`, or the repository the folder at that path holds."""
    def answer(argv, kw2):
        path = json.loads(kw2["input"].decode())["path"]
        r = repo or next((f["repo"] for f in FOLDERS if f["path"] == path), "example-org/app")
        out = {"ok": True, "why": None, "clean": True, "ignored": True, "path": path,
               "remote_url": f"git@git.example.invalid:{r}.git", "default_branch": "main", "warn": None}
        out.update(kw)
        return out
    return answer


class Recorder:
    def __init__(self, answers=None):
        self.calls = []
        self.answers = answers or {}
        self.stderr = b""                                   # what a refusal (exit 2) writes there

    def __call__(self, argv, **kw):
        self.calls.append((argv, kw))
        verb = next((v for v in H.VERBS if v in argv[-8:]), None)
        a = self.answers.get(verb, {"ok": True, "why": None})
        if callable(a) and not isinstance(a, BaseException):
            a = a(argv, kw)
        if isinstance(a, BaseException):
            raise a
        if isinstance(a, tuple):
            rc, out = a
        else:
            rc, out = 0, json.dumps(a).encode()
        return subprocess.CompletedProcess(argv, rc, out, self.stderr if rc == 2 else b"")


@pytest.fixture
def rec(monkeypatch):
    r = Recorder({"describe": DESCRIBE, "check": check_of(),
                  "request": {"ok": True, "challenge": "abc", "expires_at": "2099-01-01T00:00:00Z", "summary": {}},
                  "status": {"state": "unknown"}})
    monkeypatch.setattr(H, "RUN", r)
    H.forget()
    yield r
    H.forget()


UUID = "0f8fad5b-d9cb-469f-a165-70867728950e"


def test_call_builds_only_validated_tokens_and_puts_the_prompt_on_stdin(rec):
    cfg = cfg_of(SSH, LOCAL)
    prompt = "PROMPTWORD do this; rm -rf ~ $(id)\nline two"
    req = {"hid": 7, "path": "/srv/test/app", "default_branch": "main", "where": "worktree", "may": "act", "budget": 0.5,
           "hours": 4, "uuid": UUID, "allow": [], "model": None, "prompt": prompt}
    out = H.call(cfg, "boxa", "request", ["7"], stdin=req)
    assert out["ok"] is True
    argv, kw = rec.calls[-1]
    assert argv == ["ssh", "-T", "-i", KEY, "-o", "IdentitiesOnly=yes", "-o", "IdentityAgent=none", "-o", "BatchMode=yes",
                    "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={KNOWN}", "-o", "ConnectTimeout=8",
                    "-o", "ClearAllForwardings=yes", "-o", "RequestTTY=no", "-o", "PermitLocalCommand=no", "-o", "ControlPath=none",
                    "-l", "someone", "--", "boxa.invalid", "request", "7"]
    assert json.loads(kw["input"])["prompt"] == prompt and kw.get("shell") is False and kw["timeout"] > 0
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
                 (cfg, "boxa", "request", ["0"]), (cfg, "boxa", "approve", ["7", "8"]),
                 (cfg, "boxa", "start", ["7", "app", "worktree", "act", "0.50", "4", UUID]),       # version 2 has no start
                 (cfg, "boxa", "start", ["7"])):
        with pytest.raises(H.MachineError):
            H.call(*args, stdin=b"x" if args[2] == "start" else ({"path": "/x"} if args[2] in H.STDIN_VERBS else None))
    for stdin in (None, b"", b"a\0b", b"\xff\xfe", "text", b"x"):
        with pytest.raises(H.MachineError):
            H.call(cfg, "boxa", "request", ["7"], stdin=stdin)
    with pytest.raises(H.MachineError):
        H.call(cfg, "boxa", "status", ["7"], stdin=b"x")                 # no stdin for status
    assert len(rec.calls) == n


def test_call_puts_json_on_stdin_for_three_verbs_only(rec):
    cfg = cfg_of(SSH, LOCAL)
    rec.answers["request"] = {"ok": True, "challenge": "abc", "expires_at": "2099-01-01T00:00:00Z", "summary": {}}
    rec.answers["approve"] = {"ok": True, "started": True}
    req = {"hid": 7, "path": "/srv/test/here/app", "prompt": "Café — naïve ✓"}
    H.call(cfg, "here", "request", ["7"], stdin=req)
    argv, kw = rec.calls[-1]
    assert argv == [H.LOCAL_PYTHON, "-I", "/opt/test/factotum-handoff", "request", "7"]
    assert json.loads(kw["input"].decode("utf-8")) == req
    assert "Café".encode() in kw["input"] and b"\\u00e9" not in kw["input"]            # ensure_ascii=False: the prompt's own characters
    assert kw["timeout"] >= H.START_TIMEOUT_S
    H.call(cfg, "boxa", "approve", ["7"], stdin=b'{"id": "x"}')
    argv, kw = rec.calls[-1]
    assert argv[-3:] == ["boxa.invalid", "approve", "7"] and kw["input"] == b'{"id": "x"}'
    H.call(cfg, "here", "check", stdin={"path": "/srv/test/here/app"})
    argv, kw = rec.calls[-1]
    assert argv[-1] == "check" and json.loads(kw["input"]) == {"path": "/srv/test/here/app"}
    n = len(rec.calls)
    big = {"prompt": "x" * (H.REQUEST_MAX - len('{"prompt":""}'))}
    assert len(json.dumps(big, separators=(",", ":")).encode()) == H.REQUEST_MAX
    H.call(cfg, "here", "request", ["8"], stdin=big)                               # exactly REQUEST_MAX bytes passes
    assert len(rec.calls) == n + 1
    n += 1
    for verb, args in (("check", []), ("request", ["7"]), ("approve", ["7"])):
        for stdin in (None, b"", b"[1, 2]", b"not json", b"\xff", "text", {"p": "\ud800"}, {"n": float("nan")},
                      {"prompt": "x" * H.REQUEST_MAX}, {"prompt": "é" * (H.REQUEST_MAX // 2)}, b'{"a": "\\u0000"}' + b" " * H.REQUEST_MAX):
            with pytest.raises(H.MachineError) as e:
                H.call(cfg, "here", verb, args, stdin=stdin)
            assert e.value.why == "refused", (verb, stdin)
    for verb, args in (("describe", []), ("status", ["7"]), ("stop", ["7"])):
        with pytest.raises(H.MachineError):
            H.call(cfg, "here", verb, args, stdin={"path": "/x"})
    assert len(rec.calls) == n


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
    assert all(m["off"] is False and m["file_folders"] is False for m in ms.values())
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
    # folders: an entry folder_entry refuses is not offered, the defaults are the design's
    m = H.machines(cfg_of(SSH, folders=[folder("boxa"), folder("boxa", "b", where="everywhere"), folder("boxa", "c", may="root"),
                                        folder("boxa", "d", budget_usd=-1), folder("boxa", "e", look_first=["../x"]),
                                        folder("boxa", "Bad"), folder("boxa", "g", budget_usd=None), folder("boxa", "h", hours=0),
                                        folder("boxa", "app", repo="example-org/again")]))[0]
    keys = [f["key"] for f in m["folders"]]
    assert keys == ["app", "g"]                                         # the second `app` on boxa is left out
    app = m["folders"][0]
    assert (app["where"], app["may"], app["budget_usd"], app["hours"], app["only_here"], app["look_first"], app["projects"],
            app["allow"], app["model"]) == ("worktree", "act", 5.0, 4.0, False, [], [], [], None)
    assert m["folders"][1]["budget_usd"] is None


def test_may_run_on_follows_only_here_and_the_pool(rec):
    a, b, c, d, e = (dict(SSH, name=n, pool=p) for n, p in (("a", True), ("b", False), ("c", True), ("d", True), ("e", True)))
    fs = [folder("a"), folder("b", "app2"), folder("c", "other"), folder("d", "x", "example-org/other"),
          folder("e", "solo", only_here=True)]
    cfg = cfg_of(a, b, c, d, e, folders=fs)
    assert H.may_run_on(cfg, "a", "app") == ["a", "c", "e"]
    assert H.may_run_on(cfg, "b", "app2") == ["a", "b", "c", "e"]
    assert H.may_run_on(cfg, "e", "solo") == ["e"]
    assert H.may_run_on(cfg, "d", "x") == ["d"]
    assert H.may_run_on(cfg, "a", "nope") == [] and H.may_run_on(cfg, "zz", "app") == []
    assert H.folder_on(cfg, "c", "example-org/app") == "other" and H.folder_on(cfg, "d", "example-org/app") is None
    cfg2 = cfg_of(a, c, folders=[folder("a", projects=["Side project"]), folder("c", "site", "o/s", projects=["side PROJECT", "X"])])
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
    r = answer(describe=DESCRIBE, check={"ok": False, "why": "not_a_checkout", "clean": None, "ignored": None})
    assert r["ok"] is True and r["folders"]["app"] == dict(r["folders"]["app"], ok=False,
                                                            why="The app folder on boxa is not ready. It is not a git checkout.")
    H.forget()
    r = H.ready(cfg, "boxa", "app", now=t)
    assert r["ok"] is False and r["why"] == "The app folder on boxa is not ready. It is not a git checkout."
    r = answer(describe=dict(DESCRIBE, limits="x"), check=check_of())
    assert r["ok"] is False and r["why"] == "boxa gave an answer Factotum cannot read."
    r = answer(describe=dict(DESCRIBE, claude="x", folders=[1]))
    assert r["ok"] is False
    H.forget()
    assert H.ready(cfg_of(COPY), "paper")["why"] == "paper is for copying only."
    assert H.ready(cfg_of(dict(SSH, route=None)), "boxa")["why"] == "That machine has no route in the config file."
    assert H.ready(cfg_of(SSH, ssh_key=None), "boxa")["why"] == "No key is set for hand-offs."
    assert H.ready(cfg_of(SSH), "nobody")["ok"] is False
    assert H.ready({"handoff": {"machines": "junk", "enabled": True}}, "x")["ok"] is False
    assert H.ready(None, "boxa")["ok"] is False


def test_a_folder_is_judged_by_where_its_run_goes(rec):
    """The wrapper's check never refuses for dirty or not ignored (it does not know `where`): readiness does."""
    cfg = cfg_of(SSH, folders=[folder("boxa"), folder("boxa", "br", where="branch"), folder("boxa", "mn", where="main")])
    rec.answers["check"] = check_of("example-org/app", clean=False, ignored=True)
    r = H.ready(cfg, "boxa", fresh=True)
    assert r["folders"]["app"]["ok"] is True                              # a worktree run does not need a clean checkout
    for k in ("br", "mn"):
        assert r["folders"][k]["why"] == f"The {k} folder on boxa is not ready. It has changes that are not committed."
        assert r["folders"][k]["clean"] is False and r["folders"][k]["limits"] == r["limits"]
    rec.answers["check"] = check_of("example-org/app", clean=True, ignored=False)
    r = H.ready(cfg, "boxa", fresh=True)
    assert r["folders"]["br"]["ok"] is True and r["folders"]["mn"]["ok"] is True
    assert r["folders"]["app"]["why"] == "The app folder on boxa is not ready. Git does not ignore its worktrees folder."
    sent = [json.loads(kw["input"]) for argv, kw in rec.calls if argv[-1] == "check"]
    assert sent[-3:] == [{"path": "/srv/test/boxa/app"}, {"path": "/srv/test/boxa/br"}, {"path": "/srv/test/boxa/mn"}]


def test_a_version_1_wrapper_is_named(rec):
    cfg = cfg_of(SSH)
    for v in ("1", None, 2, "3"):
        H.forget()
        d = dict(DESCRIBE, version=v) if v is not None else {k: x for k, x in DESCRIBE.items() if k != "version"}
        rec.answers["describe"] = d
        r = H.ready(cfg, "boxa", fresh=True)
        assert r["ok"] is False and r["why"] == H.WORDS["old_wrapper"] and r["folders"] == {}, v
    assert [argv[-1] for argv, _ in rec.calls].count("check") == 0                   # nothing more is asked of an old wrapper


def test_ready_reads_the_machines_own_limits_and_its_approvers(rec):
    cfg = cfg_of(LOCAL)
    two = [APPROVER, {"id": "c2Vjb25kLWtleQ", "label": "Laptop\nkey"}, {"id": "bad id!", "label": "x"}, {"label": "no id"}]
    rec.answers["describe"] = dict(DESCRIBE, approvers=two, limits={"most": "edits", "where": ["worktree"], "max_budget_usd": 2.5,
                                                                     "uncapped": False, "max_hours": 2})
    r = H.ready(cfg, "here", fresh=True)
    assert r["ok"] is True and r["version"] == "2" and r["rp_id"] == "factotum.invalid"
    assert r["approvers"] == [APPROVER, {"id": "c2Vjb25kLWtleQ", "label": "Laptop key"}]
    lim = {"where": ["worktree"], "most": "edits", "max_budget_usd": 2.5, "uncapped": False, "max_hours": 2.0}
    assert r["limits"] == lim
    assert set(r["folders"]) == {"app", "site"} and all(f["limits"] == lim for f in r["folders"].values())
    assert r["folders"]["site"]["repo"] == "example-org/site" and r["folders"]["site"]["ok"] is True
    r1 = H.ready(cfg, "here", "site", fresh=True)
    assert r1["ok"] is True and set(r1["folders"]) == {"site"}
    r2 = H.ready(cfg, "here", "nope", fresh=True)
    assert r2["ok"] is False and r2["why"] == "The nope folder on here is not ready. Settings has no such folder on that machine."


def test_a_machine_with_no_approver_is_not_ready(rec):
    cfg = cfg_of(SSH)
    for approvers in ([], None, [{"id": "", "label": "x"}], "x"):
        H.forget()
        rec.answers["describe"] = dict(DESCRIBE, approvers=approvers)
        r = H.ready(cfg, "boxa", fresh=True)
        assert r["ok"] is False and r["why"] == "boxa trusts no passkey yet. Add the approve block from Settings to its own file."
        assert r["folders"] == {} and r["limits"]["most"] == "act"


def test_every_refusal_key_has_a_sentence():
    from factotum import spoken
    tree = ast.parse(WRAPPER_SRC)
    found = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id in ("REQUEST_WHYS", "UNTOUCHED", "TOUCHED"):
            found[node.targets[0].id] = set(ast.literal_eval(node.value))
    assert set(found) == {"REQUEST_WHYS", "UNTOUCHED", "TOUCHED"}
    whys = found["REQUEST_WHYS"] | found["UNTOUCHED"] | found["TOUCHED"]
    keys = set(re.findall(r'return root, "([a-z_]+)", None|return None, "([a-z_]+)", None', WRAPPER_SRC.split("def checkout_at", 1)[1].split("\ndef ", 1)[0]))
    whys |= {a or b for a, b in keys}                                                # check's own refusals (checkout_at)
    assert set(H.REQUEST_WHY) == whys
    for k, w in H.REQUEST_WHY.items():
        said = H.WORDS[w].format(machine="boxa")
        assert H.request_why(k) == w and not spoken.FORBIDDEN.search(said) and "/" not in said and "~" not in said, k
        assert said.endswith(".") and "{" not in said, k
    for odd in ("pwned", None, 3, "stdin", "", "r_seen"):
        assert H.request_why(odd) == "bad_reply"
    for k, v in H.WORDS.items():
        assert not spoken.FORBIDDEN.search(v), k
    assert set(H.CHECK_WHY) <= set(H.REQUEST_WHY) and all(v in H.WORDS for v in H.CHECK_WHY.values())


def test_check_path_cleans_what_the_machine_said(rec):
    cfg = cfg_of(LOCAL)
    rec.answers["check"] = {"ok": True, "why": None, "clean": "yes", "ignored": True, "path": "/real/app\x1b", "remote_url": "https://h.invalid/o/r.git\n",
                            "default_branch": "-x", "warn": "drop", "extra": 1}
    c = H.check_path(cfg, "here", "/srv/test/here/app")
    assert c == {"ok": True, "why": None, "said": None, "clean": None, "ignored": True, "path": None, "remote_url": None,
                 "default_branch": None, "repo": None}
    rec.answers["check"] = {"ok": False, "why": "not_yours", "path": "/home/other/app"}
    c = H.check_path(cfg, "here", "/srv/test/here/app")
    assert (c["ok"], c["why"], c["said"], c["path"]) == (False, "not_yours", "The folder on here belongs to another user.", "/home/other/app")
    rec.answers["check"] = {"ok": False, "why": "the machine's own words"}
    c = H.check_path(cfg, "here", "/srv/test/here/app")
    assert c["why"] == "bad_reply" and c["said"] == "here gave an answer Factotum cannot read."
    rec.answers["check"] = check_of("example-org/app")
    assert H.check_path(cfg, "here", "/srv/test/here/app")["repo"] == "example-org/app"
    n = len(rec.calls)
    for bad in ("relative/path", "", "/a\nb", "/" + "x" * 1024, None, 7):
        with pytest.raises(H.MachineError):
            H.check_path(cfg, "here", bad)
    assert len(rec.calls) == n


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
    assert re.fullmatch(H.PATTERNS["budget"], H.budget_token(9999.99)) and re.fullmatch(H.PATTERNS["hours"], H.hours_token(99.99))


def test_the_patterns_are_the_wrappers():
    tree = ast.parse(WRAPPER_SRC)
    found = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id in (
                "PATTERNS", "VERBS", "ARGS", "MAYS", "WHERES", "VERSION", "REQUEST_MAX", "MODEL_RE", "BRANCH_RE", "PATH_MAX"):
            found[node.targets[0].id] = ast.literal_eval(node.value)
    assert found["PATTERNS"] == H.PATTERNS
    assert tuple(found["VERBS"]) == H.VERBS and "start" not in H.VERBS                # the wrapper's six verbs, exactly
    assert found["ARGS"] == H.ARGS
    assert tuple(found["MAYS"]) == H.MAYS and tuple(found["WHERES"]) == H.WHERES
    assert found["VERSION"] == H.VERSION and found["REQUEST_MAX"] == H.REQUEST_MAX and found["MODEL_RE"] == H.MODEL_RE
    assert found["BRANCH_RE"] == H.BRANCH_RE and found["PATH_MAX"] == H.FOLDER_PATH_MAX


# --- the fix pass of the whole-stage review, FIX 3: an old machine file says so -------------------------------------------

def _refusal_literals() -> set:
    """Every key the wrapper's source refuses with: its `refuse("<key>")` calls and the checkout's own refusals."""
    tree = ast.parse(WRAPPER_SRC)
    keys = {n.args[0].value for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
            and n.func.id == "refuse" and n.args and isinstance(n.args[0], ast.Constant)}
    co = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "checkout_at")
    keys |= {e.value for r in ast.walk(co) if isinstance(r, ast.Return) and isinstance(r.value, ast.Tuple)
             for e in r.value.elts[1:2] if isinstance(e, ast.Constant) and isinstance(e.value, str)}
    return keys


def test_the_refusal_keys_are_the_wrappers():
    assert set(H.REFUSE_KEYS) == _refusal_literals() and "config" in H.REFUSE_KEYS
    assert "factotum-handoff: refused: %s\\n" in WRAPPER_SRC                             # the one line the key is read from


def test_an_old_machine_file_says_so_and_garbage_says_nothing_more(rec):
    cfg = cfg_of(LOCAL)
    rec.answers["describe"] = (2, b"")
    rec.stderr = b"factotum-handoff: refused: config\n"
    with pytest.raises(H.MachineError) as e:
        H.call(cfg, "here", "describe")
    assert (e.value.why, e.value.key) == ("refused", "config")
    r = H.ready(cfg, "here", fresh=True)
    assert r["ok"] is False and r["why"] == H.WORDS["file_refused"]
    assert "factotum-handoff/config.json in the hidden config folder of your home folder" in r["why"] and "folders" in r["why"]
    for junk in (b"Traceback: secret /home/someone\n", b"factotum-handoff: refused: config and more\n", b"factotum-handoff: refused: nosuch\n",
                 b"factotum-handoff: refused: " + b"x" * 100, b"\xff\xfe"):
        rec.stderr = junk
        with pytest.raises(H.MachineError) as e:
            H.call(cfg, "here", "describe")
        assert e.value.key is None, junk
        r = H.ready(cfg, "here", fresh=True)
        assert r["why"] == H.WORDS["refused"].format(machine="here") and b"secret" not in r["why"].encode(), junk
    assert H.refusal_key(b"factotum-handoff: refused: busy") == "busy" and H.refusal_key(None) is None
