"""The runner's kept-open mode (Review aloud, stage 4): one `claude` process for a session, one user line per turn, that
turn's events read with a deadline, that turn's own cost, a clean end. The process is tests/fake_claude.py, a real
subprocess speaking the same stream-json protocol, so the pipes, the reader thread and the process group are real."""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from factotum.claude import runner

FAKE = Path(__file__).with_name("fake_claude.py")
FACTOTUM_MCP = {"factotum": {"command": "python", "args": ["-m", "factotum", "mcp"]}}


def _gone(pid: int) -> bool:
    """No such process, or a zombie (reaped soon by whoever is its parent now)."""
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0] == "Z"
    except (FileNotFoundError, ProcessLookupError, IndexError):
        return True


def _fakes_alive() -> list[int]:
    """Children of this test process that are fake_claude.py and still running."""
    me, found = os.getpid(), []
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            with open(f"/proc/{d}/stat") as f:
                stat = f.read().rsplit(")", 1)[1].split()
            with open(f"/proc/{d}/cmdline", "rb") as f:
                cmd = f.read()
        except OSError:
            continue
        if int(stat[1]) == me and stat[0] != "Z" and b"fake_claude.py" in cmd:
            found.append(int(d))
    return found


@pytest.fixture
def kept(tmp_path):
    """kept(turns, init=…, mcp=False, **script) → a KeptOpen on the fake. Every one is ended after the test, and none may be
    left running (a fake that outlives its test fails it)."""
    made = []

    def make(turns, *, mcp=False, init=None, start=None, ignore_eof=False, killpg_=os.killpg):
        script = {"turns": turns, "log": str(tmp_path / f"stdin-{len(made)}.log"), "ignore_eof": ignore_eof}
        if init is not None:
            script["init"] = init
        elif mcp:
            script["init"] = {"mcp_servers": [{"name": "factotum", "status": "connected"}], "tools": ["mcp__factotum__task_get"]}
        if start:
            script["start"] = start
        path = tmp_path / f"script-{len(made)}.json"
        path.write_text(json.dumps(script))
        cmd = [sys.executable, str(FAKE), "--model", "sonnet", "--mcp-config",
               json.dumps({"mcpServers": FACTOTUM_MCP if mcp else {}})]
        env = dict(os.environ, FAKE_CLAUDE_SCRIPT=str(path))
        k = runner.KeptOpen(cmd, env=env, cwd=str(tmp_path), stderr_path=str(tmp_path / f"stderr-{len(made)}.txt"), killpg_=killpg_)
        k.log = Path(script["log"])
        made.append(k)
        return k
    yield make
    left = [k.pid for k in made if k.alive]
    for k in made:
        k.kill()
    assert not left, f"a fake was left running: {left}"
    end = time.monotonic() + 2
    while _fakes_alive() and time.monotonic() < end:
        time.sleep(0.05)
    assert not _fakes_alive()


def text_ev(t):
    return {"type": "stream_event", "event": {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": t}}}


START = {"type": "stream_event", "event": {"type": "message_start", "message": {"id": "m1"}}}


def block(*content):
    return {"type": "assistant", "message": {"content": list(content)}}


def res(text, **kw):
    ev = {"type": "result", "subtype": "success", "is_error": False, "result": text, "num_turns": 1, "duration_ms": 500,
          "duration_api_ms": 500, "total_cost_usd": 0.0016,
          "usage": {"input_tokens": 2, "cache_read_input_tokens": 11252, "cache_creation_input_tokens": 121, "output_tokens": 4}}
    ev.update(kw)
    return ev


# --- the command ----------------------------------------------------------------------------------------------------

def test_kept_command_is_the_measured_one():
    cfg = {"claude": {"binary": "/x/claude"}}
    allowed = ["mcp__factotum__task_get", "mcp__factotum__review_apply"]
    cmd = runner.kept_command(cfg, "aloud_turn", allowed_tools=allowed, mcp_servers=FACTOTUM_MCP)
    disallowed = ",".join("mcp__factotum__" + t for t in runner.DISALLOWED_KEPT)
    assert cmd == ["/x/claude", "-p", "--model", "sonnet", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
                   "--include-partial-messages", "--max-budget-usd", "1.0", "--permission-mode", "default", "--setting-sources", "",
                   "--disable-slash-commands", "--strict-mcp-config", "--mcp-config",
                   json.dumps({"mcpServers": FACTOTUM_MCP}, separators=(",", ":")), "--tools", "",
                   "--allowedTools", "mcp__factotum__task_get", "--disallowedTools", disallowed]
    for flag in ("--bare", "--resume", "--max-turns"):
        assert flag not in cmd
    assert sum("review_apply" in part for part in cmd) == 1 and "mcp__factotum__review_apply" in cmd[-1]
    assert runner.DISALLOWED_KEPT == ("review_start", "review_apply", "apply_changes", "stage_changes", "mail_draft_new", "mail_draft_reply")
    assert (runner.BUDGETS_USD["aloud_turn"], runner.TIMEOUTS_S["aloud_turn"], runner.MODELS["aloud_turn"]) == (1.00, 60, "sonnet")
    mine = runner.kept_command({"claude": {"models": {"aloud_turn": "haiku"}}}, "aloud_turn", allowed_tools=[], mcp_servers={},
                               budget_usd=0.25)
    assert mine[mine.index("--model") + 1] == "haiku" and mine[mine.index("--max-budget-usd") + 1] == "0.25"
    assert mine[mine.index("--allowedTools") + 1] == "" and mine[mine.index("--mcp-config") + 1] == '{"mcpServers":{}}'


# --- turns ----------------------------------------------------------------------------------------------------------

def test_two_turns_on_one_process(kept):
    k = kept([{"events": [START, text_ev("first"), block({"type": "text", "text": "first"}), res("first")]},
              {"events": [START, text_ev("second"), block({"type": "text", "text": "second"}), res("second")]}])
    pid = k.pid
    a = k.turn("one", deadline_s=10)
    b = k.turn("two", deadline_s=10)
    assert (a.ok, a.text, b.ok, b.text) == (True, "first", True, "second")
    assert k.pid == pid and k.alive
    lines = [json.loads(x) for x in k.log.read_text().splitlines()]
    assert lines == [{"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": t}]}} for t in ("one", "two")]
    assert k.close() == 0 and not k.alive


def se(kind, **kw):
    return {"type": "stream_event", "event": dict(kw, type=kind)}


def test_deltas_and_blocks_are_not_doubled(kept):
    # the first turn in the order the CLI wrote it in the paid check (2026-11-21, claude 2.1.319): a status line after the init,
    # the `assistant` block between the last delta and content_block_stop, a rate-limit event before the result
    real = [{"type": "system", "subtype": "status"}, START, se("content_block_start", index=0, content_block={"type": "text", "text": ""}),
            text_ev("Hello. "), text_ev("There."), block({"type": "text", "text": "Hello. There."}), se("content_block_stop", index=0),
            se("message_delta", delta={"stop_reason": "end_turn"}), se("message_stop"), {"type": "rate_limit_event", "rate_limit_info": {}},
            res("Hello. There.")]
    k = kept([{"events": real},
              {"events": [block({"type": "text", "text": "Only a block."}), res("Only a block.")]}])
    seen = []
    a = k.turn("hi", deadline_s=10, on_event=seen.append)
    assert a.text == "Hello. There." and a.first_text_ms is not None and a.first_text_ms <= a.ms
    assert [e for e in seen if e["type"] == "text"] == [{"type": "text", "text": "Hello. "}, {"type": "text", "text": "There."}]
    b = k.turn("again", deadline_s=10)
    assert b.ok and b.text == "Only a block."
    k.close()


def test_a_tool_call_its_result_and_a_second_message(kept):
    tool = block({"type": "tool_use", "id": "toolu_01A", "name": "mcp__factotum__task_get", "input": {"task_id": 7}})
    out = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_01A", "content": [{"type": "text", "text": '{"id": 7}'}],
                                                    "is_error": False}]}}
    second = {"type": "stream_event", "event": {"type": "message_start", "message": {"id": "m2"}}}
    k = kept([{"events": [START, text_ev("Looking."), block({"type": "text", "text": "Looking."}), tool, out,
                          second, text_ev("Found it."), block({"type": "text", "text": "Found it."}), res("Found it.", num_turns=2)]}], mcp=True)
    seen = []

    def boom(ev):
        seen.append(ev)
        raise RuntimeError("a listener that went away")
    t = k.turn("find 7", deadline_s=10, on_event=boom)
    assert t.ok and t.text == "Looking.\nFound it."
    assert "".join(e["text"] for e in seen if e["type"] == "text") == t.text        # what was passed on is the text, separator included
    assert seen[0] == {"type": "init", "ok": True}
    assert {"type": "tool", "id": "toolu_01A", "name": "task_get", "input": {"task_id": 7}} in seen          # A6: the call's id, and
    assert {"type": "tool_result", "id": "toolu_01A", "text": '{"id": 7}', "is_error": False} in seen     # its result names it
    assert {e["type"] for e in seen} == {"init", "text", "tool", "tool_result"}
    assert t.usage.turns == 2
    k.close()


def test_each_turn_has_its_own_cost(kept):
    since = lambda c: {"claude-sonnet-5-5": {"inputTokens": 2, "outputTokens": 4, "costUSD": c}}
    k = kept([{"events": [res("a", total_cost_usd=0.0475, duration_api_ms=1800,
                              model_usage_since_last_result={"claude-sonnet-5-5": {"costUSD": 0.0472049},
                                                             "claude-haiku-5-5": {"outputTokens": 272, "costUSD": 0.0002951}})]},
              {"events": [res("b", total_cost_usd=0.0491, duration_api_ms=2438, model_usage_since_last_result=since(0.0016))]},
              {"events": [res("c", total_cost_usd=0.0507, duration_api_ms=3000)]}])
    a, b, c = (k.turn(x, deadline_s=10) for x in "abc")
    assert a.cost_usd == pytest.approx(0.0475) and a.usage.model == "claude-sonnet-5-5" and a.usage.api_ms == 1800
    assert b.cost_usd == pytest.approx(0.0016) and b.usage.api_ms == 638
    assert c.cost_usd == pytest.approx(0.0016) and c.usage.model == "sonnet"          # no per-turn key: the difference, the model asked for
    assert (b.usage.input_tokens, b.usage.cache_read_tokens, b.usage.cache_write_tokens, b.usage.output_tokens, b.usage.known) == (2, 11252, 121, 4, True)
    k.close()


def test_turn_usage_reads_one_event():
    ev = res("x", total_cost_usd=0.06, duration_api_ms=900, num_turns=2)
    u, cost = runner.turn_usage(ev, {"total_cost_usd": 0.05, "duration_api_ms": 400}, "sonnet")
    assert cost == pytest.approx(0.01) and u.api_ms == 500 and u.turns == 2 and u.model == "sonnet"
    u, cost = runner.turn_usage({"type": "result", "total_cost_usd": "x"}, {}, None)       # nothing usable: zeros, never a raise
    assert cost == 0 and u.known and u.input_tokens == 0


# --- what ends a process --------------------------------------------------------------------------------------------

def test_a_process_with_a_built_in_tool_is_ended(kept):
    k = kept([{"events": [res("never")]}], mcp=True,
             init={"mcp_servers": [{"name": "factotum", "status": "connected"}], "tools": ["Bash", "mcp__factotum__task_get"]})
    seen = []
    t = k.turn("hi", deadline_s=10, on_event=seen.append)
    assert t.tools_failed and not t.ok and seen == [{"type": "init", "ok": False}]
    assert t.usage.known is False
    assert not k.alive


def test_a_built_in_tool_without_any_server_ends_it_too(kept):
    k = kept([{"events": [res("never")]}], init={"mcp_servers": [], "tools": ["Read"]})
    t = k.turn("hi", deadline_s=10)
    assert t.tools_failed and not k.alive


def test_an_init_with_no_tool_list_is_not_trusted():
    assert runner.kept_init_ok({"type": "system", "subtype": "init", "mcp_servers": []}, set()) is False
    assert runner.kept_init_ok({"type": "system", "subtype": "init", "mcp_servers": [], "tools": []}, set()) is True
    ok = {"type": "system", "subtype": "init", "mcp_servers": [{"name": "factotum", "status": "connected"}], "tools": ["mcp__factotum__x"]}
    assert runner.kept_init_ok(ok, {"factotum"}) is True
    assert runner.kept_init_ok(dict(ok, mcp_servers=[{"name": "factotum", "status": "pending"}]), {"factotum"}) is False
    assert runner.kept_init_ok(dict(ok, tools=["mcp__other__x"]), {"factotum"}) is False


def test_tools_that_did_not_connect_end_it(kept):
    k = kept([{"mode": "mcp_failed"}], mcp=True)
    t = k.turn("hi", deadline_s=10)
    assert t.tools_failed and not t.ok and not t.timed_out
    assert not k.alive


def test_a_dead_login_is_said(kept):
    k = kept([{"mode": "auth"}])
    t = k.turn("hi", deadline_s=10)
    assert not t.ok and t.auth_failed and "Not logged in" in t.error
    end = time.monotonic() + 2
    while k.alive and time.monotonic() < end:
        time.sleep(0.02)
    assert not k.alive
    again = k.turn("hi", deadline_s=1)                          # a turn on a process that has ended answers at once
    assert again.closed and not again.ok


def test_a_crash_is_closed(kept):
    k = kept([{"mode": "crash"}])
    t = k.turn("hi", deadline_s=10)
    assert t.closed and not t.ok and not t.timed_out and "something broke" in t.error and t.usage.known is False
    assert not k.alive


def test_a_hung_turn_is_killed_at_its_deadline(kept, tmp_path):
    pidfile = tmp_path / "grandchild.pid"
    killed = []

    def killpg_(pid, sig):
        killed.append((pid, sig))
        os.killpg(pid, sig)
    k = kept([{"mode": "hang", "grandchild": str(pidfile)}], killpg_=killpg_)
    pid = k.pid
    t0 = time.monotonic()
    t = k.turn("hi", deadline_s=0.5)
    took = time.monotonic() - t0
    assert t.timed_out and not t.ok and t.usage.known is False and t.cost_usd == 0
    assert 0.4 < took < 2.5
    assert (pid, signal.SIGKILL) in killed
    end = time.monotonic() + 2
    grand = int(pidfile.read_text())
    while not (_gone(pid) and _gone(grand)) and time.monotonic() < end:
        time.sleep(0.05)
    assert _gone(pid) and _gone(grand), "the group was not killed"


def test_close_ends_the_process_by_closing_stdin(kept):
    k = kept([{"events": [res("ok")]}])
    assert k.turn("a", deadline_s=10).ok
    t0 = time.monotonic()
    assert k.close(wait_s=2) == 0 and time.monotonic() - t0 < 2 and not k.alive
    assert k.close() == 0                                        # a second close is harmless


def test_close_kills_a_process_that_ignores_the_end_of_stdin(kept):
    k = kept([{"events": [res("ok")]}], ignore_eof=True)
    assert k.turn("a", deadline_s=10).ok
    t0 = time.monotonic()
    rc = k.close(wait_s=0.5)
    assert time.monotonic() - t0 < 3 and rc == -signal.SIGKILL and not k.alive


def test_events_left_from_a_turn_are_not_carried_into_the_next(kept):
    k = kept([{"events": [res("first"), block({"type": "text", "text": "stray"}), {"type": "result", "subtype": "success", "result": "stray"}]},
              {"events": [{"sleep": 0.2}, block({"type": "text", "text": "second"}), res("second")]}])
    assert k.turn("one", deadline_s=10).text == "first"
    time.sleep(0.3)                                              # the strays are on the queue now
    assert k.turn("two", deadline_s=10).text == "second"
    k.close()


def test_an_init_that_arrives_between_turns_is_checked(kept):
    bad = {"type": "system", "subtype": "init", "mcp_servers": [], "tools": ["WebFetch"]}
    k = kept([{"events": [res("first"), bad]}, {"events": [res("never")]}])
    assert k.turn("one", deadline_s=10).ok
    time.sleep(0.3)
    t = k.turn("two", deadline_s=10)
    assert t.tools_failed and not k.alive
    assert len(k.log.read_text().splitlines()) == 1             # nothing was written to a process that listed a built-in tool


def test_a_bad_line_is_dropped(kept):
    k = kept([{"events": [{"raw": "not json"}, {"raw": "[1, 2]"}, block({"type": "text", "text": "fine"}), res("fine")]}])
    assert k.turn("x", deadline_s=10).text == "fine"
    k.close()


def test_an_error_result_is_not_ok_and_keeps_its_cost(kept):
    k = kept([{"events": [res("Exceeded budget", subtype="error_max_budget_usd", is_error=True, total_cost_usd=0.9)]}])
    t = k.turn("x", deadline_s=10)
    assert not t.ok and not t.auth_failed and "Exceeded budget" in t.error and t.cost_usd == pytest.approx(0.9)
    k.close()


def test_a_missing_binary_is_a_closed_turn(tmp_path):
    k = runner.KeptOpen([str(tmp_path / "no-such-claude")], env=dict(os.environ), cwd=str(tmp_path), stderr_path=str(tmp_path / "e.txt"))
    assert not k.alive and k.pid is None
    t = k.turn("x", deadline_s=1)
    assert t.closed and not t.ok and t.error.startswith("claude binary not found")
    assert runner.unavailable(runner.RunResult(False, None, "", 0, 0, error=t.error)) == "missing"
    assert k.close() is None
    k.kill()


def test_a_long_line_is_written_whole(kept):
    k = kept([{"events": [res("ok")]}])
    long = "é" + "x" * (runner.KEPT_INLINE_WRITE * 30)                # past the pipe's buffer: written on a thread with the deadline
    assert k.turn(long, deadline_s=10).ok
    assert json.loads(k.log.read_text(encoding="utf-8"))["message"]["content"][0]["text"] == long
    k.close()


# --- task 7's hardenings (A2) and the block boundary (A5) -----------------------------------------------------------

def test_a_result_on_a_process_that_never_showed_an_ok_init_is_refused(kept):
    k = kept([{"init": False, "events": [block({"type": "text", "text": "From thin air."}), res("From thin air.")]}])
    seen = []
    t = k.turn("hi", deadline_s=10, on_event=seen.append)
    assert t.tools_failed and not t.ok and "init" in t.error
    assert not k.alive


def test_an_init_seen_on_an_earlier_turn_counts(kept):
    k = kept([{"events": [res("first")]}, {"init": False, "events": [res("second")]}])
    assert k.turn("one", deadline_s=10).ok
    t = k.turn("two", deadline_s=10)
    assert t.ok and t.text == "second"
    k.close()


def test_an_error_result_with_no_init_keeps_its_own_cause(kept):
    k = kept([{"mode": "auth"}])                                  # the dead login writes no init: still a dead login
    t = k.turn("hi", deadline_s=10)
    assert t.auth_failed and not t.tools_failed


def test_the_factotum_server_must_list_one_of_its_tools(kept):
    ok = {"type": "system", "subtype": "init", "mcp_servers": [{"name": "factotum", "status": "connected"}], "tools": []}
    assert runner.kept_init_ok(ok, {"factotum"}) is False                       # connected with nothing: the model answers from thin air
    assert runner.kept_init_ok(dict(ok, tools=["mcp__factotum__task_get"]), {"factotum"}) is True
    assert runner.kept_init_ok(dict(ok, mcp_servers=[], tools=[]), set()) is True
    k = kept([{"events": [res("never")]}], mcp=True, init={"mcp_servers": [{"name": "factotum", "status": "connected"}], "tools": []})
    t = k.turn("hi", deadline_s=10)
    assert t.tools_failed and not k.alive


def test_a_slow_listener_cannot_stretch_a_turn(kept):
    many = block(*({"type": "text", "text": f"Part {i}."} for i in range(8)))
    k = kept([{"events": [many, res("done")]}])

    def slow(ev):
        if ev["type"] == "text":
            time.sleep(0.2)
    t0 = time.monotonic()
    t = k.turn("hi", deadline_s=0.5, on_event=slow)
    took = time.monotonic() - t0
    assert t.timed_out and not t.ok
    assert took < 1.2, took                                       # checked after each call, not after the whole event (8 × 0.2 s)


def test_two_text_blocks_of_one_message_are_two_lines(kept):
    ev = [START, se("content_block_start", index=0, content_block={"type": "text", "text": ""}), text_ev("First."),
          se("content_block_stop", index=0), se("content_block_start", index=1, content_block={"type": "text", "text": ""}),
          text_ev("Second."), se("content_block_stop", index=1), block({"type": "text", "text": "First."}, {"type": "text", "text": "Second."}),
          res("First.Second.")]
    k = kept([{"events": ev}])
    seen = []
    t = k.turn("hi", deadline_s=10, on_event=seen.append)
    assert t.text == "First.\nSecond."
    assert "".join(e["text"] for e in seen if e["type"] == "text") == t.text
    k.close()


# --- the whole-stage fix pass: one turn at a time, a kill or a close from another thread (A3), ids (A6), usage (A7) ----------

def _in_thread(fn):
    import threading
    box = {}
    th = threading.Thread(target=lambda: box.update(out=fn()), daemon=True)
    th.start()
    return th, box


def test_a_second_turn_while_one_runs_is_busy(kept):
    k = kept([{"mode": "hang"}])
    th, box = _in_thread(lambda: k.turn("first", deadline_s=1.5))
    time.sleep(0.3)
    t0 = time.monotonic()
    t = k.turn("second", deadline_s=0.3)
    assert not t.ok and t.error.startswith("busy") and time.monotonic() - t0 < 1
    th.join(5)
    assert box["out"].timed_out
    assert len(k.log.read_text().splitlines()) == 1             # the second line was never written


def test_a_kill_from_another_thread_ends_a_turn_at_once(kept):
    k = kept([{"mode": "hang"}])
    th, box = _in_thread(lambda: k.turn("first", deadline_s=30))
    time.sleep(0.3)
    t0 = time.monotonic()
    k.kill()
    th.join(5)
    assert not th.is_alive() and time.monotonic() - t0 < runner.KEPT_KILL_WAIT_S + runner.KEPT_JOIN_S + 1
    assert box["out"].closed and not box["out"].ok and not k.alive


def test_a_close_during_a_turn_ends_it(kept):
    k = kept([{"mode": "hang"}])
    th, box = _in_thread(lambda: k.turn("first", deadline_s=30))
    time.sleep(0.3)
    k.close(wait_s=0.3)
    th.join(5)
    assert not th.is_alive() and box["out"].closed and not k.alive


def test_parallel_tool_calls_and_their_results_carry_ids(kept):
    calls = block({"type": "tool_use", "id": "toolu_A", "name": "mcp__factotum__task_get", "input": {"task_id": 1}},
                  {"type": "tool_use", "id": "toolu_B", "name": "mcp__factotum__task_get", "input": {"task_id": 2}})
    out = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_B", "content": "two"},
                                                   {"type": "tool_result", "tool_use_id": "toolu_A", "content": "one"},
                                                   {"type": "tool_result", "content": "nobody's"}]}}
    k = kept([{"events": [START, calls, out, res("ok")]}], mcp=True)
    seen = []
    assert k.turn("x", deadline_s=10, on_event=seen.append).ok
    assert [(e["id"], e["input"]["task_id"]) for e in seen if e["type"] == "tool"] == [("toolu_A", 1), ("toolu_B", 2)]
    assert [(e["id"], e["text"]) for e in seen if e["type"] == "tool_result"] == [("toolu_B", "two"), ("toolu_A", "one"), (None, "nobody's")]
    k.close()


def test_usage_is_passed_on_as_it_streams(kept):
    """A7: message_start's usage and message_delta's, merged per model call, Anthropic's names made Usage's."""
    ev = [se("message_start", message={"id": "msg_1", "usage": {"input_tokens": 3, "cache_read_input_tokens": 100,
                                                                 "cache_creation_input_tokens": 50, "output_tokens": 1}}),
          text_ev("Hi."), se("message_delta", delta={"stop_reason": "end_turn"}, usage={"output_tokens": 40}),
          se("message_start", message={"id": "msg_2", "usage": {"input_tokens": 2, "cache_read_input_tokens": 150, "output_tokens": 1}}),
          {"sleep": 5}]
    k = kept([{"events": ev}])
    seen = []
    t = k.turn("x", deadline_s=1.0, on_event=seen.append)
    assert t.timed_out
    u = [e for e in seen if e["type"] == "usage"]
    assert u[0] == {"type": "usage", "message": "msg_1", "input_tokens": 3, "cache_read_tokens": 100, "cache_write_tokens": 50, "output_tokens": 1}
    assert u[1]["message"] == "msg_1" and u[1]["output_tokens"] == 40 and u[1]["input_tokens"] == 3
    assert u[2] == {"type": "usage", "message": "msg_2", "input_tokens": 2, "cache_read_tokens": 150, "cache_write_tokens": 0, "output_tokens": 1}


# --- Part 5, task 7: the fake's serve_mcp mode, as tools/aloud_restart.py runs it ------------------------------------

STUB_SERVER = ("import json, os, sys\n"
               "open(sys.argv[1], 'w').write(json.dumps({'pid': os.getpid(), 'ppid': os.getppid(), 'mark': os.environ.get('STUB_MARK')}))\n"
               "sys.stdin.read()\n")


def test_serve_mcp_mode_starts_its_child(tmp_path):
    """In mode serve_mcp the fake reads --mcp-config and starts the factotum server's command, with that server's env laid
    over its own, as its own child whose stdin is a pipe it keeps; it prints the init and answers turns from `events`. When
    its stdin closes, even in the middle of a turn's events, it ends at once and so does the child (its stdin's end)."""
    info = tmp_path / "child.json"
    servers = {"factotum": {"command": sys.executable, "args": ["-I", "-c", STUB_SERVER, str(info)], "env": {"STUB_MARK": "from-config"}}}
    init = {"mcp_servers": [{"name": "factotum", "status": "connected"}], "tools": ["mcp__factotum__task_get"]}
    script = tmp_path / "script.json"
    script.write_text(json.dumps({"mode": "serve_mcp", "init": init,
                                  "turns": [{"events": [text_ev("One. "), res("One.")]},
                                            {"events": [text_ev("Two. "), {"sleep": 20}, text_ev("Three."), res("Two. Three.")]}]}))
    cmd = [sys.executable, str(FAKE), "--model", "sonnet", "--mcp-config", json.dumps({"mcpServers": servers})]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                         env=dict(os.environ, FAKE_CLAUDE_SCRIPT=str(script)), start_new_session=True)
    child = None
    try:
        deadline = time.monotonic() + 5
        while not (info.exists() and info.read_text()) and time.monotonic() < deadline:
            time.sleep(0.02)
        got = json.loads(info.read_text())                         # started before any turn: as a warm process's would be
        child = got["pid"]
        assert got["ppid"] == p.pid and got["mark"] == "from-config" and not _gone(child)
        p.stdin.write(json.dumps({"type": "user"}) + "\n")
        p.stdin.flush()
        first = [json.loads(p.stdout.readline()) for _ in range(3)]
        assert first[0]["type"] == "system" and first[0]["mcp_servers"] == init["mcp_servers"]
        assert first[1] == text_ev("One. ") and first[2]["type"] == "result"
        p.stdin.write(json.dumps({"type": "user"}) + "\n")
        p.stdin.flush()
        assert json.loads(p.stdout.readline())["type"] == "system"
        assert json.loads(p.stdout.readline()) == text_ev("Two. ")      # now in the turn's 20 s sleep
        assert not _gone(child)
        t0 = time.monotonic()
        p.stdin.close()
        p.wait(timeout=3)
        end = time.monotonic() + 3
        while not _gone(child) and time.monotonic() < end:
            time.sleep(0.02)
        assert _gone(child) and time.monotonic() - t0 < 3
    finally:
        if p.poll() is None:
            p.kill()
        if child is not None and not _gone(child):
            os.kill(child, signal.SIGKILL)
