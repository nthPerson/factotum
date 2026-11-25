"""The reader run (stage 4, Task 2): its command line, what it holds, its start check and watchdog, the timeout, and the
local-address hook. Every run here is tests/fake_reader.py, a real subprocess; no `claude`, no network, no real name resolved."""
import ast
import io
import json
import os
import signal
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

import pytest

import fake_reader as FR
from factotum import config as C
from factotum import outside, urlcheck
from factotum.claude import reader as R

CFG = {"claude": {"binary": "claude"}}
TODAY = date(2026, 11, 24)
PUBLIC = [(2, 1, 6, "", ("93.184.215.14", 0))]


def public_resolver(host, port, *a, **k):
    return PUBLIC


def loopback_resolver(host, port, *a, **k):
    return [(2, 1, 6, "", ("127.0.0.1", 0))]


def _gone(pid: int) -> bool:
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0] == "Z"
    except (FileNotFoundError, ProcessLookupError, IndexError):
        return True


def go(tmp_path, script, *, fetch=True, timeout_s=20, resolve=public_resolver, killpg_=os.killpg, question="when does the museum open",
       check=None):
    run_dir = tmp_path / "run"
    run_dir.mkdir(exist_ok=True)
    (run_dir / "fake-reader.json").write_text(json.dumps(script))
    chk = check or outside.reader_check(R.tools_for(fetch), resolve=resolve)
    res, events = R.run(CFG, outside.prompt(question, TODAY, fetch), run_dir=run_dir, model="sonnet", budget_usd=0.15, fetch=fetch,
                        timeout_s=timeout_s, check=chk, popen_=FR.popen, killpg_=killpg_)
    seen_path = run_dir / "fake-seen.json"
    seen = json.loads(seen_path.read_text()) if seen_path.exists() else None
    return res, events, seen


ANSWER = json.dumps({"findings": [{"claim": "The museum opens at ten on weekdays.", "url": "https://example.org/hours", "date": None,
                                   "confidence": "high", "others_disagree": False}], "answered": True})


def happy_events():
    return [FR.tool_use("WebFetch", {"url": "https://example.org/hours", "prompt": "hours"}, "t1"),
            FR.tool_result("t1", "Opens at ten."), FR.result(ANSWER)]


# --- the command line ---------------------------------------------------------------------------------------------------

def test_the_reader_command_is_exactly_the_design_line(tmp_path):
    s = str(tmp_path / "reader-settings.json")
    want = ["claude", "-p", "--model", "sonnet", "--output-format", "stream-json", "--verbose", "--max-budget-usd", "0.15", "--max-turns", "8",
            "--permission-mode", "default", "--permission-prompts", "none", "--setting-sources", "", "--disable-slash-commands",
            "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}', "--tools", "WebSearch,WebFetch", "--allowedTools",
            "WebSearch,WebFetch", "--settings", s]
    assert R.command(CFG, model="sonnet", budget_usd=0.15, fetch=True, settings_path=s) == want
    off = R.command(CFG, model="sonnet", budget_usd=0.15, fetch=False, settings_path=s)
    assert off[off.index("--tools") + 1] == "WebSearch" and off[off.index("--allowedTools") + 1] == "WebSearch"
    for cmd in (want, off):
        assert not {"--bare", "--resume", "--plugin-dir", "--input-format"} & set(cmd)
    # the run builds the same line, with the run dir's settings file, and that file holds the hook and nothing else
    res, events, seen = go(tmp_path, {"events": happy_events()})
    assert res.ok, res.error
    cmd, kw = FR.SEEN[-1]
    settings = tmp_path / "run" / "reader-settings.json"
    assert cmd == R.command(CFG, model="sonnet", budget_usd=0.15, fetch=True, settings_path=settings)
    assert kw["start_new_session"] is True
    data = json.loads(settings.read_text())
    assert data == {"hooks": {"PreToolUse": [{"matcher": "WebFetch", "hooks": [{"type": "command", "command":
                    f"{sys.executable} -I {C.ROOT / 'factotum' / 'urlcheck.py'} {tmp_path / 'run' / 'hook.log'}"}]}]}}


def test_the_reader_holds_the_question_and_the_date_and_nothing_else(tmp_path, monkeypatch):
    monkeypatch.setenv("FACTOTUM_DB", str(C.ROOT / "data" / "factotum.db"))
    monkeypatch.setenv("FACTOTUM_CONFIG", str(C.ROOT / "config" / "factotum.yaml"))
    monkeypatch.setenv("CONTEXT_SOURCE_TOKEN", "ctx-secret-value")
    monkeypatch.setenv("MAILBIRD_TOKEN", "mb-secret-value")
    monkeypatch.setenv("SLACK_TOKEN_WORK", "xoxb-secret")
    monkeypatch.setenv("PYTHONPATH", str(C.ROOT))
    monkeypatch.setenv("HOME", "/home/someone")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "the-login")
    q = "when does the museum open"
    res, events, seen = go(tmp_path, {"events": happy_events()}, question=q)
    assert res.ok, res.error
    assert set(seen["env"]) <= set(R.ENV_KEYS)
    assert seen["env"]["HOME"] == "/home/someone" and seen["env"]["ANTHROPIC_API_KEY"] == "the-login"
    from conftest import _example_env_names
    leaked = (_example_env_names() | {"CONTEXT_SOURCE_TOKEN", "SLACK_TOKEN_WORK", "PYTHONPATH"}) & set(seen["env"])
    assert not leaked and not [k for k in seen["env"] if k.startswith("FACTOTUM_")]
    blob = json.dumps(seen["env"]) + json.dumps(seen["argv"])
    for bad in ("ctx-secret-value", "mb-secret-value", "xoxb-secret", str(C.ROOT / "data"), str(C.ROOT / "config"), ".env"):
        assert bad not in blob
    assert seen["cwd"] == str(tmp_path / "run" / "work") and seen["cwd_list"] == []
    assert seen["stdin"] == outside.prompt(q, TODAY, True)
    template = (C.ROOT / "prompts" / "lookup.md").read_text()
    from factotum import prompts
    assert seen["stdin"] == prompts.fill(template, {"question": json.dumps(q), "today": "2026-11-24", "fetch_line": outside.FETCH_LINE[True]})
    assert q not in " ".join(seen["argv"])                    # the prompt never on the command line
    assert R.env({"PATH": "/bin", "FACTOTUM_DB": "x", "NOTION_TOKEN": "y", "HOME": 3}) == {"PATH": "/bin"}


def test_the_prompt_holds_one_json_line_for_the_question():
    p = outside.prompt('a "quoted" <b> question\u2028next', TODAY, False)
    line = [l for l in p.splitlines() if l.startswith('"')]
    assert len(line) == 1 and json.loads(line[0]) == 'a "quoted" <b> question next'
    assert "<b>" not in p and "2026-11-24" in p and outside.FETCH_LINE[False] in p and "{{" not in p
    p2 = outside.prompt("what is {{today}} here", TODAY, True)
    assert '"what is {{today}} here"' in p2                    # filled in one pass: a value is never scanned again
    with pytest.raises(ValueError):
        outside.prompt("q", "tomorrow", True)


# --- the start check and the watchdog ------------------------------------------------------------------------------------

@pytest.mark.parametrize("init, reason", [
    ({"tools": ["WebFetch", "WebSearch", "Bash"]}, "init_tools"),
    ({"tools": ["WebSearch"]}, "init_tools"),
    ({"tools": None}, "init_tools"),
    ({"mcp_servers": [{"name": "factotum", "status": "connected"}]}, "init_servers"),
    ({"mcp_servers": None}, "init_servers"),
    ({"skills": ["x"]}, "init_skills"),
    ({"skills": None}, "init_skills"),
    ({"tools": ["WebFetch", "WebSearch", "Agent"]}, "agent_tool"),
    ({"tools": ["WebFetch", "WebSearch", "Task"]}, "agent_tool"),
])
def test_an_init_with_another_tool_a_server_or_a_skill_ends_the_run(tmp_path, init, reason):
    killed = []

    def killpg_(pid, sig):
        killed.append((pid, sig))
        os.killpg(pid, sig)
    res, events, seen = go(tmp_path, {"init": init, "events": [{"sleep": 5}] + happy_events()}, killpg_=killpg_)
    assert not res.ok and res.error == f"refused: {reason}" and res.data is None
    assert killed and killed[0][1] == signal.SIGKILL
    assert not any(e.get("type") == "result" for e in events)


def test_a_result_before_any_init_and_a_call_to_another_tool_end_the_run(tmp_path):
    res, _, _ = go(tmp_path, {"init": False, "events": [FR.result(ANSWER)]})
    assert res.error == "refused: init_tools" and res.data is None
    res, _, _ = go(tmp_path, {"events": [FR.tool_use("Bash", {"command": "ls"}, "t1")] + happy_events()})
    assert res.error == "refused: tool Bash" and res.data is None
    res, _, _ = go(tmp_path, {"events": [FR.tool_use("Agent", {"prompt": "x"}, "t1")] + happy_events()})
    assert res.error == "refused: agent_tool"
    res, _, _ = go(tmp_path, {"init": {"tools": ["WebSearch"]}, "events": [FR.tool_use("WebFetch", {"url": "https://example.org/"}, "t1")]
                              + happy_events()}, fetch=False)
    assert res.error == "refused: tool WebFetch"


@pytest.mark.parametrize("url, resolve", [
    ("http://192.168.1.1/", public_resolver),
    ("http://10.0.0.1", public_resolver),
    ("http://router.local", public_resolver),
    ("http://[::1]/", public_resolver),
    ("http://2130706433/", public_resolver),
    ("https://looks-public.example.com/", loopback_resolver),
    (None, public_resolver),
])
def test_a_fetch_of_a_private_address_ends_the_run_and_its_answer_is_thrown_away(tmp_path, url, resolve):
    inp = {"prompt": "x"} if url is None else {"url": url, "prompt": "x"}
    script = {"events": [FR.tool_use("WebFetch", inp, "t9"), FR.tool_result("t9", "router admin page"), FR.result(ANSWER)]}
    res, events, _ = go(tmp_path, script, resolve=resolve)
    assert not res.ok and res.error == "refused: private_fetch" and res.data is None
    assert not any(e.get("type") == "result" for e in events)    # the later result is never read
    with pytest.raises(ValueError):
        outside.clean_findings(res.data, events)


def test_more_than_eight_turns_ends_the_run(tmp_path):
    evs = [FR.text(f"thinking {i}", mid=f"m{i}") for i in range(R.MAX_TURNS + 1)] + [FR.result(ANSWER)]
    res, events, _ = go(tmp_path, {"events": evs})
    assert res.error == "refused: turns" and res.data is None
    # one message written as several events counts once
    evs = [FR.text(f"part {i}", mid="m1") for i in range(12)] + happy_events()
    res, _, _ = go(tmp_path, {"events": evs})
    assert res.ok, res.error


def test_a_check_that_raises_ends_the_run(tmp_path):
    def boom(ev):
        raise RuntimeError("x")
    res, _, _ = go(tmp_path, {"events": happy_events()}, check=boom)
    assert res.error == "refused: check" and res.data is None


def test_a_timeout_kills_the_group(tmp_path):
    pidfile = tmp_path / "grandchild.pid"
    killed = []

    def killpg_(pid, sig):
        killed.append((pid, sig))
        os.killpg(pid, sig)
    t0 = time.monotonic()
    res, events, seen = go(tmp_path, {"mode": "hang", "grandchild": str(pidfile)}, timeout_s=1, killpg_=killpg_)
    took = time.monotonic() - t0
    assert not res.ok and res.error.startswith("timeout") and res.data is None and res.usage.known is False
    assert 0.8 < took < 5 and killed and killed[0][1] == signal.SIGKILL
    pid = killed[0][0]
    end = time.monotonic() + 3
    while not pidfile.exists() and time.monotonic() < end:
        time.sleep(0.05)
    grand = int(pidfile.read_text())
    while not (_gone(pid) and _gone(grand)) and time.monotonic() < end:
        time.sleep(0.05)
    assert _gone(pid) and _gone(grand), "the group was not killed"


def test_a_good_run_answers_and_is_killed_after_its_result(tmp_path):
    killed = []

    def killpg_(pid, sig):
        killed.append(pid)
        os.killpg(pid, sig)
    res, events, _ = go(tmp_path, {"events": happy_events() + [{"sleep": 30}]}, killpg_=killpg_)
    assert res.ok and res.data == json.loads(ANSWER) and res.cost_usd == 0.02 and killed
    assert res.stream_hosts == {"example.org"} and res.hook_hosts is None and res.fetched_hosts == {"example.org"}
    found, dropped = outside.clean_findings(res.data, events, resolve=public_resolver, fetched_hosts=res.fetched_hosts)
    assert [f["host"] for f in found] == ["example.org"] and found[0]["basis"] == "fetched" and dropped == 0


def test_a_budget_or_error_result_is_not_an_answer(tmp_path):
    res, _, _ = go(tmp_path, {"events": [FR.result(ANSWER, subtype="error_max_budget_usd", is_error=False)]})
    assert not res.ok and res.error.startswith("budget") and res.data is None
    res, _, _ = go(tmp_path, {"events": [FR.result(ANSWER, subtype="error_max_turns")]})
    assert res.error == "refused: turns"
    res, _, _ = go(tmp_path, {"events": [FR.result("Not logged in · Please run /login", is_error=True)]})
    assert res.auth_failed and res.error.startswith("auth")
    res, _, _ = go(tmp_path, {"events": [{"stderr": "boom"}], "exit": 3})
    assert not res.ok and "no result event" in res.error


def test_a_work_folder_that_is_not_empty_is_refused(tmp_path):
    (tmp_path / "run" / "work").mkdir(parents=True)
    (tmp_path / "run" / "work" / "CLAUDE.md").write_text("x")
    n = len(FR.SEEN)
    res, _, _ = go(tmp_path, {"events": happy_events()})
    assert res.error == "refused: workdir" and len(FR.SEEN) == n


# --- the conftest guards ----------------------------------------------------------------------------------------------

def test_the_suite_can_start_no_real_claude_and_resolve_no_real_name(tmp_path):
    assert R.POPEN is not subprocess.Popen
    with pytest.raises(FileNotFoundError):
        R.POPEN(["claude"])
    res, _ = R.run(CFG, "p", run_dir=tmp_path / "r", model="sonnet", budget_usd=0.1, fetch=True, timeout_s=5,
                   check=outside.reader_check(R.TOOLS))
    assert not res.ok and res.error.startswith("claude binary not found")
    from factotum.claude import runner
    assert runner.unavailable(res) == "missing"
    assert urlcheck.RESOLVE is not __import__("socket").getaddrinfo
    with pytest.raises(OSError):
        urlcheck.RESOLVE("example.org", None)
    assert urlcheck.public_url("https://example.org/") is False       # the default resolver is the guard's, so refused
    assert urlcheck.public_url("https://example.org/", resolve=public_resolver) is True


# --- the hook ------------------------------------------------------------------------------------------------------------

def _hook(tmp_path, payload) -> tuple[int, str]:
    log = tmp_path / "hook.log"
    empty = tmp_path / "empty"
    empty.mkdir(exist_ok=True)
    p = subprocess.run([sys.executable, "-I", str(C.ROOT / "factotum" / "urlcheck.py"), str(log)], input=payload,
                       capture_output=True, text=True, cwd=str(empty), env={"PATH": "/usr/bin:/bin"}, timeout=30)
    return p.returncode, (log.read_text() if log.exists() else "")


def test_the_hook_refuses_a_private_url_and_logs_every_judgement(tmp_path):
    # as a subprocess only for addresses refused before any name is looked up (the real resolver runs there)
    for url, host in [("http://192.168.1.1/admin", "192.168.1.1"), ("http://router.local/", "router.local"),
                      ("http://example.com@127.0.0.1/", "127.0.0.1"), ("http://2130706433/", "2130706433"), ("http://[::1]/", "::1")]:
        code, log = _hook(tmp_path, json.dumps({"tool_name": "WebFetch", "tool_input": {"url": url, "prompt": "x"}}))
        assert code == 2 and log.splitlines()[-1] == f"refuse {host}"
    lines = (tmp_path / "hook.log").read_text().splitlines()
    assert len(lines) == 5
    # the allowed case in-process with a fake resolver
    log = tmp_path / "in.log"
    code = urlcheck.hook_main(["urlcheck.py", str(log)], io.StringIO(json.dumps({"tool_input": {"url": "https://www.Example.org/a"}})),
                              resolve=public_resolver)
    assert code == 0 and log.read_text() == "allow www.example.org\n"
    assert R.hook_lines(tmp_path) == [("refuse", h) for h in ("192.168.1.1", "router.local", "127.0.0.1", "2130706433", "::1")]
    assert R.hook_lines(tmp_path / "nowhere") is None


def test_the_hook_fails_closed(tmp_path):
    log = tmp_path / "h.log"

    def boom(host, port, *a, **k):
        raise OSError("no resolver")
    cases = [("not json", None), (json.dumps({"tool_input": {}}), None), (json.dumps({"tool_input": {"url": 5}}), None),
             (json.dumps([1]), None), (json.dumps({"tool_input": {"url": "https://example.org/"}}), boom)]
    for payload, resolve in cases:
        assert urlcheck.hook_main(["u", str(log)], io.StringIO(payload), resolve=resolve) == 2
    # a log that cannot be written refuses even a public address
    assert urlcheck.hook_main(["u", str(tmp_path / "no" / "such" / "dir.log")],
                              io.StringIO(json.dumps({"tool_input": {"url": "https://example.org/"}})), resolve=public_resolver) == 2
    # no log path at all
    assert urlcheck.hook_main(["u"], io.StringIO("{}"), resolve=public_resolver) == 2
    # as a script: bad JSON and no argument both exit 2
    code, _ = _hook(tmp_path, "{{{")
    assert code == 2
    p = subprocess.run([sys.executable, "-I", str(C.ROOT / "factotum" / "urlcheck.py")], input="{}", capture_output=True, text=True, timeout=30)
    assert p.returncode == 2
    # a resolver that never answers is a refusal within the bound
    import threading
    stop = threading.Event()

    def slow(host, port, *a, **k):
        stop.wait(30)
        return PUBLIC
    old = urlcheck.RESOLVE_TIMEOUT_S
    urlcheck.RESOLVE_TIMEOUT_S = 0.3
    try:
        t0 = time.monotonic()
        assert urlcheck.hook_main(["u", str(log)], io.StringIO(json.dumps({"tool_input": {"url": "https://example.org/"}})), resolve=slow) == 2
        assert time.monotonic() - t0 < 3
    finally:
        urlcheck.RESOLVE_TIMEOUT_S = old
        stop.set()


def test_the_hook_runs_from_the_settings_file_the_run_wrote(tmp_path):
    # the fake plays the CLI: it runs the settings file's command on a fetch; refused before any lookup
    script = {"events": [{"hook": "http://10.1.2.3/"}, FR.result(ANSWER)]}
    res, events, _ = go(tmp_path, script)
    assert res.error == "refused: private_fetch"
    assert R.hook_lines(tmp_path / "run") == [("refuse", "10.1.2.3")]


def test_urlcheck_imports_the_standard_library_only():
    tree = ast.parse((C.ROOT / "factotum" / "urlcheck.py").read_text())
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "no relative import"
            names.add((node.module or "").split(".")[0])
        elif isinstance(node, ast.Call) and getattr(node.func, "id", None) == "__import__":
            pytest.fail("no __import__")
    names.discard("__future__")
    assert names and names <= set(sys.stdlib_module_names), names - set(sys.stdlib_module_names)


def test_the_record_of_fetched_hosts_is_the_union_of_the_hook_and_the_stream(tmp_path):
    """Fix round 1: the reader's result names the hosts the stream's WebFetch calls fetched (each judged by the watchdog) and
    those the hook allowed (None when the hook never wrote its log); `fetched_hosts` is their union."""
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "hook.log").write_text("")                         # the hook ran and judged nothing
    res, events, _ = go(tmp_path, {"events": happy_events()})
    assert res.ok and res.hook_hosts == frozenset() and res.stream_hosts == {"example.org"}
    assert res.fetched_hosts == {"example.org"}                   # an empty log never empties the stream's record
    found, _ = outside.clean_findings(res.data, events, resolve=public_resolver, fetched_hosts=res.fetched_hosts)
    assert len(found) == 1
    (run_dir / "hook.log").write_text("allow other.org\nrefuse 10.0.0.1\nallow Example.ORG.\n")
    res, _, _ = go(tmp_path, {"events": happy_events()})
    assert res.hook_hosts == {"other.org", "example.org"} and res.fetched_hosts == {"other.org", "example.org"}
    # a refused or failed run carries a result of the same kind, with the stream's hosts all the same
    res, _, _ = go(tmp_path, {"events": [FR.tool_use("WebFetch", {"url": "http://10.0.0.1/"}, "t1")]})
    assert isinstance(res, R.ReaderResult) and res.error == "refused: private_fetch" and res.data is None
    res, _ = R.run(CFG, "p", run_dir=tmp_path / "r2", model="sonnet", budget_usd=0.1, fetch=True, timeout_s=5,
                   check=outside.reader_check(R.TOOLS))
    assert isinstance(res, R.ReaderResult) and res.fetched_hosts == frozenset()
    assert R.stream_hosts([FR.tool_use("WebFetch", {"url": "https://WWW.Example.org./a"}, "t"), FR.tool_use("WebSearch", {"query": "q"}, "s"),
                           FR.tool_use("WebFetch", {"url": "http://a@b.org/"}, "u"), FR.tool_use("WebFetch", {}, "v")]) == {"www.example.org"}


def test_a_line_over_the_cap_ends_the_run_at_the_cap(tmp_path):
    """Fix round 2: the reader's stdout is read a line at a time with a size cap; a 50 MB line costs at most the cap."""
    t0 = time.monotonic()
    res, events, _ = go(tmp_path, {"events": [{"big": 50_000_000}] + happy_events()})
    assert res.error == "refused: line" and res.data is None and time.monotonic() - t0 < 15
    assert R.LINE_MAX <= 4_000_000


# --- the fix pass (2026-11-24): the reader's final message, found when prose or another object surrounds it ----------------
# One of seven real reader runs ended "final message has no JSON object" although its text held the findings (the lead's paid
# check, Q2). In the reader's path only, the final message is scanned (bounded) for the FIRST object that is exactly the reply.

REPLY = json.loads(ANSWER)


def test_the_reply_is_found_in_prose_or_beside_another_object(tmp_path):
    for text in ("Here is what I found:\n" + ANSWER + "\nI hope that helps.",
                 'First a note {"claim": "x", "url": "https://example.org/hours"} and then the answer ' + ANSWER + " done.",
                 "Braces {like these} and {\"half\": } in the prose, then " + ANSWER + " and {more}.",
                 '{"findings": "not a list", "answered": true} then ' + ANSWER):
        assert R.find_reply(text) == REPLY, text[:40]
        res, _, _ = go(tmp_path, {"events": [FR.tool_use("WebFetch", {"url": "https://example.org/hours", "prompt": "hours"}, "t1"),
                                             FR.tool_result("t1", "Open at ten."), FR.result(text)]})
        assert res.ok and res.data == REPLY and res.error is None and res.cost_usd == 0.02, res.error


def test_nothing_is_mended_and_a_bare_finding_is_not_a_reply(tmp_path):
    bare = json.dumps(REPLY["findings"][0])
    truncated = "Here it is: " + ANSWER[:-20]
    for text in (bare, "prose " + bare + " prose", truncated, "no braces at all", "",
                 '{"findings": [], "answered": "yes"}', '{"findings": [], "answered": true, "extra": 1}'):
        assert R.find_reply(text) is None, text[:40]
    res, _, _ = go(tmp_path, {"events": [FR.result(truncated)]})
    assert not res.ok and res.data is None and res.error.startswith("final message has no JSON object")
    res, events, _ = go(tmp_path, {"events": [FR.result("prose " + bare + " prose")]})
    with pytest.raises(ValueError, match="no_answer"):                 # the plain extraction's dict is still not an answer
        outside.clean_findings(res.data, events)
    assert R.find_reply(ANSWER) == REPLY and R.find_reply('{"findings": [], "answered": false}') == {"findings": [], "answered": False}


def test_a_hostile_final_message_is_scanned_in_bounded_time():
    for text in ("{" * 200_000, '{"a":' * 50_000, "{ x " * 50_000, "[" * 100_000 + "{", ('{"findings": [' * 3000) + "]",
                 "{}" * 100_000 + ANSWER):
        t0 = time.monotonic()
        got = R.find_reply(text)
        assert time.monotonic() - t0 < 1.0, text[:12]
        assert got is None, text[:12]                                   # past the bounds nothing is found, never an error
    assert len(ANSWER) < R.REPLY_SCAN_CHARS and R.REPLY_SCAN_TRIES >= 10
