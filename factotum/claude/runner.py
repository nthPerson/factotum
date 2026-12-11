"""`claude -p` as a function (SPEC.md §8). One call per run kind; the model and the budget come
from config (`claude.models.<kind>`, `claude.budgets_usd.<kind>`), the prompt goes over stdin
(never argv: it can be large and `ps` would show it), the final message is parsed as JSON.

    run(cfg, kind, prompt, allowed_tools=(), workdir=None) -> RunResult            # one JSON envelope
    run(..., mcp_servers={...}, resume=session_id, tools="", on_event=fn)         # stream-json, events as they come

Lessons carried from plaud-sync (CLAUDE.md gotchas): a dead login exits 1 in ~400 ms with an
empty stderr and the reason only in the envelope's `result`, so that text is always kept; exit 0
is not success, the final message must parse as the JSON the prompt asked for; only the MCP servers
named for this run are loaded (`--strict-mcp-config`), so nothing can stall on a permission prompt.
Every run also passes `--setting-sources ""` and `--disable-slash-commands`: without them the user's
own hooks, plugins and skills load into the headless session (a probe on 2026-11-02 showed ~5 KB of
SessionStart hook output and the user's permission mode in every run).
"""
from __future__ import annotations

import json
import math
import os
import queue
import re
import signal
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .. import config as C
from . import marks

DEFAULT_TIMEOUT_S = 600
DEFAULT_BUDGET_USD = 1.0
# What one run of a kind may spend and how long it may take when the config names no value for it (an install's
# config from before a kind existed names none): the example's numbers, which a test holds this table to. A kind
# in neither falls back to the two values above. `claude.budgets_usd.chat_turn` and `.ripple` are Settings keys
# too; config.DEFAULTS carries the same two numbers, so Settings shows what a run uses.
BUDGETS_USD = {"sync_file": 1.00, "today_summary": 0.30, "mail_triage": 0.40, "planner_morning": 0.75, "chat_turn": 0.60, "check": 0.05,
               "filing": 0.10, "ripple": 0.30, "aloud_turn": 1.00,
               "lookup": 0.15, "tagging": 0.15, "highlight": 0.10}
TIMEOUTS_S = {"sync_file": 600, "today_summary": 180, "mail_triage": 240, "planner_morning": 480, "chat_turn": 240, "filing": 120, "ripple": 180,
              "aloud_turn": 60, "lookup": 90, "tagging": 180, "highlight": 120}
# aloud_turn (Review aloud's sentences, one process kept open for a session; `KeptOpen` below): its budget is per SESSION
# (the caller adds up the session's turns and gives the process what is left), its timeout per TURN, not per process.
# The model likewise (polish 2026-11-11: every kind fell back to sonnet, so `claude-check` on a config without
# `models` ran Sonnet where the example says haiku); ripple's is `claude.ripple.model`, which ripple.run passes.
MODELS = {"sync_file": "sonnet", "today_summary": "sonnet", "mail_triage": "sonnet", "planner_morning": "sonnet", "chat_turn": "sonnet",
          "check": "haiku", "filing": "sonnet", "ripple": "sonnet", "aloud_turn": "sonnet",
          "lookup": "sonnet", "tagging": "sonnet", "highlight": "sonnet"}
DEFAULT_MODEL = "sonnet"
DEFAULT_MAX_TURNS = 40
_AUTH_RE = re.compile(r"not logged in|please run /login|invalid.*(token|api key)|authentication", re.I)


@dataclass(frozen=True)
class Usage:
    """What the final envelope reports about one run, kept so the cost of every feature can be audited."""
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    turns: int = 0
    api_ms: int = 0
    known: bool = True     # False: the run ended without an envelope that reports usage (a timeout, a crash), so its tokens and cost are unknown, not 0
    mark: int | None = field(default=None, compare=False)   # the run's `runs_open` row (marks.py): `db.log_run` deletes it with the run's row


def _num(v) -> float:
    """A finite number at or above 0, else 0.0: `json.loads` accepts Infinity, NaN and integers too large for a float."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return 0.0
    try:
        f = float(v)
    except OverflowError:
        return 0.0
    return f if math.isfinite(f) and f >= 0 else 0.0


def _n(v) -> int:
    f = _num(v)
    return int(f) if f < 2 ** 63 else 0          # SQLite's INTEGER is 64-bit


def usage_of(env: dict | None, model: str | None = None) -> Usage:
    """Tokens, turns and the model from an envelope; never raises, anything missing or not a number is 0.
    No envelope at all is `known=False`: nothing was reported, which is not 0. An envelope without a `usage`
    object is a known zero.
    The model is the `modelUsage` entry that cost most (a small side call may write more tokens than the
    model that answered; no costs: most output tokens), else the one asked for."""
    known = isinstance(env, dict)
    env = env if known else {}
    u = env.get("usage") if isinstance(env.get("usage"), dict) else {}
    mu = env.get("modelUsage") if isinstance(env.get("modelUsage"), dict) else {}

    def rank(item):
        v = item[1] if isinstance(item[1], dict) else {}
        return (_num(v.get("costUSD")), _n(v.get("outputTokens")))
    answered = max(mu.items(), key=rank)[0] if mu else None
    return Usage(str(answered) if answered else model, _n(u.get("input_tokens")), _n(u.get("output_tokens")),
                 _n(u.get("cache_read_input_tokens")), _n(u.get("cache_creation_input_tokens")),
                 _n(env.get("num_turns")), _n(env.get("duration_api_ms")), known)


@dataclass
class RunResult:
    ok: bool
    data: dict | None          # the parsed JSON object the prompt asked for
    result_text: str           # the model's final message, verbatim (the only place a failure explains itself)
    cost_usd: float
    duration_ms: int
    error: str | None = None
    auth_failed: bool = False
    envelope: dict | None = None
    session_id: str | None = None   # for --resume on the next turn of a chat thread
    usage: Usage | None = None      # set whenever a process ran (also a timeout or an error exit); None when none started


def extract_json(text: str | None) -> dict | None:
    """The JSON object in a final message: raw, fenced, or wrapped in stray prose."""
    if not text:
        return None
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    cand = m.group(1) if m else text[text.find("{"): text.rfind("}") + 1]
    if not cand:
        return None
    try:
        v = json.loads(cand)
    except json.JSONDecodeError:
        return None
    return v if isinstance(v, dict) else None


def _asked(cfg: dict, kind: str, model: str | None = None) -> str:
    """The model a run asks for: the caller's, else `claude.models.<kind>`, else the table's, else the default."""
    return str(model if model is not None else C.get(cfg, f"claude.models.{kind}", MODELS.get(kind, DEFAULT_MODEL)))


def command(cfg: dict, kind: str, allowed_tools: list[str] | tuple[str, ...] = (), *, mcp_servers: dict | None = None,
            resume: str | None = None, tools: str | None = None, stream: bool = False, model: str | None = None, budget_usd: float | None = None) -> list[str]:
    model = _asked(cfg, kind, model)
    budget = float(budget_usd if budget_usd is not None else C.get(cfg, f"claude.budgets_usd.{kind}", BUDGETS_USD.get(kind, DEFAULT_BUDGET_USD)))
    cmd = [str(C.get(cfg, "claude.binary", "claude")), "-p", "--model", model, "--output-format", "stream-json" if stream else "json",
           "--max-budget-usd", str(budget), "--max-turns", str(int(C.get(cfg, f"claude.max_turns.{kind}", DEFAULT_MAX_TURNS))),
           "--permission-mode", "default", "--setting-sources", "", "--disable-slash-commands",
           "--strict-mcp-config", "--mcp-config", json.dumps({"mcpServers": mcp_servers or {}}, separators=(",", ":")),
           "--allowedTools", ",".join(allowed_tools) if allowed_tools else ""]
    if stream:
        cmd.append("--verbose")                      # stream-json in print mode requires it
    if tools is not None:
        cmd += ["--tools", tools]                    # "" = no built-in tools at all (a chat turn has only its MCP server)
    if resume:
        cmd += ["--resume", str(resume)]
    return cmd


def _finish(env: dict, returncode: int, stderr: str, model: str | None = None) -> RunResult:
    """One envelope (the json path's object or the stream's `result` event) → RunResult."""
    text = env.get("result") or ""
    cost = _num(env.get("total_cost_usd"))
    ms = _n(env.get("duration_ms"))
    sid = env.get("session_id")
    usage = usage_of(env, model)
    if returncode != 0 or env.get("is_error"):
        auth = bool(_AUTH_RE.search(text))
        why = text[-400:] or (stderr or "")[-400:] or f"exit {returncode}"
        return RunResult(False, None, text, cost, ms, error=("auth: " if auth else "claude: ") + why, auth_failed=auth, envelope=env, session_id=sid, usage=usage)
    data = extract_json(text)
    if data is None:
        return RunResult(False, None, text, cost, ms, error=f"final message has no JSON object: {text[-300:]}", envelope=env, session_id=sid, usage=usage)
    return RunResult(True, data, text, cost, ms, envelope=env, session_id=sid, usage=usage)


# --- a machine where Claude cannot run at all (no `claude` program, or not signed in) --------------------
# Ripples and filing are on by default (2026-11-11), so a new person's machine may have neither the program
# nor a login. Such a failure is noted once a day per run kind (one row in the Log), Settings → Claude says
# so, and the caller sets its work aside instead of retrying it; the next run that succeeds clears the note.
UNAVAILABLE_KEY = "state.claude.unavailable"
_MISSING = "claude binary not found"


def unavailable(res: RunResult | None) -> str | None:
    """"missing" (no `claude` program where the config points), "signed_out" (a dead login), or None for
    any other result: a failure of one run (a timeout, a bad reply) is that run's own business."""
    if res is None or res.ok:
        return None
    if res.auth_failed:
        return "signed_out"
    if (res.error or "").startswith(_MISSING):
        return "missing"
    return None


def note_unavailable(conn, kind: str, why: str, today) -> bool:
    """Record that Claude cannot run here (`why`) for Settings; True only the first time today for `kind`,
    so the caller logs one failed row a day for this cause. The caller commits."""
    from ..db import get_settings, set_setting
    st = get_settings(conn).get(UNAVAILABLE_KEY)
    day = today.isoformat()
    logged = list(st.get("logged") or []) if isinstance(st, dict) and st.get("day") == day else []
    first = kind not in logged
    set_setting(conn, UNAVAILABLE_KEY, {"day": day, "why": why, "logged": logged + ([kind] if first else [])})
    return first


def clear_unavailable(conn) -> None:
    """A run succeeded: Claude runs here. The caller commits."""
    from ..db import get_settings, set_setting
    if get_settings(conn).get(UNAVAILABLE_KEY) is not None:
        set_setting(conn, UNAVAILABLE_KEY, None)


def unavailable_today(conn, today) -> str | None:
    from ..db import get_settings
    st = get_settings(conn).get(UNAVAILABLE_KEY)
    return st.get("why") if isinstance(st, dict) and st.get("day") == today.isoformat() else None


def _env(workdir) -> dict:
    env = dict(os.environ)
    if workdir:
        env["FACTOTUM_RUN_DIR"] = str(workdir)     # the MCP server records drafts and seen threads there
    return env


def run(cfg: dict, kind: str, prompt: str, *, allowed_tools: list[str] | tuple[str, ...] = (), workdir: Path | str | None = None,
        timeout_s: int | None = None, exec_=subprocess.run, mcp_servers: dict | None = None, resume: str | None = None,
        tools: str | None = None, on_event=None, popen_=subprocess.Popen, model: str | None = None,
        budget_usd: float | None = None) -> RunResult:
    """`on_event` set → stream-json: every event (system init, assistant blocks, tool results, the
    final result) is passed to it as it arrives, so a chat turn can show "searching mail…" live."""
    timeout_s = timeout_s or int(C.get(cfg, f"claude.timeouts_s.{kind}", TIMEOUTS_S.get(kind, DEFAULT_TIMEOUT_S)))
    cwd = str(workdir) if workdir else None
    asked = _asked(cfg, kind, model)
    cmd = command(cfg, kind, allowed_tools, mcp_servers=mcp_servers, resume=resume, tools=tools, stream=on_event is not None,
                  model=model, budget_usd=budget_usd)
    mark = marks.opened(kind, _flag(cmd, "--max-budget-usd"), asked)     # before the child starts (a restart leaves it behind)
    try:
        res = _run_stream(cmd, prompt, cwd, timeout_s, on_event, popen_, _env(workdir), asked) if on_event is not None else \
            _run_json(cmd, prompt, cwd, timeout_s, exec_, workdir, asked)
    except BaseException:
        marks.drop(mark)
        raise
    return marks.attach(res, mark)


def _run_json(cmd: list[str], prompt: str, cwd: str | None, timeout_s: int, exec_, workdir, asked: str) -> RunResult:
    try:
        res = exec_(cmd, input=prompt, capture_output=True, text=True, timeout=timeout_s, cwd=cwd, env=_env(workdir))
    except subprocess.TimeoutExpired:
        return RunResult(False, None, "", 0.0, timeout_s * 1000, error=f"timeout after {timeout_s}s", usage=usage_of(None, asked))
    except FileNotFoundError as e:
        return RunResult(False, None, "", 0.0, 0, error=f"{_MISSING} ({e}): the service runs with systemd's minimal PATH, "
                                                      "so set claude.binary in config to the absolute path (`which claude`)")
    try:
        env = json.loads(res.stdout or "")
        if not isinstance(env, dict):
            raise ValueError
    except (json.JSONDecodeError, ValueError):
        tail = (res.stdout or "")[-1500:] or (res.stderr or "")[-1500:]
        return RunResult(False, None, tail, 0.0, 0, error=f"claude exited {res.returncode} with no JSON envelope: {tail[-300:]}", usage=usage_of(None, asked))
    return _finish(env, res.returncode, res.stderr or "", asked)


def _run_stream(cmd: list[str], prompt: str, cwd: str | None, timeout_s: int, on_event, popen_, env: dict, model: str | None = None) -> RunResult:
    try:
        proc = popen_(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=cwd, env=env)
    except FileNotFoundError as e:
        return RunResult(False, None, "", 0.0, 0, error=f"claude binary not found ({e}): set claude.binary to the absolute path")
    timed_out = threading.Event()

    def _kill():
        timed_out.set()
        try:
            proc.kill()
        except Exception:
            pass
    timer = threading.Timer(timeout_s, _kill)
    timer.daemon = True
    timer.start()
    final: dict | None = None
    try:
        proc.stdin.write(prompt)
        proc.stdin.close()
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(ev, dict):
                continue
            if ev.get("type") == "result":
                final = ev
            try:
                on_event(ev)
            except Exception:
                pass                                 # a UI listener that went away must not kill the run
        rc = proc.wait(timeout=30)
    finally:
        timer.cancel()
    stderr = ""
    try:
        stderr = proc.stderr.read() or ""
    except Exception:
        pass
    if timed_out.is_set():
        return RunResult(False, None, "", _num((final or {}).get("total_cost_usd")), timeout_s * 1000, error=f"timeout after {timeout_s}s",
                         usage=usage_of(final, model))
    if final is None:
        return RunResult(False, None, stderr[-1500:], 0.0, 0, error=f"claude exited {rc} with no result event: {stderr[-300:]}", usage=usage_of(None, model))
    return _finish(final, rc or 0, stderr, model)


# --- one process kept open for a session (Review aloud, stage 4) ------------------------------------------------------
# Measured 2026-11-20 (docs/superpowers/research/2026-11-20-review-aloud/kept-open.md, probe/kept_open.py): `claude -p` with
# stream-json in and out takes one user line per turn on stdin and answers each with its own events and its own `result`; a
# `system/init` comes before every turn; `total_cost_usd`, `modelUsage` and `duration_api_ms` are cumulative for the process,
# `usage` and `num_turns` per turn, and `model_usage_since_last_result` is this turn's alone; closing stdin ends it with exit 0;
# a line written mid-turn is queued as a turn of its own. Nothing here touches a database or knows of sessions.

DISALLOWED_KEPT = ("review_start", "review_apply", "apply_changes", "stage_changes", "mail_draft_new", "mail_draft_reply")
KEPT_PREFIX = "mcp__factotum__"       # every tool a kept process may list; anything else (a built-in tool) ends it
KEPT_INLINE_WRITE = 4096              # a user line longer than this is written on a thread, waited for until the deadline
KEPT_KILL_WAIT_S = 2                  # for a killed process to be reaped
KEPT_JOIN_S = 1                       # for the reader thread to end after the process did
KEPT_ERR_TAIL = 300                   # characters of the stderr file a closed turn reports


def kept_command(cfg: dict, kind: str, *, allowed_tools: list[str] | tuple[str, ...], mcp_servers: dict, model: str | None = None,
                 budget_usd: float | None = None) -> list[str]:
    """The measured command line of a process kept open (kept-open.md), with partial messages so the text comes as it is
    written. Never --bare (no login), --resume (one process is the conversation) or --max-turns (unmeasured whether it counts
    per process). `--tools ""` takes every built-in tool away; the writing tools are listed in --disallowedTools and dropped
    from the allowlist even when a caller names one."""
    m = _asked(cfg, kind, model)
    budget = float(budget_usd if budget_usd is not None else C.get(cfg, f"claude.budgets_usd.{kind}", BUDGETS_USD.get(kind, DEFAULT_BUDGET_USD)))
    denied = [KEPT_PREFIX + t for t in DISALLOWED_KEPT]
    allowed = [t for t in allowed_tools if t not in denied]
    return [str(C.get(cfg, "claude.binary", "claude")), "-p", "--model", m, "--input-format", "stream-json", "--output-format", "stream-json",
            "--verbose", "--include-partial-messages", "--max-budget-usd", str(budget), "--permission-mode", "default", "--setting-sources", "",
            "--disable-slash-commands", "--strict-mcp-config", "--mcp-config", json.dumps({"mcpServers": mcp_servers or {}}, separators=(",", ":")),
            "--tools", "", "--allowedTools", ",".join(allowed), "--disallowedTools", ",".join(denied)]


def kept_init_ok(ev: dict, asked) -> bool:
    """A `system/init` a kept process may go on after: every MCP server asked for (`asked`, names) reports `connected`, and
    the session's `tools` is a list whose every name is one of Factotum's (`mcp__factotum__…`), and each server asked for lists
    at least one tool of its own. No list, or any other tool (Bash, Read, WebFetch…), is not ok: under a stranger's words the
    model must have nothing but the allowlisted tools."""
    tools = ev.get("tools")
    if not isinstance(tools, list) or any(not isinstance(t, str) or not t.startswith(KEPT_PREFIX) for t in tools):
        return False
    servers = ev.get("mcp_servers") if isinstance(ev.get("mcp_servers"), list) else []
    status = {s.get("name"): s.get("status") for s in servers if isinstance(s, dict)}
    if not all(status.get(name) == "connected" for name in asked):
        return False
    # a server asked for that lists none of its tools is as good as none: the model would answer from thin air (2026-11-02)
    return all(any(t.startswith(f"mcp__{name}__") for t in tools) for name in asked)


def _finite(v) -> bool:
    return not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v)


def turn_usage(ev: dict, prev: dict, model: str | None) -> tuple[Usage, float]:
    """One turn's tokens and cost from its `result` event. Tokens and turns are the event's own (`usage`, `num_turns`: per
    turn); the API time is `duration_api_ms` less the previous result's (cumulative); the cost is the sum of
    `model_usage_since_last_result[*].costUSD`, else `total_cost_usd` less the previous result's (cumulative, never this
    turn's alone); the model is the per-turn key that cost most, else `model`. Never raises."""
    ev = ev if isinstance(ev, dict) else {}
    prev = prev if isinstance(prev, dict) else {}
    u = ev.get("usage") if isinstance(ev.get("usage"), dict) else {}
    since = ev.get("model_usage_since_last_result")
    since = {k: v for k, v in since.items() if isinstance(v, dict)} if isinstance(since, dict) else {}
    if since:
        cost = sum(_num(v.get("costUSD")) for v in since.values())
        answered = str(max(since.items(), key=lambda kv: (_num(kv[1].get("costUSD")), _n(kv[1].get("outputTokens"))))[0])
    else:
        cost = max(0.0, _num(ev.get("total_cost_usd")) - _num(prev.get("total_cost_usd")))
        answered = model
    api_ms = max(0, _n(ev.get("duration_api_ms")) - _n(prev.get("duration_api_ms")))
    usage = Usage(answered, _n(u.get("input_tokens")), _n(u.get("output_tokens")), _n(u.get("cache_read_input_tokens")),
                  _n(u.get("cache_creation_input_tokens")), _n(ev.get("num_turns")), api_ms, True)
    return usage, round(cost, 8)


@dataclass
class KeptTurn:
    ok: bool
    text: str                   # the model's text for this turn as passed on (messages joined by "\n")
    error: str | None
    auth_failed: bool
    tools_failed: bool          # the init said a server did not connect or listed a tool not Factotum's: the process was ended
    timed_out: bool             # no result by the deadline: the process group was killed
    closed: bool                # the process ended (or never started) before this turn's result
    usage: Usage
    cost_usd: float             # this turn's own, never the process's running total
    ms: int                     # from the write of the line to the result (or to the end)
    first_text_ms: int | None   # from the write to the first text passed on


def _flag(cmd: list[str], name: str) -> str | None:
    try:
        return str(cmd[cmd.index(name) + 1])
    except (ValueError, IndexError):
        return None


def _servers_of(cmd: list[str]) -> set:
    try:
        servers = json.loads(_flag(cmd, "--mcp-config") or "{}").get("mcpServers") or {}
        return set(servers) if isinstance(servers, dict) else set()
    except (ValueError, AttributeError):
        return set()


def _id_of(v) -> str | None:
    """A tool call's id as the CLI wrote it (`toolu_…`), or None for anything that is not a short string."""
    return v if isinstance(v, str) and 0 < len(v) <= 200 else None


class _Late(Exception):
    """The turn's deadline passed while its listener ran."""


class KeptOpen:
    """One `claude` process kept open: `turn` writes one user line and reads that turn's events until its `result`,
    waiting on a queue a reader thread fills (never on the pipe), each wait bounded by the turn's deadline on the monotonic
    clock. stderr goes to the file the caller names, never a pipe (a full one would stall the process). The process leads a
    session of its own, so a kill takes its children (the MCP server) too. One turn at a time; `kill` may be called from any
    thread and ends a turn in progress (it answers `closed`)."""

    def __init__(self, cmd: list[str], *, env: dict, cwd: str, stderr_path: str, popen_=subprocess.Popen, killpg_=os.killpg):
        self.cmd = list(cmd)
        self.model = _flag(self.cmd, "--model")
        self.asked = _servers_of(self.cmd)
        self.stderr_path = str(stderr_path)
        self._killpg = killpg_
        self._q: queue.Queue = queue.Queue()
        self._prev: dict = {}
        self._lock = threading.Lock()
        self._eof = False
        self._dead = False               # ended by kill / close (or found ended)
        self._cleared = False            # the group has been killed after the process ended: never signal that pid again
        self._writer: threading.Thread | None = None
        self._init_ok = False            # an ok init has been seen on this process: a result before one is not trusted
        self.start_error: str | None = None
        self.proc = None
        self.reader: threading.Thread | None = None
        try:
            with open(self.stderr_path, "w", encoding="utf-8") as err:
                self.proc = popen_(self.cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, text=True, encoding="utf-8",
                                   errors="replace", bufsize=1, cwd=cwd, env=env, start_new_session=True)
        except FileNotFoundError as e:
            self.start_error = f"{_MISSING} ({e}): the service runs with systemd's minimal PATH, so set claude.binary in config to the absolute path (`which claude`)"
            return
        except OSError as e:
            self.start_error = f"claude could not start: {e}"
            return
        self.reader = threading.Thread(target=self._read, daemon=True, name="claude-kept-out")
        self.reader.start()

    # --- the process ----------------------------------------------------------------------------------------------

    @property
    def alive(self) -> bool:
        return self.proc is not None and not self._dead and not self._eof and self.proc.poll() is None

    @property
    def pid(self) -> int | None:
        return self.proc.pid if self.proc is not None else None

    def _read(self) -> None:
        try:
            for line in self.proc.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if isinstance(ev, dict):
                    self._q.put((time.monotonic(), ev))
        except (OSError, ValueError):
            pass
        finally:
            self._q.put((time.monotonic(), None))

    def _write_line(self, data: str, end: float) -> bool:
        """The line written and flushed; a long one on a thread, waited for until `end`: False when the write is still
        blocked then (the caller kills the group, which ends it). OSError / ValueError when the pipe is gone."""
        def write():
            self.proc.stdin.write(data)
            self.proc.stdin.flush()
        if len(data) <= KEPT_INLINE_WRITE:
            write()
            return True
        box: list = []

        def go():
            try:
                write()
                box.append(None)
            except BaseException as e:  # noqa: BLE001 - handed to the turn's thread
                box.append(e)
        t = threading.Thread(target=go, daemon=True, name="claude-kept-in")
        self._writer = t
        t.start()
        t.join(timeout=max(end - time.monotonic(), 0.001))
        if t.is_alive():
            return False
        self._writer = None
        if box and box[0] is not None:
            raise box[0]
        return True

    def _signal_group(self) -> None:
        p = self.proc
        if p is None or self._cleared:
            return
        try:
            self._killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            if p.poll() is None:
                try:
                    p.kill()
                except (ProcessLookupError, OSError):
                    pass

    def _let_go(self) -> None:
        """After the group is dead: stdin closed unless a write is still blocked in it, stdout only once its reader ended."""
        p = self.proc
        w = self._writer
        if not (w is not None and w.is_alive()):
            try:
                p.stdin.close()
            except (OSError, ValueError):
                pass
        if self.reader is not None:
            self.reader.join(timeout=KEPT_JOIN_S)
            if not self.reader.is_alive():
                try:
                    p.stdout.close()
                except (OSError, ValueError):
                    pass

    def kill(self) -> None:
        """SIGKILL to the whole group (the process leads it), reaped within KEPT_KILL_WAIT_S. Never raises; harmless twice."""
        try:
            p = self.proc
            if p is None or self._cleared:
                return
            self._dead = True
            self._signal_group()
            try:
                p.wait(timeout=KEPT_KILL_WAIT_S)
            except subprocess.TimeoutExpired:
                pass
            if p.poll() is not None:
                self._cleared = True
            self._let_go()
        except Exception:  # noqa: BLE001 - kill never raises
            pass

    def close(self, wait_s: float = 5.0) -> int | None:
        """stdin closed (the measured clean end: exit 0), `wait_s` for the process to go, then the group killed (what it
        left behind, or itself). The exit code; None when no process ever started (or it could not be reaped)."""
        p = self.proc
        if p is None:
            return None
        if not self._cleared:
            w = self._writer
            if w is not None and w.is_alive():
                self._signal_group()                     # a write blocked in stdin: its close would wait for that write
            else:
                try:
                    p.stdin.close()
                except (OSError, ValueError):
                    pass
            try:
                p.wait(timeout=max(wait_s, 0.001))
            except subprocess.TimeoutExpired:
                pass
            self.kill()
        return p.returncode

    def _why_closed(self) -> str:
        try:
            with open(self.stderr_path, "rb") as f:
                f.seek(0, os.SEEK_END)
                f.seek(max(0, f.tell() - 4 * KEPT_ERR_TAIL))
                tail = f.read().decode("utf-8", "replace").strip()[-KEPT_ERR_TAIL:]
        except OSError:
            tail = ""
        rc = self.proc.returncode if self.proc is not None else None
        return tail or f"claude exited {rc}"

    # --- one turn -------------------------------------------------------------------------------------------------

    def turn(self, text: str, *, deadline_s: float, on_event=None) -> KeptTurn:
        """One user line and this turn's events to its `result`. `on_event` gets normalised events only: {"type": "init",
        "ok"}, {"type": "text", "text"} (each delta; "\\n" between two messages' or two text blocks' texts, so the text passed
        on is the turn's `text`), {"type": "tool", "name" (without mcp__factotum__), "input"}, {"type": "tool_result", "text",
        "is_error"}; one that raises is ignored, and the deadline is checked after each call. An init that is not ok, a result
        before any ok init, an end before the result or the deadline ends the process. A tool call carries its `id` (the
        `tool_use` block's) and its result the same `id` (the `tool_result` block's `tool_use_id`), None when the CLI wrote
        none, so a result is matched to its call and never to the last one called. {"type": "usage", "message", "input_tokens",
        "cache_read_tokens", "cache_write_tokens", "output_tokens"} is one model call's newest counts as they stream
        (`message_start`, `message_delta`, an `assistant` event's own `usage`), so a turn killed before its `result` still
        tells what it used; `message` names the call (its id, else a number)."""
        t0 = time.monotonic()
        end = t0 + max(float(deadline_s), 0.0)
        if not self._lock.acquire(timeout=max(float(deadline_s), 0.0)):
            return self._out(t0, {}, error="busy: another turn is still running on this process")
        try:
            return self._turn(text, t0, end, deadline_s, on_event)
        finally:
            self._lock.release()

    def _out(self, t0: float, st: dict, *, ok: bool = False, error: str | None = None, auth_failed: bool = False, tools_failed: bool = False,
             timed_out: bool = False, closed: bool = False, usage: Usage | None = None, cost: float = 0.0, at: float | None = None) -> KeptTurn:
        return KeptTurn(ok, "".join(st.get("parts") or []), error, auth_failed, tools_failed, timed_out, closed,
                        usage if usage is not None else usage_of(None, self.model), cost,
                        round(((at if at is not None else time.monotonic()) - t0) * 1000), st.get("first"))

    @staticmethod
    def _emit(on_event, ev: dict) -> None:
        if on_event is None:
            return
        try:
            on_event(ev)
        except Exception:  # noqa: BLE001 - a listener that went away must not end the turn
            pass

    def _ended(self, t0: float, st: dict) -> KeptTurn:
        self._eof = True
        self.kill()
        return self._out(t0, st, closed=True, error=self._why_closed())

    def _bad_init(self, t0: float, st: dict, ev: dict) -> KeptTurn:
        self.kill()
        servers = ev.get("mcp_servers") if isinstance(ev.get("mcp_servers"), list) else []
        tools = ev.get("tools") if isinstance(ev.get("tools"), list) else None
        foreign = [t for t in (tools or []) if not (isinstance(t, str) and t.startswith(KEPT_PREFIX))]
        why = (f"tools not Factotum's: {', '.join(map(str, foreign[:8]))}" if foreign else
               "no tool list in the init" if tools is None else
               "MCP servers not connected: " + json.dumps([{"name": s.get("name"), "status": s.get("status")} for s in servers if isinstance(s, dict)]))
        return self._out(t0, st, tools_failed=True, error="tools: " + why)

    def _turn(self, text: str, t0: float, end: float, deadline_s: float, on_event) -> KeptTurn:
        st: dict = {"parts": [], "first": None, "sep": False, "deltas": False, "msg": None, "n_msg": 0, "usage": {}}
        if self.proc is None:
            return self._out(t0, st, closed=True, error=self.start_error)
        while True:                                       # what a turn left behind is not carried into this one
            try:
                _, ev = self._q.get_nowait()
            except queue.Empty:
                break
            if ev is None:
                return self._ended(t0, st)
            if ev.get("type") == "system" and ev.get("subtype") == "init":
                if not kept_init_ok(ev, self.asked):
                    return self._bad_init(t0, st, ev)
                self._init_ok = True
        if self._eof or self._dead or self.proc.poll() is not None:
            return self._ended(t0, st)
        line = json.dumps({"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": str(text)}]}}) + "\n"
        try:
            if not self._write_line(line, end):
                self.kill()
                return self._out(t0, st, timed_out=True, error=f"timeout after {deadline_s:g}s (the line was not taken)")
        except (OSError, ValueError):
            return self._ended(t0, st)

        def emit(ev: dict) -> None:
            """The listener called, then the deadline checked: a slow listener cannot stretch the turn (A2, 2026-11-21)."""
            self._emit(on_event, ev)
            if time.monotonic() >= end:
                raise _Late()

        def add(s: str, at: float) -> None:
            if not s:
                return
            if st["sep"] and st["parts"]:
                st["parts"].append("\n")
                emit({"type": "text", "text": "\n"})
            st["sep"] = False
            if st["first"] is None:
                st["first"] = round((at - t0) * 1000)
            st["parts"].append(s)
            emit({"type": "text", "text": s})

        try:
            return self._events(t0, st, end, deadline_s, emit, add, on_event)
        except _Late:
            self.kill()
            return self._out(t0, st, timed_out=True, error=f"timeout after {deadline_s:g}s (the listener)")

    def _events(self, t0: float, st: dict, end: float, deadline_s: float, emit, add, on_event) -> KeptTurn:
        while True:
            wait = end - time.monotonic()
            if wait <= 0:
                break
            try:
                at, ev = self._q.get(timeout=wait)
            except queue.Empty:
                break
            if ev is None:
                return self._ended(t0, st)
            typ = ev.get("type")
            if typ == "system" and ev.get("subtype") == "init":
                if not kept_init_ok(ev, self.asked):
                    self._emit(on_event, {"type": "init", "ok": False})
                    return self._bad_init(t0, st, ev)
                self._init_ok = True
                emit({"type": "init", "ok": True})
            elif typ == "stream_event":
                inner = ev.get("event") if isinstance(ev.get("event"), dict) else {}
                if inner.get("type") == "message_start":
                    st["sep"], st["deltas"] = True, False
                    m = inner.get("message") if isinstance(inner.get("message"), dict) else {}
                    st["n_msg"] += 1
                    st["msg"] = str(m["id"]) if isinstance(m.get("id"), str) and m["id"] else st["n_msg"]
                    self._usage(st, st["msg"], m.get("usage"), emit)
                elif inner.get("type") == "message_delta":
                    self._usage(st, st["msg"], inner.get("usage"), emit)
                elif inner.get("type") == "content_block_start":
                    st["sep"] = True                      # a second block of one message is a line of its own (A5)
                elif inner.get("type") == "content_block_delta":
                    d = inner.get("delta") if isinstance(inner.get("delta"), dict) else {}
                    if d.get("type") == "text_delta" and isinstance(d.get("text"), str) and d["text"]:
                        st["deltas"] = True
                        add(d["text"], at)
            elif typ == "assistant":
                msg = ev.get("message") if isinstance(ev.get("message"), dict) else {}
                if isinstance(msg.get("usage"), dict):
                    if isinstance(msg.get("id"), str) and msg["id"]:
                        mid = msg["id"]
                    elif st["msg"] is not None:
                        mid = st["msg"]
                    else:
                        st["n_msg"] += 1
                        mid = st["msg"] = st["n_msg"]
                    self._usage(st, mid, msg.get("usage"), emit)
                for b in msg.get("content") or []:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "text" and isinstance(b.get("text"), str) and not st["deltas"]:
                        st["sep"] = True                  # no partial messages: each block is a message's text
                        add(b["text"], at)
                    elif b.get("type") == "tool_use":
                        name = str(b.get("name") or "")
                        emit({"type": "tool", "id": _id_of(b.get("id")), "name": name[len(KEPT_PREFIX):] if name.startswith(KEPT_PREFIX) else name,
                              "input": b.get("input")})
            elif typ == "user":
                msg = ev.get("message") if isinstance(ev.get("message"), dict) else {}
                content = msg.get("content") if isinstance(msg.get("content"), list) else []
                for b in content:
                    if isinstance(b, dict) and b.get("type") == "tool_result":
                        c = b.get("content")
                        out = c if isinstance(c, str) else "".join(x.get("text", "") for x in (c or []) if isinstance(x, dict)
                                                                    and isinstance(x.get("text"), str))
                        emit({"type": "tool_result", "id": _id_of(b.get("tool_use_id")), "text": out, "is_error": bool(b.get("is_error"))})
            elif typ == "result":
                return self._result(t0, st, ev, at)
        self.kill()
        return self._out(t0, st, timed_out=True, error=f"timeout after {deadline_s:g}s")

    @staticmethod
    def _usage(st: dict, mid, u, emit) -> None:
        """One model call's counts merged with what it reported before (each event names the numbers it knows), and the
        merged counts passed on when any changed."""
        if mid is None or not isinstance(u, dict):
            return
        have = st["usage"].setdefault(mid, {"input_tokens": 0, "cache_read_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0})
        before = dict(have)
        for src, dst in (("input_tokens", "input_tokens"), ("cache_read_input_tokens", "cache_read_tokens"),
                         ("cache_creation_input_tokens", "cache_write_tokens"), ("output_tokens", "output_tokens")):
            if src in u and _finite(u[src]):
                have[dst] = max(have[dst], _n(u[src]))
        if have != before:
            emit(dict({"type": "usage", "message": mid}, **have))

    def _result(self, t0: float, st: dict, ev: dict, at: float) -> KeptTurn:
        usage, cost = turn_usage(ev, self._prev, self.model)
        for k in ("total_cost_usd", "duration_api_ms"):
            if _finite(ev.get(k)):
                self._prev[k] = ev[k]
        said = ev.get("result") if isinstance(ev.get("result"), str) else ""
        ok = not ev.get("is_error") and ev.get("subtype") == "success"
        if ok and not self._init_ok:                      # no ok init was ever seen: the tools are unknown (A2, 2026-11-21)
            self.kill()
            return self._out(t0, st, tools_failed=True, error="tools: a result before any init", usage=usage, cost=cost, at=at)
        if ok:
            if not st["parts"] and said:
                st["parts"].append(said)                  # no text came as it was written: the final message
            return self._out(t0, st, ok=True, usage=usage, cost=cost, at=at)
        auth = bool(_AUTH_RE.search(said))
        why = said[-400:] or str(ev.get("subtype") or "error")
        if auth:
            self.kill()                                   # a headless process cannot sign in again
        return self._out(t0, st, error=("auth: " if auth else "claude: ") + why, auth_failed=auth, usage=usage, cost=cost, at=at)
