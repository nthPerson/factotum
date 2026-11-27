"""A task's tags (task stats 1b, design §6): one kind of work (`type`), several skills and several signals, each a KEY of a
list in the owner's config. This module only READS: the lists (the file's, `taxonomy.task_types` / `skills` / `signals`,
else the literal defaults below; plus what he accepted, the settings row `state.tags.added`; less every key
`taxonomy.retired_tags` retires), their versions, and a task's tagging state.

Tags are written by one thing only, the `tag` op of `batches.apply`, which takes the keys it may write from its caller
(`tag_keys=keys(cfg, conn)`): `batches` takes no config and imports nothing of this module. Everything about a task's
tagging but its live keys is read from its `tags` changes (§6.5): a list is SET when a change of a batch not undone names
it; it is the OWNER's when the newest such change is from a batch `definitions.owner_batch` calls his; its VERSION is the
`cause.versions[list]` of the newest such change from a `tagging` batch. A `task_tags` row counts only while its batch is
not undone (as `task_records.live`: an older build's undo marks the batch and leaves the row)."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass

from . import config as C
from . import definitions

LISTS = ("type", "skill", "signal")                                   # task_tags.list
CONFIG_LIST = {"type": "task_types", "skill": "skills", "signal": "signals"}   # taxonomy.<name>, state.tags.added's keys, retired_tags' prefix
MAX = {"type": 1, "skill": 5, "signal": 4}                            # what a RUN may set; the op itself caps only type at 1
ADDED_KEY = "state.tags.added"
KEY_RE = re.compile(r"[a-z][a-z0-9_]{0,31}")

# The design's §6.3, verbatim (key, name, description), in its order: the literal default of taxonomy.task_types, equal to
# the three YAML files (tests/test_tags_lists.py).
TASK_TYPES: list[dict] = [
    {"key": "writing", "name": "Writing",
     "description": "Drafting or revising a document others will read: a paper, report, proposal, post, documentation. Not a short message."},
    {"key": "engineering", "name": "Engineering",
     "description": "Building, fixing, testing or deploying software, hardware or a technical system."},
    {"key": "research", "name": "Research",
     "description": "Investigating an open question: reading the literature, designing or running experiments, collecting evidence."},
    {"key": "analysis", "name": "Analysis",
     "description": "Working with data or evidence to reach a finding: statistics, models, evaluations, comparisons."},
    {"key": "design", "name": "Design",
     "description": "Deciding how something should look or work before it is built: interfaces, products, studies, systems."},
    {"key": "study", "name": "Study",
     "description": "Learning for a course, exam or certification: lectures, readings, assignments, practice."},
    {"key": "meeting_followup", "name": "Meeting follow-up",
     "description": "A small action whose whole point is to carry out what a meeting agreed: send the notes, share a file, book the next meeting. Not the substantive work a meeting assigned."},
    {"key": "correspondence", "name": "Correspondence",
     "description": "Writing or answering messages, where the message is the work."},
    {"key": "admin", "name": "Admin",
     "description": "Forms, paperwork, accounts, purchases, scheduling and compliance."},
    {"key": "leading", "name": "Leading and coordinating",
     "description": "Running a group effort: setting direction, assigning work, chairing, keeping others' work on track."},
    {"key": "teaching", "name": "Mentoring and teaching",
     "description": "Helping someone else learn: teaching, grading as a teacher, onboarding, mentoring."},
    {"key": "planning", "name": "Planning and strategy",
     "description": "Deciding what to do and in what order: plans, roadmaps, priorities, goals, budgets."},
    {"key": "presenting", "name": "Presenting",
     "description": "Preparing or giving a talk, demo, poster, pitch or lesson."},
    {"key": "reviewing", "name": "Reviewing and feedback",
     "description": "Judging others' work: peer review, code review, feedback, assessing applications."},
    {"key": "outreach", "name": "Outreach and networking",
     "description": "Building relationships beyond the team: applications, events, introductions, recruiting."},
    {"key": "operations", "name": "Operations and upkeep",
     "description": "Keeping something running: maintenance, equipment, logistics, tools and spaces."},
    {"key": "personal", "name": "Personal",
     "description": "Life outside work, school and research."},
]

# The eleven signals the model reads, from §6.3: description = the "set when" column, with the lead's fix round 1 (2026-11-27):
# "He" / "him" said as "the owner" (these lists ship to other people), cross_team named "Collaborated across teams" (the stats
# wording never says "worked"), and deliverable's design note in brackets left out (it would reach the run's prompt and the page).
SIGNALS: list[dict] = [
    {"key": "led_others", "name": "Led others",
     "description": "The owner directed a group's work or decisions: ran, chaired, assigned, set direction."},
    {"key": "delegated", "name": "Delegated",
     "description": "The owner handed a defined piece of work to someone and kept track of it."},
    {"key": "mentored", "name": "Mentored",
     "description": "The owner taught, coached or helped a specific person grow."},
    {"key": "cross_team", "name": "Collaborated across teams",
     "description": "The work involved another team, department, lab, organisation or discipline."},
    {"key": "stakeholder", "name": "Faced a client or stakeholder",
     "description": "The owner dealt directly with a client, partner, sponsor, committee, examiner or the public."},
    {"key": "initiative", "name": "Took the initiative",
     "description": "The text says the owner proposed, started or volunteered for it beyond what was asked."},
    {"key": "decided", "name": "Made a decision",
     "description": "The owner weighed options and decided, or recommended a decision others took."},
    {"key": "improved_process", "name": "Improved how things are done",
     "description": "The owner made a recurring process faster, safer or simpler."},
    {"key": "secured_resources", "name": "Secured resources",
     "description": "The owner obtained funding, access, approval, equipment, data or people."},
    {"key": "learned_new", "name": "Learned something new",
     "description": "The task needed a tool, method or field new to the owner."},
    {"key": "deliverable", "name": "A deliverable",
     "description": "The task is to produce something others use and hand it over: submit, ship, send, present."},
]

SKILLS: list = []          # personal, so none ship; the seed run (stage 1b, Task 3) proposes a first list
RETIRED: dict = {}         # taxonomy.retired_tags' literal default
DEFAULT_LISTS = {"type": TASK_TYPES, "skill": SKILLS, "signal": SIGNALS}


@dataclass(frozen=True)
class Entry:
    key: str
    name: str
    description: str
    public_name: str | None = None
    added: bool = False


def _entries(raw, added: bool = False) -> list[Entry]:
    """The entries of one list as written: an entry without a KEY_RE key or a name, or a repeated key, is skipped."""
    out: list[Entry] = []
    seen: set[str] = set()
    for e in raw if isinstance(raw, list) else []:
        if not isinstance(e, dict):
            continue
        key, name = e.get("key"), e.get("name")
        if not isinstance(key, str) or not KEY_RE.fullmatch(key) or key in seen:
            continue
        if not isinstance(name, str) or not name.strip():
            continue
        desc = e.get("description")
        pub = e.get("public_name")
        out.append(Entry(key=key, name=name.strip(), description=desc if isinstance(desc, str) else "",
                         public_name=pub.strip() if isinstance(pub, str) and pub.strip() else None, added=added))
        seen.add(key)
    return out


def file_lists(cfg) -> dict[str, list[Entry]]:
    """{type|skill|signal: entries} from `taxonomy.task_types` / `skills` / `signals`; a list missing (or not a list)
    is the literal default."""
    out = {}
    for lst in LISTS:
        raw = C.get(cfg or {}, f"taxonomy.{CONFIG_LIST[lst]}")
        out[lst] = _entries(raw if isinstance(raw, list) else DEFAULT_LISTS[lst])
    return out


def _added_of(value) -> dict[str, list[Entry]]:
    v = value if isinstance(value, dict) else {}
    return {lst: _entries(v.get(CONFIG_LIST[lst]), added=True) for lst in LISTS}


def _added_value(conn: sqlite3.Connection):
    r = conn.execute("SELECT value_json FROM settings WHERE key = ?", (ADDED_KEY,)).fetchone()
    return _load(r[0]) if r else None


def added(conn: sqlite3.Connection) -> dict[str, list[Entry]]:
    """What the owner accepted (`state.tags.added`, `{task_types|skills|signals: [{key, name, description}]}`), by list.
    One SELECT."""
    return _added_of(_added_value(conn))


def retired(cfg) -> dict[tuple[str, str], str]:
    """`taxonomy.retired_tags` ({"skills.old": "new"}) as {("skill", "old"): "new"}; an entry that names no list or no
    KEY_RE key on either side is skipped."""
    raw = C.get(cfg or {}, "taxonomy.retired_tags")
    raw = raw if isinstance(raw, dict) else RETIRED
    by_prefix = {v: k for k, v in CONFIG_LIST.items()}
    out: dict[tuple[str, str], str] = {}
    for src, new in raw.items():
        if not isinstance(src, str) or not isinstance(new, str) or "." not in src:
            continue
        prefix, old = src.split(".", 1)
        if prefix in by_prefix and KEY_RE.fullmatch(old) and KEY_RE.fullmatch(new):
            out[(by_prefix[prefix], old)] = new
    return out


def lists_from(cfg, added_value) -> dict[str, list[Entry]]:
    """The effective lists from the cfg and `state.tags.added`'s value: the file's entries, then the accepted ones (a key
    the file has already is not added twice), less every retired source key."""
    files = file_lists(cfg)
    acc = _added_of(added_value)
    gone = retired(cfg)
    out = {}
    for lst in LISTS:
        have = {e.key for e in files[lst]}
        both = files[lst] + [e for e in acc[lst] if e.key not in have]
        out[lst] = [e for e in both if (lst, e.key) not in gone]
    return out


def lists(cfg, conn: sqlite3.Connection) -> dict[str, list[Entry]]:
    """The effective lists: `lists_from(cfg, the state.tags.added row)`. One SELECT."""
    return lists_from(cfg, _added_value(conn))


def version(entries) -> str:
    """A list's version: the first 12 hex of SHA-256 over its sorted (key, description) pairs. A rename changes nothing; a
    new entry or a changed description does."""
    pairs = sorted([e.key, e.description] for e in entries)
    return hashlib.sha256(json.dumps(pairs, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()[:12]


def versions(cfg, conn: sqlite3.Connection) -> dict[str, str]:
    return {lst: version(es) for lst, es in lists(cfg, conn).items()}


def keys(cfg, conn: sqlite3.Connection) -> dict[str, frozenset[str]]:
    """{list: the effective list's keys}: what `batches.apply(tag_keys=)` lets a `tag` op write."""
    return {lst: frozenset(e.key for e in es) for lst, es in lists(cfg, conn).items()}


def names(cfg, conn: sqlite3.Connection) -> dict[str, dict[str, str]]:
    return {lst: {e.key: e.name for e in es} for lst, es in lists(cfg, conn).items()}


@dataclass(frozen=True)
class ListState:
    set: bool                       # a `tags` change of a batch not undone names the list
    owner: bool                     # the newest such change is from an owner batch
    keys: tuple[str, ...]           # the live keys (task_tags rows whose batch is not undone), in the order written
    version: str | None             # cause.versions[list] of the newest such change from a `tagging` batch


EMPTY = ListState(set=False, owner=False, keys=(), version=None)


def _load(raw):
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return None


def state(conn: sqlite3.Connection, task_ids=None) -> dict[int, dict[str, ListState]]:
    """{task id: {list: ListState}} in TWO statements whatever the count: the `tags` changes of batches not undone, and the
    live `task_tags` rows. With `task_ids` every id asked is in the answer (an untagged task has three EMPTY states);
    without, every task with a change or a live row."""
    ids = None if task_ids is None else sorted({int(i) for i in task_ids})
    flt, args = ("", ()) if ids is None else (" AND c.task_id IN (SELECT value FROM json_each(?))", (json.dumps(ids),))
    seen: dict[int, dict[str, dict]] = {}
    for r in conn.execute("SELECT c.task_id, c.id, c.new, b.source, b.cause_json FROM changes c JOIN batches b ON b.id = c.batch_id "
                          f"WHERE c.field = 'tags' AND b.undone_at IS NULL{flt} ORDER BY c.id", args).fetchall():
        new = _load(r["new"])
        if not isinstance(new, dict):
            continue
        cause = _load(r["cause_json"])
        cause = cause if isinstance(cause, dict) else None
        his = definitions.owner_batch(r["source"], cause)[0]
        vers = (cause or {}).get("versions") if r["source"] == "tagging" else None
        per = seen.setdefault(r["task_id"], {})
        for lst in LISTS:
            if lst not in new:
                continue
            s = per.setdefault(lst, {"owner": False, "version": None})
            s["owner"] = his                                  # rows come oldest first: the newest wins
            if r["source"] == "tagging":
                v = vers.get(lst) if isinstance(vers, dict) else None
                s["version"] = v if isinstance(v, str) else None
    flt2, args2 = ("", ()) if ids is None else (" AND t.task_id IN (SELECT value FROM json_each(?))", (json.dumps(ids),))
    live: dict[int, dict[str, list[str]]] = {}
    for r in conn.execute("SELECT t.task_id, t.list, t.key FROM task_tags t JOIN batches b ON b.id = t.batch_id "
                          f"WHERE b.undone_at IS NULL{flt2} ORDER BY t.rowid", args2).fetchall():
        live.setdefault(r["task_id"], {}).setdefault(r["list"], []).append(r["key"])
    out: dict[int, dict[str, ListState]] = {}
    for tid in (ids if ids is not None else sorted(set(seen) | set(live))):
        per, keys_of = seen.get(tid, {}), live.get(tid, {})
        out[tid] = {lst: ListState(set=lst in per, owner=bool(per.get(lst, {}).get("owner")), keys=tuple(keys_of.get(lst, ())),
                                   version=per.get(lst, {}).get("version")) for lst in LISTS}
    return out


def of_task(conn: sqlite3.Connection, cfg, task_id: int) -> dict:
    """The opened task's tags (`api.get_one`), on every task, open or closed:
    {"lists": {list: [{key, name}]} the effective lists, "now": {list: {"keys", "set", "by": owner | model | None,
    "earlier"}}, "gone": {list: [live keys no longer in the effective list]}}. `keys` holds only keys of the effective
    list; `earlier` is a model's list tagged against a version of the list that is not today's. Three SELECTs."""
    eff = lists(cfg, conn)
    now_v = {lst: version(es) for lst, es in eff.items()}
    st = state(conn, [task_id])[int(task_id)]
    out = {"lists": {lst: [{"key": e.key, "name": e.name} for e in eff[lst]] for lst in LISTS}, "now": {}, "gone": {}}
    for lst in LISTS:
        s = st[lst]
        known = {e.key for e in eff[lst]}
        by = ("owner" if s.owner else "model") if s.set else None
        out["now"][lst] = {"keys": [k for k in s.keys if k in known], "set": s.set, "by": by,
                           "earlier": bool(s.set and not s.owner and s.version != now_v[lst])}
        out["gone"][lst] = [k for k in s.keys if k not in known]
    return out
