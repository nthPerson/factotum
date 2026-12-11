"""The reader run (stage 4 of the assistant, design §5.11, §6.1 B3 and B5; Planner's calls 2 and 3): one `claude -p` with
WebSearch and WebFetch only, that holds nothing of the owner's but the question.

    command(cfg, *, model, budget_usd, fetch, settings_path) -> list[str]     the design's line, exactly
    env(base=None) -> dict                                                    the allowlist ENV_KEYS, nothing else
    hook_settings(run_dir, python) -> Path                                    reader-settings.json: the WebFetch hook only
    run(cfg, prompt, *, run_dir, model, budget_usd, fetch, timeout_s, check, popen_=None, killpg_=os.killpg)
        -> (RunResult, events)

`run` is its own loop, not `runner.run` (which stays byte for byte as every other run kind has it): the process leads a
session of its own, its environment is built from the allowlist (never a copy of os.environ with names taken out), its
working folder is `<run_dir>/work`, created empty and left so (the settings file and the hook's log sit beside it, in
`run_dir`), the prompt goes on stdin. Every event is handed to `check`; a reason it returns, an exception it raises, a result
before any `system/init`, too many events or the deadline (on the monotonic clock, also enforced by a timer while a check
runs) kills the whole group and the result is thrown away whole: `data` None, `error` "refused: <reason>" or "timeout …".
A result is trusted only when its subtype is `success`; at its arrival the group is killed too (nothing it left is kept).

`POPEN` is read at call time; tests/conftest.py replaces it with one that refuses, as a machine with no `claude` would.
"""
from __future__ import annotations

import json
import os
import queue
import re
import shlex
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, fields, replace
from pathlib import Path

from .. import config as C
from ..urlcheck import _host_of
from . import marks
from .runner import _AUTH_RE, _MISSING, RunResult, _finish, _num, usage_of

TOOLS = ("WebSearch", "WebFetch")
MAX_TURNS = 8
ENV_KEYS = ("PATH", "HOME", "LANG", "LC_ALL", "TZ", "USER", "XDG_CONFIG_HOME", "CLAUDE_CONFIG_DIR", "ANTHROPIC_API_KEY",
            "ANTHROPIC_BASE_URL", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy")
POPEN = subprocess.Popen
SETTINGS_NAME = "reader-settings.json"
HOOK_LOG = "hook.log"
STDERR_NAME = "reader-stderr.log"
WORK = "work"
MAX_EVENTS = 2000                    # a run of eight turns writes a few dozen; more is not a reader at work
LINE_MAX = 2_000_000                 # characters of one stdout line; a longer one ends the run (`refused: line`)
_TOO_LONG = object()
KILL_WAIT_S = 2
JOIN_S = 1
_MODEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:\[\]-]{0,79}")
URLCHECK = C.ROOT / "factotum" / "urlcheck.py"
REPLY_SCAN_CHARS = 20_000            # what `find_reply` reads of a final message
REPLY_SCAN_TRIES = 50                # the `{` it tries to decode an object from
_NO_JSON = "final message has no JSON object"


@dataclass
class ReaderResult(RunResult):
    """A reader run's result with the record of what it fetched (fix round 1, the security review): `stream_hosts`, the hosts
    of every WebFetch call in the stream (each judged by the watchdog, which kills the run on one it refuses), and
    `hook_hosts`, the hosts the hook allowed (None when the hook never wrote its log: it did not run). `fetched_hosts` is
    their union, what `outside.clean_findings` takes: a hook that does not run under the isolation flags leaves the stream's
    record, and an empty log never empties it."""
    stream_hosts: frozenset = frozenset()
    hook_hosts: frozenset | None = None

    @property
    def fetched_hosts(self) -> frozenset:
        return self.stream_hosts | (self.hook_hosts or frozenset())


def stream_hosts(events) -> frozenset:
    """The hosts of the WebFetch calls in `events`, as `urlcheck` reads them (lower case, one trailing dot off); a call with
    no address, or one in a form the address check refuses before any lookup, gives none."""
    out = set()
    for ev in events or []:
        if not isinstance(ev, dict) or ev.get("type") != "assistant":
            continue
        msg = ev.get("message") if isinstance(ev.get("message"), dict) else {}
        for b in msg.get("content") if isinstance(msg.get("content"), list) else []:
            if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "WebFetch":
                url = b.get("input", {}).get("url") if isinstance(b.get("input"), dict) else None
                try:
                    host = _host_of(url)
                except Exception:  # noqa: BLE001 - an address that cannot be read is none
                    host = None
                if host:
                    out.add(host)
    return frozenset(out)


def tools_for(fetch: bool) -> tuple[str, ...]:
    return TOOLS if fetch else ("WebSearch",)


def command(cfg: dict, *, model: str, budget_usd: float, fetch: bool, settings_path) -> list[str]:
    """The design's command line (plan, "The reader's command"): no --bare, --resume, --plugin-dir or MCP server; the
    prompt never on it. `WebSearch` alone in both lists when `fetch` is off."""
    tools = ",".join(tools_for(fetch))
    return [str(C.get(cfg, "claude.binary", "claude")), "-p", "--model", str(model), "--output-format", "stream-json", "--verbose",
            "--max-budget-usd", str(float(budget_usd)), "--max-turns", str(MAX_TURNS), "--permission-mode", "default",
            "--permission-prompts", "none", "--setting-sources", "", "--disable-slash-commands", "--strict-mcp-config",
            "--mcp-config", json.dumps({"mcpServers": {}}, separators=(",", ":")), "--tools", tools, "--allowedTools", tools,
            "--settings", str(settings_path)]


def env(base=None) -> dict:
    """Only the names of ENV_KEYS that `base` (os.environ by default) holds as strings; built from nothing, so a secret
    named anywhere else never reaches the reader."""
    base = os.environ if base is None else base
    return {k: base[k] for k in ENV_KEYS if k in base and isinstance(base[k], str)}


def hook_settings(run_dir, python: str) -> Path:
    """`<run_dir>/reader-settings.json`: one PreToolUse hook on WebFetch running
    `<python> -I <ROOT>/factotum/urlcheck.py <run_dir>/hook.log`, and nothing else."""
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    cmd = shlex.join([str(python), "-I", str(URLCHECK), str(run_dir / HOOK_LOG)])
    path = run_dir / SETTINGS_NAME
    path.write_text(json.dumps({"hooks": {"PreToolUse": [{"matcher": "WebFetch", "hooks": [{"type": "command", "command": cmd}]}]}}))
    return path


def hook_lines(run_dir) -> list[tuple[str, str]] | None:
    """The hook's judgements as (allow|refuse, host), or None when the hook never wrote its log (it did not run)."""
    p = Path(run_dir) / HOOK_LOG
    try:
        text = p.read_text(encoding="ascii", errors="replace")
    except OSError:
        return None
    out = []
    for line in text.splitlines()[:1000]:
        verdict, _, host = line.partition(" ")
        if verdict in ("allow", "refuse") and host:
            out.append((verdict, host))
    return out


def is_reply(v) -> bool:
    """Exactly the reader's reply shape: {"findings": [...], "answered": true | false}, no other key."""
    return isinstance(v, dict) and set(v) == {"findings", "answered"} and isinstance(v["findings"], list) and type(v["answered"]) is bool


def find_reply(text) -> dict | None:
    """The FIRST object in a final message that is exactly the reply (`is_reply`), or None (the fix pass, 2026-11-24: one real
    reader run in seven ended "final message has no JSON object" while its text held the findings, beside prose or another
    object). `json.JSONDecoder().raw_decode` from each "{" in turn, on at most REPLY_SCAN_CHARS of the text and at most
    REPLY_SCAN_TRIES starts: nothing is mended (a cut or wrong object is skipped), and a bare finding object is no reply."""
    if not isinstance(text, str):
        return None
    t = text[:REPLY_SCAN_CHARS]
    dec = json.JSONDecoder()
    at, tries = t.find("{"), 0
    while at != -1 and tries < REPLY_SCAN_TRIES:
        tries += 1
        try:
            v, _ = dec.raw_decode(t, at)
        except (ValueError, RecursionError):
            v = None
        if is_reply(v):
            return v
        at = t.find("{", at + 1)
    return None


def _refused(reason: str, final: dict | None, ms: int, model: str) -> RunResult:
    return RunResult(False, None, "", _num((final or {}).get("total_cost_usd")), ms, error=f"refused: {reason}",
                     envelope=final, usage=usage_of(final, model))


def _judge(final: dict, stderr: str, model: str, ms: int) -> RunResult:
    """A result event → RunResult; only subtype `success` with no `is_error` is read for JSON (runner._finish)."""
    sub = str(final.get("subtype") or "")
    if final.get("is_error") or sub != "success":
        text = final.get("result") if isinstance(final.get("result"), str) else ""
        auth = bool(_AUTH_RE.search(text))
        if "budget" in sub:
            err = "budget: " + sub
        elif "max_turns" in sub:
            err = "refused: turns"
        else:
            err = ("auth: " if auth else "claude: ") + (text[-300:] or sub or "error")
        return RunResult(False, None, text, _num(final.get("total_cost_usd")), ms, error=err, auth_failed=auth, envelope=final,
                         session_id=final.get("session_id"), usage=usage_of(final, model))
    res = _finish(final, 0, stderr, model)
    if (res.ok and is_reply(res.data)) or not (res.ok or (res.error or "").startswith(_NO_JSON)):
        return res
    found = find_reply(res.result_text)       # the reader's path only: runner.extract_json stays as every other run kind has it
    return replace(res, ok=True, data=found, error=None) if found is not None else res


def run(cfg: dict, question_prompt: str, *, run_dir, model, budget_usd, fetch: bool, timeout_s, check, popen_=None,
        killpg_=os.killpg) -> tuple[ReaderResult, list[dict]]:
    """One reader run; see the module's text. Returns the result, with the record of fetched hosts, and every event seen
    (for `outside.clean_findings` and `outside.counts`); a refused or timed-out run's `data` is None whatever its events held."""
    mark = marks.opened("lookup", budget_usd, model)          # before the child starts; the lookup's row removes it (marks.py)
    try:
        res, events = _run(cfg, question_prompt, run_dir=run_dir, model=model, budget_usd=budget_usd, fetch=fetch, timeout_s=timeout_s,
                           check=check, popen_=popen_, killpg_=killpg_)
    except BaseException:
        marks.drop(mark)
        raise
    res = marks.attach(res, mark)
    lines = hook_lines(run_dir)
    hook = None if lines is None else frozenset(h.lower().rstrip(".") for v, h in lines if v == "allow")
    return ReaderResult(**{f.name: getattr(res, f.name) for f in fields(RunResult)}, stream_hosts=stream_hosts(events),
                        hook_hosts=hook), events


def _run(cfg: dict, question_prompt: str, *, run_dir, model, budget_usd, fetch: bool, timeout_s, check, popen_, killpg_
         ) -> tuple[RunResult, list[dict]]:
    t0 = time.monotonic()
    model = str(model)
    events: list[dict] = []

    def ms() -> int:
        return round((time.monotonic() - t0) * 1000)
    try:
        budget = float(budget_usd)
        timeout = float(timeout_s)
    except (TypeError, ValueError):
        return _refused("arguments", None, 0, model), events
    if not _MODEL_RE.fullmatch(model) or not (0 < budget < 100) or not (0 < timeout <= 3600) or not callable(check):
        return _refused("arguments", None, 0, model), events
    run_dir = Path(run_dir)
    work = run_dir / WORK
    try:
        work.mkdir(parents=True, exist_ok=True)
        if any(work.iterdir()):
            return _refused("workdir", None, 0, model), events
        settings = hook_settings(run_dir, sys.executable)
    except OSError:
        return _refused("workdir", None, 0, model), events
    cmd = command(cfg, model=model, budget_usd=budget, fetch=fetch, settings_path=settings)
    popen = POPEN if popen_ is None else popen_
    err_path = run_dir / STDERR_NAME
    try:
        with open(err_path, "w", encoding="utf-8") as err:
            proc = popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, text=True, encoding="utf-8", errors="replace",
                         cwd=str(work), env=env(), start_new_session=True)
    except FileNotFoundError as e:
        return RunResult(False, None, "", 0.0, 0, error=f"{_MISSING} ({e}): set claude.binary in config to the absolute path"), events
    except OSError as e:
        return RunResult(False, None, "", 0.0, 0, error=f"claude could not start: {e}"), events

    killed = threading.Event()
    lock = threading.Lock()

    def kill_group() -> None:
        with lock:
            if killed.is_set():
                return
            killed.set()
            try:
                killpg_(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                try:
                    proc.kill()
                except (ProcessLookupError, OSError):
                    pass
    fired = threading.Event()

    def on_timer() -> None:
        fired.set()
        kill_group()
    timer = threading.Timer(timeout, on_timer)
    timer.daemon = True
    timer.start()
    q: queue.Queue = queue.Queue()

    def read() -> None:
        try:
            while True:
                line = proc.stdout.readline(LINE_MAX + 1)
                if not line:
                    break
                if len(line) > LINE_MAX:
                    q.put(_TOO_LONG)                   # what was read is dropped; nothing more is read
                    return
                line = line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if isinstance(ev, dict):
                    q.put(ev)
        except (OSError, ValueError):
            pass
        finally:
            q.put(None)
    reader = threading.Thread(target=read, daemon=True, name="claude-reader-out")
    reader.start()

    final: dict | None = None
    reason: str | None = None
    timed_out = False
    end = t0 + timeout
    try:
        try:
            proc.stdin.write(question_prompt)
            proc.stdin.close()
        except (OSError, ValueError):
            pass
        while True:
            wait = end - time.monotonic()
            if wait <= 0:
                timed_out = True
                break
            try:
                ev = q.get(timeout=wait)
            except queue.Empty:
                timed_out = True
                break
            if ev is None:
                break
            if ev is _TOO_LONG:
                reason = "line"
                break
            events.append(ev)
            if len(events) > MAX_EVENTS:
                reason = "events"
                break
            try:
                why = check(ev)
            except Exception:  # noqa: BLE001 - a check that fails is a refusal
                why = "check"
            if time.monotonic() >= end:
                timed_out = True
                break
            if why:
                reason = str(why)[:80]
                break
            if ev.get("type") == "result":
                if not any(e.get("type") == "system" and e.get("subtype") == "init" for e in events):
                    reason = "init_tools"
                else:
                    final = ev
                break
    finally:
        timer.cancel()
        kill_group()                                       # whatever ended the loop, nothing of the run goes on
        try:
            proc.wait(timeout=KILL_WAIT_S)
        except subprocess.TimeoutExpired:
            pass
        reader.join(JOIN_S)
        if not reader.is_alive():
            try:
                proc.stdout.close()
            except (OSError, ValueError):
                pass
    stderr = ""
    try:
        with open(err_path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 4000))
            stderr = f.read().decode("utf-8", "replace")
    except OSError:
        pass
    if reason is not None:
        return _refused(reason, final, ms(), model), events
    if timed_out or (final is None and fired.is_set()):
        return RunResult(False, None, "", 0.0, ms(), error=f"timeout after {timeout:g}s", usage=usage_of(None, model)), events
    if final is None:
        auth = bool(_AUTH_RE.search(stderr))
        return RunResult(False, None, stderr[-1500:], 0.0, ms(), error=("auth: " if auth else "") + f"claude exited with no result event: {stderr[-300:]}",
                         auth_failed=auth, usage=usage_of(None, model)), events
    return _judge(final, stderr, model, ms()), events
