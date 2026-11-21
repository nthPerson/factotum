"""A stand-in for `claude -p --input-format stream-json --output-format stream-json`, for tests/test_runner_kept.py: a real
subprocess, so the runner's pipes, reader thread and process group are really exercised. Never Claude, never a network.

    python tests/fake_claude.py [any arguments, ignored]      with FAKE_CLAUDE_SCRIPT=<a JSON file>

The script: {"init": {...the init event's fields...} | false, "turns": [entry, ...], "log": <path, optional>}. Each stdin line
is one turn (written to `log` when one is named) and takes the next entry, in order:
  {"events": [event | {"sleep": s} | {"stderr": "text"}, ...], "init": {...} | false}   the init event (the script's, or this
                       entry's own; false: none) and then each event in order, as the real CLI writes them (kept-open.md)
  {"mode": "auth"}     the dead-login answer: one `result` with is_error and "Not logged in · Please run /login", then exit 1
  {"mode": "crash"}    a line on stderr, then exit 3 at once
  {"mode": "hang"}     the init, then nothing ever again; with "grandchild": <pidfile> it first starts a child that sleeps
                       and writes that child's pid to the file (the group kill must take it too)
  {"mode": "mcp_failed"}  an init whose factotum server failed, then nothing (the runner ends it)
A line with no entry left is answered with a plain "ok" turn. stdin closed: exit 0, or with "ignore_eof": true in the
script, sleep (close must kill it). With "start": [events] in the script,
those are written before the first line is read."""
import json
import os
import subprocess
import sys
import time

INIT = {"type": "system", "subtype": "init", "mcp_servers": [], "tools": [], "session_id": "fake-session"}


def out(ev: dict) -> None:
    sys.stdout.write(json.dumps(ev) + "\n")
    sys.stdout.flush()


def result(text: str, **kw) -> dict:
    ev = {"type": "result", "subtype": "success", "is_error": False, "result": text, "num_turns": 1, "duration_ms": 10,
          "duration_api_ms": 10, "total_cost_usd": 0.0016,
          "usage": {"input_tokens": 2, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 10, "output_tokens": 4}}
    ev.update(kw)
    return ev


def emit(events: list) -> None:
    for ev in events:
        if "sleep" in ev and len(ev) == 1:
            time.sleep(float(ev["sleep"]))
        elif "stderr" in ev and len(ev) == 1:
            sys.stderr.write(str(ev["stderr"]) + "\n")
            sys.stderr.flush()
        elif "raw" in ev and len(ev) == 1:
            sys.stdout.write(str(ev["raw"]) + "\n")
            sys.stdout.flush()
        else:
            out(ev)


def forever() -> None:
    while True:
        time.sleep(60)


def main() -> int:
    script = json.load(open(os.environ["FAKE_CLAUDE_SCRIPT"]))
    init = dict(INIT, **script["init"]) if isinstance(script.get("init"), dict) else (None if script.get("init") is False else dict(INIT))
    turns = list(script.get("turns") or [])
    log = script.get("log")
    emit(script.get("start") or [])
    for line in sys.stdin:
        if log:
            with open(log, "a") as f:
                f.write(line)
        entry = turns.pop(0) if turns else {"events": [result("ok")]}
        mode = entry.get("mode")
        if mode == "auth":
            out(result("Not logged in · Please run /login", is_error=True, total_cost_usd=0, usage={}))
            return 1
        if mode == "crash":
            sys.stderr.write("fake claude: something broke\n")
            sys.stderr.flush()
            return 3
        if mode == "mcp_failed":
            out(dict(INIT, mcp_servers=[{"name": "factotum", "status": "failed"}], tools=[]))
            forever()
        mine = entry.get("init", init)
        mine = dict(INIT, **mine) if isinstance(mine, dict) else None
        if mine:
            out(mine)
        if mode == "hang":
            if entry.get("grandchild"):
                child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
                with open(entry["grandchild"], "w") as f:
                    f.write(str(child.pid))
            forever()
        emit(entry.get("events") or [])
    if script.get("ignore_eof"):
        forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
