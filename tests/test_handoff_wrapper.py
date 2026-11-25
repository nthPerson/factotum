"""tools/factotum-handoff, version 2 (hand-off approval, Task 1; first built in the assistant's stage 5): the one program
Factotum may run on a machine. It is run here as `python3 -I tools/factotum-handoff …` with HOME a temporary folder holding
its file, a temporary git repository with one unpushed commit and a local bare `origin`, `detach: "setsid"`, `hour_s` 1 and
`grace_s` [1, 1], and `claude` a shell script in a temporary bin that execs tests/fake_handoff_claude.py, which records its
argv, its stdin and its environment. Every run starts as Factotum's will: `request` (the checks, a pending request and a
challenge, nothing started), then `approve` with a WebAuthn assertion `sign_assertion` makes with the World's test key, which
the file's `approve` block names (rp_id factotum.invalid). No real `claude`, no `ssh`, no network, no real WebAuthn call.
Only one test loads the wrapper in-process (a folder of another uid, by a monkeypatched os.stat)."""
import ast
import base64
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import time
import uuid as uidlib
from datetime import datetime, timezone
from pathlib import Path

import pytest

from test_handoff_p256 import W, b64u, load_wrapper, new_key, public_of, sign_assertion

ROOT = Path(__file__).resolve().parent.parent
WRAPPER = ROOT / "tools" / "factotum-handoff"
FAKE = ROOT / "tests" / "fake_handoff_claude.py"
PY = shutil.which("python3", path="/usr/bin:/bin") or sys.executable
RP = "factotum.invalid"
ORIGIN = "https://factotum.invalid"


def sh(*args, cwd=None):
    return subprocess.run(list(args), cwd=cwd, check=True, capture_output=True, text=True,
                          env={"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "GIT_CONFIG_NOSYSTEM": "1"}).stdout.strip()


def uid() -> str:
    return str(uidlib.uuid4())


def unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class World:
    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.home = tmp / "home"
        self.home.mkdir()
        self.state = self.home / ".local" / "state" / "factotum-handoff"
        self.scripts = tmp / "scripts"
        self.scripts.mkdir()
        self.log = tmp / "claude.log"
        self.bin = tmp / "bin"
        self.bin.mkdir()
        self.bin.chmod(0o755)
        installed = self.home / ".local" / "bin"
        installed.mkdir(parents=True)
        for d in (self.home, self.home / ".local", installed):
            d.chmod(0o755)
        self.wrapper = installed / "factotum-handoff"            # installed as the notes say: his alone, nobody else writes it
        shutil.copyfile(WRAPPER, self.wrapper)
        self.wrapper.chmod(0o755)
        claude = self.bin / "claude"
        claude.write_text(f'#!/bin/sh\nexec {PY} -I {FAKE} --fake-scripts {self.scripts} "$@"\n')
        claude.chmod(0o755)
        self.claude = claude
        self.key = new_key()                                     # the World's passkey; its public point is in the file
        self.key_id = b"world-test-key"
        self.origin = tmp / "origin.git"
        self.repo = self.make_repo("app", "origin.git")
        self.solo = self.make_repo("solo", "solo-origin.git")
        self.script({})
        self.config()

    def make_repo(self, name: str, origin: str) -> Path:
        o = self.tmp / origin
        sh("git", "init", "-q", "--bare", "-b", "main", str(o))
        r = self.home / "src" / name
        r.mkdir(parents=True)
        sh("git", "init", "-q", "-b", "main", cwd=r)
        sh("git", "config", "user.name", "Test", cwd=r)
        sh("git", "config", "user.email", "test@invalid", cwd=r)
        (r / ".gitignore").write_text(".claude/worktrees/\n")
        (r / "README").write_text("first\n")
        sh("git", "add", ".", cwd=r)
        sh("git", "commit", "-q", "-m", "first", cwd=r)
        sh("git", "remote", "add", "origin", str(o), cwd=r)
        sh("git", "push", "-q", "-u", "origin", "main", cwd=r)
        (r / "WORK").write_text("unpushed\n")
        sh("git", "add", "WORK", cwd=r)
        sh("git", "commit", "-q", "-m", "unpushed", cwd=r)
        return r

    def approve_block(self, **over) -> dict:
        b = {"rp_id": RP, "origins": [ORIGIN],
             "keys": [{"id": b64u(self.key_id), "public": b64u(public_of(self.key)), "label": "Test phone"}], "wait_s": 600}
        b.update(over)
        return b

    def config(self, **over):
        """A version-2 file: no folders, this World's passkey under `approve`, `limits` as wide as the old `app` folder's.
        A key given as None is left out of the file."""
        c = {"claude": str(self.claude), "detach": "setsid", "test_route": True, "hour_s": 1, "grace_s": [1, 1],
             "max_hours": 10, "max_running": 8, "approve": self.approve_block(),
             "limits": {"most": "act", "where": ["worktree", "branch", "main"], "max_budget_usd": 5.0, "uncapped": True}}
        c.update(over)
        self.write_config({k: v for k, v in c.items() if v is not None})

    def write_config(self, c, text=None):
        p = self.home / ".config" / "factotum-handoff"
        p.mkdir(parents=True, exist_ok=True)
        p.chmod(0o700)
        f = p / "config.json"
        f.write_text(text if text is not None else json.dumps(c))
        f.chmod(0o600)

    def script(self, s: dict, sid: str = "default"):
        s = dict(s)
        s.setdefault("log", str(self.log))
        (self.scripts / f"{sid}.json").write_text(json.dumps(s))

    def env(self, ssh=None, **extra):
        e = {"HOME": str(self.home), "PATH": f"{self.bin}:/usr/bin:/bin", "LANG": "C.UTF-8", "FACTOTUM_HANDOFF_TEST_ROUTE": "1"}
        if ssh is not None:
            e["SSH_ORIGINAL_COMMAND"] = ssh
        e.update(extra)
        return e

    def run(self, *args, ssh=None, stdin: bytes = b"", timeout=30, **extra):
        r = subprocess.run([PY, "-I", str(self.wrapper), *args], input=stdin, capture_output=True, env=self.env(ssh, **extra),
                           timeout=timeout)
        return r

    def ok(self, *args, **kw) -> dict:
        r = self.run(*args, **kw)
        assert r.returncode == 0, (r.returncode, r.stderr)
        return json.loads(r.stdout)

    def check(self, path=None, **kw) -> dict:
        return self.ok("check", stdin=json.dumps({"path": str(path if path is not None else self.repo)}).encode(), **kw)

    def req(self, hid, **over) -> dict:
        q = {"hid": int(hid), "path": str(self.repo), "default_branch": "main", "where": "worktree", "may": "act",
             "budget": 0.5, "hours": 10, "uuid": uid(), "allow": ["Bash(npm test *)", "Read"], "model": None,
             "prompt": "Fix the README."}
        q.update(over)
        return q

    def request(self, hid, *, script=None, env=None, ssh=False, **over):
        """(the answer, the request) of `request <hid>` for self.repo, a worktree run in the act mode, with `over`."""
        q = self.req(hid, **over)
        if script is not None:
            self.script(script, q["uuid"])
        data = json.dumps(q).encode()
        if ssh:
            return self.run(ssh=f"request {hid}", stdin=data, **(env or {})), q
        return self.run("request", str(hid), stdin=data, **(env or {})), q

    def assertion(self, challenge: bytes, *, key=None, key_id=None, origin=ORIGIN, rp_id=RP, **kw) -> dict:
        return sign_assertion(key or self.key, challenge, origin=origin, rp_id=rp_id, key_id=key_id or self.key_id, **kw)

    def send(self, hid, assertion: dict, *, env=None, ssh=False):
        data = json.dumps(assertion).encode()
        if ssh:
            return self.run(ssh=f"approve {hid}", stdin=data, **(env or {}))
        return self.run("approve", str(hid), stdin=data, **(env or {}))

    def approve(self, hid, challenge: bytes, *, env=None, ssh=False, **kw):
        """`approve <hid>` with an assertion over `challenge`, signed by the World's key unless `key` says otherwise."""
        return self.send(hid, self.assertion(challenge, **kw), env=env, ssh=ssh)

    def start(self, hid, folder="app", where="worktree", may="act", budget="0.50", hours="10", sid=None, script=None,
              prompt=b"Fix the README.", path=None, allow=None, model=None, default_branch="main", **env):
        """A run started as Factotum starts one: request, then approve. (the approve's answer, or the request's when it
        was refused, and the session uuid.)"""
        over = {"path": str(path if path is not None else {"app": self.repo, "solo": self.solo}[folder]), "where": where,
                "may": may, "budget": None if budget == "none" else float(budget), "hours": float(hours),
                "prompt": prompt.decode("utf-8"), "model": model, "default_branch": default_branch}
        if sid is not None:
            over["uuid"] = sid
        if allow is not None:
            over["allow"] = allow
        r, q = self.request(hid, script=script, env=env, **over)
        if r.returncode != 0 or not json.loads(r.stdout)["ok"]:
            return r, q["uuid"]
        return self.approve(hid, unb64(json.loads(r.stdout)["challenge"]), env=env), q["uuid"]

    def pending(self, hid) -> dict:
        return json.loads((self.state / "pending" / f"h{hid}" / "request.json").read_text())

    def runs(self) -> list:
        if not self.log.exists():
            return []
        return [json.loads(x) for x in self.log.read_text().splitlines()]

    def run_of(self, sid: str, timeout=10) -> dict:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            for r in self.runs():
                if r["argv"][r["argv"].index("--session-id") + 1] == sid:
                    return r
            time.sleep(0.05)
        raise AssertionError(f"no run for {sid}")

    def status(self, hid) -> dict:
        return self.ok("status", str(hid))

    def ended(self, hid, timeout=20) -> dict:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            s = self.status(hid)
            if s["state"] == "ended":
                return s
            time.sleep(0.1)
        raise AssertionError(f"h{hid} did not end: {s}")

    def exit_json(self, hid) -> dict:
        return json.loads((self.state / str(hid) / "exit.json").read_text())

    def kill_all(self):
        pids = []
        if self.state.exists():
            for d in self.state.iterdir():
                for n in ("run.json", "sup.json"):
                    try:
                        pids.append(json.loads((d / n).read_text())["pid"])
                    except (OSError, ValueError, KeyError):
                        pass
        for p in self.tmp.glob("child*.pid"):
            try:
                pids.append(int(p.read_text()))
            except ValueError:
                pass
        for pid in pids:
            for f in (os.killpg, os.kill):
                try:
                    f(pid, signal.SIGKILL)
                except OSError:
                    pass


@pytest.fixture
def w(tmp_path):
    world = World(tmp_path)
    yield world
    world.kill_all()


def gone(pid: int, timeout=10) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        try:
            st = Path(f"/proc/{pid}/stat").read_text()
            if st[st.rindex(")") + 2] == "Z":
                return True
        except OSError:
            return True
        time.sleep(0.05)
    return False


def refused(r) -> str:
    """Exit 2 with one line on stderr: a malformed command, a bad file, or stdin that is not the expected object."""
    assert r.returncode == 2, (r.returncode, r.stdout, r.stderr)
    assert r.stdout == b""
    err = r.stderr.decode()
    assert err.endswith("\n") and err.count("\n") == 1 and err.startswith("factotum-handoff: refused: "), err
    return err.strip().rsplit(" ", 1)[1]


def why(r, touched=None) -> str:
    """A refusal decided after the command and stdin were well formed: exit 0 and {ok: false, why} (approve's with
    `touched`)."""
    assert r.returncode == 0, (r.returncode, r.stdout, r.stderr)
    out = json.loads(r.stdout)
    assert out["ok"] is False, out
    if touched is not None:
        assert out["touched"] is touched, out
    return out["why"]


def answer(r) -> dict:
    assert r.returncode == 0, (r.returncode, r.stdout, r.stderr)
    out = json.loads(r.stdout)
    assert out["ok"] is True, out
    return out


def challenge(r) -> bytes:
    return unb64(answer(r)["challenge"])


GOOD_V1 = ["start", "7", "app", "worktree", "act", "0.50", "1"]


def test_the_wrapper_refuses_everything_outside_its_six_verbs_and_its_file(w):
    u = uid()
    plain = ["ls", "describe extra", "check ../x", "check APP", "check app", "check app extra", "check", "status 0",
             "status x", "stop 1;ls", "describe; ls", "$(id)", "`id`", "describe && id", "describe|id", "describe > /tmp/x",
             "describe -o", "check --", "check -o", "check -L", "check -t", "check -oProxyCommand=x", "check /etc",
             "check ..", "check a/b", "check a\nb", "describe\n", "describe  ", " describe", "check " + "a" * 300,
             "supervisor 1", "DESCRIBE", "check app\tx", "start", "start 7", "request", "request x", "request 0",
             "request 1 extra", "approve", "approve 1 2", "approve x", "status 1 2", "describe\rid"]
    seen = 0
    for cmd in plain:
        refused(w.run(ssh=cmd))
        toks = cmd.split(" ")
        if all(toks):
            refused(w.run(*toks))
        seen += 1
    # a shell's characters are refused by the first gate, before any token is looked at
    for cmd in ("describe; ls", "$(id)", "`id`", "describe && id", "describe|id", "describe > /tmp/x", "stop 1;ls",
                "check a\nb", "describe\rid", "DESCRIBE", "check app\tx", "describe  ", " describe"):
        assert refused(w.run(ssh=cmd)) == "command", cmd
    # version 1's start is gone, whatever its arguments
    assert refused(w.run(*GOOD_V1, u, stdin=b"Fix the README.")) == "verb"
    assert refused(w.run(ssh=" ".join(GOOD_V1 + [u]), stdin=b"Fix the README.")) == "verb"
    assert refused(w.run("start", stdin=b"{}")) == "verb"
    assert refused(w.run("request", "1", "extra", stdin=json.dumps(w.req(1)).encode())) == "arguments"
    assert refused(w.run(ssh="request 1 extra", stdin=json.dumps(w.req(1)).encode())) == "arguments"
    # an empty command: over SSH (no command after the host) and with no argv at all
    refused(w.run(ssh=""))
    refused(w.run())
    # SSH_ORIGINAL_COMMAND and argv together: never both
    refused(w.run("describe", ssh="describe"))
    # supervise is not a verb a caller can name
    assert refused(w.run(ssh="supervise 1")) == "command"
    assert refused(w.run("supervise", "7", ssh="status 7")) == "command"
    # nothing written in the state folder, no process started, no worktree made
    assert not w.state.exists()
    assert w.runs() == []
    assert not (w.repo / ".claude").exists()
    assert seen == len(plain)


def test_a_malformed_request_assertion_or_check_is_exit_2_and_writes_nothing(w):
    q = w.req(7)
    good = json.dumps(q)
    raw = [b"", b"{", b"[]", b"null", b"\"x\"", b"\xff\xfe", b" " * 450_001,
           good.replace('"hid": 7', '"hid": 7, "hid": 7').encode(),
           good.replace('"budget": 0.5', '"budget": NaN').encode(),
           good.replace('"hours": 10', '"hours": Infinity').encode()]
    for data in raw:
        r = w.run("request", "7", stdin=data)
        assert refused(r) in ("stdin", "too_long"), data[:40]
    assert refused(w.run("request", "7", stdin=b" " * 450_001)) == "too_long"
    bad = [{k: v for k, v in q.items() if k != "prompt"}, dict(q, extra=1), dict(q, hid=8), dict(q, hid=True),
           dict(q, hid="07"), dict(q, hid=7.0), dict(q, path="home/src/app"), dict(q, path=str(w.repo) + "\nx"),
           dict(q, path="/" + "a" * 1024), dict(q, path=None), dict(q, path="/x\x7f"),
           dict(q, where="elsewhere"), dict(q, may="bypass"),
           dict(q, budget=0), dict(q, budget=-1), dict(q, budget="0.5"), dict(q, budget=True), dict(q, budget=10000),
           dict(q, hours=0), dict(q, hours=100), dict(q, hours="1"), dict(q, hours=None), dict(q, uuid=q["uuid"].upper()),
           dict(q, uuid="x"), dict(q, allow="Read"), dict(q, allow=["-x"]), dict(q, allow=["Read"] * 65),
           dict(q, allow=["a" * 201]), dict(q, allow=[""]), dict(q, allow=["Bash(x)\n"]), dict(q, allow=[1]),
           dict(q, model="--bare"), dict(q, model=5), dict(q, default_branch="-x"), dict(q, default_branch="a..b"),
           dict(q, default_branch=None), dict(q, prompt=5), dict(q, prompt=None),
           dict(q, budget=0.004), dict(q, budget=1.005), dict(q, budget=0.001), dict(q, budget=0.009),
           dict(q, hours=0.001), dict(q, hours=1.005), dict(q, hours=-1),
           dict(q, allow=["Bash(x \ud800)"]), dict(q, allow=["Read", "\udfff"])]
    assert 200_000 < W.REQUEST_MAX == 450_000
    for b in bad:
        r = w.run("request", "7", stdin=json.dumps(b).encode())
        assert refused(r) == "stdin", b
        r = w.run(ssh="request 7", stdin=json.dumps(b).encode())
        assert refused(r) == "stdin", b
    a = w.assertion(os.urandom(32))
    bad = [{k: v for k, v in a.items() if k != "signature"}, dict(a, extra="x"), dict(a, id=a["id"] + "="),
           dict(a, signature="!!"), dict(a, signature=""), dict(a, signature="A" * 201), dict(a, id=5),
           dict(a, client_data_json=None), dict(a, authenticator_data="a b")]
    for b in bad:
        assert refused(w.run("approve", "7", stdin=json.dumps(b).encode())) == "stdin", b
    assert refused(w.run("approve", "7", stdin=b"")) == "stdin"
    for b in ({}, {"path": "relative"}, {"path": str(w.repo), "more": 1}, {"path": 5}, []):
        assert refused(w.run("check", stdin=json.dumps(b).encode())) == "stdin", b
    assert not w.state.exists() and w.runs() == []


def test_the_signed_budget_and_hours_are_what_runs(w):
    """A budget or hours of more than two decimals would be signed as one number and passed on as another ("%.2f"):
    refused before anything is written. Two decimals or fewer are taken and run as signed."""
    for over in ({"budget": 0.004}, {"budget": 1.005}, {"budget": 0}, {"hours": 0.001}, {"hours": 0}):
        r, _ = w.request(7, **over)
        assert refused(r) == "stdin", over
    assert not w.state.exists()
    for hid, (budget, hours, cap) in enumerate(((2.5, 2.5, "2.50"), (5, 1, "5.00"), (0.01, 0.01, "0.01")), start=7):
        r, q = w.request(hid, budget=budget, hours=hours, script={"sleep": 0.1})
        s = answer(r)["summary"]
        assert (s["budget"], s["hours"]) == (float(budget), float(hours))
        assert answer(w.approve(hid, challenge(r)))["started"] is True
        argv = w.run_of(q["uuid"])["argv"]
        assert argv[argv.index("--max-budget-usd") + 1] == cap
        assert json.loads((w.state / str(hid) / "job.json").read_text())["hours"] == float(hours)
        w.ended(hid)


def test_a_prompt_of_the_largest_escaped_form_fits(w):
    """65,536 bytes of U+0001 escape to six bytes each in JSON (about 393,000 bytes in all): the request is taken, and
    one byte more of prompt is still too long."""
    r, q = w.request(7, prompt="\x01" * W.PROMPT_MAX)
    assert len(json.dumps(q).encode()) > 393_000
    assert answer(r)["summary"]["prompt_sha256"] == __import__("hashlib").sha256(b"\x01" * W.PROMPT_MAX).hexdigest()
    assert (w.state / "pending" / "h7" / "prompt").read_bytes() == b"\x01" * W.PROMPT_MAX
    r, _ = w.request(8, prompt="\x01" * (W.PROMPT_MAX + 1))
    assert refused(r) == "too_long"


def test_a_store_edited_on_disk_after_the_request_is_never_launched(w):
    """The challenge is worked out again at the approval from the stored nonce and values: a pending request whose stored
    summary was changed (plan made act) is dropped as unknown, with a valid signature over the original."""
    r, q = w.request(7, may="plan", allow=["Bash(rm *)"])
    ch = challenge(r)
    f = w.state / "pending" / "h7" / "request.json"
    rec = json.loads(f.read_text())
    rec["summary"]["may"] = "act"
    f.write_text(json.dumps(rec))
    assert why(w.approve(7, ch), touched=False) == "unknown"
    assert not (w.state / "pending" / "h7").exists() and not (w.state / "7").exists() and w.runs() == []
    r, q = w.request(8)
    ch = challenge(r)
    f = w.state / "pending" / "h8" / "request.json"
    rec = json.loads(f.read_text())
    rec["uuid"] = uid()                                          # the session uuid is signed too
    f.write_text(json.dumps(rec))
    assert why(w.approve(8, ch), touched=False) == "unknown"
    r, q = w.request(9)
    ch = challenge(r)
    f = w.state / "pending" / "h9" / "request.json"
    rec = json.loads(f.read_text())
    rec["nonce"] = b64u(os.urandom(32))
    f.write_text(json.dumps(rec))
    assert why(w.approve(9, ch), touched=False) == "unknown"
    assert w.runs() == [] and not (w.repo / ".claude").exists()


def test_every_folder_of_the_store_is_checked_where_it_is_opened(w):
    r, _ = w.request(7)
    ch = challenge(r)
    pend = w.state / "pending"
    pend.chmod(0o755)
    assert refused(w.approve(7, ch)) == "config"
    assert refused(w.run("status", "7")) == "config"
    assert refused(w.run("stop", "7")) == "config"
    assert refused(w.request(8)[0]) == "config"
    assert stat.S_IMODE(pend.stat().st_mode) == 0o755                     # refused, never tightened
    pend.chmod(0o700)
    (pend / "h7").chmod(0o755)
    assert refused(w.approve(7, ch)) == "config"
    assert refused(w.run("status", "7")) == "config"
    (pend / "h7").chmod(0o700)
    moved = w.tmp / "moved-h7"
    (pend / "h7").rename(moved)
    (pend / "h7").symlink_to(moved)                                       # a link where the request's folder was
    assert refused(w.approve(7, ch)) == "config"
    assert refused(w.run("stop", "7")) == "config"
    assert (moved / "request.json").exists()                              # never followed, never emptied
    (pend / "h7").unlink()
    moved.rename(pend / "h7")
    seen = w.state / "seen"
    seen.mkdir(mode=0o700)
    seen.chmod(0o755)
    assert refused(w.request(9)[0]) == "config"
    seen.chmod(0o700)
    assert answer(w.approve(7, ch))["started"] is True
    w.ended(7)


def test_a_file_with_folders_is_refused(w):
    cfgp = w.home / ".config" / "factotum-handoff" / "config.json"
    c = json.loads(cfgp.read_text())
    for folders in ({}, {"app": {"path": str(w.repo), "remote": "origin.git", "remote_url": str(w.origin)}}):
        cfgp.write_text(json.dumps(dict(c, folders=folders)))
        assert refused(w.run("describe")) == "config"
        assert refused(w.run(ssh="status 7")) == "config"
        r, _ = w.request(7)
        assert refused(r) == "config"
    assert not w.state.exists()


def test_the_wrappers_file_missing_unreadable_or_malformed_is_refused(w):
    cfgp = w.home / ".config" / "factotum-handoff" / "config.json"
    good = json.loads(cfgp.read_text())
    ap = good["approve"]
    key = ap["keys"][0]

    def with_(**kw):
        return json.dumps({**good, **kw})

    def keyed(**kw):
        return with_(approve={**ap, "keys": [{**key, **kw}]})

    off = bytearray(unb64(key["public"]))
    off[-1] ^= 1
    nine = [{"id": b64u(bytes([i]) + b"k"), "public": key["public"], "label": "k"} for i in range(9)]
    cases = ["", "{", "[]", "null", with_(uncaped=True), with_(claude="claude"), with_(detach="nohup"), with_(max_hours=-1),
             with_(git="git"), with_(limits={"most": "everything"}), with_(limits={"where": []}),
             with_(limits={"where": ["elsewhere"]}), with_(limits={"uncapped": "yes"}), with_(limits={"max_budget_usd": 0}),
             with_(limits={"extra": 1}), with_(limits=[]), with_(approve=[]), with_(approve={**ap, "extra": 1}),
             with_(approve={**ap, "rp_id": ""}), with_(approve={**ap, "rp_id": "Factotum.Invalid"}),
             with_(approve={**ap, "rp_id": "factotum.invalid/x"}), with_(approve={k: v for k, v in ap.items() if k != "rp_id"}),
             with_(approve={**ap, "origins": []}), with_(approve={**ap, "origins": ["http://factotum.invalid"]}),
             with_(approve={**ap, "origins": ["https://factotum.invalid/"]}),
             with_(approve={**ap, "origins": ["https://factotum.invalid/x"]}),
             with_(approve={**ap, "origins": [ORIGIN] * 5}), with_(approve={**ap, "origins": [5]}),
             with_(approve={**ap, "origins": ORIGIN}), with_(approve={**ap, "keys": []}), with_(approve={**ap, "keys": nine}),
             with_(approve={**ap, "keys": [key, key]}), keyed(public=b64u(bytes(off))), keyed(public=b64u(unb64(key["public"])[:64])),
             keyed(public=b64u(b"\x00")), keyed(public="!!"), keyed(id=""), keyed(id="!"), keyed(label=""), keyed(label="x" * 41),
             keyed(label="a\nb"), keyed(extra=1), with_(approve={**ap, "wait_s": 3601}), with_(approve={**ap, "wait_s": "600"}),
             with_(approve={**ap, "wait_s": 600.0}), with_(approve={**ap, "wait_s": 0}), with_(approve={**ap, "wait_s": True})]
    for name in ("GIT_DIR", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_COUNT", "SSH_AUTH_SOCK", "SSH_ASKPASS", "ANTHROPIC_API_KEY",
                 "GH_TOKEN", "MY_SECRET", "NPM_TOKEN", "AWS_ACCESS_KEY_ID", "DEPLOY_KEY", "LD_PRELOAD", "LD_LIBRARY_PATH",
                 "LD_AUDIT", "DYLD_INSERT_LIBRARIES", "PYTHONPATH", "PYTHONSTARTUP", "NODE_OPTIONS", "BASH_ENV", "ENV"):
        cases.append(with_(env={name: "x"}))
    for text in cases:
        cfgp.write_text(text)
        assert refused(w.run("describe")) == "config", text
    cfgp.write_text(with_(limits={"_note": "a comment", "most": "edits"},
                          approve={**ap, "_note": "x", "keys": [{**key, "_note": "y"}]}))
    assert w.ok("describe")["limits"]["most"] == "edits"
    cfgp.write_text(json.dumps(good))
    cfgp.chmod(0)
    try:
        if os.access(cfgp, os.R_OK):          # running as root: the mode does not stop a read
            pytest.skip("root reads a file of mode 0")
        assert refused(w.run("describe")) == "config"
    finally:
        cfgp.chmod(0o600)
    cfgp.unlink()
    assert refused(w.run("describe")) == "config"
    assert refused(w.run(ssh="status 7")) == "config"


def test_the_prompt_comes_from_stdin_only_and_is_bounded(w):
    for text, reason in (("x" * 65537, "too_long"), ("é" * 32769, "too_long"), ("a\0b", "not_text"),
                         ("\ud800", "not_text"), ("", "empty"), ("  \n\t ", "empty")):
        r, _ = w.request(7, prompt=text)
        assert refused(r) == reason
    assert not w.state.exists() and w.runs() == []
    prompt = ('PROMPTWORD1 "; rm -rf ~ $(id) `id` | tee /tmp/x && echo PROMPTWORD2 > out\n'
              "line two 'quoted' \\n $HOME *?[] {a,b} ~root\r\nüñï 🙂 PROMPTWORD3\n").encode()
    prompt = prompt + b"y" * (65536 - len(prompt))
    r, sid = w.start(7, prompt=prompt, script={})
    assert answer(r)["started"] is True
    run = w.run_of(sid)
    assert base64.b64decode(run["stdin"]) == prompt
    words = ("PROMPTWORD", "rm -rf", "$(id)", "line two")
    assert not any(any(x in a for x in words) for a in run["argv"])
    d = w.state / "7"
    assert stat.S_IMODE((d / "prompt").stat().st_mode) == 0o600
    assert stat.S_IMODE(d.stat().st_mode) == 0o700 and stat.S_IMODE(w.state.stat().st_mode) == 0o700
    assert (d / "prompt").read_bytes() == prompt
    w.ended(7)


def test_the_environment_of_a_run_is_built_from_scratch(w):
    r, sid = w.start(7, FAKE_SECRET="topsecret", ANTHROPIC_API_KEY="sk-not-this", SSH_AUTH_SOCK="/tmp/agent")
    assert answer(r)["started"] is True
    env = w.run_of(sid)["env"]
    assert "FAKE_SECRET" not in env and "ANTHROPIC_API_KEY" not in env and "SSH_AUTH_SOCK" not in env
    assert env["HOME"] == str(w.home)
    assert "topsecret" not in json.dumps(env)
    w.ended(7)


def test_approve_makes_a_worktree_from_the_local_default_branch_and_returns_at_once(w):
    sid = uid()
    w.script({"sleep": 4}, sid)
    r, _ = w.request(7, uuid=sid)
    ch = challenge(r)
    t0 = time.monotonic()
    r = w.approve(7, ch)
    took = time.monotonic() - t0
    wt = w.repo / ".claude" / "worktrees" / "factotum-h7"
    assert answer(r) == {"ok": True, "started": True, "worktree": str(wt), "branch": "worktree-factotum-h7"}
    assert took < 2.0
    assert sh("git", "branch", "--show-current", cwd=wt) == "worktree-factotum-h7"
    assert "unpushed" in sh("git", "log", "--format=%s", cwd=wt).splitlines()
    run = w.run_of(sid)
    assert run["cwd"] == str(wt)
    assert w.status(7)["state"] == "running"
    assert sh("git", "branch", "--show-current", cwd=w.repo) == "main"
    w.ended(7)


def test_the_command_line_is_the_designs(w):
    def argv_of(hid, **kw):
        r, sid = w.start(hid, **kw)
        assert answer(r)["started"] is True
        a = w.run_of(sid)["argv"]
        w.ended(hid)
        return a, sid

    a, sid = argv_of(7)
    assert a[0] == "-p" and a[a.index("--session-id") + 1] == sid
    assert a[a.index("--permission-mode") + 1] == "auto"
    assert a[a.index("--permission-prompts") + 1] == "none"
    assert a[a.index("--output-format") + 1] == "stream-json" and "--verbose" in a
    i = a.index("--disallowedTools")
    assert a[i + 1:i + 4] == ["Bash(git push *)", "Bash(git -C * push *)", "Bash(git -c * push *)"]
    assert a[a.index("--max-budget-usd") + 1] == "0.50"
    i = a.index("--allowedTools")                        # the allow list is act-level: here, exactly
    assert a[i + 1:i + 3] == ["Bash(npm test *)", "Read"] and a[i + 3].startswith("--")
    assert "--model" not in a

    a, _ = argv_of(8, may="edits", budget="2")
    assert a[a.index("--permission-mode") + 1] == "acceptEdits"
    assert "--allowedTools" not in a and not any("npm" in x for x in a)
    assert a[a.index("--max-budget-usd") + 1] == "2.00"

    a, _ = argv_of(9, may="plan", budget="none")
    assert a[a.index("--permission-mode") + 1] == "plan"
    assert "--max-budget-usd" not in a and "--allowedTools" not in a

    a, _ = argv_of(10, where="branch")
    i = a.index("--disallowedTools")
    rules = a[i + 1:a.index("--max-budget-usd")]
    for g in ("git", "git -C *"):
        for r in (f"Bash({g} push * main)", f"Bash({g} push * main *)", f"Bash({g} push *:main*)",
                  f"Bash({g} push *refs/heads/main*)", f"Bash({g} push *--all*)", f"Bash({g} push *--mirror*)"):
            assert r in rules, r
    assert "Bash(git -c * push *)" in rules and "Bash(git push *)" not in rules and len(rules) == 13
    sh("git", "switch", "-q", "main", cwd=w.repo)

    a, _ = argv_of(11, folder="solo", where="main", may="edits", budget="1")
    assert "--disallowedTools" not in a

    a, _ = argv_of(12, model="claude-sonnet-4-5", allow=[])
    assert a[a.index("--model") + 1] == "claude-sonnet-4-5" and "--allowedTools" not in a

    every = [x for r in w.runs() for x in r["argv"]]
    for never in ("--bare", "--bg", "--resume", "--dangerously-skip-permissions", "--setting-sources", "--worktree",
                  "--continue", "--mcp-config", "--strict-mcp-config", "--add-dir", "--settings"):
        assert never not in every


def test_branch_and_main_follow_the_machines_limits(w):
    r, sid = w.start(8, where="branch", script={"sleep": 3})
    assert answer(r) == {"ok": True, "started": True, "worktree": None, "branch": "factotum/h8"}
    assert sh("git", "branch", "--show-current", cwd=w.repo) == "factotum/h8"
    assert w.run_of(sid)["cwd"] == str(w.repo)
    r, _ = w.start(9, where="branch")
    assert why(r) == "wrong_branch"                          # the checkout is on factotum/h8 now: no base for a branch run
    w.ended(8)
    (w.repo / "README").write_text("changed\n")
    r, _ = w.start(10, where="branch")
    assert why(r) == "dirty"
    sh("git", "checkout", "-q", "--", "README", cwd=w.repo)
    (w.repo / "untracked").write_text("x\n")
    r, _ = w.start(14, where="branch")
    assert why(r) == "dirty"
    os.unlink(w.repo / "untracked")
    w.config(limits={"most": "edits", "where": ["worktree", "branch"], "max_budget_usd": 5.0, "uncapped": True})
    r, _ = w.start(15, where="main")
    assert why(r) == "limits"
    r, _ = w.start(16, may="act")
    assert why(r) == "limits"
    w.config()
    r, sid = w.start(11, folder="solo", where="main", may="edits", script={"sleep": 3})
    assert answer(r) == {"ok": True, "started": True, "worktree": None, "branch": "main"}
    assert w.run_of(sid)["cwd"] == str(w.solo)
    r, _ = w.start(13, folder="solo", where="main", may="edits")
    assert why(r) == "busy"                                  # a second run in that checkout while one works there
    w.ended(11)
    sh("git", "switch", "-q", "-c", "other", cwd=w.solo)
    r, _ = w.start(12, folder="solo", where="main", may="edits")
    assert why(r) == "wrong_branch"
    for hid in (9, 10, 12, 13, 14, 15, 16):
        assert not (w.state / str(hid)).exists() and not (w.state / "pending" / f"h{hid}").exists()


def test_max_running_and_worktrees_side_by_side(w):
    w.config(max_running=2)
    r1, _ = w.start(7, script={"sleep": 4})
    r2, _ = w.start(8, script={"sleep": 4})
    assert answer(r1)["started"] and answer(r2)["started"]
    r3, _ = w.start(9)
    assert why(r3) == "busy"
    w.ended(7)
    r4, _ = w.start(10)
    assert answer(r4)["started"] is True
    w.ended(8)
    w.ended(10)


def test_a_hid_is_started_once(w):
    r, _ = w.start(7, script={"sleep": 2})
    assert answer(r)["started"] is True
    r, _ = w.start(7)
    assert why(r) == "seen"
    w.ended(7)
    r, _ = w.start(7)
    assert why(r) == "seen"
    assert len(w.runs()) == 1


def test_status_reads_the_run_and_its_result(w):
    sid = uid()
    text = "x" * 3990 + "\x1b[31m" + "y" * 1000
    w.script({"events": [{"type": "assistant", "message": {"content": "working"}}], "sleep": 3, "text": text}, sid)
    r, _ = w.start(7, sid=sid, prompt=b"Go.")
    assert answer(r)["started"] is True
    w.run_of(sid)
    end = time.monotonic() + 5
    while True:
        s = w.status(7)
        if s["last_event_at"] or time.monotonic() > end:
            break
        time.sleep(0.05)
    assert s["state"] == "running" and s["alive"] is True and s["last_event_at"] and s["result"] is None
    assert s["ended_by"] is None and s["session_id"] == sid
    s = w.ended(7)
    assert s["ended_by"] == "done" and s["exit_code"] == 0 and s["alive"] is False and s["session_id"] == sid
    res = s["result"]
    assert res["subtype"] == "success" and res["is_error"] is False and res["total_cost_usd"] == 0.0123
    assert res["num_turns"] == 3 and res["permission_denials"] == 1
    assert res["usage"]["output_tokens"] == 40 and res["modelUsage"]["claude-sonnet-4-5"]["costUSD"] == 0.0123
    assert len(res["text"]) == 4000 and "\x1b" not in res["text"]
    assert s["remote_main_moved"] is False and s["default_moved"] is False
    head = sh("git", "rev-parse", "main", cwd=w.origin)
    assert s["default_heads"] == {"before": head, "after": head}
    assert s["worktree"] == str(w.repo / ".claude" / "worktrees" / "factotum-h7") and s["branch"] == "worktree-factotum-h7"
    assert w.status(999) == {"state": "unknown"}
    assert w.ok("stop", "999") == {"state": "unknown"}
    assert refused(w.run("status", "x")) == "arguments"
    assert refused(w.run(ssh="status 7 8")) == "arguments"
    out = w.run("status", "7")
    assert len(out.stdout) < 65536


def test_the_time_limit_interrupts_then_terminates_then_kills_the_group(w):
    pidfile = w.tmp / "child7.pid"
    r, sid = w.start(7, hours="1", script={"ignore_int": True, "ignore_term": True, "child": str(pidfile), "sleep": 120})
    assert answer(r)["started"] is True
    run = w.run_of(sid)
    s = w.ended(7, timeout=20)
    assert s["ended_by"] == "time_limit"
    ex = w.exit_json(7)
    assert ex["signals"] == ["INT", "TERM", "KILL"]
    assert gone(run["pid"]) and gone(int(pidfile.read_text()))
    assert (w.repo / ".claude" / "worktrees" / "factotum-h7" / "WORK").exists()
    assert s["result"] is None

    r, sid = w.start(8, hours="1", script={"sleep": 120})
    assert answer(r)["started"] is True
    run = w.run_of(sid)
    s = w.ended(8, timeout=20)
    assert s["ended_by"] == "time_limit" and w.exit_json(8)["signals"] == ["INT"]
    assert s["result"]["subtype"] == "error_during_execution" and gone(run["pid"])
    assert (w.repo / ".claude" / "worktrees" / "factotum-h8").is_dir()


def test_stop_starts_the_same_ladder(w):
    r, sid = w.start(7, script={"sleep": 120})
    assert answer(r)["started"] is True
    w.run_of(sid)
    assert w.ok("stop", "7") == {"stopping": True}
    s = w.ended(7)
    assert s["ended_by"] == "stop" and w.exit_json(7)["signals"] == ["INT"]
    assert s["result"]["subtype"] == "error_during_execution"
    assert w.ok("stop", "7") == {"state": "ended"}

    pidfile = w.tmp / "child8.pid"
    r, sid = w.start(8, script={"ignore_int": True, "ignore_term": True, "child": str(pidfile), "sleep": 120})
    assert answer(r)["started"] is True
    run = w.run_of(sid)
    assert w.ok(ssh="stop 8") == {"stopping": True}
    s = w.ended(8)
    assert s["ended_by"] == "stop" and w.exit_json(8)["signals"] == ["INT", "TERM", "KILL"]
    assert gone(run["pid"]) and gone(int(pidfile.read_text()))


def test_supervise_runs_only_a_prepared_job_once(w):
    assert refused(w.run("supervise", "5")) == "no_job"
    r, sid = w.start(7, script={"sleep": 3})
    assert answer(r)["started"] is True
    w.run_of(sid)
    assert refused(w.run("supervise", "7")) == "claimed"
    assert len(w.runs()) == 1
    w.ended(7)
    assert refused(w.run("supervise", "7")) == "claimed"
    assert refused(w.run(ssh="supervise 7")) == "command"
    r, _ = w.request(8)
    assert answer(r) and refused(w.run("supervise", "8")) == "no_job"      # a pending request is no job


def test_a_push_to_the_remote_is_detected(w):
    before = sh("git", "rev-parse", "main", cwd=w.origin)
    r, _ = w.start(7, script={"append": {"file": "NOTES", "line": "from the session", "commit": "session work"},
                              "push": ["origin", "HEAD:main"]})
    assert answer(r)["started"] is True
    s = w.ended(7)
    after = sh("git", "rev-parse", "main", cwd=w.origin)
    assert s["remote_main_moved"] is True and s["default_moved"] is True and after != before
    assert s["default_heads"] == {"before": before, "after": after}
    ex = w.exit_json(7)
    assert ex["remote_before"] == before and ex["remote_after"] == after and ex["default_moved"] is True


def test_the_default_branch_is_read_at_the_signed_url_whatever_origin_says(w):
    """A session that rewrites the repository's `origin` to a decoy and pushes the real remote by its path: the wrapper
    reads the remote URL that was signed and kept in the job, never `origin` again, so the move is seen."""
    decoy = w.tmp / "decoy.git"
    sh("git", "clone", "-q", "--bare", str(w.origin), str(decoy))
    before = sh("git", "rev-parse", "main", cwd=w.origin)
    r, _ = w.start(7, script={"append": {"file": "NOTES", "line": "x", "commit": "session work"},
                              "git": [["remote", "set-url", "origin", str(decoy)], ["push", "-q", str(w.origin), "HEAD:main"]]})
    assert answer(r)["started"] is True
    s = w.ended(7)
    assert sh("git", "remote", "get-url", "origin", cwd=w.repo) == str(decoy)          # origin was rewritten mid-run
    assert sh("git", "rev-parse", "main", cwd=decoy) == before                          # the decoy never moved
    assert s["default_moved"] is True and s["default_heads"]["before"] == before
    assert s["default_heads"]["after"] == sh("git", "rev-parse", "main", cwd=w.origin) != before


def test_a_failed_worktree_or_a_folder_not_a_checkout_starts_nothing(w):
    real = shutil.which("git", path="/usr/bin:/bin")
    failing = w.bin / "failing-git"
    failing.write_text(f'#!/bin/sh\ncase "$*" in *"worktree add"*) exit 1 ;; esac\nexec {real} "$@"\n')
    failing.chmod(0o755)
    w.config(git=str(failing))
    r, _ = w.start(7)
    assert why(r, touched=True) == "worktree"                 # the launch had begun: a session may have started
    assert not (w.state / "7").exists() and w.runs() == []
    w.config()
    r, _ = w.start(7)
    assert why(r) == "seen"                                   # the number was given: it is never taken again
    r, _ = w.start(8)
    assert answer(r)["started"] is True
    w.ended(8)
    sh("git", "branch", "worktree-factotum-h9", cwd=w.repo)
    r, _ = w.start(9)
    assert why(r) == "path"                                   # the branch it would make is there: refused before anything
    r, _ = w.start(10, path=w.home / "src")
    assert why(r) == "not_a_checkout"
    r, _ = w.start(11, path=w.home / "nowhere")
    assert why(r) == "missing"
    sh("git", "remote", "remove", "origin", cwd=w.solo)
    r, _ = w.start(12, folder="solo")
    assert why(r) == "remote"
    (w.repo / ".gitignore").write_text("")
    sh("git", "commit", "-q", "-am", "unignore", cwd=w.repo)
    r, _ = w.start(13)
    assert why(r) == "not_ignored"
    assert len(w.runs()) == 1 and not (w.state / "13").exists()


def test_a_symlink_cannot_move_the_worktree_out_of_the_folder(w):
    out = w.tmp / "elsewhere"
    out.mkdir()
    (w.repo / ".claude").symlink_to(out)
    r, _ = w.start(7)
    assert why(r) == "path"
    shutil.rmtree(out)
    os.unlink(w.repo / ".claude")
    (w.repo / ".claude").mkdir()
    (w.repo / ".claude" / "worktrees").symlink_to(w.tmp)
    r, _ = w.start(8)
    assert why(r) == "path"
    assert list(w.tmp.glob("factotum-h*")) == [] and w.runs() == []


def test_request_starts_nothing(w):
    t0 = time.time()
    r, q = w.request(7)
    out = answer(r)
    assert set(out) == {"ok", "challenge", "expires_at", "summary"} and len(unb64(out["challenge"])) == 32
    exp = datetime.strptime(out["expires_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    assert t0 + 570 <= exp <= time.time() + 630                     # wide: this machine's wall clock steps by 12.8 s
    assert out["summary"] == {"path": os.path.realpath(w.repo), "remote_url": str(w.origin), "remote_was": None,
                              "default_branch": "main", "where": "worktree", "may": "act", "budget": 0.5, "hours": 10.0,
                              "allow": ["Bash(npm test *)", "Read"], "model": None,
                              "prompt_sha256": __import__("hashlib").sha256(b"Fix the README.").hexdigest()}
    time.sleep(0.3)
    assert w.runs() == [] and not (w.repo / ".claude").exists() and not (w.state / "7").exists()
    assert sh("git", "branch", "--list", "worktree-factotum-h7", cwd=w.repo) == ""
    assert sh("git", "worktree", "list", "--porcelain", cwd=w.repo).count("worktree ") == 1
    assert w.status(7) == {"state": "pending", "expires_at": out["expires_at"]}
    p = w.state / "pending" / "h7"
    assert stat.S_IMODE(p.stat().st_mode) == 0o700 and stat.S_IMODE((p / "request.json").stat().st_mode) == 0o600
    assert (p / "prompt").read_bytes() == b"Fix the README." and stat.S_IMODE((p / "prompt").stat().st_mode) == 0o600
    r, _ = w.request(8, ssh=True)                                  # over SSH the same
    assert answer(r)["summary"]["path"] == os.path.realpath(w.repo)
    assert w.ok(ssh="status 8")["state"] == "pending" and w.runs() == []


def test_request_resolves_the_real_path_and_signs_it(w, monkeypatch):
    odd = w.make_repo("my app é", "odd-origin.git")
    link = w.tmp / "link-to-app"
    link.symlink_to(w.repo)
    hid = 20
    for path, real in ((str(link), w.repo), (str(w.repo) + "/", w.repo), (str(odd), odd), (str(w.repo / "." / ".." / "app"), w.repo)):
        r, q = w.request(hid, path=path)
        out = answer(r)
        assert out["summary"]["path"] == os.path.realpath(real), path
        rec = w.pending(hid)
        assert W.challenge_of(unb64(rec["nonce"]), dict(out["summary"], hid=str(hid), uuid=q["uuid"])) == unb64(out["challenge"])
        w.ok("stop", str(hid))
        hid += 1
    (w.repo / "sub").mkdir()
    r, _ = w.request(hid, path=str(w.repo / "sub"))
    assert why(r) == "not_a_checkout"
    hid += 1
    r, _ = w.request(hid, path="home/src/app")
    assert refused(r) == "stdin"
    # a folder another user owns: the wrapper loaded in-process, os.stat made to say another uid for that one folder
    m = load_wrapper()
    monkeypatch.setattr(m, "WRAPPER", str(w.wrapper))
    cfg = m.load_config(str(w.home), w.env())
    target = os.path.realpath(w.solo)
    real_stat = os.stat

    def fake_stat(p, *a, **k):
        st = real_stat(p, *a, **k)
        if isinstance(p, (str, os.PathLike)) and os.fspath(p) == target:
            return os.stat_result((st.st_mode, st.st_ino, st.st_dev, st.st_nlink, st.st_uid + 1, st.st_gid, st.st_size,
                                   int(st.st_atime), int(st.st_mtime), int(st.st_ctime)))
        return st

    monkeypatch.setattr(os, "stat", fake_stat)
    assert m.do_check(cfg, w.env(), {"path": str(w.solo)})["why"] == "not_yours"
    q = m.request_of(w.req(40, path=str(w.solo)), "40")
    assert m.do_request(cfg, w.env(), {"hid": "40"}, q) == {"ok": False, "why": "not_yours"}
    monkeypatch.undo()
    assert w.runs() == [] and not (w.state / "pending" / "h40").exists()


def test_request_is_held_to_the_machines_limits(w):
    w.config(limits={"most": "edits", "where": ["worktree"], "max_budget_usd": 2.0, "uncapped": False}, max_hours=3)
    base = dict(may="edits", where="worktree", budget=2.0, hours=3)
    r, _ = w.request(7, **base)
    assert answer(r)["summary"]["budget"] == 2.0
    for hid, over in enumerate(({"may": "act"}, {"where": "branch"}, {"where": "main"}, {"budget": 2.01}, {"budget": None},
                                {"hours": 3.5}), start=8):
        r, _ = w.request(hid, **dict(base, **over))
        assert why(r) == "limits", over
        assert not (w.state / "pending" / f"h{hid}").exists()
    w.config(max_hours=3, limits=None)                             # limits absent: the defaults, act and 10 dollars, no uncapped
    assert w.ok("describe")["limits"] == {"most": "act", "where": ["worktree", "branch", "main"], "max_budget_usd": 10.0,
                                          "uncapped": False, "max_hours": 3.0}
    r, _ = w.request(20, budget=10.0, hours=3)
    assert answer(r)
    r, _ = w.request(21, budget=None, hours=3)
    assert why(r) == "limits"
    assert w.runs() == []


def test_no_approver_no_request(w):
    w.config(approve=None)
    d = w.ok("describe")
    assert d["approvers"] == [] and d["rp_id"] is None and d["version"] == "2"
    assert w.check()["ok"] is True
    r, _ = w.request(7)
    assert why(r) == "no_approver"
    assert not w.state.exists()
    r = w.approve(7, os.urandom(32))
    assert why(r, touched=False) == "unknown"


def test_the_challenge_covers_everything_the_run_uses(w):
    sh("git", "branch", "dev", cwd=w.repo)
    base = dict(path=str(w.repo), default_branch="main", where="worktree", may="act", budget=0.5, hours=1.0,
                uuid="00000000-0000-4000-8000-000000000001", allow=["Read"], model=None, prompt="Fix it.")
    r, _ = w.request(30, **base)
    a0 = answer(r)
    nonce0 = unb64(w.pending(30)["nonce"])
    signed0 = dict(a0["summary"], hid="30", uuid=base["uuid"])
    assert W.challenge_of(nonce0, signed0) == unb64(a0["challenge"])
    variants = {"path": str(w.solo), "default_branch": "dev", "where": "branch", "may": "edits", "budget": 1.0, "hours": 2.0,
                "uuid": "00000000-0000-4000-8000-000000000002", "allow": ["Read", "Bash(make *)"], "model": "claude-x",
                "prompt": "Fix it!"}
    for hid, (k, v) in enumerate(variants.items(), start=31):
        r, _ = w.request(hid, **dict(base, **{k: v}))
        a = answer(r)
        rec = w.pending(hid)
        signed = dict(a["summary"], hid=str(hid), uuid=rec["uuid"])
        assert W.challenge_of(unb64(rec["nonce"]), signed) == unb64(a["challenge"]), k
        assert a["challenge"] != a0["challenge"]
        sk = "prompt_sha256" if k == "prompt" else k
        got = rec["uuid"] if k == "uuid" else a["summary"][sk]
        assert got != signed0[sk], k                                 # the request's value reached what is signed
        assert W.challenge_of(nonce0, dict(signed0, **{sk: got})) != unb64(a0["challenge"]), k
        assert w.ok("stop", str(hid)) == {"stopped": True}
    r, _ = w.request(50, **dict(base, uuid="00000000-0000-4000-8000-000000000050"))
    assert answer(r)["challenge"] != a0["challenge"]                  # the same request again: a fresh nonce


def test_approve_starts_exactly_what_was_requested(w):
    r, q = w.request(7, may="act", budget=1.25, hours=2, allow=["Bash(npm test *)", "Read"], model="claude-sonnet-4-5",
                     prompt="Do exactly this.", script={"sleep": 0.2})
    a = answer(r)
    t0 = time.monotonic()
    r = w.approve(7, unb64(a["challenge"]), ssh=True)
    assert time.monotonic() - t0 < 2.0
    wt = os.path.realpath(w.repo) + "/.claude/worktrees/factotum-h7"
    assert answer(r) == {"ok": True, "started": True, "worktree": wt, "branch": "worktree-factotum-h7"}
    run = w.run_of(q["uuid"])
    argv = run["argv"]
    assert run["cwd"] == wt and base64.b64decode(run["stdin"]) == b"Do exactly this."
    assert argv[argv.index("--permission-mode") + 1] == "auto" and argv[argv.index("--max-budget-usd") + 1] == "1.25"
    i = argv.index("--allowedTools")
    assert argv[i + 1:i + 3] == ["Bash(npm test *)", "Read"] and argv[i + 3].startswith("--")
    assert argv[argv.index("--model") + 1] == "claude-sonnet-4-5"
    job = json.loads((w.state / "7" / "job.json").read_text())
    assert job["remote_url"] == a["summary"]["remote_url"] == str(w.origin) and job["approved_by"] == "Test phone"
    assert job["root"] == os.path.realpath(w.repo) and job["uuid"] == q["uuid"]
    assert w.status(7)["state"] in ("running", "ended")
    w.ended(7)
    assert not (w.state / "pending" / "h7").exists()
    r, q = w.request(8, may="edits", budget=None, hours=1, allow=["Bash(npm test *)"], prompt="Edit only.")
    r = w.approve(8, challenge(r))
    assert answer(r)["started"] is True
    argv = w.run_of(q["uuid"])["argv"]
    assert argv[argv.index("--permission-mode") + 1] == "acceptEdits"
    assert "--allowedTools" not in argv and "--max-budget-usd" not in argv and "--model" not in argv
    w.ended(8)


def test_an_approval_is_single_use(w):
    r, q = w.request(7, script={"sleep": 0.1})
    a = w.assertion(challenge(r))
    assert answer(w.send(7, a))["started"] is True
    assert why(w.send(7, a), touched=False) == "unknown"
    w.ended(7)
    assert why(w.send(7, a), touched=False) == "unknown"
    assert len(w.runs()) == 1


def test_a_bad_signature_changes_nothing_and_the_fifth_drops_the_request(w):
    other = new_key()
    r, q = w.request(7, script={"sleep": 0.1})
    ch = challenge(r)
    bad = [dict(key=other), dict(key=other, key_id=b"nobody"), dict(origin="https://evil.invalid"), dict(flags=0x01)]
    for kw in bad:                                                     # four that do not verify: still pending
        assert why(w.approve(7, ch, **kw), touched=False) == "not_approved", kw
    assert w.status(7)["state"] == "pending" and w.pending(7)["fails"] == 4
    assert w.runs() == [] and not (w.repo / ".claude").exists()
    assert answer(w.approve(7, ch))["started"] is True                 # then a good one starts
    w.ended(7)
    r, q = w.request(8)
    ch = challenge(r)
    for _ in range(4):
        assert why(w.approve(8, ch, key=other), touched=False) == "not_approved"
    assert why(w.approve(8, os.urandom(32)), touched=False) == "not_approved"     # the fifth drops it
    assert w.status(8) == {"state": "unknown"} and not (w.state / "pending" / "h8").exists()
    assert why(w.approve(8, ch), touched=False) == "unknown"
    assert len(w.runs()) == 1 and not (w.state / "8").exists()


def test_a_lapsed_request_cannot_be_approved(w):
    w.config(approve=w.approve_block(wait_s=1))
    r, q = w.request(7)
    ch = challenge(r)
    time.sleep(1.3)
    end = time.monotonic() + 30                                         # a request stamped in a wall-clock step lapses later
    while w.status(7) != {"state": "unknown"} and time.monotonic() < end:
        time.sleep(0.5)
    assert w.status(7) == {"state": "unknown"}
    assert why(w.approve(7, ch), touched=False) == "lapsed"
    assert why(w.approve(7, ch), touched=False) == "unknown"
    assert w.runs() == [] and not (w.repo / ".claude").exists() and not (w.state / "7").exists()
    # a wait under 60 s only on the suite's route: the file's test_route AND the suite's variable
    assert w.ok("describe")["wait_s"] == 1
    assert refused(w.run("describe", FACTOTUM_HANDOFF_TEST_ROUTE="0")) == "config"
    w.config(test_route=False, approve=w.approve_block(wait_s=59))
    assert refused(w.run("describe")) == "config"
    w.config(test_route=False, approve=w.approve_block(wait_s=60))
    assert w.ok("describe")["wait_s"] == 60
    w.config(approve=w.approve_block(wait_s=3600))
    assert w.ok("describe")["wait_s"] == 3600


def test_what_changed_since_the_request_is_refused_untouched(w):
    # the checkout made dirty before a branch run's approval
    r, _ = w.request(7, where="branch")
    ch = challenge(r)
    (w.repo / "README").write_text("changed\n")
    assert why(w.approve(7, ch), touched=False) == "dirty"
    assert sh("git", "branch", "--show-current", cwd=w.repo) == "main" and (w.repo / "README").read_text() == "changed\n"
    assert sh("git", "branch", "--list", "factotum/h7", cwd=w.repo) == ""
    assert why(w.approve(7, ch), touched=False) == "unknown"         # the request was used up by that answer
    sh("git", "checkout", "-q", "--", "README", cwd=w.repo)
    # the origin's URL rewritten after the request
    r, _ = w.request(8)
    ch = challenge(r)
    decoy = w.tmp / "decoy.git"
    sh("git", "clone", "-q", "--bare", str(w.origin), str(decoy))
    sh("git", "remote", "set-url", "origin", str(decoy), cwd=w.repo)
    assert why(w.approve(8, ch), touched=False) == "changed"
    assert not (w.repo / ".claude").exists()
    sh("git", "remote", "set-url", "origin", str(w.origin), cwd=w.repo)
    # the default branch gone
    sh("git", "branch", "dev", cwd=w.repo)
    r, _ = w.request(9, default_branch="dev")
    ch = challenge(r)
    sh("git", "branch", "-D", "dev", cwd=w.repo)
    assert why(w.approve(9, ch), touched=False) == "changed"
    # the slots filled meanwhile
    w.config(max_running=1)
    r, _ = w.request(10)
    ch = challenge(r)
    r, _ = w.start(11, script={"sleep": 4})
    assert answer(r)["started"] is True
    assert why(w.approve(10, ch), touched=False) == "busy"
    assert not (w.repo / ".claude" / "worktrees" / "factotum-h10").exists()
    w.ended(11)
    w.config()
    # the worktree's path taken
    r, _ = w.request(12)
    ch = challenge(r)
    (w.repo / ".claude" / "worktrees" / "factotum-h12").mkdir(parents=True)
    assert why(w.approve(12, ch), touched=False) == "path"
    assert sh("git", "branch", "--list", "worktree-factotum-h12", cwd=w.repo) == ""
    # the repository's config made dangerous
    r, _ = w.request(13)
    ch = challenge(r)
    sh("git", "config", "filter.x.smudge", "touch /tmp/never", cwd=w.repo)
    assert why(w.approve(13, ch), touched=False) == "git_config"
    sh("git", "config", "--unset", "filter.x.smudge", cwd=w.repo)
    assert len(w.runs()) == 1
    for hid in (7, 8, 9, 10, 12, 13):
        assert not (w.state / str(hid)).exists() and not (w.state / "pending" / f"h{hid}").exists()


def test_a_number_is_never_reused(w):
    r, _ = w.request(7)                                                # requested, then stopped
    assert answer(r) and w.ok("stop", "7") == {"stopped": True}
    assert why(w.request(7)[0]) == "seen"
    w.config(approve=w.approve_block(wait_s=1))                        # requested, then lapsed
    r, _ = w.request(8)
    assert answer(r)
    time.sleep(1.3)
    assert why(w.request(8)[0]) == "seen"
    w.config()
    r, _ = w.request(9, budget=99.0)                                   # refused
    assert why(r) == "limits"
    assert why(w.request(9)[0]) == "seen"
    other = new_key()                                                  # its approval refused five times
    r, _ = w.request(10)
    ch = challenge(r)
    for _ in range(5):
        why(w.approve(10, ch, key=other))
    assert why(w.request(10)[0]) == "seen"
    r, _ = w.start(11, script={"sleep": 0.1})                          # run
    assert answer(r)["started"] is True
    w.ended(11)
    assert why(w.request(11)[0]) == "seen"
    assert why(w.request(11, ssh=True)[0]) == "seen"
    assert sorted(os.listdir(w.state / "used")) == ["h10", "h11", "h7", "h8", "h9"]
    assert len(w.runs()) == 1


def test_the_fifth_pending_request_is_busy_and_lapsed_ones_make_room(w):
    for hid in (7, 8, 9, 10):
        assert answer(w.request(hid)[0])
    assert why(w.request(11)[0]) == "busy"
    assert not (w.state / "pending" / "h11").exists()
    f = w.state / "pending" / "h8" / "request.json"
    rec = json.loads(f.read_text())
    rec["expires"] = time.time() - 120                                  # well past: this machine's wall clock steps forward 12.8 s
    f.write_text(json.dumps(rec))
    assert answer(w.request(12)[0])
    assert not (w.state / "pending" / "h8").exists() and w.status(8) == {"state": "unknown"}
    assert sorted(os.listdir(w.state / "pending")) == ["h10", "h12", "h7", "h9"]
    assert w.runs() == []


def test_a_changed_remote_is_said(w):
    r, _ = w.request(6)
    assert answer(r)["summary"]["remote_was"] is None                  # a path never approved: nothing to compare with
    w.ok("stop", "6")
    r, _ = w.start(7, script={"sleep": 0.1})
    assert answer(r)["started"] is True
    w.ended(7)
    r, _ = w.request(8)
    s = answer(r)["summary"]
    assert s["remote_url"] == str(w.origin) and s["remote_was"] is None
    w.ok("stop", "8")
    moved = w.tmp / "moved.git"
    sh("git", "clone", "-q", "--bare", str(w.origin), str(moved))
    sh("git", "remote", "set-url", "origin", str(moved), cwd=w.repo)
    r, _ = w.request(9, script={"sleep": 0.1})
    s = answer(r)["summary"]
    assert s["remote_url"] == str(moved) and s["remote_was"] == str(w.origin)
    assert answer(w.approve(9, challenge(r)))["started"] is True
    w.ended(9)
    r, _ = w.request(10)
    assert answer(r)["summary"]["remote_was"] is None                  # the moved one approved: remembered now
    r, _ = w.request(11, path=str(w.solo))
    assert answer(r)["summary"]["remote_was"] is None                  # each real path has its own memory


def test_stop_drops_a_pending_request(w):
    r, _ = w.request(7)
    ch = challenge(r)
    assert w.ok("stop", "7") == {"stopped": True}
    assert not (w.state / "pending" / "h7").exists() and w.status(7) == {"state": "unknown"}
    assert why(w.approve(7, ch), touched=False) == "unknown"
    assert w.ok(ssh="stop 7") == {"state": "unknown"}
    r, _ = w.request(8)
    assert answer(r) and w.ok(ssh="stop 8") == {"stopped": True}
    assert w.runs() == [] and not (w.repo / ".claude").exists()


def test_check_reads_any_checkout_and_writes_nothing(w):
    real = os.path.realpath(w.repo)
    assert w.check() == {"ok": True, "why": None, "clean": True, "ignored": True, "path": real, "remote_url": str(w.origin),
                         "default_branch": "main", "warn": None}
    link = w.tmp / "link"
    link.symlink_to(w.repo)
    assert w.check(link)["path"] == real
    assert w.ok(ssh="check", stdin=json.dumps({"path": str(w.solo)}).encode())["ok"] is True
    sh("git", "switch", "-q", "-c", "feature", cwd=w.repo)
    assert w.check()["default_branch"] == "feature"                    # origin/HEAD unknown: the branch checked out
    sh("git", "remote", "set-head", "origin", "main", cwd=w.repo)
    assert w.check()["default_branch"] == "main"                       # origin/HEAD known: its branch
    sh("git", "switch", "-q", "main", cwd=w.repo)
    (w.solo / "README").write_text("changed\n")
    out = w.check(w.solo)
    assert out["ok"] is True and out["clean"] is False and out["remote_url"] == str(w.tmp / "solo-origin.git")
    nowhere = w.home / "nowhere"
    assert w.check(nowhere) == {"ok": False, "why": "missing", "clean": None, "ignored": None, "path": None,
                                "remote_url": None, "default_branch": None, "warn": None}
    assert w.check(w.home / "src") == {"ok": False, "why": "not_a_checkout", "clean": None, "ignored": None,
                                       "path": str(w.home / "src"), "remote_url": None, "default_branch": None, "warn": None}
    assert w.check(w.repo / "README")["why"] == "missing"
    sh("git", "config", "filter.x.smudge", "touch /tmp/never", cwd=w.solo)
    assert w.check(w.solo)["why"] == "git_config"
    sh("git", "config", "--unset", "filter.x.smudge", cwd=w.solo)
    sh("git", "remote", "remove", "origin", cwd=w.solo)
    assert w.check(w.solo)["why"] == "remote" and w.check(w.solo)["ignored"] is None
    # not ignored is said, never refused: request decides that for a worktree run
    (w.repo / ".gitignore").write_text("")
    sh("git", "commit", "-q", "-am", "unignore", cwd=w.repo)
    out = w.check()
    assert out["ok"] is True and out["ignored"] is False and out["clean"] is True
    assert not w.state.exists()


def test_describe_reports_the_login_fields_and_never_a_secret(w):
    w.script({"version": "2.1.400 (Claude Code)",
              "auth": {"loggedIn": True, "authMethod": "claude.ai", "loginExpiresAt": "2026-12-24T00:00:00Z",
                       "email": "someone@example.org", "orgName": "Someone's Org", "apiKey": "sk-ant-secret",
                       "subscriptionType": "max"}})
    r = w.run(ssh="describe", FAKE_SECRET="topsecret-value", ANTHROPIC_API_KEY="sk-env-secret")
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["version"] == "2" and out["max_running"] == 8 and out["detach"] == "setsid" and out["warnings"] == []
    assert out["claude"] == {"version": "2.1.400 (Claude Code)", "auth_method": "claude.ai",
                             "login_expires_at": "2026-12-24T00:00:00Z", "logged_in": True}
    assert out["limits"] == {"most": "act", "where": ["worktree", "branch", "main"], "max_budget_usd": 5.0, "uncapped": True,
                             "max_hours": 10.0}
    assert out["approvers"] == [{"id": b64u(w.key_id), "label": "Test phone"}]
    assert out["rp_id"] == RP and out["wait_s"] == 600
    assert set(out) == {"version", "limits", "max_running", "detach", "claude", "approvers", "rp_id", "wait_s", "warnings"}
    text = r.stdout.decode()
    for secret in ("someone@example.org", "Someone", "sk-ant-secret", "topsecret-value", "sk-env-secret", str(w.home),
                   str(w.repo), "max\"", b64u(public_of(w.key)), ORIGIN):
        assert secret not in text
    w.script({"auth": {"loggedIn": False}})
    assert w.ok("describe")["claude"]["logged_in"] is False
    w.script({"auth": {"loggedIn": True, "authMethod": "claude.ai", "loginExpiresAt": 1798070400000}})
    assert w.ok("describe")["claude"]["login_expires_at"] == "2026-12-24T00:00:00Z"
    w.script({"auth": {"loggedIn": True, "authMethod": "x; rm", "loginExpiresAt": "soon"}})
    c = w.ok("describe")["claude"]
    assert c["auth_method"] is None and c["login_expires_at"] is None and c["logged_in"] is True


def test_the_wrapper_imports_only_the_standard_library():
    tree = ast.parse(WRAPPER.read_text())
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0
            names.add(node.module.split(".")[0])
    assert names and names <= set(sys.stdlib_module_names) | {"__future__"}, names
    assert "factotum" not in names and "cryptography" not in names
    src = WRAPPER.read_text()
    for never in ("shell=True", "os.system", "os.popen", "eval(", "exec(", "import pty", "os.exec"):
        assert never not in src


def test_the_example_file_is_one_the_wrapper_accepts_and_holds_only_placeholders(w):
    ex = ROOT / "tools" / "factotum-handoff.example.json"
    text = ex.read_text()
    here = text.replace("/home/YOUR_USER/.local/bin/claude", str(w.claude))
    # as shipped its passkey is a placeholder, and the file is refused until a real one is pasted
    w.write_config(None, here)
    assert refused(w.run("describe")) == "config"
    key = new_key()
    w.write_config(None, here.replace("YOUR_CREDENTIAL_ID", b64u(b"credential")).replace("YOUR_PUBLIC_KEY", b64u(public_of(key))))
    r = w.run("describe")
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    rp = json.loads(text)["approve"]["rp_id"]
    assert rp.endswith(".example.com") and json.loads(text)["approve"]["origins"] == ["https://" + rp]
    assert out["detach"] == "systemd" and out["warnings"] == [] and out["rp_id"] == rp
    assert out["limits"] == {"most": "act", "where": ["worktree", "branch", "main"], "max_budget_usd": 10.0, "uncapped": False,
                             "max_hours": 4.0}
    assert out["approvers"] == [{"id": b64u(b"credential"), "label": "Phone"}] and out["wait_s"] == 600
    assert set(re.findall(r"/home/([^/\"]+)", text)) == {"YOUR_USER"}
    assert '"folders"' not in text
    assert '"test_route"' not in text                                  # the suite's route is never in the owner's file


def plant(w, repo: Path) -> Path:
    """A repository config that would run a program from the wrapper's own git: an fsmonitor hook and a hooks folder
    whose post-checkout hook both touch a marker."""
    marker = w.tmp / "marker"
    hooks = w.tmp / "planted-hooks"
    hooks.mkdir(exist_ok=True)
    script = f"#!/bin/sh\ntouch {marker}\n"
    for name in ("post-checkout", "reference-transaction", "post-index-change"):
        (hooks / name).write_text(script)
        (hooks / name).chmod(0o755)
    fsm = w.tmp / "fsmonitor.sh"
    fsm.write_text(script)
    fsm.chmod(0o755)
    sh("git", "config", "core.fsmonitor", str(fsm), cwd=repo)
    sh("git", "config", "core.hooksPath", str(hooks), cwd=repo)
    sh("git", "config", "core.sshCommand", f"sh -c 'touch {marker}'", cwd=repo)
    sh("git", "config", "credential.helper", f"!touch {marker}", cwd=repo)
    return marker


def test_the_wrappers_own_git_runs_no_program_the_repository_names(w):
    marker = plant(w, w.repo)
    assert w.check()["ok"] is True
    r, _ = w.start(7)
    assert answer(r)["started"] is True
    w.ended(7)
    assert w.status(7)["default_moved"] is False
    r, _ = w.start(8, where="branch")
    assert answer(r)["started"] is True
    w.ended(8)
    assert not marker.exists()


def test_a_repository_naming_a_program_the_overrides_cannot_reach_is_refused(w):
    hid = 7
    for key, value in (("filter.x.smudge", "touch /tmp/never"), ("diff.x.textconv", "cat"), ("merge.x.driver", "true"),
                       ("include.path", "/dev/null"), ("includeIf.onbranch:worktree-*.path", "/dev/null"),
                       ("core.worktree", "/tmp"), ("url./tmp/.insteadOf", "x"), ("core.bare", "true"),
                       ("uploadpack.packObjectsHook", "touch /tmp/never"), ("protocol.allow", "always"),
                       ("remote.origin.uploadpack", "touch /tmp/never"), ("core.gitProxy", "touch /tmp/never"),
                       ("hook.post-checkout.command", "touch /tmp/never"), ("diff.external", "touch /tmp/never")):
        sh("git", "config", key, value, cwd=w.repo)
        assert w.check()["why"] == "git_config", key
        r, _ = w.start(hid)
        assert why(r) == "git_config", key
        hid += 1
        sh("git", "config", "--unset", key, cwd=w.repo)
    assert w.check()["ok"] is True and w.runs() == []
    # the worktree scope is read too
    sh("git", "config", "extensions.worktreeConfig", "true", cwd=w.repo)
    sh("git", "config", "--worktree", "filter.x.smudge", "touch /tmp/never", cwd=w.repo)
    assert w.check()["why"] == "git_config"
    sh("git", "config", "--worktree", "--unset", "filter.x.smudge", cwd=w.repo)
    # a config git cannot list counts as dangerous
    real = shutil.which("git", path="/usr/bin:/bin")
    stub = w.bin / "listless-git"
    stub.write_text(f'#!/bin/sh\ncase "$*" in *"config --list"*) exit 1 ;; esac\nexec {real} "$@"\n')
    stub.chmod(0o755)
    w.config(git=str(stub))
    assert w.check()["why"] == "git_config"


def test_every_git_the_wrapper_runs_goes_through_its_one_helper():
    src = WRAPPER.read_text()
    assert len(re.findall(r'cfg\["git"\]', src)) == 3              # read, checked absolute, and used once: in git_cmd
    assert src.count('[cfg["git"], "-C", where, *GIT_SAFE, *args]') == 1
    assert not re.search(r'\[\s*"git"\s*,', src) and not re.search(r"\[\s*'git'\s*,", src)
    assert "run_bounded(git_cmd(" in src and src.count("git_cmd(") == 2   # its definition and its one caller, `git`
    # every git call that changes state checks the config again first: worktree add and switch go through git_write
    for line in src.splitlines():
        if re.search(r'git(_write)?\(cfg, env, root, "(worktree|switch|commit|push|checkout|reset|branch|config", "--(add|unset))', line):
            assert "git_write(" in line, line
    assert 'git(cfg, env, root, "status", "--porcelain", "--ignore-submodules=all")' in src
    for key in ("core.fsmonitor=false", "core.hooksPath=/dev/null", "credential.helper=", "protocol.ext.allow=never",
                "protocol.file.allow=user", "core.askPass=", "submodule.recurse=false", "diff.ignoreSubmodules=all",
                "status.submoduleSummary=false", "fetch.recurseSubmodules=false"):
        assert key in src
    assert '"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_TERMINAL_PROMPT": "0"' in src
    assert '"origin"' not in src.split("def ls_remote", 1)[1].split("\ndef ", 1)[0]
    status = src.split("def do_status", 1)[1].split("\ndef ", 1)[0]
    assert "git(" not in status and "git_cmd" not in status and "run_bounded" not in status


def test_a_submodules_own_config_is_never_reached(w):
    """A submodule whose own config names a clean filter and whose file is stat-dirty: a git status that recursed into it
    would run the filter. The wrapper's git never recurses, and never initialises a submodule in a worktree."""
    marker = w.tmp / "submarker"
    sub_origin = w.tmp / "sub-src"
    sub_origin.mkdir()
    sh("git", "init", "-q", "-b", "main", cwd=sub_origin)
    sh("git", "config", "user.name", "T", cwd=sub_origin)
    sh("git", "config", "user.email", "t@invalid", cwd=sub_origin)
    (sub_origin / ".gitattributes").write_text("* filter=x\n")
    (sub_origin / "f.txt").write_text("hello\n")
    sh("git", "add", ".", cwd=sub_origin)
    sh("git", "commit", "-q", "-m", "sub", cwd=sub_origin)
    sh("git", "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(sub_origin), "sub", cwd=w.repo)
    sh("git", "commit", "-q", "-m", "add sub", cwd=w.repo)
    subgit = w.repo / ".git" / "modules" / "sub"
    script = w.tmp / "subfilter.sh"
    script.write_text(f"#!/bin/sh\ntouch {marker}\ncat\n")
    script.chmod(0o755)
    sh("git", "config", "--file", str(subgit / "config"), "filter.x.clean", str(script))
    sh("git", "config", "--file", str(subgit / "config"), "core.fsmonitor", str(script))
    os.utime(w.repo / "sub" / "f.txt", (1, 1))                           # stat-dirty: a recursing status would re-read it
    assert w.check()["ok"] is True
    r, _ = w.start(7)
    assert answer(r)["started"] is True
    w.ended(7)
    r, _ = w.start(8, where="branch")
    assert answer(r)["started"] is True
    w.ended(8)
    assert not marker.exists()
    assert list((w.repo / ".claude" / "worktrees" / "factotum-h7" / "sub").iterdir()) == []   # not initialised


def test_a_key_planted_after_the_first_check_refuses_the_write(w):
    """A git that plants a filter in the repository's config right after the read-only checks (as a session still running
    elsewhere could): the check git_write makes just before `worktree add` refuses, nothing is touched, nothing starts."""
    real = shutil.which("git", path="/usr/bin:/bin")
    racer = w.bin / "racing-git"
    racer.write_text(f'#!/bin/sh\ncase "$*" in *check-ignore*) {real} -C {w.repo} config filter.y.smudge "touch {w.tmp}/race" ;; esac\n'
                     f'exec {real} "$@"\n')
    racer.chmod(0o755)
    w.config(git=str(racer))
    r, _ = w.request(7)
    ch = challenge(r)                                                  # check-ignore is its last git: planted after its check
    assert why(w.request(8)[0]) == "git_config"                        # and seen by the next one
    sh("git", "config", "--unset", "filter.y.smudge", cwd=w.repo)
    assert why(w.approve(7, ch), touched=False) == "git_config"        # the second look's check-ignore plants it again
    assert not (w.repo / ".claude" / "worktrees" / "factotum-h7").exists() and w.runs() == [] and not (w.state / "7").exists()
    assert sh("git", "branch", "--list", "worktree-factotum-h7", cwd=w.repo) == ""


# --- fix round 1 (the attack review) ------------------------------------------------------------------------------------

def test_a_file_a_folder_or_a_program_others_can_write_is_refused(w):
    cfgp = w.home / ".config" / "factotum-handoff" / "config.json"
    assert w.ok("describe")
    for mode in (0o644, 0o640, 0o660, 0o604, 0o666):
        cfgp.chmod(mode)
        assert refused(w.run("describe")) == "config", oct(mode)
    cfgp.chmod(0o600)
    for mode in (0o770, 0o757, 0o777):
        cfgp.parent.chmod(mode)
        assert refused(w.run("describe")) == "config", oct(mode)
    cfgp.parent.chmod(0o755)
    assert w.ok("describe")
    cfgp.parent.chmod(0o700)
    for target, mode in ((w.wrapper, 0o775), (w.wrapper, 0o757), (w.wrapper.parent, 0o777), (w.claude, 0o775),
                         (w.bin, 0o777)):
        old = stat.S_IMODE(target.stat().st_mode)
        target.chmod(mode)
        assert refused(w.run("describe")) == "config", (target, oct(mode))
        assert refused(w.run(ssh="status 7")) == "config"
        target.chmod(old)
    # claude named through a link into a folder others can write
    loose = w.tmp / "loose"
    loose.mkdir()
    shutil.copyfile(w.claude, loose / "claude")
    (loose / "claude").chmod(0o755)
    loose.chmod(0o777)
    (w.bin / "claude-link").symlink_to(loose / "claude")
    w.config(claude=str(w.bin / "claude-link"))
    assert refused(w.run("describe")) == "config"
    w.config(claude=str(w.tmp / "no-such-claude"))
    assert refused(w.run("describe")) == "config"
    w.config(git=str(w.tmp / "no-such-git"))
    assert refused(w.run("describe")) == "config"
    # a config file that is a link
    w.config()
    real = w.tmp / "real-config.json"
    real.write_text(cfgp.read_text())
    real.chmod(0o600)
    cfgp.unlink()
    cfgp.symlink_to(real)
    assert refused(w.run("describe")) == "config"
    cfgp.unlink()
    w.config()
    # a state folder others can read or write: refused, and left as it was, never tightened
    pre = w.tmp / "shared-state"
    pre.mkdir()
    for mode in (0o777, 0o750, 0o705):
        pre.chmod(mode)
        w.config(state_dir=str(pre))
        r, _ = w.start(7)
        assert refused(r) == "config"
        assert stat.S_IMODE(pre.stat().st_mode) == mode and list(pre.iterdir()) == []
    pre.chmod(0o700)
    r, _ = w.start(7)
    assert answer(r)["started"] is True
    w.state = pre
    w.ended(7)
    assert w.runs() and len(w.runs()) == 1
    # a folder of the store that is not a private folder of this user's
    os.chmod(pre / "pending", 0o755)
    assert refused(w.request(8)[0]) == "config"
    assert stat.S_IMODE((pre / "pending").stat().st_mode) == 0o755


def test_every_run_starts_from_the_local_default_branch(w):
    """A branch run leaves the checkout on factotum/h<N>: no later run may start from it (the review's POISON case)."""
    r, _ = w.start(8, where="branch", script={"append": {"file": "POISON", "line": "x", "commit": "poison"}})
    assert answer(r)["started"] is True
    w.ended(8)
    assert sh("git", "branch", "--show-current", cwd=w.repo) == "factotum/h8"
    r, _ = w.start(9)
    wt = Path(answer(r)["worktree"])
    log = sh("git", "log", "--format=%s", cwd=wt).splitlines()
    assert not (wt / "POISON").exists() and "poison" not in log and "unpushed" in log
    w.ended(9)
    r, _ = w.start(10, where="branch")
    assert why(r) == "wrong_branch"
    sh("git", "switch", "-q", "main", cwd=w.repo)
    r, _ = w.start(14, where="branch", script={"sleep": 0.1})
    assert answer(r)["started"] is True
    assert not (w.repo / "POISON").exists() and "poison" not in sh("git", "log", "--format=%s", "factotum/h14", cwd=w.repo)
    w.ended(14)
    # the owner left his checkout on a feature branch: worktree runs still start from main, branch runs wait
    sh("git", "switch", "-q", "-c", "feature", "main", cwd=w.repo)
    (w.repo / "FEATURE").write_text("f\n")
    sh("git", "add", "FEATURE", cwd=w.repo)
    sh("git", "commit", "-q", "-m", "feature", cwd=w.repo)
    r, _ = w.start(11)
    assert not (Path(answer(r)["worktree"]) / "FEATURE").exists()
    w.ended(11)
    r, _ = w.start(12, where="branch")
    assert why(r) == "wrong_branch"
    # no such default branch: nothing to start from
    r, _ = w.start(13, default_branch="trunk")
    assert why(r) == "no_default_branch"


def test_a_session_that_outlives_its_supervisor_still_counts(w):
    r, sid = w.start(7, script={"sleep": 30}, hours="1")
    assert answer(r)["started"] is True
    run = w.run_of(sid)
    sup = json.loads((w.state / "7" / "sup.json").read_text())["pid"]
    os.kill(sup, signal.SIGKILL)
    assert gone(sup)
    time.sleep(2.5)                                           # past the 1 s limit and both graces: nobody ran the ladder
    s = w.status(7)
    assert s["state"] == "running" and s["alive"] is True and s["supervisor"] == "gone" and s["ended_by"] is None
    w.config(max_running=1)
    r2, _ = w.start(9)
    assert why(r2) == "busy"                                  # its slot is still taken
    assert w.ok("stop", "7") == {"stopping": True, "supervisor": "gone"}
    assert gone(run["pid"])
    s = w.ended(7)
    assert s["alive"] is False and s["ended_by"] == "gone"
    r2, _ = w.start(10, script={"sleep": 0.1})
    assert answer(r2)["started"] is True
    w.ended(10)


def test_a_forged_exit_is_not_believed_while_the_session_lives(w):
    r, sid = w.start(7, script={"sleep": 3})
    assert answer(r)["started"] is True
    w.run_of(sid)
    (w.state / "7" / "exit.json").write_text(json.dumps({"ended_by": "done", "exit_code": 0, "default_moved": False}))
    s = w.status(7)
    assert s["state"] == "running" and s["alive"] is True
    assert w.ended(7)["ended_by"] == "done"


def test_the_systemd_route_bounds_the_unit_and_setsid_is_the_suites_only(w):
    sysbin = w.tmp / "sysbin"
    sysbin.mkdir()
    sysbin.chmod(0o755)
    record = w.tmp / "systemd-run.args"
    fake = sysbin / "systemd-run"
    fake.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > {record}\n'
                    'while [ "$#" -gt 0 ] && [ "$1" != "--" ]; do shift; done\nshift\n'
                    '/usr/bin/setsid "$@" </dev/null >/dev/null 2>&1 &\nexit 0\n')
    fake.chmod(0o755)
    w.config(detach="systemd", systemd_run=str(fake), test_route=False)
    r, _ = w.start(7, hours="2", script={"sleep": 0.2})
    assert answer(r)["started"] is True
    args = record.read_text().splitlines()
    i = args.index("--")
    assert args[:i] == ["--user", "--collect", "--quiet", "--unit", "factotum-handoff-h7", "-p", "RuntimeMaxSec=129",
                        "-p", "KillMode=control-group"]                # 2 h of 1 s, graces 1 + 1, the kill 5, two reads 60, 60
    assert args[i + 2:] == ["-I", str(w.wrapper), "supervise", "7"]
    w.ended(7)
    # the setsid route: only with the file's test_route AND the suite's variable
    w.config(test_route=False)
    r, _ = w.start(8)
    assert why(r) == "detach"
    w.config()
    r, _ = w.start(9, FACTOTUM_HANDOFF_TEST_ROUTE="0")
    assert why(r) == "detach"
    # a request made on the suite's route and approved without it: refused before anything is touched
    r, _ = w.request(10)
    assert why(w.approve(10, challenge(r), env={"FACTOTUM_HANDOFF_TEST_ROUTE": "0"}), touched=False) == "detach"
    # systemd-run failing: the launch had begun
    failing = sysbin / "systemd-run-fails"
    failing.write_text("#!/bin/sh\nexit 1\n")
    failing.chmod(0o755)
    w.config(detach="systemd", systemd_run=str(failing), test_route=False)
    r, _ = w.start(11)
    assert why(r, touched=True) == "detach"
    assert not (w.state / "11").exists()
    w.config(detach="systemd", systemd_run=str(w.tmp / "no-systemd-run"))
    assert refused(w.run("describe")) == "config"
    assert not (w.state / "8").exists() and len(w.runs()) == 1


def test_a_long_final_message_keeps_its_cost(w):
    r, _ = w.start(7, script={"text": "B" * 5_000_000})
    assert answer(r)["started"] is True
    s = w.ended(7, timeout=40)
    assert s["result"]["total_cost_usd"] == 0.0123 and len(s["result"]["text"]) == 4000 and s["result"]["text_cut"] is False
    r, _ = w.start(8, script={"text": "C" * 9_000_000})
    assert answer(r)["started"] is True
    s = w.ended(8, timeout=60)
    res = s["result"]
    assert res["total_cost_usd"] == 0.0123 and res["num_turns"] == 3 and res["text_cut"] is True and res["text"] == ""
    assert len(w.run("status", "8").stdout) < 65536


def test_what_a_session_leaves_in_its_group_is_ended_with_it(w):
    pidfile = w.tmp / "child7.pid"
    r, sid = w.start(7, script={"child": str(pidfile)})
    assert answer(r)["started"] is True
    s = w.ended(7)
    assert s["ended_by"] == "done" and w.exit_json(7)["signals"] == ["TERM", "KILL"]
    assert gone(int(pidfile.read_text()))


def test_the_supervisor_has_a_session_of_its_own_and_every_file_is_private(w):
    r, sid = w.start(7, script={"sleep": 2})
    assert answer(r)["started"] is True
    w.run_of(sid)
    sup = json.loads((w.state / "7" / "sup.json").read_text())["pid"]
    assert os.getsid(sup) == sup and os.getsid(sup) != os.getsid(0)
    w.ended(7)
    assert answer(w.request(8)[0])                                       # a pending request's files too
    loose = []
    for root, dirs, files in os.walk(w.state):
        for n in dirs + files:
            m = stat.S_IMODE(os.lstat(os.path.join(root, n)).st_mode)
            if m & 0o077:
                loose.append((n, oct(m)))
    assert loose == [] and not stat.S_IMODE(w.state.stat().st_mode) & 0o077
    assert {"events.jsonl", "stderr.log", "exit.json", "run.json", "sup.json", "prompt", "job.json"} <= set(os.listdir(w.state / "7"))
    assert {"pending", "used", "seen"} <= set(os.listdir(w.state))


def test_the_state_lock_lets_one_approval_through_at_a_time(w):
    real = shutil.which("git", path="/usr/bin:/bin")
    slow = w.bin / "slow-git"
    slow.write_text(f'#!/bin/sh\ncase "$*" in *"worktree add"*) sleep 1 ;; esac\nexec {real} "$@"\n')
    slow.chmod(0o755)
    w.config(git=str(slow), max_running=1)
    found = {}
    for hid in (7, 8):
        sid = f"00000000-0000-4000-8000-00000000000{hid}"
        w.script({"sleep": 4}, sid)
        r, _ = w.request(hid, uuid=sid)
        found[hid] = w.assertion(challenge(r))
    procs = [subprocess.Popen([PY, "-I", str(w.wrapper), "approve", str(hid)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env=w.env()) for hid in (7, 8)]
    for p, hid in zip(procs, (7, 8)):                            # both assertions in at once, so the two approvals overlap
        p.stdin.write(json.dumps(found[hid]).encode())
        p.stdin.close()
    outs = [(p.stdout.read(), p.stderr.read()) for p in procs]
    for p in procs:
        p.wait(timeout=60)
    assert [p.returncode for p in procs] == [0, 0], outs
    got = sorted((json.loads(o) for o, _ in outs), key=lambda x: x["ok"])
    assert got[0] == {"ok": False, "why": "busy", "touched": False} and got[1]["started"] is True, got


def test_alive_tells_a_reused_pid_by_its_start_time(w):
    d = w.state / "77"
    d.mkdir(parents=True)
    for p in (w.state, w.state.parent, d):
        p.chmod(0o700)
    (d / "job.json").write_text(json.dumps({"hid": "77"}))
    other = subprocess.Popen(["/bin/sleep", "30"])
    try:
        (d / "sup.json").write_text(json.dumps({"pid": other.pid, "ticks": 1, "boot": boot()}))   # a live pid, another start time
        s = w.status(77)
        assert s["state"] == "ended" and s["ended_by"] == "gone" and s["supervisor"] == "gone"
    finally:
        other.kill()
        other.wait()
        (d / "sup.json").unlink()


# --- fix round 2 (the re-check): identity, not just a number ------------------------------------------------------------

def boot() -> str:
    return Path("/proc/sys/kernel/random/boot_id").read_text().strip()


def ticks(pid: int) -> int:
    data = Path(f"/proc/{pid}/stat").read_bytes()
    return int(data[data.rindex(b")") + 2:].split()[19])


def unrelated_group():
    """A live process group of the owner's that has nothing to do with any run: the test's own, a leader and a member."""
    p = subprocess.Popen(["/bin/sh", "-c", "/bin/sleep 60 & exec /bin/sleep 60"], start_new_session=True)
    end = time.monotonic() + 5
    while time.monotonic() < end and not member_of(p.pid):
        time.sleep(0.02)
    return p


def member_of(pgid: int) -> bool:
    """Whether a process other than the leader is in that group."""
    for n in os.listdir("/proc"):
        if n.isdigit() and int(n) != pgid:
            try:
                data = Path(f"/proc/{n}/stat").read_bytes()
            except OSError:
                continue
            if int(data[data.rindex(b")") + 2:].split()[2]) == pgid:
                return True
    return False


def end_group(p) -> None:
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except OSError:
        pass
    p.wait()


def test_a_reused_pid_is_not_the_run_and_is_never_killed(w):
    r, _ = w.start(7, script={"sleep": 0.1})
    assert answer(r)["started"] is True
    w.ended(7)
    other = unrelated_group()
    try:
        d = w.state / "7"
        run = json.loads((d / "run.json").read_text())
        run["pid"] = other.pid                                  # the recorded pid now names someone else's group
        (d / "run.json").write_text(json.dumps(run))
        s = w.status(7)
        assert s["state"] == "ended" and s["alive"] is False
        w.config(max_running=1)
        r, _ = w.start(8, script={"sleep": 0.1})
        assert answer(r)["started"] is True                     # its slot is free
        w.ended(8)
        assert w.ok("stop", "7") == {"state": "ended"}
        (d / "exit.json").unlink()                              # and with no exit.json: a crash, the supervisor gone
        sup = json.loads((d / "sup.json").read_text())
        sup["pid"] = other.pid
        (d / "sup.json").write_text(json.dumps(sup))
        assert w.status(7)["state"] == "ended"
        assert w.ok("stop", "7") == {"state": "ended"}
        time.sleep(0.2)
        assert other.poll() is None and member_of(other.pid)    # leader and member alive: nothing signalled that group
    finally:
        end_group(other)


def test_a_run_recorded_in_another_boot_has_ended(w):
    r, _ = w.start(7, script={"sleep": 0.1})
    assert answer(r)["started"] is True
    w.ended(7)
    other = unrelated_group()
    try:
        d = w.state / "7"
        (d / "exit.json").unlink()
        for name in ("run.json", "sup.json"):
            rec = json.loads((d / name).read_text())
            rec.update(pid=other.pid, ticks=ticks(other.pid), boot="00000000-0000-4000-8000-000000000000")
            (d / name).write_text(json.dumps(rec))
        s = w.status(7)
        assert s["state"] == "ended" and s["ended_by"] == "reboot" and s["alive"] is False
        assert w.ok("stop", "7") == {"state": "ended"}
        assert other.poll() is None
    finally:
        end_group(other)


def test_a_run_whose_identity_cannot_be_known_holds_its_slot_and_is_never_killed(w):
    r, _ = w.start(7, script={"sleep": 0.1})
    assert answer(r)["started"] is True
    w.ended(7)
    other = unrelated_group()
    try:
        d = w.state / "7"
        (d / "exit.json").unlink()
        (d / "run.json").write_text(json.dumps({"pid": other.pid, "ticks": ticks(other.pid)}))   # written with no boot id
        s = w.status(7)
        assert s["state"] == "unknown" and s["why"] == "identity" and s["alive"] is None
        w.config(max_running=1)
        r, _ = w.start(8)
        assert why(r) == "busy"                                 # fail closed for starting more
        assert w.ok("stop", "7") == {"stopping": False, "why": "identity"}
        time.sleep(0.2)
        assert other.poll() is None
    finally:
        end_group(other)


def test_a_live_run_of_this_boot_is_running_and_stopped(w):
    r, sid = w.start(7, script={"sleep": 30})
    assert answer(r)["started"] is True
    run = w.run_of(sid)
    rec = json.loads((w.state / "7" / "run.json").read_text())
    assert rec["boot"] == boot() and rec["ticks"] == ticks(rec["pid"]) and rec["unit"] is None
    sup = json.loads((w.state / "7" / "sup.json").read_text())
    assert sup["boot"] == boot() and sup["ticks"] == ticks(sup["pid"])
    s = w.status(7)
    assert s["state"] == "running" and s["alive"] is True
    os.kill(sup["pid"], signal.SIGKILL)                         # the supervisor gone: the orphan path, identity holds
    assert gone(sup["pid"])
    assert w.ok("stop", "7") == {"stopping": True, "supervisor": "gone"}
    assert gone(run["pid"])
    assert w.ended(7)["ended_by"] == "gone"


def test_a_process_name_with_parentheses_and_spaces_is_read_right(w):
    """The session's leader is a shell script named so that its /proc stat line holds ") (" and spaces: fields are read
    after the LAST ")", so its start time matches and the run is seen as running."""
    odd = w.bin / "cl) (x y"
    odd.write_text(f'#!/bin/sh\n{PY} -I {FAKE} --fake-scripts {w.scripts} "$@"\n')
    odd.chmod(0o755)
    w.config(claude=str(odd))
    r, sid = w.start(7, script={"sleep": 4})
    assert answer(r)["started"] is True
    w.run_of(sid)
    rec = json.loads((w.state / "7" / "run.json").read_text())
    assert ") (" in Path(f"/proc/{rec['pid']}/stat").read_text()
    s = w.status(7)
    assert s["state"] == "running" and s["alive"] is True
    w.ended(7)


def test_under_systemd_an_orphan_is_stopped_through_its_unit(w):
    sysbin = w.tmp / "sysbin"
    sysbin.mkdir()
    sysbin.chmod(0o755)
    record = w.tmp / "systemctl.args"
    run_fake = sysbin / "systemd-run"
    run_fake.write_text('#!/bin/sh\nwhile [ "$#" -gt 0 ] && [ "$1" != "--" ]; do shift; done\nshift\n'
                        '/usr/bin/setsid "$@" </dev/null >/dev/null 2>&1 &\nexit 0\n')
    ctl_fake = sysbin / "systemctl"
    ctl_fake.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > {record}\nexit 0\n')
    for f in (run_fake, ctl_fake):
        f.chmod(0o755)
    w.config(detach="systemd", systemd_run=str(run_fake), systemctl=str(ctl_fake), test_route=False)
    r, sid = w.start(7, script={"sleep": 30})
    assert answer(r)["started"] is True
    run = w.run_of(sid)
    assert json.loads((w.state / "7" / "run.json").read_text())["unit"] == "factotum-handoff-h7"
    sup = json.loads((w.state / "7" / "sup.json").read_text())["pid"]
    os.kill(sup, signal.SIGKILL)
    assert gone(sup)
    assert w.ok("stop", "7") == {"stopping": True, "supervisor": "gone", "by": "unit"}
    assert record.read_text().splitlines() == ["--user", "stop", "factotum-handoff-h7"]
    time.sleep(0.3)
    assert not gone(run["pid"], timeout=0.2)                    # the wrapper signalled no pid: the unit's stop is systemd's
    w.config(detach="systemd", systemd_run=str(run_fake), systemctl=str(w.tmp / "no-systemctl"))
    assert refused(w.run("describe")) == "config"
