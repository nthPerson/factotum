"""Configuration: config/factotum.yaml (structure) + .env (secrets) + settings table (overrides).

Precedence for a key read through `effective()`: database override > yaml > built-in default.

2026-11-10: with no config/factotum.yaml the fallback is config/factotum.starter.yaml (neutral: every input,
output, notification and scheduled paid run off; ripples and filing on since 2026-11-11), not the example, which was the owner's own setup and so quietly ran a stranger's install as theirs.
"""
from __future__ import annotations

import copy
import os
import re
import sys
from pathlib import Path
from typing import Any

import yaml
from zoneinfo import ZoneInfo
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
USER_CONFIG = ROOT / "config" / "factotum.yaml"
STARTER_CONFIG = ROOT / "config" / "factotum.starter.yaml"
EXAMPLE_CONFIG = ROOT / "config" / "factotum.example.yaml"
DEFAULT_CONFIG_PATHS = [USER_CONFIG, STARTER_CONFIG]

STARTER_NOTE = ("factotum: no config/factotum.yaml, so starter settings in use (config/factotum.starter.yaml, which "
                "switches every input, output and scheduled paid Claude run off, ripples and filing on; a Settings override in the database still wins). "
                "Copy config/factotum.example.yaml to config/factotum.yaml to make it your own.")
_starter_told = False

# Keys the Settings tab may override (stored in the `settings` table as dotted keys).
SETTINGS_KEYS = [
    "lifecycle.fade_days", "lifecycle.fade_warn_days", "lifecycle.last_call_days",
    "lifecycle.top_cap", "lifecycle.review_cap",
    "notify.review_time", "notify.snooze_presets", "notify.ntfy.enabled", "notify.ntfy.topic", "notify.provider", "notify.app.badge",
    "notify.morning_brief.enabled", "notify.morning_brief.time", "notify.morning_brief.to",
    "sources.plaud.enabled", "sources.canvas.enabled", "sources.mail.enabled",
    "sources.calendar.enabled", "sources.calendar.calendar_id",
    "sources.canvas.sweep_minutes", "sources.mail.sweep_minutes", "sources.calendar.sweep_minutes",
    "sources.slack.enabled", "sources.slack.sweep_minutes", "sources.discord.enabled",
    "sources.mail.suggest.enabled", "sources.mail.suggest.minutes",
    "sinks.notion_notes.enabled", "sinks.notion_tasks_mirror.enabled", "sinks.notion_tasks_mirror.sweep_minutes",
    "scoring.project_weights",
    "claude.models", "claude.planner.enabled", "claude.budgets_usd.chat_turn", "claude.summary.auto", "claude.summary.auto_minutes",
    "claude.ripple.enabled", "claude.ripple.model", "claude.ripple.delay_seconds", "claude.ripple.hourly_cap", "claude.budgets_usd.ripple",
    "server.oauth.enabled", "server.mcp_writes",
    "links.suggestions_per_review",                                       # stage 7
    "claude.filing.enabled",                                              # stage 7
    "review.recommend",                                                   # spoken Review 2c
    "review.group_alike",                                                 # spoken Review 2d
    "review.aloud.enabled", "speech.voice",                               # Review aloud
    "review.aloud.listen",                                                # Review aloud, listening
    "review.aloud.sentences", "claude.aloud.model",                       # Review aloud, sentences
    "assistant.enabled",                                                  # the assistant, stage 2 (its control: plan 2B)
    "assistant.web.enabled", "assistant.web.fetch",                       # the assistant, stage 4 (their controls: the page task)
    "claude.budgets_usd.lookup", "claude.lookup.model", "assistant.allowed",
    "handoff.enabled",                                                    # the assistant, stage 5 (its control: the page task)
    "handoff.folders", "handoff.machines_off",                            # hand-off approval: saved through their own routes (Task 3)
    "stats.time.ask",                                                     # task stats 1a: ask how long a finished task took
    "claude.tagging.enabled",                                             # task stats 1b: tag new tasks (its control: Settings → Stats)
    "claude.highlights.enabled",                                          # task stats 2: draft highlights (its control: Settings → Stats, Task 5)
    "stats.publish.remind", "stats.publish.stale_days",                   # task stats 2: the public page's staleness reminder (Task 4)
]

# One default for every Settings key. Absent means off for the scheduled paid runs and anything that sends
# mail (PAID_SWITCHES, the mail suggestions); the runs in ON_WHEN_NEW are the exceptions, on unless switched off.
# Ripples and filing run only after something the owner did, cost cents, and write nothing History cannot undo
# (the owner's decision, 2026-11-11). Tagging runs after a recording, a sweep or an add, on by the owner's decision D5
# (2026-11-26), costs cents a run, writes nothing History cannot undo, and tags nothing older than the moment it is
# first in effect without his tap. Read these with value(). The AST test in tests/test_stage3.py
# holds every literal default for one of these keys elsewhere in the code to this table.
DEFAULTS: dict[str, Any] = {
    "lifecycle.fade_days": 21, "lifecycle.fade_warn_days": 3, "lifecycle.last_call_days": 7,
    "lifecycle.top_cap": 7, "lifecycle.review_cap": 15,
    "notify.review_time": "19:30", "notify.snooze_presets": [], "notify.ntfy.enabled": True, "notify.ntfy.topic": "",
    "notify.provider": "ntfy",
    "notify.app.badge": True,       # stage 8: costs nothing, sends nothing (never a push of its own), so on when absent
    "notify.morning_brief.enabled": False, "notify.morning_brief.time": "06:30", "notify.morning_brief.to": "",
    "sources.plaud.enabled": False, "sources.canvas.enabled": False, "sources.mail.enabled": False,
    "sources.calendar.enabled": False, "sources.calendar.calendar_id": "primary",
    "sources.canvas.sweep_minutes": 60, "sources.mail.sweep_minutes": 20, "sources.calendar.sweep_minutes": 30,
    "sources.slack.enabled": False, "sources.slack.sweep_minutes": 20, "sources.discord.enabled": False,
    "sources.mail.suggest.enabled": False, "sources.mail.suggest.minutes": 30,
    "sinks.notion_notes.enabled": False, "sinks.notion_tasks_mirror.enabled": False,
    "sinks.notion_tasks_mirror.sweep_minutes": 10,
    "scoring.project_weights": {},
    "claude.models": {}, "claude.planner.enabled": False, "claude.budgets_usd.chat_turn": 0.60,
    "claude.summary.auto": False, "claude.summary.auto_minutes": 10,
    "claude.ripple.enabled": True, "claude.ripple.model": "sonnet", "claude.ripple.delay_seconds": 60,
    "claude.ripple.hourly_cap": 10, "claude.budgets_usd.ripple": 0.30,
    "server.oauth.enabled": False, "server.mcp_writes": "stage",
    "links.suggestions_per_review": 5,                                    # stage 7
    "claude.filing.enabled": True,                                        # stage 7
    "review.recommend": True,       # spoken Review 2c: Python's reading of the database, free, sends nothing, stages nothing by itself
    "review.group_alike": True,     # spoken Review 2d: alike new tasks as one item in a pass; free, sends nothing
    "review.aloud.enabled": False,  # Review aloud: off until the owner sets the speech environment up and ticks it
    "review.aloud.listen": True,    # Review aloud hears short spoken answers when it is not speaking; free, sends nothing, stages nothing by itself
    "review.aloud.sentences": True,  # Review aloud: what a short answer does not cover goes to one Claude process kept open for the session; on when absent (ON_WHEN_NEW), about a cent a sentence at API prices
    "claude.aloud.model": "sonnet",  # the model of that process
    "speech.voice": "af_heart",     # the reading voice; its choices come from the worker, so VOICE_RE checks the shape
    "assistant.enabled": True,      # the assistant (stage 2): Assist mode on every task tab beside Review aloud; sends nothing and runs nothing paid by itself (its model turns are review.aloud.sentences'), on when absent (ON_WHEN_NEW)
    # the assistant, stage 4: what leaves the machine waits for the owner's tick, so OFF when absent (the plan's call 1, against the
    # design's "on"); in neither PAID_SWITCHES (born after 2026-11-10) nor ON_WHEN_NEW, each with its own default test
    "assistant.web.enabled": False,  # web lookups: the owner's question to a reader run with WebSearch only
    "assistant.web.fetch": False,    # and whole pages (WebFetch) beside the search
    "claude.budgets_usd.lookup": 0.15,   # one lookup's most, as runner.BUDGETS_USD["lookup"]
    "claude.lookup.model": "sonnet",     # the reader's model
    "assistant.allowed": {},         # {<source id>: {enabled, tools, cap}}: which declared sources and read tools are on (sources.allowed_problem checks it)
    # the assistant, stage 5: a hand-off sends a prompt to one of the owner's machines, so OFF when absent (the plan's call 1); in neither
    # PAID_SWITCHES (born after 2026-11-10) nor ON_WHEN_NEW; only the boolean true is on (handoff_machines.enabled)
    "handoff.enabled": False,
    # hand-off approval: the folders a hand-off may run in (each {machine, key, path, repo, default_branch, ...}, cleaned by
    # handoff_machines.folder_entry) and the names of the machines switched off; neither runs or sends anything by itself
    "handoff.folders": [],
    "handoff.machines_off": [],
    # task stats 1a: a small question after a close; sends nothing and runs nothing paid, so in neither PAID_SWITCHES nor ON_WHEN_NEW
    "stats.time.ask": True,
    # task stats 1b: tagging of NEW tasks, on by the owner's decision D5 (2026-11-26); in ON_WHEN_NEW, never PAID_SWITCHES
    "claude.tagging.enabled": True,
    # task stats 2: a highlight's draft (one small run, no tools) for a finished multi-step task in a project he shows by name, or
    # on his tap; on by the approved design (§12, §17) and the lead's ruling 2, bounded at $0.60 a day; ON_WHEN_NEW, never PAID_SWITCHES
    "claude.highlights.enabled": True,
    # task stats 2: the public page's staleness reminder (§14): one push when the published page is stale; free, sends no mail, inert
    # until he sets a folder and publishes, so on when absent and in neither PAID_SWITCHES nor ON_WHEN_NEW
    "stats.publish.remind": True,
    "stats.publish.stale_days": 30,
}
PAID_SWITCHES = ("notify.morning_brief.enabled", "claude.planner.enabled", "claude.summary.auto", "sinks.notion_notes.enabled")
# On when absent, and new when each came (2026-11-11 for ripples and filing; 2026-11-26 for tagging, D5): before it nothing
# of the kind ran. Ripples and filing run after something the owner did; tagging after a recording, a sweep or an add, and
# never on a task older than the moment it is first in effect without his tap; highlights: only for projects he names, after he
# closes a multi-step task there or taps; at most $0.60 a day.
ON_WHEN_NEW = ("claude.ripple.enabled", "claude.filing.enabled", "review.aloud.sentences", "assistant.enabled", "claude.tagging.enabled",
               "claude.highlights.enabled")
# The code's defaults before 2026-11-10 (the four paid / mailing switches were on when absent; no ripple or
# filing run existed), for `factotum effective --as-before` only: diff it against the plain output when deploying.
OLD_DEFAULTS: dict[str, Any] = {**DEFAULTS, **{k: True for k in PAID_SWITCHES}, **{k: False for k in ON_WHEN_NEW}}
# The least each number on the Settings tab may be: the page's own `min` (web/app.js renderSettings, held to it by a
# test). PUT /api/settings refuses a value below it, and a value whose type is not its default's (setting_problem).
MINIMA: dict[str, float] = {
    "lifecycle.fade_days": 7, "lifecycle.fade_warn_days": 1, "lifecycle.last_call_days": 1, "lifecycle.top_cap": 3, "lifecycle.review_cap": 5,
    "links.suggestions_per_review": 0,
    "sources.canvas.sweep_minutes": 5, "sources.mail.sweep_minutes": 5, "sources.mail.suggest.minutes": 5, "sources.calendar.sweep_minutes": 5,
    "sources.slack.sweep_minutes": 5, "sinks.notion_tasks_mirror.sweep_minutes": 2,
    "claude.summary.auto_minutes": 1, "claude.ripple.delay_seconds": 10, "claude.ripple.hourly_cap": 1,
    "claude.budgets_usd.ripple": 0.05, "claude.budgets_usd.chat_turn": 0.05,
    "claude.budgets_usd.lookup": 0.05,   # stage 4 (Task 5): the page's control, Settings → Web lookups and your sources
    "stats.publish.stale_days": 7,       # task stats 2: the staleness reminder (its control: Settings → Stats, Task 5)
}


# The choices of each Settings select (web/app.js renderSettings, held to it by a test); PUT /api/settings refuses
# anything else. The ripple model is the exception: the page shows the effective value beside its three names, so a
# full model id the config names stays allowed, as one model name (MODEL_RE: it becomes a `--model` argument).
CHOICES: dict[str, tuple[str, ...]] = {"notify.provider": ("ntfy", "app", "both"), "server.mcp_writes": ("stage", "apply")}
MODEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:\[\]-]{0,99}")
FREE_MODELS = ("claude.ripple.model", "claude.aloud.model", "claude.lookup.model")
VOICE_RE = re.compile(r"[a-z]{1,3}_[a-z0-9]{1,30}")


def setting_problem(key: str, v: Any) -> str | None:
    """Why `v` cannot be stored for the Settings key `key` (its type is not its default's, a number is below
    MINIMA, a select's value is not one of its CHOICES, a model is not one model name), or None."""
    import json
    import math
    d = DEFAULTS[key]
    if isinstance(d, bool):
        ok, want = isinstance(v, bool), "true or false"
    elif isinstance(d, int):
        ok, want = type(v) is int, "a whole number"
    elif isinstance(d, float):
        ok, want = type(v) in (int, float) and math.isfinite(v), "a number"
    elif isinstance(d, str):
        ok, want = isinstance(v, str), "text"
    else:
        ok, want = isinstance(v, type(d)), "a list" if isinstance(d, list) else "an object"
    if not ok:
        return f"{key} must be {want}, not {json.dumps(v)}"
    if key in MINIMA and v < MINIMA[key]:
        return f"{key} must be at least {MINIMA[key]:g}, not {v:g}"
    if key in CHOICES and v not in CHOICES[key]:
        return f"{key} must be one of {', '.join(CHOICES[key])}, not {json.dumps(v)}"
    if key in FREE_MODELS and not MODEL_RE.fullmatch(v):
        return f"{key} must be a model name (letters, digits, '-', '.', '_'), not {json.dumps(v)[:60]}"
    if key == "speech.voice" and not VOICE_RE.fullmatch(v):
        return f"{key} must be a voice name such as af_heart, not {json.dumps(v)[:60]}"
    return None


# What `factotum effective` reports, and the values it never prints (shown as a fingerprint).
REPORT_KEYS = ["owner.timezone", *SETTINGS_KEYS]
MASKED = {"notify.ntfy.topic", "notify.morning_brief.to", "sources.calendar.calendar_id"}
_MISSING = object()


def machine_timezone() -> str:
    """This machine's IANA zone: TZ, /etc/timezone, the /etc/localtime link, else UTC. Always a name ZoneInfo accepts."""
    guesses = (
        lambda: (os.environ.get("TZ") or "").lstrip(":"),
        lambda: Path("/etc/timezone").read_text(encoding="utf-8").splitlines()[0].strip(),
        lambda: os.path.realpath("/etc/localtime").split("zoneinfo/", 1)[1],
    )
    for guess in guesses:
        try:
            name = guess()
            if name:
                ZoneInfo(name)
                return name
        except Exception:               # any failure means "not this one"
            continue
    return "UTC"


def load(path: str | os.PathLike | None = None) -> dict:
    """Load .env, then the YAML config. Returns a plain dict with `_path` recording the file used."""
    load_dotenv(ROOT / ".env")
    candidates = [Path(path)] if path else []
    env_path = os.environ.get("FACTOTUM_CONFIG")
    if env_path:
        candidates.append(ROOT / env_path if not Path(env_path).is_absolute() else Path(env_path))
    candidates += DEFAULT_CONFIG_PATHS
    for p in candidates:
        if p and p.exists():
            with open(p, encoding="utf-8") as f:
                cfg = yaml.safe_load(f) or {}
            global _starter_told
            cfg["_path"] = str(p)
            cfg["_starter"] = p.resolve() == STARTER_CONFIG.resolve()
            if cfg["_starter"] and not _starter_told:
                print(STARTER_NOTE, file=sys.stderr, flush=True)
                _starter_told = True
            if not isinstance(cfg.get("owner"), dict):
                cfg["owner"] = {}
            name = cfg["owner"].get("timezone")
            ok = False
            if name:
                try:
                    ZoneInfo(str(name))
                    ok = True
                except Exception:
                    pass
            if not ok:
                tz = machine_timezone()
                if name:
                    print(f"factotum: owner.timezone {name!r} is not a time zone; using {tz}", file=sys.stderr, flush=True)
                cfg["owner"]["timezone"] = tz
                cfg["_tz_from_machine"] = True
            return cfg
    raise FileNotFoundError("no config found; copy config/factotum.example.yaml to config/factotum.yaml")


def get(cfg: dict, dotted: str, default: Any = None) -> Any:
    cur: Any = cfg
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


def value(cfg: dict, key: str) -> Any:
    """A Settings key's value with its default from DEFAULTS; a key not in DEFAULTS raises KeyError on purpose."""
    return get(cfg, key, DEFAULTS[key])


def explain(cfg: dict, overrides: dict, key: str, defaults: dict | None = None) -> tuple[Any, str]:
    """(value, origin) for one key. Origin: settings (a Settings-tab override), machine (the time zone
    taken from this machine), file, default (from `defaults`, DEFAULTS when None) or unset (value None)."""
    if key in SETTINGS_KEYS and key in overrides:
        return overrides[key], "settings"
    if key == "owner.timezone" and cfg.get("_tz_from_machine"):
        return get(cfg, key), "machine"
    v = get(cfg, key, _MISSING)
    if v is not _MISSING:
        return v, "file"
    table = DEFAULTS if defaults is None else defaults
    if key in table:
        return table[key], "default"
    return None, "unset"


def set_(cfg: dict, dotted: str, value: Any) -> None:
    parts = dotted.split(".")
    cur = cfg
    for part in parts[:-1]:
        cur = cur.setdefault(part, {})
    cur[parts[-1]] = value


def effective(cfg: dict, overrides: dict[str, Any]) -> dict:
    """Return a copy of cfg with Settings-tab overrides applied (only whitelisted keys)."""
    out = copy.deepcopy(cfg)
    for key, value in overrides.items():
        if key in SETTINGS_KEYS:
            set_(out, key, value)
    return out


def project_weight(cfg: dict, project: str | None) -> str:
    for p in get(cfg, "taxonomy.projects", []) or []:
        if p.get("name") == project:
            return p.get("weight", "medium")
    return "medium"


def project_never_fades(cfg: dict, project: str | None) -> bool:
    for p in get(cfg, "taxonomy.projects", []) or []:
        if p.get("name") == project:
            return bool(p.get("never_fade"))
    return False


def project_names(cfg: dict) -> list[str]:
    return [p["name"] for p in get(cfg, "taxonomy.projects", []) or []]


def db_path() -> Path:
    p = os.environ.get("FACTOTUM_DB", "data/factotum.db")
    path = Path(p)
    return path if path.is_absolute() else ROOT / path
