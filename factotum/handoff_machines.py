"""The owner's machines for a hand-off to Claude Code, and the ONE function that reaches one (the assistant, stage 5).

Machines live in the config file only (`handoff.machines`, file-only, person-specific: never in code). A machine has a
`route` that must be written (`local`, `ssh` or `copy`; there is no default route), and folders that name a key of the
machine's own wrapper file. On the machine, `tools/factotum-handoff` decides what runs; Factotum's copy of the folder
defaults is for the picker only.

    machines(cfg) -> [machine]                 every configured machine, each with `problem` (a WORDS key) or None
    folders(cfg) -> [folder]                   every folder of every machine, with its machine's name
    folder_for(cfg, project) -> [key]          the folder keys whose `projects` name this project
    folder_on(cfg, machine, repo) -> key|None  the key that holds `repo` on that machine
    may_run_on(cfg, machine, folder) -> [name] only_here: that machine; else every pool machine holding the repo, and it
    argv(cfg, machine, verb, args) -> [str]    the command line, from validated pieces only (no shell ever reads it)
    env_for(machine) -> dict                   the allowlisted environment, nothing else of the Factotum process
    call(cfg, machine, verb, args, stdin=)     THE one function that reaches a machine, through RUN
    clean_status(raw) -> dict                  the wrapper's `status`, bounded and in a fixed shape
    ready(cfg, machine, folder) -> dict        describe, then check; cached READY_CACHE_S; never raises

Readiness is network: it never runs under a lock or inside a GET (the caller's rule). The tests replace RUN; Task 3's
guard in tests/conftest.py makes the real one raise in the suite."""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import threading
import time
from datetime import datetime, timedelta, timezone

from . import config as C

ROUTES = ("local", "ssh", "copy")
WHERES = ("worktree", "branch", "main")
MAYS = ("plan", "edits", "act")                     # in rising order
VERBS = ("describe", "check", "start", "status", "stop")
ARGS = {"describe": (), "check": ("folder",), "start": ("hid", "folder", "where", "may", "budget", "hours", "uuid"),
        "status": ("hid",), "stop": ("hid",)}
PATTERNS = {                                        # the wrapper's own (tools/factotum-handoff PATTERNS)
    "hid": r"[1-9][0-9]{0,8}",
    "folder": r"[a-z0-9][a-z0-9_-]{0,31}",
    "where": r"worktree|branch|main",
    "may": r"plan|edits|act",
    "budget": r"none|[0-9]{1,4}(\.[0-9]{1,2})?",
    "hours": r"[0-9]{1,2}(\.[0-9]{1,2})?",
    "uuid": r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
}
HOST_RE = r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}"        # an ssh-config alias or a host name: no user part, no leading dash
USER_RE = r"[a-z_][a-z0-9_.-]{0,31}"                # a machine's optional `user`, passed as `-l <user>`
NAME_RE = r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,39}"
PATH_RE = r"/[A-Za-z0-9._/@+-]{1,255}"             # a key, known_hosts or wrapper path: no space, quote or % (ssh reads them)
MODEL_RE = r"[A-Za-z0-9][A-Za-z0-9._:\[\]-]{0,63}"
LOOK_RE = r"[A-Za-z0-9._/-]{1,200}"
PROMPT_MAX = 65536
READY_CACHE_S = 120
OUT_MAX = 65536
TEXT_MAX = 4000
CHECK_TIMEOUT_S = 8                                 # handoff.check_timeout_s
START_TIMEOUT_S = 60                                # a start makes a worktree and a unit: longer than a check
KNOWN_HOSTS = "~/.ssh/known_hosts"                  # handoff.known_hosts
WRAPPER = "~/.local/bin/factotum-handoff"           # a local machine's `wrapper`
LOCAL_PYTHON = "/usr/bin/python3"                   # as the key's forced command runs it: -I, so ~/.local/bin is not on sys.path
BUDGET_DEFAULT = 5.00
HOURS_DEFAULT = 4
LOGIN_SOON = timedelta(days=1)
ENV_KEEP = ("PATH", "HOME", "LANG", "LC_ALL", "USER")
ENV_LOCAL = ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")
STATES = ("running", "ended", "unknown")
ENDED_BY = ("done", "time_limit", "stop", "gone", "not_started", "reboot")
WHYS = ("identity",)                                # a state "unknown" for a run the wrapper knows: identity not established
SUPERVISOR = ("alive", "ended", "starting", "gone")
USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
MODEL_USAGE_KEYS = ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens", "costUSD")

WORDS = {
    "no_route": "That machine has no route in the config file.",
    "no_key": "No key is set for hand-offs.",
    "timeout": "{machine} did not answer in {n} seconds.",
    "refused": "{machine} refused that.",
    "bad_reply": "{machine} gave an answer Factotum cannot read.",
    "not_signed_in": "Claude Code is not signed in on {machine}.",
    "login_soon": "Claude Code on {machine} needs signing in again within a day.",
    "login_unknown": "{machine} did not say when its Claude Code login ends.",
    "copy_only": "{machine} is for copying only.",
    "folder": "The {folder} folder on {machine} is not ready. {why}",
    "off": "Hand-offs are off. They can be switched on in Settings.",
    # why a folder is not ready, after "The {folder} folder on {machine} is not ready."
    "f_missing": "It is not there.",
    "f_not_a_checkout": "It is not a git checkout.",
    "f_remote": "Its origin is another repository.",
    "f_not_ignored": "Git does not ignore its worktrees folder.",
    "f_dirty": "It has changes that are not committed.",
    "f_unlisted": "The machine's own file does not list it.",
    "f_unknown": "The machine did not say why.",
    "f_other_repo": "The machine's own file says it holds another repository.",
}

RUN = subprocess.run                                # read at call time; the suite's guard replaces it


class MachineError(RuntimeError):
    """off | no_route | no_key | timeout | refused | bad_reply | copy_only"""

    def __init__(self, why: str):
        super().__init__(why)
        self.why = why


# --- the config file --------------------------------------------------------------------------------------------------

def enabled(cfg: dict) -> bool:
    """`handoff.enabled`, off when absent and off for anything but the boolean true (the text "true" is off): Task 3 adds
    the Settings key; the effective config carries an override."""
    return C.get(cfg, "handoff.enabled", False) is True


def _home_path(v):
    """A path from the config with ~ expanded, when it is absolute and holds only plain characters; else None."""
    if not isinstance(v, str) or not v:
        return None
    p = os.path.expanduser(v) if v.startswith("~/") else v
    return p if re.fullmatch(PATH_RE, p) and "/../" not in p + "/" else None


def _num(v, lo: float, hi: float):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    try:
        f = float(v)
    except OverflowError:
        return None
    return f if math.isfinite(f) and lo < f <= hi else None


def _look(v) -> list | None:
    if not isinstance(v, list) or len(v) > 8:
        return None
    for p in v:
        if not isinstance(p, str) or not re.fullmatch(LOOK_RE, p) or p.startswith(("/", "-")) or ".." in p.split("/"):
            return None
    return list(v)


def _folder(raw, machine: str):
    """One folder entry, cleaned, or None when it cannot be offered (a key, a repo or a value outside its set)."""
    if not isinstance(raw, dict):
        return None
    key, repo = raw.get("key"), raw.get("repo")
    if not isinstance(key, str) or not re.fullmatch(PATTERNS["folder"], key):
        return None
    if not isinstance(repo, str) or not repo or len(repo) > 200 or any(ord(c) < 33 or ord(c) == 127 for c in repo):
        return None
    where, may = raw.get("where", "worktree"), raw.get("may", "act")
    if where not in WHERES or may not in MAYS:
        return None
    budget = raw.get("budget_usd", BUDGET_DEFAULT)
    if budget is not None:
        budget = _num(budget, 0, 9999.99)
        if budget is None:
            return None
    hours = _num(raw.get("hours", HOURS_DEFAULT), 0, 99)
    look = _look(raw.get("look_first", []))
    projects = raw.get("projects", [])
    if hours is None or look is None or not isinstance(projects, list) or any(not isinstance(p, str) for p in projects):
        return None
    only = raw.get("only_here", False)
    if type(only) is not bool:
        return None
    return {"key": key, "repo": repo, "machine": machine, "projects": list(projects), "only_here": only, "where": where,
            "may": may, "budget_usd": budget, "hours": hours, "look_first": look}


def machines(cfg: dict) -> list:
    """`handoff.machines` in config order, each {name, aliases, route, host, wrapper, pool, context_indexed, folders,
    problem}: `problem` is a WORDS key (no_route: no route, an unknown one, an ssh machine with no usable host, a local one
    with no usable wrapper path; no_key: an ssh machine and no usable `handoff.ssh_key`) or None. An entry with no usable
    name, or a name already taken, is left out."""
    raw = C.get(cfg, "handoff.machines", []) or []
    if not isinstance(raw, list):
        return []
    out, names = [], set()
    key = _home_path(C.get(cfg, "handoff.ssh_key"))
    for m in raw[:32]:
        if not isinstance(m, dict):
            continue
        name = m.get("name")
        if not isinstance(name, str) or not re.fullmatch(NAME_RE, name) or name.lower() in names:
            continue
        names.add(name.lower())
        aliases = [a for a in (m.get("aliases") or []) if isinstance(a, str) and re.fullmatch(NAME_RE, a)] \
            if isinstance(m.get("aliases"), list) else []
        route = m.get("route")
        host = m.get("host") if isinstance(m.get("host"), str) else ""
        user = m.get("user") if isinstance(m.get("user"), str) else None
        wrapper = _home_path(m.get("wrapper", WRAPPER))
        problem = None
        if route not in ROUTES:
            problem, route = "no_route", None
        elif route == "ssh" and not re.fullmatch(HOST_RE, host):
            problem = "no_route"
        elif route == "ssh" and "user" in m and (user is None or not re.fullmatch(USER_RE, user)):
            problem = "no_route"
        elif route == "ssh" and key is None:
            problem = "no_key"
        elif route == "local" and wrapper is None:
            problem = "no_route"
        fs = [f for f in (_folder(x, name) for x in (m.get("folders") or [] if isinstance(m.get("folders"), list) else []))
              if f is not None]
        out.append({"name": name, "aliases": aliases, "route": route, "host": host if route == "ssh" else "",
                    "user": user if route == "ssh" else None,
                    "wrapper": wrapper if route == "local" else None, "pool": m.get("pool") is True,
                    "context_indexed": m.get("context_indexed") is True, "folders": fs, "problem": problem})
    return out


def machine(cfg: dict, name: str):
    """The machine called `name` (or one of its aliases), case-blind, or None."""
    if not isinstance(name, str):
        return None
    n = name.strip().lower()
    for m in machines(cfg):
        if m["name"].lower() == n or n in (a.lower() for a in m["aliases"]):
            return m
    return None


def folders(cfg: dict) -> list:
    """{key, repo, machine, projects, only_here, where, may, budget_usd, hours, look_first} for every folder of every
    machine, in config order."""
    return [f for m in machines(cfg) for f in m["folders"]]


def folder_for(cfg: dict, project) -> list:
    if not isinstance(project, str) or not project.strip():
        return []
    p = project.strip().lower()
    out = []
    for f in folders(cfg):
        if any(x.strip().lower() == p for x in f["projects"]) and f["key"] not in out:
            out.append(f["key"])
    return out


def folder_on(cfg: dict, machine_name: str, repo: str):
    m = machine(cfg, machine_name)
    for f in (m["folders"] if m else []):
        if f["repo"] == repo:
            return f["key"]
    return None


def may_run_on(cfg: dict, machine_name: str, folder_key: str) -> list:
    """Where a hand-off for that folder entry may run: only that machine when it is `only_here`; otherwise every pool
    machine whose folders hold the same repo, and the entry's own machine, in config order."""
    ms = machines(cfg)
    own = machine(cfg, machine_name)
    entry = next((f for f in (own["folders"] if own else []) if f["key"] == folder_key), None)
    if entry is None:
        return []
    if entry["only_here"]:
        return [own["name"]]
    return [m["name"] for m in ms
            if m["name"] == own["name"] or (m["pool"] and any(f["repo"] == entry["repo"] for f in m["folders"]))]


# --- the command line and the environment -----------------------------------------------------------------------------

def timeout_s(cfg: dict) -> int:
    v = C.get(cfg, "handoff.check_timeout_s", CHECK_TIMEOUT_S)
    return v if type(v) is int and 1 <= v <= 60 else CHECK_TIMEOUT_S


def _checked(verb, args) -> list:
    """The verb and its arguments when each matches its pattern exactly, else MachineError("refused") before anything runs."""
    if not isinstance(verb, str) or verb not in VERBS:
        raise MachineError("refused")
    args = list(args) if isinstance(args, (list, tuple)) else None
    if args is None or len(args) != len(ARGS[verb]):
        raise MachineError("refused")
    for name, a in zip(ARGS[verb], args):
        if type(a) is not str or not re.fullmatch(PATTERNS[name], a):
            raise MachineError("refused")
    return args


def _usable(cfg: dict, name: str) -> dict:
    if not enabled(cfg):
        raise MachineError("off")
    m = machine(cfg, name)
    if m is None:
        raise MachineError("no_route")
    if m["problem"]:
        raise MachineError(m["problem"])
    if m["route"] == "copy":
        raise MachineError("copy_only")
    return m


def argv(cfg: dict, machine_name: str, verb: str, args) -> list:
    """The command line for one verb on one machine, from validated pieces only: the host, the key and known_hosts from
    the config; every option fixed here, never one taken from a task, a prompt or a model."""
    args = _checked(verb, args)
    m = _usable(cfg, machine_name)
    if m["route"] == "local":
        return [LOCAL_PYTHON, "-I", m["wrapper"], verb, *args]
    key = _home_path(C.get(cfg, "handoff.ssh_key"))
    known = _home_path(C.get(cfg, "handoff.known_hosts", KNOWN_HOSTS))
    if key is None:
        raise MachineError("no_key")
    if known is None or not re.fullmatch(HOST_RE, m["host"]):
        raise MachineError("no_route")
    if m["user"] is not None and not re.fullmatch(USER_RE, m["user"]):
        raise MachineError("no_route")
    # The design names a machine by an ssh-config alias, so ~/.ssh/config is still read; `ControlPath=none` keeps a
    # multiplexed login of the owner's own from carrying the command instead of the restricted key.
    return ["ssh", "-T", "-i", key, "-o", "IdentitiesOnly=yes", "-o", "IdentityAgent=none", "-o", "BatchMode=yes",
            "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={known}", "-o", f"ConnectTimeout={timeout_s(cfg)}",
            "-o", "ClearAllForwardings=yes", "-o", "RequestTTY=no", "-o", "PermitLocalCommand=no", "-o", "ControlPath=none",
            *(["-l", m["user"]] if m["user"] else []), "--", m["host"], verb, *args]


def env_for(machine: dict) -> dict:
    """The environment of the ssh or wrapper process: the allowlist read from this process, nothing else (no secret of
    `.env` ever reaches a machine)."""
    keep = ENV_KEEP + (ENV_LOCAL if (machine or {}).get("route") == "local" else ())
    return {k: os.environ[k] for k in keep if k in os.environ and "\0" not in os.environ[k]}


def budget_token(budget_usd) -> str:
    """The wrapper's budget token: "none" for no cap, else the dollars with two decimals."""
    if budget_usd is None:
        return "none"
    v = _num(budget_usd, 0, 9999.99)
    if v is None:
        raise MachineError("refused")
    return "%.2f" % v


def hours_token(hours) -> str:
    v = _num(hours, 0, 99.99)
    if v is None:
        raise MachineError("refused")
    return ("%.2f" % v).rstrip("0").rstrip(".")


def call(cfg: dict, machine_name: str, verb: str, args=(), *, stdin: bytes | None = None, timeout: float | None = None) -> dict:
    """THE one function that reaches a machine. Every check is made before RUN: hand-offs on, the machine usable, the
    verb one of five, every argument its pattern, stdin only for start (UTF-8, no NUL, at most PROMPT_MAX bytes). RUN gets
    the argv list (never a shell), the prompt as `input`, the allowlisted environment and a timeout. The answer is one
    JSON object from stdout of at most OUT_MAX bytes; exit 2 is MachineError("refused")."""
    args = _checked(verb, args)
    m = _usable(cfg, machine_name)
    if verb == "start":
        if not isinstance(stdin, bytes) or not stdin or len(stdin) > PROMPT_MAX or b"\0" in stdin:
            raise MachineError("refused")
        try:
            stdin.decode("utf-8")
        except UnicodeDecodeError:
            raise MachineError("refused") from None
    elif stdin is not None:
        raise MachineError("refused")
    cmd = argv(cfg, m["name"], verb, args)
    t = timeout if isinstance(timeout, (int, float)) and 0 < timeout <= 600 else \
        (max(START_TIMEOUT_S, timeout_s(cfg)) if verb == "start" else timeout_s(cfg))
    try:
        r = RUN(cmd, input=stdin if stdin is not None else b"", capture_output=True, env=env_for(m), timeout=t,
                shell=False, check=False)
    except subprocess.TimeoutExpired:
        raise MachineError("timeout") from None
    except OSError:
        raise MachineError("bad_reply") from None
    if r.returncode == 2:
        raise MachineError("refused")
    out = r.stdout if isinstance(r.stdout, bytes) else b""
    if r.returncode != 0 or len(out) > OUT_MAX:
        raise MachineError("bad_reply")
    try:
        v = json.loads(out.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise MachineError("bad_reply") from None
    if not isinstance(v, dict):
        raise MachineError("bad_reply")
    return v


# --- what comes back --------------------------------------------------------------------------------------------------

_CONTROL = re.compile("[\x00-\x09\x0b-\x1f\x7f-\x9f  ]")
_ISO = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?(Z|[+-][0-9]{2}:?[0-9]{2})?"


# A terminal escape sequence (CSI, OSC, a two-character escape), bounded: taken out BEFORE the control characters, or the
# escape character alone would go and "[31m" stay behind (handoff._ANSI is the same pattern).
_ANSI = re.compile(r"\x1b\[[0-9;?]{0,32}[ -/]{0,4}[@-~]|\x1b\][^\x07\x1b]{0,400}(?:\x07|\x1b\\)?|\x1b[ -/]{1,2}[0-~]|\x1b[@-_]")


def clean_text(s, cap: int = TEXT_MAX) -> str:
    """Text a session wrote: terminal escape sequences out, then control characters (a line break kept), at most `cap`
    characters."""
    if not isinstance(s, str):
        return ""
    return _CONTROL.sub("", _ANSI.sub("", s[: cap * 2]).replace("\r\n", "\n"))[:cap]


def _count(v, hi: int = 10 ** 12):
    return v if type(v) is int and 0 <= v <= hi else None


def _cost(v):
    f = _num(v, -1e-12, 1000)
    return None if f is None else max(f, 0.0)


def _head(v):
    """A commit hash, "" (the remote had no such branch) or None (not read)."""
    return v if isinstance(v, str) and re.fullmatch(r"[0-9a-f]{40,64}|", v) else None


def clean_status(raw) -> dict:
    """The wrapper's `status` in a fixed shape: a state of STATES, an end of ENDED_BY, a cost finite in 0..1000, counts
    as whole numbers, the session's text at most 4,000 characters with control characters out; any other key dropped.
    `result` may be None (no result line yet, or none was written). A state "ended" with `alive` true never comes from
    a wrapper of this version; a caller treats it as running."""
    r = raw if isinstance(raw, dict) else {}
    heads = r.get("default_heads") if isinstance(r.get("default_heads"), dict) else {}
    out = {"state": r.get("state") if r.get("state") in STATES else "unknown",
           "why": r.get("why") if r.get("why") in WHYS else None,
           "last_event_at": r["last_event_at"] if isinstance(r.get("last_event_at"), str)
           and re.fullmatch(_ISO, r["last_event_at"]) else None,
           "alive": r.get("alive") is True,
           "exit_code": r["exit_code"] if type(r.get("exit_code")) is int and -255 <= r["exit_code"] <= 255 else None,
           "ended_by": r.get("ended_by") if r.get("ended_by") in ENDED_BY else None,
           "session_id": r["session_id"] if isinstance(r.get("session_id"), str)
           and re.fullmatch(PATTERNS["uuid"], r["session_id"]) else None,
           "result": None,
           "remote_main_moved": r["remote_main_moved"] if type(r.get("remote_main_moved")) is bool else None,
           "default_moved": r["default_moved"] if type(r.get("default_moved")) is bool else None,
           "default_heads": {k: _head(heads.get(k)) for k in ("before", "after")},
           "supervisor": r.get("supervisor") if r.get("supervisor") in SUPERVISOR else None,
           "worktree": clean_text(r["worktree"], 300).replace("\n", "") or None if isinstance(r.get("worktree"), str) else None,
           "branch": r["branch"] if isinstance(r.get("branch"), str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,99}", r["branch"]) else None}
    res = r.get("result")
    if isinstance(res, dict):
        usage = res.get("usage") if isinstance(res.get("usage"), dict) else {}
        mu = res.get("modelUsage") if isinstance(res.get("modelUsage"), dict) else {}
        out["result"] = {
            "subtype": res["subtype"] if isinstance(res.get("subtype"), str) and re.fullmatch(r"[a-z_]{1,40}", res["subtype"]) else None,
            "is_error": res.get("is_error") is True,
            "text_cut": res.get("text_cut") is True,
            "total_cost_usd": _cost(res.get("total_cost_usd")),
            "usage": {k: _count(usage.get(k)) or 0 for k in USAGE_KEYS},
            "modelUsage": {k: {f: (_cost(v.get(f)) if f == "costUSD" else _count(v.get(f))) or 0 for f in MODEL_USAGE_KEYS}
                           for k, v in list(mu.items())[:8] if isinstance(k, str) and re.fullmatch(MODEL_RE, k) and isinstance(v, dict)},
            "num_turns": _count(res.get("num_turns"), 10 ** 6),
            "permission_denials": _count(res.get("permission_denials"), 10 ** 6) or 0,
            "text": clean_text(res.get("text")),
        }
    return out


# --- readiness --------------------------------------------------------------------------------------------------------

_READY: dict = {}
_READY_LOCK = threading.Lock()


def forget() -> None:
    """Drop every cached readiness (a test, or Check now on every machine)."""
    with _READY_LOCK:
        _READY.clear()


def _said(why: str, name: str, cfg: dict) -> str:
    return WORDS[why].format(machine=name, n=timeout_s(cfg))


def _expiry(v):
    if not isinstance(v, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9:.]{5,15}(Z|[+-][0-9]{2}:?[0-9]{2})?", v):
        return None
    try:
        d = datetime.fromisoformat(v.replace("Z", "+00:00").replace(" ", "T"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _limits(v):
    if not isinstance(v, dict):
        return None
    where = v.get("where")
    out = {"where": [w for w in where if w in WHERES] if isinstance(where, list) else [],
           "most": v.get("most") if v.get("most") in MAYS else "plan",
           "max_budget_usd": _num(v.get("max_budget_usd"), 0, 9999.99) or 0.0,
           "uncapped": v.get("uncapped") is True,
           "max_hours": _num(v.get("max_hours"), 0, 99) or 0.0}
    return out


def ready(cfg: dict, machine_name: str, folder: str | None = None, *, fresh: bool = False, now: float | None = None) -> dict:
    """{ok, why, folders: {key: {ok, why, limits}}, claude: {version, auth_method, login_expires_at}, warn, checked_at} for
    one machine (and only `folder` when given): the wrapper's describe, then check for each folder. Cached READY_CACHE_S
    unless `fresh`. Never raises: a failure is ok False with its sentence."""
    t = time.time() if now is None else now
    ckey = (str(machine_name).lower(), folder, _fingerprint(cfg))
    with _READY_LOCK:
        hit = _READY.get(ckey)
        if hit and not fresh and 0 <= t - hit[0] < READY_CACHE_S:
            return hit[1]
    res = _ready(cfg, machine_name, folder, t)
    with _READY_LOCK:
        _READY[ckey] = (t, res)
    return res


def _fingerprint(cfg) -> str:
    """The hand-off part of the config, so a cached answer never outlives a change of it (the switch in Settings)."""
    try:
        return json.dumps(C.get(cfg, "handoff") if isinstance(cfg, dict) else None, sort_keys=True, default=str)
    except (TypeError, ValueError):
        return "?"


def _ready(cfg, name, folder, t) -> dict:
    stamp = datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = {"ok": False, "why": None, "folders": {}, "claude": {"version": None, "auth_method": None, "login_expires_at": None},
           "warn": None, "checked_at": stamp}
    shown = name if isinstance(name, str) else "That machine"
    try:
        if not enabled(cfg):
            out["why"] = WORDS["off"]
            return out
        m = machine(cfg, name)
        if m is None:
            out["why"] = WORDS["no_route"]
            return out
        shown = m["name"]
        if m["problem"]:
            out["why"] = _said(m["problem"], shown, cfg)
            return out
        if m["route"] == "copy":
            out["why"] = _said("copy_only", shown, cfg)
            return out
        try:
            d = call(cfg, shown, "describe")
        except MachineError as e:
            out["why"] = _said(e.why, shown, cfg)
            return out
        c = d.get("claude") if isinstance(d.get("claude"), dict) else {}
        version = c.get("version") if isinstance(c.get("version"), str) and re.fullmatch(r"[A-Za-z0-9 ._()+-]{1,80}", c["version"]) else None
        method = c.get("auth_method") if isinstance(c.get("auth_method"), str) and re.fullmatch(r"[A-Za-z0-9._-]{1,40}", c["auth_method"]) else None
        exp = _expiry(c.get("login_expires_at"))
        out["claude"] = {"version": version, "auth_method": method,
                         "login_expires_at": exp.strftime("%Y-%m-%dT%H:%M:%SZ") if exp else None}
        when = datetime.fromtimestamp(t, timezone.utc)
        if c.get("logged_in") is not True or (exp is not None and exp <= when):
            out["why"] = _said("not_signed_in", shown, cfg)
            return out
        if exp is None:
            out["warn"] = _said("login_unknown", shown, cfg)
        elif exp - when < LOGIN_SOON:
            out["warn"] = _said("login_soon", shown, cfg)
        theirs = d.get("folders") if isinstance(d.get("folders"), dict) else {}
        mine = [f for f in m["folders"] if folder is None or f["key"] == folder]
        for f in mine:
            k = f["key"]
            lim = _limits(theirs.get(k))
            if lim is None:
                out["folders"][k] = {"ok": False, "why": WORDS["folder"].format(folder=k, machine=shown, why=WORDS["f_unlisted"]),
                                     "limits": None}
                continue
            remote = (theirs.get(k) or {}).get("remote")
            if isinstance(remote, str) and remote.strip().lower() != f["repo"].strip().lower():      # the key holds another repository there
                out["folders"][k] = {"ok": False, "why": WORDS["folder"].format(folder=k, machine=shown, why=WORDS["f_other_repo"]),
                                     "limits": lim}
                continue
            try:
                ch = call(cfg, shown, "check", [k])
            except MachineError as e:
                out["folders"][k] = {"ok": False, "why": _said(e.why, shown, cfg), "limits": lim}
                continue
            if ch.get("ok") is True:
                out["folders"][k] = {"ok": True, "why": None, "limits": lim}
            else:
                w = ch.get("why")
                said = WORDS.get("f_" + w) if isinstance(w, str) and ("f_" + w) in WORDS else WORDS["f_unknown"]
                out["folders"][k] = {"ok": False, "why": WORDS["folder"].format(folder=k, machine=shown, why=said), "limits": lim}
        if folder is not None and not (out["folders"].get(folder) or {}).get("ok"):
            out["why"] = (out["folders"].get(folder) or {}).get("why") or WORDS["folder"].format(
                folder=folder, machine=shown, why=WORDS["f_unlisted"])
            return out
        out["ok"] = True
        return out
    except Exception:                                   # never raises: a reply nothing above foresaw is unreadable
        out["ok"] = False
        out["why"] = _said("bad_reply", shown, cfg)
        return out
