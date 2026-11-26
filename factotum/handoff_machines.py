"""The owner's machines for a hand-off to Claude Code, and the ONE function that reaches one (the assistant, stage 5).

Machines live in the config file only (`handoff.machines`, file-only, person-specific: never in code). A machine has a
`route` that must be written (`local`, `ssh` or `copy`; there is no default route). Since hand-off approval the FOLDERS are
a Settings value (`handoff.folders`, each entry naming its machine, its absolute path and the card's defaults, cleaned by
`folder_entry`), and the machines switched off another (`handoff.machines_off`); a machine entry's own `folders` in the
file is no longer read (`file_folders` says it has some). On the machine, `tools/factotum-handoff` (version 2) decides what
runs and starts nothing without a passkey's signature over the exact request.

    machines(cfg) -> [machine]                 every configured machine, each with `problem` (a WORDS key) or None, `off`,
                                               `file_folders` and its `folders` from handoff.folders
    folder_entry(raw, cfg) -> dict | None      one handoff.folders entry, cleaned to its fields, or None
    folders_problem(cfg, value) / machines_off_problem(cfg, value) -> WORDS key | None   for the Settings routes
    new_key(cfg, machine, repo) -> str         a folder key made from the repository's name, unique on that machine
    folders(cfg) -> [folder]                   every folder of every machine that is not off
    folder_for(cfg, project) -> [key]          the folder keys whose `projects` name this project
    folder_on(cfg, machine, repo) -> key|None  the key that holds `repo` on that machine
    may_run_on(cfg, machine, folder) -> [name] only_here: that machine; else every pool machine holding the repo, and it
    argv(cfg, machine, verb, args) -> [str]    the command line, from validated pieces only (no shell ever reads it)
    env_for(machine) -> dict                   the allowlisted environment, nothing else of the Factotum process
    call(cfg, machine, verb, args, stdin=)     THE one function that reaches a machine, through RUN
    check_path(cfg, machine, path) -> dict     the wrapper's `check` of any path, cleaned (raises MachineError)
    clean_status(raw) -> dict                  the wrapper's `status`, bounded and in a fixed shape
    ready(cfg, machine, folder) -> dict        describe (version 2, its limits and approvers), then check of each folder;
                                               cached READY_CACHE_S; never raises
    last_ready(machine, folder) -> dict | None the newest answer, kept for display with its checked_at (never for a send)
    REQUEST_WHY, request_why(why) -> key       a refusal key of the wrapper's to the WORDS key of its sentence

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
VERSION = "2"                                       # the wrapper's version this code speaks; another is `old_wrapper`
# The wrapper's six verbs, exactly (version 2 has no `start`: a run starts only through request, then approve).
VERBS = ("describe", "check", "request", "approve", "status", "stop")
ARGS = {"describe": (), "check": (), "request": ("hid",), "approve": ("hid",), "status": ("hid",), "stop": ("hid",)}
STDIN_VERBS = ("check", "request", "approve")       # one JSON object on stdin, built by `call`
REACH_WHEN_OFF = ("status", "stop")                 # an off machine's live run is still followed and can be stopped
REQUEST_MAX = 450_000                               # the wrapper's REQUEST_MAX: the whole stdin object, in bytes
FOLDER_PATH_MAX = 1024                              # the wrapper's PATH_MAX, in bytes of UTF-8
ALLOW_MAX = 32                                      # a folder's command allow list: entries, each at most ALLOW_ITEM_MAX
ALLOW_ITEM_MAX = 200
FOLDERS_MAX = 64
PROJECTS_MAX = 32
APPROVERS_MAX = 8
BRANCH_RE = r"[A-Za-z0-9][A-Za-z0-9._/-]{0,99}"     # the wrapper's own
B64U_RE = r"[A-Za-z0-9_-]{1,1400}"
RP_RE = r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*"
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
START_TIMEOUT_S = 60                                # request and approve (a worktree and a unit): longer than a check
KNOWN_HOSTS = "~/.ssh/known_hosts"                  # handoff.known_hosts
WRAPPER = "~/.local/bin/factotum-handoff"           # a local machine's `wrapper`
LOCAL_PYTHON = "/usr/bin/python3"                   # as the key's forced command runs it: -I, so ~/.local/bin is not on sys.path
BUDGET_DEFAULT = 5.00
HOURS_DEFAULT = 4
LOGIN_SOON = timedelta(days=1)
ENV_KEEP = ("PATH", "HOME", "LANG", "LC_ALL", "USER")
ENV_LOCAL = ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")
STATES = ("running", "ended", "unknown", "pending")          # pending: the request waits there, not approved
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
    "f_remote": "It has no origin the machine can use.",
    "f_not_ignored": "Git does not ignore its worktrees folder.",
    "f_dirty": "It has changes that are not committed.",
    "f_unlisted": "Settings has no such folder on that machine.",
    "f_unknown": "The machine did not say why.",
    "f_other_repo": "Its origin is not the repository saved for it.",
    "f_not_yours": "It belongs to another user there.",
    "f_git_config": "Its git settings could run a program, so the machine will not use it.",
    # hand-off approval
    "old_wrapper": "This machine's wrapper is older. Install the new one.",
    "no_approver": "{machine} trusts no passkey yet. Add the approve block from Settings to its own file.",
    "machine_off": "{machine} is switched off in Settings.",
    "file_folders": "Folders in the file are no longer read. Add them in Settings.",
    # why a folders value or a machines-off value cannot be saved (folders_problem, machines_off_problem)
    "folders_list": "The folders must be a list.",
    "folders_many": "That is more folders than Factotum keeps.",
    "folder_bad": "A folder must be a set of named values.",
    "folder_machine": "A folder names a machine the config file does not have.",
    "folder_key": "A folder's name must be a short word of small letters, digits and dashes.",
    "folder_path": "A folder's path must be a whole path from the top, with no control characters.",
    "folder_repo": "A folder's repository name is missing or has spaces or control characters.",
    "folder_branch": "A folder's default branch is missing or is not a branch name.",
    "folder_where": "A folder's place to run must be a worktree, a branch or main.",
    "folder_may": "What a folder's run may do must be plan, edits or act.",
    "folder_budget": "A folder's budget must be a number of dollars with at most two decimals, or none.",
    "folder_hours": "A folder's time limit must be a number of hours with at most two decimals.",
    "folder_look": "A folder's files to look at first must be paths inside it.",
    "folder_projects": "A folder's projects must be a list of names.",
    "folder_only_here": "Whether a folder runs only on its machine must be true or false.",
    "folder_allow": "A folder's allowed commands must be at most 32, each at most 200 characters, none starting with a dash.",
    "folder_model": "A folder's model must be one model name.",
    "folder_twice": "Two folders on one machine have the same name.",
    "off_list": "The machines switched off must be a list of names.",
    "off_unknown": "A machine switched off is not in the config file.",
    # what a machine answered to check, request or approve (REQUEST_WHY): fixed sentences, never a machine's own words
    "r_seen": "{machine} has seen that request number before. Send it again for a new one.",
    "r_no_approver": "{machine} trusts no passkey yet, so it cannot approve a run.",
    "r_limits": "That is more than {machine} allows. Its own file sets the limits.",
    "r_missing": "The folder is not there on {machine}.",
    "r_not_yours": "The folder on {machine} belongs to another user.",
    "r_git_config": "The folder's git settings on {machine} could run a program, so it will not use them.",
    "r_not_a_checkout": "The folder on {machine} is not the top of a git checkout.",
    "r_remote": "The folder on {machine} has no origin it can use.",
    "r_no_default_branch": "The folder on {machine} has no local copy of its default branch.",
    "r_path": "The place for this run in the folder on {machine} is taken or not a plain folder.",
    "r_not_ignored": "Git does not ignore the worktrees folder of that checkout on {machine}.",
    "r_dirty": "The folder on {machine} has changes that are not committed.",
    "r_wrong_branch": "The folder on {machine} is not on its default branch.",
    "r_busy": "{machine} is running as many hand-offs as it allows.",
    "r_detach": "{machine} could not start the run in a unit of its own.",
    "r_lapsed": "The request on {machine} waited too long and lapsed.",
    "r_unknown": "{machine} holds no such request.",
    "r_not_approved": "{machine} did not accept that approval.",
    "r_changed": "Something in the folder on {machine} changed since the request.",
    "r_worktree": "{machine} could not make the run's worktree.",
    "r_launch": "{machine} began to start the run and stopped.",
    # the file's place said without its leading dot (speakable joins " ." to the word before): ~/.config/factotum-handoff/config.json
    "file_refused": "That machine's own file was refused. Open factotum-handoff/config.json in the hidden config folder of your home "
                    "folder there: a file that still lists folders, or one others can write, is refused.",
}

# Every `why` the version 2 wrapper answers to check, request or approve (its REQUEST_WHYS, UNTOUCHED and TOUCHED), each to
# the WORDS key of its sentence: a refusal is a key matched against this table, never a machine's own words. A key not in
# it reads as bad_reply (request_why).
REQUEST_WHY = {k: "r_" + k for k in (
    "seen", "no_approver", "limits", "missing", "not_yours", "git_config", "not_a_checkout", "remote", "no_default_branch",
    "path", "not_ignored", "dirty", "wrong_branch", "busy", "detach", "lapsed", "unknown", "not_approved", "changed",
    "worktree", "launch")}
# What a folder's `check` says is wrong, after "The {folder} folder on {machine} is not ready."
CHECK_WHY = {"missing": "f_missing", "not_yours": "f_not_yours", "git_config": "f_git_config", "not_a_checkout": "f_not_a_checkout",
             "remote": "f_remote"}


def request_why(why) -> str:
    """The WORDS key for a refusal key a machine answered; anything not in REQUEST_WHY is bad_reply."""
    return REQUEST_WHY.get(why, "bad_reply") if isinstance(why, str) else "bad_reply"


RUN = subprocess.run                                # read at call time; the suite's guard replaces it


class MachineError(RuntimeError):
    """off | no_route | no_key | timeout | refused | bad_reply | copy_only | machine_off. `key`: for a `refused` the wrapper
    answered with exit 2, the one refusal key it wrote on stderr when that is exactly one of REFUSE_KEYS, else None (its
    stderr is never repeated)."""

    def __init__(self, why: str, key: str | None = None):
        super().__init__(why)
        self.why = why
        self.key = key


# Every key the wrapper writes on stderr as "factotum-handoff: refused: <key>" before exit 2 (its `refuse(...)` calls and the
# checkout's own refusals; tests/test_handoff_machines.py reads them from the wrapper's source). `config`: its own file.
REFUSE_KEYS = ("arguments", "busy", "changed", "claimed", "command", "config", "detach", "dirty", "empty", "git_config", "lapsed",
               "limits", "no_approver", "no_default_branch", "no_job", "not_approved", "not_ignored", "not_text", "path", "seen",
               "stdin", "too_long", "unknown", "verb", "worktree", "wrong_branch", "missing", "not_yours", "not_a_checkout",
               "remote")
STDERR_READ = 64                                    # bytes of a refusal's stderr read, at most


def refusal_key(stderr) -> str | None:
    """The refusal key of a wrapper's exit 2, from at most STDERR_READ bytes of its stderr: only "factotum-handoff: refused:
    <key>" with a key of REFUSE_KEYS, exactly; anything else is None."""
    if not isinstance(stderr, (bytes, bytearray)):
        return None
    m = re.fullmatch(rb"factotum-handoff: refused: ([a-z_]{1,24})\n?", bytes(stderr[:STDERR_READ]))
    k = m.group(1).decode("ascii") if m else None
    return k if k in REFUSE_KEYS else None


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


def _two_decimals(v, lo: float, hi: float):
    """A number of dollars or hours as the wrapper takes it: in lo..hi with at most two decimals, else None."""
    f = _num(v, 0, hi)
    if f is None or f < lo or round(f, 2) != f:
        return None
    return f


def _plain(s, cap: int) -> bool:
    return isinstance(s, str) and 0 < len(s) <= cap and not any(ord(c) < 32 or 127 <= ord(c) < 160 or c in "  " for c in s)


def _path_ok(v) -> bool:
    """A folder's path as the wrapper takes it (its `path_of`): absolute, at most FOLDER_PATH_MAX bytes of UTF-8, no control
    character."""
    if not isinstance(v, str) or not v.startswith("/") or not _plain(v, FOLDER_PATH_MAX):
        return False
    try:
        return len(v.encode("utf-8")) <= FOLDER_PATH_MAX
    except UnicodeEncodeError:
        return False


def _allow(v) -> list | None:
    """The command allow list as the wrapper takes it, bounded tighter: at most ALLOW_MAX entries of 1..ALLOW_ITEM_MAX
    characters, none starting with a dash, no control character, encodable."""
    if not isinstance(v, list) or len(v) > ALLOW_MAX:
        return None
    for a in v:
        if not _plain(a, ALLOW_ITEM_MAX) or a.startswith("-"):
            return None
        try:
            a.encode("utf-8")
        except UnicodeEncodeError:
            return None
    return list(v)


def _repo_ok(repo) -> bool:
    return isinstance(repo, str) and 0 < len(repo) <= 200 and not any(ord(c) < 33 or ord(c) == 127 for c in repo)


FOLDER_FIELDS = ("machine", "key", "path", "repo", "default_branch", "projects", "only_here", "where", "may", "budget_usd", "hours",
                 "look_first", "allow", "model")


def _entry(raw, ms: list):
    """(the cleaned entry, None) or (None, the WORDS key of why not): one handoff.folders entry against the machines `ms`."""
    if not isinstance(raw, dict):
        return None, "folder_bad"
    m = _find(ms, raw.get("machine"))
    if m is None:
        return None, "folder_machine"
    key = raw.get("key")
    if not isinstance(key, str) or not re.fullmatch(PATTERNS["folder"], key):
        return None, "folder_key"
    if not _path_ok(raw.get("path")):
        return None, "folder_path"
    if not _repo_ok(raw.get("repo")):
        return None, "folder_repo"
    db = raw.get("default_branch")
    if not isinstance(db, str) or not re.fullmatch(BRANCH_RE, db) or ".." in db:
        return None, "folder_branch"
    where, may = raw.get("where", "worktree"), raw.get("may", "act")
    if where not in WHERES:
        return None, "folder_where"
    if may not in MAYS:
        return None, "folder_may"
    budget = raw.get("budget_usd", BUDGET_DEFAULT)
    if budget is not None:
        budget = _two_decimals(budget, 0.01, 9999.99)
        if budget is None:
            return None, "folder_budget"
    hours = _two_decimals(raw.get("hours", HOURS_DEFAULT), 0.01, 99)
    if hours is None:
        return None, "folder_hours"
    look = _look(raw.get("look_first", []))
    if look is None:
        return None, "folder_look"
    projects = raw.get("projects", [])
    if not isinstance(projects, list) or len(projects) > PROJECTS_MAX or any(not _plain(p, 80) for p in projects):
        return None, "folder_projects"
    only = raw.get("only_here", False)
    if type(only) is not bool:
        return None, "folder_only_here"
    allow = _allow(raw.get("allow", []))
    if allow is None:
        return None, "folder_allow"
    model = raw.get("model")
    if model is not None and (not isinstance(model, str) or not re.fullmatch(MODEL_RE, model)):
        return None, "folder_model"
    return {"machine": m["name"], "key": key, "path": raw["path"], "repo": raw["repo"], "default_branch": db,
            "projects": list(projects), "only_here": only, "where": where, "may": may, "budget_usd": budget, "hours": hours,
            "look_first": look, "allow": allow, "model": model}, None


def folder_entry(raw, cfg: dict) -> dict | None:
    """One handoff.folders entry, cleaned to exactly FOLDER_FIELDS (the defaults of an absent where, may, budget, hours,
    projects, only_here, look_first, allow and model filled in; the machine's own name), or None when it cannot be offered:
    a machine the file does not have, a key that is not the wrapper's folder pattern, a path that is not absolute, over
    FOLDER_PATH_MAX bytes or with a control character, a value outside its set, an allow list or a model the wrapper
    would refuse."""
    return _entry(raw, _machine_list(cfg))[0]


def folders_problem(cfg: dict, value) -> str | None:
    """Why `value` cannot be saved as handoff.folders (a WORDS key), or None: a list of at most FOLDERS_MAX entries, each one
    `folder_entry` keeps, and no two with one key on one machine."""
    if not isinstance(value, list):
        return "folders_list"
    if len(value) > FOLDERS_MAX:
        return "folders_many"
    ms, seen = _machine_list(cfg), set()
    for raw in value:
        e, why = _entry(raw, ms)
        if why:
            return why
        k = (e["machine"].lower(), e["key"])
        if k in seen:
            return "folder_twice"
        seen.add(k)
    return None


def entry_problem(cfg: dict, value, i: int) -> str | None:
    """Why the folders value `value` cannot be saved through a folder route that touched its entry `i` (a WORDS key), or None:
    a list of at most FOLDERS_MAX entries whose entry `i` `folder_entry` keeps and whose key no OTHER entry of that machine
    holds. The other entries are not checked: an entry of a machine the file no longer names (an orphan) is kept as it is,
    never offered, and comes back when the machine does; the generic PUT /api/settings still checks the whole value
    (`folders_problem`)."""
    if not isinstance(value, list):
        return "folders_list"
    if len(value) > FOLDERS_MAX:
        return "folders_many"
    ms = _machine_list(cfg)
    e, why = _entry(value[i], ms)
    if why:
        return why
    for j, raw in enumerate(value):
        if j != i and isinstance(raw, dict) and raw.get("key") == e["key"]:
            m = _find(ms, raw.get("machine"))
            if m is not None and m["name"] == e["machine"]:
                return "folder_twice"
    return None


def is_orphan(cfg: dict, raw) -> bool:
    """Whether a stored folders entry names a machine the config file does not have (by name or alias)."""
    return isinstance(raw, dict) and _find(_machine_list(cfg), raw.get("machine")) is None


def orphans(cfg: dict) -> list:
    """The stored folder entries of machines the file no longer names, as Settings lists them for Remove: [{machine, key,
    path}], each the stored text when it is plain (else "")."""
    raw = C.value(cfg, "handoff.folders") if isinstance(cfg, dict) else []
    out = []
    for x in (raw if isinstance(raw, list) else [])[:FOLDERS_MAX]:
        if is_orphan(cfg, x):
            out.append({k: (x.get(k) if isinstance(x.get(k), str) and _plain(x.get(k), 1024) else "") for k in ("machine", "key", "path")})
    return out


def machines_off_problem(cfg: dict, value) -> str | None:
    """Why `value` cannot be saved as handoff.machines_off (a WORDS key), or None: a list of names (or aliases) of machines
    the config file has."""
    if not isinstance(value, list) or len(value) > 32 or any(not isinstance(n, str) for n in value):
        return "off_list"
    for n in value:
        if _find(_machine_list(cfg), n) is None:
            return "off_unknown"
    return None


def _find(ms: list, name):
    if not isinstance(name, str):
        return None
    n = name.strip().lower()
    for m in ms:
        if m["name"].lower() == n or n in (a.lower() for a in m["aliases"]):
            return m
    return None


def _machine_list(cfg: dict) -> list:
    """The file's machines without their folders (see `machines`)."""
    raw = C.get(cfg, "handoff.machines", []) or [] if isinstance(cfg, dict) else []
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
        out.append({"name": name, "aliases": aliases, "route": route, "host": host if route == "ssh" else "",
                    "user": user if route == "ssh" else None,
                    "wrapper": wrapper if route == "local" else None, "pool": m.get("pool") is True,
                    "context_indexed": m.get("context_indexed") is True,
                    "file_folders": isinstance(m.get("folders"), list) and bool(m.get("folders")), "problem": problem})
    return out


def machines(cfg: dict) -> list:
    """`handoff.machines` in config order, each {name, aliases, route, host, user, wrapper, pool, context_indexed,
    file_folders, off, folders, problem}: `problem` is a WORDS key (no_route: no route, an unknown one, an ssh machine with
    no usable host, a local one with no usable wrapper path; no_key: an ssh machine and no usable `handoff.ssh_key`) or
    None; `off` whether handoff.machines_off names it; `folders` its entries of handoff.folders as `folder_entry` cleans
    them (an entry it refuses, or a second one with a key the machine has already, is left out); `file_folders` whether the
    file's entry still has folders of its own, which are not read. An entry with no usable name, or a name already taken,
    is left out."""
    ms = _machine_list(cfg)
    off_raw = C.value(cfg, "handoff.machines_off") if isinstance(cfg, dict) else []
    off = {m["name"] for m in (_find(ms, n) for n in (off_raw if isinstance(off_raw, list) else [])) if m is not None}
    raw = C.value(cfg, "handoff.folders") if isinstance(cfg, dict) else []
    by: dict = {m["name"]: [] for m in ms}
    for x in (raw[:FOLDERS_MAX] if isinstance(raw, list) else []):
        e, _ = _entry(x, ms)
        if e is not None and all(f["key"] != e["key"] for f in by[e["machine"]]):
            by[e["machine"]].append(e)
    return [{**m, "off": m["name"] in off, "folders": by[m["name"]]} for m in ms]


def machine(cfg: dict, name: str):
    """The machine called `name` (or one of its aliases), case-blind, or None."""
    return _find(machines(cfg), name)


def folders(cfg: dict) -> list:
    """Every folder entry (FOLDER_FIELDS) of every machine that is not switched off, in the order of handoff.folders by
    machine: an off machine offers no folder for a draft."""
    return [f for m in machines(cfg) if not m["off"] for f in m["folders"]]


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
    """The key of that machine's folder holding `repo`, compared as readiness compares (case-blind, a trailing ".git" off)."""
    m = machine(cfg, machine_name)
    for f in (m["folders"] if m else []):
        if _same_repo(f["repo"], repo):
            return f["key"]
    return None


def may_run_on(cfg: dict, machine_name: str, folder_key: str) -> list:
    """Where a hand-off for that folder entry may run: only that machine when it is `only_here`; otherwise every pool
    machine whose folders hold the same repo, and the entry's own machine, in config order. A machine switched off is
    never among them."""
    ms = [m for m in machines(cfg) if not m["off"]]
    own = _find(ms, machine_name)
    entry = next((f for f in (own["folders"] if own else []) if f["key"] == folder_key), None)
    if entry is None:
        return []
    if entry["only_here"]:
        return [own["name"]]
    return [m["name"] for m in ms
            if m["name"] == own["name"] or (m["pool"] and any(_same_repo(f["repo"], entry["repo"]) for f in m["folders"]))]


def repo_of(url) -> str | None:
    """`owner/name` read from an origin URL (https://host/owner/name.git, ssh://host/owner/name, user@host:owner/name.git),
    else the last part of it (a path on a disk), or None; the result holds no space or control character."""
    if not isinstance(url, str) or not url.strip() or len(url) > 500:
        return None
    u = url.strip().rstrip("/")
    hosted = False
    m = re.fullmatch(r"([A-Za-z][A-Za-z0-9+.-]{0,20})://[^/]*(/.*)?", u)
    if m:
        u, hosted = (m.group(2) or ""), m.group(1).lower() != "file"
    elif re.fullmatch(r"[^/:]{1,200}:[^/].*", u):          # scp-like: user@host:owner/name
        u, hosted = u.split(":", 1)[1], True
    parts = [p for p in u.split("/") if p]
    if not parts:
        return None
    if parts[-1].endswith(".git"):
        parts[-1] = parts[-1][:-4]
    parts = [p for p in parts if p]
    if not parts:
        return None
    out = "/".join(parts[-2:]) if hosted and len(parts) >= 2 else parts[-1]
    return out if _repo_ok(out) else None


def _same_repo(a, b) -> bool:
    def norm(s):
        s = s.strip().lower().rstrip("/")
        return s[:-4] if s.endswith(".git") else s
    return isinstance(a, str) and isinstance(b, str) and norm(a) == norm(b)


def new_key(cfg: dict, machine_name: str, repo) -> str:
    """A folder key made from the repository's name (its last part, small letters, digits and dashes), unique among that
    machine's entries in handoff.folders: `app`, then `app-2`, `app-3`. `folder` when the name leaves nothing."""
    last = (repo or "").strip().rstrip("/").split("/")[-1] if isinstance(repo, str) else ""
    last = last[:-4] if last.lower().endswith(".git") else last
    base = re.sub(r"-{2,}", "-", re.sub(r"[^a-z0-9_-]", "-", last.lower())).strip("-_")[:32] or "folder"
    m = _find(_machine_list(cfg), machine_name)
    raw = C.value(cfg, "handoff.folders") if isinstance(cfg, dict) else []
    taken = {x.get("key") for x in (raw if isinstance(raw, list) else [])
             if isinstance(x, dict) and m is not None and isinstance(x.get("machine"), str)
             and _find([m], x["machine"]) is not None}
    if base not in taken:
        return base
    n = 2
    while True:
        k = f"{base[:32 - len(str(n)) - 1]}-{n}"
        if k not in taken:
            return k
        n += 1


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


def _usable(cfg: dict, name: str, verb: str) -> dict:
    """The machine when this verb may reach it: hand-offs on, the machine in the file with no problem and not copy-only;
    a machine switched off in Settings takes only `status` and `stop` (a run already there is still followed and can be
    stopped), every other verb is MachineError("machine_off")."""
    if not enabled(cfg):
        raise MachineError("off")
    m = machine(cfg, name)
    if m is None:
        raise MachineError("no_route")
    if m["problem"]:
        raise MachineError(m["problem"])
    if m["route"] == "copy":
        raise MachineError("copy_only")
    if m["off"] and verb not in REACH_WHEN_OFF:
        raise MachineError("machine_off")
    return m


def argv(cfg: dict, machine_name: str, verb: str, args) -> list:
    """The command line for one verb on one machine, from validated pieces only: the host, the key and known_hosts from
    the config; every option fixed here, never one taken from a task, a prompt or a model."""
    args = _checked(verb, args)
    m = _usable(cfg, machine_name, verb)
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


def stdin_of(value) -> bytes:
    """The JSON object a verb takes on stdin, as bytes: a dict is written with ensure_ascii=False (a prompt's own characters,
    not six-byte escapes), bytes must already be one JSON object; either way UTF-8, at most REQUEST_MAX bytes, else
    MachineError("refused") before anything runs."""
    if isinstance(value, dict):
        try:
            b = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
        except (TypeError, ValueError, UnicodeEncodeError):
            raise MachineError("refused") from None
    elif isinstance(value, bytes):
        b = value
        try:
            if not isinstance(json.loads(b.decode("utf-8")), dict):
                raise MachineError("refused")
        except (ValueError, UnicodeDecodeError):
            raise MachineError("refused") from None
    else:
        raise MachineError("refused")
    if not b or len(b) > REQUEST_MAX or b"\0" in b:
        raise MachineError("refused")
    return b


def call(cfg: dict, machine_name: str, verb: str, args=(), *, stdin: bytes | dict | None = None, timeout: float | None = None) -> dict:
    """THE one function that reaches a machine. Every check is made before RUN: hand-offs on, the machine usable (an off
    machine takes status and stop only), the verb one of VERBS, every argument its pattern, stdin REQUIRED for check,
    request and approve (one JSON object, `stdin_of`: a dict is written here with ensure_ascii=False; at most REQUEST_MAX
    bytes), and refused for every other verb. RUN gets the argv list (never a shell), stdin as `input`, the allowlisted environment and a
    timeout. The answer is one JSON object from stdout of at most OUT_MAX bytes; exit 2 is MachineError("refused")."""
    args = _checked(verb, args)
    m = _usable(cfg, machine_name, verb)
    if verb in STDIN_VERBS:
        stdin = stdin_of(stdin)
    elif stdin is not None:
        raise MachineError("refused")
    cmd = argv(cfg, m["name"], verb, args)
    t = timeout if isinstance(timeout, (int, float)) and not isinstance(timeout, bool) and 0 < timeout <= 600 else \
        (max(START_TIMEOUT_S, timeout_s(cfg)) if verb in ("request", "approve") else timeout_s(cfg))
    try:
        r = RUN(cmd, input=stdin if stdin is not None else b"", capture_output=True, env=env_for(m), timeout=t,
                shell=False, check=False)
    except subprocess.TimeoutExpired:
        raise MachineError("timeout") from None
    except OSError:
        raise MachineError("bad_reply") from None
    if r.returncode == 2:
        raise MachineError("refused", refusal_key(r.stderr))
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
_LAST: dict = {}        # (machine lowered, folder or None) -> (t, answer): the newest answer, for display only (last_ready)


def forget() -> None:
    """Drop every cached readiness and every answer kept for display (a test)."""
    with _READY_LOCK:
        _READY.clear()
        _LAST.clear()


def last_ready(machine_name, folder: str | None = None) -> dict | None:
    """The newest answer `ready` gave about that machine (and `folder`) since this process started, whatever its age and
    whatever the config was then: FOR DISPLAY ONLY (a card's "ready · checked 3 min ago", Settings' rows). Never what
    allows a send: the confirm makes its own fresh check and the approval reads the fingerprinted cache. A check of the
    whole machine covers `folder` when it checked that folder or when the machine itself was not ready. None when this
    service never asked."""
    if not isinstance(machine_name, str):
        return None
    name = machine_name.lower()
    with _READY_LOCK:
        hits = [(_LAST.get((name, f)), f) for f in ((folder, None) if folder is not None else (None,))]
    best = None
    for hit, f in hits:
        if not hit:
            continue
        r = hit[1]
        if f != folder and not (folder in (r.get("folders") or {}) or not r.get("ok")):
            continue
        if best is None or hit[0] > best[0]:
            best = hit
    return best[1] if best else None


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
    """{ok, why, version, limits, approvers: [{id, label}], rp_id, folders: {key: {ok, why, limits, clean, ignored,
    remote_url, default_branch, repo}}, claude: {version, auth_method, login_expires_at}, warn, file_folders, checked_at}
    for one machine (and only `folder` when given): the wrapper's describe, then check of each of its folders in
    handoff.folders. Not ok when the machine is off, its wrapper is not version 2 (`old_wrapper`), it trusts no passkey
    (`no_approver`), its Claude Code is not signed in, or (for `folder`) that folder is not ready. `limits` are the
    machine's own (its file's `limits` and `max_hours`), repeated under each folder for the sheet. Cached READY_CACHE_S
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
        _LAST[(str(machine_name).lower(), folder)] = (t, res)
    return res


def _fingerprint(cfg) -> str:
    """The hand-off part of the config, so a cached answer never outlives a change of it (the switch in Settings)."""
    try:
        return json.dumps(C.get(cfg, "handoff") if isinstance(cfg, dict) else None, sort_keys=True, default=str)
    except (TypeError, ValueError):
        return "?"


def _approvers(v) -> list:
    """The passkeys a machine's `describe` names: each {id, label}, the id base64url, the label plain and short; at most
    APPROVERS_MAX; anything else left out."""
    out = []
    for a in (v if isinstance(v, list) else [])[:APPROVERS_MAX]:
        if not isinstance(a, dict) or not isinstance(a.get("id"), str) or not re.fullmatch(B64U_RE, a["id"]):
            continue
        label = " ".join(a["label"].split())[:40] if isinstance(a.get("label"), str) else ""
        out.append({"id": a["id"], "label": label if _plain(label, 40) else ""})
    return out


def _check_said(why: str, folder: str, name: str) -> str:
    return WORDS["folder"].format(folder=folder, machine=name, why=WORDS[why])


def check_path(cfg: dict, machine_name: str, path: str) -> dict:
    """The wrapper's `check` of any path on that machine (stdin {path}; it starts and writes nothing), cleaned:
    {ok, why, said, clean, ignored, path, remote_url, default_branch, repo}. `why` is the wrapper's key when it is one of
    REQUEST_WHY (else bad_reply), `said` its sentence (None when ok); `clean` and `ignored` are booleans or None (the
    wrapper never refuses for either: whether they matter depends on where the run is to happen); `path` the real path the
    machine read, `remote_url` its origin as the machine read it (others' text: shown, never followed), `default_branch` a
    branch name or None, `repo` `repo_of(remote_url)`. A path that is not absolute, too long or with a control character is
    MachineError("refused") before the machine is reached; the machine's own failures raise MachineError too."""
    if not _path_ok(path):
        raise MachineError("refused")
    shown = (machine(cfg, machine_name) or {}).get("name") or str(machine_name)
    r = call(cfg, machine_name, "check", stdin={"path": path})
    ok = r.get("ok") is True
    why = None if ok else (r.get("why") if r.get("why") in REQUEST_WHY else "bad_reply")
    real = r.get("path") if _path_ok(r.get("path")) else None
    url = r.get("remote_url") if isinstance(r.get("remote_url"), str) and _plain(r["remote_url"], 500) else None
    db = r.get("default_branch") if isinstance(r.get("default_branch"), str) and re.fullmatch(BRANCH_RE, r["default_branch"]) \
        and ".." not in r["default_branch"] else None
    return {"ok": ok, "why": why, "said": None if ok else _said(request_why(why), shown, cfg),
            "clean": r["clean"] if type(r.get("clean")) is bool else None,
            "ignored": r["ignored"] if type(r.get("ignored")) is bool else None,
            "path": real, "remote_url": url, "default_branch": db, "repo": repo_of(url)}


def _folder_ready(cfg, shown: str, f: dict, lim: dict) -> dict:
    """One folder of handoff.folders through the wrapper's `check`, judged here: the wrapper's own refusal; for a worktree
    run (the folder's default `where`) a worktrees folder git does not ignore, for a branch or main run a checkout that is
    not clean; an origin that is not the repository saved for the folder."""
    k = f["key"]
    out = {"ok": False, "why": None, "limits": lim, "clean": None, "ignored": None, "remote_url": None,
           "default_branch": None, "repo": None, "checked": False}
    try:
        ch = check_path(cfg, shown, f["path"])
    except MachineError as e:
        out["why"] = _said(e.why, shown, cfg)
        return out
    out.update({x: ch[x] for x in ("clean", "ignored", "remote_url", "default_branch", "repo")})
    if not ch["ok"]:
        out["why"] = _check_said(CHECK_WHY.get(ch["why"], "f_unknown"), k, shown)
    elif ch["repo"] is None or not _same_repo(ch["repo"], f["repo"]):
        out["why"] = _check_said("f_other_repo", k, shown)
    else:
        out["checked"] = True                           # the checkout itself is fine: where a run goes decides the rest
        why = where_problem(out, f["where"])
        out["why"] = _check_said(why, k, shown) if why else None
        out["ok"] = why is None
    return out


def where_problem(folder_ready: dict, where) -> str | None:
    """Whether a checkout `ready` read can take a run that goes `where`: a worktree run needs git to ignore the worktrees
    folder, a branch or main run a clean checkout. The WORDS key why not (f_not_ignored, f_dirty), or None. The confirm
    judges the CARD's own `where` with it; readiness the folder's default."""
    if where == "worktree":
        return None if folder_ready.get("ignored") is True else "f_not_ignored"
    if where in ("branch", "main"):
        return None if folder_ready.get("clean") is True else "f_dirty"
    return "f_unknown"


def _ready(cfg, name, folder, t) -> dict:
    stamp = datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = {"ok": False, "why": None, "folders": {}, "claude": {"version": None, "auth_method": None, "login_expires_at": None},
           "warn": None, "checked_at": stamp, "version": None, "limits": None, "approvers": [], "rp_id": None,
           "file_folders": None}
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
        if m["file_folders"]:
            out["file_folders"] = WORDS["file_folders"]
        if m["problem"]:
            out["why"] = _said(m["problem"], shown, cfg)
            return out
        if m["route"] == "copy":
            out["why"] = _said("copy_only", shown, cfg)
            return out
        if m["off"]:
            out["why"] = _said("machine_off", shown, cfg)
            return out
        try:
            d = call(cfg, shown, "describe")
        except MachineError as e:
            out["why"] = WORDS["file_refused"] if e.key == "config" else _said(e.why, shown, cfg)
            return out
        v = d.get("version")
        out["version"] = v if isinstance(v, str) and re.fullmatch(r"[0-9A-Za-z.]{1,10}", v) else None
        if v != VERSION:
            out["why"] = _said("old_wrapper", shown, cfg)
            return out
        c = d.get("claude") if isinstance(d.get("claude"), dict) else {}
        version = c.get("version") if isinstance(c.get("version"), str) and re.fullmatch(r"[A-Za-z0-9 ._()+-]{1,80}", c["version"]) else None
        method = c.get("auth_method") if isinstance(c.get("auth_method"), str) and re.fullmatch(r"[A-Za-z0-9._-]{1,40}", c["auth_method"]) else None
        exp = _expiry(c.get("login_expires_at"))
        out["claude"] = {"version": version, "auth_method": method,
                         "login_expires_at": exp.strftime("%Y-%m-%dT%H:%M:%SZ") if exp else None}
        out["approvers"] = _approvers(d.get("approvers"))
        out["rp_id"] = d["rp_id"] if isinstance(d.get("rp_id"), str) and len(d["rp_id"]) <= 253 and re.fullmatch(RP_RE, d["rp_id"]) else None
        lim = _limits(d.get("limits"))
        if lim is None:
            out["why"] = _said("bad_reply", shown, cfg)
            return out
        out["limits"] = lim
        if not out["approvers"]:
            out["why"] = _said("no_approver", shown, cfg)
            return out
        when = datetime.fromtimestamp(t, timezone.utc)
        if c.get("logged_in") is not True or (exp is not None and exp <= when):
            out["why"] = _said("not_signed_in", shown, cfg)
            return out
        if exp is None:
            out["warn"] = _said("login_unknown", shown, cfg)
        elif exp - when < LOGIN_SOON:
            out["warn"] = _said("login_soon", shown, cfg)
        for f in [f for f in m["folders"] if folder is None or f["key"] == folder]:
            out["folders"][f["key"]] = _folder_ready(cfg, shown, f, dict(lim))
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
