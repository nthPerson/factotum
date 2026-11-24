"""A stand-in for `claude` under tools/factotum-handoff (the assistant, stage 5, Task 1): a real subprocess the wrapper's
supervisor starts, so its stdin, process group, signals and files are really exercised. Never Claude, never a network.

    python3 -I tests/fake_handoff_claude.py --fake-scripts <a folder> [claude's own arguments]

The test's `claude` in the wrapper's file is a two-line shell script in a temporary bin that execs this file with the
folder in front of the wrapper's arguments (so the wrapper itself has no test-only key). A run reads the script
<folder>/<its --session-id>.json when there is one, else <folder>/default.json (as `--version` and `auth status` do):

  {"log": <path>}             every run appends one JSON line: its argv, its stdin (base64), its cwd, pid and environment
  {"version": "..."}          what `claude --version` prints
  {"auth": {...}, "auth_exit": n}   what `claude auth status --json` prints, and its exit code
  {"events": [ev | {"sleep": s}, ...]}   written to stdout after the init event (which carries the --session-id given)
  {"append": {"file": name, "line": text, "commit": message}}   a line appended in the working folder and committed
  {"push": ["origin", "HEAD:main"]}  `git push` with these arguments, in the working folder
  {"git": [[args], ...]}      each `git <args>` in the working folder, after the push (a rewritten origin, a second push)
  {"sleep": s}                then this long, in short steps (signals land between them)
  {"ignore_int": true, "ignore_term": true}   SIGINT / SIGTERM ignored; otherwise SIGINT writes a result with subtype
                              error_during_execution and exits 130 (as the real CLI ends its turn)
  {"child": <pidfile>}        first starts a child (which ignores SIGINT and SIGTERM too) that sleeps, its pid in the file
  {"text": "...", "result": false, "exit": n}   the result's text; no result at all; the exit code
"""
import base64
import json
import os
import signal
import subprocess
import sys
import time


def out(ev: dict) -> None:
    sys.stdout.write(json.dumps(ev) + "\n")
    sys.stdout.flush()


def result(sid, text: str, subtype: str = "success", is_error: bool = False) -> dict:
    return {"type": "result", "subtype": subtype, "is_error": is_error, "result": text, "session_id": sid,
            "num_turns": 3, "duration_ms": 1200, "duration_api_ms": 900, "total_cost_usd": 0.0123,
            "usage": {"input_tokens": 20, "cache_read_input_tokens": 1000, "cache_creation_input_tokens": 100, "output_tokens": 40},
            "modelUsage": {"claude-sonnet-4-5": {"inputTokens": 20, "outputTokens": 40, "costUSD": 0.0123}},
            "permission_denials": [{"tool_name": "Bash", "tool_input": {"command": "git push"}}]}


def main() -> int:
    argv = sys.argv[1:]
    folder = argv[1] if argv[:1] == ["--fake-scripts"] else None
    argv = argv[2:] if folder else argv
    sid = argv[argv.index("--session-id") + 1] if "--session-id" in argv else None
    script = {}
    for name in ([sid + ".json"] if sid else []) + ["default.json"]:
        if folder and os.path.exists(os.path.join(folder, name)):
            with open(os.path.join(folder, name)) as f:
                script = json.load(f)
            break
    if argv == ["--version"]:
        print(script.get("version", "2.1.400 (Claude Code)"))
        return 0
    if argv[:2] == ["auth", "status"]:
        print(json.dumps(script.get("auth", {"loggedIn": True, "authMethod": "claude.ai",
                                             "loginExpiresAt": "2026-12-24T00:00:00Z"})))
        return int(script.get("auth_exit", 0))
    data = sys.stdin.buffer.read()
    if script.get("log"):
        with open(script["log"], "a") as f:
            f.write(json.dumps({"argv": argv, "stdin": base64.b64encode(data).decode(), "cwd": os.getcwd(),
                                "pid": os.getpid(), "env": dict(os.environ)}) + "\n")
    if script.get("ignore_int"):
        signal.signal(signal.SIGINT, signal.SIG_IGN)
    else:
        def on_int(*_):
            out(result(sid, "Interrupted.", "error_during_execution", True))
            os._exit(130)
        signal.signal(signal.SIGINT, on_int)
    if script.get("ignore_term"):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    if script.get("child"):
        c = subprocess.Popen([sys.executable, "-I", "-c",
                              "import signal,time\nsignal.signal(signal.SIGINT,signal.SIG_IGN)\n"
                              "signal.signal(signal.SIGTERM,signal.SIG_IGN)\ntime.sleep(600)"])
        with open(script["child"], "w") as f:
            f.write(str(c.pid))
    out({"type": "system", "subtype": "init", "session_id": sid, "cwd": os.getcwd(), "tools": []})
    for ev in script.get("events") or []:
        if set(ev) == {"sleep"}:
            time.sleep(float(ev["sleep"]))
        else:
            out(ev)
    a = script.get("append")
    if a:
        with open(a["file"], "a") as f:
            f.write(a["line"] + "\n")
        subprocess.run(["git", "add", a["file"]], check=True)
        subprocess.run(["git", "commit", "-q", "-m", a["commit"]], check=True)
    if script.get("push"):
        subprocess.run(["git", "push", "-q", *script["push"]], check=True)
    for args in script.get("git") or []:
        subprocess.run(["git", *args], check=True, capture_output=True)
    end = time.monotonic() + float(script.get("sleep", 0))
    while time.monotonic() < end:
        time.sleep(0.05)
    if script.get("result", True) is not False:
        out(result(sid, script.get("text", "Changed one file; the tests pass.")))
    return int(script.get("exit", 0))


if __name__ == "__main__":
    sys.exit(main())
