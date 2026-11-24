"""A stand-in for the reader run's `claude -p --output-format stream-json` (stage 4, tests/test_reader.py): a real subprocess,
so the reader's pipe, its reader thread, its process group and its kill are really exercised. Never Claude, never a network.

Started through `popen(cmd, **kw)` below, which runs this file under the suite's Python with the reader's own arguments
(argv[0], the `claude` program, replaced) and the reader's own environment, cwd and stdin, unchanged. The fake finds its
script beside the settings file the command names (`--settings <run_dir>/reader-settings.json` → `<run_dir>/fake-reader.json`):
the reader's environment is an allowlist, so nothing can be passed to it there.

It first records what it was started with in `<run_dir>/fake-seen.json`: {"argv", "env", "cwd", "cwd_list", "stdin"}. Then:
  {"init": {...fields over INIT} | false, "events": [event | {"sleep": s} | {"stderr": text} | {"hook": url} | {"big": n}, ...],
   "mode": "hang" | "exit", "grandchild": <pidfile>, "exit": code}
`{"hook": url}` runs the settings file's hook command as the CLI would (the PreToolUse JSON on its stdin) and writes a
tool_result for it: an error when the hook exited 2. `{"big": n}` writes one line of n characters. With "mode": "hang" it writes the init, then sleeps for ever (after
starting a sleeping grandchild whose pid goes to `grandchild`, so a group kill can be seen to take it)."""
import json
import os
import shlex
import subprocess
import sys
import time

FAKE = os.path.abspath(__file__)
INIT = {"type": "system", "subtype": "init", "tools": ["WebFetch", "WebSearch"], "mcp_servers": [], "skills": [],
        "agents": ["general-purpose", "web-fetch"], "plugins": [], "session_id": "fake-reader"}
SEEN = []          # every popen call made through `popen` in this test process: (cmd, kwargs without stdin/stdout/stderr)


def popen(cmd, **kw):
    """The reader's Popen, with the fake in place of the program."""
    SEEN.append((list(cmd), {k: v for k, v in kw.items() if k not in ("stdin", "stdout", "stderr")}))
    return subprocess.Popen([sys.executable, FAKE, *cmd[1:]], **kw)


def result(text: str, **kw) -> dict:
    ev = {"type": "result", "subtype": "success", "is_error": False, "result": text, "num_turns": 2, "duration_ms": 10,
          "duration_api_ms": 10, "total_cost_usd": 0.02, "session_id": "fake-reader",
          "usage": {"input_tokens": 10, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 10, "output_tokens": 40},
          "modelUsage": {"claude-sonnet": {"costUSD": 0.02, "outputTokens": 40, "webSearchRequests": 1}}}
    ev.update(kw)
    return ev


def tool_use(name: str, inp: dict, tid: str, mid: str = "msg_1") -> dict:
    return {"type": "assistant", "message": {"id": mid, "role": "assistant", "content": [{"type": "tool_use", "id": tid, "name": name, "input": inp}]}}


def tool_result(tid: str, text: str, is_error: bool = False) -> dict:
    return {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": text, "is_error": is_error}]}}


def text(t: str, mid: str = "msg_9") -> dict:
    return {"type": "assistant", "message": {"id": mid, "role": "assistant", "content": [{"type": "text", "text": t}]}}


def out(ev: dict) -> None:
    sys.stdout.write(json.dumps(ev) + "\n")
    sys.stdout.flush()


def _flag(name: str):
    try:
        return sys.argv[sys.argv.index(name) + 1]
    except (ValueError, IndexError):
        return None


def run_hook(settings: dict, url: str, n: int) -> None:
    cmd = settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
    payload = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "WebFetch", "tool_input": {"url": url, "prompt": "x"}})
    p = subprocess.run(shlex.split(cmd), input=payload, capture_output=True, text=True, timeout=30)
    tid = f"hook_{n}"
    out(tool_use("WebFetch", {"url": url, "prompt": "x"}, tid, mid=f"msg_h{n}"))
    out(tool_result(tid, "hook refused" if p.returncode == 2 else "a page's answer", is_error=p.returncode == 2))


def main() -> int:
    settings_path = _flag("--settings")
    run_dir = os.path.dirname(settings_path)
    stdin = sys.stdin.read()
    cwd = os.getcwd()
    with open(os.path.join(run_dir, "fake-seen.json"), "w") as f:
        json.dump({"argv": sys.argv[1:], "env": dict(os.environ), "cwd": cwd, "cwd_list": sorted(os.listdir(cwd)), "stdin": stdin}, f)
    script = json.load(open(os.path.join(run_dir, "fake-reader.json")))
    settings = json.load(open(settings_path))
    init = script.get("init", {})
    if init is not False:
        out(dict(INIT, **(init or {})))
    if script.get("mode") == "hang":
        if script.get("grandchild"):
            child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
            with open(script["grandchild"], "w") as f:
                f.write(str(child.pid))
        while True:
            time.sleep(60)
    for n, ev in enumerate(script.get("events") or []):
        if "sleep" in ev and len(ev) == 1:
            time.sleep(float(ev["sleep"]))
        elif "stderr" in ev and len(ev) == 1:
            sys.stderr.write(str(ev["stderr"]) + "\n")
            sys.stderr.flush()
        elif "big" in ev and len(ev) == 1:
            chunk = "x" * 1_000_000
            for _ in range(int(ev["big"]) // len(chunk)):
                sys.stdout.write(chunk)
            sys.stdout.write("\n")
            sys.stdout.flush()
        elif "hook" in ev and len(ev) == 1:
            run_hook(settings, ev["hook"], n)
        else:
            out(ev)
    return int(script.get("exit") or 0)


if __name__ == "__main__":
    sys.exit(main())
