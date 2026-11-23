"""The parity harness for moving Review's pass onto the walk (the assistant, stage 1, Task 1).

Three things, written on 00c6c5a before any of the move:

- a frozen copy of `factotum/review_pass.py` and of its two tables as they were at 00c6c5a (`tests/frozen/`), loaded as
  `factotum.review_pass_00c6c5a` so that its relative imports reach today's `factotum` package, and of the three reads of
  the pass tables outside it (review_mcp's `_waiting` and `_arrived`, turns' `group_ids`), and `as_old`, which points every
  caller of the pass, and every binding of those three, at them;
- a golden recording (`tests/golden/review_walk.json`): every Review answer of a fixed script made end to end on 00c6c5a,
  through the page's routes, the seven review tools (driver `connector`, then `skill`) and typed Review aloud turns, each
  step with the tables it left;
- a differential run (`diff_run`): seeded sequences of begins, moves, decisions, regroups, arrivals, closes, Applies,
  undos, `seen` records and day changes, applied alike to an old world (the frozen pass on the old tables) and a new world
  (today's `factotum.review_pass` on whatever `init_db` makes), compared answer by answer and table by table, with writes
  that lose their compare-and-set to another writer (`LoseRace`).

Determinism: every clock the answers or the tables can show is the script's own. `datetime` and `date` in every
`factotum` module are replaced by stand-ins whose `now`, `utcnow` and `today` read one clock (`CLOCK`), fixed within a
step and moved two seconds between steps, on Review's day; Review's day (`review_queue.today`) and the owner's clock
(`review_mcp._local_now`) are fixed; the tokens `secrets` hands out are a counter. `norm` replaces stamps (a date-time with
seconds and a zone) by "<t>" and nothing else; the differential compares the raw values too (both worlds run on the same
clock)."""
from __future__ import annotations

import contextlib
import copy
import importlib.util
import json
import random
import re
import secrets
import sqlite3
import subprocess
import sys
import types
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

import factotum
from factotum import api, batches, db as DB, mcp_server as M, relations, review_decide, review_mcp, review_pass, review_queue, tray
from factotum import config as C, lifecycle, mail_sweep, recommend, reminders, review_cards, spoken, suggestions, definitions, dates  # noqa: F401  (imported before the clock is patched)
from factotum.aloud import assistant as _assistant, session as S, turns as T  # noqa: F401
from factotum.db import connect, init_db

from stage4_helpers import mk
from test_review_groups import new

BASE = "00c6c5a"
GOLDEN_TREE = "9fdc0e38e52871ed393204ebe3010a7b8ad84f48"   # the tree of factotum/ (git rev-parse HEAD:factotum) the golden file was recorded on
D = date(2026, 11, 19)                       # Review's day of the worlds (a Thursday, as tests/test_review_pass.py)
HERE = Path(__file__).parent
FROZEN_PY = HERE / "frozen" / "review_pass_00c6c5a.py"
FROZEN_SQL = HERE / "frozen" / "review_pass_tables_00c6c5a.sql"
GOLDEN = HERE / "golden" / "review_walk.json"
FROZEN_NAME = "factotum.review_pass_00c6c5a"
FROZEN_RAW_PY = HERE / "frozen" / "raw_reads_00c6c5a.py"
FROZEN_RAW_NAME = "review_parity_raw_reads_00c6c5a"
RAW_READS = (("factotum.review_mcp", "_waiting"), ("factotum.review_mcp", "_arrived"), ("factotum.aloud.turns", "group_ids"))
RAW_SOURCES = {"factotum.review_mcp": "factotum/review_mcp.py", "factotum.aloud.turns": "factotum/aloud/turns.py"}
OLD_PASS_COLS = ("id", "day", "started_at", "started_by", "cursor_key", "state", "lap", "looked", "rev", "moved_at", "moved_by",
                 "drivers_json", "ended_at", "end_why")
OLD_ITEM_COLS = ("pass_id", "key", "pos", "kind", "members_json", "added_at", "arrived_at", "passed_at", "passes", "done_batch_id")
TASK_COLS = ("id", "status", "last_offered_at", "last_reviewed_at", "snoozed_until", "top_rank")
ISO_DT = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})")   # a stamp: seconds and a zone, as db.now_iso writes
DEVICE_A, DEVICE_B = "Desk", "Phone"


# --- the clock ------------------------------------------------------------------------------------------------------

_RDT, _RDATE = datetime, date
CLOCK_START = datetime(2026, 11, 19, 16, 30, tzinfo=timezone.utc)      # 08:30 on Review's day where the fixture's owner is
STEP_S = 2


class _Clock:
    def __init__(self):
        self.t, self.extra = CLOCK_START, 0

    def step(self, n: int) -> None:
        """The clock of step `n`: fixed within the step, STEP_S seconds after the step before (and `extra` on: `wait`)."""
        self.t = CLOCK_START + timedelta(seconds=STEP_S * n + self.extra)

    def wait(self, seconds: int) -> None:
        """Time passes: every later step is `seconds` later."""
        self.extra += seconds


CLOCK = _Clock()


class _Real(type):
    """isinstance and issubclass against the stand-ins answer as against the real classes."""

    def __instancecheck__(cls, obj):
        return isinstance(obj, cls._real)

    def __subclasscheck__(cls, sub):
        return issubclass(sub, cls._real)


class FakeDatetime(_RDT, metaclass=_Real):
    """`datetime` whose now / utcnow / today read CLOCK; anything it makes is a real datetime."""
    _real = _RDT

    def __new__(cls, *a, **k):
        return _RDT(*a, **k)

    @classmethod
    def now(cls, tz=None):
        return CLOCK.t.astimezone(tz) if tz is not None else CLOCK.t.replace(tzinfo=None)

    @classmethod
    def utcnow(cls):
        return CLOCK.t.replace(tzinfo=None)

    @classmethod
    def today(cls):
        return CLOCK.t.replace(tzinfo=None)


class FakeDate(_RDATE, metaclass=_Real):
    """`date` whose today() is Review's day of the clock; anything it makes is a real date."""
    _real = _RDATE

    def __new__(cls, *a, **k):
        return _RDATE(*a, **k)

    @classmethod
    def today(cls):
        return CLOCK.t.astimezone(ZoneInfo("America/Los_Angeles")).date()


def _factotum_modules() -> list[types.ModuleType]:
    return [m for n, m in sorted(sys.modules.items()) if m is not None and (n == "factotum" or n.startswith("factotum."))]


class _Counter:
    def __init__(self, prefix: str):
        self.prefix, self.n = prefix, 0

    def __call__(self, nbytes=None):
        self.n += 1
        return f"{self.prefix}{self.n:06d}"


def freeze(mp, day: dict) -> None:
    """Every clock and every token of the script fixed (see the module's docstring), through `mp` (a MonkeyPatch).
    `day["d"]` is Review's day, read at each call. The frozen modules are loaded first, so their clock is the script's too."""
    frozen()
    frozen_raw()
    for m in _factotum_modules() + [frozen_raw()]:
        if m.__dict__.get("datetime") is _RDT:
            mp.setattr(m, "datetime", FakeDatetime)
        if m.__dict__.get("date") is _RDATE:
            mp.setattr(m, "date", FakeDate)
    mp.setattr(review_queue, "today", lambda cfg: day["d"])
    mp.setattr(review_mcp, "_local_now", lambda cfg: _RDT.combine(day["d"], _RDT.min.time()).replace(hour=8, minute=30))
    mp.setattr(secrets, "token_urlsafe", _Counter("tok"))
    mp.setattr(secrets, "token_hex", _Counter("hex"))
    CLOCK.extra = 0
    CLOCK.step(0)


# --- the frozen pass and the old tables ---------------------------------------------------------------------------

def frozen() -> types.ModuleType:
    """tests/frozen/review_pass_00c6c5a.py, loaded once as `factotum.review_pass_00c6c5a` (so its relative imports resolve to
    today's factotum package). The same module object on every call."""
    mod = sys.modules.get(FROZEN_NAME)
    if mod is not None:
        return mod
    spec = importlib.util.spec_from_file_location(FROZEN_NAME, FROZEN_PY)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[FROZEN_NAME] = mod
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        sys.modules.pop(FROZEN_NAME, None)
        raise
    return mod


def frozen_raw() -> types.ModuleType:
    """tests/frozen/raw_reads_00c6c5a.py (review_mcp's `_waiting`, `_arrived` and turns' `group_ids` at 00c6c5a), loaded once."""
    mod = sys.modules.get(FROZEN_RAW_NAME)
    if mod is not None:
        return mod
    spec = importlib.util.spec_from_file_location(FROZEN_RAW_NAME, FROZEN_RAW_PY)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[FROZEN_RAW_NAME] = mod
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        sys.modules.pop(FROZEN_RAW_NAME, None)
        raise
    return mod


def live_raw() -> dict[tuple[str, str], object]:
    """The live raw reads by (module, name), those that exist (a later stage may have removed one)."""
    return {(m, n): sys.modules[m].__dict__[n] for m, n in RAW_READS if n in sys.modules[m].__dict__}


LIVE_RAW = live_raw()                                # as imported, before any swap


def make_old_db(path) -> sqlite3.Connection:
    """A database as 00c6c5a's init_db leaves it: connect + init_db, the walk tables dropped if a later init_db made them,
    the frozen DDL, user_version 2, committed."""
    c = connect(path)
    init_db(c)
    c.executescript("DROP INDEX IF EXISTS idx_walk_live; DROP TABLE IF EXISTS walk_items; DROP TABLE IF EXISTS walks;")
    c.executescript(FROZEN_SQL.read_text())
    c.execute("PRAGMA user_version = 2")
    c.commit()
    return c


def _has(conn, table: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone() is not None


def pass_tables(conn) -> dict:
    """{"passes": [...], "items": [...]} under OLD_*_COLS, from review_passes / review_pass_items when they exist, else from
    walks / walk_items (walk_id AS pass_id), ordered by id and by (pass_id, key)."""
    if _has(conn, "review_passes"):
        p = conn.execute(f"SELECT {', '.join(OLD_PASS_COLS)} FROM review_passes ORDER BY id").fetchall()
        i = conn.execute(f"SELECT {', '.join(OLD_ITEM_COLS)} FROM review_pass_items ORDER BY pass_id, key").fetchall()
    else:
        p = conn.execute(f"SELECT {', '.join(OLD_PASS_COLS)} FROM walks ORDER BY id").fetchall()
        cols = ", ".join("walk_id AS pass_id" if c == "pass_id" else c for c in OLD_ITEM_COLS)
        i = conn.execute(f"SELECT {cols} FROM walk_items ORDER BY walk_id, key").fetchall()
    return {"passes": [dict(zip(OLD_PASS_COLS, r)) for r in p], "items": [dict(zip(OLD_ITEM_COLS, r)) for r in i]}


MISSING = "<missing>"


def pass_row(row: dict | None) -> dict | None:
    """A pass row a function returned (`live`), as the parity tests compare it: its OLD_PASS_COLS only, each present (a
    column the row lacks is MISSING, a difference); a column a later table adds beyond them is not compared here."""
    return None if row is None else {c: row.get(c, MISSING) for c in OLD_PASS_COLS}


def item_row(row: dict | None) -> dict | None:
    """An item row a function returned, under OLD_ITEM_COLS (`walk_id` read as `pass_id`); the same rule as `pass_row`."""
    if row is None:
        return None
    row = dict(row, pass_id=row["walk_id"]) if "pass_id" not in row and "walk_id" in row else row
    return {c: row.get(c, MISSING) for c in OLD_ITEM_COLS}


def _json(s):
    try:
        return json.loads(s) if isinstance(s, str) else s
    except ValueError:
        return s


def raw_snapshot(conn) -> dict:
    """What the script and the differential compare after every step, before `norm`."""
    out = pass_tables(conn)
    for p in out["passes"]:
        p["drivers_json"] = _said_ordered(_json(p["drivers_json"]))
    for i in out["items"]:
        i["members_json"] = _json(i["members_json"])
    out["tray"] = [{"key": r[0], "entry": _json(r[1]), "decides": r[2], "origin": r[3], "device": r[4], "rev": r[5]}
                   for r in conn.execute("SELECT key, entry_json, decides, origin, device, rev FROM tray ORDER BY pos, key")]
    out["tray_rev"] = tray.rev(conn)
    out["tasks"] = [dict(zip(TASK_COLS, r)) for r in conn.execute(f"SELECT {', '.join(TASK_COLS)} FROM tasks ORDER BY id")]
    out["aloud_sessions"] = [{"id": r[0], "pass_id": r[1], "presses": r[2], "items_read": r[3], "turn_seq": r[4], "question_json": _json(r[5])}
                             for r in conn.execute("SELECT id, pass_id, presses, items_read, turn_seq, question_json FROM aloud_sessions ORDER BY id")]
    out["aloud_turns"] = [{"seq": r[0], "how": r[1], "what": r[2], "front": r[3]}
                          for r in conn.execute("SELECT seq, how, what, front FROM aloud_turns ORDER BY session_id, seq")]
    out["batches"] = [{"id": r[0], "source": r[1], "cause_json": _json(r[2]), "undone_at": r[3]}
                      for r in conn.execute("SELECT id, source, cause_json, undone_at FROM batches ORDER BY id")]
    out["aloud_read"] = [list(r) for r in conn.execute("SELECT session_id, key FROM aloud_read ORDER BY session_id, key")]
    out["settings"] = review_settings(conn)
    return out


def review_settings(conn) -> dict:
    """The settings rows Review's own code writes: the connector's and Review aloud's question (its token replaced by a
    constant: a counter both worlds draw from), the day reviewed, the day's link suggestions (session and offered)."""
    keys = ("state.review.confirm", S.CONFIRM_KEY, "state.last_review_at", suggestions.SESSION_KEY, suggestions.OFFERED_KEY)
    out = {}
    for k, v in conn.execute(f"SELECT key, value_json FROM settings WHERE key IN ({','.join('?' * len(keys))}) ORDER BY key", keys):
        v = _json(v)
        if isinstance(v, dict) and "token" in v:
            v = dict(v, token="<token>" if v["token"] else v["token"])
        out[k] = v
    return out


def _said_ordered(d):
    """A pass's drivers record with each driver's `said` as [key, record] pairs: its order is what the newest SAID_KEPT keeps."""
    if not isinstance(d, dict):
        return d
    return {drv: (dict(x, said=[[k, v] for k, v in x["said"].items()]) if isinstance(x, dict) and isinstance(x.get("said"), dict) else x)
            for drv, x in d.items()}


def snapshot(conn) -> dict:
    """pass_tables + the tray's rows + the tasks' Review columns + aloud sessions and turns + batches, through norm."""
    return norm(raw_snapshot(conn))


def norm(x) -> object:
    """Every stamp of when something happened in a string (a whole value or a part of one: an ISO-8601 date-time with seconds
    and a zone, as `db.now_iso` writes) becomes "<t>"; dicts and lists recursively; nothing else changes (a date, a
    `YYYY-MM-DDTHH:MM` reminder or a Later with a time stays as written)."""
    if isinstance(x, str):
        return ISO_DT.sub("<t>", x)
    if isinstance(x, dict):
        return {k: norm(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [norm(v) for v in x]
    return x


def _defined_in(mod: types.ModuleType) -> dict[int, str]:
    """{id(object): its name} for every function and class defined in `mod`."""
    return {id(v): k for k, v in vars(mod).items() if getattr(v, "__module__", None) == mod.__name__}


@contextlib.contextmanager
def as_old(mod):
    """Every caller of Review's pass runs `mod`: `factotum.review_pass` (what `tray`'s `from . import review_pass` reads),
    sys.modules["factotum.review_pass"], and in every loaded `factotum` module each name bound to the real module (api,
    review_mcp, aloud.session, aloud.turns, aloud.assistant at 00c6c5a), whatever the name, or to a function or class of it
    under any name, which is pointed at `mod`'s own of that object's name. With the frozen pass, the three raw reads of the
    pass tables outside it (`RAW_READS`) are pointed at their frozen copies (`frozen_raw`), wherever a factotum module binds
    them. Restored exactly on the way out, also when the body raises."""
    real = sys.modules["factotum.review_pass"]
    own = _defined_in(real)
    raw = {id(fn): getattr(frozen_raw(), n) for (m, n), fn in live_raw().items()} if mod is frozen() else {}
    mp = pytest.MonkeyPatch()
    try:
        mp.setattr(factotum, "review_pass", mod)
        mp.setitem(sys.modules, "factotum.review_pass", mod)
        for m in _factotum_modules():
            if m is real or m is mod:
                continue
            for name, val in list(vars(m).items()):
                if val is real:
                    mp.setattr(m, name, mod)
                elif id(val) in own and getattr(real, own[id(val)], None) is val:
                    mp.setattr(m, name, getattr(mod, own[id(val)]))
                elif id(val) in raw:
                    mp.setattr(m, name, raw[id(val)])
        yield mod
    finally:
        mp.undo()


def strays(real: types.ModuleType, raw: bool = False) -> list[str]:
    """Names in the loaded `factotum` modules, sys.modules and the package still bound to `real` (the pass module as
    imported), whatever the name, or to a function or class defined in it under any name, and with `raw` to a live raw read:
    what `as_old` must have pointed elsewhere. [] inside a good `as_old`."""
    out = [] if sys.modules.get("factotum.review_pass") is not real else ["sys.modules['factotum.review_pass']"]
    own = {i for i, k in _defined_in(real).items() if getattr(real, k, None) is not None}
    lr = {id(fn) for fn in LIVE_RAW.values()} if raw else set()
    for m in _factotum_modules():
        if m is real:
            continue
        for name, val in vars(m).items():
            if val is real or id(val) in own or id(val) in lr:
                out.append(f"{m.__name__}.{name}")
    return out


TRIPPED: list[str] = []


@contextlib.contextmanager
def tripwired(fns):
    """Every function in `fns` replaced in place (its `__code__`) by one that notes its name in TRIPPED and raises, so a call
    reaches the tripwire through any name, alias or module; restored on the way out. Functions with a closure are left."""
    saved = []
    try:
        for fn in fns:
            if not isinstance(fn, types.FunctionType) or fn.__code__.co_freevars:
                continue
            q = f"{fn.__module__}.{fn.__qualname__}"
            src = f"def _t(*a, **k):\n    __import__('review_parity').TRIPPED.append({q!r})\n    raise AssertionError({q!r} + ' was reached under as_old')\n"
            ns: dict = {}
            exec(compile(src, f"<tripwire {q}>", "exec"), ns)
            saved.append((fn, fn.__code__))
            fn.__code__ = ns["_t"].__code__
        yield TRIPPED
    finally:
        for fn, code in saved:
            fn.__code__ = code


def live_functions() -> list:
    """What the old world must never reach: every function of the live `factotum.review_pass`, every public function of
    `factotum.walk` when it exists, and the live raw reads."""
    rp = review_pass                                 # the live module, as this file imported it
    out = [v for v in vars(rp).values() if isinstance(v, types.FunctionType) and v.__module__ == rp.__name__]
    try:
        walk = importlib.import_module("factotum.walk")
    except ImportError:
        walk = None
    if walk is not None:
        out += [v for k, v in vars(walk).items() if isinstance(v, types.FunctionType) and v.__module__ == walk.__name__ and not k.startswith("_")]
    return out + list(LIVE_RAW.values())


# --- the world --------------------------------------------------------------------------------------------------------

AT = "2026-11-18T17:00:00+00:00"                     # when the world's evidence was written (yesterday morning where the owner is)
REC_A, REC_B = "of_aaa", "of_bbb"


def parity_cfg(cfg: dict) -> dict:
    """The fixture's config with three items per sitting (the checkpoint comes soon) and suggestions and groups on."""
    c = copy.deepcopy(cfg)
    c.setdefault("lifecycle", {})["review_cap"] = 3
    c.setdefault("review", {}).update(recommend=True, group_alike=True)
    return c


def _quiet(c, *ids):
    for i in ids:
        c.execute("UPDATE tasks SET last_reviewed_at = '2026-11-18', last_mention_at = '2026-11-18' WHERE id = ?", (i,))


def parity_world(conn, cfg) -> dict[str, int]:
    """The world every run starts from, on Review's day D. Ids are the builder's (fixed): a new task that suggests Keep;
    a task with a firm date tomorrow (urgent); a fading task with no suggestion; three new tasks of one recording (a
    group); a task with a planner proposal (accept / dismiss); a task with a mail `follow_thread` proposal (follow / not
    about); a pending link suggestion between two tasks; a planner create with no task (a card). Held back for the
    middle of a run (`arrive_*`): a plain new task, two tasks with a firm date today, a second recording's three tasks. No
    task's Later holds a time on D. Commits. Answers the named ids."""
    ids = {}
    ids["new"] = mk(conn, 1, name="Sort the field notes", created_at="2026-11-18T20:00:00+00:00", last_mention_at="2026-11-18")
    ids["urgent"] = mk(conn, 2, name="Submit the travel form", hard=1, due="2026-11-20", created_at="2026-11-18T19:00:00+00:00", last_mention_at="2026-11-18")
    ids["fading"] = mk(conn, 3, name="Car sounds notes", last_reviewed_at="2026-09-01", last_mention_at="2026-09-01")
    for i, n in ((4, "Send the pilot date ranges"), (5, "Revise the billboard colour logic"), (6, "Deliver the bridge slides")):
        new(conn, i, rec=REC_A, name=n, due=f"2026-11-2{i + 1}")
        ids[f"g{i - 3}"] = i
    ids["planner"] = mk(conn, 7, name="Prepare the funding pitch", last_reviewed_at="2026-11-10", last_mention_at="2026-11-18")
    ids["p_ev"] = conn.execute("INSERT INTO evidence (task_id, kind, ref, label, excerpt, at) VALUES (7, 'proposal', ?, 'due next week', "
                               "'The booking mail gives the week.', ?)",
                               (json.dumps({"op": "set", "task_id": 7, "fields": {"due": "2026-11-26"}}), AT)).lastrowid
    ids["mail"] = mk(conn, 8, name="Answer the lab about pilot dates", last_reviewed_at="2026-11-10", last_mention_at="2026-11-18")
    ref = {"op": "follow_thread", "task_id": 8, "fields": {"conversation_id": "conv-7", "account": "me@example.edu", "subject": "Pilot dates",
                                                         "at": "2026-11-18T10:00:00Z"}}
    ids["f_ev"] = conn.execute("INSERT INTO evidence (task_id, kind, ref, label, excerpt, at) VALUES (8, 'proposal', ?, 'This mail is about it', "
                               "'The mail names it.', ?)", (json.dumps(ref), AT)).lastrowid
    ids["step"] = mk(conn, 9, name="Draft the method section", created_at="2026-11-18T20:00:00+00:00", last_mention_at="2026-11-18")
    ids["goal"] = mk(conn, 10, name="Write the conference paper")
    _quiet(conn, 10)
    ids["l_ev"] = relations.suggest(conn, "part_of", 9, 10, "both were said in the meeting", "planner")
    conn.execute("UPDATE evidence SET at = ? WHERE id = ?", (AT, ids["l_ev"]))
    ids["card"] = conn.execute("INSERT INTO evidence (task_id, kind, ref, account, label, excerpt, at) VALUES (NULL, 'proposal', ?, NULL, "
                               "'create: Go to the dentist', 'appointment mail Nov 12', ?)",
                               (json.dumps({"op": "create", "fields": {"name": "Go to the dentist", "project": "Personal", "effort": "S"}}), AT)).lastrowid
    conn.commit()
    return ids


def arrive_plain(conn) -> int:
    """A plain new task arrives (held back from the world)."""
    return mk(conn, 11, name="Return the library books", created_at="2026-11-18T21:00:00+00:00", last_mention_at="2026-11-18")


def arrive_urgent(conn) -> list[int]:
    """Two tasks with a firm date today arrive at once (urgent: they come right after the item in front, in Review's order
    between themselves)."""
    return [mk(conn, 12, name="Pay the parking fine", hard=1, due="2026-11-19", created_at="2026-11-18T21:30:00+00:00", last_mention_at="2026-11-18"),
            mk(conn, 13, name="Renew the bus pass", hard=1, due="2026-11-19", created_at="2026-11-18T21:40:00+00:00", last_mention_at="2026-11-18")]


def arrive_group(conn) -> list[int]:
    """A second recording's three new tasks arrive (a new group)."""
    out = []
    for i, n in ((14, "Book the meeting room"), (15, "Order the sensor kit"), (16, "Email the reviewers")):
        out.append(new(conn, i, rec=REC_B, name=n, due=f"2026-11-{i + 13}"))
    return out


def arrive_more_of_a(conn) -> list[int]:
    """Two more new tasks of the first recording arrive (a pass that holds its group makes a second one, `…:2`)."""
    return [new(conn, i, rec=REC_A, name=n, due=f"2026-11-{i - 5}") for i, n in ((30, "Print the consent forms"), (31, "Charge the recorders"))]


def suggest_link(conn) -> int | None:
    """A link is suggested in the middle of a run (a detector found it): Task-12 a step of Task-7."""
    eid = relations.suggest(conn, "part_of", 12, 7, "both were said in the meeting", "planner")
    if eid:
        conn.execute("UPDATE evidence SET at = ? WHERE id = ?", (AT, eid))
    return eid


def close_task(conn, tid: int) -> None:
    """A task closed by a direct batch (it leaves the queue: gone)."""
    batches.apply(conn, [{"op": "done", "task_id": tid, "fields": {}}], "ui", D)


# --- the golden script ------------------------------------------------------------------------------------------------

REQUIRED = {
    # begin and reads
    "get_null", "begin", "resume", "fresh", "another_day", "reread_get", "review_queue", "review_count", "pass_now", "tray_read",
    # moves
    "next", "next_stale_from", "back", "back_at_first", "goto", "goto_gone_refused", "first", "continue", "end", "checkpoint", "came_round",
    # options
    "done", "keep", "later_day", "drop", "pin", "unpin", "longterm", "accept", "dismiss", "follow", "not_about", "link_answer", "not_related",
    "card_create", "card_dismiss", "undecide",
    # suggested answers, groups
    "rec_task", "rec_group", "rec_stale", "keep_all", "keep_all_except", "take_out", "one_by_one",
    # queue changes
    "arrival_plain", "arrival_urgent", "arrival_group", "gone",
    # Apply
    "apply_ends_applied", "undo_brings_back", "two_devices",
    # tools
    "tool_review_start", "tool_review_next", "tool_review_more", "tool_review_status", "tool_review_decide", "tool_confirm", "tool_review_undo",
    "tool_review_apply_ask", "tool_review_apply", "elsewhere", "driver_connector", "driver_skill", "driver_aloud",
    # aloud
    "aloud_said", "turn_keep", "turn_next", "turn_back", "turn_later_friday", "turn_yes_rec", "turn_undo", "turn_apply_yes", "turn_dropped_pressed",
}


class ScriptError(AssertionError):
    """The script did not do what a step says it does (the world or the code moved under it)."""


class _Run:
    """One run of the golden script on one database: the page's routes through a TestClient, the review tools through
    mcp_server.Context, Review aloud through aloud.session and aloud.turns. Every call is one step: the clock moves, the
    call is made, its answer and the tables after it are recorded under norm, and the labels it really exercised are
    added (`want` checks the answer first, so a label is never claimed for a step that did something else)."""

    def __init__(self, path: Path, cfg: dict, day: dict):
        from fastapi.testclient import TestClient
        self.path, self.cfg, self.day = path, cfg, day
        self.client = TestClient(api.create_app(cfg, db_path=str(path)))
        self.steps: list[dict] = []
        self.labels: set[str] = set()
        self.ids: dict[str, int] = {}
        self.ctx: dict[str, M.Context] = {}
        self.sid = None
        self.seq = 0

    # -- plumbing ------------------------------------------------------------------------------------------------
    def conn(self):
        return connect(self.path)

    def _tables(self) -> dict:
        c = self.conn()
        try:
            return snapshot(c)
        finally:
            c.close()

    def step(self, call: str, args, fn):
        CLOCK.step(len(self.steps) + 1)
        status, answer = fn()
        self.steps.append({"n": len(self.steps) + 1, "call": call, "args": norm(args), "status": status, "answer": norm(answer),
                           "tables": self._tables()})
        return status, answer

    def clock_to(self, t) -> None:
        """The next step happens at `t` (time passes; never backwards)."""
        extra = (t - CLOCK_START).total_seconds() - STEP_S * (len(self.steps) + 1)
        if extra < CLOCK.extra:
            raise ScriptError(f"the clock cannot go back to {t}")
        CLOCK.extra = extra

    def raw_drivers(self) -> dict:
        """The live pass's drivers record as stored (no norm)."""
        c = self.conn()
        try:
            live = [p for p in pass_tables(c)["passes"] if p["ended_at"] is None]
            return _json(live[-1]["drivers_json"]) or {} if live else {}
        finally:
            c.close()

    def raw_said(self, driver: str) -> dict:
        return (self.raw_drivers().get(driver) or {}).get("said") or {}

    def raw_items(self) -> dict:
        """The live pass's items by key, as stored."""
        c = self.conn()
        try:
            t = pass_tables(c)
            pid = [p["id"] for p in t["passes"] if p["ended_at"] is None][-1]
            return {i["key"]: i for i in t["items"] if i["pass_id"] == pid}
        finally:
            c.close()

    def view_state(self, key: str):
        return next((x["state"] for x in (self.view() or {}).get("list") or [] if x["key"] == key), None)

    def want(self, ok: bool, *labels: str, why: str = "") -> None:
        if not ok:
            last = self.steps[-1] if self.steps else {}
            raise ScriptError(f"step {last.get('n')} {last.get('call')}: not {labels} {why}: {json.dumps(last.get('answer'))[:1500]}")
        self.labels.update(labels)

    def http(self, method: str, url: str, body=None):
        def go():
            r = self.client.request(method, url, json=body) if body is not None or method != "GET" else self.client.get(url)
            return r.status_code, r.json()
        return self.step(f"{method} {url}", body, go)

    def py(self, call: str, fn, args=None):
        """A Python call (a world change, a session write): its answer is what it returns, its status "ok" or the
        exception as (type name, words)."""
        def go():
            try:
                return "ok", fn()
            except Exception as e:                 # noqa: BLE001
                return "error", [type(e).__name__, str(e)]
        return self.step(call, args, go)

    def on(self, fn, *a):
        """`fn(conn, *a)` on a connection of its own, committed and closed: a world change for `py`."""
        def go():
            c = self.conn()
            try:
                out = fn(c, *a)
                c.commit()
                return out
            finally:
                c.close()
        return go

    def tool(self, driver: str, name: str, args=None):
        ctx = self.ctx[driver]

        def go():
            r = M.dispatch(ctx, {"jsonrpc": "2.0", "id": len(self.steps) + 1, "method": "tools/call", "params": {"name": name, "arguments": args or {}}})["result"]
            text = "".join(c["text"] for c in r["content"] if c["type"] == "text")
            return ("error", text) if r["isError"] else ("ok", json.loads(text))
        return self.step(f"{driver} {name}", args, go)

    # -- the page ------------------------------------------------------------------------------------------------
    def view(self):
        c = self.conn()
        try:
            return factotum.review_pass.view(c, self.cfg, self.day["d"])
        finally:
            c.close()

    def begin(self, device=DEVICE_A, fresh=False):
        return self.http("POST", "/api/review/pass", {"device": device, "fresh": fresh} if fresh else {"device": device})

    def move(self, to, device=DEVICE_A, **kw):
        v = self.view()
        body = {"to": to, "device": device}
        if to in ("next", "back"):
            body["from"] = kw.pop("frm", v["cursor_key"])
        body.update(kw)
        return self.http("POST", f"/api/review/pass/{kw.pop('pass_id', v['id'])}/move", body)

    def decide(self, key, option, device=DEVICE_A, args=None, note=None):
        body = {"key": key, "option": option, "device": device}
        if args is not None:
            body["args"] = args
        if note is not None:
            body["note"] = note
        return self.http("POST", "/api/review/decide", body)

    def rec_args(self, key):
        """`rec`'s args as the page sends them: the steps drawn for that item, and a group's undecided members."""
        v = self.view()
        e = next((x for x in (v.get("current"), v.get("ahead")) if x and x.get("key") == key), None) or {}
        r = e.get("recommendation") or {}
        a = {"steps": list(r.get("steps") or [])}
        if key.startswith("g:"):
            a["members"] = [m["key"] for m in (e.get("item") or {}).get("members") or [] if m.get("state") in ("waiting", "passed")]
        return a

    def group(self, key, op, task_id=None, device=DEVICE_A):
        v = self.view()
        body = {"key": key, "op": op, "device": device}
        if task_id is not None:
            body["task_id"] = task_id
        return self.http("POST", f"/api/review/pass/{v['id']}/group", body)

    # -- aloud -----------------------------------------------------------------------------------------------------
    def front(self):
        c = self.conn()
        try:
            return T.front_seen(c, self.cfg, self.day["d"])
        finally:
            c.close()

    def open_turn(self):
        self.seq += 1
        front = self.front()
        c = self.conn()
        try:
            t = S.open_turn(c, self.sid, self.seq, front, "typed")
            c.commit()
        finally:
            c.close()
        return self.seq, t["presses"], front

    def turn(self, text, showing=None, *, press_first=False):
        def go():
            seq, presses, front = self.open_turn()
            if press_first:
                c = self.conn()
                try:
                    DB.begin_write(c)
                    S.pressed(c)
                    c.commit()
                finally:
                    c.close()
            out = T.take(str(self.path), self.cfg, self.day["d"], session_id=self.sid, seq=seq, front=front, presses=presses, by="typed",
                         text=text, showing=showing)
            return "ok", out
        return self.step("turn", {"text": text, "showing": showing, "press_first": press_first}, go)

    def said(self, key):
        def go():
            c = self.conn()
            try:
                r = S.said(c, self.cfg, self.day["d"], self.sid, key)
                c.commit()
                return r
            finally:
                c.close()
        return self.py("aloud said", go, {"key": key})


def _run_script(r: _Run) -> None:
    """The script itself. Each `want` names what its step exercised; see REQUIRED."""
    cur = lambda a: (a.get("pass") or {}).get("cursor_key")              # noqa: E731
    st = lambda a: (a.get("pass") or {}).get("state")                    # noqa: E731

    # begin and reads
    s, a = r.http("GET", "/api/review/pass")
    r.want(s == 200 and a == {"pass": None}, "get_null")
    s, a = r.http("GET", "/api/review")
    r.want(s == 200 and a["items"], "review_queue")
    s, a = r.http("GET", "/api/review/count")
    r.want(s == 200 and a["count"] > 0, "review_count")
    s, a = r.http("GET", "/api/review/pass/now")
    r.want(s == 200 and a["pass_id"] is None, "pass_now")
    s, a = r.http("GET", "/api/tray")
    r.want(s == 200 and a["entries"] == [], "tray_read")
    s, a = r.begin()
    r.want(s == 200 and cur(a) == "t:2", "begin")
    first_id = a["pass"]["id"]
    s, a = r.begin()
    r.want(s == 200 and a["pass"]["id"] == first_id and cur(a) == "t:2", "resume")
    s, a = r.http("GET", "/api/review/pass")
    r.want(s == 200 and cur(a) == "t:2", "reread_get")
    s, a = r.http("GET", "/api/review/pass/now")
    r.want(s == 200 and a["pass_id"] == first_id and a["cursor_key"] == "t:2", "pass_now")

    # the first sitting: a suggested answer, an answer that settles, Next to the checkpoint
    s, a = r.decide("t:2", "rec", args=dict(r.rec_args("t:2"), steps=["drop"]))
    r.want(s == 409 and cur(a) == "t:2", "rec_stale")
    s, a = r.decide("t:2", "rec", args=r.rec_args("t:2"))
    r.want(s == 200 and a["advanced"] and cur(a) == "t:7", "rec_task")
    s, a = r.decide("t:7", f"accept:{r.ids['p_ev']}")
    r.want(s == 200 and a["advanced"] and cur(a) == "t:8", "accept")
    s, a = r.move("next")
    r.want(s == 200 and a["moved"] and st(a) == "checkpoint" and cur(a) == "t:9", "next", "checkpoint")
    s, a = r.move("next", frm="t:8")
    r.want(s == 200 and a["moved"] is False and a["why"] == "moved", "next_stale_from")
    s, a = r.move("continue")
    r.want(s == 200 and st(a) == "item" and cur(a) == "t:9", "continue")

    # answers on the link suggestion, then a decision
    s, a = r.decide("t:9", f"not_related:{r.ids['l_ev']}")
    r.want(s == 200 and not a["advanced"] and cur(a) == "t:9", "not_related")
    s, a = r.decide("t:9", f"link:{r.ids['l_ev']}")
    r.want(s == 200 and not a["advanced"] and cur(a) == "t:9", "link_answer")
    s, a = r.decide("t:9", "keep")
    r.want(s == 200 and a["advanced"] and cur(a) == "g:rec:of_aaa", "keep")

    # the group: one taken out; another closed elsewhere, so the group in front is its one task (not a step forward)
    s, a = r.group("g:rec:of_aaa", "take_out", task_id=6)
    r.want(s == 200 and a["key"] == "t:6" and cur(a) == "g:rec:of_aaa", "take_out")
    looked = a["pass"]["checkpoint"]["looked"]
    r.py("close a group's member directly", r.on(close_task, 5), {"task": 5})
    s, a = r.http("GET", "/api/review/pass")
    r.want(s == 200 and cur(a) == "t:4" and "g:rec:of_aaa" not in [x["key"] for x in a["pass"]["list"]], "group_dissolves")
    s, a = r.begin()
    r.want(s == 200 and cur(a) == "t:4" and a["pass"]["checkpoint"]["looked"] == looked, "resume", "group_dissolves")
    s, a = r.decide("t:4", "keep")
    r.want(s == 200 and a["advanced"] and cur(a) == "t:6", "keep")

    # Later with a day; Pin, unpin, long-term beside; Done
    s, a = r.decide("t:6", "later", args={"until": "2026-11-24"})
    r.want(s == 200 and a["advanced"] and cur(a) == "t:1" and st(a) == "checkpoint", "later_day", "checkpoint")
    s, a = r.move("next")
    r.want(s == 200 and a["moved"] and cur(a) == "t:1" and st(a) == "item", "next")
    s, a = r.decide("t:1", "pin")
    r.want(s == 200 and not a["advanced"] and any(e[0] == "1:top" and e[1]["op"] == "pin_top" for e in a["tray"]["entries"]), "pin")
    s, a = r.decide("t:1", "pin")
    r.want(s == 200 and not a["advanced"] and a["removed"] == ["1:top"] and not any(e[0] == "1:top" for e in a["tray"]["entries"]), "unpin")
    s, a = r.decide("t:1", "longterm")
    r.want(s == 200 and not a["advanced"] and any(e[0] == "1:lt" for e in a["tray"]["entries"]), "longterm")
    s, a = r.decide("t:1", "done", note="sorted them")
    r.want(s == 200 and a["advanced"] and cur(a) == "t:3", "done")
    s, a = r.decide("t:3", "pin")
    r.want(s == 200 and not a["advanced"] and any(e[0] == "3:top" and e[1]["op"] == "pin_top" for e in a["tray"]["entries"]), "pin")
    s, a = r.decide("t:3", "drop")
    r.want(s == 200 and a["advanced"] and cur(a) == "s:4", "drop")

    # the card: dismissed, taken back, created
    s, a = r.decide("s:4", "dismiss")
    r.want(s == 200 and a["advanced"], "card_dismiss")
    s, a = r.decide("s:4", "undecide")
    r.want(s == 200 and cur(a) == "s:4", "undecide")
    s, a = r.decide("s:4", "create")
    r.want(s == 200 and a["advanced"] and cur(a) == "t:8", "card_create")

    # moves: back, back at the first, goto, a gone item refused, first
    s, a = r.move("back")
    r.want(s == 200 and a["moved"] and cur(a) == "t:7", "back")
    s, a = r.decide("t:7", "longterm")                                 # beside, on an item settled before: it stays in front
    r.want(s == 200 and not a["advanced"] and cur(a) == "t:7", "settled_stays")
    s, a = r.decide("t:7", "longterm")
    r.want(s == 200 and not a["advanced"] and cur(a) == "t:7", "settled_stays")
    s, a = r.move("goto", key="t:2")
    r.want(s == 200 and cur(a) == "t:2", "goto")
    s, a = r.move("back")
    r.want(s == 200 and a["moved"] is False and a["why"] == "first", "back_at_first")
    s, a = r.py("close a task directly", r.on(close_task, 10), {"task": 10})
    s, a = r.http("GET", "/api/review/pass")
    r.want(s == 200 and next(x for x in a["pass"]["list"] if x["key"] == "t:10")["state"] == "gone", "gone")
    s, a = r.move("goto", key="t:10")
    r.want(s == 400 and a["detail"] == "that item is not in this review", "goto_gone_refused")
    s, a = r.move("goto", key="t:4")
    s, a = r.move("back")
    r.want(s == 200 and a["moved"] and cur(a) == "t:9", "back_skips_gone")
    s, a = r.move("first")
    r.want(s == 200 and cur(a) == "t:8", "first")

    # answers on proposals: dismiss replaces accept; follow, then not about
    s, a = r.decide("t:7", f"dismiss:{r.ids['p_ev']}")
    r.want(s == 200 and any(e[0] == f"e:{r.ids['p_ev']}" for e in a["tray"]["entries"]), "dismiss")
    s, a = r.decide("t:8", f"follow:{r.ids['f_ev']}")
    r.want(s == 200, "follow")
    s, a = r.decide("t:8", f"not_about:{r.ids['f_ev']}")
    r.want(s == 200, "not_about")

    # arrivals: plain at the end, urgent right after the item in front, a new group
    r.py("a new task arrives", r.on(arrive_plain), {"task": 11})
    s, a = r.begin()
    r.want(s == 200 and [x["key"] for x in a["pass"]["list"]][-1] == "t:11", "arrival_plain")
    s, a = r.move("goto", key="t:1")
    r.py("two urgent tasks arrive", r.on(arrive_urgent), {"tasks": [12, 13]})
    s, a = r.http("GET", "/api/review/pass")
    keys = [x["key"] for x in a["pass"]["list"]]
    r.want(s == 200 and keys[keys.index("t:1") + 1:keys.index("t:1") + 3] == ["t:12", "t:13"], "arrival_urgent")
    r.py("a recording's tasks arrive", r.on(arrive_group), {"tasks": [14, 15, 16]})
    s, a = r.begin()
    r.want(s == 200 and "g:rec:of_bbb" in [x["key"] for x in a["pass"]["list"]], "arrival_group")
    r.py("a link is suggested", r.on(suggest_link), {"src": 12, "dst": 7})
    s, a = r.begin()
    r.want(s == 200 and any(e["evidence_id"] for e in (a["pass"]["ahead"] or a["pass"]["current"] or {}).get("item", {}).get("link_suggestions") or [])
           or "Suggested link" in [x["why"] for x in a["pass"]["list"]], "suggestion_tops_up")

    # Next from the last item comes round to the first undecided
    s, a = r.move("goto", key="g:rec:of_bbb")
    r.want(s == 200 and cur(a) == "g:rec:of_bbb" and [x["key"] for x in a["pass"]["list"]][-1] == "g:rec:of_bbb", "goto")
    s, a = r.move("next")
    r.want(s == 200 and a["moved"] and a.get("came_round") is True and a.get("left") == a["pass"]["counts"]["undecided"] > 1, "came_round")

    # two devices following one cursor: the second device's Next from the item the first moved from moves nothing
    s, a = r.move("continue")
    s, a = r.http("GET", "/api/review/pass")
    was = cur(a)
    s, a = r.move("next", device=DEVICE_A)
    s, a = r.move("next", device=DEVICE_B, frm=was)
    r.want(s == 200 and a["moved"] is False and a["why"] == "moved" and a["by"] == f"page · {DEVICE_A}", "two_devices")
    s, a = r.move("back", device=DEVICE_B, frm=was)
    r.want(s == 200 and a["moved"] is False and a["why"] == "moved", "two_devices")

    # the arriving group: Keep all with an exception
    s, a = r.move("goto", key="g:rec:of_bbb")
    s, a = r.decide("g:rec:of_bbb", "keep_all", args={"except": [{"key": "t:15", "option": "drop"}]})
    r.want(s == 200 and a["advanced"], "keep_all_except")
    # everything else decided, then the Apply that ends the pass
    def decide_the_rest():
        for _ in range(16):
            v = r.view()
            if v is None or v["state"] not in ("item", "checkpoint"):
                break
            if v["state"] == "checkpoint":
                r.move("continue")
                continue
            k = v["cursor_key"]
            if (v["current"] or {}).get("recommendation"):
                r.decide(k, "rec", args=r.rec_args(k))
            else:
                r.decide(k, "create" if k.startswith("s:") else "keep_all" if k.startswith("g:") else "keep")

    def apply():
        s, a = r.http("GET", "/api/tray")
        return r.http("POST", "/api/tray/apply", {"seen_rev": a["rev"], "finish": True})
    decide_the_rest()
    s, a = apply()                                                      # the card's Create makes a task, which arrives
    first_apply = a.get("batch_id")
    s, a = r.http("GET", "/api/review/pass")
    r.want(s == 200 and a["pass"] is not None and a["pass"]["counts"]["undecided"] >= 1, "apply_leaves_an_arrival")
    decide_the_rest()
    s, a = apply()
    applied = a.get("batch_id")
    s2, a2 = r.http("GET", "/api/review/pass")
    r.want(s == 200 and applied and a2["pass"] is None, "apply_ends_applied")
    s, a = r.http("POST", f"/api/batches/{applied}/undo", {})
    r.want(s == 200, "undo_apply")
    s, a = r.http("POST", f"/api/batches/{first_apply}/undo", {})
    r.want(s == 200, "undo_apply")
    s, a = r.begin()
    r.want(s == 200 and a["pass"]["id"] != first_id and a["pass"]["counts"]["undecided"] > 0, "undo_brings_back")

    # a group's suggested answer (Keep all); a group one by one
    groups = [x["key"] for x in a["pass"]["list"] if x["key"].startswith("g:")]
    r.want(groups == ["g:rec:of_aaa", "g:rec:of_bbb"], "undo_brings_back")
    s, a = r.move("goto", key="g:rec:of_aaa")
    s, a = r.decide("g:rec:of_aaa", "rec", args=r.rec_args("g:rec:of_aaa"))
    r.want(s == 200 and a["advanced"], "rec_group")
    s, a = r.group("g:rec:of_bbb", "one_by_one")
    r.want(s == 200 and "g:rec:of_bbb" not in [x["key"] for x in a["pass"]["list"]], "one_by_one")
    r.py("more of the first recording's tasks arrive", r.on(arrive_more_of_a), {"tasks": [30, 31]})
    s, a = r.begin()
    r.want(s == 200 and "g:rec:of_aaa:2" in [x["key"] for x in a["pass"]["list"]], "group_two")

    # the ends: end, an ended pass refused, no such pass, another day, fresh
    s, a = r.move("end")
    r.want(s == 200 and a.get("ended") and a["pass"] is None, "end")
    ended = r.steps[-1]["tables"]["passes"][-1]["id"]
    r.http("POST", f"/api/review/pass/{ended}/move", {"to": "next", "from": None})
    r.http("POST", "/api/review/pass/999/move", {"to": "next", "from": None})
    s, a = r.begin()
    r.day["d"] = D + timedelta(days=1)
    s, a = r.begin()
    r.day["d"] = D
    s, a = r.begin()
    r.want(s == 200 and r.steps[-1]["tables"]["passes"][-2]["end_why"] == "another_day", "another_day")
    s, a = r.begin(fresh=True)
    r.want(s == 200 and r.steps[-1]["tables"]["passes"][-2]["end_why"] == "replaced", "fresh")
    s, a = r.move("goto", key="g:rec:of_bbb")
    s, a = r.decide("g:rec:of_bbb", "keep_all")
    r.want(s == 200 and a["advanced"], "keep_all")


    # the review tools: the connector
    r.ctx["connector"] = M.Context(connect(r.path), r.cfg, writer=lambda: connect(r.path), apply_writes=True, source="connector", today=D)
    s, a = r.tool("connector", "review_start")
    r.want(s == "ok" and a["resumed"], "tool_review_start", "driver_connector")
    ref = a["item"]["ref"]
    s, a = r.tool("connector", "review_status", {"list": True})
    r.want(s == "ok" and a["list"], "tool_review_status")
    s, a = r.tool("connector", "review_more", {"ref": ref, "what": "all"})
    r.want(s == "ok", "tool_review_more")
    s, a = r.tool("connector", "review_next", {"move": "next", "from": ref})
    r.want(s == "ok" and a["item"]["ref"] != ref, "tool_review_next")
    ref = a["item"]["ref"]
    s, a = r.tool("connector", "review_decide", {"ref": ref, "decision": "keep"})
    r.want(s == "ok" and a["status"] == "staged", "tool_review_decide")
    s, a = r.tool("connector", "review_undo", {})
    r.want(s == "ok", "tool_review_undo")
    s, a = r.tool("connector", "review_next", {"move": "to", "ref": "t:2"})
    s, a = r.tool("connector", "review_decide", {"ref": "t:2", "decision": "done"})
    r.want(s == "ok" and a["status"] == "confirm", "tool_review_decide")
    s, a = r.tool("connector", "review_decide", {"ref": "t:2", "decision": "done", "confirm": a["confirm"]})
    r.want(s == "ok" and a["status"] == "staged", "tool_confirm")
    v = r.view()
    k = v["cursor_key"]
    s, a = r.decide(k, "keep")                                          # the screen decides meanwhile
    s, a = r.tool("connector", "review_status")
    r.want(s == "ok" and a.get("elsewhere"), "elsewhere")

    # a decision on an item this driver did not read out is read back and asked first: one the screen brought in front
    # (it arrived, only the page saw it), and one this driver has a record of reading but which never came in front
    said, items = r.raw_said("connector"), r.raw_items()
    fresh = [k for k, i in sorted(items.items(), key=lambda x: (x[1]["pos"], x[0])) if k.startswith("t:") and not i["arrived_at"]
             and k not in said and r.view_state(k) in ("waiting", "passed")]
    y, z = fresh[0], fresh[1]
    s, a = r.move("goto", key=y)                                       # the screen brings it in front
    came = bool(r.raw_items()[y]["arrived_at"]) and y not in r.raw_said("connector")
    s, a = r.tool("connector", "review_decide", {"ref": y, "decision": "keep"})
    r.want(s == "ok" and a["status"] == "confirm" and came, "arrived_not_read")
    def read_out_z(c):
        rp = factotum.review_pass
        rp.seen(c, rp.live(c)["id"], "connector", said=review_mcp._said_recs(rp.entry(c, r.cfg, r.day["d"], z)))
    r.py("connector reads out an item that never came in front", r.on(read_out_z), {"key": z})
    read = z in r.raw_said("connector") and not r.raw_items()[z]["arrived_at"]
    s, a = r.tool("connector", "review_decide", {"ref": z, "decision": "keep"})
    r.want(s == "ok" and a["status"] == "confirm" and read, "read_not_arrived")
    s, a = r.tool("connector", "review_apply")
    r.want(s == "ok" and a["status"] == "confirm", "tool_review_apply_ask")
    s, a = r.tool("connector", "review_apply", {"confirm": a["confirm"]})
    r.want(s == "ok" and a["status"] == "applied", "tool_review_apply")
    s, a = r.http("GET", "/api/review/pass/now")
    r.want(s == 200 and a["speaking"] == "connector" and a["speaking_at"] and a["last_apply"]["by"] == "connector", "speaking")
    looked = _RDT.fromisoformat(r.raw_drivers()["connector"]["at"])        # the connector's last look; the window is the frozen pass's
    window = frozen().SPEAKING_S
    for after, speaking in ((300, True), (window - 1, True), (window + 1, False), (1000, False)):
        r.clock_to(looked + timedelta(seconds=after))
        s, a = r.http("GET", "/api/review/pass/now")
        r.want(s == 200 and (a["speaking"] == "connector") is speaking and bool(a["speaking_at"]) is speaking,
               "speaking" if speaking else "speaking_lapsed")

    # the review tools: the skill
    r.ctx["skill"] = M.Context(connect(r.path), r.cfg, writer=lambda: connect(r.path), apply_writes=True, source="skill", today=D)
    s, a = r.tool("skill", "review_start")
    r.want(s == "ok" and a["resumed"], "driver_skill")
    if a.get("checkpoint"):
        s, a = r.tool("skill", "review_next", {"move": "continue"})
    ref = a["item"]["ref"]
    s, a = r.tool("skill", "review_decide", {"ref": ref, "decision": "keep"})
    r.want(s == "ok" and a["status"] == "staged", "driver_skill")
    s, a = r.tool("skill", "review_next", {"move": "back", "from": r.view()["cursor_key"]})
    r.want(s == "ok" and a["moved"], "driver_skill")

    # Review aloud: a session, a read out item, typed turns
    s, a = r.begin(fresh=True)
    def start():
        c = r.conn()
        try:
            row, took = S.start(c, "Desk")
            c.commit()
            r.sid = row["id"]
            return {"row": row, "took": took}
        finally:
            c.close()
    r.py("aloud start", start)
    s, a = r.said(r.front())
    r.want(s == "ok" and a is True, "aloud_said")
    s, a = r.turn("yes")
    r.want(s == "ok" and a["how"] == "matched" and a["what"] == "rec", "turn_yes_rec", "driver_aloud")
    s, a = r.turn("keep")
    r.want(s == "ok" and a["what"] == "keep", "turn_keep")
    s, a = r.turn("next")
    r.want(s == "ok" and a["what"] == "next", "turn_next")
    s, a = r.turn("back")
    r.want(s == "ok" and a["what"] == "back", "turn_back")
    s, a = r.turn("later friday")
    r.want(s == "ok" and a["what"] == "later", "turn_later_friday")
    s, a = r.turn("undo")
    r.want(s == "ok" and a["what"] == "undo", "turn_undo")
    s, a = r.turn("keep", press_first=True)
    r.want(s == "ok" and a["how"] == "dropped" and a["what"] == "pressed", "turn_dropped_pressed")
    r.turn("keep")
    s, a = r.turn("apply")
    r.want(s == "ok" and a["what"] == "apply" and a["question"], "turn_apply_yes")
    s, a = r.turn("yes", showing=a["question"]["seq"])
    r.want(s == "ok" and a["how"] == "answered" and a["applied"], "turn_apply_yes")
    s, a = r.http("GET", "/api/review/pass/now")
    s, a = r.http("GET", "/api/review/pass")

    # Review aloud's assistant decides a member of the group in front (the server's front check reads the group's members)
    r.want(st(a) == "checkpoint" and cur(a).startswith("g:"), "checkpoint")
    s, a = r.move("continue")
    g = cur(a)
    member = next(m["key"] for m in a["pass"]["current"]["item"]["members"] if m["state"] in ("waiting", "passed"))
    r.said(g)
    def claude_turn():
        seq, presses, front = r.open_turn()
        c = r.conn()
        try:
            DB.begin_write(c)
            S.open_claude(c, r.sid, seq, presses, front)
            c.execute("UPDATE aloud_sessions SET claude_nonce = 'parity-nonce' WHERE id = ?", (r.sid,))
            c.commit()
        finally:
            c.close()
        return {"seq": seq, "front": front}
    s, t = r.py("a sentence handed to Claude", claude_turn)
    r.ctx["assistant"] = M.aloud_context(connect(r.path), r.cfg, r.sid, db=str(r.path), run_dir=Path(r.path).parent / "aloud-run", nonce="parity-nonce")
    s, a = r.tool("assistant", "focus_decide", {"ref": member, "decision": "keep"})
    r.want(s == "ok" and a["status"] == "staged" and t["front"] == g, "member_in_front")
    s, a = r.tool("assistant", "focus_decide", {"ref": "t:999", "decision": "keep"})
    r.want(s == "error", "member_in_front")
    def close_turn():
        c = r.conn()
        try:
            DB.begin_write(c)
            S.close_claude(c, r.sid, t["seq"])
            c.commit()
        finally:
            c.close()
    r.py("the Claude turn ends", close_turn)

    # at a checkpoint, everything decided elsewhere: the checkpoint reads as the end
    for _ in range(8):
        v = r.view()
        if v is None or v["state"] != "item":
            break
        r.move("next")
    s, a = r.http("GET", "/api/review/pass")
    r.want(st(a) == "checkpoint", "checkpoint")
    for x in a["pass"]["list"]:
        if x["state"] in ("waiting", "passed"):
            k = x["key"]
            r.decide(k, "create" if k.startswith("s:") else "keep_all" if k.startswith("g:") else "keep")
    s, a = r.http("GET", "/api/review/pass")
    r.want(s == 200 and st(a) == "end", "checkpoint_then_end")

    # a driver's record of what it read out keeps the newest SAID_KEPT
    many = {f"t:{100 + j}": {"steps": ["keep"]} for j in range(41)}
    def seen_many(c):
        rp = factotum.review_pass
        rp.seen(c, rp.live(c)["id"], "connector", said=many)
    s, a = r.py("seen with more than a driver keeps", r.on(seen_many), {"driver": "connector", "said": len(many)})
    kept = r.steps[-1]["tables"]["passes"][-1]["drivers_json"]["connector"]["said"]
    r.want(s == "ok" and [k for k, _ in kept] == list(many)[1:], "said_kept")


def _no_migration(*a, **k) -> None:
    """In place of init_db and migrate on an old database (golden_script's `old`)."""


def golden_script(tmp_path, cfg, monkeypatch, *, old: bool = False) -> tuple[list[dict], set[str]]:
    """The golden script on a fresh database under tmp_path: (steps, labels exercised). With `old`, on a database as
    00c6c5a's init_db left it, every caller running the frozen pass (`as_old`), init_db kept from migrating it."""
    day = {"d": D}
    pcfg = parity_cfg(cfg)
    path = Path(tmp_path) / ("golden-old.db" if old else "golden.db")
    with contextlib.ExitStack() as stack:
        freeze(monkeypatch, day)
        if old:
            make_old_db(path).close()
            stack.enter_context(as_old(frozen()))
            for m in _factotum_modules():                # no init_db or migrate anywhere on the path may touch the old tables
                for name, val in list(vars(m).items()):
                    if val is DB.init_db or val is DB.migrate:
                        monkeypatch.setattr(m, name, _no_migration)
        c = connect(path)
        if not old:
            init_db(c)
        CLOCK.step(0)
        ids = parity_world(c, pcfg)
        c.close()
        r = _Run(path, pcfg, day)
        r.ids = ids
        try:
            _run_script(r)
        finally:
            for x in r.ctx.values():
                for cc in (x.conn,):
                    try:
                        cc.close()
                    except Exception:   # noqa: BLE001
                        pass
    return r.steps, r.labels


# --- the golden file ------------------------------------------------------------------------------------------------

def dump_step(step: dict) -> str:
    return json.dumps(step, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


SAME = "<same as the step before>"           # in the file only: a table unchanged since the step before (load_golden puts it back)


def packed(steps: list[dict]) -> list[dict]:
    """The steps as the file holds them: each table that is what it was after the step before is written as SAME."""
    out, prev = [], {}
    for s in steps:
        s = json.loads(dump_step(s))
        t = s["tables"]
        s["tables"] = {k: SAME if k in prev and prev[k] == v else v for k, v in t.items()}
        prev = t
        out.append(s)
    return out


def load_golden() -> dict:
    """{"recorded_at", "steps", "lines": [step, ...]} from GOLDEN (JSON Lines: a header, then one step per line, a table
    unchanged since the step before written as SAME and put back here)."""
    with open(GOLDEN, encoding="utf-8") as f:
        head = json.loads(f.readline())
        lines = [json.loads(x) for x in f if x.strip()]
    prev = {}
    for s in lines:
        s["tables"] = {k: prev[k] if v == SAME else v for k, v in s["tables"].items()}
        prev = s["tables"]
    return dict(head, lines=lines)


def at_head(root: Path | None = None) -> str | None:
    """The tree id of HEAD's `factotum/` (`git rev-parse HEAD:factotum`) when `factotum/` of the working tree at `root` (the
    repository) is that tree file for file: the same paths (none missing, none extra, tracked or untracked; files git ignores,
    such as bytecode, are not files of the tree) and each one's content the tree's blob, whatever the index holds. Else None,
    also when git cannot answer. The only state the golden file may be recorded in: what it was recorded on is then a
    commit's tree, named in its header."""
    root = Path(root or HERE.parent)

    def git(*args, stdin=None) -> str | None:
        r = subprocess.run(["git", *args], cwd=root, capture_output=True, input=stdin)
        return r.stdout.decode("utf-8", "surrogateescape") if r.returncode == 0 else None
    head = git("rev-parse", "HEAD:factotum")
    tree = git("ls-tree", "-r", "-z", "--full-tree", "HEAD", "--", "factotum")
    listed = git("ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "factotum")
    if head is None or tree is None or listed is None:
        return None
    want = {}
    for rec in filter(None, tree.split("\0")):
        meta, path = rec.split("\t", 1)
        want[path] = meta.split()[2]
    have = sorted({p for p in filter(None, listed.split("\0")) if (root / p).is_file()})
    if not have or set(have) != set(want):
        return None
    blobs = git("hash-object", "--stdin-paths", stdin="\n".join(have).encode("utf-8"))
    return head.strip() if blobs is not None and blobs.split() == [want[p] for p in have] else None


def record_golden(tmp_path, cfg, monkeypatch, *, root: Path | None = None) -> int:
    """Run the script twice (each on a database of its own); refuse unless `factotum/` is HEAD's tree (`at_head`) and the
    two runs agree; write GOLDEN, its header naming that tree. Answers the number of steps."""
    tree = at_head(root)
    if tree is None:
        raise RuntimeError("the golden file is recorded only on a committed factotum/: it must be HEAD's tree file for file, "
                           "with nothing changed, missing or untracked")
    runs = []
    for i in range(2):
        d = Path(tmp_path) / f"record-{i}"
        d.mkdir()
        with pytest.MonkeyPatch.context() as mp:
            runs.append(golden_script(d, cfg, mp)[0])
    if [dump_step(s) for s in runs[0]] != [dump_step(s) for s in runs[1]]:
        raise RuntimeError("two runs of the golden script differ: something in it is not fixed")
    GOLDEN.parent.mkdir(exist_ok=True)
    with open(GOLDEN, "w", encoding="utf-8") as f:
        f.write(dump_step({"recorded_at": tree, "steps": len(runs[0])}) + "\n")
        for s in packed(runs[0]):
            f.write(dump_step(s) + "\n")
    return len(runs[0])


# --- the differential -------------------------------------------------------------------------------------------------

DRIVERS = ("connector", "skill", "aloud")
OPTION_NAMES = ("done", "keep", "later", "drop", "pin", "longterm", "accept", "dismiss", "follow", "not_about", "link", "not_related",
                "create", "card_dismiss", "undecide", "rec", "keep_all")


def _category(mod, e: BaseException) -> str:
    for name, cls in (("no_pass", mod.NoPass), ("ended", mod.Ended), ("stale", review_decide.Stale), ("gone", review_decide.Gone),
                      ("refused", review_decide.Refused)):
        if isinstance(e, cls):
            return name
    return f"other:{type(e).__name__}"


class _World:
    """One database and the pass module that drives it: the old world (the frozen pass on 00c6c5a's tables, every
    caller pointed at it with `as_old`) or the new one (today's `factotum.review_pass` on what init_db makes)."""

    def __init__(self, path: Path, cfg: dict, day: dict, old: bool):
        self.path, self.cfg, self.day, self.old = path, cfg, day, old
        self.mod = frozen() if old else review_pass
        if old:
            self.conn = make_old_db(path)
        else:
            self.conn = connect(path)
            init_db(self.conn)
        CLOCK.step(0)
        self.ids = parity_world(self.conn, cfg)
        self.batches: list[int] = []

    @contextlib.contextmanager
    def on(self):
        if self.old:
            with as_old(self.mod):
                yield
        else:
            yield

    @property
    def today(self):
        return self.day["d"]

    def call(self, fn):
        """(status, value): ("ok", fn()) committed, or ("error", [category, words]) rolled back."""
        try:
            with self.on():
                out = fn()
            if isinstance(out, dict) and out.get("moved") is False:
                self.conn.rollback()                    # as the move route does
            else:
                self.conn.commit()
            return "ok", out
        except Exception as e:                          # noqa: BLE001
            self.conn.rollback()
            return "error", [_category(self.mod, e), str(e)]

    def reads(self) -> dict:
        """Everything a reader can be shown now: view, now, now_more, the entry of every key in the list (each member of a
        group too), said_by for each driver, front_seen."""
        m, c, cfg, t = self.mod, self.conn, self.cfg, self.today
        with self.on():
            v = m.view(c, cfg, t)
            keys = []
            for r in (v or {}).get("list") or []:
                keys.append(r["key"])
                keys += [x["key"] for x in r.get("members") or []]
            row = m.live(c)
            out = {"view": v, "now": m.now(c), "now_more": m.now_more(c), "entries": {k: m.entry(c, cfg, t, k) for k in keys},
                   "said_by": {d: list(m.said_by(row, d).items()) for d in DRIVERS} if row else None, "front_seen": T.front_seen(c, cfg, t),
                   "live": pass_row(row)}
        c.rollback()
        return out


def _shown_rec(v: dict | None, entries: dict, key: str) -> dict:
    """`rec`'s args as a client sends them: the steps of the recommendation shown for `key`, a group's undecided members."""
    e = entries.get(key) or {}
    r = e.get("recommendation") or {}
    a = {"steps": list(r.get("steps") or ["keep"])}
    if key.startswith("g:"):
        a["members"] = [m["key"] for m in (e.get("item") or {}).get("members") or [] if m.get("state") in ("waiting", "passed")]
    return a


class _Draw:
    """Draws one operation from the reference (old) world's reads, so both worlds get the same operation."""

    def __init__(self, rng: random.Random, ids: dict):
        self.rng, self.ids = rng, ids
        self.arrived: set[str] = set()
        self.first = True
        self.passes: set[int] = set()                                 # every pass id seen live: an old one has ended

    def seq(self, reads: dict, by: str) -> dict:
        """two_devices: Next, then a second device's Back or Next from the item the first moved from; round: to the last item
        and Next from it (it comes round); back_beside: Back, then Pin, Long-term or an answer on
        the item reached (settled before: it stays); gone_back: the task before the item in front closed, then Back; dissolve:
        all but one of the group in front closed elsewhere, then a resume; suggest: a link suggested, then a resume.
        "@front" is the key in front in each world when the call is made."""
        rng, v = self.rng, reads["view"]
        listed = [r["key"] for r in (v or {}).get("list") or []]
        cur = (v or {}).get("cursor_key")
        what = rng.choice(["round", "round", "back_beside", "back_beside", "gone_back", "dissolve", "suggest", "two_devices"])
        mv = lambda to, **kw: dict({"op": "move", "to": to, "by": by, "pass": "live"}, **kw)          # noqa: E731
        if what == "two_devices" and cur:                              # a second device still shows the item the first moved from
            return {"op": "seq", "what": what, "ops": [mv("next", **{"from": cur}), mv(rng.choice(["back", "next"]), by="page · Phone", **{"from": cur})]}
        if what == "round" and listed:
            return {"op": "seq", "what": what, "ops": [mv("goto", key=listed[-1]), mv("next", **{"from": listed[-1]})]}
        if what == "back_beside":
            opt = rng.choice(["pin", "longterm", f"accept:{self.ids['p_ev']}", f"link:{self.ids['l_ev']}", f"follow:{self.ids['f_ev']}", "keep"])
            return {"op": "seq", "what": what, "ops": [mv("back", **{"from": cur}), {"op": "decide", "key": "@front", "option": opt, "args": {},
                                                                                      "note": None, "origin": "page", "by": by}]}
        if what == "gone_back" and cur in listed and listed.index(cur) > 0 and listed[listed.index(cur) - 1].startswith("t:"):
            return {"op": "seq", "what": what, "ops": [{"op": "gone", "task": int(listed[listed.index(cur) - 1][2:])}, mv("back", **{"from": cur})]}
        if what == "dissolve" and cur and cur.startswith("g:"):
            ms = [m["key"] for m in ((v.get("current") or {}).get("item") or {}).get("members") or []]
            return {"op": "seq", "what": what, "ops": [{"op": "gone", "task": int(k[2:])} for k in ms[1:]] + [{"op": "begin", "fresh": False, "by": by}]}
        if what == "suggest" and "suggest" not in self.arrived:
            self.arrived.add("suggest")
            return {"op": "seq", "what": what, "ops": [{"op": "arrive", "what": "suggest"}, {"op": "begin", "fresh": False, "by": by}]}
        return {"op": "begin", "fresh": False, "by": by}

    def race_inner(self, reads: dict, by: str) -> dict:
        """The write a race is run on: Next or Back from the item in front, Keep or the suggested answer on it, or a regroup."""
        rng, v = self.rng, reads["view"]
        cur = (v or {}).get("cursor_key")
        what = rng.choice(["next", "back", "keep", "rec", "regroup"])
        if what in ("next", "back"):
            return {"op": "move", "to": what, "by": by, "pass": "live", "from": cur}
        if what == "regroup":
            gs = [r["key"] for r in (v or {}).get("list") or [] if r["key"].startswith("g:")] or ["g:rec:of_aaa"]
            return {"op": "regroup", "key": rng.choice(gs), "how": rng.choice(["take_out", "one_by_one"]), "by": by}
        key = cur or "t:1"
        args = _shown_rec(v, reads["entries"], key) if what == "rec" else {}
        opt = what if not key.startswith("g:") else ("rec" if what == "rec" else "keep_all")
        return {"op": "decide", "key": key, "option": opt, "args": args, "note": None, "origin": "page", "by": by}

    def keys(self, reads) -> list[str]:
        return list(reads["entries"]) + ["t:999", "s:999", "g:rec:nothing"]

    def __call__(self, reads: dict) -> dict:
        rng, v = self.rng, reads["view"]
        if reads.get("live"):
            self.passes.add(reads["live"]["id"])
        cur = (v or {}).get("cursor_key")
        keys = self.keys(reads)
        kinds = ["begin"] * 2 + ["move"] * 8 + ["decide"] * 10 + ["regroup"] * 2 + ["arrive"] * 2 + ["gone"] + ["apply"] * 2 + ["undo"] \
            + ["seen"] * 2 + ["day"] + ["after_apply"] + ["settle"] * 2 + ["wait"] + ["seq"] * 4 + ["race"] * 2
        kind = rng.choice(kinds)
        if self.first or (v is None and rng.random() < 0.7):        # mostly a pass to work on: begin first, and again when none is live
            kind, self.first = "begin", False
        by = rng.choice(["page · Desk", "page · Phone", "connector", "skill", "aloud"])
        if kind == "begin":
            return {"op": "begin", "fresh": rng.random() < 0.3, "by": by}
        if kind == "move":
            to = rng.choice(["next"] * 6 + ["back"] * 3 + ["goto"] * 2 + ["first", "continue", "continue"] + (["end"] if rng.random() < 0.4 else ["next"]))
            ended = sorted(self.passes - {(reads.get("live") or {}).get("id")})
            op = {"op": "move", "to": to, "by": by, "pass": "live" if rng.random() < 0.85 else rng.choice([999] + ended[-1:] * 2)}
            if to in ("next", "back"):
                op["from"] = cur if rng.random() < 0.8 else rng.choice(keys + [None])
            if to == "goto":                                           # the last item often: a Next from it comes round
                listed = [r["key"] for r in (v or {}).get("list") or []]
                op["key"] = listed[-1] if listed and rng.random() < 0.3 else rng.choice(keys)
            return op
        if kind == "decide":
            key = cur if (cur and rng.random() < 0.6) else rng.choice(keys)
            e = reads["entries"].get(key) or {}
            offered = [o["id"] for o in e.get("options") or []]
            ev = {"accept": self.ids["p_ev"], "dismiss": self.ids["p_ev"], "follow": self.ids["f_ev"], "not_about": self.ids["f_ev"],
                  "link": self.ids["l_ev"], "not_related": self.ids["l_ev"]}
            if offered and rng.random() < 0.7:
                opt = rng.choice(offered)
            else:
                name = rng.choice(OPTION_NAMES)
                opt = "dismiss" if name == "card_dismiss" else f"{name}:{ev[name]}" if name in ev and rng.random() < 0.8 else name
            args = {}
            if opt == "later":
                args["until"] = rng.choice(["tomorrow", "fri", "nextweek", "2026-11-24", D.isoformat(), "someday"])
            if opt == "rec":
                args = _shown_rec(v, reads["entries"], key)
                if rng.random() < 0.2:
                    args["steps"] = rng.choice([["drop"], ["keep", "pin"], ["done"]])
                if rng.random() < 0.05:
                    args.pop("steps")
            if opt == "keep_all" and rng.random() < 0.5:
                ms = [m["key"] for m in (e.get("item") or {}).get("members") or []] or ["t:4"]
                args["except"] = [{"key": rng.choice(ms), "option": rng.choice(["drop", "done", "later", "rec"]),
                                   **({"args": {"until": "2026-11-24"}} if rng.random() < 0.5 else {})}]
            note = rng.choice([None, None, None, "a note on it"])
            return {"op": "decide", "key": key, "option": opt, "args": args, "note": note, "origin": rng.choice(["page", "connector", "said"]), "by": by}
        if kind == "regroup":
            groups = [k for k in keys if k.startswith("g:")] or ["g:rec:of_aaa"]
            g = rng.choice(groups)
            ms = [m["key"] for m in ((reads["entries"].get(g) or {}).get("item") or {}).get("members") or []]
            how = rng.choice(["take_out", "one_by_one"])
            op = {"op": "regroup", "key": rng.choice([g, g] + ms), "how": how, "by": by}
            if how == "take_out" and ms and rng.random() < 0.7:
                op["task_id"] = int(rng.choice(ms)[2:])
            return op
        if kind == "arrive":
            left = [a for a in ("plain", "urgent", "group", "suggest", "more_a") if a not in self.arrived]
            if not left:
                return {"op": "begin", "fresh": False, "by": by}
            a = rng.choice(left)
            self.arrived.add(a)
            return {"op": "arrive", "what": a}
        if kind == "gone":                                             # often a member of the group in front: it may dissolve
            front = [int(m["key"][2:]) for m in (((v or {}).get("current") or {}).get("item") or {}).get("members") or []]
            return {"op": "gone", "task": rng.choice(front) if front and rng.random() < 0.6 else rng.randint(1, 16)}
        if kind == "apply":
            return {"op": "apply", "keys": None if rng.random() < 0.8 else rng.sample(["2", "9", "4", "e:1", "1:top"], 2),
                    "by": rng.choice(["page", "page", "connector", "skill", "said"])}
        if kind == "undo":
            return {"op": "undo"}
        if kind == "seen":
            ks = rng.sample(keys, min(2, len(keys)))
            if rng.random() < 0.3:                                  # more than a driver keeps (SAID_KEPT): the oldest go
                ks = [f"t:{100 + j}" for j in range(rng.choice([38, 39, 40, 41, 45]))] + ks
            said = {k: review_mcp._said_recs(reads["entries"][k]).get(k, {}) if reads["entries"].get(k) else {"steps": ["keep"]} for k in ks} \
                if rng.random() < 0.8 else None
            return {"op": "seen", "driver": rng.choice(DRIVERS + ("nobody",)), "said": said, "pass": "live"}
        if kind == "wait":
            return {"op": "wait", "s": rng.choice([30, 300, 700])}
        if kind == "seq":                                              # a few calls the owner makes in a row, which single draws rarely meet
            return self.seq(reads, by)
        if kind == "race":                                             # a write that loses its compare-and-set to another device
            return {"op": "race", "inner": self.race_inner(reads, by)}
        if kind == "settle":                                           # every undecided item decided in one go, then an Apply
            return {"op": "settle", "by": by, "apply": rng.random() < 0.7}
        if kind == "after_apply":
            return {"op": "after_apply", "decided": rng.sample(keys, min(2, len(keys))), "batch": rng.choice([None, 1, 2])}
        return {"op": "day", "d": rng.choice([(D + timedelta(days=1)).isoformat(), D.isoformat(), D.isoformat()])}


class LoseRace:
    """The connection a write is handed, losing its compare-and-set: right after the first statement inside the write that
    reads the pass table of its world (`review_passes`, or `walks`; its rows are fetched first), another writer's bump
    (`UPDATE <table> SET rev = rev + 1 WHERE id = <the live pass>`) runs on the same connection, so the write's own
    `… AND rev = ?` matches nothing. Everything else is the connection's own. Names no function of any engine."""

    def __init__(self, conn, table: str, pass_id: int):
        object.__setattr__(self, "_conn", conn)
        object.__setattr__(self, "_table", re.compile(rf"\b{table}\b"))
        object.__setattr__(self, "_bump", (f"UPDATE {table} SET rev = rev + 1 WHERE id = ?", (pass_id,)))
        object.__setattr__(self, "bumped", False)

    def __getattr__(self, name):
        return getattr(self._conn, name)

    def __setattr__(self, name, value):
        setattr(self._conn, name, value)

    def __enter__(self):
        return self._conn.__enter__()

    def __exit__(self, *a):
        return self._conn.__exit__(*a)

    def execute(self, sql, params=()):
        cur = self._conn.execute(sql, params)
        if not self.bumped and self._conn.in_transaction and re.match(r"\s*(SELECT|WITH)\b", sql, re.I) and self._table.search(sql):
            got = cur.fetchall()
            self._conn.execute(*self._bump)
            object.__setattr__(self, "bumped", True)
            return _Fetched(got, cur)
        return cur


class _Fetched:
    """A cursor whose rows were fetched already."""

    def __init__(self, got, cur):
        self._rows, self.description, self.rowcount, self.lastrowid = list(got), cur.description, cur.rowcount, cur.lastrowid

    def fetchall(self):
        out, self._rows = self._rows, []
        return out

    def fetchone(self):
        return self._rows.pop(0) if self._rows else None

    def fetchmany(self, size=1):
        out, self._rows = self._rows[:size], self._rows[size:]
        return out

    def __iter__(self):
        return iter(self.fetchall())

    def close(self):
        self._rows = []


def _apply_op(w: _World, op: dict, conn=None):
    """One drawn operation on one world: (status, value). `conn`: the connection the write is handed (a race's)."""
    m, c, cfg = w.mod, conn if conn is not None else w.conn, w.cfg
    def pid():
        return (m.live(c) or {}).get("id", 1) if op.get("pass") == "live" else op.get("pass")
    k = op["op"]
    if k == "seq":
        return "seq", [_apply_op(w, x) for x in op["ops"]]
    if k == "race":                                                    # another writer bumps the pass inside this write
        with w.on():
            live = (m.live(w.conn) or {}).get("id")
        w.conn.rollback()
        if live is None:
            return "race", [False, _apply_op(w, op["inner"])]
        proxy = LoseRace(w.conn, "review_passes" if _has(w.conn, "review_passes") else "walks", live)
        out = _apply_op(w, op["inner"], conn=proxy)
        return "race", [proxy.bumped, out]
    if op.get("key") == "@front":
        with w.on():
            op = dict(op, key=(m.view(c, cfg, w.today) or {}).get("cursor_key") or "t:1")
        c.rollback()
    if k == "begin":
        return w.call(lambda: m.begin_or_resume(c, cfg, w.today, by=op["by"], fresh=op["fresh"]))
    if k == "move":
        return w.call(lambda: m.move(c, cfg, w.today, pid(), op["to"], key=op.get("key"), from_key=op.get("from"), by=op["by"]))
    if k == "decide":
        return w.call(lambda: m.decide(c, cfg, w.today, (m.live(c) or {}).get("id", 1), op["key"], op["option"], args=copy.deepcopy(op["args"]),
                                       note=op["note"], origin=op["origin"], device="Desk", by=op["by"]))
    if k == "regroup":
        return w.call(lambda: m.regroup(c, cfg, w.today, (m.live(c) or {}).get("id", 1), op["key"], op["how"], task_id=op.get("task_id"), by=op["by"]))
    if k == "arrive":
        fn = {"plain": arrive_plain, "urgent": arrive_urgent, "group": arrive_group, "suggest": suggest_link, "more_a": arrive_more_of_a}[op["what"]]
        return w.call(lambda: fn(c))
    if k == "gone":
        return w.call(lambda: close_task(c, op["task"]) if (c.execute("SELECT status FROM tasks WHERE id = ?", (op["task"],)).fetchone() or ["x"])[0] == "open" else None)
    if k == "apply":
        def go():
            res = tray.apply(c, cfg, w.today, keys=op["keys"], source="review", finish=True, cause={"applied_by": op["by"]})
            if res.get("batch_id"):
                w.batches.append(res["batch_id"])
            return res
        return w.call(go)
    if k == "undo":
        return w.call(lambda: batches.undo(c, w.batches.pop()) if w.batches else None)
    if k == "seen":
        return w.call(lambda: m.seen(c, pid(), op["driver"], said=copy.deepcopy(op["said"])))
    if k == "after_apply":
        return w.call(lambda: m.after_apply(c, op["decided"], op["batch"], cfg=cfg, today=w.today))
    if k == "settle":
        def go():
            out = []
            for _ in range(20):
                v = m.view(c, cfg, w.today)
                if v is None or v["state"] not in ("item", "checkpoint"):
                    break
                if v["state"] == "checkpoint":
                    out.append(m.move(c, cfg, w.today, v["id"], "continue", by=op["by"]))
                    continue
                key = v["cursor_key"]
                opt = "create" if key.startswith("s:") else "keep_all" if key.startswith("g:") else "keep"
                out.append(m.decide(c, cfg, w.today, v["id"], key, opt, origin="page", device="Desk", by=op["by"]))
            if op["apply"]:
                res = tray.apply(c, cfg, w.today, source="review", finish=True, cause={"applied_by": "page"})
                if res.get("batch_id"):
                    w.batches.append(res["batch_id"])
                out.append(res)
            return out
        return w.call(go)
    if k == "day":
        w.day["d"] = date.fromisoformat(op["d"])
        return "ok", None
    if k == "wait":                                                    # the clock moved before the step (run)
        return "ok", None
    raise ValueError(k)


def _diff(a, b, path: str = "", out: list | None = None, cap: int = 12) -> list[str]:
    """Where `a` (old) and `b` (new) differ, as "path: old … new …" lines, at most `cap`."""
    out = [] if out is None else out
    if len(out) >= cap:
        return out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in list(a) + [k for k in b if k not in a]:
            if k not in b:
                out.append(f"{path}.{k}: only old has it ({json.dumps(a[k], default=str)[:200]})")
            elif k not in a:
                out.append(f"{path}.{k}: only new has it ({json.dumps(b[k], default=str)[:200]})")
            else:
                _diff(a[k], b[k], f"{path}.{k}", out, cap)
            if len(out) >= cap:
                break
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            _diff(x, y, f"{path}[{i}]", out, cap)
    elif a != b or type(a) is not type(b):
        out.append(f"{path}: old {json.dumps(a, default=str)[:300]} new {json.dumps(b, default=str)[:300]}")
    return out


def _state(w: _World, result) -> dict:
    """What is compared after an operation: its result, every read and the tables (raw: both worlds run on one clock)."""
    reads = w.reads()
    return {"result": result, "reads": reads, "tables": raw_snapshot(w.conn)}


def diff_run(seed: int, cfg, tmp_path, steps: int = 30) -> list[str]:
    """Build parity_world twice, an old world (make_old_db, driven by `frozen()` inside `as_old`) and a new one (init_db,
    driven by `review_pass`); draw `steps` operations from random.Random(seed) on the old world's reads and apply each to
    both; after each compare the answer (an exception as [category, words]), view, now, now_more, the entry of every key,
    said_by for each driver, front_seen and the tables: first under norm, then raw (one clock for both). Answers the
    differences of the first operation that has any, [] when none does."""
    out: list[str] = []
    with parity_worlds(cfg, tmp_path, seed) as (old, new, run):
        if old.ids != new.ids:
            return [f"the two worlds were built differently: {old.ids} {new.ids}"]
        for i in range(steps):
            op, got = run(i)
            lines = _diff(norm(got[0]), norm(got[1]))
            if not lines:
                lines = [f"(raw) {x}" for x in _diff(got[0], got[1])]
            if lines:
                out = [f"seed {seed} op {i} {json.dumps(op, default=str)}"] + lines
                break
    return out


@contextlib.contextmanager
def parity_worlds(cfg, tmp_path, seed: int):
    """(old world, new world, run): the two worlds of `diff_run` on the frozen clock, and `run(i, op=None)`, which draws
    operation `i` from the old world's reads (or takes `op`), applies it to both and answers (op, [old state, new state])."""
    pcfg = parity_cfg(cfg)
    day = {"d": D}
    base = Path(tmp_path) / f"diff-{seed}"
    base.mkdir(parents=True, exist_ok=True)
    with pytest.MonkeyPatch.context() as mp:
        freeze(mp, day)
        old = _World(base / "old.db", pcfg, day, old=True)
        new = _World(base / "new.db", pcfg, day, old=False)
        draw = _Draw(random.Random(seed), old.ids)
        last = {"reads": old.reads()}

        def run(i: int, op: dict | None = None):
            op = draw(last["reads"]) if op is None else op
            if op["op"] == "wait":
                CLOCK.wait(op["s"])
            CLOCK.step(i + 1)
            d0 = dict(day)
            got = []
            for w in (old, new):
                day.clear()
                day.update(d0)
                got.append(_state(w, _apply_op(w, op)))
            last["reads"] = got[0]["reads"]
            return op, got
        try:
            yield old, new, run
        finally:
            old.conn.close()
            new.conn.close()
