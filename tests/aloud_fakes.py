"""In-process stand-ins for Review aloud's assistant tests (stage 4, task 7). `FakeClaude` is a `popen_` for
`runner.KeptOpen`: each process it makes speaks the stream-json protocol from a list of steps per turn, and a step may call
Python between two events (a real review tool through the aloud MCP server's dispatch, a press on the session row), which a
real subprocess (tests/fake_claude.py) cannot. Never Claude, never a network.

    fake = FakeClaude([turn, turn, ...], tools=[...])        # one entry per user line, across every process it starts
    Assistant(db, cfg_fn, clips_fn, voice_fn, popen_=fake, killpg_=fake.killpg)

A turn is a list of steps, each a dict:
  {"delta": text}          a text delta (a message_start first when a new message begins)
  {"text": text}           a whole text block as an `assistant` event (no partial messages)
  {"sleep": s}             a pause
  {"call": fn}             fn() run between two events (a press, a write the test makes)
  {"tool": name, "input": {...}, "run": fn}   a tool_use event; fn() -> (text, is_error) is the tool's result (default "{}");
                           each call has an id of its own (`toolu_<n>`, or the step's "id"), and its result names it
  {"tools": [tool step, ...], "order": [i, ...]}   several tool_use blocks in ONE assistant message, their results in
                           `order` (default as listed), as the real CLI writes parallel calls
  {"usage": {...}}         a model call's counts as the stream carries them (`message_start.message.usage`, Anthropic's
                           names: input_tokens, cache_read_input_tokens, cache_creation_input_tokens, output_tokens)
  {"result": {...}}        the result event; `total` sets the cumulative total_cost_usd (default + 0.0016)
  {"hang": True}           nothing more until the process is killed
  {"auth": True}           the dead-login result, then exit 1
  {"crash": True}          exit 3 at once
  {"init": False | dict}   (as the first step) no init this turn, or an init with these fields
A turn with no entry left answers "Fine." Every line written to a process is kept in `lines` (decoded JSON), every command in
`cmds`, every environment in `envs`."""
from __future__ import annotations

import itertools
import json
import queue
import signal
import threading
import time

import factotum.mcp_server as M

TOOLS = ["mcp__factotum__" + t for t in M.ASSISTANT_TOOLS]
_PIDS = itertools.count(980001)
_TOOL_IDS = itertools.count(1)


def ev_init(**kw) -> dict:
    ev = {"type": "system", "subtype": "init", "session_id": "fake", "mcp_servers": [{"name": "factotum", "status": "connected"}], "tools": list(TOOLS)}
    ev.update(kw)
    return ev


class _Out:
    """stdout: lines put by the process's thread, read by KeptOpen's reader until EOF."""

    def __init__(self):
        self.q: queue.Queue = queue.Queue()
        self.closed = False

    def put(self, ev) -> None:
        self.q.put(None if ev is None else json.dumps(ev) + "\n")

    def __iter__(self):
        while True:
            line = self.q.get()
            if line is None:
                return
            yield line

    def close(self):
        self.closed = True


class _In:
    def __init__(self, proc):
        self.proc = proc
        self.buf = ""
        self.closed = False

    def write(self, s: str) -> int:
        if self.closed or self.proc.returncode is not None:
            raise BrokenPipeError("closed")
        self.buf += s
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            self.proc.inbox.put(line)
        return len(s)

    def flush(self) -> None:
        pass

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            self.proc.inbox.put(None)


class FakeProc:
    def __init__(self, fake: "FakeClaude", cmd, env):
        self.fake, self.cmd, self.env = fake, list(cmd), dict(env or {})
        self.pid = next(_PIDS)
        self.returncode = None
        self.killed = threading.Event()
        self.ended = threading.Event()
        self.inbox: queue.Queue = queue.Queue()
        self.stdout = _Out()
        self.stdin = _In(self)
        self.total = 0.0
        self.thread = threading.Thread(target=self._run, daemon=True, name="fake-claude")
        self.thread.start()

    # --- what KeptOpen calls --------------------------------------------------------------------------------------

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        if not self.ended.wait(timeout):
            import subprocess
            raise subprocess.TimeoutExpired(self.cmd, timeout)
        return self.returncode

    def kill(self):
        self._end(-signal.SIGKILL)

    # --- the process ------------------------------------------------------------------------------------------------

    def _end(self, rc: int) -> None:
        if self.returncode is None:
            self.returncode = rc
            self.killed.set()
            self.stdout.put(None)
            self.ended.set()

    def _sleep(self, s: float) -> bool:
        """False when killed meanwhile."""
        return not self.killed.wait(s)

    def _run(self) -> None:
        while self.returncode is None:
            try:
                line = self.inbox.get(timeout=0.05)
            except queue.Empty:
                continue
            if line is None:
                self._end(0)
                return
            try:
                self.fake.lines.append(json.loads(line))
            except ValueError:
                self.fake.lines.append(line)
            steps = self.fake.next_turn()
            self._turn(steps)

    def _turn(self, steps: list) -> None:
        steps = list(steps)
        first = steps[0] if steps else {}
        if "init" in first and len(first) == 1:
            steps.pop(0)
            if first["init"] is not False:
                self.stdout.put(ev_init(**first["init"]) if isinstance(first["init"], dict) else ev_init())
        else:
            self.stdout.put(ev_init())
        in_msg = False
        for st in steps:
            if self.returncode is not None:
                return
            if "sleep" in st:
                if not self._sleep(float(st["sleep"])):
                    return
            elif "call" in st:
                st["call"]()
            elif "delta" in st:
                if not in_msg:
                    self.stdout.put({"type": "stream_event", "event": {"type": "message_start", "message": {"id": "m"}}})
                    self.stdout.put({"type": "stream_event", "event": {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}})
                    in_msg = True
                self.stdout.put({"type": "stream_event", "event": {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": st["delta"]}}})
            elif "text" in st:
                self.stdout.put({"type": "assistant", "message": {"content": [{"type": "text", "text": st["text"]}]}})
            elif "tool" in st or "tools" in st:
                calls = [dict(c, id=c.get("id") or f"toolu_{next(_TOOL_IDS)}") for c in (st["tools"] if "tools" in st else [st])]
                self.stdout.put({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": c["id"], "name": "mcp__factotum__" + c["tool"],
                                                                               "input": c.get("input") or {}} for c in calls]}})
                for i in st.get("order") or range(len(calls)):
                    c = calls[i]
                    text, err = c["run"]() if c.get("run") else ("{}", False)
                    self.fake.tool_results.append((c["tool"], text, err))
                    self.stdout.put({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": c.get("result_id", c["id"]),
                                                                              "content": [{"type": "text", "text": text}], "is_error": bool(err)}]}})
                in_msg = False
            elif "usage" in st:
                self.stdout.put({"type": "stream_event", "event": {"type": "message_start", "message": {"id": f"msg_{next(_TOOL_IDS)}", "usage": dict(st["usage"])}}})
                in_msg = False
            elif "result" in st:
                r = dict(st["result"])
                self.total = float(r.pop("total", self.total + 0.0016))
                ev = {"type": "result", "subtype": "success", "is_error": False, "result": r.pop("text", ""), "num_turns": 1,
                      "duration_ms": 500, "duration_api_ms": 500, "total_cost_usd": self.total,
                      "usage": {"input_tokens": 2, "cache_read_input_tokens": 11000, "cache_creation_input_tokens": 100, "output_tokens": 20}}
                ev.update(r)
                self.stdout.put(ev)
                return
            elif st.get("hang"):
                self.killed.wait()
                return
            elif st.get("auth"):
                self.stdout.put({"type": "result", "subtype": "success", "is_error": True, "result": "Not logged in · Please run /login",
                                 "total_cost_usd": 0})
                self._end(1)
                return
            elif st.get("crash"):
                self._end(3)
                return
        self.stdout.put({"type": "result", "subtype": "success", "is_error": False, "result": "", "num_turns": 1, "total_cost_usd": self.total,
                         "usage": {"input_tokens": 1, "output_tokens": 1}})


class FakeClaude:
    def __init__(self, turns: list | None = None):
        self.turns = list(turns or [])
        self.lines: list = []
        self.cmds: list = []
        self.envs: list = []
        self.kws: list = []
        self.procs: list[FakeProc] = []
        self.tool_results: list = []
        self._lock = threading.Lock()

    def next_turn(self) -> list:
        with self._lock:
            return self.turns.pop(0) if self.turns else [{"delta": "Fine."}, {"result": {}}]

    def __call__(self, cmd, **kw) -> FakeProc:
        if kw.get("encoding") != "utf-8" or kw.get("errors") != "replace" or not kw.get("start_new_session"):
            raise AssertionError(f"KeptOpen's keywords changed: {sorted(kw)}")
        self.cmds.append(list(cmd))
        self.envs.append(dict(kw.get("env") or {}))
        self.kws.append(kw)
        p = FakeProc(self, cmd, kw.get("env"))
        self.procs.append(p)
        return p

    def killpg(self, pid, sig) -> None:
        for p in self.procs:
            if p.pid == pid:
                p.kill()
                return
        raise ProcessLookupError(pid)

    def alive(self) -> list[FakeProc]:
        return [p for p in self.procs if p.returncode is None]


class FakeClips:
    """A `clips_fn()` result: records each text requested, answers ids."""

    def __init__(self):
        self.texts: list[str] = []
        self.at: list[float] = []
        self.fronts: list[bool] = []

    def request(self, texts, voice, front=False):
        self.texts += list(texts)
        self.at += [time.monotonic()] * len(texts)
        self.fronts += [bool(front)] * len(texts)
        return [f"c{len(self.texts) - len(texts) + i}" for i in range(len(texts))]
