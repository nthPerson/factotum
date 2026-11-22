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
those are written before the first line is read.

With "mode": "serve_mcp" in the script (part 5, task 7; tools/aloud_restart.py), the fake first reads --mcp-config and starts
the `factotum` server's command, with that server's `env` laid over its own, as its own child, stdin a pipe it keeps (as the
real CLI starts an MCP server), then answers turns from `events` as above. Its stdin is read on a thread: when it ends, even
in the middle of a turn's events (a sleep), the child's stdin is closed and the fake exits at once. That the real CLI ends
at its stdin's end in the middle of a turn was not measured; tools/aloud_restart.py --real-claude measures it idle."""
import json
import os
import queue
import subprocess
import sys
import threading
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


def mcp_child(argv: list[str]):
    """The `factotum` server of --mcp-config started as this process's child (stdin a pipe kept here), or None."""
    if "--mcp-config" not in argv:
        return None
    servers = json.loads(argv[argv.index("--mcp-config") + 1]).get("mcpServers") or {}
    s = servers.get("factotum")
    if not s:
        return None
    return subprocess.Popen([s["command"], *(s.get("args") or [])], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            env=dict(os.environ, **(s.get("env") or {})))


def lines_until_eof(child) -> "queue.Queue":
    """stdin's lines on a queue, read on a daemon thread; at its end the child's stdin is closed and the process exits."""
    q: queue.Queue = queue.Queue()

    def read():
        for line in sys.stdin:
            q.put(line)
        if child is not None:
            try:
                child.stdin.close()
                child.wait(2)
            except Exception:  # noqa: BLE001 - the fake ends whatever the child does
                pass
        os._exit(0)
    threading.Thread(target=read, daemon=True).start()
    return q


def main() -> int:
    script = json.load(open(os.environ["FAKE_CLAUDE_SCRIPT"]))
    inp = sys.stdin
    if script.get("mode") == "serve_mcp":
        q = lines_until_eof(mcp_child(sys.argv))
        inp = iter(q.get, None)
    init = dict(INIT, **script["init"]) if isinstance(script.get("init"), dict) else (None if script.get("init") is False else dict(INIT))
    turns = list(script.get("turns") or [])
    log = script.get("log")
    emit(script.get("start") or [])
    for line in inp:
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
