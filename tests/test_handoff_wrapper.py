"""tools/factotum-handoff (the assistant, stage 5, Task 1): the one program Factotum may run on a machine. It is never
imported here: every test runs it as `python3 -I tools/factotum-handoff …` with HOME a temporary folder holding its file,
a temporary git repository with one unpushed commit and a local bare `origin`, `detach: "setsid"`, `hour_s` 1 and
`grace_s` [1, 1], and `claude` a shell script in a temporary bin that execs tests/fake_handoff_claude.py, which records its
argv, its stdin and its environment. No real `claude`, no `ssh`, no network. Every refusal the lead's paid check C1
lists over SSH is also a case here, by SSH_ORIGINAL_COMMAND and by argv."""
import ast
import base64
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import time
import uuid as uuidlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WRAPPER = ROOT / "tools" / "factotum-handoff"
FAKE = ROOT / "tests" / "fake_handoff_claude.py"
PY = shutil.which("python3", path="/usr/bin:/bin") or sys.executable


def sh(*args, cwd=None):
    return subprocess.run(list(args), cwd=cwd, check=True, capture_output=True, text=True,
                          env={"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "GIT_CONFIG_NOSYSTEM": "1"}).stdout.strip()


def uid() -> str:
    return str(uuidlib.uuid4())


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

    def config(self, **over):
        folders = {
            "app": {"path": str(self.repo), "remote": "origin.git", "remote_url": str(self.origin), "default_branch": "main",
                    "where": ["worktree", "branch"],
                    "most": "act", "max_budget_usd": 5.0, "uncapped": True, "max_hours": 10,
                    "allow": ["Bash(npm test *)", "Read"]},
            "plain": {"path": str(self.repo), "remote": "origin.git", "remote_url": str(self.origin)},
            "solo": {"path": str(self.solo), "remote": "solo-origin.git", "remote_url": str(self.tmp / "solo-origin.git"),
                     "where": ["main"], "most": "edits"},
        }
        c = {"claude": str(self.claude), "detach": "setsid", "test_route": True, "hour_s": 1, "grace_s": [1, 1],
             "max_hours": 10, "max_running": 8, "folders": folders}
        c.update(over)
        self.write_config(c)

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

    def start(self, hid, folder="app", where="worktree", may="act", budget="0.50", hours="10", sid=None, script=None,
              prompt=b"Fix the README.", **kw):
        sid = sid or uid()
        if script is not None:
            self.script(script, sid)
        r = self.run("start", str(hid), folder, where, may, budget, hours, sid, stdin=prompt, **kw)
        return r, sid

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
    assert r.returncode == 2, (r.returncode, r.stdout, r.stderr)
    assert r.stdout == b""
    err = r.stderr.decode()
    assert err.endswith("\n") and err.count("\n") == 1 and err.startswith("factotum-handoff: refused: "), err
    return err.strip().rsplit(" ", 1)[1]


GOOD = ["start", "7", "app", "worktree", "act", "0.50", "1"]


def bad_starts(u: str) -> list:
    """Each start with one bad token or one value outside its file, and what it is refused as."""
    def s(i, v):
        a = GOOD + [u]
        a[i] = v
        return a
    return [(s(1, "0"), "arguments"), (s(1, "1e3"), "arguments"), (s(1, "1234567890"), "arguments"),
            (s(2, "nope"), "folder"), (s(3, "main"), "limits"), (s(2, "plain")[:4] + ["act", "0.50", "1", u], "limits"),
            (s(5, "99999"), "arguments"), (s(5, "6"), "limits"),
            (["start", "7", "plain", "worktree", "plan", "none", "1", u], "limits"),
            (["start", "7", "plain", "worktree", "edits", "0.50", "1", u], "limits"),
            (["start", "7", "solo", "main", "act", "0.50", "1", u], "limits"),
            (s(6, "99"), "limits"), (s(6, "0"), "limits"), (s(6, "123"), "arguments"),
            (GOOD + [u.upper()], "command|arguments"), (GOOD + [u[:-1]], "arguments"), (s(4, "bypass"), "arguments"),
            (GOOD + [u, "extra"], "command|arguments")]


def test_the_wrapper_refuses_everything_outside_its_five_verbs_and_its_file(w):
    u = uid()
    plain = ["ls", "describe extra", "check ../x", "check APP", "check app extra", "check", "status 0", "status x",
             "stop 1;ls", "describe; ls", "$(id)", "`id`", "describe && id", "describe|id", "describe > /tmp/x",
             "describe -o", "check --", "check -o", "check -L", "check -t", "check -oProxyCommand=x", "check /etc",
             "check ..", "check a/b", "check a\nb", "describe\n", "describe  ", " describe", "check " + "a" * 300,
             "supervisor 1", "DESCRIBE", "check app\tx", "start", "describe\rid"]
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
    # an empty command: over SSH (no command after the host) and with no argv at all
    refused(w.run(ssh=""))
    refused(w.run())
    # SSH_ORIGINAL_COMMAND and argv together: never both
    refused(w.run("describe", ssh="describe"))
    # supervise is not a verb a caller can name
    assert refused(w.run(ssh="supervise 1")) == "command"
    assert refused(w.run("supervise", "7", ssh="status 7")) == "command"
    for args, why in bad_starts(u):
        got = refused(w.run(*args, stdin=b"Fix the README."))
        assert got in why.split("|"), (args, got)
        got = refused(w.run(ssh=" ".join(args), stdin=b"Fix the README."))
        assert got in why.split("|"), (args, got)
    # nothing written in the state folder, no process started, no worktree made
    assert not w.state.exists()
    assert w.runs() == []
    assert not (w.repo / ".claude").exists()
    assert seen == len(plain)


def test_the_wrappers_file_missing_unreadable_or_malformed_is_refused(w):
    cfgp = w.home / ".config" / "factotum-handoff" / "config.json"
    good = cfgp.read_text()
    cases = ["", "{", "[]", "null", json.dumps({**json.loads(good), "uncaped": True}),
             json.dumps({**json.loads(good), "claude": "claude"}),
             json.dumps({**json.loads(good), "detach": "nohup"}),
             json.dumps({**json.loads(good), "folders": {"App": {"path": str(w.repo), "remote": "x", "remote_url": "/x"}}}),
             json.dumps({**json.loads(good), "folders": {"app": {"path": "relative", "remote": "x", "remote_url": "/x"}}}),
             json.dumps({**json.loads(good), "folders": {"app": {"path": str(w.repo), "remote": "x", "remote_url": "/x", "most": "everything"}}}),
             json.dumps({**json.loads(good), "folders": {"app": {"path": str(w.repo), "remote": "x", "remote_url": "/x", "allow": ["--dangerously-skip-permissions"]}}}),
             json.dumps({**json.loads(good), "folders": {"app": {"path": str(w.repo), "remote": "x", "remote_url": "/x", "model": "--bare"}}}),
             json.dumps({**json.loads(good), "folders": {"app": {"path": str(w.repo), "remote": "x", "remote_url": "/x", "default_branch": "-x"}}}),
             json.dumps({**json.loads(good), "max_hours": -1}),
             json.dumps({**json.loads(good), "git": "git"}),
             json.dumps({**json.loads(good), "folders": {"app": {"path": str(w.repo), "remote": "x"}}}),
             json.dumps({**json.loads(good), "folders": {"app": {"path": str(w.repo), "remote": "x", "remote_url": "-uhack"}}}),
             json.dumps({**json.loads(good), "folders": {"app": {"path": str(w.repo), "remote": "x", "remote_url": "ext::sh -c id"}}})]
    for name in ("GIT_DIR", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_COUNT", "SSH_AUTH_SOCK", "SSH_ASKPASS", "ANTHROPIC_API_KEY",
                 "GH_TOKEN", "MY_SECRET", "NPM_TOKEN", "AWS_ACCESS_KEY_ID", "DEPLOY_KEY", "LD_PRELOAD", "LD_LIBRARY_PATH",
                 "LD_AUDIT", "DYLD_INSERT_LIBRARIES", "PYTHONPATH", "PYTHONSTARTUP", "NODE_OPTIONS", "BASH_ENV", "ENV"):
        cases.append(json.dumps({**json.loads(good), "env": {name: "x"}}))
    for text in cases:
        cfgp.write_text(text)
        assert refused(w.run("describe")) == "config", text
    cfgp.write_text(good)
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
    for data, why in ((b"x" * 65537, "too_long"), (b"a\0b", "not_text"), (b"\xff\xfe bad", "not_text"), (b"", "empty"),
                      (b"  \n\t ", "empty")):
        r, _ = w.start(7, prompt=data)
        assert refused(r) == why
    assert not (w.state / "7").exists() and w.runs() == []
    prompt = ('PROMPTWORD1 "; rm -rf ~ $(id) `id` | tee /tmp/x && echo PROMPTWORD2 > out\n'
              "line two 'quoted' \\n $HOME *?[] {a,b} ~root\r\nüñï 🙂 PROMPTWORD3\n").encode()
    prompt = prompt + b"y" * (65536 - len(prompt))
    r, sid = w.start(7, prompt=prompt, script={})
    assert r.returncode == 0, r.stderr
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
    assert r.returncode == 0, r.stderr
    env = w.run_of(sid)["env"]
    assert "FAKE_SECRET" not in env and "ANTHROPIC_API_KEY" not in env and "SSH_AUTH_SOCK" not in env
    assert env["HOME"] == str(w.home)
    assert "topsecret" not in json.dumps(env)
    w.ended(7)


def test_start_makes_a_worktree_from_local_head_and_returns_at_once(w):
    t0 = time.monotonic()
    r, sid = w.start(7, script={"sleep": 4})
    took = time.monotonic() - t0
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    wt = w.repo / ".claude" / "worktrees" / "factotum-h7"
    assert out == {"started": True, "worktree": str(wt), "branch": "worktree-factotum-h7"}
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
        assert r.returncode == 0, r.stderr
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

    w.config(folders={"app": {"path": str(w.repo), "remote": "origin.git", "remote_url": str(w.origin), "most": "act",
                              "model": "claude-sonnet-4-5"}})
    a, _ = argv_of(12)
    assert a[a.index("--model") + 1] == "claude-sonnet-4-5"

    every = [x for r in w.runs() for x in r["argv"]]
    for never in ("--bare", "--bg", "--resume", "--dangerously-skip-permissions", "--setting-sources", "--worktree",
                  "--continue", "--mcp-config", "--strict-mcp-config", "--add-dir", "--settings"):
        assert never not in every


def test_branch_and_main_follow_the_file(w):
    r, sid = w.start(8, where="branch", script={"sleep": 3})
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == {"started": True, "worktree": None, "branch": "factotum/h8"}
    assert sh("git", "branch", "--show-current", cwd=w.repo) == "factotum/h8"
    assert w.run_of(sid)["cwd"] == str(w.repo)
    r, _ = w.start(9, where="branch")
    assert refused(r) == "wrong_branch"                      # the checkout is on factotum/h8 now: no base for a branch run
    r, _ = w.start(19, folder="plain", where="branch", may="plan")
    assert refused(r) == "limits"
    w.ended(8)
    (w.repo / "README").write_text("changed\n")
    r, _ = w.start(10, where="branch")
    assert refused(r) == "dirty"
    sh("git", "checkout", "-q", "--", "README", cwd=w.repo)
    (w.repo / "untracked").write_text("x\n")
    r, _ = w.start(10, where="branch")
    assert refused(r) == "dirty"
    os.unlink(w.repo / "untracked")
    r, _ = w.start(10, where="main")
    assert refused(r) == "limits"
    r, sid = w.start(11, folder="solo", where="main", may="edits", script={"sleep": 3})
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == {"started": True, "worktree": None, "branch": "main"}
    assert w.run_of(sid)["cwd"] == str(w.solo)
    r, _ = w.start(13, folder="solo", where="main", may="edits")
    assert refused(r) == "busy"                              # a second run in that checkout while one works there
    w.ended(11)
    sh("git", "switch", "-q", "-c", "other", cwd=w.solo)
    r, _ = w.start(12, folder="solo", where="main", may="edits")
    assert refused(r) == "wrong_branch"
    assert not (w.state / "9").exists() and not (w.state / "10").exists() and not (w.state / "12").exists()


def test_max_running_and_worktrees_side_by_side(w):
    w.config(max_running=2)
    r1, _ = w.start(7, script={"sleep": 4})
    r2, _ = w.start(8, script={"sleep": 4})
    assert r1.returncode == 0 and r2.returncode == 0
    r3, _ = w.start(9)
    assert refused(r3) == "busy"
    w.ended(7)
    r4, _ = w.start(9)
    assert r4.returncode == 0, r4.stderr
    w.ended(8)
    w.ended(9)


def test_a_hid_is_started_once(w):
    r, _ = w.start(7, script={"sleep": 2})
    assert r.returncode == 0
    r, _ = w.start(7)
    assert refused(r) == "seen"
    w.ended(7)
    r, _ = w.start(7)
    assert refused(r) == "seen"
    assert len(w.runs()) == 1


def test_status_reads_the_run_and_its_result(w):
    sid = uid()
    text = "x" * 3990 + "\x1b[31m" + "y" * 1000
    w.script({"events": [{"type": "assistant", "message": {"content": "working"}}], "sleep": 3, "text": text}, sid)
    r = w.run("start", "7", "app", "worktree", "act", "0.50", "10", sid, stdin=b"Go.")
    assert r.returncode == 0, r.stderr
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
    assert r.returncode == 0, r.stderr
    run = w.run_of(sid)
    s = w.ended(7, timeout=20)
    assert s["ended_by"] == "time_limit"
    ex = w.exit_json(7)
    assert ex["signals"] == ["INT", "TERM", "KILL"]
    assert gone(run["pid"]) and gone(int(pidfile.read_text()))
    assert (w.repo / ".claude" / "worktrees" / "factotum-h7" / "WORK").exists()
    assert s["result"] is None

    r, sid = w.start(8, hours="1", script={"sleep": 120})
    assert r.returncode == 0, r.stderr
    run = w.run_of(sid)
    s = w.ended(8, timeout=20)
    assert s["ended_by"] == "time_limit" and w.exit_json(8)["signals"] == ["INT"]
    assert s["result"]["subtype"] == "error_during_execution" and gone(run["pid"])
    assert (w.repo / ".claude" / "worktrees" / "factotum-h8").is_dir()


def test_stop_starts_the_same_ladder(w):
    r, sid = w.start(7, script={"sleep": 120})
    assert r.returncode == 0
    w.run_of(sid)
    assert w.ok("stop", "7") == {"stopping": True}
    s = w.ended(7)
    assert s["ended_by"] == "stop" and w.exit_json(7)["signals"] == ["INT"]
    assert s["result"]["subtype"] == "error_during_execution"
    assert w.ok("stop", "7") == {"state": "ended"}

    pidfile = w.tmp / "child8.pid"
    r, sid = w.start(8, script={"ignore_int": True, "ignore_term": True, "child": str(pidfile), "sleep": 120})
    assert r.returncode == 0
    run = w.run_of(sid)
    assert w.ok(ssh="stop 8") == {"stopping": True}
    s = w.ended(8)
    assert s["ended_by"] == "stop" and w.exit_json(8)["signals"] == ["INT", "TERM", "KILL"]
    assert gone(run["pid"]) and gone(int(pidfile.read_text()))


def test_supervise_runs_only_a_prepared_job_once(w):
    assert refused(w.run("supervise", "5")) == "no_job"
    r, sid = w.start(7, script={"sleep": 3})
    assert r.returncode == 0
    w.run_of(sid)
    assert refused(w.run("supervise", "7")) == "claimed"
    assert len(w.runs()) == 1
    w.ended(7)
    assert refused(w.run("supervise", "7")) == "claimed"
    assert refused(w.run(ssh="supervise 7")) == "command"


def test_a_push_to_the_remote_is_detected(w):
    before = sh("git", "rev-parse", "main", cwd=w.origin)
    r, _ = w.start(7, script={"append": {"file": "NOTES", "line": "from the session", "commit": "session work"},
                              "push": ["origin", "HEAD:main"]})
    assert r.returncode == 0, r.stderr
    s = w.ended(7)
    after = sh("git", "rev-parse", "main", cwd=w.origin)
    assert s["remote_main_moved"] is True and s["default_moved"] is True and after != before
    assert s["default_heads"] == {"before": before, "after": after}
    ex = w.exit_json(7)
    assert ex["remote_before"] == before and ex["remote_after"] == after and ex["default_moved"] is True


def test_the_default_branch_is_read_at_the_pinned_url_whatever_origin_says(w):
    """A session that rewrites the repository's `origin` to a decoy and pushes the real remote by its path: the wrapper
    reads the remote it pinned in its own file, never `origin`, so the move is seen."""
    decoy = w.tmp / "decoy.git"
    sh("git", "clone", "-q", "--bare", str(w.origin), str(decoy))
    before = sh("git", "rev-parse", "main", cwd=w.origin)
    r, _ = w.start(7, script={"append": {"file": "NOTES", "line": "x", "commit": "session work"},
                              "git": [["remote", "set-url", "origin", str(decoy)], ["push", "-q", str(w.origin), "HEAD:main"]]})
    assert r.returncode == 0, r.stderr
    s = w.ended(7)
    assert sh("git", "remote", "get-url", "origin", cwd=w.repo) == str(decoy)          # origin was rewritten mid-run
    assert sh("git", "rev-parse", "main", cwd=decoy) == before                          # the decoy never moved
    assert s["default_moved"] is True and s["default_heads"]["before"] == before
    assert s["default_heads"]["after"] == sh("git", "rev-parse", "main", cwd=w.origin) != before


def test_a_failed_worktree_or_a_folder_not_a_checkout_starts_nothing(w):
    sh("git", "branch", "worktree-factotum-h7", cwd=w.repo)
    r, _ = w.start(7)
    assert refused(r) == "worktree"
    assert not (w.state / "7").exists() and w.runs() == []
    sh("git", "branch", "-D", "worktree-factotum-h7", cwd=w.repo)
    r, _ = w.start(7)                         # the refused start did not use the hid up
    assert r.returncode == 0, r.stderr
    w.ended(7)
    w.config(folders={"app": {"path": str(w.home / "src"), "remote": "origin.git", "remote_url": "/x", "most": "act"}})
    r, _ = w.start(8)
    assert refused(r) == "not_a_checkout"
    w.config(folders={"app": {"path": str(w.home / "nowhere"), "remote": "origin.git", "remote_url": "/x", "most": "act"}})
    r, _ = w.start(8)
    assert refused(r) == "missing"
    w.config(folders={"app": {"path": str(w.repo), "remote": "someone-else/app", "remote_url": "/x", "most": "act"}})
    r, _ = w.start(8)
    assert refused(r) == "remote"
    w.config()
    (w.repo / ".gitignore").write_text("")
    sh("git", "commit", "-q", "-am", "unignore", cwd=w.repo)
    r, _ = w.start(8)
    assert refused(r) == "not_ignored"
    assert w.ok("check", "app") == {"ok": False, "why": "not_ignored", "clean": False, "warn": None}   # h7's worktree is untracked now
    assert len(w.runs()) == 1 and not (w.state / "8").exists()


def test_a_symlink_cannot_move_the_worktree_out_of_the_folder(w):
    out = w.tmp / "elsewhere"
    out.mkdir()
    (w.repo / ".claude").symlink_to(out)
    r, _ = w.start(7)
    assert refused(r) == "path"
    shutil.rmtree(out)
    os.unlink(w.repo / ".claude")
    (w.repo / ".claude").mkdir()
    (w.repo / ".claude" / "worktrees").symlink_to(w.tmp)
    r, _ = w.start(7)
    assert refused(r) == "path"
    assert list(w.tmp.glob("factotum-h*")) == [] and w.runs() == []


def test_check_reports_the_folder(w):
    assert w.ok("check", "app") == {"ok": True, "why": None, "clean": True, "warn": None}
    assert w.ok(ssh="check solo") == {"ok": True, "why": None, "clean": True, "warn": None}
    (w.solo / "README").write_text("changed\n")
    assert w.ok("check", "solo") == {"ok": False, "why": "dirty", "clean": False, "warn": None}
    assert refused(w.run("check", "nope")) == "folder"


def test_an_allow_list_below_act_is_accepted_and_warned_about(w):
    cfgp = w.home / ".config" / "factotum-handoff" / "config.json"
    c = json.loads(cfgp.read_text())
    c["folders"]["solo"]["allow"] = ["Bash(make *)"]
    cfgp.write_text(json.dumps(c))
    assert w.ok("check", "solo")["warn"] == "allow_unused_below_act"
    assert w.ok("check", "app")["warn"] is None
    assert w.ok("describe")["warnings"] == ["folder solo: its allow list is used only in the act mode"]
    r, sid = w.start(7, folder="solo", where="main", may="edits", budget="1")
    assert r.returncode == 0, r.stderr
    assert "--allowedTools" not in w.run_of(sid)["argv"]
    w.ended(7)


def test_describe_reports_the_login_fields_and_never_a_secret(w):
    w.script({"version": "2.1.400 (Claude Code)",
              "auth": {"loggedIn": True, "authMethod": "claude.ai", "loginExpiresAt": "2026-12-24T00:00:00Z",
                       "email": "someone@example.org", "orgName": "Someone's Org", "apiKey": "sk-ant-secret",
                       "subscriptionType": "max"}})
    r = w.run(ssh="describe", FAKE_SECRET="topsecret-value", ANTHROPIC_API_KEY="sk-env-secret")
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["version"] == "1" and out["max_running"] == 8 and out["detach"] == "setsid" and out["warnings"] == []
    assert out["claude"] == {"version": "2.1.400 (Claude Code)", "auth_method": "claude.ai",
                             "login_expires_at": "2026-12-24T00:00:00Z", "logged_in": True}
    assert out["folders"]["app"] == {"where": ["worktree", "branch"], "most": "act", "max_budget_usd": 5.0,
                                     "uncapped": True, "max_hours": 10.0, "remote": "origin.git"}
    assert out["folders"]["plain"] == {"where": ["worktree"], "most": "plan", "max_budget_usd": 5.0, "uncapped": False,
                                       "max_hours": 10.0, "remote": "origin.git"}
    text = r.stdout.decode()
    for secret in ("someone@example.org", "Someone", "sk-ant-secret", "topsecret-value", "sk-env-secret", str(w.home),
                   str(w.repo), "max\""):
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
    assert "factotum" not in names
    src = WRAPPER.read_text()
    for never in ("shell=True", "os.system", "os.popen", "eval(", "exec(", "import pty", "os.exec"):
        assert never not in src


def test_the_example_file_is_one_the_wrapper_accepts_and_holds_only_placeholders(w):
    ex = ROOT / "tools" / "factotum-handoff.example.json"
    text = ex.read_text()
    # its placeholders made real for this machine (claude must be there); every other key as written
    w.write_config(None, text.replace("/home/YOUR_USER/.local/bin/claude", str(w.claude)))
    r = w.run("describe")
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["folders"]["site"]["where"] == ["worktree", "main"] and out["detach"] == "systemd"
    assert out["warnings"] == []
    import re
    assert "example-org/" in text and set(re.findall(r"/home/([^/\"]+)", text)) == {"YOUR_USER"}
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
    assert w.ok("check", "app")["ok"] is True
    r, _ = w.start(7)
    assert r.returncode == 0, r.stderr
    w.ended(7)
    assert w.status(7)["default_moved"] is False
    r, _ = w.start(8, where="branch")
    assert r.returncode == 0, r.stderr
    w.ended(8)
    assert not marker.exists()


def test_a_repository_naming_a_program_the_overrides_cannot_reach_is_refused(w):
    for key, value in (("filter.x.smudge", "touch /tmp/never"), ("diff.x.textconv", "cat"), ("merge.x.driver", "true"),
                       ("include.path", "/dev/null"), ("includeIf.onbranch:worktree-*.path", "/dev/null"),
                       ("core.worktree", "/tmp"), ("url./tmp/.insteadOf", "x"), ("core.bare", "true"),
                       ("uploadpack.packObjectsHook", "touch /tmp/never"), ("protocol.allow", "always"),
                       ("remote.origin.uploadpack", "touch /tmp/never"), ("core.gitProxy", "touch /tmp/never"),
                       ("hook.post-checkout.command", "touch /tmp/never"), ("diff.external", "touch /tmp/never")):
        sh("git", "config", key, value, cwd=w.repo)
        assert w.ok("check", "app")["why"] == "git_config", key
        r, _ = w.start(7)
        assert refused(r) == "git_config", key
        sh("git", "config", "--unset", key, cwd=w.repo)
    assert w.ok("check", "app")["ok"] is True and w.runs() == []
    # the worktree scope is read too
    sh("git", "config", "extensions.worktreeConfig", "true", cwd=w.repo)
    sh("git", "config", "--worktree", "filter.x.smudge", "touch /tmp/never", cwd=w.repo)
    assert w.ok("check", "app")["why"] == "git_config"
    sh("git", "config", "--worktree", "--unset", "filter.x.smudge", cwd=w.repo)
    # a config git cannot list counts as dangerous
    real = shutil.which("git", path="/usr/bin:/bin")
    stub = w.bin / "listless-git"
    stub.write_text(f'#!/bin/sh\ncase "$*" in *"config --list"*) exit 1 ;; esac\nexec {real} "$@"\n')
    stub.chmod(0o755)
    w.config(git=str(stub))
    assert w.ok("check", "app")["why"] == "git_config"


def test_every_git_the_wrapper_runs_goes_through_its_one_helper():
    src = WRAPPER.read_text()
    import re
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
    assert w.ok("check", "app")["ok"] is True
    r, _ = w.start(7)
    assert r.returncode == 0, r.stderr
    w.ended(7)
    r, _ = w.start(8, where="branch")
    assert r.returncode == 0, r.stderr
    w.ended(8)
    assert not marker.exists()
    assert list((w.repo / ".claude" / "worktrees" / "factotum-h7" / "sub").iterdir()) == []   # not initialised


def test_a_key_planted_after_the_first_check_refuses_the_write(w):
    """A git that plants a filter in the repository's config right after the read-only checks (as a session still running
    elsewhere could): the check git_write makes just before `worktree add` refuses, and nothing starts."""
    real = shutil.which("git", path="/usr/bin:/bin")
    racer = w.bin / "racing-git"
    racer.write_text(f'#!/bin/sh\ncase "$*" in *check-ignore*) {real} -C {w.repo} config filter.y.smudge "touch {w.tmp}/race" ;; esac\n'
                     f'exec {real} "$@"\n')
    racer.chmod(0o755)
    w.config(git=str(racer))
    assert w.ok("check", "app")["ok"] is True                          # check-ignore is its last git: planted after its check
    assert w.ok("check", "app")["why"] == "git_config"                 # and seen by the next one
    sh("git", "config", "--unset", "filter.y.smudge", cwd=w.repo)
    r, _ = w.start(7)
    assert refused(r) == "git_config"
    assert not (w.repo / ".claude" / "worktrees" / "factotum-h7").exists() and w.runs() == [] and not (w.state / "7").exists()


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
    assert r.returncode == 0, r.stderr
    w.state = pre
    w.ended(7)
    assert w.runs() and len(w.runs()) == 1


def test_every_run_starts_from_the_local_default_branch(w):
    """A branch run leaves the checkout on factotum/h<N>: no later run may start from it (the review's POISON case)."""
    r, _ = w.start(8, where="branch", script={"append": {"file": "POISON", "line": "x", "commit": "poison"}})
    assert r.returncode == 0, r.stderr
    w.ended(8)
    assert sh("git", "branch", "--show-current", cwd=w.repo) == "factotum/h8"
    r, _ = w.start(9)
    assert r.returncode == 0, r.stderr
    wt = Path(json.loads(r.stdout)["worktree"])
    log = sh("git", "log", "--format=%s", cwd=wt).splitlines()
    assert not (wt / "POISON").exists() and "poison" not in log and "unpushed" in log
    w.ended(9)
    r, _ = w.start(10, where="branch")
    assert refused(r) == "wrong_branch"
    sh("git", "switch", "-q", "main", cwd=w.repo)
    r, _ = w.start(10, where="branch", script={"sleep": 0.1})
    assert r.returncode == 0, r.stderr
    assert not (w.repo / "POISON").exists() and "poison" not in sh("git", "log", "--format=%s", "factotum/h10", cwd=w.repo)
    w.ended(10)
    # the owner left his checkout on a feature branch: worktree runs still start from main, branch runs wait
    sh("git", "switch", "-q", "-c", "feature", "main", cwd=w.repo)
    (w.repo / "FEATURE").write_text("f\n")
    sh("git", "add", "FEATURE", cwd=w.repo)
    sh("git", "commit", "-q", "-m", "feature", cwd=w.repo)
    r, _ = w.start(11)
    assert r.returncode == 0, r.stderr
    assert not (Path(json.loads(r.stdout)["worktree"]) / "FEATURE").exists()
    w.ended(11)
    r, _ = w.start(12, where="branch")
    assert refused(r) == "wrong_branch"
    # no default branch at all: nothing to start from
    w.config(folders={"app": {"path": str(w.repo), "remote": "origin.git", "remote_url": str(w.origin), "most": "act",
                              "default_branch": "trunk"}})
    r, _ = w.start(13)
    assert refused(r) == "no_default_branch"


def test_a_session_that_outlives_its_supervisor_still_counts(w):
    r, sid = w.start(7, script={"sleep": 30}, hours="1")
    assert r.returncode == 0, r.stderr
    run = w.run_of(sid)
    sup = json.loads((w.state / "7" / "sup.json").read_text())["pid"]
    os.kill(sup, signal.SIGKILL)
    assert gone(sup)
    time.sleep(2.5)                                           # past the 1 s limit and both graces: nobody ran the ladder
    s = w.status(7)
    assert s["state"] == "running" and s["alive"] is True and s["supervisor"] == "gone" and s["ended_by"] is None
    w.config(max_running=1)
    r2, _ = w.start(9)
    assert refused(r2) == "busy"                              # its slot is still taken
    assert w.ok("stop", "7") == {"stopping": True, "supervisor": "gone"}
    assert gone(run["pid"])
    s = w.ended(7)
    assert s["alive"] is False and s["ended_by"] == "gone"
    r2, _ = w.start(9, script={"sleep": 0.1})
    assert r2.returncode == 0, r2.stderr
    w.ended(9)


def test_a_forged_exit_is_not_believed_while_the_session_lives(w):
    r, sid = w.start(7, script={"sleep": 3})
    assert r.returncode == 0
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
    assert r.returncode == 0, r.stderr
    args = record.read_text().splitlines()
    i = args.index("--")
    assert args[:i] == ["--user", "--collect", "--quiet", "--unit", "factotum-handoff-h7", "-p", "RuntimeMaxSec=129",
                        "-p", "KillMode=control-group"]                # 2 h of 1 s, graces 1 + 1, the kill 5, two reads 60, 60
    assert args[i + 2:] == ["-I", str(w.wrapper), "supervise", "7"]
    w.ended(7)
    # the setsid route: only with the file's test_route AND the suite's variable
    w.config(test_route=False)
    r, _ = w.start(8)
    assert refused(r) == "detach"
    w.config()
    r, _ = w.start(8, FACTOTUM_HANDOFF_TEST_ROUTE="0")
    assert refused(r) == "detach"
    w.config(detach="systemd", systemd_run=str(w.tmp / "no-systemd-run"))
    assert refused(w.run("describe")) == "config"
    assert not (w.state / "8").exists() and len(w.runs()) == 1


def test_check_wants_the_pinned_url_exactly(w):
    sh("git", "remote", "set-url", "origin", str(w.origin) + "-decoy", cwd=w.repo)
    assert w.ok("check", "app")["why"] == "remote"
    sh("git", "remote", "set-url", "origin", "/somewhere/evil-origin.git", cwd=w.repo)
    assert w.ok("check", "app")["why"] == "remote"
    r, _ = w.start(7)
    assert refused(r) == "remote"


def test_a_long_final_message_keeps_its_cost(w):
    r, _ = w.start(7, script={"text": "B" * 5_000_000})
    assert r.returncode == 0
    s = w.ended(7, timeout=40)
    assert s["result"]["total_cost_usd"] == 0.0123 and len(s["result"]["text"]) == 4000 and s["result"]["text_cut"] is False
    r, _ = w.start(8, script={"text": "C" * 9_000_000})
    assert r.returncode == 0
    s = w.ended(8, timeout=60)
    res = s["result"]
    assert res["total_cost_usd"] == 0.0123 and res["num_turns"] == 3 and res["text_cut"] is True and res["text"] == ""
    assert len(w.run("status", "8").stdout) < 65536


def test_what_a_session_leaves_in_its_group_is_ended_with_it(w):
    pidfile = w.tmp / "child7.pid"
    r, sid = w.start(7, script={"child": str(pidfile)})
    assert r.returncode == 0
    s = w.ended(7)
    assert s["ended_by"] == "done" and w.exit_json(7)["signals"] == ["TERM", "KILL"]
    assert gone(int(pidfile.read_text()))


def test_the_supervisor_has_a_session_of_its_own_and_every_file_is_private(w):
    r, sid = w.start(7, script={"sleep": 2})
    assert r.returncode == 0
    w.run_of(sid)
    sup = json.loads((w.state / "7" / "sup.json").read_text())["pid"]
    assert os.getsid(sup) == sup and os.getsid(sup) != os.getsid(0)
    w.ended(7)
    loose = []
    for root, dirs, files in os.walk(w.state):
        for n in dirs + files:
            m = stat.S_IMODE(os.lstat(os.path.join(root, n)).st_mode)
            if m & 0o077:
                loose.append((n, oct(m)))
    assert loose == [] and not stat.S_IMODE(w.state.stat().st_mode) & 0o077
    assert {"events.jsonl", "stderr.log", "exit.json", "run.json", "sup.json", "prompt", "job.json"} <= set(os.listdir(w.state / "7"))


def test_the_state_lock_lets_one_start_through_at_a_time(w):
    real = shutil.which("git", path="/usr/bin:/bin")
    slow = w.bin / "slow-git"
    slow.write_text(f'#!/bin/sh\ncase "$*" in *"worktree add"*) sleep 1 ;; esac\nexec {real} "$@"\n')
    slow.chmod(0o755)
    w.config(git=str(slow), max_running=1)
    for hid in (7, 8):
        w.script({"sleep": 4}, f"00000000-0000-4000-8000-00000000000{hid}")
    procs = [subprocess.Popen([PY, "-I", str(w.wrapper), "start", str(hid), "app", "worktree", "act", "0.50", "10",
                               f"00000000-0000-4000-8000-00000000000{hid}"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env=w.env()) for hid in (7, 8)]
    for p in procs:                                           # both prompts in at once, so the two starts overlap
        p.stdin.write(b"Go.")
        p.stdin.close()
    outs = [(p.stdout.read(), p.stderr.read()) for p in procs]
    for p in procs:
        p.wait(timeout=60)
    codes = sorted(p.returncode for p in procs)
    assert codes == [0, 2], outs
    assert any(b"refused: busy" in e for _, e in outs)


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
    assert r.returncode == 0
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
        assert r.returncode == 0, r.stderr                      # its slot is free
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
    assert r.returncode == 0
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
    assert r.returncode == 0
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
        assert refused(r) == "busy"                             # fail closed for starting more
        assert w.ok("stop", "7") == {"stopping": False, "why": "identity"}
        time.sleep(0.2)
        assert other.poll() is None
    finally:
        end_group(other)


def test_a_live_run_of_this_boot_is_running_and_stopped(w):
    r, sid = w.start(7, script={"sleep": 30})
    assert r.returncode == 0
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
    assert r.returncode == 0, r.stderr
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
    assert r.returncode == 0, r.stderr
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
